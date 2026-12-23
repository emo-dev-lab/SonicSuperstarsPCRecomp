#!/usr/bin/env python3
# SwitchRecomp - Copyright 2026 MZ Labs
# Licensed under the GNU Affero General Public License v3.0; see LICENSE.txt and NOTICE.txt.

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import release_manager as release
import run_regressions


class ReleaseManagerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.candidate = self.root / "candidate.zip"
        self.candidate.write_bytes(b"release candidate")
        self.hash = release.file_digest(self.candidate)
        self.destination = self.root / "published"
        self.evidence = {key: "Validated on test machine" for key, _ in release.MANUAL_CHECKS}
        self.source = mock.patch.object(release, "source_digest", return_value="source-version")
        self.source.start()
        self.addCleanup(self.source.stop)

    def publish(self, evidence=None):
        return release.publish_local(self.candidate, self.destination, self.hash, "source-version",
                                     self.evidence if evidence is None else evidence, "2026-01-01T00:00:00Z")

    def test_requires_manual_evidence_and_passed_tests(self):
        with self.assertRaisesRegex(ValueError, "every manual check"):
            self.publish({})
        with self.assertRaisesRegex(ValueError, "Automated checks"):
            release.publish_local(self.candidate, self.destination, self.hash, "source-version", self.evidence, None)
        self.assertFalse(self.destination.exists())

    def test_rejects_modified_source_or_candidate(self):
        with mock.patch.object(release, "source_digest", return_value="changed"):
            with self.assertRaisesRegex(ValueError, "sources changed"):
                self.publish()
        self.candidate.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "candidate changed"):
            self.publish()
        self.assertFalse(self.destination.exists())

    def test_publishes_verified_archive_and_report_without_overwriting(self):
        archive, report = self.publish()
        self.assertEqual(archive.read_bytes(), self.candidate.read_bytes())
        data = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(data["archive_sha256"], self.hash)
        self.assertEqual(data["manual_validation"], self.evidence)
        with self.assertRaises(FileExistsError):
            self.publish()
        self.assertEqual(archive.read_bytes(), self.candidate.read_bytes())

    def test_source_change_during_copy_does_not_publish(self):
        with mock.patch.object(release, "source_digest", side_effect=["source-version", "changed"]):
            with self.assertRaisesRegex(ValueError, "changed during"):
                self.publish()
        self.assertEqual(list(self.destination.iterdir()), [])

    def test_candidate_can_be_resumed_only_if_unchanged(self):
        candidate = self.root / release.archive_name()
        candidate.write_bytes(b"candidate")
        digest = release.file_digest(candidate)
        release.save_candidate_state(candidate, digest, "source-version", "2026-01-01T00:00:00Z", "")
        loaded, data = release.load_candidate_state(self.root)
        self.assertEqual(loaded, candidate)
        self.assertEqual(data["archive_sha256"], digest)
        candidate.write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError, "changed"):
            release.load_candidate_state(self.root)

    def test_existing_candidate_can_build_in_new_subfolder(self):
        existing = self.root / release.archive_name()
        existing.write_bytes(b"existing candidate")
        window = mock.Mock()
        window.paths = {"candidate": mock.Mock()}
        with mock.patch.object(release.messagebox, "askyesno", return_value=True):
            folder = release.ReleaseManager.candidate_folder(window, str(self.root))
        self.assertEqual(Path(folder).parent, self.root)
        self.assertTrue(Path(folder).is_dir())
        self.assertEqual(existing.read_bytes(), b"existing candidate")
        window.paths["candidate"].set.assert_called_once_with(folder)

    def test_existing_candidate_record_prompts_and_cancel_preserves_selection(self):
        state = self.root / (release.archive_name() + ".checks.json")
        state.write_text("existing record")
        window = mock.Mock()
        window.paths = {"candidate": mock.Mock()}
        with mock.patch.object(release.messagebox, "askyesno", return_value=False):
            self.assertIsNone(release.ReleaseManager.candidate_folder(window, str(self.root)))
        self.assertEqual(state.read_text(), "existing record")
        window.paths["candidate"].set.assert_not_called()

    def test_unused_candidate_folder_does_not_prompt(self):
        window = mock.Mock()
        with mock.patch.object(release.messagebox, "askyesno") as prompt:
            self.assertEqual(release.ReleaseManager.candidate_folder(window, str(self.root)), str(self.root))
        prompt.assert_not_called()

    def test_publish_button_requires_explicit_confirmations(self):
        window = mock.Mock()
        window.confirmed = {key: mock.Mock(get=mock.Mock(return_value=False)) for key, _ in release.MANUAL_CHECKS}
        window.evidence = {key: mock.Mock(get=mock.Mock(return_value="validated")) for key, _ in release.MANUAL_CHECKS}
        with mock.patch.object(release.messagebox, "showerror") as error:
            release.ReleaseManager.publish(window)
        error.assert_called_once()
        window.start.assert_not_called()

    def test_tracking_changes_invalidate_source_fingerprint(self):
        self.source.stop()
        first = mock.Mock(returncode=0, stdout=b"runtime/a.c\0")
        second = mock.Mock(returncode=0, stdout=b"runtime/b.c\0")
        with mock.patch.object(release.subprocess, "run", side_effect=[first, second]):
            self.assertNotEqual(release.source_digest(), release.source_digest())

    def test_unconfigured_native_test_is_not_silently_skipped(self):
        tests = self.root / "tests"
        tests.mkdir()
        (tests / "test_python.py").write_text("")
        (tests / "test_new.c").write_text("")
        include = self.root / "include" / "vulkan"
        include.mkdir(parents=True)
        (include / "vulkan.h").write_text("")
        with mock.patch.object(run_regressions, "ROOT", self.root), \
             mock.patch.object(run_regressions.switchrecomp, "find_cc", return_value="gcc"), \
             mock.patch.object(run_regressions.s2r_paths, "vulkan_include", return_value=str(include.parent)):
            with self.assertRaisesRegex(ValueError, "test_new.c"):
                run_regressions.run_checks()

    def test_bad_python_fails_before_build_or_output_creation(self):
        python = self.root / "python"
        if sys.platform == "win32":
            python.mkdir()
            (python / "LICENSE.txt").touch()
            executable = python / "python.exe"
            executable.touch(mode=0o755)
            (python / "pythonw.exe").touch()
        else:
            executable = self.root / "python3"
            executable.touch(mode=0o755)
            python = executable
        toolchain = self.root / "gcc"
        toolchain.mkdir()
        output = self.root / "output"
        failure = mock.Mock(returncode=1, stderr="ModuleNotFoundError: No module named 'tkinter'")
        with mock.patch.object(release.build_release, "check_media_libraries"), \
             mock.patch.object(release.build_release.platform, "machine", return_value="x86_64"), \
             mock.patch.object(release.build_release.shutil, "which", return_value=str(executable)), \
             mock.patch.object(release.build_release.subprocess, "run", return_value=failure), \
             mock.patch.object(release.build_release, "copy_runtime_source") as copy:
            with self.assertRaisesRegex(ValueError, "Tkinter"):
                release.build_release.make_release(python, toolchain, output)
        copy.assert_not_called()
        self.assertFalse(output.exists())

    def test_python_selection_checks_required_imports_in_isolated_mode(self):
        python = self.root / "python"
        executable = python / ("python.exe" if sys.platform == "win32" else "bin/python3")
        executable.parent.mkdir(parents=True)
        executable.touch(mode=0o755)
        if sys.platform == "win32":
            (python / "pythonw.exe").touch()
        with mock.patch.object(release.build_release.subprocess, "run",
                               return_value=mock.Mock(returncode=0)) as run:
            rel = release.build_release.validate_python_distribution(python, sys.platform == "win32")
        self.assertEqual(python / rel, executable)
        self.assertEqual(run.call_args.args[0], [str(executable), "-I", "-c", "import tkinter, ctypes, zlib"])

    def test_python_defaults_to_bundled_windows_and_system_linux(self):
        with mock.patch.object(release, "ROOT", self.root), \
             mock.patch.object(release.shutil, "which", return_value="/usr/bin/python3"):
            self.assertEqual(release.default_python(True), str(self.root / "python"))
            self.assertEqual(release.default_python(False), "/usr/bin/python3")

    def test_clang_defaults_to_windows_bundle_and_linux_path(self):
        with mock.patch.object(release, "ROOT", self.root), \
             mock.patch.object(release.shutil, "which", return_value="/usr/bin/clang"):
            self.assertEqual(release.default_clang_paths(True),
                             (str(self.root / "clang"), str(self.root / "clang" / "notices")))
            self.assertEqual(release.default_clang_paths(False), ("/usr/bin/clang", ""))

    def test_missing_linux_system_tools_have_empty_defaults(self):
        with mock.patch.object(release.shutil, "which", return_value=None):
            self.assertEqual(release.default_python(False), "")
            self.assertEqual(release.default_clang_paths(False), ("", ""))

    def test_build_passes_bundled_clang_options_only_on_windows(self):
        for platform_name in ("linux", "win32"):
            with self.subTest(platform=platform_name):
                window = mock.Mock()
                values = {"python": "/python", "toolchain": "/gcc", "candidate": "/candidate",
                          "publish": "/publish", "cc": "", "clang": "/clang", "notices": "/notices"}
                window.paths = {key: mock.Mock(get=mock.Mock(return_value=value)) for key, value in values.items()}
                window.candidate_folder.return_value = "/candidate"
                window.tested_source, window.tested_cc = "source-version", ""
                window.confirmed = {key: mock.Mock() for key, _ in release.MANUAL_CHECKS}
                window.evidence = {key: mock.Mock() for key, _ in release.MANUAL_CHECKS}
                window.start.side_effect = lambda action: action()
                window.command.side_effect = RuntimeError("stop after capturing command")
                with mock.patch.object(release.sys, "platform", platform_name), \
                     mock.patch.object(release.build_release, "validate_python_executable"), \
                     mock.patch.object(release.build_release, "validate_python_distribution"):
                    release.ReleaseManager.build(window)
                command = window.command.call_args.args[0]
                self.assertEqual("--clang-home" in command, platform_name == "win32")
                self.assertEqual("--clang-notices" in command, platform_name == "win32")

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux release behavior")
    def test_linux_rejects_python_other_than_path_interpreter(self):
        python = self.root / "python3"
        python.touch(mode=0o755)
        toolchain = self.root / "gcc"
        toolchain.mkdir()
        with mock.patch.object(release.build_release, "check_media_libraries"), \
             mock.patch.object(release.build_release.shutil, "which", return_value="/other/python3"):
            with self.assertRaisesRegex(ValueError, "python3 found on PATH"):
                release.build_release.make_release(python, toolchain, self.root / "output")
        self.assertFalse((self.root / "output").exists())

    def test_browse_rejects_python_missing_tkinter(self):
        window = mock.Mock()
        window.paths = {"python": mock.Mock()}
        validator = "validate_python_distribution" if sys.platform == "win32" else "validate_python_executable"
        with mock.patch.object(release.filedialog, "askdirectory", return_value=str(self.root)), \
             mock.patch.object(release.build_release, validator,
                               side_effect=ValueError("Tkinter missing")), \
             mock.patch.object(release.messagebox, "showerror") as error:
            release.ReleaseManager.browse(window, "python", False)
        error.assert_called_once()
        window.paths["python"].set.assert_not_called()

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux release behavior")
    def test_linux_launcher_uses_path_python_for_gui_and_setup(self):
        launcher = self.root / "SonicSuperstarsLauncher"
        shutil.copy2(Path(release.ROOT) / "launcher" / "linux_entry.sh", launcher)
        bindir = self.root / "bin"
        bindir.mkdir()
        python = bindir / "python3"
        python.write_text("#!/bin/sh\nprintf '%s\\n' \"$@\"\n")
        python.chmod(0o755)
        env = dict(os.environ, PATH=str(bindir) + os.pathsep + os.environ.get("PATH", ""))
        gui = subprocess.check_output(["/bin/sh", str(launcher)], env=env, text=True).splitlines()
        setup = subprocess.check_output(["/bin/sh", str(launcher), "--setup", "--game=a b"], env=env,
                                        text=True).splitlines()
        self.assertEqual(gui, [str(self.root / "launcher" / "gui.py")])
        self.assertEqual(setup, ["-u", str(self.root / "launcher" / "setup_game.py"), "--game=a b"])
        self.assertEqual(release.build_release.manifest(False)["prepare"]["program"], ["SonicSuperstarsLauncher"])
        self.assertEqual(release.build_release.manifest(False)["prepare"]["args"][0], "--setup")
        self.assertEqual(release.build_release.manifest(True)["prepare"]["program"], ["python/python.exe"])

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux release behavior")
    def test_linux_release_does_not_bundle_system_python(self):
        builder = release.build_release
        root = self.root / "source"
        root.mkdir()
        for name in builder.CORE:
            (root / name).write_text("")
        (root / "launcher").mkdir()
        for name in builder.LAUNCHER:
            (root / "launcher" / name).write_text("")
        (root / "tools" / "nxshader").mkdir(parents=True)
        (root / "runtime" / "nvn" / "vk" / "third_party" / "astcenc").mkdir(parents=True)
        (root / "runtime" / "nvn" / "vk" / "third_party" / "astcenc" / "LICENSE.txt").touch()
        (root / ".shaderdeps").mkdir()
        toolchain = self.root / "toolchain"
        (toolchain / "bin").mkdir(parents=True)
        (toolchain / "bin" / "gcc").touch()
        (toolchain / "LICENSE").touch()
        tools = self.root / "tools"
        tools.mkdir()
        for name in ("gcc", "g++", "ar"):
            (tools / name).touch()
        cc = str(tools / "gcc")
        python = Path(sys.executable).resolve()
        optimizer = str(tools / "spirv-opt")
        (tools / "spirv-opt").touch()
        def find_tool(name):
            return str(python) if name == "python3" else optimizer if name == "spirv-opt" else None
        def build_runtime(cc, output, *args, **kwargs):
            Path(output).touch()
        def write_assets(path):
            path.mkdir()
        def run_checked(command, **kwargs):
            if "-shared" in command:
                Path(command[command.index("-o") + 1]).touch()
            return ""
        with mock.patch.object(builder, "ROOT", root), \
             mock.patch.object(builder, "check_media_libraries"), \
             mock.patch.object(builder, "validate_python_executable") as validate, \
             mock.patch.object(builder, "copy_runtime_source"), \
             mock.patch.object(builder, "write_assets", side_effect=write_assets), \
             mock.patch.object(builder, "run_checked", side_effect=run_checked) as run, \
             mock.patch.object(builder.shutil, "which", side_effect=find_tool), \
             mock.patch.object(builder.switchrecomp, "find_cc", return_value=cc), \
             mock.patch.object(builder.switchrecomp, "build_runtime", side_effect=build_runtime):
            archive = builder.make_release(python, toolchain, self.root / "output")
        validate.assert_called_once_with(python)
        with tarfile.open(archive) as tar:
            names = tar.getnames()
            self.assertNotIn("SonicSuperstarsRecomp/python", names)
            self.assertIn("SonicSuperstarsRecomp/SonicSuperstarsLauncher", names)
            manifest = json.load(tar.extractfile("SonicSuperstarsRecomp/recomplauncher.json"))
        self.assertEqual(manifest["prepare"]["program"], ["SonicSuperstarsLauncher"])
        self.assertTrue(any(call.args[0][0] == str(python) for call in run.call_args_list))


if __name__ == "__main__":
    unittest.main()

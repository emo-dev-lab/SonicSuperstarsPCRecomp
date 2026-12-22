#!/usr/bin/env python3
# SwitchRecomp - Copyright 2026 MZ Labs
# Licensed under the GNU Affero General Public License v3.0; see LICENSE.txt and NOTICE.txt.

import json
from pathlib import Path
import sys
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
        python.mkdir()
        (python / "LICENSE.txt").touch()
        executable = python / ("python.exe" if sys.platform == "win32" else "bin/python3")
        executable.parent.mkdir(parents=True, exist_ok=True)
        executable.touch()
        if sys.platform == "win32":
            (python / "pythonw.exe").touch()
        toolchain = self.root / "gcc"
        toolchain.mkdir()
        output = self.root / "output"
        failure = mock.Mock(returncode=1, stderr="ModuleNotFoundError: No module named 'tkinter'")
        with mock.patch.object(release.build_release, "check_media_libraries"), \
             mock.patch.object(release.build_release.platform, "machine", return_value="x86_64"), \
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
        executable.touch()
        if sys.platform == "win32":
            (python / "pythonw.exe").touch()
        with mock.patch.object(release.build_release.subprocess, "run",
                               return_value=mock.Mock(returncode=0)) as run:
            rel = release.build_release.validate_python_distribution(python, sys.platform == "win32")
        self.assertEqual(python / rel, executable)
        self.assertEqual(run.call_args.args[0], [str(executable), "-I", "-c", "import tkinter, ctypes, zlib"])

    def test_project_python_is_selected_by_default_even_if_incomplete(self):
        with mock.patch.object(release, "ROOT", self.root):
            self.assertEqual(release.default_portable_python(), str(self.root / "python"))

    def test_clang_defaults_are_windows_only(self):
        with mock.patch.object(release, "ROOT", self.root):
            self.assertEqual(release.default_clang_paths(True),
                             (str(self.root / "clang"), str(self.root / "clang" / "notices")))
            self.assertEqual(release.default_clang_paths(False), ("", ""))

    def test_browse_rejects_python_missing_tkinter(self):
        window = mock.Mock()
        window.paths = {"python": mock.Mock()}
        with mock.patch.object(release.filedialog, "askdirectory", return_value=str(self.root)), \
             mock.patch.object(release.build_release, "validate_python_distribution",
                               side_effect=ValueError("Tkinter missing")), \
             mock.patch.object(release.messagebox, "showerror") as error:
            release.ReleaseManager.browse(window, "python", False)
        error.assert_called_once()
        window.paths["python"].set.assert_not_called()


if __name__ == "__main__":
    unittest.main()

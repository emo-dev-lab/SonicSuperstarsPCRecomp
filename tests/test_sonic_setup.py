#!/usr/bin/env python3
# SwitchRecomp - Copyright 2026 MZ Labs
# Licensed under the GNU Affero General Public License v3.0; see LICENSE.txt and NOTICE.txt.

import contextlib
from concurrent.futures import Future
import ctypes
import hashlib
import io
import os
from pathlib import Path
import queue
import struct
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "launcher"))
import setup_game
import build_release
import switchrecomp
import settings
import gui
import prerequisites
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import build_nvn
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "nxshader"))
import nxs_live
import nxs_offline
import nxs_front
import nxs_cache
import nxshader


class ShaderScaleReflectionTests(unittest.TestCase):
    def test_texture_and_image_indices_exclude_texture_arrays(self):
        resources = {
            "textures": [{"binding": 4, "array": 1}, {"binding": 8, "array": 1},
                         {"binding": 12, "array": 4}],
            "images": [{"binding": 5, "array": 1}, {"binding": 10, "array": 1}],
        }
        self.assertEqual(nxshader.R.scale_indices(resources), {
            ("tex", 4): 0, ("tex", 8): 1, ("img", 5): 2, ("img", 10): 3,
        })

    def test_reflection_preserves_resource_flags_and_scale_index(self):
        refl = nxshader.R
        module = mock.Mock()
        module.entry_points.return_value = []
        module.global_vars.return_value = [(1, refl.S.SC_UniformConstant, 10)]
        module.names = {1: "fp_t_cb2_100"}
        module.ins = []
        module.version = (1, 3)
        module.caps.return_value = []
        module.deco.side_effect = lambda var, decoration: [8] if decoration == refl.S.DecBinding else None
        texture = {"binding": 8, "type": 0, "format": 0, "handle": 0,
                   "cbuf_slot": 2, "array": 1, "separate": False, "flags": 2}
        with mock.patch.object(refl, "descriptor_of", return_value=("combined_image_sampler", 1, 1)):
            result = refl.reflect("key", "ps", module, {"textures": [texture]})
        metadata = result["bindings"][0]["nvn"]["translator"]
        self.assertEqual(metadata["scale_index"], 0)
        self.assertEqual(metadata["flags"], 2)

    def test_image_metadata_does_not_infer_missing_flags(self):
        refl = nxshader.R
        module = mock.Mock()
        module.entry_points.return_value = []
        module.global_vars.return_value = [(1, refl.S.SC_UniformConstant, 10)]
        module.names = {1: "fp_i_cb2_100"}
        module.ins = []
        module.version = (1, 3)
        module.caps.return_value = []
        module.deco.side_effect = lambda var, decoration: [8] if decoration == refl.S.DecBinding else None
        image = {"binding": 8, "type": 0, "format": 0, "handle": 0,
                 "cbuf_slot": 2, "array": 1, "separate": False}
        resources = {"textures": [{"binding": 4, "array": 1}], "images": [image]}
        with mock.patch.object(refl, "descriptor_of", return_value=("storage_image", 1, 1)):
            result = refl.reflect("key", "ps", module, resources)
        metadata = result["bindings"][0]["nvn"]["translator"]
        self.assertEqual(metadata["scale_index"], 1)
        self.assertNotIn("flags", metadata)


class SetupTests(unittest.TestCase):
    SUPPORTED_TITLE_IDS = (0x01008F701C074000, 0x0100086017A72000)

    @classmethod
    def _default_title_id(cls):
        if hasattr(setup_game, "TITLE_IDS") and setup_game.TITLE_IDS:
            return next(iter(setup_game.TITLE_IDS))
        if hasattr(setup_game, "TITLE_ID"):
            return setup_game.TITLE_ID
        return cls.SUPPORTED_TITLE_IDS[0]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.dump = self.root / "dump"
        (self.dump / "exefs").mkdir(parents=True)
        (self.dump / "romfs").mkdir()
        (self.dump / "exefs" / "main").write_bytes(b"NSO0")
        (self.dump / "romfs" / "test").write_bytes(b"data")
        npdm = bytearray(0x98)
        npdm[:4] = b"META"
        struct.pack_into("<I", npdm, 0x70, 0x80)
        npdm[0x80:0x84] = b"ACI0"
        struct.pack_into("<Q", npdm, 0x90, self._default_title_id())
        (self.dump / "exefs" / "main.npdm").write_bytes(npdm)
        self.release = self.root / "release"
        (self.release / "bin").mkdir(parents=True)
        runtime = "runtime_win64_win32.exe" if sys.platform == "win32" else "runtime_linux_x11"
        (self.release / "bin" / runtime).write_bytes(b"runtime")
        (self.release / "assets").mkdir()
        (self.release / "assets" / "launcher.png").write_bytes(b"icon")
        self.output = self.root / "data"

    def test_rejects_wrong_game_and_nested_output(self):
        npdm = self.dump / "exefs" / "main.npdm"
        data = bytearray(npdm.read_bytes())
        struct.pack_into("<Q", data, 0x90, 1)
        npdm.write_bytes(data)
        with self.assertRaisesRegex(ValueError, "not the supported"):
            setup_game.validate_dump(self.dump)

        for title_id in self.SUPPORTED_TITLE_IDS:
            with self.subTest(title_id=hex(title_id)):
                struct.pack_into("<Q", data, 0x90, title_id)
                npdm.write_bytes(data)
                setup_game.validate_dump(self.dump)
                with self.assertRaisesRegex(ValueError, "must be separate"):
                    setup_game.prepare(self.dump, self.dump / "output")

    def test_success_installs_only_after_build_and_sets_workarounds(self):
        def fake_build(cmd, stage):
            stage = Path(cmd[cmd.index("--outdir") + 1])
            exe, module = setup_game.game_paths(stage.parent)
            (stage / exe.name).write_bytes(b"exe")
            (stage / module.name).write_bytes(b"module")
            (stage / "Sonic Superstars_data" / "romfs").mkdir(parents=True)
            return 0

        with mock.patch.object(setup_game, "ROOT", self.release), \
             mock.patch.object(setup_game, "bundled_compiler", return_value=self.root / "gcc"), \
             mock.patch.object(setup_game, "set_windows_icon") as icon, \
             mock.patch.object(setup_game, "run_recompiler", side_effect=fake_build):
            setup_game.prepare(self.dump, self.output)
        self.assertTrue(setup_game.installed(self.output))
        ini = (self.output / "game" / "Sonic Superstars.ini").read_text()
        self.assertIn("sonic_map_base_lighting=1", ini)
        self.assertIn("sonic_texture_refresh=1", ini)
        self.assertEqual(icon.called, sys.platform == "win32")
        self.assertFalse((self.output / ".setup-lock").exists())

    def test_vulkan_defaults_only_when_available_and_opengl_can_be_forced(self):
        (self.release / "assets" / "vulkan-enabled").touch()
        def fake_build(cmd, stage):
            stage = Path(stage)
            exe, module = setup_game.game_paths(stage.parent)
            (stage / exe.name).write_bytes(b"exe")
            (stage / module.name).write_bytes(b"module")
            (stage / "Sonic Superstars_data" / "romfs").mkdir(parents=True)
            return 0
        with mock.patch.object(setup_game, "ROOT", self.release), \
             mock.patch.object(setup_game, "bundled_compiler", return_value=self.root / "gcc"), \
             mock.patch.object(setup_game, "set_windows_icon"), \
             mock.patch.object(setup_game, "require_vulkan_hardware") as gpu, \
             mock.patch.object(setup_game, "require_dotnet_10"), \
             mock.patch.object(setup_game, "run_recompiler", side_effect=fake_build), \
             contextlib.redirect_stdout(io.StringIO()):
            setup_game.prepare(self.dump, self.output)
            self.assertIn("renderer=vulkan", (self.output / "game" / "Sonic Superstars.ini").read_text())
            gpu.side_effect = setup_game.VulkanUnavailable("no GPU")
            fallback = self.root / "fallback"
            setup_game.prepare(self.dump, fallback)
            self.assertIn("renderer=opengl", (fallback / "game" / "Sonic Superstars.ini").read_text())
            gpu.reset_mock()
            forced = self.root / "forced"
            setup_game.prepare(self.dump, forced, renderer_mode="opengl")
            gpu.assert_not_called()
            self.assertIn("renderer=opengl", (forced / "game" / "Sonic Superstars.ini").read_text())

    def test_selected_optimization_and_jobs_reach_recompiler(self):
        def fake_build(cmd, stage):
            self.assertEqual(cmd[cmd.index("-O") + 1], "2")
            self.assertEqual(cmd[cmd.index("--jobs") + 1], "7")
            return 1

        with mock.patch.object(setup_game, "ROOT", self.release), \
             mock.patch.object(setup_game, "bundled_compiler", return_value=self.root / "gcc"), \
             mock.patch.object(setup_game, "run_recompiler", side_effect=fake_build), \
             contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, "Recompilation failed"):
                setup_game.prepare(self.dump, self.output, "optimized", 7)

    def test_default_jobs_and_invalid_values(self):
        with mock.patch.object(setup_game.os, "cpu_count", return_value=20):
            self.assertEqual(setup_game.default_jobs(), 12)
        with mock.patch.object(setup_game.os, "cpu_count", return_value=2):
            self.assertEqual(setup_game.default_jobs(), 2)
        for value in ("0", "-1", "invalid"):
            with self.subTest(value=value), self.assertRaises(setup_game.argparse.ArgumentTypeError):
                setup_game.positive_jobs(value)

    def test_default_build_passes_fast_optimization_and_jobs(self):
        def fake_build(cmd, stage):
            self.assertEqual(cmd[cmd.index("-O") + 1], "1")
            self.assertEqual(cmd[cmd.index("--jobs") + 1], "12")
            return 1

        with mock.patch.object(setup_game, "ROOT", self.release), \
             mock.patch.object(setup_game.os, "cpu_count", return_value=20), \
             mock.patch.object(setup_game, "bundled_compiler", return_value=self.root / "gcc"), \
             mock.patch.object(setup_game, "run_recompiler", side_effect=fake_build), \
             contextlib.redirect_stdout(io.StringIO()), \
             self.assertRaisesRegex(RuntimeError, "Recompilation failed"):
            setup_game.prepare(self.dump, self.output)

    def test_experimental_clang_is_used_for_fast_chunks(self):
        clang = self.release / "clang" / "bin" / "clang.exe"
        clang.parent.mkdir(parents=True)
        clang.touch()
        (self.release / "bin" / "runtime_win64_win32.exe").touch()

        def fake_build(cmd, stage):
            self.assertEqual(cmd[cmd.index("-O") + 1], "1")
            self.assertEqual(cmd[cmd.index("--clang-cc") + 1], str(clang))
            return 1

        with mock.patch.object(setup_game, "ROOT", self.release), \
             mock.patch.object(setup_game.sys, "platform", "win32"), \
             mock.patch.object(setup_game.shutil, "which", return_value=None), \
             mock.patch.object(setup_game, "bundled_compiler", return_value=self.root / "gcc"), \
             mock.patch.object(setup_game, "run_recompiler", side_effect=fake_build), \
             contextlib.redirect_stdout(io.StringIO()), \
             self.assertRaisesRegex(RuntimeError, "Recompilation failed"):
            setup_game.prepare(self.dump, self.output, "clang", 4)

    def test_missing_experimental_compiler_is_reported_before_setup(self):
        with mock.patch.object(setup_game, "ROOT", self.release), \
             mock.patch.object(setup_game, "bundled_compiler", return_value=self.root / "gcc"), \
             mock.patch.object(setup_game, "find_clang", return_value=None), \
             self.assertRaisesRegex(RuntimeError, "Clang was not found"):
            setup_game.prepare(self.dump, self.output, "clang", 4)
        self.assertFalse(self.output.exists())

    def test_linux_clang_selection_reaches_recompiler(self):
        (self.release / "bin" / "runtime_linux_x11").touch()
        clang = self.root / "clang"
        def fake_build(cmd, stage):
            self.assertEqual(cmd[cmd.index("--clang-cc") + 1], str(clang))
            self.assertEqual(cmd[cmd.index("-O") + 1], "1")
            return 1
        with mock.patch.object(setup_game, "ROOT", self.release), \
             mock.patch.object(setup_game.sys, "platform", "linux"), \
             mock.patch.object(setup_game, "bundled_compiler", return_value=self.root / "gcc"), \
             mock.patch.object(setup_game, "find_clang", return_value=clang), \
             mock.patch.object(setup_game, "run_recompiler", side_effect=fake_build), \
             contextlib.redirect_stdout(io.StringIO()), \
             self.assertRaisesRegex(RuntimeError, "Recompilation failed"):
            setup_game.prepare(self.dump, self.output, "clang", 4)

    def test_failure_does_not_replace_existing_install(self):
        game = self.output / "game"
        game.mkdir(parents=True)
        sentinel = game / "save"
        sentinel.write_bytes(b"keep")
        with mock.patch.object(setup_game, "ROOT", self.release), \
             mock.patch.object(setup_game, "bundled_compiler", return_value=self.root / "gcc"), \
             mock.patch.object(setup_game, "run_recompiler") as run:
            with self.assertRaisesRegex(RuntimeError, "already exists"):
                setup_game.prepare(self.dump, self.output)
        run.assert_not_called()
        self.assertEqual(sentinel.read_bytes(), b"keep")

    def test_failed_build_never_creates_ready_marker(self):
        with mock.patch.object(setup_game, "ROOT", self.release), \
             mock.patch.object(setup_game, "bundled_compiler", return_value=self.root / "gcc"), \
             mock.patch.object(setup_game, "run_recompiler", return_value=4), \
             contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, "Recompilation failed"):
                setup_game.prepare(self.dump, self.output)
        self.assertFalse(setup_game.installed(self.output))
        self.assertFalse((self.output / ".setup-lock").exists())

    def test_recompiler_streams_output_and_failure_to_log(self):
        cmd = [sys.executable, "-c",
               "import sys; print('progress', flush=True); print('compiler failed', file=sys.stderr); sys.exit(4)"]
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = setup_game.run_recompiler(cmd, self.root)
        self.assertEqual(code, 4)
        self.assertIn("progress", output.getvalue())
        self.assertIn("compiler failed", output.getvalue())
        self.assertEqual((self.root / "setup.log").read_text(encoding="utf-8"), output.getvalue())

    def test_setup_surfaces_real_child_failure_and_keeps_log(self):
        (self.release / "switchrecomp.py").write_text(
            "import sys\nprint('compiling', flush=True)\n"
            "print('specific compiler failure', file=sys.stderr, flush=True)\nsys.exit(1)\n",
            encoding="utf-8")
        output = io.StringIO()
        with mock.patch.object(setup_game, "ROOT", self.release), \
             mock.patch.object(setup_game, "bundled_compiler", return_value=self.root / "gcc"), \
             contextlib.redirect_stdout(output):
            with self.assertRaisesRegex(RuntimeError, "Setup log and partial files"):
                setup_game.prepare(self.dump, self.output)
        stages = list(self.output.glob(".sonic-build-*"))
        self.assertEqual(len(stages), 1)
        self.assertIn("specific compiler failure", output.getvalue())
        self.assertIn("specific compiler failure", (stages[0] / "setup.log").read_text(encoding="utf-8"))
        self.assertFalse(setup_game.installed(self.output))

    @unittest.skipUnless(sys.platform == "win32", "Windows GUI process test")
    def test_nested_windowless_python_forwards_child_output(self):
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        if not pythonw.is_file():
            self.skipTest("pythonw.exe is unavailable")
        script = ("import sys; sys.path.insert(0, %r); import setup_game; "
                  "sys.exit(setup_game.run_recompiler([sys.executable, '-c', "
                  "\"import sys; print('nested progress'); print('nested error', file=sys.stderr); sys.exit(3)\"], "
                  "setup_game.Path(%r)))") % (str(Path(setup_game.__file__).parent), str(self.root))
        result = subprocess.run([str(pythonw), "-u", "-c", script], capture_output=True, text=True,
                                creationflags=subprocess.CREATE_NO_WINDOW, timeout=30)
        self.assertEqual(result.returncode, 3)
        self.assertIn("nested progress", result.stdout)
        self.assertIn("nested error", result.stdout)


class ReleaseTests(unittest.TestCase):
    def test_clang_uses_gcc_sysroot_and_rejects_missing_headers(self):
        with tempfile.TemporaryDirectory() as tmp:
            include = Path(tmp) / "usr" / "include"
            include.mkdir(parents=True)
            with mock.patch.object(switchrecomp.subprocess, "run",
                                   return_value=mock.Mock(returncode=0, stdout=tmp + "\n", stderr="")):
                with self.assertRaisesRegex(ValueError, "sysroot"):
                    switchrecomp.clang_mingw_flags("gcc")
                (include / "string.h").touch()
                flags = switchrecomp.clang_mingw_flags("gcc")
                self.assertIn("--sysroot=" + tmp, flags)
                self.assertEqual(flags[flags.index("-isystem") + 1], str(include))

    def test_clang_uses_relocatable_mingw_headers_when_sysroot_is_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gcc = root / "bin" / "gcc.exe"
            include = root / "x86_64-w64-mingw32" / "include"
            include.mkdir(parents=True)
            (include / "string.h").touch()
            results = [mock.Mock(returncode=0, stdout="", stderr=""),
                       mock.Mock(returncode=0, stdout="x86_64-w64-mingw32\n", stderr="")]
            with mock.patch.object(switchrecomp.subprocess, "run", side_effect=results):
                flags = switchrecomp.clang_mingw_flags(str(gcc))
            self.assertEqual(flags, ["--target=x86_64-w64-windows-gnu", "-isystem", str(include)])

    def test_clang_rejects_non_mingw_compiler_without_sysroot(self):
        results = [mock.Mock(returncode=0, stdout="", stderr=""),
                   mock.Mock(returncode=0, stdout="x86_64-linux-gnu\n", stderr="")]
        with mock.patch.object(switchrecomp.subprocess, "run", side_effect=results), \
             self.assertRaisesRegex(ValueError, "MinGW target"):
            switchrecomp.clang_mingw_flags("gcc")

    def test_translated_chunks_use_separate_compiler_and_cache_signature(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            module, chunk = path / "module.c", path / "code_000.c"
            module.touch()
            chunk.touch()

            def fake_cc(cmd, compiler):
                Path(cmd[-1]).touch()
                return None

            with mock.patch.object(switchrecomp, "run_cc", side_effect=fake_cc) as run:
                first = switchrecomp.compile_all([str(module), str(chunk)], "gcc", "1", tmp, True, 1,
                                                  lambda message: None, chunk_cc="clang", chunk_flags=["--target=test"])
                self.assertEqual(run.call_args_list[0].args[1], "gcc")
                self.assertEqual(run.call_args_list[1].args[1], "clang")
                self.assertIn("--target=test", run.call_args_list[1].args[0])
                run.reset_mock()
                second = switchrecomp.compile_all([str(module), str(chunk)], "gcc", "1", tmp, True, 1,
                                                   lambda message: None, chunk_cc="clang", chunk_flags=["--target=other"])
                self.assertEqual(run.call_count, 1)
                self.assertEqual(first[0], second[0])
                self.assertNotEqual(first[1], second[1])

    @unittest.skipUnless(sys.platform == "win32", "Windows compiler process test")
    def test_compiler_runs_without_console_and_reports_failure(self):
        with mock.patch.object(switchrecomp.subprocess, "run",
                               return_value=mock.Mock(returncode=1, stderr="compiler error", stdout="")) as run:
            self.assertEqual(switchrecomp.run_cc(["gcc"], "gcc"), "compiler error")
        self.assertEqual(run.call_args.kwargs["creationflags"], subprocess.CREATE_NO_WINDOW)

    def test_release_scan_rejects_game_and_key_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("romfs", "prod.keys", "Sonic Superstars_code.dll"):
                item = root / name
                item.touch()
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, "Refusing to package"):
                    build_release.scan_release(root)
                item.unlink()

    def test_release_requires_all_media_libraries(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(build_release, "ROOT", Path(tmp)):
            with self.assertRaisesRegex(ValueError, "OpenH264, Opus, VP9"):
                build_release.check_media_libraries(False)
            for name in ("oh264/lin/libopenh264.a", "opus/lin/libopus.a", "vp9/lin/libvpx.a"):
                path = Path(tmp) / "runtime" / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
            build_release.check_media_libraries(False)

    def test_dependency_links_cannot_escape_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "bundle"
            root.mkdir()
            target = Path(tmp) / "outside"
            target.mkdir()
            link = root / "link"
            if sys.platform == "win32":
                result = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                                        capture_output=True)
                if result.returncode:
                    self.skipTest("Creating a junction is unavailable.")
            else:
                link.symlink_to(target, target_is_directory=True)
            try:
                with self.assertRaises(ValueError):
                    build_release.check_links(root)
            finally:
                if sys.platform == "win32":
                    link.rmdir()
                else:
                    link.unlink()


class SettingsTests(unittest.TestCase):
    def test_resolution_choices_preserve_existing_custom_scale(self):
        options, selected = settings.resolution_options("0.75")
        self.assertEqual(options[selected], "0.75")
        options, selected = settings.resolution_options("2.0")
        self.assertEqual(selected, "2x")
        self.assertEqual(options[selected], "2")
        options, selected = settings.resolution_options("3.0")
        self.assertEqual(selected, "3x")
        self.assertEqual(options[selected], "3")
        self.assertEqual(settings.resolution_options("4")[1], "4x")
        with self.assertRaisesRegex(ValueError, "Invalid resolution"):
            settings.resolution_options("nan")

    def test_vulkan_allows_scale_selection_and_warns_it_is_experimental(self):
        window = mock.Mock()
        window.variables = {"renderer": mock.Mock()}
        window.variables["renderer"].get.return_value = "Vulkan"
        settings.SettingsWindow.update_resolution_availability(window)
        window.resolution_choice.configure.assert_called_with(state="readonly")
        note = window.resolution_note.configure.call_args.kwargs["text"]
        self.assertIn("experimental", note)
        self.assertIn("native resolution", note)
        self.assertIn("OpenGL scale", note)
        window.variables["renderer"].get.return_value = "OpenGL"
        settings.SettingsWindow.update_resolution_availability(window)
        window.resolution_choice.configure.assert_called_with(state="readonly")

    def test_vulkan_scale_selection_is_saved(self):
        window = mock.Mock()
        values = {"resolution": "2x", "language": "English (US)", "renderer": "Vulkan", "fps_limit": "60"}
        values.update({key: default for _, key, default in settings.KEYS})
        values.update({key: label for _, key, label in settings.PAD})
        window.variables = {key: mock.Mock(**{"get.return_value": value}) for key, value in values.items()}
        window.resolution_choices = settings.RESOLUTION_SCALES
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "assets").mkdir()
            (root / "assets" / "vulkan-enabled").touch()
            window.path = root / "game.ini"
            window.path.write_text("renderer=opengl\nresolution=1\n", encoding="utf-8")
            with mock.patch.object(settings, "ROOT", root), mock.patch.object(settings, "require_dotnet_10"):
                settings.SettingsWindow.save(window)
            saved = settings.ini_values(window.path.read_text(encoding="utf-8"))
        self.assertEqual(saved["renderer"], "vulkan")
        self.assertEqual(saved["resolution"], "2")
        window.destroy.assert_called_once()


class PrerequisiteTests(unittest.TestCase):
    def test_vulkan_probe_rejects_software_devices(self):
        lib = mock.Mock()
        version = (1 << 22) | (3 << 12)
        def set_version(pointer):
            ctypes.cast(pointer, ctypes.POINTER(ctypes.c_uint32))[0] = version
            return 0
        def create(info, allocator, pointer):
            ctypes.cast(pointer, ctypes.POINTER(ctypes.c_void_p))[0] = 123
            return 0
        def devices(instance, count, output):
            ctypes.cast(count, ctypes.POINTER(ctypes.c_uint32))[0] = 1
            if output is not None:
                output[0] = 456
            return 0
        def properties(device, buffer):
            props = ctypes.cast(buffer, ctypes.POINTER(prerequisites._PropertiesPrefix)).contents
            props.apiVersion = version
            props.deviceType = device_type[0]
            props.deviceName = b"Test GPU"
        def queues(device, count, output):
            ctypes.cast(count, ctypes.POINTER(ctypes.c_uint32))[0] = 1
            if output is not None:
                output[0].queueFlags = 3
                output[0].queueCount = 1
        lib.vkEnumerateInstanceVersion.side_effect = set_version
        lib.vkCreateInstance.side_effect = create
        lib.vkEnumeratePhysicalDevices.side_effect = devices
        lib.vkGetPhysicalDeviceProperties.side_effect = properties
        lib.vkGetPhysicalDeviceQueueFamilyProperties.side_effect = queues
        device_type = [4]
        factory = "WinDLL" if sys.platform == "win32" else "CDLL"
        with mock.patch.object(prerequisites.ctypes, factory, return_value=lib):
            with self.assertRaisesRegex(prerequisites.VulkanUnavailable, "No Vulkan"):
                prerequisites.require_vulkan_hardware()
            device_type[0] = 2
            self.assertEqual(prerequisites.require_vulkan_hardware(), "Test GPU")
        self.assertEqual(lib.vkDestroyInstance.call_count, 2)

    def test_linux_families_use_versioned_runtime_and_clang_packages(self):
        with tempfile.TemporaryDirectory() as tmp:
            release = Path(tmp) / "os-release"
            for content, family in (('ID=cachyos\nID_LIKE=arch\n', "arch"),
                                    ('ID=ubuntu\nID_LIKE=debian\n', "debian")):
                release.write_text(content, encoding="utf-8")
                self.assertEqual(prerequisites.linux_family(release), family)
                with mock.patch.object(prerequisites.sys, "platform", "linux"), \
                     mock.patch.object(prerequisites, "linux_family", return_value=family), \
                     mock.patch.object(prerequisites.shutil, "which", side_effect=lambda name: "/usr/bin/" + name):
                    self.assertEqual(prerequisites.install_command("dotnet")[-1], "dotnet-runtime-10.0")
                    self.assertEqual(prerequisites.install_command("clang")[-1], "clang")

    def test_declining_clang_install_runs_no_process(self):
        window = mock.Mock()
        window.process = None
        with mock.patch.object(gui, "install_command", return_value=["package-manager", "install", "clang"]), \
             mock.patch.object(gui.messagebox, "askyesno", return_value=False), \
             mock.patch.object(gui.subprocess, "Popen") as process:
            self.assertFalse(gui.Launcher.install_dependency(window, "clang", mock.Mock()))
        process.assert_not_called()

    def test_unavailable_vulkan_requires_explicit_opengl_fallback(self):
        window = mock.Mock()
        window.setup_vulkan_checked = False
        window.setup_force_opengl = False
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "assets").mkdir()
            (root / "assets" / "vulkan-enabled").touch()
            with mock.patch.object(gui, "ROOT", root), \
                 mock.patch.object(gui, "require_vulkan_hardware",
                                   side_effect=prerequisites.VulkanUnavailable("no GPU")), \
                 mock.patch.object(gui.messagebox, "askyesno", return_value=True):
                self.assertTrue(gui.Launcher.check_setup_vulkan(window))
        self.assertTrue(window.setup_force_opengl)

    def test_available_vulkan_does_not_force_opengl(self):
        window = mock.Mock()
        window.setup_vulkan_checked = False
        window.setup_force_opengl = False
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "assets").mkdir()
            (root / "assets" / "vulkan-enabled").touch()
            with mock.patch.object(gui, "ROOT", root), \
                 mock.patch.object(gui, "require_vulkan_hardware"), \
                 mock.patch.object(gui, "require_dotnet_10"), \
                 mock.patch.object(gui.messagebox, "askyesno") as prompt:
                self.assertTrue(gui.Launcher.check_setup_vulkan(window))
            prompt.assert_not_called()
        self.assertFalse(window.setup_force_opengl)

    def test_refusing_opengl_fallback_stops_setup(self):
        window = mock.Mock()
        window.setup_vulkan_checked = False
        window.setup_force_opengl = False
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "assets").mkdir()
            (root / "assets" / "vulkan-enabled").touch()
            with mock.patch.object(gui, "ROOT", root), \
                 mock.patch.object(gui, "require_vulkan_hardware",
                                   side_effect=prerequisites.VulkanUnavailable("no GPU")), \
                 mock.patch.object(gui.messagebox, "askyesno", return_value=False):
                self.assertFalse(gui.Launcher.check_setup_vulkan(window))
        self.assertFalse(window.setup_vulkan_checked)
        self.assertFalse(window.setup_force_opengl)

    def test_dotnet_install_resumes_only_after_successful_verification(self):
        for exit_code in (0, 1):
            with self.subTest(exit_code=exit_code):
                window = mock.Mock()
                window.messages = queue.Queue()
                window.messages.put(("dependency_done", exit_code))
                window.dependency_package = "dotnet"
                callback = window.dependency_callback = mock.Mock()
                with mock.patch.object(gui, "require_dotnet_10") as check, \
                     mock.patch.object(gui.messagebox, "showerror") as error:
                    gui.Launcher.poll(window)
                if exit_code:
                    check.assert_not_called()
                    callback.assert_not_called()
                    error.assert_called_once()
                else:
                    check.assert_called_once()
                    callback.assert_called_once()
                    error.assert_not_called()

    def test_settings_offer_dotnet_without_saving_vulkan(self):
        window = mock.Mock()
        window.variables = {key: mock.Mock(**{"get.return_value": value}) for key, value in {
            "resolution": "Native (1x)", "language": "English (US)", "renderer": "Vulkan",
        }.items()}
        window.resolution_choices = settings.RESOLUTION_SCALES
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "assets").mkdir()
            (root / "assets" / "vulkan-enabled").touch()
            with mock.patch.object(settings, "ROOT", root), \
                 mock.patch.object(settings, "require_dotnet_10",
                                   side_effect=prerequisites.DotnetUnavailable("missing")), \
                 mock.patch.object(settings, "save_ini") as save:
                settings.SettingsWindow.save(window)
        window.owner.install_dependency.assert_called_once_with("dotnet", window.retry_save)
        save.assert_not_called()
        window.destroy.assert_not_called()

    def test_removed_software_renderer_can_be_changed_in_settings(self):
        window = mock.Mock()
        window.values = {"renderer": "software"}
        self.assertEqual(settings.SettingsWindow.renderer_label(window), "OpenGL")
        self.assertEqual(set(settings.RENDERERS.values()), {"opengl", "vulkan"})

    def test_vulkan_requires_net_10_runtime(self):
        with mock.patch.object(prerequisites, "find_dotnet", return_value=None):
            with self.assertRaisesRegex(ValueError, ".NET 10"):
                settings.require_dotnet_10()
        with mock.patch.object(prerequisites, "find_dotnet", return_value="dotnet"), \
             mock.patch.object(prerequisites.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=0, stdout="Microsoft.NETCore.App 9.0.1\n", stderr="")
            with self.assertRaisesRegex(ValueError, ".NET 10"):
                settings.require_dotnet_10()
            run.return_value.stdout += "Microsoft.NETCore.App 10.0.1\n"
            settings.require_dotnet_10()

    def test_save_preserves_unrelated_values_and_updates_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "game.ini"
            path.write_text("; keep comment\n[Graphics]\nresolution=1\nunknown=keep\nresolution=2\n", encoding="utf-8")
            settings.save_ini(path, {"resolution": "1.5", "pad_a": "1"})
            result = path.read_text(encoding="utf-8")
            self.assertIn("; keep comment", result)
            self.assertIn("unknown=keep", result)
            self.assertEqual(result.count("resolution=1.5"), 2)
            self.assertEqual(settings.ini_values(result)["pad_a"], "1")


class ProgressTests(unittest.TestCase):
    def test_selected_background_is_saved_and_displayed(self):
        window = mock.Mock()
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "welcome.png")
            with mock.patch.object(gui, "DATA", Path(tmp)), \
                 mock.patch.object(gui.filedialog, "askopenfilename", return_value=path), \
                 mock.patch.object(gui.tk, "PhotoImage") as image:
                gui.Launcher.choose_background(window)
            self.assertEqual((Path(tmp) / "launcher-background.txt").read_text(encoding="utf-8"), path)
            self.assertIs(window.hero_source, image.return_value)
            window.draw_hero.assert_called_once_with()

    def test_unavailable_saved_background_is_reported(self):
        window = mock.Mock()
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "launcher-background.txt").write_text("missing.png", encoding="utf-8")
            with mock.patch.object(gui, "DATA", Path(tmp)), \
                 mock.patch.object(gui.tk, "PhotoImage", side_effect=gui.tk.TclError("missing image")):
                gui.Launcher.load_background(window)
        self.assertIn("Background unavailable", window.background_note.set.call_args.args[0])

    def test_background_restores_after_launcher_restart(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(gui, "DATA", Path(tmp)):
            try:
                window = gui.Launcher()
            except gui.tk.TclError as exc:
                self.skipTest("GUI display unavailable: " + str(exc))
            try:
                path = Path(tmp) / "welcome.png"
                image = gui.tk.PhotoImage(master=window, width=8, height=6)
                image.write(str(path), format="png")
                with mock.patch.object(gui.filedialog, "askopenfilename", return_value=str(path)):
                    window.choose_background()
                window.show_page("play")
                window.update()
                self.assertEqual(window.hero_source.width(), 8)
            finally:
                window.destroy()
            restored = gui.Launcher()
            try:
                self.assertEqual(restored.hero_source.width(), 8)
                self.assertEqual(restored.hero_source.height(), 6)
            finally:
                restored.destroy()

    def test_launcher_selects_clang_and_labels_compiler_options(self):
        try:
            window = gui.Launcher()
        except gui.tk.TclError as exc:
            self.skipTest("GUI display unavailable: " + str(exc))
        window.withdraw()
        self.addCleanup(window.destroy)
        pending = [window]
        labels = []
        while pending:
            widget = pending.pop()
            pending.extend(widget.winfo_children())
            if isinstance(widget, gui.tk.Radiobutton):
                labels.append(widget.cget("text"))
        self.assertEqual(window.compiler.get(), "clang")
        self.assertIn("Faster install (Clang-O1)", labels)
        self.assertNotIn("Experimental faster install (Clang -O1)", labels)

    def test_compiler_and_threads_fit_at_minimum_and_expand(self):
        try:
            window = gui.Launcher()
        except gui.tk.TclError as exc:
            self.skipTest("GUI display unavailable: " + str(exc))
        self.addCleanup(window.destroy)
        window.show_page("files")
        widths = []
        for size in ("720x540", "1200x720"):
            window.geometry(size)
            window.update()
            pending, controls = [window], []
            while pending:
                widget = pending.pop()
                pending.extend(widget.winfo_children())
                if isinstance(widget, gui.tk.Radiobutton) or isinstance(widget, gui.ttk.Spinbox):
                    controls.append(widget)
                    self.assertLessEqual(widget.winfo_rootx() + widget.winfo_width(),
                                         window.winfo_rootx() + window.winfo_width())
                    self.assertLessEqual(widget.winfo_rooty() + widget.winfo_height(),
                                         window.winfo_rooty() + window.winfo_height())
            self.assertEqual(len(controls), 4)
            widths.append(next(w.winfo_width() for w in controls if isinstance(w, gui.tk.Radiobutton)))
        self.assertGreater(widths[1], widths[0])

    def test_elapsed_time_uses_monotonic_clock_and_keeps_hours(self):
        self.assertEqual(gui.format_elapsed(3661.9), "01:01:01")
        window = mock.Mock()
        window.install_started = 100.0
        with mock.patch.object(gui.time, "monotonic", return_value=166.9):
            gui.Launcher.update_elapsed(window)
        window.elapsed_text.set.assert_called_once_with("Elapsed time: 00:01:06")

    def test_setup_progress_reports_stage_and_real_counts(self):
        self.assertEqual(gui.parse_progress("  C generated: 21/1176 chunks (1s)\n"),
                         ("Generating C", 21, 1176))
        self.assertEqual(gui.parse_progress("  compiled 250/1177 (123s)\n"),
                         ("Compiling", 250, 1177))
        self.assertEqual(gui.parse_progress("Linking Sonic Superstars_code.dll ..."),
                         ("Linking", None, None))
        self.assertEqual(gui.parse_progress("Scanning shader assets: 1/5"),
                         ("Scanning shader assets", 1, 5))
        self.assertEqual(gui.parse_progress("Precompiling shaders: 12/50"),
                         ("Precompiling shaders", 12, 50))
        self.assertIsNone(gui.parse_progress("  compiled 5/0 (1s)"))
        self.assertIsNone(gui.parse_progress("  compiled 12/10 (1s)"))

    def test_completed_install_offers_shader_preparation(self):
        window = mock.Mock()
        window.messages = queue.Queue()
        window.messages.put(("done", 0))
        gui.Launcher.poll(window)
        window.offer_shader_preparation.assert_called_once()
        self.assertIsNone(window.install_started)

    def test_declined_shader_preparation_does_not_start(self):
        window = mock.Mock()
        window.process = None
        with mock.patch.object(gui, "installed", return_value=True), \
             mock.patch.object(gui.messagebox, "askyesno", return_value=False):
            gui.Launcher.offer_shader_preparation(window)
        window.prepare_shaders.assert_not_called()
        self.assertIsNone(window.install_started)

    def test_accepted_shader_preparation_starts_worker(self):
        window = mock.Mock()
        window.process = None
        with mock.patch.object(gui, "installed", return_value=True), \
             mock.patch.object(gui.messagebox, "askyesno", return_value=True):
            gui.Launcher.offer_shader_preparation(window)
        window.prepare_shaders.assert_called_once_with()

    def test_cancel_shader_preparation_signals_worker(self):
        with tempfile.TemporaryDirectory() as tmp:
            window = mock.Mock()
            window.shader_work = types.SimpleNamespace(name=tmp)
            gui.Launcher.cancel_shader_preparation(window)
            self.assertTrue((Path(tmp) / "cancel").is_file())
            window.cancel_shader_button.configure.assert_called_once_with(state="disabled")

    def test_shader_preparation_rejects_invalid_thread_count(self):
        window = mock.Mock()
        window.process = None
        window.jobs.get.return_value = "0"
        with mock.patch.object(gui, "installed", return_value=True), \
             mock.patch.object(gui.messagebox, "showerror") as error, \
             mock.patch.object(gui, "require_dotnet_10") as check:
            gui.Launcher.prepare_shaders(window)
        error.assert_called_once()
        check.assert_not_called()
        self.assertIsNone(window.process)

    def test_out_of_order_compilation_progress_does_not_move_backwards(self):
        window = mock.Mock()
        window.progress_stage = None
        window.progress = {"mode": "determinate", "value": 0}
        window.progress_text = mock.Mock()
        class FakeProgress(dict):
            def stop(self): pass
            def start(self, interval): pass
            def configure(self, **kwargs): self.update(kwargs)
        window.progress = FakeProgress(window.progress)
        gui.Launcher.update_progress(window, "compiled 20/100")
        gui.Launcher.update_progress(window, "compiled 10/100")
        self.assertEqual(window.progress["value"], 20)
        self.assertEqual(window.progress_text.set.call_args.args[0], "Compiling: 20 / 100 (20.0%)")


class ShaderTranslatorTests(unittest.TestCase):
    @staticmethod
    def synthetic_shader():
        control = bytearray(nxs_offline.CONTROL_SIZE)
        control[:4] = nxs_offline.CONTROL_MAGIC
        struct.pack_into("<I", control, 0x20, len(control))
        code = bytearray(0x100)
        code[:4] = nxs_offline.CODE_MAGIC[0]
        struct.pack_into("<I", code, 0x30, 1 << 10)
        struct.pack_into("<I", control, 0x704, len(code))
        return bytes(control), bytes(code)

    def test_offline_records_match_runtime_key_and_validate_bounds(self):
        control, code = self.synthetic_shader()
        records = list(nxs_offline.shader_records(b"prefix" + control + code))
        self.assertEqual(len(records), 1)
        key, stage, found_control, found_code = records[0]
        self.assertEqual(key, hashlib.sha256(control + code).digest()[:8].hex())
        self.assertEqual((stage, found_control, found_code), ("vs", control, code))
        self.assertEqual(list(nxs_offline.shader_records(control + code[:-1])), [])

    def test_offline_reads_segmented_programs_and_skips_non_console_entries(self):
        control, code = self.synthetic_shader()
        payload = control + code
        entry = bytearray(32)
        struct.pack_into("<ii", entry, 0, 202012090, 26)
        struct.pack_into("<i", entry, 28, len(payload))
        entry.extend(payload)
        other = bytearray(entry)
        struct.pack_into("<i", other, 4, 3)
        segment = bytes(entry + other)
        table = struct.pack("<I", 2) + struct.pack("<III", 0, len(entry), 1) + \
                struct.pack("<III", len(entry), len(other), 1)
        blob = table + segment
        shader = types.SimpleNamespace(compressedBlob=blob, platforms=[19], offsets=[[0, len(table)]],
                                       compressedLengths=[[len(table), len(segment)]],
                                       decompressedLengths=[[len(table), len(segment)]])
        unity = types.ModuleType("UnityPy")
        helpers = types.ModuleType("UnityPy.helpers")
        helpers.CompressionHelper = types.SimpleNamespace(decompress_lz4=lambda data, size: data)
        with mock.patch.dict(sys.modules, {"UnityPy": unity, "UnityPy.helpers": helpers}):
            programs = list(nxs_offline.shader_programs(shader))
            shader.offsets = []
            with self.assertRaisesRegex(ValueError, "platform tables"):
                list(nxs_offline.shader_programs(shader))
        self.assertEqual(programs, [(payload, None)])
        with self.assertRaisesRegex(ValueError, "exceeds"):
            nxs_offline.program_code(entry[:-1])

    def test_offline_reads_compute_kernel_variants(self):
        first = types.SimpleNamespace(code=b"one")
        second = types.SimpleNamespace(code=b"two")
        parent = types.SimpleNamespace(uniqueVariants=[first], variantMap=[("", second)])
        shader = types.SimpleNamespace(variants=[types.SimpleNamespace(kernels=[parent])])
        self.assertEqual(list(nxs_offline.compute_programs(shader)), [b"one", b"two"])

    def test_offline_preparation_caches_and_reuses_discovered_shader(self):
        control, code = self.synthetic_shader()
        with tempfile.TemporaryDirectory() as tmp:
            game = Path(tmp) / "game"
            data = game / "Sonic Superstars_data" / "romfs" / "Data"
            data.mkdir(parents=True)
            (data / "test.assets").touch()
            obj = types.SimpleNamespace(type=types.SimpleNamespace(name="Shader"), read=lambda: object())
            unity = types.SimpleNamespace(load=lambda path: types.SimpleNamespace(objects=[obj]))
            calls = []

            class FakeBuilder:
                def __init__(self, corpus, cache, translator, work, validate, require_int_analysis):
                    if not require_int_analysis:
                        raise AssertionError("Offline preparation requires integer-input analysis")
                    self.corpus, self.cache, self.chain = corpus, cache, "test-chain"
                    self.notes = {}

                def make(self, keys):
                    calls.extend(keys)
                    for key in keys:
                        self.corpus.record(key)
                        self.cache.publish(key, bytes(20), {"cache": {"chain": self.chain}})
                    return {key: {"status": "ok"} for key in keys}

            with mock.patch.dict(sys.modules, {"UnityPy": unity}), \
                 mock.patch.object(nxs_offline, "shader_programs", side_effect=lambda shader: [(control + code, None)]), \
                 mock.patch.object(nxs_offline.nxshader, "vk_tool", return_value="spirv-opt"), \
                 mock.patch.object(nxs_offline.subprocess, "run", return_value=mock.Mock(returncode=0)), \
                 mock.patch.object(nxs_offline.nxs_front, "Translator"), \
                 mock.patch.object(nxs_offline.nxshader, "Builder", FakeBuilder), \
                 contextlib.redirect_stdout(io.StringIO()):
                nxs_offline.precompile(game, jobs=1)
                nxs_offline.precompile(game, jobs=1)
            key = hashlib.sha256(control + code).digest()[:8].hex()
            self.assertEqual(calls, [key])
            self.assertTrue((game / "Sonic Superstars_nvn" / "cache" / "vk" / (key + ".spv")).is_file())

    def test_failed_vertex_analysis_is_not_published_by_offline_preparation(self):
        corpus, cache, translator = mock.Mock(), mock.Mock(), mock.Mock()
        corpus.record.return_value = ("vs.bin", b"record")
        corpus.facts = {}
        cache.xlate_get.return_value = (b"spv", {})
        translator.id = "test"
        with mock.patch.object(nxshader.F, "job_for", return_value=({"stage": "vs", "attr": {}}, "")), \
             mock.patch.object(nxshader.F, "job_digest", return_value="job"), \
             mock.patch.object(nxshader, "ssa_copy", return_value=None):
            builder = nxshader.Builder(corpus, cache, translator, "work", validate=False, require_int_analysis=True)
            result = builder.make(["key"])
        self.assertEqual(result["key"]["status"], "translation failed")
        cache.publish.assert_not_called()

    def test_cancelled_shader_preparation_does_not_touch_game(self):
        with tempfile.TemporaryDirectory() as tmp:
            cancel = Path(tmp) / "cancel"
            cancel.touch()
            with contextlib.redirect_stdout(io.StringIO()):
                code = nxs_offline.main(["--game", str(Path(tmp) / "game"), "--cancel-file", str(cancel)])
            self.assertEqual(code, 130)
            self.assertFalse((Path(tmp) / "game").exists())

    def test_parallel_shader_batches_report_every_result_and_propagate_failures(self):
        submissions = []
        class FakePool:
            def __init__(self, **kwargs):
                self.options = kwargs
                self.active = 0
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def submit(self, function, part):
                submissions.append(list(part))
                future = Future()
                future.set_result(({key: {"status": "ok"} for key in part}, {}))
                return future

        builder = mock.Mock()
        builder.xl.dotnet = "dotnet"
        keys = [str(i) for i in range(100)]
        with mock.patch.object(nxs_offline, "ProcessPoolExecutor", FakePool):
            batches = list(nxs_offline.translate_batches(builder, keys, "tmp", "db", "cache", 2, None))
        self.assertEqual([len(part) for part in submissions], [48, 48, 4])
        self.assertEqual({key for part, _ in batches for key in part}, set(keys))

        class FailingPool(FakePool):
            def submit(self, function, part):
                future = Future()
                future.set_exception(RuntimeError("worker failed"))
                return future
        with mock.patch.object(nxs_offline, "ProcessPoolExecutor", FailingPool), \
             self.assertRaisesRegex(RuntimeError, "worker failed"):
            list(nxs_offline.translate_batches(builder, keys, "tmp", "db", "cache", 2, None))

    def test_incremental_vulkan_build_tracks_paths_with_spaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_dir = root / "source with spaces"
            source_dir.mkdir()
            source = source_dir / "shader.c"
            header = source_dir / "shader.h"
            source.write_text("")
            header.write_text("")
            output = root / "output"
            output.mkdir()
            obj = output / "source with spaces_shader_c.o"
            obj.write_bytes(b"object")
            deps = output / "source with spaces_shader_c.d"
            escape = lambda path: str(path).replace(" ", "\\ ")
            deps.write_text(escape(obj) + ": \\\n " + escape(source) + " \\\n " + escape(header) + "\n")
            for path, timestamp in ((source, 100), (header, 100), (obj, 101)):
                os.utime(path, (timestamp, timestamp))
            with mock.patch.object(build_nvn, "N", str(root)), mock.patch.object(build_nvn, "OUT", str(output)), \
                 mock.patch.object(build_nvn.subprocess, "run") as run:
                self.assertEqual(build_nvn.compile1(str(source)), (str(obj), None))
                run.assert_not_called()
                os.utime(header, (102, 102))
                run.return_value = mock.Mock(returncode=0)
                self.assertEqual(build_nvn.compile1(str(source)), (str(obj), None))
                run.assert_called_once()

    def test_compute_job_uses_control_workgroup_and_shared_memory(self):
        code = b"\x79\x56\x34\x12" + bytes(0xfc)
        control = bytearray(0x880)
        control[:4] = nxs_front.CTL_MAGIC
        struct.pack_into("<2I", control, 0x700, len(code), len(code))
        struct.pack_into("<4I", control, 0x748, 64, 2, 1, 4096)
        record = bytes(0x38) + code + control
        with tempfile.TemporaryDirectory() as work:
            job, _ = nxs_front.job_for("1234", "cs_live.bin", record, work, {})
            self.assertEqual(job["local"], [64, 2, 1])
            self.assertEqual(job["shared"], 4096)
            job, _ = nxs_front.job_for("1234", "cs_live.bin", record, work,
                                       {"1234": {"local": [32, 1, 1]}})
            self.assertEqual(job["local"], [32, 1, 1])
            struct.pack_into("<I", control, 0x748, 0)
            with self.assertRaisesRegex(ValueError, "invalid compute workgroup"):
                nxs_front.job_for("1234", "cs_live.bin", bytes(0x38) + code + control, work, {})

    def test_stale_shader_cache_is_not_treated_as_complete(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = nxs_cache.Cache(tmp)
            cache.publish("1234", bytes(20), {"cache": {"chain": "old"}})
            cache.set_chain("new")
            self.assertNotIn("1234", nxs_live.cached_shader_keys(cache, "new"))
            cache.publish("1234", bytes(20), {"cache": {"chain": "new",
                                                        "front_version": nxshader.FRONT_VERSION}})
            self.assertIn("1234", nxs_live.cached_shader_keys(cache, "new"))

    def test_parent_check_does_not_terminate_process(self):
        process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1)"])
        try:
            self.assertTrue(nxs_live.parent_alive(process.pid))
            time.sleep(0.1)
            self.assertIsNone(process.poll())
        finally:
            process.wait(timeout=10)
        self.assertFalse(nxs_live.parent_alive(process.pid))


if __name__ == "__main__":
    unittest.main()

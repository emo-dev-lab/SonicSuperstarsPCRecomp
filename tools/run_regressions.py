#!/usr/bin/env python3
# SwitchRecomp - Copyright 2026 MZ Labs
# Licensed under the GNU Affero General Public License v3.0; see LICENSE.txt and NOTICE.txt.
"""Run the automated regression checks available on the current host."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import switchrecomp
import s2r_paths


def run_command(command, env):
    print("+ " + subprocess.list2cmdline([str(part) for part in command]), flush=True)
    result = subprocess.run([str(part) for part in command], cwd=ROOT, env=env)
    if result.returncode:
        raise RuntimeError("Command failed with exit code %d" % result.returncode)


def run_checks(compiler=None):
    windows = sys.platform == "win32"
    if not windows and not sys.platform.startswith("linux"):
        raise ValueError("Automated checks are supported on Windows and Linux only.")
    cc = switchrecomp.find_cc(compiler or "gcc", windows)
    if not cc or switchrecomp.is_tcc(cc):
        raise ValueError("A native GCC-compatible compiler is required for the regression tests.")
    include = s2r_paths.vulkan_include()
    if not include and not windows and (Path("/usr/include") / "vulkan" / "vulkan.h").is_file():
        include = "/usr/include"
    if not include or not (Path(include) / "vulkan" / "vulkan.h").is_file():
        raise ValueError("Vulkan headers are required for the device-selection test.")
    env = switchrecomp.cc_env(cc)
    if not any((ROOT / "tests").glob("test_*.py")):
        raise ValueError("No Python regression tests were found.")
    known_c_tests = {"test_input_bind.c", "test_shader_handles.c", "test_sonic_map_base.c",
                     "test_vk_device_select.c", "test_nvrm_trace.c", "test_atomic128.c", "test_render_scale.c", "test_gl_scale_upload.c",
                     "test_vk_render_scale.c", "test_vk_retire.c", "test_vk_submit_owner.c", "test_vk_present_scale.c", "test_vk_scale_default.c",
                     "test_audio.c", "test_record_time.c", "test_vk_loader_linux.c"}
    unknown = sorted(path.name for path in (ROOT / "tests").glob("test_*.c") if path.name not in known_c_tests)
    if unknown:
        raise ValueError("No regression command is configured for: " + ", ".join(unknown))
    run_command([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"], env)
    cases = [
        ("input bindings", ["-I" + str(ROOT / "runtime"), ROOT / "tests" / "test_input_bind.c",
                            ROOT / "runtime" / "input_bind.c"]),
        ("render scale coordinates", ["-I" + str(ROOT / "runtime"), ROOT / "tests" / "test_render_scale.c"]),
        ("Vulkan render scale coordinates", ["-I" + str(include), ROOT / "tests" / "test_vk_render_scale.c"]),
        ("OpenGL scaled target upload", ["-fwhole-program", "-ffunction-sections", "-fdata-sections", ROOT / "tests" / "test_gl_scale_upload.c",
                                         "-Wl,--gc-sections"]),
        ("shader handles", ["-ffunction-sections", "-fdata-sections", ROOT / "tests" / "test_shader_handles.c",
                            "-Wl,--gc-sections"]),
        ("Sonic map lighting", ["-ffunction-sections", "-fdata-sections", ROOT / "tests" / "test_sonic_map_base.c",
                                ROOT / "runtime" / "shader.c", "-Wl,--gc-sections"]),
        ("Vulkan device selection", ["-I" + str(include), ROOT / "tests" / "test_vk_device_select.c"]),
    ]
    if windows:
        cases.extend([
            ("Vulkan retirement lifetime", ["-I" + str(include), "-fwhole-program", "-ffunction-sections", "-fdata-sections",
                                             ROOT / "tests" / "test_vk_retire.c",
                                             "-Wl,--gc-sections"]),
            ("Vulkan command buffer ownership", ["-I" + str(include), "-I" + str(ROOT / "runtime" / "nvn" / "host"),
                                                 "-I" + str(ROOT / "runtime" / "nvn" / "gfx"), "-fwhole-program", "-ffunction-sections", "-fdata-sections",
                                                 ROOT / "tests" / "test_vk_submit_owner.c",
                                                 "-Wl,--gc-sections"]),
            ("Vulkan presentation alias", ["-I" + str(include), "-I" + str(ROOT / "runtime" / "nvn" / "host"),
                                           "-I" + str(ROOT / "runtime" / "nvn" / "gfx"), "-fwhole-program", "-ffunction-sections", "-fdata-sections",
                                           ROOT / "tests" / "test_vk_present_scale.c", "-Wl,--gc-sections"]),
            ("Vulkan scaling default", ["-I" + str(include), "-I" + str(ROOT / "runtime" / "nvn" / "host"),
                                        "-I" + str(ROOT / "runtime" / "nvn" / "gfx"), "-I" + str(ROOT / "runtime" / "nvn" / "s2tex"),
                                        "-fwhole-program", "-ffunction-sections", "-fdata-sections",
                                        ROOT / "tests" / "test_vk_scale_default.c", "-Wl,--gc-sections"]),
            ("NV resource manager trace", ["-fwhole-program", "-ffunction-sections", "-fdata-sections",
                                           ROOT / "tests" / "test_nvrm_trace.c", "-Wl,--gc-sections"]),
            ("128-bit atomics", ["-ffunction-sections", "-fdata-sections", ROOT / "tests" / "test_atomic128.c",
                                 ROOT / "runtime" / "cpu_helpers.c", "-Wl,--gc-sections"]),
        ])
    else:
        cases.append(("Vulkan loader symbol isolation", ["-I" + str(include), "-I" + str(ROOT / "runtime" / "nvn" / "host" / "linux"),
                                                          "-D_GNU_SOURCE", "-pthread", "-rdynamic", ROOT / "tests" / "test_vk_loader_linux.c",
                                                          ROOT / "runtime" / "nvn" / "vk" / "vk_fn.c", "-ldl"]))
        print("NOT RUN: Windows-only NV resource manager and 128-bit atomic tests.", flush=True)
    with tempfile.TemporaryDirectory(prefix="sonic-regressions-") as tmp:
        for index, (name, flags) in enumerate(cases):
            exe = Path(tmp) / ("test%d%s" % (index, ".exe" if windows else ""))
            print("\nRunning " + name, flush=True)
            run_command([cc, "-O2"] + flags + ["-o", exe], env)
            run_command([exe], env)
    audio = [ROOT / "tests" / name for name in ("run_audio.sh", "test_audio.c", "test_record_time.c")]
    if not windows and all(path.is_file() for path in audio):
        run_command(["sh", audio[0]], env)
    elif all(path.is_file() for path in audio):
        print("NOT RUN: audio/recording checks require Linux.", flush=True)
    else:
        print("NOT RUN: historical audio/recording checks (their test files are not in this checkout).", flush=True)
    print("\nAutomated host checks passed.", flush=True)
    print("NOT RUN: cross-platform builds, homebrew GPU comparisons, gameplay and Intel GPU validation.", flush=True)
    print("These require separate evidence and manual validation before publication.", flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cc", help="Native GCC-compatible compiler")
    args = parser.parse_args(argv)
    try:
        run_checks(args.cc)
    except (OSError, ValueError, RuntimeError) as exc:
        print("Regression checks failed: " + str(exc), file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

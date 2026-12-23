#!/usr/bin/env python3
# SwitchRecomp - Copyright 2026 MZ Labs
# Licensed under the GNU Affero General Public License v3.0; see LICENSE.txt and NOTICE.txt.
"""Build a native release using a native Python and a portable GCC tree."""

import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import switchrecomp
from icon import set_windows_icon, write_assets

CORE = ("a64.py", "brt.py", "codegen.py", "nxloader.py", "switchrecomp.py", "tools_sym.py",
        "LICENSE.txt", "NOTICE.txt", "README.md", "CHANGELOG.txt", "SONIC_INSTALL.md",
        "shader-requirements.txt")
LAUNCHER = ("setup_game.py", "gui.py", "settings.py", "prerequisites.py", "icon.py", "build_release.py", "windows_entry.c", "linux_entry.sh")
FORBIDDEN_SUFFIXES = {".nca", ".ncz", ".nro", ".nso", ".nsp", ".nsz", ".xci", ".xcz", ".pfs0",
                      ".tik", ".cert", ".nacp", ".keys", ".key", ".pem", ".pfx", ".p12"}
FORBIDDEN_NAMES = {"exefs", "romfs", "prod.keys", "title.keys", "main.npdm", ".env",
                   "sonic superstars.exe", "sonic superstars_code.dll", "sonic superstars_code.so"}


def manifest(windows):
    executable = "Sonic Superstars.exe" if windows else "Sonic Superstars"
    module = "Sonic Superstars_code.dll" if windows else "Sonic Superstars_code.so"
    python = "python/python.exe" if windows else "SonicSuperstarsLauncher"
    prepare_args = ["-u", "{install}/launcher/setup_game.py"] if windows else ["--setup"]
    game = "data/game/"
    launcherExe = "SonicSuperstarsLauncher.exe" if windows else "SonicSuperstarsLauncher"
    return {
        "$schema": "https://recomplauncher.com/schema/recomplauncher.json",
        "format": 1,
        "name": "Sonic Superstars Recomp",
        "repo": "emo-dev-lab/SonicSuperstarsPCRecomp",
        "inputs": [{
            "id": "game", "role": "game", "formats": [{"type": "folder"}],
            "label": "Your extracted Sonic Superstars folder containing exefs and romfs.",
            "check": {"file": "exefs/main"},
        }],
        "prepare": {
            "program": [python],
            "args": prepare_args + ["--game={input:game}", "--data-root={install}/data"],
            "done": ["{install}/" + game + ".prepared", "{install}/" + game + executable,
                     "{install}/" + game + module],
            "label": "Recompiles your game locally. This can take a while.",
        },
        # "start": {"program": [game + executable]},
        "start": {"program": [launcherExe]},
        "saves": ["{install}/" + game + "Sonic Superstars_data/save"],
    }


def ignore(directory, names):
    ignored = {"__pycache__", "site-packages", "_downloads", ".git", "test", "tests",
               "__install__.json", "build-details.json", "Doc", "Scripts"}
    return [name for name in names if name in ignored or name.endswith((".pyc", ".pyo"))]


def check_links(root):
    root = Path(root).resolve()
    for path in root.rglob("*"):
        if sys.platform == "win32" and path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Windows dependency bundles must not contain reparse points: " + str(path))
        if path.is_symlink():
            resolved = path.resolve()
            try:
                resolved.relative_to(root)
            except ValueError as exc:
                raise ValueError("A bundled dependency links outside its own folder: " + str(path)) from exc


def scan_release(root):
    for path in Path(root).rglob("*"):
        name = path.name.lower()
        if name in FORBIDDEN_NAMES or path.suffix.lower() in FORBIDDEN_SUFFIXES or name.endswith("_code.dll") or name.endswith("_code.so"):
            raise ValueError("Refusing to package a game file or sensitive file: " + str(path))


def check_media_libraries(windows):
    target = "win" if windows else "lin"
    h264 = ROOT / "runtime" / "oh264" / target
    missing = []
    if not ((h264 / "libdecoder.a").is_file() and (h264 / "libcommon.a").is_file()) \
            and not (h264 / "libopenh264.a").is_file():
        missing.append("OpenH264")
    for name, path in (("Opus", ROOT / "runtime" / "opus" / target / "libopus.a"),
                       ("VP9", ROOT / "runtime" / "vp9" / target / "libvpx.a")):
        if not path.is_file():
            missing.append(name)
    if missing:
        raise ValueError("Missing %s media libraries for %s." % (", ".join(missing), target))


def compiler_path(root, windows):
    if windows:
        candidates = [root / "Library" / "bin" / "x86_64-w64-mingw32-gcc.exe", root / "bin" / "gcc.exe"]
    else:
        candidates = [root / "bin" / "gcc", root / "bin" / "x86_64-conda-linux-gnu-gcc"]
    for path in candidates:
        if path.is_file():
            return path
    raise ValueError("The supplied toolchain does not contain a supported GCC executable.")


def run_checked(cmd, **kwargs):
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", **kwargs)
    if result.returncode:
        raise RuntimeError("Command failed: %s\n%s" % (cmd[0], result.stdout[-4000:]))
    return result.stdout


def validate_python_distribution(python_home, windows):
    python_home = Path(python_home).resolve()
    python_rel = Path("python.exe") if windows else Path("bin") / "python3"
    executable = python_home / python_rel
    if not executable.is_file():
        raise ValueError("The Python distribution is missing " + str(executable))
    if windows and not (python_home / "pythonw.exe").is_file():
        raise ValueError("The Windows Python distribution must include pythonw.exe.")
    validate_python_executable(executable, cwd=python_home)
    return python_rel


def validate_python_executable(executable, cwd=None):
    executable = Path(executable)
    if not executable.is_file() or not os.access(executable, os.X_OK):
        raise ValueError("Python executable not found or not executable: " + str(executable))
    try:
        result = subprocess.run([str(executable), "-I", "-c", "import tkinter, ctypes, zlib"],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace",
                                cwd=cwd, timeout=15,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("Could not check Python at %s: %s" % (executable, exc)) from exc
    if result.returncode:
        raise ValueError("Python at %s must include working Tkinter, ctypes and zlib.\n%s" %
                         (executable, result.stderr.strip()))


def copy_runtime_source(stage):
    result = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--", "runtime"],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if result.returncode:
        raise RuntimeError("Could not list tracked runtime source: " + result.stderr.decode(errors="replace"))
    for name in result.stdout.split(b"\0"):
        if not name:
            continue
        rel = Path(os.fsdecode(name))
        source = ROOT / rel
        if not source.is_file():
            raise RuntimeError("Tracked runtime file is missing: " + str(source))
        dest = stage / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, dest)
    for rel in ("runtime/input_bind.c", "runtime/input_bind.h"):
        source = ROOT / rel
        dest = stage / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, dest)
    check_links(ROOT / "runtime" / "nvn")
    shutil.copytree(ROOT / "runtime" / "nvn", stage / "runtime" / "nvn", symlinks=True, ignore=ignore, dirs_exist_ok=True)
    for rel in ("runtime/oh264/lin/libdecoder.a", "runtime/oh264/lin/libcommon.a",
                "runtime/oh264/lin/libopenh264.a", "runtime/opus/lin/libopus.a", "runtime/vp9/lin/libvpx.a"):
        source = ROOT / rel
        if source.is_file():
            dest = stage / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, dest)


def make_release(python_home, toolchain, output, build_cc=None, clang_home=None, clang_notices=None):
    windows = sys.platform == "win32"
    if not windows and not sys.platform.startswith("linux"):
        raise ValueError("Build this release on Windows or Linux x64.")
    if platform.machine().lower() not in ("amd64", "x86_64"):
        raise ValueError("The release builder requires an x64 host.")
    if bool(clang_home) != bool(clang_notices):
        raise ValueError("Supply both --clang-home and --clang-notices, or neither.")
    if clang_home and not windows:
        raise ValueError("Bundled Clang is currently supported only for Windows releases.")
    check_media_libraries(windows)
    python_home, toolchain, output = (Path(p).resolve() for p in (python_home, toolchain, output))
    sources = (python_home, toolchain) if windows else (toolchain,)
    for source in sources:
        if not source.is_dir():
            raise ValueError("Dependency folder not found: " + str(source))
        if output == source or source in output.parents:
            raise ValueError("The output folder must not be inside a dependency folder.")
    if windows:
        if not (python_home / "LICENSE.txt").is_file() and not (python_home / "LICENSE").is_file():
            raise ValueError("The Python distribution must include its license.")
        python_rel = validate_python_distribution(python_home, windows)
        python = python_home / python_rel
    else:
        python = python_home
        path_python = shutil.which("python3")
        if not path_python or Path(path_python).resolve() != python:
            raise ValueError("Select the system python3 found on PATH; Linux releases use python3 from PATH.")
        validate_python_executable(python)
    shader_deps = ROOT / ".shaderdeps"
    if not shader_deps.is_dir():
        raise ValueError("Shader reader dependencies are missing. Install shader-requirements.txt into .shaderdeps "
                         "using the selected Python and pip --no-deps.")
    check_links(shader_deps)
    try:
        run_checked([str(python), "-I", "-c",
                     "import sys; sys.path.insert(0, sys.argv[1]); import UnityPy, lz4.block",
                     str(shader_deps)], cwd=ROOT)
    except RuntimeError as exc:
        raise ValueError("Shader reader dependencies must work with the selected Python. "
                         "Reinstall shader-requirements.txt into .shaderdeps using that Python.\n" + str(exc)) from exc
    optimizer = shutil.which("spirv-opt")
    if not optimizer and os.environ.get("VULKAN_SDK"):
        sdk = Path(os.environ["VULKAN_SDK"])
        name = "spirv-opt.exe" if windows else "spirv-opt"
        optimizer = next((str(p) for p in (sdk / "Bin" / name, sdk / "bin" / name) if p.is_file()), None)
    if not optimizer:
        raise ValueError("SPIR-V Tools (spirv-opt) is required on the release build machine.")
    run_checked([optimizer, "--version"])
    for source in sources:
        check_links(source)
    if not any(p.is_file() and ("license" in p.name.lower() or "copying" in p.name.lower())
               for p in toolchain.rglob("*")):
        raise ValueError("The compiler distribution must include its license notices.")
    compiler_path(toolchain, windows)
    output.mkdir(parents=True, exist_ok=True)
    archive = output / ("SonicSuperstarsRecomp-Windows-x64.zip" if windows else "SonicSuperstarsRecomp-Linux-x64.tar.gz")
    if archive.exists():
        raise FileExistsError("Release already exists: " + str(archive))
    cc = switchrecomp.find_cc(build_cc or "gcc", windows)
    if not cc or switchrecomp.is_tcc(cc):
        raise ValueError("A GCC-compatible native build compiler is required for the runtime.")
    clang_exe = clang_resource = notices = None
    if clang_home:
        clang_home, notices = Path(clang_home).resolve(), Path(clang_notices).resolve()
        for source in (clang_home, notices):
            if output == source or source in output.parents:
                raise ValueError("The output folder must not be inside a Clang dependency folder.")
        clang_exe = clang_home / "bin" / "clang.exe"
        if not clang_exe.is_file() or not notices.is_dir():
            raise ValueError("The supplied Clang executable or notices folder is missing.")
        if not any(p.is_file() and ("license" in p.name.lower() or "copying" in p.name.lower())
                   for p in notices.rglob("*")):
            raise ValueError("The Clang notices folder must include its license.")
        check_links(clang_exe.parent)
        check_links(notices)
        clang_resource = Path(run_checked([str(clang_exe), "--print-resource-dir"]).strip()).resolve()
        try:
            resource_rel = clang_resource.relative_to(clang_home)
        except ValueError as exc:
            raise ValueError("Clang's resource directory must be inside its supplied distribution.") from exc
        if not (clang_resource / "include" / "stdint.h").is_file():
            raise ValueError("Clang's builtin headers are missing.")
        check_links(clang_resource / "include")
    with tempfile.TemporaryDirectory(prefix=".sonic-release-", dir=output) as tmp:
        stage = Path(tmp) / "SonicSuperstarsRecomp"
        stage.mkdir()
        for name in CORE:
            shutil.copy2(ROOT / name, stage / name)
        (stage / "launcher").mkdir()
        for name in LAUNCHER:
            shutil.copy2(ROOT / "launcher" / name, stage / "launcher" / name)
        copy_runtime_source(stage)
        check_links(ROOT / "tools" / "nxshader")
        shutil.copytree(ROOT / "tools" / "nxshader", stage / "tools" / "nxshader", symlinks=True, ignore=ignore)
        shutil.copytree(shader_deps, stage / "tools" / "nxshader" / "vendor", symlinks=True, ignore=ignore)
        shader_bin = stage / "tools" / "nxshader" / "bin"
        shader_bin.mkdir(exist_ok=True)
        shutil.copy2(optimizer, shader_bin / ("spirv-opt.exe" if windows else "spirv-opt"))
        shutil.copy2(ROOT / "runtime" / "nvn" / "vk" / "third_party" / "astcenc" / "LICENSE.txt",
                     shader_bin / "LICENSE-SPIRV-Tools.txt")
        if windows:
            shutil.copytree(python_home, stage / "python", symlinks=True, ignore=ignore)
        shutil.copytree(toolchain, stage / "toolchain", symlinks=True, ignore=ignore)
        if clang_exe:
            (stage / "clang" / "bin").mkdir(parents=True)
            shutil.copy2(clang_exe, stage / "clang" / "bin" / "clang.exe")
            shutil.copytree(clang_resource / "include", stage / "clang" / resource_rel / "include",
                            symlinks=True, ignore=ignore)
            shutil.copytree(notices, stage / "clang" / "notices", symlinks=True, ignore=ignore)
            (stage / "clang" / "version.txt").write_text(run_checked([str(clang_exe), "--version"]), encoding="utf-8")
        write_assets(stage / "assets")
        (stage / "bin").mkdir()
        runtime = stage / "bin" / ("runtime_win64_win32.exe" if windows else "runtime_linux_x11")
        build_dir = Path(tmp) / "nvn-build"
        suffix = ".exe" if windows else ""
        compiler_dir = Path(cc).resolve().parent
        cxx, ar = (compiler_dir / ("g++" + suffix), compiler_dir / ("ar" + suffix))
        if not cxx.is_file() or not ar.is_file():
            raise ValueError("The native build compiler folder must also contain g++ and ar.")
        command = [sys.executable, str(ROOT / "tools" / "build_nvn.py"), "--jobs",
                   str(max(1, min(2, os.cpu_count() or 1))), "--cc", cc, "--cxx", str(cxx),
                   "--ar", str(ar), "--outdir", str(build_dir)]
        if not windows:
            command.append("--linux")
        print("Building the Vulkan backend...", flush=True)
        run_checked(command, cwd=ROOT, env=switchrecomp.cc_env(cc))
        print("Building the runtime from the current source...", flush=True)
        switchrecomp.build_runtime(cc, str(runtime), windows, "win32" if windows else "x11", print,
                                   nvn_library=str(build_dir / "libnvn.a"))
        (stage / "assets" / "vulkan-enabled").write_text("Vulkan backend included.\n", encoding="utf-8")
        release_python = stage / "python" / python_rel if windows else python
        bundled_cc = compiler_path(stage / "toolchain", windows)
        print("Checking the release Python and bundled compiler...", flush=True)
        run_checked([str(release_python), "-I", "-c", "import tkinter, ctypes, zlib"], cwd=stage)
        run_checked([str(release_python), "-I", str(stage / "tools" / "nxshader" / "nxs_live.py"), "--help"],
                    cwd=stage)
        run_checked([str(release_python), "-I", "-c",
                     "import sys; sys.path.insert(0, sys.argv[1]); import UnityPy, lz4.block",
                     str(stage / "tools" / "nxshader" / "vendor")], cwd=stage)
        run_checked([str(shader_bin / ("spirv-opt.exe" if windows else "spirv-opt")), "--version"], cwd=stage)
        check_file = stage / ("compiler-check.dll" if windows else "compiler-check.so")
        run_checked([str(bundled_cc), "-shared", "-x", "c", "-o", str(check_file), "-"],
                    input="int compiler_check(void) { return 1; }\n",
                    env=switchrecomp.cc_env(str(bundled_cc)), cwd=stage)
        check_file.unlink()
        if clang_exe:
            bundled_clang = stage / "clang" / "bin" / "clang.exe"
            check_obj = stage / "clang-check.o"
            clang_flags = switchrecomp.clang_mingw_flags(str(bundled_cc))
            run_checked([str(bundled_clang)] + clang_flags + ["-O1", "-x", "c", "-c", "-o", str(check_obj), "-"],
                        input="int compiler_check(void) { return 1; }\n",
                        env=switchrecomp.cc_env(str(bundled_clang)), cwd=stage)
            run_checked([str(bundled_cc), "-shared", str(check_obj), "-o", str(check_file)],
                        env=switchrecomp.cc_env(str(bundled_cc)), cwd=stage)
            run_checked([str(release_python), "-I", "-c",
                         "import ctypes, sys; assert ctypes.WinDLL(sys.argv[1]).compiler_check() == 1",
                         str(check_file)], env=switchrecomp.cc_env(str(bundled_cc)), cwd=stage)
            check_obj.unlink()
            check_file.unlink()
        if windows:
            launcher = stage / "SonicSuperstarsLauncher.exe"
            run_checked([cc, "-O2", "-municode", "-mwindows", "-static",
                         str(ROOT / "launcher" / "windows_entry.c"), "-o", str(launcher)],
                        env=switchrecomp.cc_env(cc))
            set_windows_icon(launcher, (stage / "assets" / "launcher.png").read_bytes())
        else:
            launcher = stage / "SonicSuperstarsLauncher"
            shutil.copy2(ROOT / "launcher" / "linux_entry.sh", launcher)
            launcher.chmod(0o755)
            runtime.chmod(0o755)
        (stage / "recomplauncher.json").write_text(json.dumps(manifest(windows), indent=2) + "\n", encoding="utf-8")
        check_links(stage)
        scan_release(stage)
        print("Creating " + str(archive), flush=True)
        temporary_archive = Path(tmp) / archive.name
        if windows:
            with zipfile.ZipFile(temporary_archive, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
                for path in stage.rglob("*"):
                    if path.is_file():
                        z.write(path, path.relative_to(stage.parent))
        else:
            with tarfile.open(temporary_archive, "x:gz") as t:
                t.add(stage, arcname=stage.name, recursive=True)
        os.link(temporary_archive, archive)
    print("Release created: " + str(archive), flush=True)
    return archive


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python-home", required=True,
                        help="Windows portable Python tree or Linux system Python executable, with Tkinter")
    parser.add_argument("--toolchain", required=True, help="Portable native GCC tree with license notices")
    parser.add_argument("--output", required=True, help="Folder for the release archive")
    parser.add_argument("--build-cc", help="Native GCC used to build the runtime and Windows launcher")
    parser.add_argument("--clang-home", help="Optional Windows Clang distribution root")
    parser.add_argument("--clang-notices", help="License and third-party notices for that exact Clang distribution")
    args = parser.parse_args(argv)
    try:
        make_release(args.python_home, args.toolchain, args.output, args.build_cc, args.clang_home, args.clang_notices)
    except (OSError, ValueError, RuntimeError) as exc:
        print("Release failed: " + str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

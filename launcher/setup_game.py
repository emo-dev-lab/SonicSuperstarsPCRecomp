#!/usr/bin/env python3
# SwitchRecomp - Copyright 2026 MZ Labs
# Licensed under the GNU Affero General Public License v3.0; see LICENSE.txt and NOTICE.txt.
"""Prepare Sonic Superstars from the player's already-extracted files."""

import argparse
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

from icon import set_windows_icon
from prerequisites import VulkanUnavailable, require_dotnet_10, require_vulkan_hardware

ROOT = Path(__file__).resolve().parent.parent
TITLE_IDS = (0x01008F701C074000, 0x0100086017A72000)
GAME_NAME = "Sonic Superstars"


def validate_dump(folder):
    folder = Path(folder).resolve()
    main = folder / "exefs" / "main"
    npdm = folder / "exefs" / "main.npdm"
    romfs = folder / "romfs"
    if not main.is_file() or not npdm.is_file() or not romfs.is_dir():
        raise ValueError("Select an extracted game folder containing exefs/main, exefs/main.npdm and romfs.")
    with main.open("rb") as f:
        if f.read(4) != b"NSO0":
            raise ValueError("exefs/main is not an extracted NSO executable.")
    if not any(romfs.iterdir()):
        raise ValueError("The romfs folder is empty.")
    with npdm.open("rb") as f:
        header = f.read(0x80)
        if len(header) < 0x80 or header[:4] != b"META":
            raise ValueError("exefs/main.npdm is not a valid NPDM file.")
        aci = struct.unpack_from("<I", header, 0x70)[0]
        f.seek(aci)
        record = f.read(0x18)
    if len(record) < 0x18 or record[:4] != b"ACI0":
        raise ValueError("exefs/main.npdm has no valid application identity.")
    title_id = struct.unpack_from("<Q", record, 0x10)[0]
    if title_id not in TITLE_IDS:
        raise ValueError("These files are not the supported Sonic Superstars title.")
    return folder


def game_paths(data_root):
    game = Path(data_root) / "game"
    win = sys.platform == "win32"
    return game / (GAME_NAME + (".exe" if win else "")), game / (GAME_NAME + ("_code.dll" if win else "_code.so"))


def installed(data_root):
    exe, module = game_paths(data_root)
    return exe.is_file() and module.is_file() and (exe.parent / ".prepared").is_file()


def bundled_compiler():
    if sys.platform == "win32":
        candidates = [
            ROOT / "toolchain" / "Library" / "bin" / "x86_64-w64-mingw32-gcc.exe",
            ROOT / "toolchain" / "bin" / "gcc.exe",
        ]
    elif sys.platform.startswith("linux"):
        candidates = [ROOT / "toolchain" / "bin" / "gcc", ROOT / "toolchain" / "bin" / "x86_64-conda-linux-gnu-gcc"]
    else:
        raise RuntimeError("Only Windows and Linux x64 releases are supported.")
    for path in candidates:
        if path.is_file():
            return path
    raise RuntimeError("The bundled compiler is missing. Re-extract the complete release.")


def find_clang():
    name = "clang.exe" if sys.platform == "win32" else "clang"
    candidates = [ROOT / "clang" / "bin" / name]
    found = shutil.which(name)
    if found:
        candidates.append(Path(found))
    if sys.platform == "win32" and os.environ.get("ProgramFiles"):
        candidates.append(Path(os.environ["ProgramFiles"]) / "LLVM" / "bin" / name)
    return next((path for path in candidates if path.is_file()), None)


def default_jobs():
    return max(1, min(12, os.cpu_count() or 1))


def positive_jobs(value):
    try:
        jobs = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("CPU core threads must be a positive whole number.") from exc
    if jobs < 1:
        raise argparse.ArgumentTypeError("CPU core threads must be a positive whole number.")
    return jobs


def run_recompiler(cmd, stage):
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    with (stage / "setup.log").open("w", encoding="utf-8") as log:
        with subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, encoding="utf-8", errors="replace", env=env,
                              creationflags=flags) as process:
            for line in process.stdout:
                print(line, end="", flush=True)
                log.write(line)
                log.flush()
            return process.wait()


def prepare(folder, data_root, compiler_mode="fast", jobs=None, renderer_mode="auto"):
    folder = validate_dump(folder)
    data_root = Path(data_root).resolve()
    destination = data_root / "game"
    if data_root == folder or data_root in folder.parents or folder in data_root.parents:
        raise ValueError("The installation directory and source dump must be separate.")
    if compiler_mode not in ("fast", "optimized", "clang"):
        raise ValueError("Unknown compiler mode: " + str(compiler_mode))
    if renderer_mode not in ("auto", "opengl"):
        raise ValueError("Unknown renderer mode: " + str(renderer_mode))
    if jobs is None:
        jobs = default_jobs()
    if not isinstance(jobs, int) or jobs < 1:
        raise ValueError("Jobs must be a positive whole number.")
    compiler = bundled_compiler()
    clang = find_clang() if compiler_mode == "clang" else None
    if compiler_mode == "clang" and not clang:
        raise RuntimeError("Clang was not found. Install it through the launcher or select GCC.")
    runtime = ROOT / "bin" / ("runtime_win64_win32.exe" if sys.platform == "win32" else "runtime_linux_x11")
    if not runtime.is_file():
        raise RuntimeError("The bundled runtime is missing. Re-extract the complete release.")
    renderer = "opengl"
    if renderer_mode == "auto" and (ROOT / "assets" / "vulkan-enabled").is_file():
        try:
            require_vulkan_hardware()
            require_dotnet_10()
            renderer = "vulkan"
        except (OSError, ValueError, VulkanUnavailable) as exc:
            print("Vulkan unavailable: %s Using OpenGL; configure Vulkan in Settings after installing prerequisites." % exc,
                  flush=True)
    data_root.mkdir(parents=True, exist_ok=True)
    lock = data_root / ".setup-lock"
    try:
        lock.mkdir()
    except FileExistsError as exc:
        raise RuntimeError("Setup is already running or was interrupted. Check before removing " + str(lock)) from exc
    stage = None
    try:
        if destination.exists():
            raise RuntimeError("An installation already exists at " + str(destination) + ". It was not changed.")
        stage = Path(tempfile.mkdtemp(prefix=".sonic-build-", dir=data_root))
        cmd = [sys.executable, "-u", str(ROOT / "switchrecomp.py"), str(folder), "-o", GAME_NAME,
               "--outdir", str(stage), "--cc", str(compiler), "--runtime", str(runtime),
               "-O", "2" if compiler_mode == "optimized" else "1", "--jobs", str(jobs)]
        if compiler_mode == "clang":
            cmd.extend(["--clang-cc", str(clang)])
        print("Preparing your own game files. This can take a while.", flush=True)
        code = run_recompiler(cmd, stage)
        if code:
            raise RuntimeError("Recompilation failed (exit code %d). Setup log and partial files remain at %s" % (code, stage))
        exe, module = game_paths(stage.parent)
        exe = stage / exe.name
        module = stage / module.name
        if not exe.is_file() or not module.is_file() or not (stage / (GAME_NAME + "_data") / "romfs").is_dir():
            raise RuntimeError("Recompilation did not produce all expected files. Partial files remain at " + str(stage))
        if sys.platform == "win32":
            set_windows_icon(exe, (ROOT / "assets" / "launcher.png").read_bytes())
        ini = stage / (GAME_NAME + ".ini")
        with ini.open("a", encoding="utf-8") as f:
            f.write("\n[Graphics]\nrenderer=%s\nsonic_map_base_lighting=1\nsonic_texture_refresh=1\n" % renderer)
        (stage / ".prepared").write_text("Sonic Superstars setup completed.\n", encoding="utf-8")
        os.rename(stage, destination)
        print("Setup complete: " + str(destination), flush=True)
    finally:
        lock.rmdir()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", required=True, help="Folder containing the extracted exefs and romfs")
    parser.add_argument("--data-root", required=True, help="Folder for the locally built game")
    parser.add_argument("--compiler", choices=("fast", "optimized", "clang"), default="fast")
    parser.add_argument("--renderer", choices=("auto", "opengl"), default="auto")
    parser.add_argument("--jobs", type=positive_jobs, default=default_jobs())
    args = parser.parse_args(argv)
    try:
        prepare(args.game, args.data_root, args.compiler, args.jobs, args.renderer)
    except (OSError, ValueError, RuntimeError) as exc:
        print("Setup failed: " + str(exc), file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

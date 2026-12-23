# Project development setup guide

This guide prepares Windows or Linux x86_64 workstations to build and test this repository. It is for developers
working on SwitchRecomp and the Sonic Superstars integration, not for installing the player release.

The repository does not include game files, keys, or firmware. Recompiling or testing a game requires your own
legally obtained and extracted game dump.

## Windows section

### 1. Requirements

Use 64-bit Windows. The bootstrap script requires internet access and the `curl` and `tar` commands included with
Windows 10 version 1803 or newer. It downloads Python and GCC into the checkout; it does not install them system-wide
and does not require administrator rights.

### 2. Get the source

In PowerShell:

```powershell
git clone https://github.com/elmabroukmarouane/SonicSuperstarsPCRecomp.git
Set-Location SonicSuperstarsPCRecomp
```

If you already have a checkout, use your normal Git workflow to update it. Keep generated build outputs, game dumps,
and release candidates separate from source changes; check `git status` before and after development.

### 3. Install the local toolchain

From the repository root, run:

```powershell
.\Install.bat
```

The script obtains Python 3.14 and the pinned GCC toolchain, verifies downloaded packages, and places them in the
repository's `python\` and `gcc\` directories. If a download or verification fails, check the network connection and
rerun the script.

### 4. Build and test

Build the Windows runtime:

```powershell
.\build_runtime.bat
```

Build the headless Windows runtime:

```powershell
python\python.exe switchrecomp.py --build-runtime --target win64 --backend headless --cc gcc\Library\bin\x86_64-w64-mingw32-gcc.exe
```

Run the automated host checks:

```powershell
python\python.exe tools\run_regressions.py
```

The Windows build of the GUI tool has additional SDL2, SDL2_ttf, and SDL2_image development-library requirements;
the basic `Install.bat` bootstrap does not install those GUI-build dependencies. See `tool\build_tool.sh` for the
expected cross-compiler and SDL library layout.

## Linux section

### 1. Supported development environment

The documented commands target x86_64 Linux. Package commands are provided for Debian/Ubuntu, Arch-based
distributions (including CachyOS and its Arch-family derivatives), and Fedora. A graphical desktop is needed to run
the X11 runtime and launcher. Headless runtime builds and automated host tests can run without opening a game window.

### 2. Install build dependencies

On Debian or Ubuntu, install the core tools and libraries:

```sh
sudo apt update
sudo apt install build-essential gcc g++ git python3 python3-tk pkg-config \
    libsdl2-dev libsdl2-ttf-dev libsdl2-image-dev \
    libx11-dev libgl-dev libegl-dev libvulkan-dev \
    cmake ninja-build glslang-tools
```

On Arch Linux, CachyOS, and other Arch-based distributions using pacman:

```sh
sudo pacman -Syu --needed base-devel gcc git python tk pkgconf \
    sdl2 sdl2_ttf sdl2_image libx11 mesa libglvnd vulkan-headers \
    cmake ninja glslang
```

On Fedora:

```sh
sudo dnf install gcc gcc-c++ make git python3 python3-tkinter pkgconf-pkg-config \
    SDL2-devel SDL2_ttf-devel SDL2_image-devel libX11-devel \
    mesa-libGL-devel mesa-libEGL-devel vulkan-headers \
    cmake ninja-build glslang
```

These packages provide the C/C++ toolchain, Python/Tkinter, SDL libraries for the GUI tool, OpenGL/X11 development
files for the runtime, Vulkan headers for tests and Vulkan backends, and CMake/Ninja for optional components. On
Arch-family derivatives or Fedora spins, package names or enabled repositories may differ; use the distribution's
package search if a package is unavailable.

Verify that the system Python can run the graphical tools:

```sh
python3 --version
python3 -c 'import tkinter, ctypes, zlib; print("Python dependencies OK")'
```

Optional Debian/Ubuntu packages for cross-compiling Windows targets and diagnostics:

```sh
sudo apt install mingw-w64 gcc-mingw-w64-x86-64-win32 \
    squashfs-tools p7zip-full zip imagemagick xdotool wine
```

For Arch-based distributions:

```sh
sudo pacman -S --needed mingw-w64-gcc squashfs-tools p7zip zip imagemagick xdotool wine
```

For Fedora:

```sh
sudo dnf install mingw64-gcc squashfs-tools p7zip p7zip-plugins zip ImageMagick xdotool wine
```

`wine` is only needed if you want to launch-check Windows builds. `squashfs-tools` is for AppImage packaging;
`p7zip-full`, `imagemagick`, and `xdotool` support diagnostic or regression workflows. Package names and availability
vary by distribution.

### 3. Get the source

Clone the repository and enter its root:

```sh
git clone https://github.com/emo-dev-lab/SonicSuperstarsPCRecomp.git
cd SonicSuperstarsPCRecomp
```

If you already have a checkout, update it using your normal Git workflow. Keep generated build outputs, game dumps,
and release candidates separate from source changes; check `git status` before and after development.

### 4. Build the runtime and tool

Build the Linux X11 runtime:

```sh
python3 switchrecomp.py --build-runtime --target linux --backend x11 --cc gcc
```

Build the headless runtime for non-windowed checks:

```sh
python3 switchrecomp.py --build-runtime --target linux --backend headless --cc gcc
```

Build the Linux GUI recompiler tool:

```sh
sh tool/build_tool_linux.sh
```

The runtime binaries are written under `bin/`. The tool script writes `SwitchRecomp.bin` at the repository root by
default. You can provide an output path as its first argument. Run the GUI from the project root with
`./SwitchRecomp.bin`. Compiler warnings do not necessarily mean the tool build failed; check the command's exit
status and that the binary exists.

The current source defines `_GNU_SOURCE` in `runtime/nvn_glue.c` before system headers. If GCC reports an implicit
declaration of `pthread_setname_np`, check that your checkout includes that fix. Do not define `_GNU_SOURCE`
globally: some runtime compatibility files require it to remain undefined.

To cross-compile Windows runtimes from Linux, install the optional MinGW packages above and run:

```sh
python3 switchrecomp.py --build-runtime --target win64 --backend win32 --cc x86_64-w64-mingw32-gcc
python3 switchrecomp.py --build-runtime --target win64 --backend headless --cc x86_64-w64-mingw32-gcc
```

### 5. Build optional Vulkan renderers

The OpenGL runtime can be built and tested without building the optional Vulkan renderer libraries. To build the NVN
Vulkan renderer for Linux:

```sh
python3 tools/build_nvn.py --linux
```

The script checks `external/deps/Vulkan-Headers` and `VULKAN_SDK` for headers; on Linux, the compiler can also use
headers installed in its standard system include paths. Install or provide Vulkan headers before running this step.
Build NVN before the X11 runtime if you want the runtime to link the resulting Vulkan library.

The imported Eden Vulkan backend is another optional component. Its Linux build uses CMake and Ninja:

```sh
cmake -S runtime/edenvk -B runtime/edenvk/build -G Ninja
ninja -C runtime/edenvk/build
```

See [README_SWITCH2RECOMP.md](README_SWITCH2RECOMP.md) for renderer requirements, output locations, and other platform
build details. Treat third-party renderer dependencies and licenses according to their included notices.

### 6. Run automated checks

Run the host regression suite from the repository root:

```sh
python3 tools/run_regressions.py
```

It runs discovered Python tests and configured native C tests. Linux checks require a native GCC-compatible compiler
and Vulkan headers. The runner reports checks it cannot run; passing automated tests does not replace GPU regression
comparisons, gameplay validation, or testing on other platforms.

Some Python tests can be skipped depending on the platform and display, and the runner also reports Windows-only
and unavailable historical checks separately. Read the output rather than treating those checks as passed. If the Windows Clang setup test fails on
Python 3.14 with `NeedCurrentDirectoryForExePath`, check that your checkout includes the test fixture fix in
`tests/test_sonic_setup.py`; installing Clang alone does not fix that test.

For the full validation levels, known limitations, and reporting template, follow [REGRESSION.md](REGRESSION.md).

### 7. Run a game build locally (optional)

To test the recompiler against a game, first extract your own legally obtained dump using an appropriate tool. The
input directory must contain the game's `exefs/` and `romfs/` data. For Sonic Superstars, setup validates the expected
`exefs/main`, `exefs/main.npdm`, and `romfs/` files.

Run the recompiler from the repository root, for example:

```sh
python3 switchrecomp.py /path/to/your/extracted/game -o MyGame
```

The game build creates output files alongside the executable or in the selected output directory. Do not commit
game data, compiled game code, saves, keys, or firmware. For the Sonic-specific launcher setup and release behavior,
see [SONIC_INSTALL.md](SONIC_INSTALL.md).

### 8. Build a Linux release candidate (optional)

Run these commands from the project root; stop and resolve any command failure before continuing. Linux releases use
`python3` and, for the optional Clang mode, `clang`
from the target system's `PATH`; neither is bundled. The target's Python must include Tkinter, ctypes and zlib and
be compatible with the bundled shader modules. GCC is still bundled for game recompilation, so the system GCC alone
is not sufficient for packaging.

#### 8.1. Install release-build tools

The release builder also needs `spirv-opt`, and the codec example below needs NASM, `curl`, `tar` and Python's venv
support. On CachyOS and other Arch-based systems:

```sh
sudo pacman -Syu --needed clang nasm spirv-tools curl
```

For Debian/Ubuntu, install `clang nasm spirv-tools curl python3-venv`; on Fedora, install
`clang nasm spirv-tools curl python3-pip` with the distribution's package manager. Clang is optional if you use
GCC-only game builds. Verify the tools and the system Python:

```sh
command -v python3
command -v clang
command -v nasm
command -v spirv-opt
python3 -c 'import tkinter, ctypes, zlib; print("Python dependencies OK")'
```

The commands use the system NASM. Alternatively, the NASM 2.16.03 built locally during the CachyOS setup can be
recreated without installing it system-wide. This requires `xz`; use a fresh directory or back up existing files:

```sh
mkdir -p _local/codec-sources
curl -fL --retry 3 -o _local/codec-sources/nasm-2.16.03.tar.xz \
    https://www.nasm.us/pub/nasm/releasebuilds/2.16.03/nasm-2.16.03.tar.xz
tar -xJf _local/codec-sources/nasm-2.16.03.tar.xz -C _local/codec-sources
(
    set -eu
    cd _local/codec-sources/nasm-2.16.03
    ./configure --prefix="$(cd ../../.. && pwd)/_local/codec-tools"
    make -j4
    make install
)
export PATH="$PWD/_local/codec-tools/bin:$PATH"
nasm -v
```

In a new shell, repeat the `export PATH=...` command from the project root before building the codecs.

#### 8.2. Install a project-local GCC bundle

The repository bootstrapper installs its pinned, checked GCC distribution and notices into `gcc/` without changing
the system compiler. `SWR_OWN_GCC=1` is necessary when a system GCC is already available:

```sh
SWR_OWN_GCC=1 python3 tool/get_deps.py gcc
gcc/bin/x86_64-conda-linux-gnu-gcc --version
```

Allow several gigabytes of free disk space for the toolchain, codec sources, release staging and archive. The Release
Manager defaults to this `gcc/` folder. Do not point the bundle field at `/usr`: the builder copies the selected
toolchain into the release.

#### 8.3. Install shader-reader dependencies

Create a local virtual environment for pip, then install the pinned packages into the project's `.shaderdeps` folder.
This keeps packages out of the system Python while making them available to the system Python used by the release:

```sh
python3 -m venv _local/release-python-tools
_local/release-python-tools/bin/python -m pip install --no-deps --target .shaderdeps -r shader-requirements.txt
python3 -I -c 'import sys; sys.path.insert(0, ".shaderdeps"); import UnityPy, lz4.block; print("Shader dependencies OK")'
```

If creating the virtual environment fails because pip or venv support is missing, install the distribution's Python
venv/pip package. Install into a fresh `.shaderdeps` directory: if it already exists, inspect and move it aside before
recreating it for a different operating system or Python version. Check native-module compatibility on the machine
that will run the release.

#### 8.4. Build the Linux media libraries

The runtime may build without these libraries, but the release builder requires static OpenH264, Opus and VP9
libraries. Installing only the system shared-library packages is not enough. The following source versions were
used for a local CachyOS build: OpenH264 2.7.0, Opus 1.6.1 and libvpx 1.17.0. Use the existing project headers,
and verify source authenticity, compatibility, license notices and redistribution requirements for your build.
These commands download sources and write under `_local/`; use a fresh directory or back up existing files first.

```sh
mkdir -p _local/codec-sources
curl -fL --retry 3 -o _local/codec-sources/openh264-2.7.0.tar.gz \
    https://github.com/cisco/openh264/archive/refs/tags/v2.7.0.tar.gz
curl -fL --retry 3 -o _local/codec-sources/opus-1.6.1.tar.gz \
    https://downloads.xiph.org/releases/opus/opus-1.6.1.tar.gz
curl -fL --retry 3 -o _local/codec-sources/libvpx-1.17.0.tar.gz \
    https://github.com/webmproject/libvpx/archive/refs/tags/v1.17.0.tar.gz
tar -xzf _local/codec-sources/openh264-2.7.0.tar.gz -C _local/codec-sources
tar -xzf _local/codec-sources/opus-1.6.1.tar.gz -C _local/codec-sources
tar -xzf _local/codec-sources/libvpx-1.17.0.tar.gz -C _local/codec-sources
```

Build the static archives; `-j4`/`--parallel 4` may be adjusted for available CPU and memory:

```sh
make -C _local/codec-sources/openh264-2.7.0 -j4 V=No libopenh264.a
cmake -S _local/codec-sources/opus-1.6.1 -B _local/codec-build/opus -G Ninja \
    -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
    -DOPUS_BUILD_TESTING=OFF -DOPUS_BUILD_PROGRAMS=OFF
cmake --build _local/codec-build/opus --parallel 4
mkdir -p _local/codec-build/vpx
(
    set -eu
    cd _local/codec-build/vpx
    ../../codec-sources/libvpx-1.17.0/configure --target=x86_64-linux-gcc \
        --enable-static --disable-shared --disable-vp8 --disable-vp9-encoder --enable-vp9-decoder \
        --disable-examples --disable-tools --disable-docs --disable-unit-tests --as=nasm --enable-pic
    make -j4
)
```

Install the results where the builder expects them. This refuses to overwrite an existing archive:

```sh
(
    set -eu
    for file in runtime/oh264/lin/libopenh264.a runtime/opus/lin/libopus.a runtime/vp9/lin/libvpx.a; do
        if [ -e "$file" ]; then
            echo "Already exists; inspect before replacing: $file" >&2
            exit 1
        fi
    done
    install -Dm644 _local/codec-sources/openh264-2.7.0/libopenh264.a runtime/oh264/lin/libopenh264.a
    install -Dm644 _local/codec-build/opus/libopus.a runtime/opus/lin/libopus.a
    install -Dm644 _local/codec-build/vpx/libvpx.a runtime/vp9/lin/libvpx.a
)
```

These `runtime/*/lin/` archives are local generated files and may appear as untracked files in `git status`; do not
commit them inadvertently. Keep the corresponding sources and notices when needed for redistribution.

#### 8.5. Run checks and build the candidate

Make the manager executable if required, then start it:

```sh
chmod +x ReleaseManager.sh
./ReleaseManager.sh
```

On Linux, the manager displays the detected system Python and Clang paths. Check the `gcc/` toolchain and candidate
folder, select **1. Run automated checks**, then **2. Build candidate**. Changes to source files after the checks
require running them again before building. The manager does not overwrite existing candidates; it can create a
new candidate subfolder.

For a command-line build without the manager's check record, choose an unused output folder:

```sh
python3 launcher/build_release.py --python-home "$(command -v python3)" \
    --toolchain gcc --output _local/my-first-release
```

The builder creates `SonicSuperstarsRecomp-Linux-x64.tar.gz` in that folder. A local verification archive is not
a validated release: repeat the manager's checks and applicable manual validation before publication. Builds can
depend on the host's glibc and other system libraries; the tested CachyOS build required glibc 2.43 or newer.
Validate the actual archive, system Python modules, compiler, graphics and gameplay on each target system. See
[SONIC_INSTALL.md](SONIC_INSTALL.md) and [REGRESSION.md](REGRESSION.md) for details.

### 9. Project conventions

- Read [DEVELOPER_GUIDE.md](DEVELOPER_GUIDE.md) for code layout, runtime flow, and diagnostics.
- Record user-facing or runtime changes in `CHANGELOG.txt`.
- Preserve source-file license headers and follow `LICENSE.txt` and `NOTICE.txt`, including required credits and
  startup-screen terms.
- Do not add game dumps, keys, firmware, save data, or other copyrighted game assets to commits or release archives.
- Explain fixes through a reproducible mechanism, such as a test, trace, log, or replay, rather than trial and error.

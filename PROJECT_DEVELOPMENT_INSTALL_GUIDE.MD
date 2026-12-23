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
git clone https://github.com/elmabroukmarouane/SonicSuperstarsPCRecomp.git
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
default. You can provide an output path as its first argument.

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

The script expects Vulkan-Headers under `external/deps/Vulkan-Headers` or a valid `VULKAN_SDK` environment variable.
Install or provide the headers before running this step.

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

### 8. Build a distributable Linux release (optional)

Release packaging has additional requirements beyond ordinary development builds: a relocatable Python distribution
with Tkinter and its license, a relocatable GCC toolchain with notices, pinned shader-reader dependencies installed
into `.shaderdeps`, SPIR-V Tools (`spirv-opt`), and the required platform media libraries under `runtime/oh264`,
`runtime/opus`, and `runtime/vp9`.

The local release manager can be started with:

```sh
./ReleaseManager.sh
```

Make it executable first if required:

```sh
chmod +x ReleaseManager.sh
```

The manager guides candidate creation and checks. Read [SONIC_INSTALL.md](SONIC_INSTALL.md) and
[REGRESSION.md](REGRESSION.md) for release prerequisites, packaging commands, and required validation. Do not publish
a candidate until the automated checks and applicable manual checks have been completed and recorded.

### 9. Project conventions

- Read [DEVELOPER_GUIDE.md](DEVELOPER_GUIDE.md) for code layout, runtime flow, and diagnostics.
- Record user-facing or runtime changes in `CHANGELOG.txt`.
- Preserve source-file license headers and follow `LICENSE.txt` and `NOTICE.txt`, including required credits and
  startup-screen terms.
- Do not add game dumps, keys, firmware, save data, or other copyrighted game assets to commits or release archives.
- Explain fixes through a reproducible mechanism, such as a test, trace, log, or replay, rather than trial and error.

# Sonic Superstars Recomp

The release contains no game files, keys, firmware, or precompiled game code. Supply your own already-extracted
Sonic Superstars folder containing `exefs/main`, `exefs/main.npdm`, and `romfs/`. The installer does not extract
encrypted packages.

## Install and play

Download and extract the release for your operating system. On Windows, open `SonicSuperstarsLauncher.exe`; on Linux,
open `SonicSuperstarsLauncher`. Linux requires `python3` with Tkinter, ctypes and zlib on PATH, compatible with the
release's bundled shader dependencies. Choose the extracted folder and select **Install game**. Setup compiles locally and
copies the game data into the release's `data/game/` folder. This takes time and requires free disk space. Select
**Play** when setup completes. GCC `-O1` and the more optimized GCC `-O2` are also available; `-O2` takes longer but
may improve game performance. You can adjust CPU core threads; more threads use more CPU and memory. Compilation time
depends on the PC. The progress percentage is for the current stage, not the whole installation.

**Faster install (Clang-O1)** is selected by default in the launcher. It compiles translated chunks with Clang and links with GCC. Windows
releases can bundle Clang; otherwise the launcher offers to install it. Linux can use a locally installed Clang.
This option has not yet been validated in gameplay or on Linux. GCC remains the command-line default.

Alternatively, add the extracted release to RecompLauncher and use its setup screen. The release includes a
`recomplauncher.json` profile.

The installer will not overwrite an existing installation. Keep `data/game/Sonic Superstars_data/save/` backed up.
If setup fails, its log reports the location of partial files; remove them only after checking their contents.
The partial folder also contains `setup.log` with the compiler output. A retry creates a new partial folder and
does not reuse or remove a previous attempt.

Select **Settings** after installation to adjust game and graphics options, keyboard assignments, and controller
buttons. Close the game before changing settings. Vulkan is the default for new installations when a Vulkan
1.3-capable discrete or integrated GPU and the .NET 10 runtime are available; otherwise the launcher offers OpenGL.
On the Play page, **Choose background** lets you select your own PNG screenshot; its path is saved locally in
`data/launcher-background.txt`. The release does not include game screenshots.
The launcher can offer to install .NET and Clang through WinGet, or through the package manager and `pkexec` on
Arch/CachyOS and Ubuntu/Debian, after your approval. These installations can change system packages and require
administrator authorization. Linux package availability depends on configured repositories.
Software Vulkan is not supported. If an older installation has software Vulkan selected, open Settings and save
either OpenGL or Vulkan. The basic Vulkan hardware probe detected an NVIDIA GTX 1070; this does not validate the
renderer. Internal resolution scaling is experimental on Vulkan and enabled by default. Some effects may fall
back to native resolution or render incorrectly; set `NXRT_VK_INTERNAL_SCALE_EXPERIMENTAL=0` before launch to
disable it. The scale setting is shared with OpenGL. The resulting resolution depends on the game's base resolution.
For example, 2x scales 1920x1080 to 3840x2160, and 3x scales 1280x720 to 3840x2160.
OpenGL scaling still needs validation and may produce incorrect effects for some shaders or changing resolutions.
HDR output and automatic GPU-driver installation are not yet implemented.
After installation, the launcher asks whether to prepare Vulkan shaders from your own game files. This can take
30 minutes or longer, requires .NET 10 and temporary disk space, and can be cancelled. Preparation uses the selected
CPU core threads, up to four workers. Close the game while preparing.
The bundled Windows `spirv-opt` may require the Microsoft Visual C++ Redistributable. Prepared entries remain in
the game folder and are reused on a later attempt. Use **Prepare shaders** in the launcher to run it later or for
an existing installation. Command-line and RecompLauncher setup do not show this prompt; open the launcher afterward.
Preparation translates discoverable graphics and compute stages to Vulkan SPIR-V, not GPU driver pipelines. Some
shaders are discovered only during gameplay, and OpenGL and Vulkan can still compile shaders or pipelines on first use.
Updating the Vulkan shader translator may rebuild its shader cache on the next launch, causing temporary
compilation stutter. Existing game files and saves are not removed.

The two Sonic compatibility options are enabled in the installed game's INI. The map option omits added lighting
for one material; the texture-refresh option can increase CPU and memory bandwidth use. Set the corresponding
`sonic_map_base_lighting` or `sonic_texture_refresh` value to `0` to disable a workaround.

## Building release archives

Build each archive on its target x64 operating system. Windows requires a relocatable Python distribution with
Tkinter, its license, `python.exe` and `pythonw.exe`. Linux uses the system `python3` from PATH, both for building
and on the target machine; Python and Clang are not bundled. Each platform also requires a relocatable native GCC
toolchain with license notices. The GCC tree needs
`Library/bin/x86_64-w64-mingw32-gcc.exe` or `bin/gcc.exe` on Windows, or `bin/gcc` on Linux.
The Windows Python distribution is separate from the interpreter running the builder. Python's Tkinter,
ctypes, and zlib imports are checked before compilation and again in the staged release.
For shader preparation, install the pinned reader dependencies for the selected Python into the
project's `.shaderdeps` folder before building. For example, on Windows:

```text
python\python.exe -m pip install --no-deps --target .shaderdeps -r shader-requirements.txt
```

On Linux, use `python3` from PATH in the same command. Recreate `.shaderdeps` when changing Python version or target
operating system, and ensure the target Linux Python can load its native modules. The builder checks these dependencies and bundles them with
their notices. It also requires `spirv-opt` from SPIRV-Tools on the build host and packages that executable;
validate the executable and its runtime-library compatibility on each target platform before distribution.

```text
python launcher/build_release.py --python-home <windows-python-folder-or-linux-python-executable> --toolchain <portable-gcc> --output <release-folder>
```

For the optional Windows Clang mode, additionally provide `--clang-home <llvm-distribution>` and
`--clang-notices <notices-folder>`. The latter must contain the licenses and third-party notices for that exact
distribution. The builder copies Clang and its builtin headers, then checks that its output links and loads with
the bundled GCC. It supports the project's GCC sysroot and WinLibs-style MinGW header layouts.
Validate the complete game build and gameplay before recommending Clang.
The Windows Release Manager selects the project's `clang` and `clang/notices` folders by default; both must be
populated with a matching distribution and its notices. Clear both fields to build without Clang.

The build host also needs Git, native GCC, G++, `ar`, Vulkan SDK headers and `glslang`, as well as a checkout of this
repository and the compiler and libraries required to build the SwitchRecomp runtime (see `README.md`). The builder
compiles the Vulkan backend and includes its source and the shader translator. The imported NVN backend is based on
Switch2RECOMP commit `63e385b82edd2ecfb2963e983631fad7457ca9d9`.
Provide the appropriate OpenH264, Opus, and VP9 static libraries under `runtime/oh264`, `runtime/opus`, and
`runtime/vp9` for the target platform. The release builder rejects missing media libraries, checks Python and the bundled compiler, compiles
the runtime from the current source, and rejects recognized game files and sensitive files from the package.
Validate each archive on its target platform before distribution.

SwitchRecomp is licensed under the GNU AGPL v3 and retains the notices and startup screen described in
`LICENSE.txt` and `NOTICE.txt`. Bundled Windows Python and GCC keep their own license notices. Before distributing an
archive, verify the redistribution and corresponding-source obligations of the exact bundled compiler and libraries.

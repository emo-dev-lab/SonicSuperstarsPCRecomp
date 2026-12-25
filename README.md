# Sonic Superstars Recomp

<a href="https://recomplauncher.com/game/sonicsuperstarspcrecomp" target="_blank">
  <img src="https://recomplauncher.com/assets/press/launcher/badge-dark.svg" alt="Get it on RecompLauncher" height="48">
</a>
<br />
<a href="https://quiverlauncher.com/apps/sonic-superstars-sonic-superstars-pc-recomp">
  <img src="https://quiverlauncher.com/badges/available-on-quiver.png" alt="Available on Quiver Launcher" height="56" />
</a>
<br />
<br />

A static recompilation project and launcher for **Sonic Superstars** (targeting the **USA v1.1.8** updated game data, not a base-only dump), built on top of **SwitchRecomp** with a Vulkan/OpenGL NVN runtime and shader translation tooling.

## What's new from v0.0.3-alpha

- **Dual Title ID support:** Validation now accepts both `0x01008F701C074000` and `0x0100086017A72000` (targeting USA and EUROPEAN v1.1.8 updated game data and Asia version base game).
- **Updated test suite:** `tests/test_sonic_setup.py` now exercises dump validation and nested-output checks across both supported Title IDs using `subTest`.

> **Work in progress / Legal notice:** No game files, keys, firmware, or precompiled game code are included. You must supply your own legally obtained, already-extracted game folder containing `exefs/main`, `exefs/main.npdm`, and `romfs/`. The installer does not extract encrypted packages.

## Quick start

1. Download and extract the Windows x64 or Linux x64 release archive.
2. Run `SonicSuperstarsLauncher.exe` (Windows) or `SonicSuperstarsLauncher` (Linux).
3. Select your extracted **Sonic Superstars (USA v1.1.8)** folder containing `exefs` and `romfs`.
4. Click **Install game** to compile locally into `data/game/`, then click **Play** when finished.

- **Linux UI tip:** Maximize the launcher window (including in **Settings**) so all controls remain visible.
- **RecompLauncher:** Add the extracted release using its included `recomplauncher.json` profile. By design, starting from RecompLauncher opens `SonicSuperstarsLauncher.exe` instead of jumping straight into the game so you can prepare your Vulkan shaders first—helping prevent heavy stutter, missing artifacts, and visual glitches in-game.

> **First-run note:** On the first launch (and occasionally on later launches), the game may sit on a **black screen** for a short while before starting. This is normal—please wait for it to finish loading, and everything will run normally afterward.

## Requirements

- **OS:** Windows (x64) or Linux (x64).
- **Linux launcher runtime:** `python3` on `PATH` with `tkinter`, `ctypes`, and `zlib` compatible with the release's bundled shader dependencies.
- **Graphics (Vulkan default):** Vulkan 1.3-capable GPU and the **.NET 10** runtime (OpenGL is offered as a fallback when unavailable).
- **Disk space & time:** Local compilation and optional shader preparation require substantial free disk space and can take a long time depending on CPU cores and memory.

## Features

- **Launcher & setup:** Guided installation (`data/game/`), GCC `-O1` / `-O2` profiles, configurable CPU thread counts, and **Clang-O1** faster-install support (experimental; compiles chunks with Clang and links with GCC).
- **Rendering:** Vulkan and OpenGL backends, with custom PNG background selection on the Play page (`data/launcher-background.txt`).
- **Scaling & input:** Internal resolution scaling (shared setting; Vulkan scaling is experimental), plus keyboard and controller configuration in **Settings**.
- **Optional shader prep:** Translates discoverable graphics/compute stages to Vulkan SPIR-V ahead of play (reusable across retries; Windows `spirv-opt` may require the Visual C++ Redistributable).
- **Compatibility toggles:** INI options for `sonic_map_base_lighting` and `sonic_texture_refresh`.

## Saves, logs, and helper prompts

- **Backups:** Existing installs are not overwritten, but keep `data/game/Sonic Superstars_data/save/` backed up manually.
- **Failed installs:** Check the reported partial folder and `setup.log` before deleting anything; retries create a new partial folder.
- **System prompts:** Depending on platform and approval, the launcher may offer to install .NET 10 or Clang via WinGet or system package managers (`pkexec` on Arch/CachyOS and Ubuntu/Debian).

## Known limitations

- **Early release:** Expect performance drops, shader/pipeline compilation stutter, and visual glitches.
- **Vulkan scaling:** Experimental and enabled by default on Vulkan; some effects may fall back to native resolution or break. Set `NXRT_VK_INTERNAL_SCALE_EXPERIMENTAL=0` before launch to disable it. Currently **not working on Linux**; OpenGL scaling also still needs validation.
- **Software Vulkan:** Not supported. If an older setup has software Vulkan selected, open **Settings** and re-save Vulkan or OpenGL.
- **Hardware probe caveat:** Basic Vulkan device detection does not guarantee full renderer correctness.
- **Missing features:** HDR output and automatic GPU driver installation are not implemented yet.
- **Clang-O1:** Not yet validated in full gameplay or on Linux (GCC remains the CLI default).

## Building from source

Build each archive on its target x64 OS using the repo's scripts (`ReleaseManager.bat`, `ReleaseManager.sh`, `build_runtime.bat`, and `launcher/build_release.py`).

1. Ensure Git, native GCC/G++, `ar`, Vulkan SDK headers, `glslang`, and the runtime prerequisites are installed (see `PROJECT_DEVELOPMENT_INSTALL_GUIDE.MD` and `DEVELOPER_GUIDE.md`).
2. Place target-platform static libraries under `runtime/oh264`, `runtime/opus`, and `runtime/vp9` (plus SPIRV-Cross / shader translator assets under `runtime/spvc` and `tools/nxshader/` as required by the build).
3. Populate `.shaderdeps` from `shader-requirements.txt` for the target Python environment:

```bash
python3 -m pip install --no-deps --target .shaderdeps -r shader-requirements.txt
```

## Support & community

- **Patreon:** Support development on [EMODEVLAB Patreon](https://www.patreon.com/cw/EMODEVLAB).
- **YouTube:** Follow progress, playtests, and upcoming releases on [EMO Dev Lab](https://www.youtube.com/@emo-dev-lab).

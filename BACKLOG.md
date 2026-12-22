# Sonic Superstars Recomp backlog

## Done
- [x] Game-free local installation and Windows launcher.
- [x] Release manager with automated checks, candidate builds and manual publication evidence.
- [x] Optional bundled Windows Clang compiler and GCC installation modes.
- [x] OpenGL compatibility fixes for the previously validated cinematics, transition and map artifacts.
- [x] Put Clang first, rename the CPU thread control and show installation elapsed time.
- [x] Offer consent-based .NET 10 and Clang installation through supported system package managers.
- [x] Use Vulkan for new installations when basic hardware and .NET prerequisites are present; offer OpenGL in the launcher otherwise.
- [x] Replace the OpenGL resolution text field with scale choices, preserving custom values.
- [x] Offer cancellable post-install Vulkan shader preparation, with a launcher action for existing installations.
- [x] Display per-stage progress percentages and align the launcher compiler and CPU thread controls.
- [x] Parallelize offline shader preparation with up to four workers; a small Windows sample matched serial output and ran faster.
- [x] Fix out-of-bounds floating-point shader register reads past RZ.

## In progress
- [ ] Download and launch a compatible, vendor-specific Vulkan GPU driver installer with user consent. A GPU is hardware and cannot itself be downloaded; drivers may be proprietary.
- [ ] Complete Vulkan internal resolution scaling. Experimental scaling is enabled by default and can be disabled with `NXRT_VK_INTERNAL_SCALE_EXPERIMENTAL=0`. Guarded single-sample 2D target resizing, pass-wide selection and shader/alias fallback are connected. Presentation alias transitions are serialized with replay and have a mocked ordering test; fractional partial uploads have GPU transfer tests. Real-GPU alias transitions, shader-cache compatibility, unsupported image types, direct batch/cache tests, and further end-to-end validation remain.
- [ ] Complete and validate OpenGL internal scaling, including integer-coordinate shader sampling, texture-size queries and live rescaling. Initial render-target uploads and fractional scissor boundaries have been corrected but need GPU validation.
- [ ] Detect HDR-capable displays and add actual HDR output; current Vulkan presentation is SDR.
- [ ] Validate offline shader preparation and improve coverage. Local discovery matched 50 of 65 existing runtime shader keys; Vulkan driver pipeline compilation still happens at runtime.
- [ ] Investigate post-install shader preparation prompts for command-line and RecompLauncher setup; currently the standalone launcher provides the prompt and action.

## To do / validation
- [ ] Validate the consent-based .NET 10 installation on Windows and supported Linux distributions.
- [ ] Validate Clang installation and gameplay with a complete game build.
- [ ] Validate Linux builds and installers on the supported distributions.
- [ ] Validate Vulkan on Intel and AMD hardware and compare remaining effects with the reference.
- [ ] Investigate remaining missing OpenGL effects.
- [ ] Add window resolution, monitor selection, anti-aliasing and filtering settings.
- [ ] Add audio, overlay and custom in-game settings.
- [ ] Resolve the remaining SwitchRecomp launcher/game icon feedback without removing required attribution.
- [ ] Investigate further installation-time improvements.
- [ ] Restore or replace missing historical audio, recording and homebrew GPU regression checks.
- [ ] Investigate any remaining shader-tool file-handle warnings beyond the paths covered by automated tests.
- [ ] Add macOS support in a future update.

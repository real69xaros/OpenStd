<p align="center"><img src="data/openstd.png" width="140" alt="OpenStd"></p>
<h1 align="center">OpenStd</h1>
<p align="center">A launcher for Roblox and Roblox Studio on Linux, with separate settings for each.<br><a href="README.el.md">Ελληνικά</a></p>
<p align="center"><img src="docs/screenshot.png" width="820" alt="The OpenStd window"></p>

OpenStd downloads the macOS versions of Roblox and Roblox Studio from Roblox's own servers and runs them with
[Rosemary](https://github.com/microlift/rosemary). It does not need Stud, Vinegar or Wine.

> **2.0 is new.** The window text is in Greek for now.

Measured on one laptop (i5-12450H, RTX 3050 4 GB, 2560x1440), standing still in a heavy place with the same place open in Studio:
45-54 FPS with shared settings, about 190-203 FPS with the "Μέγιστα FPS" preset, which renders at half resolution on the lowest graphics.

## What it does

- **Separate settings for Roblox and Studio.** Studio can idle at 5 FPS in the background while the game gets the graphics card.
- **Picture:** render resolution with upscaling, sync mode, FPS cap, OpenFG frame generation, choice of graphics card for each program.
- **Graphics:** quality, textures, model detail, MSAA, grass, sky, lighting. Only flags on Roblox's own allowlist are written.
- **Memory:** compresses memory Studio is not using (zram), and can turn off Script Analysis, which uses many GB in places with thousands of scripts.
- **Processor:** a fast core for the game's main thread, and a priority for each program.
- **Settings for one place:** a place can have its own profile. "Ρεκόρ FPS" is for places about the number: tiny window, lowest picture.
- **Shaders:** five looks (realistic, cinematic, vivid, sunset, sharper) with glow, local contrast, sharpening and colour, and a strength setting. They change while you play. The runtime draws them over the finished frame, so nothing is added to Roblox. They cost about 1 ms of graphics card time per frame at 2560x1440 on an RTX 3050 laptop: about 265 FPS became 204 in one light place. They see only the picture, not its depth, so there are no new shadows or reflections, and they also touch the game's own menus.
- **Several Studios at once:** each opens as its own program with its own memory limit. Roblox itself stays at one game.
- **Ultra Realistic preset:** the highest graphics, textures and model detail with 4x MSAA at full resolution, and the realistic shader. About 180 FPS without the shader in one light place at 2560x1440; heavy places run lower.
- **Longer frame queue:** `mailbox` no longer holds the frame rate at a small multiple of the display's refresh rate.
- **Direct presentation:** frames go to the screen without an extra copy. In one place, full window and full resolution on a 144 Hz laptop screen: 649-675 FPS instead of 575-578. Turn it off if camera motion looks uneven.
- **Stuck graphics card link:** the window tells you when the card stays at the slowest PCIe speed while you play, which can cut the frame rate to a fraction.
- **Places:** open your places in Roblox or Studio with one click, and add them to your app menu.
- **Presets, import and export**, `roblox:` links and `.rbxl` files.
- Your sign-in is kept in the system keyring while Roblox is closed.

## Install

You need Python 3.11+, GTK 4 with libadwaita, PyGObject, git, Rust 1.99+, clang, lld, glslc, glslang, SDL 3 and WPE WebKit (for sign-in pages).

```bash
git clone https://github.com/real69xaros/OpenStd.git
```

```bash
./OpenStd/install.sh
```

The first install builds Rosemary, which takes several minutes. Roblox and Studio are downloaded the first time you open them (about 1.4 GB on disk).
`./uninstall.sh` removes the program and leaves Roblox, Studio and your settings.

## Command line

```
openstd player [PLACE_ID]                 openstd free      compress idle memory now
openstd studio [PLACE_ID UNIVERSE_ID]     openstd status    memory and frame rate
openstd preset [NAME]                     openstd import-stud
```

## Good to know

- OpenStd is not made or approved by Roblox. It does not change Roblox's code, and it does not automate or bypass anything.
- Roblox may ignore some graphics flags.
- Discord status, themes and sounds, which Stud has, are not in OpenStd.

## Credits and licences

OpenStd's own code is [MIT](LICENSE). The installer builds these separate programs from their own source:

- [Rosemary](https://github.com/microlift/rosemary) (GPL-3.0), from [the Stud project's branch](https://github.com/CatPieLeaf/rosemary-stud), which adds the options for background FPS, render scale and core placement. Our changes to it, the shaders included, are in [patches](patches) and are GPL-3.0 too.
- [OpenFG](https://github.com/sky-is-green/openfg) (MIT), with AMD FidelityFX optical flow (MIT).

[Stud](https://github.com/CatPieLeaf/Stud) by CatPieLeaf showed how to run the macOS client well on Linux, and OpenStd owes it a lot. Its code is not included here.

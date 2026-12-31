<div align="center">
  <img src="data/openstd.png" width="140" alt="OpenStd logo">
  <h1>OpenStd</h1>
  <p><b>Roblox Studio on Linux, with less RAM and one click to your place.</b></p>
  <p>English · <a href="README.el.md">Ελληνικά</a></p>
</div>

<p align="center"><img src="docs/screenshot.png" width="820" alt="The OpenStd window: launch button and memory on the left, settings on the right"></p>

OpenStd is a launcher and control panel for Roblox Studio running on
[Stud](https://github.com/CatPieLeaf/Stud). It opens your place directly, shows how much memory
Studio uses, and moves the memory Studio is not using out of RAM.

It does not change or replace Roblox Studio itself.

## Features

- **Launch your place** in one click, without the Studio start page
- **Live memory view**: RAM, compressed memory and a five-minute graph
- **Automatic trimming** of idle memory while you work, with a limit you choose
- **Script Analysis switch**, the biggest memory saver on places with many scripts
- **Graphics settings** for Studio: quality, MSAA, grass, sky, lighting
- **Profiles**: light, balanced, quality
- **Stud settings**: background FPS, GameMode, MangoHud

The app is in Greek for now. Translations are welcome.

## Results

Measured on one laptop (i5-12450H, 16 GB RAM, RTX 3050, CachyOS). Yours will differ.

| Test | Before | After |
|---|---|---|
| Large place (309,000 instances, about 5,000 scripts), Script Analysis off: total memory | 16.3 GB | 5.6 GB |
| Roblox's Modern City template after 4 playtests, with trimming: RAM | 4.5 GB | 3.2 GB |

"Total" counts compressed memory too. "RAM" is only what stays in RAM.

## Requirements

- Linux with cgroup v2 and systemd (most current distributions)
- Swap, ideally zram
- [Stud](https://flathub.org/apps/io.github.catpieleaf.Stud) from Flathub, with Studio opened at least once
- Python 3 with PyGObject and pycairo, GTK 4, libadwaita 1.4 or newer

<details>
<summary>Packages by distribution</summary>

```bash
# Arch, CachyOS, Manjaro
sudo pacman -S --needed python-gobject python-cairo gtk4 libadwaita
```

```bash
# Fedora
sudo dnf install python3-gobject python3-cairo gtk4 libadwaita
```

```bash
# Debian, Ubuntu
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-adw-1
```

OpenStd has only been tested on CachyOS.
</details>

## Install

```bash
git clone https://github.com/real69xaros/OpenStd.git
cd OpenStd
./install.sh
```

Then open **OpenStd** from your app menu. It installs into your home folder and does not need root.
To update, run `git pull` and `./install.sh` again. To remove it, run `./uninstall.sh`.

### Set your place

Scroll down to **Place** and fill in the name, Place ID and Universe ID. The Place ID is the number in
the place's URL. For the Universe ID, open the experience in the
[Creator Dashboard](https://create.roblox.com/dashboard/creations): it is the number in that URL.

## Command line

| Command | What it does |
|---|---|
| `openstd run` | Start Studio and trim its idle memory while it is open |
| `openstd free` | Trim now |
| `openstd status` | Show Studio's memory use |

If the command is not found, use `~/.local/bin/openstd`.

## How it works

**Trimming.** Studio keeps memory after you stop a playtest. Every 15 seconds OpenStd checks Studio, and
if it is over your limit it asks the kernel, through cgroup v2 `memory.reclaim`, to move up to 256 MB of
idle pages to swap. With zram they stay in RAM, compressed. Nothing is thrown away: a page that is needed again
is read back. If Studio reads a lot back, OpenStd stops for a while so it does not slow you down.

**Script Analysis.** Studio checks every script for problems in the background. On places with thousands of
scripts this can take many gigabytes. With it off, you do not see those warnings while you write code.

**Settings.** OpenStd edits Stud's and Studio's own settings files, and only while they are closed.

## Good to know

- A limit that is too low can cause stutter. 2500 MB is a good start.
- Roblox can ignore some graphics flags.
- The Stud settings also apply to the Roblox Player.
- Very large places still need a lot of memory. Removing old backups from `ServerStorage` helps.

## Troubleshooting

| Problem | Try |
|---|---|
| Memory does not go down | Check that `swapon --show` lists something, then read `$XDG_RUNTIME_DIR/openstd.log` |
| "Stud is already running" | Studio can take about 30 seconds to close. Wait and try again |
| Changes do not apply | Close Studio and the Roblox Player. OpenStd writes them then |

## Contributing

Issues and pull requests are welcome. For memory problems, include your distribution, your kernel version
(`uname -r`) and the output of `openstd status`.

## License

[MIT](LICENSE). OpenStd is not affiliated with Roblox Corporation or with Stud.

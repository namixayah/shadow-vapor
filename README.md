# Shadow Vapor

A cut cherry blossom desktop for Ubuntu: a boot menu, a startup screen, a login
screen and a [niri](https://github.com/niri-wm/niri) desktop that share one
wallpaper and two custom typefaces.

![An empty workspace](docs/desktop.png)

| Boot menu | Starting up | Login |
| --- | --- | --- |
| ![](docs/boot.png) | ![](docs/startup.png) | ![](docs/login.png) |

## Install

You need Ubuntu 26.04 or newer, on an Intel, AMD or Arm computer.

```bash
curl -fsSL https://raw.githubusercontent.com/namixayah/shadow-vapor/main/get.sh | bash
```

This downloads the files to `~/.local/share/shadow-vapor` and sets up the desktop. It
asks for your password to install packages. You can read
[the script](get.sh) first.

Restart. On the login screen click your name, then the gear button in the corner, pick
**Niri** and log in. If Niri is not there, run `~/.local/bin/shadow-vapor check`.

If you like it, add the rest, one at a time:

```bash
shadow-vapor login
```
```bash
shadow-vapor boot
```

**Only want the terminal?** This works on any desktop and on older Ubuntu versions:

```bash
curl -fsSL https://raw.githubusercontent.com/namixayah/shadow-vapor/main/get.sh | bash -s -- terminal
```

**To update**, run the first command again, or:

```bash
shadow-vapor update
```

It updates every step you installed. If you changed `niri/config.kdl` or `foot/foot.ini`,
your version stays and the new one is saved next to it, ending in `.new`.

To undo all of it:

```bash
shadow-vapor remove
```

**Where niri comes from.** Ubuntu 26.04 does not include niri or Quickshell. The
installer adds `ppa:avengemedia/danklinux`, a community package source that is not
run by Ubuntu. On an Arm computer (such as an NVIDIA DGX Spark) the installer always builds both
from their source code, which takes 15 to 30 minutes; it does the same on any
computer where that package source has no packages. If you would rather not use it at all, or it stops
working, build both from their source code:

```bash
curl -fsSL https://raw.githubusercontent.com/namixayah/shadow-vapor/main/get.sh | bash -s -- --from-source desktop
```

**If the login screen ever fails,** press Ctrl+Alt+F3, log in there, and run
`~/.local/bin/shadow-vapor remove`.

## Keys

Mod is the Super (Windows) key. Everything else is niri's default; Mod+Shift+/ shows the list.

| Keys | What it does |
| --- | --- |
| Mod+D | Open an app (the quick menu) |
| Mod+Space | All apps: 始 START, the app drawer with search and categories |
| Mod+S | Settings |
| Mod+T | Open a terminal |
| Mod+Left, Mod+Right | Go to the next window |
| Mod+R | Change the window's width |
| Mod+F | Fill the screen's width |
| Mod+O | See all workspaces |
| Mod+Q | Close the window |
| Mod+B | Show or hide the bottom buttons |
| Super+Alt+L | Lock |

The screen locks after 10 minutes. Change that in `~/.config/niri/config.kdl`.

## Settings and the app drawer

Mod+S opens Settings, Mod+Space the app drawer. Both came over from shdntw//sakura and
work the same on Arm (such as an NVIDIA DGX Spark) and on Intel / AMD.

Settings has these pages: display (scale, resolution, rotation, main screen), input (keyboard
layout, touchpad), keys (change, turn off or add hotkeys), sound, network, Bluetooth, power,
update and system.

Settings writes only `~/.config/niri/shadow-vapor-settings.kdl`, which your `config.kdl`
includes at the end. niri checks every change before using it, so a wrong value leaves
everything as it was. Delete that file to undo all of Settings' changes.

The update page lists Ubuntu's updates (apt, snap, Flatpak) and installs them in a terminal.
**Update Shadow Vapor** runs `shadow-vapor update`, which rebuilds niri and Quickshell on Arm.

## Touch

![The on-screen keyboard and the app menu](docs/touch.png)

Made for a touchscreen laptop such as the ASUS ProArt P14.

- **Keyboard** at the bottom of the screen opens an on-screen keyboard. The lock and login
  screens have their own.
- **Touch** next to it turns the touchscreen off and on. When it is off, use the touchpad or
  `Mod+Shift+T` to turn it back on.
- In the overview, drag with one finger to scroll, and hold a window to move it.

## Terminal

![The terminal](docs/terminal.png)

The prompt shows the folder, the git branch and whether the last command failed. These
commands come with it:

| Command | What it does |
| --- | --- |
| `sysinfo` | Shows the wordmark, your computer, and memory and disk use |
| `words HeLLo` | Writes a word in Kagezakura Cut. Capitals and small letters look different |
| `meter 60` | Draws a solid progress line |

To open terminals without the wordmark, put `SHADOW_VAPOR_QUIET=1` near the top of `~/.bashrc`.

## What is where

| Folder | What it is |
| --- | --- |
| `niri/` | niri settings |
| `quickshell/` | bar, bottom buttons, app menu, wallpaper, lock and login screens |
| `apps/` | the app drawer, Settings and the updater (Python and GTK 4) |
| `greetd/` | starts the login screen |
| `grub/`, `plymouth/` | boot menu and startup screen |
| `foot/`, `terminal/` | terminal colors and the bash prompt |
| `fonts/` | Kagezakura Cut (abstract) and Kagezakura Mono (readable) |
| `wallpaper/` | the wallpaper, as SVG and 4K PNG |
| `build/` | scripts that draw the fonts and pictures |

## Different from the mockup

niri draws window frames as plain rectangles, so windows have a thin pink outline
instead of cut corners and a letter in the corner. Everything else follows it.

## License

- Code, themes and wallpaper: [MIT](LICENSE).
- The two typefaces in `fonts/`: [SIL Open Font License 1.1](fonts/OFL.txt).
- `niri/config.kdl`: GPL-3.0-or-later, because its key list comes from
  [niri's default config](https://github.com/niri-wm/niri/blob/v26.04/resources/default-config.kdl).

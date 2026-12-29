# Shadow Vapor

A cut cherry blossom desktop for Ubuntu: a boot menu, a startup screen, a login
screen and a [niri](https://github.com/niri-wm/niri) desktop that share one
wallpaper and two custom typefaces.

![An empty workspace](docs/desktop.png)

| Boot menu | Starting up | Login |
| --- | --- | --- |
| ![](docs/boot.png) | ![](docs/startup.png) | ![](docs/login.png) |

## Vapor: the new desktop

Vapor does not use niri. It has its own Wayland compositor, written in C with
[wlroots](https://gitlab.freedesktop.org/wlroots/wlroots) 0.19 or 0.20, and its own bar, command line,
panels, terminal, file viewer and lock screen. It installs next to the desktops you have,
together with the matching login and boot screens. The login screen is still drawn by niri.
Vapor has only been tested on simulated screens and Wi-Fi so far.

```bash
curl -fsSL https://raw.githubusercontent.com/namixayah/shadow-vapor/main/get.sh | bash -s -- vapor
```

The same line works on **Omarchy** 4 or newer, on Intel, AMD and Arm. Vapor and its login screen go next to
Omarchy, which keeps its own startup screen. `shadow-vapor remove` brings Omarchy's login screen back.

Restart, type your password, and Vapor starts. The Desktop button on the login screen has your other desktops.

- Apps fill the screen, and one is in front. The others wait as **folders** on the background, which shine through
  faintly. Alt+Tab switches, and Windows+Tab shows every window. Click a folder to open it when nothing covers it.
- Apps are see-through, and the city behind them moves. Change both in Settings, Screen.
  `Windows+Shift+O` makes apps solid, and see-through again.
- Press the Windows key to type a command or search. Each word is explained as you type.
- **Windows+Down** makes room for the command line, and once more turns the window into a folder too. Windows+Up
  fills the screen again. The top bar has buttons for the same, and Windows+F hides the bar.
- **Two screens:** each has its own windows. Windows+Left and Right go to the other one, with Shift they take the
  window along. Settings, Screen chooses their places and which one has the bar.
- Type `settings`, or a page such as `settings wifi`, on the command line or in a terminal.
- Settings, Default apps chooses what opens pictures, videos, web pages and the rest.
- The mouse is off while you type and in the terminal. Touch still works.
  **Windows+M** keeps the mouse on, for when something gets stuck. Press it again to go back.
- **Terminal:** tabs, splits, find, links and text size. Ctrl+Shift+P lists everything.
- **Files:** a text file manager for the keyboard that also takes clicks and touch. It copies, moves,
  renames, zips, searches, undoes and has a trash. Press `m` for all keys. `vapor-browse` runs it in any terminal.
- **Settings, Updates** shows what is new in Vapor and your system and installs it. `vapor-update` does the same.
- Settings, Wi-Fi, Bluetooth, sound and power are panels for the keyboard: arrows, Enter, Esc.
- Wi-Fi covers open, OWE, WPA2 and WPA3 networks, and work or school networks (PEAP, TTLS, TLS, PWD).
- Your settings are in `~/.config/vapor/vapor.conf`. The log is `~/.local/state/vapor.log`.
- Black screen? Choose **Vapor (safe graphics)** on the login screen, and send what `vapor-report` prints.

`vapor/tests` has the checks: `python3 vapor/tests/test_text.py` needs nothing else, and
`wifi-vm.sh` signs in to real access points on simulated radios.

## Install

You need Ubuntu 26.04 or newer, on an Intel, AMD or Arm computer. On Omarchy, this installs
[Vapor](#vapor-the-new-desktop) instead of the niri desktop described below.

```bash
curl -fsSL https://raw.githubusercontent.com/namixayah/shadow-vapor/main/get.sh | bash
```

This downloads the files to `~/.local/share/shadow-vapor` and sets up the desktop, the
login screen, the boot menu and the startup screen. It asks for your password to install
packages. You can read [the script](get.sh) first.

Restart, type your password on the new login screen, and Niri starts. The **Desktop**
button there picks another desktop, such as Ubuntu's own.

If the new login screen does not appear within a minute, your old one comes back by
itself. `~/.local/bin/shadow-vapor check` then shows what went wrong.

**Only want the desktop?** This keeps your own login and boot screens:

```bash
curl -fsSL https://raw.githubusercontent.com/namixayah/shadow-vapor/main/get.sh | bash -s -- desktop
```

**Only want the terminal?** This works on any desktop and on older Ubuntu versions:

```bash
curl -fsSL https://raw.githubusercontent.com/namixayah/shadow-vapor/main/get.sh | bash -s -- terminal
```

**To update**, run the first command again, or:

```bash
shadow-vapor update
```

If you have the desktop, this adds the login and boot screens too, unless you chose only
the desktop. If you changed `niri/config.kdl` or `foot/foot.ini`,
your version stays and the new one is saved next to it, ending in `.new`.

To undo all of it:

```bash
shadow-vapor remove
```

**Where niri comes from.** Ubuntu 26.04 does not include niri or Quickshell. The
installer adds `ppa:avengemedia/danklinux`, a community package source that is not
run by Ubuntu, with packages for Intel, AMD and Arm computers. If it has none for your
computer, the installer builds both from their source code, which takes 15 to 30 minutes.
To always build them yourself:

```bash
curl -fsSL https://raw.githubusercontent.com/namixayah/shadow-vapor/main/get.sh | bash -s -- --from-source all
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
| Mod+Shift+Left, Right | Move the window left or right, then on to the next screen |
| Mod+Shift+Up, Down | Move the window up or down, then on to the next workspace |
| Mod+Alt+Left, Right | Stack the window with its neighbor, or take it out again |
| Mod+Alt+Up, Down | Make a stacked window taller or shorter |
| Mod+Ctrl+Alt+arrows | Go to another screen |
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
**Update Shadow Vapor** runs `shadow-vapor update` (it rebuilds niri and Quickshell if they were built from source).

## Battery

The top bar shows how full the battery is and how long it will last, or how long until it is
full while charging. It turns red at 15% or less. Computers without a battery do not show it.

## Touch

![The on-screen keyboard and the app menu](docs/touch.png)

Made for a touchscreen laptop such as the ASUS ProArt P14.

- **Touch**, in the bottom right corner, turns the touchscreen off and on. When it is off,
  use the touchpad or `Mod+Shift+T` to turn it back on.
- **Keyboard** opens an on-screen keyboard. The button is only there while touch is on. The
  lock and login screens have their own keyboard.
- **Apps** opens the app menu.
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
| `build/` | scripts that draw the fonts and pictures: `boot.py` for the boot menu and startup screen |

## Different from the mockup

niri draws window frames as plain rectangles, so windows have a thin pink outline
instead of cut corners and a letter in the corner. Everything else follows it.

## License

- `vapor/shell/art/MPLUS1Code.ttf` (M PLUS 1 Code): SIL Open Font License, in `vapor/shell/art/OFL.txt`.
- Code, themes and wallpaper: [MIT](LICENSE).
- The two typefaces in `fonts/`: [SIL Open Font License 1.1](fonts/OFL.txt).
- `niri/config.kdl`: GPL-3.0-or-later, because its key list comes from
  [niri's default config](https://github.com/niri-wm/niri/blob/v26.04/resources/default-config.kdl).

# Shadow Vapor

A cut cherry blossom desktop for Ubuntu: a boot menu, a startup screen, a login
screen and a [niri](https://github.com/niri-wm/niri) desktop that share one
wallpaper and two custom typefaces.

![An empty workspace](docs/desktop.png)

![Two terminals and the app menu](docs/apps.png)

| Boot menu | Starting up | Login |
| --- | --- | --- |
| ![](docs/boot.png) | ![](docs/startup.png) | ![](docs/login.png) |

## Install

You need Ubuntu 26.04 or newer, on an Intel, AMD or Arm computer.

```bash
git clone https://github.com/namixayah/shadow-vapor
```
```bash
cd shadow-vapor && ./install.sh desktop
```

Log out, pick **Niri** on the login screen and log in. If you like it, add the rest,
one at a time:

```bash
./install.sh login
```
```bash
./install.sh boot
```

To undo all of it:

```bash
./install.sh remove
```

**Where niri comes from.** Ubuntu 26.04 does not include niri or Quickshell. The
installer adds `ppa:avengemedia/danklinux`, a community package source that is not
run by Ubuntu. If you would rather not use it, or it stops working, build both from
their source code:

```bash
./install.sh --from-source desktop
```

**If the login screen ever fails,** press Ctrl+Alt+F3, log in there, and run
`./install.sh remove`.

## Keys

Mod is the Super (Windows) key. Everything else is niri's default; Mod+Shift+/ shows the list.

| Keys | What it does |
| --- | --- |
| Mod+D | Open an app |
| Mod+T | Open a terminal |
| Mod+Left, Mod+Right | Go to the next window |
| Mod+R | Change the window's width |
| Mod+F | Fill the screen's width |
| Mod+O | See all workspaces |
| Mod+Q | Close the window |
| Mod+B | Show or hide the bottom buttons |
| Super+Alt+L | Lock |

The screen locks after 10 minutes. Change that in `~/.config/niri/config.kdl`.

## What is where

| Folder | What it is |
| --- | --- |
| `niri/` | niri settings |
| `quickshell/` | bar, bottom buttons, app menu, wallpaper, lock and login screens |
| `greetd/` | starts the login screen |
| `grub/`, `plymouth/` | boot menu and startup screen |
| `foot/` | terminal colors |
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

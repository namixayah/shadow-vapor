#!/usr/bin/env bash
# Installs Shadow Vapor on Ubuntu 26.04 or newer. Run ./install.sh --help first.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
config=${XDG_CONFIG_HOME:-$HOME/.config}
suffix=before-shadow-vapor
niri_tag=v26.04
quickshell_tag=v0.3.2
source=0

say() { printf '\n==> %s\n' "$*"; }
die() { printf 'Error: %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<'H'
Usage: ./install.sh [--from-source] STEP...

Steps, best done one at a time:
  desktop   niri, the bar, app menu, lock screen, wallpaper, fonts and terminal colors
  login     replaces your login screen (needs desktop first)
  boot      GRUB boot menu and startup screen
  remove    puts back everything the steps above replaced

  --from-source   build niri and Quickshell from their source code instead of
                  adding the avengemedia/danklinux package source (a community
                  PPA, not run by Ubuntu). Takes much longer.

Files that would be overwritten are first copied to NAME.before-shadow-vapor.
H
}

# Keep the first original only, so running the installer twice is safe. The list
# also remembers files that did not exist, so our own copy is never kept as yours.
kept=${XDG_STATE_HOME:-$HOME/.local/state}/shadow-vapor/kept
keep() { # keep [sudo] FILE
  local s=
  if [ "$1" = sudo ]; then s=sudo; shift; fi
  if grep -qxF "$1" "$kept" 2>/dev/null; then return; fi
  mkdir -p "$(dirname "$kept")"
  if { [ -e "$1" ] || [ -L "$1" ]; } && [ ! -e "$1.$suffix" ] && [ ! -L "$1.$suffix" ]; then $s cp -a "$1" "$1.$suffix"; fi
  printf '%s\n' "$1" >> "$kept"
}
restore() { # restore [sudo] FILE: the original comes back, or the file goes away
  local s=
  if [ "$1" = sudo ]; then s=sudo; shift; fi
  if ! grep -qxF "$1" "$kept" 2>/dev/null; then return; fi
  if [ -e "$1.$suffix" ] || [ -L "$1.$suffix" ]; then $s rm -rf "$1"; $s mv "$1.$suffix" "$1"; else $s rm -rf "$1"; fi
}

build_from_source() {
  say "Installing build tools"
  sudo apt-get install -y git cargo gcc clang cmake ninja-build pkg-config \
    libudev-dev libgbm-dev libxkbcommon-dev libegl1-mesa-dev libwayland-dev libinput-dev libdbus-1-dev \
    libsystemd-dev libseat-dev libpipewire-0.3-dev libpango1.0-dev libdisplay-info-dev \
    qt6-base-dev qt6-base-private-dev qt6-declarative-dev qt6-declarative-private-dev qt6-shadertools-dev \
    qt6-wayland-dev qt6-wayland-private-dev qt6-svg-dev libcli11-dev libjemalloc-dev libdrm-dev libpam0g-dev \
    libxcb1-dev libvulkan-dev wayland-protocols spirv-tools
  local work
  work=$(mktemp -d)
  if ! command -v niri >/dev/null; then
    say "Building niri $niri_tag"
    git clone --depth 1 --branch "$niri_tag" https://github.com/niri-wm/niri "$work/niri"
    (cd "$work/niri" && cargo build --release --locked --bin niri)
    sudo install -Dm755 "$work/niri/target/release/niri" /usr/local/bin/niri
    sudo install -Dm755 "$work/niri/resources/niri-session" /usr/local/bin/niri-session
    sudo install -Dm644 "$work/niri/resources/niri.desktop" /usr/local/share/wayland-sessions/niri.desktop
    sudo install -Dm644 "$work/niri/resources/niri-portals.conf" /usr/local/share/xdg-desktop-portal/niri-portals.conf
    sudo install -Dm644 "$work/niri/resources/niri-shutdown.target" /etc/systemd/user/niri-shutdown.target
    sed 's#/usr/bin/niri#/usr/local/bin/niri#' "$work/niri/resources/niri.service" | sudo tee /etc/systemd/user/niri.service >/dev/null
    systemctl --user daemon-reload || true
  fi
  if ! command -v qs >/dev/null; then
    say "Building Quickshell $quickshell_tag"
    git clone --depth 1 --branch "$quickshell_tag" https://github.com/quickshell-mirror/quickshell "$work/quickshell"
    cmake -GNinja -S "$work/quickshell" -B "$work/quickshell/build" -DCMAKE_BUILD_TYPE=Release -DCRASH_HANDLER=OFF -DSERVICE_POLKIT=OFF -DDISTRIBUTOR=shadow-vapor
    cmake --build "$work/quickshell/build"
    sudo cmake --install "$work/quickshell/build"
  fi
  rm -rf "$work"
}

fonts() {
  sudo install -Dm644 -t /usr/local/share/fonts/shadow-vapor "$here"/fonts/*.ttf
  sudo fc-cache -f /usr/local/share/fonts/shadow-vapor
}

shell_into() { # shell_into [sudo] DIR
  local s=
  if [ "$1" = sudo ]; then s=sudo; shift; fi
  $s mkdir -p "$1"
  $s install -m644 "$here"/quickshell/*.qml "$here/wallpaper/shadow-sakura.png" "$1/"
}

desktop() {
  say "Installing packages"
  sudo apt-get update
  sudo apt-get install -y foot swayidle fontconfig qt6-wayland qt6-svg-plugins \
    qml6-module-qtquick qml6-module-qtquick-window qml6-module-qtqml-workerscript \
    playerctl brightnessctl wireplumber xdg-desktop-portal-gtk xdg-desktop-portal-gnome gnome-keyring
  if [ "$source" = 1 ]; then
    build_from_source
  elif ! command -v niri >/dev/null || ! command -v qs >/dev/null; then
    sudo apt-get install -y software-properties-common
    sudo add-apt-repository -y ppa:avengemedia/danklinux
    sudo apt-get install -y niri quickshell || die "The packages did not install. Try: ./install.sh --from-source desktop"
  fi

  say "Copying the desktop"
  fonts
  keep "$config/quickshell/shadow-vapor"
  shell_into "$config/quickshell/shadow-vapor"
  keep "$config/niri/config.kdl"
  install -Dm644 "$here/niri/config.kdl" "$config/niri/config.kdl"
  keep "$config/foot/foot.ini"
  install -Dm644 "$here/foot/foot.ini" "$config/foot/foot.ini"
  niri validate -c "$config/niri/config.kdl"
  say "Done. Log out, choose Niri on the login screen (the gear button in GNOME), and log in."
}

login() {
  if ! command -v niri >/dev/null || ! command -v qs >/dev/null; then die "Run ./install.sh desktop first."; fi
  say "Installing the login screen"
  local link=/etc/systemd/system/display-manager.service
  # Installing greetd can change this link, so keep the original before that.
  keep sudo "$link"
  sudo apt-get install -y greetd
  fonts
  sudo mkdir -p /etc/greetd/shadow-vapor
  shell_into sudo /etc/greetd/shadow-vapor/shell
  sudo install -m644 "$here/greetd/niri.kdl" /etc/greetd/shadow-vapor/niri.kdl
  niri validate -c /etc/greetd/shadow-vapor/niri.kdl
  keep sudo /etc/greetd/config.toml
  sudo install -m644 "$here/greetd/config.toml" /etc/greetd/config.toml
  local unit
  unit=$(systemctl show -P FragmentPath greetd.service)
  [ -n "$unit" ] || die "greetd is not installed properly."
  sudo ln -sfn "$unit" "$link"
  sudo systemctl daemon-reload
  say "Done. The new login screen starts the next time you restart."
  echo "If it ever fails: press Ctrl+Alt+F3, log in there, and run: $here/install.sh remove"
}

rebuild_startup() {
  if command -v update-initramfs >/dev/null; then sudo update-initramfs -u; elif command -v dracut >/dev/null; then sudo dracut --force; fi
}

boot() {
  say "Installing the startup screen"
  sudo apt-get install -y plymouth plymouth-label
  local theme=/usr/share/plymouth/themes/shadow-vapor
  sudo mkdir -p "$theme"
  sudo install -m644 "$here"/plymouth/shadow-vapor/* "$theme/"
  sudo update-alternatives --install /usr/share/plymouth/themes/default.plymouth default.plymouth "$theme/shadow-vapor.plymouth" 50
  sudo update-alternatives --set default.plymouth "$theme/shadow-vapor.plymouth"
  rebuild_startup

  if command -v update-grub >/dev/null && [ -d /boot/grub ]; then
    say "Installing the boot menu"
    sudo mkdir -p /boot/grub/themes/shadow-vapor /etc/default/grub.d
    sudo install -m644 "$here"/grub/shadow-vapor/* /boot/grub/themes/shadow-vapor/
    sudo install -m644 "$here/grub/shadow-vapor.cfg" /etc/default/grub.d/shadow-vapor.cfg
    sudo update-grub
  else
    echo "This computer does not start with GRUB, so the boot menu was skipped."
  fi
  say "Done. You will see it the next time you restart."
}

remove() {
  say "Putting your files back"
  restore "$config/niri/config.kdl"
  restore "$config/foot/foot.ini"
  restore "$config/quickshell/shadow-vapor"
  if [ -e /etc/greetd/shadow-vapor ]; then
    restore sudo /etc/systemd/system/display-manager.service
    restore sudo /etc/greetd/config.toml
    sudo rm -rf /etc/greetd/shadow-vapor
    sudo systemctl daemon-reload
  fi
  if [ -e /usr/share/plymouth/themes/shadow-vapor ]; then
    sudo update-alternatives --remove default.plymouth /usr/share/plymouth/themes/shadow-vapor/shadow-vapor.plymouth
    sudo rm -rf /usr/share/plymouth/themes/shadow-vapor
    rebuild_startup
  fi
  if [ -e /etc/default/grub.d/shadow-vapor.cfg ]; then
    sudo rm -rf /etc/default/grub.d/shadow-vapor.cfg /boot/grub/themes/shadow-vapor
    sudo update-grub
  fi
  sudo rm -rf /usr/local/share/fonts/shadow-vapor
  rm -f "$kept"
  say "Done. Programs such as niri and foot are still installed."
}

steps=()
for arg in "$@"; do
  case $arg in
    --from-source) source=1 ;;
    -h|--help) usage; exit 0 ;;
    desktop|login|boot|remove) steps+=("$arg") ;;
    *) usage >&2; die "Unknown step: $arg" ;;
  esac
done
[ ${#steps[@]} -gt 0 ] || { usage; exit 1; }
[ "$(id -u)" != 0 ] || die "Run this as yourself, not with sudo. It asks for your password when needed."
command -v apt-get >/dev/null || die "This installer is for Ubuntu."
for step in "${steps[@]}"; do "$step"; done

#!/usr/bin/env bash
# Installs Shadow Vapor on Ubuntu 26.04 or newer. Run ./install.sh --help first.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
config=${XDG_CONFIG_HOME:-$HOME/.config}
suffix=before-shadow-vapor
niri_tag=v26.04
quickshell_tag=v0.3.2
source=0

log=$(mktemp -t shadow-vapor.XXXXXX.log)
fancy=0
if [ -t 1 ] && [ "${TERM:-dumb}" != dumb ]; then fancy=1; fi
say() {
  if [ "$fancy" = 1 ]; then printf '\n\e[38;2;18;12;16;48;2;244;185;203m %s \e[0m\n' "$*"; else printf '\n==> %s\n' "$*"; fi
}

# One solid line that grows as tasks finish. Set `tasks` before the first task.
tasks=1 finished=0
draw() { # draw LABEL
  local width=40 full line
  full=$((finished * width / tasks))
  if [ "$full" -gt "$width" ]; then full=$width; fi
  printf -v line '%*s' "$width" ''
  line=${line// /━}
  printf '\r\e[K\e[38;2;244;185;203m%s\e[38;2;84;67;75m%s\e[0m  %s' "${line:0:full}" "${line:full}" "$1"
}
task() { # task LABEL COMMAND...: the command's own output goes to the log
  local label=$1 code=0
  shift
  if [ "$fancy" = 1 ]; then draw "$label"; else echo "$label"; fi
  # A subshell with its own set -e, so a task stops at its first error.
  set +e
  (set -e; "$@") >>"$log" 2>&1 </dev/null
  code=$?
  set -e
  if [ "$code" != 0 ]; then
    printf '\n\n%s failed. The last lines were:\n\n' "$label" >&2
    tail -n 15 "$log" >&2
    printf '\nThe full log is %s\n' "$log" >&2
    exit "$code"
  fi
  finished=$((finished + 1))
  if [ "$fancy" = 1 ]; then
    draw "$label"
    if [ "$finished" -ge "$tasks" ]; then printf '\r\e[K'; finished=$tasks; draw Done; printf '\n'; fi
  fi
}
begin() { # begin COUNT TITLE
  tasks=$1 finished=0
  say "$2"
  # Ask for the password here, where the question can be seen.
  sudo -n true 2>/dev/null || sudo -v
}
apt_install() { sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y "$@"; }
die() { printf 'Error: %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<'H'
Usage: ./install.sh [--from-source] STEP...

Steps, best done one at a time:
  desktop   niri, the bar, app menu, lock screen, wallpaper, and the terminal step
  terminal  only the terminal: foot, its colors and font, and the bash prompt.
            Works on any desktop.
  login     replaces your login screen (needs desktop first)
  boot      GRUB boot menu and startup screen
  update    installs the newest version of the steps you already have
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

# Copies a settings file, unless you changed it since the last time. Then yours
# stays, and the new one is saved next to it as NAME.new.
sums=$(dirname "$kept")/sums
settings_into() { # settings_into SOURCE DESTINATION
  local new old now
  new=$(sha256sum < "$1") now=$(sha256sum < "$2" 2>/dev/null || true)
  old=
  if [ -f "$sums" ]; then old=$(awk -v f="$2" '{ line = $0; sum = $1; sub(/^[^ ]+ +- /, "", line); if (line == f) last = sum "  -" } END { print last }' "$sums"); fi
  if [ -n "$old" ] && [ -n "$now" ] && [ "$now" != "$old" ] && [ "$now" != "$new" ]; then
    if [ "$new" != "$old" ]; then install -m644 "$1" "$2.new"; fi
    return
  fi
  install -Dm644 "$1" "$2"
  rm -f "$2.new"
  if [ -f "$sums" ]; then grep -vF "  - $2" "$sums" > "$sums.next" || true; mv "$sums.next" "$sums"; fi
  printf '%s %s\n' "$new" "$2" >> "$sums"
}
tell_new() { if [ -f "$1.new" ]; then echo "You changed $1, so it was left alone. The new version is $1.new"; fi; }

# Which steps are installed, for "update".
installed=$(dirname "$kept")/steps
remember() { mkdir -p "$(dirname "$installed")"; grep -qxF "$1" "$installed" 2>/dev/null || echo "$1" >> "$installed"; }
update() {
  local step list
  list=$(cat "$installed" 2>/dev/null) || die "Nothing is installed yet. Start with: ./install.sh desktop"
  for step in $list; do
    # The desktop step already includes the terminal.
    if [ "$step" = terminal ] && grep -qxF desktop "$installed"; then continue; fi
    "$step"
  done
}

listed=0
refresh_list() { if [ "$listed" = 0 ]; then sudo apt-get update; fi; }
packaged() { [ "$(dpkg-query -W -f '${db:Status-Status}' "$1" 2>/dev/null)" = installed ]; }

build_from_source() {
  begin 5 "Building niri and Quickshell. This can take a long time"
  build=$(mktemp -d)
  task "Installing build tools" build_tools
  if niri --version 2>/dev/null | grep -qF "${niri_tag#v}"; then
    task "niri is already installed" true
    task "Keeping your niri" true
  else
    task "Building niri $niri_tag" build_niri
    task "Installing niri" install_niri
  fi
  if qs --version 2>/dev/null | grep -qF "${quickshell_tag#v}"; then
    task "Quickshell is already installed" true
  else
    task "Building Quickshell $quickshell_tag" build_quickshell
  fi
  rm -rf "$build"
}
build_tools() {
  apt_install git cargo gcc clang cmake ninja-build pkg-config \
    libudev-dev libgbm-dev libxkbcommon-dev libegl1-mesa-dev libwayland-dev libinput-dev libdbus-1-dev \
    libsystemd-dev libseat-dev libpipewire-0.3-dev libpango1.0-dev libdisplay-info-dev \
    qt6-base-dev qt6-base-private-dev qt6-declarative-dev qt6-declarative-private-dev qt6-shadertools-dev \
    qt6-wayland-dev qt6-wayland-private-dev qt6-svg-dev libcli11-dev libjemalloc-dev libdrm-dev libpam0g-dev \
    libxcb1-dev libvulkan-dev wayland-protocols spirv-tools
}
build_niri() {
  git clone --depth 1 --branch "$niri_tag" https://github.com/niri-wm/niri "$build/niri"
  cd "$build/niri"
  cargo build --release --locked --bin niri
}
install_niri() {
  local from=$build/niri
  sudo install -Dm755 "$from/target/release/niri" /usr/local/bin/niri
  sudo install -Dm755 "$from/resources/niri-session" /usr/local/bin/niri-session
  sudo install -Dm644 "$from/resources/niri.desktop" /usr/local/share/wayland-sessions/niri.desktop
  sudo install -Dm644 "$from/resources/niri-portals.conf" /usr/local/share/xdg-desktop-portal/niri-portals.conf
  sudo install -Dm644 "$from/resources/niri-shutdown.target" /etc/systemd/user/niri-shutdown.target
  sed 's#/usr/bin/niri#/usr/local/bin/niri#' "$from/resources/niri.service" | sudo tee /etc/systemd/user/niri.service >/dev/null
  systemctl --user daemon-reload || true
}
build_quickshell() {
  git clone --depth 1 --branch "$quickshell_tag" https://github.com/quickshell-mirror/quickshell "$build/quickshell"
  cmake -GNinja -S "$build/quickshell" -B "$build/quickshell/build" -DCMAKE_BUILD_TYPE=Release -DCRASH_HANDLER=OFF -DSERVICE_POLKIT=OFF -DDISTRIBUTOR=shadow-vapor
  cmake --build "$build/quickshell/build"
  sudo cmake --install "$build/quickshell/build"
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

# Adds one block to ~/.bashrc, and never touches the rest of it.
bashrc=$HOME/.bashrc
unhook() { if [ -f "$bashrc" ]; then sed -i '/^# >>> shadow-vapor >>>$/,/^# <<< shadow-vapor <<<$/d' "$bashrc"; fi; }

terminal() {
  begin 4 "Setting up the terminal"
  task "Updating the package list" refresh_list
  listed=1
  task "Installing foot" apt_install foot fontconfig
  task "Installing the fonts" fonts
  task "Copying the terminal style" terminal_files
  case ${SHELL:-} in
    */bash | '') ;;
    *) echo "Your shell is ${SHELL##*/}. The colors and font work there, but the prompt is made for bash." ;;
  esac
  remember terminal
  tell_new "$config/foot/foot.ini"
  say "The terminal is ready. Open a new foot window to see it."
}
terminal_files() {
  keep "$config/foot/foot.ini"
  settings_into "$here/foot/foot.ini" "$config/foot/foot.ini"
  install -Dm755 "$here/bin/shadow-vapor" "$HOME/.local/bin/shadow-vapor"
  install -Dm644 "$here/terminal/shadow-vapor.bash" "$config/shadow-vapor/terminal.bash"
  unhook
  {
    echo '# >>> shadow-vapor >>>'
    printf 'if [ -f %q ]; then . %q; fi\n' "$config/shadow-vapor/terminal.bash" "$config/shadow-vapor/terminal.bash"
    echo '# <<< shadow-vapor <<<'
  } >> "$bashrc"
}

desktop() {
  local version
  version=$(. /etc/os-release && [ "${ID:-}" = ubuntu ] && printf '%s' "${VERSION_ID:-}") || version=
  if [ -z "$version" ] || [ "$(printf '%s\n' 26.04 "$version" | sort -V | head -1)" != 26.04 ]; then
    [ -n "${SHADOW_VAPOR_ANY_VERSION:-}" ] || die "The desktop needs Ubuntu 26.04 or newer. To try anyway, set SHADOW_VAPOR_ANY_VERSION=1. The terminal step works on older versions."
  fi
  if [ -f "$(dirname "$kept")/source" ]; then source=1; fi
  if [ "$source" = 1 ]; then
    begin 2 "Installing packages"
  else
    begin 4 "Installing packages"
  fi
  task "Updating the package list" refresh_list
  listed=1
  task "Installing the basics" apt_install swayidle wvkbd fontconfig qt6-wayland qt6-svg-plugins \
    qml6-module-qtquick qml6-module-qtquick-window qml6-module-qtqml-workerscript \
    playerctl brightnessctl wireplumber xdg-desktop-portal-gtk xdg-desktop-portal-gnome gnome-keyring
  if [ "$source" = 1 ]; then
    build_from_source
  elif command -v niri >/dev/null && command -v qs >/dev/null && ! packaged niri; then
    # You installed these another way, so they stay as they are.
    task "Checking niri" command -v niri
    task "Checking Quickshell" command -v qs
  else
    task "Adding the niri package source" add_ppa
    task "Installing niri and Quickshell" apt_install niri quickshell
  fi

  terminal
  begin 2 "Copying the desktop"
  task "Copying the settings" desktop_files
  task "Checking the settings" niri validate -c "$config/niri/config.kdl"
  remember desktop
  if [ "$source" = 1 ]; then touch "$(dirname "$kept")/source"; fi
  tell_new "$config/niri/config.kdl"
  say "All set. Log out, choose Niri on the login screen (the gear button in GNOME), and log in."
}
add_ppa() {
  apt_install software-properties-common
  sudo add-apt-repository -y ppa:avengemedia/danklinux
}
desktop_files() {
  keep "$config/quickshell/shadow-vapor"
  shell_into "$config/quickshell/shadow-vapor"
  keep "$config/niri/config.kdl"
  settings_into "$here/niri/config.kdl" "$config/niri/config.kdl"
  [ -e "$config/niri/shadow-vapor-touch.kdl" ] || echo "// Written by the Touch button." > "$config/niri/shadow-vapor-touch.kdl"
}

login() {
  if ! command -v niri >/dev/null || ! command -v qs >/dev/null; then die "Run ./install.sh desktop first."; fi
  begin 3 "Installing the login screen"
  local link=/etc/systemd/system/display-manager.service
  # Installing greetd can change this link, so keep the original before that.
  keep sudo "$link"
  task "Installing greetd" apt_install greetd
  task "Copying the login screen" login_files
  task "Making it your login screen" login_switch
  remember login
  say "Done. The new login screen starts the next time you restart."
  echo "If it ever fails: press Ctrl+Alt+F3, log in there, and run: $here/install.sh remove"
}

login_files() {
  fonts
  sudo mkdir -p /etc/greetd/shadow-vapor
  shell_into sudo /etc/greetd/shadow-vapor/shell
  sudo install -m644 "$here/greetd/niri.kdl" /etc/greetd/shadow-vapor/niri.kdl
  niri validate -c /etc/greetd/shadow-vapor/niri.kdl
  keep sudo /etc/greetd/config.toml
  sudo install -m644 "$here/greetd/config.toml" /etc/greetd/config.toml
}
login_switch() {
  local unit
  unit=$(systemctl show -P FragmentPath greetd.service)
  [ -n "$unit" ] || die "greetd is not installed properly."
  sudo ln -sfn "$unit" /etc/systemd/system/display-manager.service
  sudo systemctl daemon-reload
}

rebuild_startup() {
  if command -v update-initramfs >/dev/null; then sudo update-initramfs -u; elif command -v dracut >/dev/null; then sudo dracut --force; fi
}

boot() {
  local grub=0
  if command -v update-grub >/dev/null && [ -d /boot/grub ]; then grub=1; fi
  begin $((3 + grub)) "Installing the startup screen"
  task "Installing Plymouth" apt_install plymouth plymouth-label
  task "Copying the startup screen" startup_files
  if [ "$grub" = 1 ]; then task "Installing the boot menu" menu_files; fi
  task "Rebuilding the startup files" rebuild_startup
  remember boot
  if [ "$grub" = 0 ]; then echo "This computer does not start with GRUB, so the boot menu was skipped."; fi
  say "Done. You will see it the next time you restart."
}
startup_files() {
  local theme=/usr/share/plymouth/themes/shadow-vapor
  sudo mkdir -p "$theme"
  sudo install -m644 "$here"/plymouth/shadow-vapor/* "$theme/"
  sudo update-alternatives --install /usr/share/plymouth/themes/default.plymouth default.plymouth "$theme/shadow-vapor.plymouth" 50
  sudo update-alternatives --set default.plymouth "$theme/shadow-vapor.plymouth"
}
menu_files() {
  sudo mkdir -p /boot/grub/themes/shadow-vapor /etc/default/grub.d
  sudo install -m644 "$here"/grub/shadow-vapor/* /boot/grub/themes/shadow-vapor/
  sudo install -m644 "$here/grub/shadow-vapor.cfg" /etc/default/grub.d/shadow-vapor.cfg
  sudo update-grub
}

remove() {
  say "Putting your files back"
  restore "$config/niri/config.kdl"
  restore "$config/foot/foot.ini"
  unhook
  rm -rf "$config/shadow-vapor" "$HOME/.local/bin/shadow-vapor" "$config/niri/shadow-vapor-touch.kdl" "$config/niri/config.kdl.new" "$config/foot/foot.ini.new"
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
  rm -f "$kept" "$sums" "$installed" "$(dirname "$kept")/source"
  say "Done. Programs such as niri and foot are still installed."
}

steps=()
for arg in "$@"; do
  case $arg in
    --from-source) source=1 ;;
    -h|--help) usage; exit 0 ;;
    desktop|terminal|login|boot|update|remove) steps+=("$arg") ;;
    *) usage >&2; die "Unknown step: $arg" ;;
  esac
done
[ ${#steps[@]} -gt 0 ] || { usage; exit 1; }
[ "$(id -u)" != 0 ] || die "Run this as yourself, not with sudo. It asks for your password when needed."
command -v apt-get >/dev/null || die "This installer is for Ubuntu."
for step in "${steps[@]}"; do "$step"; done
rm -f "$log"

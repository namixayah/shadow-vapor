#!/usr/bin/env bash
# Installs Shadow Vapor on Ubuntu 26.04 or newer, and Vapor on Omarchy. Run ./install.sh --help first.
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
apt_install() { sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y -o Dpkg::Options::=--force-confold "$@"; }
# Omarchy is made from Arch, so programs come from pacman there.
arch=0
if command -v pacman >/dev/null && ! command -v apt-get >/dev/null; then arch=1; fi
pacman_install() {
  # Without fetching a new list: on Arch, new programs on top of old ones can break them.
  sudo pacman -S --needed --noconfirm "$@" || {
    echo "If a package was not found, update the computer first (omarchy update, or sudo pacman -Syu) and run this again."
    return 1
  }
}
die() { printf 'Error: %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<'H'
Usage: ./install.sh [--from-source] STEP...

  all       desktop, login and boot together. This is what most people want.

Or one at a time:
  desktop   niri, the bar, app menu, lock screen, wallpaper, and the terminal step
  terminal  only the terminal: foot, its colors and font, and the bash prompt.
            Works on any desktop.
  login     replaces your login screen (it is drawn by niri, which this adds if needed)
  boot      GRUB boot menu and startup screen
  vapor     the new Vapor desktop with its own compositor, next to the desktops you
            have, and the matching login and boot screens
  update    installs the newest version of the steps you already have
  check     finds out why Niri is not on the login screen, and changes nothing
  remove    puts back everything the steps above replaced

  --from-source   build niri and Quickshell from their source code instead of
                  adding the avengemedia/danklinux package source (a community
                  PPA, not run by Ubuntu). Takes much longer.

On Omarchy only vapor, login, update, check and remove are there. Omarchy keeps
its own startup screen.

Files that would be overwritten are first copied to NAME.before-shadow-vapor.
H
}

# Keep the first original only, so running the installer twice is safe. The list
# also remembers files that did not exist, so our own copy is never kept as yours.
kept=${XDG_STATE_HOME:-$HOME/.local/state}/shadow-vapor/kept
if [ "$(id -u)" != 0 ]; then mkdir -p "$(dirname "$kept")"; fi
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
  list=$(cat "$installed" 2>/dev/null) || die "Nothing is installed yet. Start with: ./install.sh all"
  # The desktop comes with its login and boot screens, unless you asked for less.
  if grep -qxE 'desktop|desktop-started' "$installed" && [ ! -f "$(dirname "$kept")/chosen" ]; then
    all
    if grep -qxF vapor "$installed"; then vapor; fi
    return
  fi
  for step in $list; do
    [ "$step" = desktop-started ] && continue
    # The desktop step already includes the terminal.
    if [ "$step" = terminal ] && grep -qxF desktop "$installed"; then continue; fi
    if [ "$step" = login ] && login_failed; then continue; fi
    "$step"
  done
  # A desktop install that stopped halfway (niri never arrived) leaves only "terminal" behind: an update
  # finishes it instead of assuming it is there.
  if grep -qxF desktop-started "$installed" 2>/dev/null && ! grep -qxF desktop "$installed"; then desktop; fi
}
login_failed() {
  [ -e /etc/greetd/shadow-vapor/failed ] || return 1
  echo "The login screen could not start last time, so it was skipped. To try again: shadow-vapor login"
}
all() {
  rm -f "$(dirname "$kept")/chosen"
  desktop
  local new=1
  if login_failed; then new=0; else login; fi
  boot
  if [ "$new" = 1 ]; then
    ending "All set. Restart the computer to finish." \
      "On the new login screen, type your password and Niri starts." \
      "If that screen does not appear within a minute, your old one comes back by itself."
  else
    ending "All set. Restart the computer to finish." \
      "Your old login screen stays. Click your name there, then the gear button in the corner, and choose Niri."
  fi
}
# What to say when everything is done. Only the last one is shown.
endings=()
ending() { endings=("$@"); }

listed=0
refresh_list() { if [ "$listed" = 0 ]; then sudo apt-get update; fi; }
# Whether apt can install a package on this computer. The niri package source is run by the community, so
# it may not have every processor and Ubuntu version.
available() {
  local found
  # In English whatever the computer's language is, and read to the end so that apt-cache never fails halfway.
  found=$(LC_ALL=C LANGUAGE=C apt-cache policy "$1" 2>/dev/null) || return 1
  [[ $found =~ Candidate:\ *[0-9] ]]
}
packaged() {
  if [ "$arch" = 1 ]; then pacman -Qq "$1" >/dev/null 2>&1; return; fi
  [ "$(dpkg-query -W -f '${db:Status-Status}' "$1" 2>/dev/null)" = installed ]
}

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
  apt_install git curl cargo gcc clang cmake ninja-build pkg-config \
    libudev-dev libgbm-dev libxkbcommon-dev libegl1-mesa-dev libwayland-dev libinput-dev libdbus-1-dev \
    libsystemd-dev libseat-dev libpipewire-0.3-dev libpango1.0-dev libdisplay-info-dev \
    qt6-base-dev qt6-base-private-dev qt6-declarative-dev qt6-declarative-private-dev qt6-shadertools-dev \
    qt6-wayland-dev qt6-wayland-private-dev qt6-svg-dev libcli11-dev libjemalloc-dev libdrm-dev libpam0g-dev \
    libxcb1-dev libvulkan-dev wayland-protocols spirv-tools
}
build_niri() {
  git clone --depth 1 --branch "$niri_tag" https://github.com/niri-wm/niri "$build/niri"
  cd "$build/niri"
  local need have cargo=cargo
  # niri asks for a newer Rust than Ubuntu ships at times: then a private copy, only for this build
  need=$(sed -nE 's/^rust-version[[:space:]]*=[[:space:]]*"([0-9.]+)".*/\1/p' Cargo.toml | head -n 1)
  have=$(rustc --version 2>/dev/null | awk '{print $2}')
  if [ -n "$need" ] && { [ -z "$have" ] || [ "$(printf '%s\n' "$need" "$have" | sort -V | head -n 1)" != "$need" ]; }; then
    echo "Ubuntu's Rust is ${have:-missing}, niri needs $need: using a private Rust for this build"
    export RUSTUP_HOME=$build/rustup CARGO_HOME=$build/cargo
    curl -fsSL https://sh.rustup.rs | sh -s -- -y --profile minimal --default-toolchain stable --no-modify-path
    cargo=$CARGO_HOME/bin/cargo
  fi
  "$cargo" build --release --locked --bin niri
}
install_niri() {
  local from=$build/niri
  sudo install -Dm755 "$from/target/release/niri" /usr/local/bin/niri
  sudo install -Dm755 "$from/resources/niri-session" /usr/local/bin/niri-session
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
  sudo install -Dm644 -t /usr/local/share/fonts/shadow-vapor "$here"/fonts/*.ttf "$here/vapor/shell/art/MPLUS1Code.ttf"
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
  ending "The terminal is ready. Open a new foot window to see it."
}
# Every step brings the command that updates and removes it.
command_file() { install -Dm755 "$here/bin/shadow-vapor" "$HOME/.local/bin/shadow-vapor"; }
terminal_files() {
  keep "$config/foot/foot.ini"
  settings_into "$here/foot/foot.ini" "$config/foot/foot.ini"
  command_file
  install -Dm644 "$here/terminal/shadow-vapor.bash" "$config/shadow-vapor/terminal.bash"
  unhook
  {
    echo '# >>> shadow-vapor >>>'
    printf 'if [ -f %q ]; then . %q; fi\n' "$config/shadow-vapor/terminal.bash" "$config/shadow-vapor/terminal.bash"
    echo '# <<< shadow-vapor <<<'
  } >> "$bashrc"
}

niri_and_quickshell() {
  if [ "$source" = 1 ]; then
    build_from_source
  elif command -v niri >/dev/null && command -v qs >/dev/null && ! packaged niri; then
    # You installed these another way, so they stay as they are.
    task "Checking niri" command -v niri
    task "Checking Quickshell" command -v qs
  else
    task "Adding the niri package source" add_ppa
    if available niri && available quickshell; then
      task "Installing niri and Quickshell" apt_install niri quickshell
    else
      # Nothing for this processor or Ubuntu version: build both here instead of stopping halfway.
      task "No niri packages for $(dpkg --print-architecture), building instead" remove_ppa
      echo
      echo "The niri package source has no niri or Quickshell for this computer ($(dpkg --print-architecture))."
      echo "Building both from their source code instead. This takes a while."
      source=1
      build_from_source
    fi
  fi
}
desktop() {
  local version
  version=$(. /etc/os-release && [ "${ID:-}" = ubuntu ] && printf '%s' "${VERSION_ID:-}") || version=
  if [ -z "$version" ] || [ "$(printf '%s\n' 26.04 "$version" | sort -V | head -1)" != 26.04 ]; then
    [ -n "${SHADOW_VAPOR_ANY_VERSION:-}" ] || die "The desktop needs Ubuntu 26.04 or newer. To try anyway, set SHADOW_VAPOR_ANY_VERSION=1. The terminal step works on older versions."
  fi
  if [ -f "$(dirname "$kept")/source" ]; then source=1; fi
  # Wanted even if it stops halfway, so running the installer again finishes it
  remember desktop-started
  if [ "$source" = 1 ]; then
    begin 2 "Installing packages"
  else
    begin 4 "Installing packages"
  fi
  task "Updating the package list" refresh_list
  listed=1
  task "Installing the basics" apt_install swayidle wvkbd fontconfig qt6-wayland qt6-svg-plugins \
    qml6-module-qtquick qml6-module-qtquick-window qml6-module-qtqml-workerscript \
    upower playerctl brightnessctl wireplumber xdg-desktop-portal-gtk xdg-desktop-portal-gnome gnome-keyring
  # the app drawer and Settings: Python with GTK 4 (the same packages on Arm and Intel / AMD)
  task "Installing what the app drawer and Settings need" apt_install python3 python3-gi gir1.2-gtk-4.0 \
    network-manager pciutils
  # the drawer opens over the desktop with gtk4-layer-shell; without it, it opens as a normal window
  if available gir1.2-gtk4layershell-1.0; then
    task "Installing the drawer's overlay library" apt_install gir1.2-gtk4layershell-1.0 libgtk4-layer-shell0
  fi
  niri_and_quickshell
  if [ -d /sys/module/nvidia ]; then task "Setting up the NVIDIA driver for niri" nvidia_files; fi

  terminal
  begin 3 "Copying the desktop"
  task "Copying the settings" desktop_files
  task "Installing the app drawer and Settings" apps_files
  task "Adding Niri to the login screen" session_entry
  task "Checking the settings" niri validate -c "$config/niri/config.kdl"
  remember desktop
  if [ "$source" = 1 ]; then touch "$(dirname "$kept")/source"; fi
  tell_new "$config/niri/config.kdl"
  ending "All set. Restart the computer to finish." \
    "On the login screen, click your name first. Then click the gear button in the corner, choose Niri and log in." \
    "If Niri is not there, run: ~/.local/bin/shadow-vapor check"
}
# The niri package brings its own entry. This covers every other way to get niri.
session=/usr/share/wayland-sessions/niri.desktop
session_entry() {
  if ! command -v niri-session >/dev/null; then echo "niri-session is missing, so niri is not installed completely."; return 1; fi
  if [ -e "$session" ] && ! grep -qxF "$session" "$kept" 2>/dev/null; then return; fi
  keep sudo "$session"
  sudo install -Dm644 "$here/niri/niri.desktop" "$session"
}

# Looks for reasons why Niri is not on the login screen. Changes nothing.
check() {
  if [ "$arch" = 1 ]; then "$here/vapor/session/vapor-report"; return; fi
  local bad=0 manager conf version last
  good() { printf '  ok       %s\n' "$1"; }
  wrong() { bad=$((bad + 1)); printf '  PROBLEM  %s\n           %s\n' "$1" "$2"; }
  say "Checking Shadow Vapor"
  version=$(. /etc/os-release && printf '%s' "$PRETTY_NAME")
  if [ "$(. /etc/os-release && printf '%s\n' 26.04 "${VERSION_ID:-0}" | sort -V | head -n 1)" = 26.04 ]; then good "$version, $(uname -m)"
  else wrong "This is $version. The desktop needs Ubuntu 26.04." "The install stops before it adds niri. Upgrade Ubuntu first."; fi
  if command -v niri >/dev/null; then good "$(niri --version 2>&1 | head -n 1)"
  elif ! available niri; then wrong "niri is not installed, and apt has no niri for this computer ($(dpkg --print-architecture))." "Run: ~/.local/bin/shadow-vapor desktop   It builds niri and Quickshell here (about 15-30 minutes)."
  else wrong "niri is not installed." "The install did not finish. Run: ~/.local/bin/shadow-vapor desktop, or the install command again."; fi
  if command -v niri-session >/dev/null; then good "niri-session"; else wrong "niri-session is missing." "Run the install command again."; fi
  if command -v qs >/dev/null; then good "$(qs --version 2>&1 | head -n 1)"; else wrong "Quickshell is not installed." "Run the install command again."; fi
  if [ -f "$session" ]; then good "Niri is in the login screen's list"; else wrong "Niri is not in the login screen's list." "Run the install command again."; fi
  if [ -f "$config/niri/config.kdl" ] && command -v niri >/dev/null; then
    if niri validate -c "$config/niri/config.kdl" >/dev/null 2>&1; then good "niri settings"; else wrong "The niri settings have a mistake." "See it with: niri validate"; fi
  fi
  manager=$(basename "$(readlink -f /etc/systemd/system/display-manager.service 2>/dev/null)" .service)
  good "Login screen program: ${manager:-none found}"
  for conf in /etc/gdm3/custom.conf /etc/gdm3/daemon.conf /run/gdm3/custom.conf; do
    [ -r "$conf" ] || continue
    if grep -qiE '^[[:space:]]*WaylandEnable[[:space:]]*=[[:space:]]*false' "$conf"; then
      wrong "Wayland is turned off in $conf, which hides Niri." "The graphics driver or a setting did this. Send this whole report."
    fi
    if grep -qiE '^[[:space:]]*AutomaticLoginEnable[[:space:]]*=[[:space:]]*true' "$conf"; then
      wrong "Automatic login is on, so the login screen is skipped." "Turn it off in Settings, System, Users. Then restart."
    fi
  done
  if [ -d /sys/module/nvidia_drm ]; then
    good "NVIDIA driver $(cat /sys/module/nvidia/version 2>/dev/null || echo loaded)"
    if [ "$(cat /sys/module/nvidia_drm/parameters/modeset 2>/dev/null)" != Y ]; then
      wrong "The NVIDIA driver runs without modesetting, so niri can't start and the login screen hides it." "Run: echo 'options nvidia_drm modeset=1' | sudo tee /etc/modprobe.d/nvidia-modeset.conf && sudo update-initramfs -u, then restart."
    fi
    if [ ! -f "$nvidia_profile" ]; then wrong "niri's NVIDIA memory setting is missing (niri slowly uses more and more video memory)." "Run: ~/.local/bin/shadow-vapor desktop"; fi
  fi
  if [ -e /etc/greetd/shadow-vapor/failed ]; then
    wrong "The new login screen could not start, so the old one came back. Its log:" "/etc/greetd/shadow-vapor/failed"
    tail -n 20 /etc/greetd/shadow-vapor/failed | sed 's/^/           /'
  fi
  last=$(find /tmp -maxdepth 1 -name 'shadow-vapor.*.log' -user "$(id -un)" -size +0 -printf '%T@ %p\n' 2>/dev/null | sort -n | tail -n 1 | cut -d' ' -f2-)
  if [ -n "$last" ]; then wrong "An install stopped with an error. Its last lines:" "$last"; tail -n 15 "$last" | sed 's/^/           /'; fi
  if [ -x /usr/local/bin/vapor ]; then say "Vapor"; "$here/vapor/session/vapor-report"; fi
  if [ "$bad" = 0 ]; then
    say "Everything is in place"
    echo "Restart the computer. On the login screen, click your name, then the gear button in the corner."
  else
    say "Found $bad problem(s), marked above"
  fi
}

add_ppa() {
  apt_install software-properties-common
  sudo add-apt-repository -y ppa:avengemedia/danklinux
}
# Taken out again when it has nothing for this computer, so apt doesn't keep asking it.
remove_ppa() {
  sudo add-apt-repository -y --remove ppa:avengemedia/danklinux || true
  sudo apt-get update || true
}

# NVIDIA's driver keeps a large pool of freed video memory for each Wayland compositor, which niri slowly
# fills (hundreds of MB to GBs). This profile, from niri's own NVIDIA notes, turns that pool off for niri.
nvidia_profile=/etc/nvidia/nvidia-application-profiles-rc.d/50-limit-free-buffer-pool-in-wayland-compositors.json
nvidia_files() {
  keep sudo "$nvidia_profile"
  sudo install -Dm644 "$here/niri/nvidia-profile.json" "$nvidia_profile"
}
desktop_files() {
  keep "$config/quickshell/shadow-vapor"
  shell_into "$config/quickshell/shadow-vapor"
  keep "$config/niri/config.kdl"
  settings_into "$here/niri/config.kdl" "$config/niri/config.kdl"
  [ -e "$config/niri/shadow-vapor-touch.kdl" ] || echo "// Written by the Touch button." > "$config/niri/shadow-vapor-touch.kdl"
}

# The app drawer (shadow-apps), Settings (shadow-settings) and the updater they use, ported from
# shdntw//sakura. They live in ~/.local/share/shadow-vapor/apps, with commands in ~/.local/bin.
apps_dir=${XDG_DATA_HOME:-$HOME/.local/share}/shadow-vapor
apps_files() {
  rm -rf "$apps_dir/apps"
  mkdir -p "$apps_dir" "$HOME/.local/bin" "${XDG_DATA_HOME:-$HOME/.local/share}/applications"
  cp -r "$here/apps" "$apps_dir/apps"
  find "$apps_dir/apps" -name __pycache__ -prune -exec rm -rf {} +
  chmod +x "$apps_dir"/apps/bin/*
  for tool in shadow-apps shadow-settings shadow-update shadow-wifi; do
    ln -sfn "$apps_dir/apps/bin/$tool" "$HOME/.local/bin/$tool"
  done
  printf '%s %s\n' "${SHADOW_VAPOR_REF:-main}" "$(date +%F)" > "$apps_dir/version"
  install -m644 "$here"/apps/desktop/*.desktop "${XDG_DATA_HOME:-$HOME/.local/share}/applications/"
  # Settings writes its part of the niri config once now, so the touchpad keeps tapping as before
  "$apps_dir/apps/bin/shadow-settings" --apply
}

login() {
  if [ "$arch" = 1 ]; then
    begin 1 "Installing what the login screen needs"
    task "Installing niri and Quickshell" login_arch
  elif ! command -v niri >/dev/null || ! command -v qs >/dev/null; then
    # The login screen is drawn by Quickshell on niri, also when the desktop is Vapor.
    begin 4 "Installing what the login screen needs"
    task "Updating the package list" refresh_list
    listed=1
    task "Installing the basics" apt_install fontconfig qt6-wayland qt6-svg-plugins qml6-module-qtquick \
      qml6-module-qtquick-window qml6-module-qtqml-workerscript
    niri_and_quickshell
    if [ -d /sys/module/nvidia ]; then task "Setting up the NVIDIA driver for niri" nvidia_files; fi
  fi
  begin 3 "Installing the login screen"
  local link=/etc/systemd/system/display-manager.service
  # Installing greetd can change this link, so keep the original before that.
  keep sudo "$link"
  task "Installing greetd" install_greetd
  task "Copying the login screen" login_files
  task "Making it your login screen" login_switch
  remember login
  ending "Done. The new login screen starts the next time you restart." \
    "If it does not appear within a minute, your old login screen comes back by itself."
}

login_arch() {
  local need=(greetd qt6-wayland qt6-svg fontconfig)
  # Omarchy has its own Quickshell, which must stay.
  if ! command -v niri >/dev/null; then need+=(niri); fi
  if ! command -v qs >/dev/null; then need+=(quickshell); fi
  pacman_install "${need[@]}"
  if [ -d /sys/module/nvidia ]; then nvidia_files; fi
}
install_greetd() {
  if [ "$arch" = 1 ]; then return; fi
  # The package starts itself right away, which would cover your screen. Wait for the restart.
  if ! packaged greetd; then sudo systemctl mask --runtime greetd.service; fi
  local code=0
  apt_install greetd || code=$?
  sudo systemctl unmask --runtime greetd.service
  return "$code"
}
login_files() {
  fonts
  command_file
  sudo mkdir -p /etc/greetd/shadow-vapor
  shell_into sudo /etc/greetd/shadow-vapor/shell
  sudo install -m644 "$here/vapor/shell/art/city.jpg" /etc/greetd/shadow-vapor/shell/
  sudo install -m644 "$here/greetd/niri.kdl" /etc/greetd/shadow-vapor/niri.kdl
  niri validate -c /etc/greetd/shadow-vapor/niri.kdl
  keep sudo /etc/greetd/config.toml
  sudo install -m644 "$here/greetd/config.toml" /etc/greetd/config.toml
  if [ "$arch" = 1 ]; then sudo sed -i 's/^vt = 7/vt = 1/; s/"_greetd"/"greeter"/' /etc/greetd/config.toml; fi
  sudo rm -f /etc/greetd/shadow-vapor/failed
  sudo install -Dm755 "$here/greetd/login-guard" /usr/local/lib/shadow-vapor/login-guard
  sudo install -m644 "$here/greetd/shadow-vapor-guard.service" "$here/greetd/shadow-vapor-old-login.service" /etc/systemd/system/
  sudo install -Dm644 "$here/greetd/greetd.service.conf" /etc/systemd/system/greetd.service.d/shadow-vapor.conf
  if [ "$arch" = 1 ]; then sudo sed -i 's/-o _greetd/-o greeter/' /etc/systemd/system/greetd.service.d/shadow-vapor.conf; fi
}
login_switch() {
  local unit
  sudo systemctl daemon-reload
  unit=$(systemctl show -P FragmentPath greetd.service)
  [ -n "$unit" ] || die "greetd is not installed properly."
  sudo ln -sfn "$unit" /etc/systemd/system/display-manager.service
  sudo systemctl daemon-reload
}

# Vapor: its own compositor, built here from this folder, and the shell that goes with it.
vapor() {
  # Wanted even if it stops halfway, so that "update" finishes it and "remove" cleans it up.
  remember vapor
  if [ "$arch" = 1 ]; then vapor_arch; return; fi
  begin 6 "Installing Vapor"
  task "Updating the package list" refresh_list
  listed=1
  # Ubuntu 26.04 and its RTX Spark image have wlroots 0.19 in "universe", which can be turned off.
  if ! available libwlroots-0.19-dev; then task "Turning on Ubuntu's universe packages" vapor_universe; fi
  if ! available libwlroots-0.19-dev; then vapor_no_wlroots; fi
  task "Installing what it is built with" apt_install meson ninja-build gcc pkgconf libwayland-dev wayland-protocols \
    libwlroots-0.19-dev libegl-dev libgles-dev libpixman-1-dev libxkbcommon-dev libinput-dev libxcb1-dev libxcb-icccm4-dev
  task "Installing what it runs with" apt_install xwayland python3-gi python3-gi-cairo gir1.2-gtk-4.0 \
    gir1.2-gtk4layershell-1.0 gir1.2-gtk4sessionlock-1.0 libgtk4-layer-shell0 gir1.2-vte-3.91 gir1.2-nm-1.0 gir1.2-polkit-1.0 network-manager wpasupplicant \
    nm-connection-editor network-manager-openvpn-gnome ca-certificates bluez upower power-profiles-daemon wireplumber \
    pulseaudio-utils brightnessctl playerctl swayidle wlopm wlr-randr grim wl-clipboard fontconfig nano man-db \
    libglib2.0-bin udisks2 xdg-utils xdg-terminal-exec shared-mime-info loupe papers showtime gnome-text-editor file-roller \
    xdg-user-dirs xdg-desktop-portal-wlr xdg-desktop-portal-gtk gnome-keyring
  vapor_finish
}
vapor_arch() {
  begin 5 "Installing Vapor"
  task "Installing what it is built with" pacman_install meson ninja gcc pkgconf wayland wayland-protocols wlroots0.20 \
    libglvnd mesa pixman libxkbcommon libinput libxcb xcb-util-wm
  task "Installing what it runs with" vapor_arch_programs
  vapor_finish
}
vapor_arch_programs() {
  local need=(xorg-xwayland python python-gobject python-cairo gtk4 gtk4-layer-shell vte4 libnm polkit networkmanager
    nm-connection-editor networkmanager-openvpn bluez bluez-utils upower wireplumber libpulse brightnessctl playerctl
    swayidle wlopm wlr-randr grim wl-clipboard fontconfig nano man-db glib2 udisks2 xdg-utils xdg-terminal-exec
    shared-mime-info loupe papers showtime gnome-text-editor file-roller xdg-user-dirs xdg-desktop-portal-wlr
    xdg-desktop-portal-gtk gnome-keyring adwaita-icon-theme pacman-contrib)
  # Another program can have this job already, and the two cannot be installed together.
  if ! command -v powerprofilesctl >/dev/null; then need+=(power-profiles-daemon); fi
  pacman_install "${need[@]}"
}
vapor_finish() {
  task "Building the compositor" vapor_build
  task "Copying the desktop" vapor_files
  task "Checking that the desktop can start" vapor_check
  ending "Vapor is installed. Log out, choose Vapor on the login screen, and sign in." \
    "Your other desktops are still there. If Vapor does not start, choose one of them." \
    "What went wrong is then in ~/.local/state/vapor.log"
}
# Finds a missing library now, and not as a black screen after signing in.
vapor_check() {
  PYTHONPATH=/usr/local/lib/vapor python3 - <<'E'
import curses
import cairo
import vaporshell
from ctypes import CDLL
from gi.repository import NM, Gdk, Gtk, Gtk4LayerShell, Gtk4SessionLock, Polkit, PolkitAgent, Vte
CDLL("libgtk4-layer-shell.so.0")
Gtk4LayerShell.get_major_version(), Vte.get_major_version(), NM.utils_version()
E
}
vapor_screens() {
  local new=1
  if login_failed; then new=0; else login; fi
  if [ "$arch" = 0 ]; then boot; fi
  if [ "$new" = 1 ]; then
    ending "All set. Restart the computer to finish." \
      "On the new login screen, type your password and Vapor starts. The Desktop button has your other desktops." \
      "If that screen does not appear within a minute, your old one comes back by itself."
  else
    ending "All set. Restart the computer to finish." "Your old login screen stays. Choose Vapor there."
  fi
}
vapor_universe() {
  command -v add-apt-repository >/dev/null || apt_install software-properties-common
  sudo add-apt-repository -y universe
  sudo apt-get update
}
vapor_no_wlroots() {
  local system
  # shellcheck source=/dev/null
  system=$(. /etc/os-release && echo "$PRETTY_NAME")
  printf '\n\n' >&2
  if dpkg --compare-versions "$(. /etc/os-release && echo "$VERSION_ID")" lt 26.04; then
    die "Vapor needs wlroots 0.19, which comes with Ubuntu 26.04. This is $system."
  fi
  echo "apt says this about wlroots:" >&2
  { LC_ALL=C apt-cache policy libwlroots-0.19-dev; grep -E '^(Err|E|W):' "$log" || true; } >&2
  die "apt could not find wlroots 0.19 on $system. Check that you are online, then run this again."
}
vapor_build() {
  local work code=0
  work=$(mktemp -d)
  { meson setup "$work" "$here/vapor/compositor" --buildtype=release -Dwerror=false && ninja -C "$work" && "$work/vapor" --version &&
    sudo install -Dm755 -t /usr/local/bin "$work/vapor" "$work/vapor-sky"; } || code=1
  rm -rf "$work"
  return "$code"
}
vapor_tools="vapor-shell vapor-term vapor-files vapor-browse vapor-update settings vapor-system vapor-lock"
vapor_units="vapor-session.target vapor-shell.service vapor-sky.service vapor-idle.service"
vapor_files() {
  local name from=$here/vapor
  command_file
  sudo rm -rf /usr/local/lib/vapor
  sudo mkdir -p /usr/local/lib/vapor
  sudo cp -r "$from/shell/bin" "$from/shell/vaporshell" "$from/shell/art" /usr/local/lib/vapor/
  sudo chmod -R u=rwX,go=rX /usr/local/lib/vapor
  for name in $vapor_tools; do sudo ln -sfn "/usr/local/lib/vapor/bin/$name" "/usr/local/bin/$name"; done
  for name in $vapor_units; do sudo install -Dm644 "$from/session/$name" "/usr/local/lib/systemd/user/$name"; done
  sudo install -Dm755 "$from/session/vapor-session" /usr/local/bin/vapor-session
  sudo install -Dm755 "$from/session/vapor-startup" /usr/local/libexec/vapor-startup
  sudo install -Dm755 "$from/session/vapor-report" /usr/local/bin/vapor-report
  sudo install -Dm644 -t /usr/share/wayland-sessions "$from/session/vapor.desktop" "$from/session/vapor-safe.desktop"
  sudo install -Dm644 "$from/session/portals.conf" /usr/local/share/xdg-desktop-portal/vapor-portals.conf
  name=pam
  if [ "$arch" = 1 ]; then name=pam-arch; fi
  sudo install -Dm644 "$from/session/$name" /etc/pam.d/vapor-lock
  for name in "$from"/session/apps/*.desktop; do sudo install -Dm644 "$name" "/usr/local/share/applications/$(basename "$name")"; done
  sudo install -Dm644 "$from/session/apps/vapor-mimeapps.list" /usr/local/share/applications/vapor-mimeapps.list
  sudo install -Dm644 "$from/session/apps/vapor-xdg-terminals.list" /usr/local/share/xdg-terminal-exec/vapor-xdg-terminals.list
  sudo install -Dm644 "$from/shell/art/MPLUS1Code.ttf" /usr/local/share/fonts/vapor/MPLUS1Code.ttf
  fc-cache -f /usr/local/share/fonts/vapor
  settings_into "$from/session/vapor.conf" "$config/vapor/vapor.conf"
}
vapor_remove() {
  local name
  for name in $vapor_tools vapor vapor-sky vapor-session vapor-report; do sudo rm -f "/usr/local/bin/$name"; done
  for name in $vapor_units; do sudo rm -f "/usr/local/lib/systemd/user/$name"; done
  for name in Shell Files System; do sudo rm -f "/usr/local/share/applications/org.shadowvapor.$name.desktop"; done
  sudo rm -f /usr/local/share/applications/vapor-mimeapps.list /usr/local/share/xdg-terminal-exec/vapor-xdg-terminals.list
  sudo rm -rf /usr/local/lib/vapor /usr/local/share/fonts/vapor /usr/local/libexec/vapor-startup \
    /usr/share/wayland-sessions/vapor.desktop /usr/share/wayland-sessions/vapor-safe.desktop /usr/local/share/xdg-desktop-portal/vapor-portals.conf /etc/pam.d/vapor-lock
  rm -rf "$config/vapor"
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
  ending "Done. You will see it the next time you restart."
}
startup_files() {
  local theme=/usr/share/plymouth/themes/shadow-vapor
  # An older look can have files that this one does not.
  sudo rm -rf "$theme"
  sudo mkdir -p "$theme"
  sudo install -m644 "$here"/plymouth/shadow-vapor/* "$theme/"
  sudo update-alternatives --install /usr/share/plymouth/themes/default.plymouth default.plymouth "$theme/shadow-vapor.plymouth" 50
  sudo update-alternatives --set default.plymouth "$theme/shadow-vapor.plymouth"
}
menu_files() {
  sudo rm -rf /boot/grub/themes/shadow-vapor
  sudo mkdir -p /boot/grub/themes/shadow-vapor /etc/default/grub.d
  sudo install -m644 "$here"/grub/shadow-vapor/* /boot/grub/themes/shadow-vapor/
  sudo install -m644 "$here/grub/shadow-vapor.cfg" /etc/default/grub.d/shadow-vapor.cfg
  sudo update-grub
}

remove() {
  say "Putting your files back"
  restore "$config/niri/config.kdl"
  restore "$config/foot/foot.ini"
  restore sudo "$session"
  unhook
  rm -rf "$apps_dir/apps" "$apps_dir/version" "$config/niri/shadow-vapor-settings.kdl"
  for tool in shadow-apps shadow-settings shadow-update shadow-wifi; do rm -f "$HOME/.local/bin/$tool"; done
  rm -f "${XDG_DATA_HOME:-$HOME/.local/share}"/applications/org.shadowvapor.*.desktop
  rm -rf "$config/shadow-vapor" "$HOME/.local/bin/shadow-vapor" "$config/niri/shadow-vapor-touch.kdl" "$config/niri/config.kdl.new" "$config/foot/foot.ini.new"
  restore "$config/quickshell/shadow-vapor"
  if grep -qxF "$nvidia_profile" "$kept" 2>/dev/null; then restore sudo "$nvidia_profile"; fi
  if [ -e /etc/greetd/shadow-vapor ]; then
    sudo rm -rf /etc/systemd/system/greetd.service.d/shadow-vapor.conf /etc/systemd/system/shadow-vapor-guard.service /etc/systemd/system/shadow-vapor-old-login.service /usr/local/lib/shadow-vapor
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
  if grep -qxF vapor "$installed" 2>/dev/null; then vapor_remove; fi
  sudo rm -rf /usr/local/share/fonts/shadow-vapor
  rm -f "$kept" "$sums" "$installed" "$(dirname "$kept")/source" "$(dirname "$kept")/chosen"
  say "Done. Programs such as niri and foot are still installed."
}

steps=()
for arg in "$@"; do
  case $arg in
    --from-source) source=1 ;;
    -h|--help) usage; exit 0 ;;
    vapor) steps+=(vapor vapor_screens) ;;
    all|desktop|terminal|login|boot|update|check|remove) steps+=("$arg") ;;
    *) usage >&2; die "Unknown step: $arg" ;;
  esac
done
[ ${#steps[@]} -gt 0 ] || { usage; exit 1; }
[ "$(id -u)" != 0 ] || die "Run this as yourself, not with sudo. It asks for your password when needed."
if [ "$arch" = 1 ]; then
  for step in "${steps[@]}"; do
    case $step in
      all) steps=(vapor vapor_screens) ;;
      desktop|terminal|boot) die "On Omarchy only Vapor and its login screen can be installed: ./install.sh vapor" ;;
    esac
  done
elif ! command -v apt-get >/dev/null; then die "This installer is for Ubuntu and Omarchy."; fi
# Picking single steps means that updates should not add the others.
case " ${steps[*]} " in *" desktop "*) mkdir -p "$(dirname "$kept")"; touch "$(dirname "$kept")/chosen" ;; esac
for step in "${steps[@]}"; do "$step"; done
if [ ${#endings[@]} -gt 0 ]; then say "${endings[0]}"; printf '%s\n' "${endings[@]:1}"; fi
rm -f "$log"

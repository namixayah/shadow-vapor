#!/usr/bin/env bash
# Downloads Shadow Vapor and runs its installer:
#   curl -fsSL https://raw.githubusercontent.com/namixayah/shadow-vapor/main/get.sh | bash
# Run the same line again to update.
# Pick other steps by adding them after "bash -s --", for example: bash -s -- login
set -euo pipefail

# Everything is in a function, so a download that stops halfway runs nothing.
main() {
  local ref=${SHADOW_VAPOR_REF:-main}
  local home=${XDG_DATA_HOME:-$HOME/.local/share}/shadow-vapor work
  if [ "$(id -u)" = 0 ]; then echo "Error: run this as yourself, not as root or with sudo." >&2; exit 1; fi
  for tool in curl tar gzip; do
    command -v "$tool" >/dev/null || { echo "Error: $tool is missing. Install it with: sudo apt install $tool" >&2; exit 1; }
  done
  if [ -e "$home" ] && [ ! -f "$home/install.sh" ]; then
    echo "Error: $home exists but is not Shadow Vapor. Move it away and try again." >&2; exit 1
  fi

  work=$(mktemp -d)
  # shellcheck disable=SC2064 # the folder name is fixed now on purpose
  trap "rm -rf '$work'" EXIT
  echo "Downloading Shadow Vapor ($ref)"
  curl -fsSL "https://codeload.github.com/namixayah/shadow-vapor/tar.gz/$ref" | tar -xz -C "$work" --strip-components=1
  [ -f "$work/install.sh" ] || { echo "Error: the download is incomplete. Try again." >&2; exit 1; }
  mkdir -p "$(dirname "$home")"
  rm -rf "$home"
  cp -r "$work" "$home"
  chmod 755 "$home" "$home/install.sh"

  # Arm computers (e.g. NVIDIA DGX Spark): the niri package source has nothing for them, so niri and
  # Quickshell are built from source. install.sh decides this by itself too; this only says so up front.
  case $(uname -m) in
    aarch64 | arm64) echo "Arm computer: niri and Quickshell will be built from their source code (15-30 minutes)." ;;
  esac
  # No step named: the desktop, or an update once the desktop is really installed. A desktop install that
  # stopped halfway leaves only "terminal" in the list; that is not an installed desktop, so this
  # installs it (niri, Quickshell and the rest) instead of only updating the terminal.
  if [ $# -eq 0 ]; then
    if grep -qxF desktop "${XDG_STATE_HOME:-$HOME/.local/state}/shadow-vapor/steps" 2>/dev/null; then set -- update; else set -- desktop; fi
  fi
  # This script arrives through a pipe, so questions must come from the keyboard.
  if { : </dev/tty; } 2>/dev/null; then "$home/install.sh" "$@" </dev/tty; else "$home/install.sh" "$@" </dev/null; fi
  echo "To update later, run this again, or: shadow-vapor update"
}

main "$@"

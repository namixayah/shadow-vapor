#!/usr/bin/env bash
# Downloads Shadow Vapor and runs its installer:
#   curl -fsSL https://raw.githubusercontent.com/namixayah/shadow-vapor/main/get.sh | bash
# Run the same line again to update.
# Pick other steps by adding them after "bash -s --", for example: bash -s -- login
set -euo pipefail

# Everything is in a function, so a download that stops halfway runs nothing.
main() {
  local ref=${SHADOW_VAPOR_REF:-main}
  local home=${XDG_DATA_HOME:-$HOME/.local/share}/shadow-vapor work commit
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
  # The exact version is written down, so that Settings can tell when there is a newer one.
  commit=$(curl -fsSL -H 'Accept: application/vnd.github.sha' "https://api.github.com/repos/namixayah/shadow-vapor/commits/$ref" 2>/dev/null) || commit=
  [[ $commit =~ ^[0-9a-f]{40}$ ]] || commit=
  curl -fsSL "https://codeload.github.com/namixayah/shadow-vapor/tar.gz/${commit:-$ref}" | tar -xz -C "$work" --strip-components=1
  [ -f "$work/install.sh" ] || { echo "Error: the download is incomplete. Try again." >&2; exit 1; }
  if [ -n "$commit" ]; then echo "$commit" >"$work/version"; fi
  mkdir -p "$(dirname "$home")"
  rm -rf "$home"
  cp -r "$work" "$home"
  chmod 755 "$home" "$home/install.sh"

  # No step named: everything, or an update once the desktop is installed or was started. An update also
  # finishes a desktop install that stopped halfway.
  if [ $# -eq 0 ]; then
    if grep -qxE 'desktop|desktop-started' "${XDG_STATE_HOME:-$HOME/.local/state}/shadow-vapor/steps" 2>/dev/null; then set -- update; else set -- all; fi
  fi
  # This script arrives through a pipe, so questions must come from the keyboard.
  if { : </dev/tty; } 2>/dev/null; then "$home/install.sh" "$@" </dev/tty; else "$home/install.sh" "$@" </dev/null; fi
  case " $* " in *" remove "* | *" check "*) return ;; esac
  echo "To update later, run this again, or: shadow-vapor update"
}

main "$@"

# Shadow Vapor for bash. Loaded from ~/.bashrc by install.sh.
# shellcheck shell=bash
# Turn off the picture at the top of new terminals with: SHADOW_VAPOR_QUIET=1

case $- in *i*) ;; *) return 0 ;; esac
case ${TERM:-} in dumb | linux) return 0 ;; esac

# The cut corners and letter tiles live in Kagezakura Mono, which foot is set to
# use here. Other terminals get plain signs, so nothing shows as empty boxes.
case $TERM in foot*) _sv_font=1 ;; *) _sv_font= ;; esac

# words WORD: writes WORD in Kagezakura Cut, two rows tall. Capitals and small
# letters are two different sets of tiles.
words() {
  local word=${1:-SakUrA} row n i q cells ch out
  if [ -z "$_sv_font" ]; then printf '%s\n' "$word"; return; fi
  for row in 0 8; do
    out=''
    for ((i = 0; i < ${#word}; i++)); do
      ch=${word:i:1} cells=8
      printf -v n '%d' "'$ch"
      if ((n >= 65 && n <= 90)); then n=$((n - 65)); elif ((n >= 97 && n <= 122)); then n=$((n - 71)); else out+='    '; continue; fi
      if [[ $ch = [Ii] ]]; then cells=5; fi
      for ((q = 0; q < cells; q++)); do
        printf -v ch '\\u%04x' $((0xE200 + 16 * n + row + q))
        out+=$ch
      done
    done
    printf '%b\n' "$out"
  done
}

# meter PERCENT [WIDTH]: one solid line, pink up to PERCENT.
meter() {
  local width=${2:-30} full line
  full=$((${1:-0} * width / 100))
  if ((full > width)); then full=$width; fi
  printf -v line '%*s' "$width" ''
  line=${line// /━}
  printf '\e[38;2;244;185;203m%s\e[38;2;84;67;75m%s\e[0m' "${line:0:full}" "${line:full}"
}

# sysinfo: the wordmark and a few facts about this computer.
sysinfo() {
  local pink=$'\e[38;2;244;185;203m' dim=$'\e[38;2;194;178;186m' off=$'\e[0m'
  local os chip gpu='' total used line disk
  os=$(. /etc/os-release 2>/dev/null && printf '%s' "${PRETTY_NAME:-Linux}")
  chip=$(awk -F': *' '/^model name/ { print $2; exit }' /proc/cpuinfo 2>/dev/null)
  [ -n "$chip" ] || chip=$(uname -m)
  for line in /proc/driver/nvidia/gpus/*/information; do
    [ -r "$line" ] && gpu=$(awk -F': *' '/^Model/ { sub(/^[ \t]+/, "", $2); print $2; exit }' "$line") && break
  done
  read -r total used < <(awk '/^MemTotal/ { t = $2 } /^MemAvailable/ { a = $2 } END { printf "%.0f %.0f\n", t / 1048576, (t - a) / 1048576 }' /proc/meminfo)
  printf '\n%s%s%s\n\n' "$pink" "$(words SakUrA)" "$off"
  printf "$dim%-9s$off%s\n" OS "$os" DESKTOP "${XDG_CURRENT_DESKTOP:-none}" CHIP "$chip"
  if [ -n "$gpu" ]; then printf "$dim%-9s$off%s\n" GPU "$gpu"; fi
  disk=$(df -P / 2>/dev/null | awk 'NR == 2 { sub(/%/, "", $5); print $5 }')
  printf "$dim%-9s$off%s  %s of %s GB\n" MEMORY "$(meter $((total ? used * 100 / total : 0)))" "$used" "$total"
  printf "$dim%-9s$off%s  %s%%\n" DISK "$(meter "${disk:-0}")" "${disk:-0}"
}

_sv_prompt() {
  local status=$? branch='' pink='\[\e[38;2;244;185;203m\]' ink='\[\e[38;2;18;12;16;48;2;244;185;203m\]'
  local dim='\[\e[38;2;194;178;186m\]' off='\[\e[0m\]' first='' last='' cut='/' mark='>' tone
  tone=$pink
  if [ -n "$_sv_font" ]; then first=$'\ue0ba' last=$'\ue0bc' cut=$'\ue0bd' mark=$'\ue100'; fi
  branch=$(git symbolic-ref --short -q HEAD 2>/dev/null || git rev-parse --short HEAD 2>/dev/null)
  # Branch names can hold characters bash would run inside a prompt.
  _sv_branch=$branch
  PS1="\n$pink$first$ink \w $off$pink$last$off"
  if [ -n "$branch" ]; then PS1+=" $dim$cut \${_sv_branch}$off"; fi
  if [ -n "${SSH_CONNECTION:-}" ]; then PS1+=" $dim$cut \h$off"; fi
  if [ -n "${VIRTUAL_ENV:-}" ]; then _sv_venv=${VIRTUAL_ENV##*/}; PS1+=" $dim$cut \${_sv_venv}$off"; fi
  if ((status)); then PS1+=" $dim$cut$off \[\e[38;2;255;138;138m\]failed $status$off"; tone='\[\e[38;2;255;138;138m\]'; fi
  PS1+="\n$tone$mark$off "
  return "$status"
}
export VIRTUAL_ENV_DISABLE_PROMPT=1
PROMPT_DIRTRIM=4
PS2=$'\\[\e[38;2;194;178;186m\\]/\\[\e[0m\\] '
# Run first, so it sees whether your command failed.
case ";${PROMPT_COMMAND[*]:-};" in
  *_sv_prompt*) ;;
  *) PROMPT_COMMAND=(_sv_prompt "${PROMPT_COMMAND[@]}") ;;
esac

# Pink folders, white programs, mauve links and archives.
export LS_COLORS='di=38;2;244;185;203:ln=38;2;205;180;224:ex=1;37:or=38;2;255;138;138:mi=38;2;255;138;138:pi=38;2;246;217;184:so=38;2;246;217;184:bd=38;2;246;217;184:cd=38;2;246;217;184:tw=38;2;18;12;16;48;2;244;185;203:ow=38;2;18;12;16;48;2;244;185;203:st=38;2;244;185;203:*.tar=38;2;217;143;168:*.gz=38;2;217;143;168:*.xz=38;2;217;143;168:*.zst=38;2;217;143;168:*.zip=38;2;217;143;168:*.deb=38;2;217;143;168:*.png=38;2;246;217;184:*.jpg=38;2;246;217;184:*.jpeg=38;2;246;217;184:*.svg=38;2;246;217;184:*.webp=38;2;246;217;184:*.mp4=38;2;246;217;184'
export GREP_COLORS='mt=1;38;2;18;12;16;48;2;244;185;203:fn=38;2;205;180;224:ln=38;2;194;178;186:se=38;2;142;122;132'
export LESS_TERMCAP_md=$'\e[38;2;244;185;203m' LESS_TERMCAP_me=$'\e[0m' LESS_TERMCAP_us=$'\e[4;38;2;205;180;224m' LESS_TERMCAP_ue=$'\e[0m'
export LESS_TERMCAP_so=$'\e[38;2;18;12;16;48;2;244;185;203m' LESS_TERMCAP_se=$'\e[0m' GROFF_NO_SGR=1
alias ls='ls --color=auto' grep='grep --color=auto'

if [ -n "$_sv_font" ]; then
  printf '\e]12;#F4B9CB\a' # pink cursor
  # Only in a new window, not in a shell started inside another one.
  if [ -z "${SHADOW_VAPOR_QUIET:-}" ] && [[ $(cat "/proc/$PPID/comm" 2>/dev/null) = foot* ]] && [ "${COLUMNS:-80}" -ge 50 ]; then sysinfo; fi
fi

#!/usr/bin/env bash
# Run from the Windows checkout using WSL2 Ubuntu. No global config edits.
set -euo pipefail
umask 077
ulimit -c 0
repo=$(cd "$(dirname "$0")/.." && pwd -P)
cd "$repo"
root=${QJG_ROOT:-"$HOME/.local/share/quantum-job-guardian"}
action=${1:-help}
if [[ "$action" == help ]]; then
  echo 'bash runtime/run.sh install | bridge | setup | doctor | readonly | demo | drill | verify | down | stop-gateway'
  exit 0
fi
if [[ "$root" != /* || "$root" == / || "$root" == "$repo" || "$root" == "$repo/"* || "$root" == /mnt/* ]]; then
  echo 'Choose a dedicated absolute Linux directory outside the checkout.' >&2
  exit 2
fi
if [[ "$action" == install && ! -e "$root" ]]; then
  mkdir -m 700 -p "$root"
  printf 'qjg-v1\n' > "$root/.qjg-runtime"
fi
if [[ "$(realpath -e "$root")" != "$root" || ! -O "$root" || ! -f "$root/.qjg-runtime" ]] ||
   [[ "$(cat "$root/.qjg-runtime")" != qjg-v1 ]]; then
  echo 'Run install first. Refusing to adopt an existing, unmarked directory.' >&2
  exit 2
fi
if [[ "$action" == verify ]]; then
  exec env -i HOME="$root/v12/home" PATH=/usr/bin:/bin LANG=C.UTF-8 QJG_ROOT="$root" \
    python3 -B -m guardian.operator "$@"
fi
wpython=${WPY:-$(command -v python.exe || true)}
wdocker=${WDOCKER:-$(command -v docker.exe || true)}
if [[ ! -x "$wpython" || ! -x "$wdocker" ]]; then
  echo 'WSL interop needs Windows python.exe and docker.exe on PATH.' >&2
  exit 2
fi
local_app=$("$wpython" -I -X utf8 -c 'import os; print(os.environ["LOCALAPPDATA"])' | tr -d '\r')
winroot="$(wslpath -u "$local_app")/QuantumJobGuardian"
cleanpath="$root/v12/bin:$root/node/bin:$root/oc/node_modules/.bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
exec env -i HOME="$root/v12/home" QJG_ROOT="$root" WIN_LOCAL="$winroot" \
  WPY="$wpython" WDOCKER="$wdocker" LANG=C.UTF-8 TERM=dumb PATH="$cleanpath" \
  WSL_INTEROP="${WSL_INTEROP:-}" XDG_RUNTIME_DIR="/run/user/$(id -u)" \
  bash --norc --noprofile runtime/host.sh "$@"

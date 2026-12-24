#!/usr/bin/env bash
# From a Windows checkout, inside Ubuntu on WSL2. Never use a remote Docker context.
set -euo pipefail
umask 077
ulimit -c 0
repo=$(cd "$(dirname "$0")/.." && pwd -P)
cd "$repo"
root=${QJG_ROOT:-"$HOME/.local/share/quantum-job-guardian"}
case "${1:-help}" in
  start|finish|verify|down) ;;
  *) echo "bash policytrial/run.sh start --arm A | finish|verify|down --run ID"; exit 2 ;;
esac
if [[ "$root" != /* || "$root" == / || "$root" == "$repo" || "$root" == "$repo/"* || "$root" == /mnt/* ||
      "$(realpath -e "$root")" != "$root" || ! -O "$root" || ! -f "$root/.qjg-runtime" ||
      "$(cat "$root/.qjg-runtime")" != qjg-v1 ]]; then
  echo 'Use the dedicated Guardian runtime in WSL2.' >&2
  exit 2
fi
clean=(env -i HOME="$root/v12/home" QJG_ROOT="$root" LANG=C.UTF-8)
if [[ "$1" == verify ]]; then
  exec "${clean[@]}" PATH=/usr/bin:/bin python3 -B -m policytrial.runner "$@"
fi
wdocker=${WDOCKER:-$(command -v docker.exe || true)}
[[ "$wdocker" == /* && -x "$wdocker" ]] || { echo 'WSL interop needs docker.exe.' >&2; exit 2; }
clean+=(TERM=dumb WDOCKER="$wdocker" WSL_INTEROP="${WSL_INTEROP:-}" XDG_RUNTIME_DIR="/run/user/$(id -u)"
        PATH="$root/v12/bin:$root/node/bin:$root/oc/node_modules/.bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin")
endpoint=$("${clean[@]}" "$wdocker" context inspect --format '{{.Endpoints.docker.Host}}' | tr -d '\r')
case "$endpoint" in
  npipe:////./pipe/dockerDesktopLinuxEngine|npipe:////./pipe/docker_engine) ;;
  *) echo 'Use the local Windows Docker Desktop context.' >&2; exit 2 ;;
esac
[[ "$("${clean[@]}" "$wdocker" info --format '{{.OperatingSystem}}')" == "Docker Desktop"* ]] || exit 2
exec "${clean[@]}" python3 -B -m policytrial.runner "$@"

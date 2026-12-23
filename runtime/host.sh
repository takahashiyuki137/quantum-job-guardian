#!/usr/bin/env bash
# Internal entry point. runtime/run.sh supplies a dedicated HOME and clean environment.
set -euo pipefail
umask 077
repo="$PWD"
root=${QJG_ROOT:?Use runtime/run.sh}
[[ "$HOME" == "$root/v12/home" && -f "$root/.qjg-runtime" ]]
gateway=qjg-gateway12
image=quay.io/ai-openshell/gateway@sha256:c171c95261db6e0d9e245057f21b70896ac9c435d2bc383415914ee72fab3a8c
tls="$WIN_LOCAL/tls-qjg12"
docker() { "$WDOCKER" "$@" </dev/null; }

case "$1" in
  setup|doctor|readonly|demo|drill|down|stop-gateway)
    endpoint=$(docker context inspect --format '{{.Endpoints.docker.Host}}' | tr -d '\r')
    case "$endpoint" in
      npipe:////./pipe/dockerDesktopLinuxEngine|npipe:////./pipe/docker_engine) ;;
      *) echo 'Use a local Windows Docker Desktop context.' >&2; exit 2 ;;
    esac
    [[ "$(docker info --format '{{.OperatingSystem}}')" == "Docker Desktop"* ]] || exit 2
    ;;
esac

fetch() {
  local url=$1 file=$2 sha=$3
  if [[ ! -f "$file" ]]; then
    curl -q -fLsS --proto '=https' --proto-redir '=https' --retry 3 --connect-timeout 30 \
      --max-time 480 -o "$file.part" "$url"
    printf '%s  %s\n' "$sha" "$file.part" | sha256sum -c -
    mv "$file.part" "$file"
  fi
  printf '%s  %s\n' "$sha" "$file" | sha256sum -c -
}

install_runtime() {
  [[ "$(uname -m)" == x86_64 ]]
  mkdir -p "$HOME" "$root/downloads" "$root/v12/bin" "$root/node" "$root/oc"
  local base=https://github.com/ai-openshell/openshell/releases/download/v0.1.12
  (
    cd "$root/downloads"
    fetch "$base/openshell-x86_64-unknown-linux-musl.tar.gz" client12.tar.gz \
      c7a405a031cd2900d04a6489980a01653b6adac003b821dba0d5cc0e46240b5d
    fetch "$base/openshell-gateway-x86_64-unknown-linux-gnu.tar.gz" gateway12.tar.gz \
      7bc66d05fce1f374f5d1b3a03b85ffb3feeb89a90c3caec60fed597b7577b6b5
    fetch https://nodejs.org/dist/v24.24.0/node-v24.24.0-linux-x64.tar.xz node24.tar.xz \
      e18f625c59096773a08eabc889e41a9b44a265478ca3ad36441b66f8216dde17
    tar --no-same-owner -xzf client12.tar.gz -C "$root/v12/bin" openshell
    tar --no-same-owner -xzf gateway12.tar.gz -C "$root/v12/bin" openshell-gateway
    if [[ ! -x "$root/node/bin/node" ]]; then
      tar --no-same-owner -xJf node24.tar.xz --strip-components=1 -C "$root/node"
    fi
  )
  [[ "$(node --version)" == v24.24.0 ]]
  cp runtime/deps/package.json runtime/deps/package-lock.json "$root/oc/"
  (cd "$root/oc" && npm ci --ignore-scripts --no-audit --no-fund --registry=https://registry.npmjs.org)
  openshell --version
  printf 'Installed the pinned runtime. Start the bridge in another WSL terminal.\n'
}

owned_gateway() {
  local result expected
  expected=$(docker image inspect "$image" --format '{{.Id}}' | tr -d '\r')
  result=$(docker inspect "$gateway" --format '{{index .Config.Labels "project"}} {{.Config.Image}} {{.Image}}' | tr -d '\r')
  [[ "$result" == "qjg $image $expected" ]] || { echo 'Gateway ownership mismatch.' >&2; exit 2; }
}

register_client() {
  # The standalone gateway writes client material beside its server files.
  # 'gateway add --local' requires the three client files in the CLI home first.
  local target="$HOME/.config/openshell/gateways/openshell/mtls"
  local item source
  [[ "$(realpath -m "$target")" == "$target" && "$(realpath -e "$tls")" == "$tls" ]] || {
    echo 'Refusing an unexpected local certificate location.' >&2
    exit 2
  }
  install -d -m 700 "$target"
  for item in ca.crt tls.crt tls.key; do
    source="$tls/client/$item"
    if [[ "$item" == ca.crt ]]; then source="$tls/$item"; fi
    [[ -f "$source" && ! -L "$source" && ! -L "$target/$item" ]] || exit 2
    if [[ -e "$target/$item" ]]; then
      if ! cmp -s "$source" "$target/$item"; then
        echo 'Local client identity mismatch. Will not overwrite it.' >&2
        exit 2
      fi
    else
      install -m 600 "$source" "$target/$item"
    fi
  done
  openshell gateway add https://127.0.0.1:17671 --local --name openshell
}

start_gateway() {
  local ref
  for ref in "$image" \
    quay.io/ai-openshell/sandbox@sha256:df6123b3de3b546e669165facec25e66fd949da08ba458effb90e48746f20362 \
    quay.io/ai-openshell/supervisor@sha256:3750e2cb0dfda4b7985cec1e3975520174483b42561517a6971d838c1f47916f \
    python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2
  do
    docker image inspect "$ref" --format '{{.Id}}' >/dev/null 2>&1 || docker pull "$ref"
  done
  if docker inspect "$gateway" --format '{{.Id}}' >/dev/null 2>&1; then
    owned_gateway
    if [[ "$(docker inspect "$gateway" --format '{{.State.Running}}' | tr -d '\r')" != true ]]; then
      docker start "$gateway"
    fi
  else
    if [[ -e "$tls" ]]; then
      echo 'An existing PKI directory needs inspection. Will not replace it.' >&2
      exit 2
    fi
    mkdir -p "$WIN_LOCAL"
    openshell-gateway generate-certs --output-dir "$tls" --server-san host.docker.internal \
      --server-san host.openshell.internal --server-san "$gateway" >"$root/cert-setup.log" 2>&1
    docker run -d --name "$gateway" --label project=qjg --user 0 --memory 192m --pids-limit 192 \
      -p 127.0.0.1:17670:17670 \
      -v /var/run/docker.sock:/var/run/docker.sock \
      -v /var/lib/qjg-guardian12:/var/lib/qjg-guardian12 \
      -v "$(wslpath -w "$tls"):/qjg-tls:ro" \
      -v "$(wslpath -w "$repo/runtime/gateway.toml"):/etc/openshell/gateway.toml:ro" \
      -e 'OPENSHELL_DB_URL=sqlite:/var/lib/qjg-guardian12/gateway.db?mode=rwc' \
      -e HOME=/var/lib/qjg-guardian12 -e XDG_DATA_HOME=/var/lib/qjg-guardian12 \
      "$image" --config /etc/openshell/gateway.toml
    owned_gateway
  fi
  if [[ ! -e "$HOME/.config/openshell/active_gateway" ]]; then
    register_client
  fi
  for _ in {1..12}; do
    if openshell status >/dev/null 2>&1; then return 0; fi
    sleep 1
  done
  echo 'No authenticated gateway connection. Check the dedicated bridge.' >&2
  exit 2
}

case "$1" in
  install) install_runtime ;;
  bridge) export PATH="$(dirname "$WPY"):$PATH"; exec python3 -B runtime/loopback.py serve ;;
  setup) start_gateway; exec python3 -B -m guardian.operator setup ;;
  stop-gateway)
    owned_gateway
    boxes=$(openshell sandbox list -o json)
    if ! python3 -c 'import json, sys; d=json.load(sys.stdin); sys.exit(0 if d["sandboxes"] == [] and not d["next_page_token"] else 1)' <<<"$boxes"; then
      echo 'Use down for the remaining project sessions first.' >&2
      exit 2
    fi
    docker stop "$gateway" ;;
  doctor|readonly|demo|drill|down) exec python3 -B -m guardian.operator "$@" ;;
  *) echo 'Unknown command. See bash runtime/run.sh help.' >&2; exit 2 ;;
esac

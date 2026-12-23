"""Windows launcher for a separate, local-only Ollama model store."""
import argparse
import http.client
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys

MODEL = "qwen3:4b-instruct-2507-q4_K_M"
DIGEST = "0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0"
HOST = "127.0.0.1"
PORT = 11439


def check():
    conn = http.client.HTTPConnection(HOST, PORT, timeout=10)
    try:
        conn.request("GET", "/api/tags")
        response = conn.getresponse()
        if response.status != 200:
            raise SystemExit("Unexpected model service.")
        entries = json.load(response)["models"]
        if not any(row["name"].lower() == MODEL.lower() and row["digest"] == DIGEST for row in entries):
            raise SystemExit("Expected model or digest missing. Check the official Ollama listing.")
        print("Verified local model", MODEL, DIGEST)
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["serve", "pull", "check"])
    args = parser.parse_args()
    if sys.platform != "win32":
        sys.exit("Use Windows Python for this launcher.")
    root = Path(os.environ["LOCALAPPDATA"]) / "QuantumJobGuardian"
    root.mkdir(exist_ok=True)
    exe = shutil.which("ollama.exe")
    if not exe:
        sys.exit("Install Ollama on Windows first.")
    env = {k: os.environ[k] for k in (
        "PATH", "SystemRoot", "SYSTEMDRIVE", "PATHEXT", "USERPROFILE", "LOCALAPPDATA",
        "APPDATA", "TEMP", "TMP", "COMSPEC", "PROGRAMFILES", "WINDIR") if k in os.environ}
    env.update(OLLAMA_MODELS=str(root / "models"), OLLAMA_HOST=f"{HOST}:{PORT}",
               OLLAMA_NUM_PARALLEL="1", OLLAMA_MAX_LOADED_MODELS="1", OLLAMA_NO_CLOUD="1",
               OLLAMA_KEEP_ALIVE="3m", OLLAMA_CONTEXT_LENGTH="16384")
    if args.action == "serve":
        with socket.socket() as sock:
            if sock.connect_ex((HOST, PORT)) == 0:
                sys.exit("Port 11439 is already occupied.")
        print("Local inference only. Keep this terminal open. Stop with Ctrl+C.", flush=True)
        raise SystemExit(subprocess.call([exe, "serve"], cwd=root, env=env))
    if args.action == "pull":
        subprocess.run([exe, "pull", MODEL], cwd=root, env=env, check=True)
    check()


if __name__ == "__main__":
    main()

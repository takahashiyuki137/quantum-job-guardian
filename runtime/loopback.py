"""WSL2 NAT only. Keep both desktop listeners private to Windows loopback.

No host selection, credential forwarding or port publication. This host-side
adapter carries OpenShell's end-to-end mTLS and bounded local inference.
The OpenShell workload gets neither this file nor access to the adapter.
"""
import argparse
import asyncio
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

LOOP = "127.0.0.1"
GATEWAY = 17670
INFERENCE = 11439
MODELS = {"qwen3:4b-instruct-2507-q4_K_M"}
LIMIT = 2 * 1024 * 1024


def _windows_stream():
    """Copy a single mTLS stream without terminating TLS or storing data."""
    with socket.create_connection((LOOP, GATEWAY), timeout=15) as sock:
        sock.settimeout(None)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

        def send():
            try:
                while data := os.read(0, 65536):
                    sock.sendall(data)
                sock.shutdown(socket.SHUT_WR)
            except OSError:
                pass

        threading.Thread(target=send, daemon=True).start()
        while data := sock.recv(65536):
            sys.stdout.buffer.write(data)
            sys.stdout.buffer.flush()


def _metrics(request, raw, start):
    """Opt-in local diagnostics. No messages, arguments, IDs or generated text."""
    path = Path(os.environ["LOCALAPPDATA"]) / "QuantumJobGuardian" / "metrics"
    if not path.is_dir():
        return
    parts = [json.loads(line) for line in raw.splitlines() if line.strip()]
    end = parts[-1]
    names = {"skills_read", "exec", "queue_status"}
    calls = [call.get("function", {}) for part in parts for call in part.get("message", {}).get("tool_calls", [])]
    options = request.get("options", {})
    messages = request["messages"]
    stats = {
        "start": start, "end": time.time(), "model": request["model"],
        "stream": request.get("stream", True), "messages": len(messages),
        "tool_results": sum(m.get("role") == "tool" for m in messages),
        "tool_schemas": len(request.get("tools", [])),
        "num_ctx": options.get("num_ctx"), "num_predict": options.get("num_predict"),
        "prompt_eval_count": end.get("prompt_eval_count"), "eval_count": end.get("eval_count"),
        "eval_duration": end.get("eval_duration"), "done": end.get("done") is True,
        "reason": end.get("done_reason") if end.get("done_reason") in ("stop", "length", "load") else "other",
        "calls": [c.get("name") if c.get("name") in names else "other" for c in calls],
        "valid_arguments": all(isinstance(c.get("arguments"), dict) for c in calls),
    }
    with (path / "ollama.jsonl").open("a", encoding="utf-8") as handle:
        print(json.dumps(stats), file=handle)


def _windows_inference():
    """Forward one local chat request. No model management, remote models or redirects."""
    body = sys.stdin.buffer.read(LIMIT + 1)
    if len(body) > LIMIT:
        return
    request = json.loads(body)
    if not isinstance(request, dict) or request.get("model") not in MODELS or not isinstance(request.get("messages"), list):
        return
    start = time.time()
    conn = http.client.HTTPConnection(LOOP, INFERENCE, timeout=300)
    try:
        conn.request("POST", "/api/chat", body, {"Content-Type": "application/json"})
        result = conn.getresponse()
        if result.status != 200:
            return
        kind = "application/x-ndjson" if request.get("stream", True) else "application/json"
        sys.stdout.buffer.write(
            f"HTTP/1.1 200 OK\r\nContent-Type: {kind}\r\nConnection: close\r\n\r\n".encode()
        )
        raw = bytearray()
        while data := result.read1(65536):
            sys.stdout.buffer.write(data)
            sys.stdout.buffer.flush()
            if len(raw) <= LIMIT:
                raw.extend(data)
        if 0 < len(raw) <= LIMIT:
            try:
                _metrics(request, raw, start)
            except (ValueError, AttributeError, OSError, TypeError, IndexError, KeyError):
                pass
    finally:
        conn.close()


async def pump(src, dst):
    while data := await src.read(65536):
        dst.write(data)
        await dst.drain()
    if dst.can_write_eof():
        dst.write_eof()


async def read_chat(reader):
    head = (await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)).split(b"\r\n")
    if head[0] != b"POST /api/chat HTTP/1.1":
        return None
    sizes = [line.split(b":", 1)[1].strip() for line in head if line.lower().startswith(b"content-length:")]
    if len(sizes) != 1 or not sizes[0].isdigit() or not 0 < int(sizes[0]) <= LIMIT:
        return None
    if any(line.lower().startswith(b"transfer-encoding:") for line in head):
        return None
    return await asyncio.wait_for(reader.readexactly(int(sizes[0])), 8)


async def serve(windows_python, script):
    slots = asyncio.Semaphore(16)

    async def bridge(reader, writer, kind):
        child, task = None, None
        try:
            async with slots:
                if kind == "chat":
                    data = await read_chat(reader)
                    if not data:
                        writer.write(b"HTTP/1.1 404 Not Found\r\nConnection: close\r\n\r\n")
                        return
                child = await asyncio.create_subprocess_exec(
                    windows_python, "-I", "-u", script, kind,
                    stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                if kind == "chat":
                    child.stdin.write(data)
                    await child.stdin.drain()
                    child.stdin.close()
                else:
                    task = asyncio.create_task(pump(reader, child.stdin))
                await pump(child.stdout, writer)
        except (OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, ValueError, TimeoutError):
            pass
        finally:
            if task:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            if child and child.returncode is None:
                child.stdin.close()
                try:
                    await asyncio.wait_for(child.wait(), 2)
                except TimeoutError:
                    child.kill()
                    await child.wait()
            writer.close()

    gateway = await asyncio.start_server(lambda r, w: bridge(r, w, "mtls"), LOOP, 17671)
    ollama = await asyncio.start_server(lambda r, w: bridge(r, w, "chat"), LOOP, 11435)
    print("WSL loopback ready", flush=True)
    async with gateway, ollama:
        await asyncio.gather(gateway.serve_forever(), ollama.serve_forever())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=["serve", "mtls", "chat"])
    role = parser.parse_args().role
    if role == "serve" and sys.platform == "linux":
        winpy = shutil.which("python.exe")
        if not winpy:
            sys.exit("Put Windows Python on the WSL interop PATH.")
        source = subprocess.check_output(["wslpath", "-w", str(Path(__file__).resolve())], text=True)
        asyncio.run(serve(winpy, source.strip()))
    elif os.name == "nt" and role in ("mtls", "chat"):
        import msvcrt
        msvcrt.setmode(0, os.O_BINARY)
        msvcrt.setmode(1, os.O_BINARY)
        try:
            _windows_stream() if role == "mtls" else _windows_inference()
        except (OSError, ValueError, http.client.HTTPException):
            sys.exit(1)
    else:
        sys.exit("Run the serve role from WSL2.")

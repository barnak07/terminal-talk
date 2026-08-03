#!/usr/bin/env python3
"""
test_chat.py
Automated test suite for server.py / client.py.

Strategy
--------
- server.py is launched as a subprocess with stdin/stdout pipes so we can
  feed it keystrokes and read its terminal output programmatically.
- A raw socket plays the role of the client, giving us direct control over
  exactly what bytes hit the server (normal messages, QUIT_SIGNAL, abrupt
  close, etc.).
- ANSI escape codes are stripped before matching so colour formatting does
  not interfere with pattern matching.

Tests
-----
  1  Syntax check          (py_compile both files)
  2  Server banner         (startup output contains expected text)
  3  Connection accepted   (server prints "Friend connected" after accept)
  4  Friend: label         (incoming message prefixed with "Friend:")
  5  You: → client         (message typed on server arrives at raw socket)
  6  Graceful /quit        (QUIT_SIGNAL → "Friend has left the chat")
  7  Server exits cleanly  (process terminates after graceful quit)
  8  Unexpected disconnect (abrupt close → "unexpectedly" in server output)
"""

import os
import re
import socket
import subprocess
import sys
import threading
import time

# ── Constants ────────────────────────────────────────────────────────────────
PORT      = 5555
HOST      = "127.0.0.1"
QUIT_SIG  = "__QUIT__"
ANSI_RE   = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")

# ── Helpers ──────────────────────────────────────────────────────────────────

def strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text).strip()


def drain_stdout(proc: subprocess.Popen, lines: list, stop: threading.Event) -> None:
    """Background thread: read a process's stdout line-by-line into `lines`."""
    while not stop.is_set():
        try:
            raw = proc.stdout.readline()
            if not raw:
                break
            cleaned = strip_ansi(raw.decode("utf-8", errors="replace"))
            if cleaned:
                lines.append(cleaned)
        except Exception:
            break


def wait_for(lines: list, pattern: str, timeout: float = 5.0) -> bool:
    """Poll `lines` until a line matching `pattern` appears or `timeout` expires."""
    rx       = re.compile(pattern, re.IGNORECASE)
    deadline = time.time() + timeout
    while time.time() < deadline:
        if any(rx.search(l) for l in lines):
            return True
        time.sleep(0.05)
    return False


def launch_server() -> subprocess.Popen:
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    return subprocess.Popen(
        [sys.executable, "server.py"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=env,
    )


# ── Test runner ──────────────────────────────────────────────────────────────

def run() -> bool:
    results: list[tuple[str, bool]] = []

    def record(label: str, ok: bool, detail: str = "") -> bool:
        tag    = "[PASS]" if ok else "[FAIL]"
        suffix = f"  →  {detail}" if detail else ""
        print(f"  {tag}  {label}{suffix}")
        results.append((label, ok))
        return ok

    # ── Pre-flight: make sure port is free ───────────────────────────────────
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind((HOST, PORT))
        probe.close()
    except OSError:
        print(f"\n[ERROR] Port {PORT} is already in use.")
        print("        Stop any running server.py, then re-run the tests.\n")
        return False

    print("\n" + "=" * 60)
    print("  Terminal Talk — Test Suite")
    print("=" * 60)

    # ────────────────────────────────────────────────────────────────────────
    # 1. Syntax check
    # ────────────────────────────────────────────────────────────────────────
    print("\n── 1. Syntax check ─────────────────────────────────────────")
    for fname in ("server.py", "client.py"):
        r = subprocess.run(
            [sys.executable, "-m", "py_compile", fname],
            capture_output=True,
            text=True,
        )
        record(
            f"py_compile {fname}",
            r.returncode == 0,
            r.stderr.strip() if r.returncode != 0 else "",
        )

    # ────────────────────────────────────────────────────────────────────────
    # 2. Server banner
    # ────────────────────────────────────────────────────────────────────────
    print("\n── 2. Server starts and prints banner ──────────────────────")
    srv       = launch_server()
    srv_lines: list[str] = []
    drain_stop = threading.Event()
    threading.Thread(
        target=drain_stdout, args=(srv, srv_lines, drain_stop), daemon=True
    ).start()

    record(
        "Banner contains 'Waiting' or 'Listening'",
        wait_for(srv_lines, r"waiting|listening"),
    )

    # ────────────────────────────────────────────────────────────────────────
    # 3. Client connects and server acknowledges
    # ────────────────────────────────────────────────────────────────────────
    print("\n── 3. Raw-socket client connects ───────────────────────────")
    time.sleep(0.2)
    csock: socket.socket | None = None
    try:
        csock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        csock.settimeout(5)
        csock.connect((HOST, PORT))
        record(
            "Server prints 'Friend connected'",
            wait_for(srv_lines, r"friend connected"),
        )
    except Exception as exc:
        record("Server prints 'Friend connected'", False, str(exc))
        csock = None

    # ────────────────────────────────────────────────────────────────────────
    # 4. Incoming message displayed as "Friend:"
    # ────────────────────────────────────────────────────────────────────────
    print("\n── 4. Incoming message labelled 'Friend:' ──────────────────")
    if csock:
        payload = "hello from test client"
        csock.sendall(payload.encode())
        record(
            "Server stdout contains 'Friend: hello from test client'",
            wait_for(srv_lines, rf"friend.*{re.escape(payload)}"),
        )
    else:
        record("Friend: label on incoming message", False, "skipped — no socket")

    # ────────────────────────────────────────────────────────────────────────
    # 5. Server → client message delivery
    # ────────────────────────────────────────────────────────────────────────
    print("\n── 5. Server sends a message; client socket receives it ────")
    if csock:
        outgoing = "hello from server"
        srv.stdin.write((outgoing + "\n").encode())
        srv.stdin.flush()
        try:
            csock.settimeout(4)
            received = csock.recv(4096).decode()
            record(
                "Client received exact message from server",
                received == outgoing,
                f"got {repr(received)}",
            )
        except socket.timeout:
            record("Client received exact message from server", False, "timed out")
    else:
        record("Server → client delivery", False, "skipped — no socket")

    # ────────────────────────────────────────────────────────────────────────
    # 6. Graceful /quit via QUIT_SIGNAL
    # ────────────────────────────────────────────────────────────────────────
    print("\n── 6. Graceful quit — QUIT_SIGNAL ──────────────────────────")
    if csock:
        csock.sendall(QUIT_SIG.encode())
        record(
            "Server shows '[Friend has left the chat]'",
            wait_for(srv_lines, r"friend has left"),
        )
        try:
            csock.close()
        except OSError:
            pass
    else:
        record("Graceful quit (QUIT_SIGNAL)", False, "skipped — no socket")

    # ────────────────────────────────────────────────────────────────────────
    # 7. Server process exits cleanly after graceful quit
    # ────────────────────────────────────────────────────────────────────────
    print("\n── 7. Server process exits cleanly ─────────────────────────")
    try:
        code = srv.wait(timeout=5)
        record("Server exited after graceful quit", True, f"exit code {code}")
    except subprocess.TimeoutExpired:
        record("Server exited after graceful quit", False, "still running — killing it")
        srv.kill()
    drain_stop.set()

    # ────────────────────────────────────────────────────────────────────────
    # 8. Unexpected disconnect distinguished from /quit
    # ────────────────────────────────────────────────────────────────────────
    print("\n── 8. Abrupt disconnect message ────────────────────────────")
    time.sleep(0.4)     # give the OS time to release the port
    srv2       = launch_server()
    srv2_lines: list[str] = []
    drain2_stop = threading.Event()
    threading.Thread(
        target=drain_stdout, args=(srv2, srv2_lines, drain2_stop), daemon=True
    ).start()

    wait_for(srv2_lines, r"waiting", timeout=3)
    try:
        sock2 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock2.connect((HOST, PORT))
        wait_for(srv2_lines, r"friend connected", timeout=3)
        time.sleep(0.2)
        sock2.close()   # abrupt — no QUIT_SIGNAL sent
        record(
            "Server shows 'unexpectedly' for abrupt close",
            wait_for(srv2_lines, r"unexpectedly"),
        )
    except Exception as exc:
        record("Abrupt disconnect message", False, str(exc))
    finally:
        drain2_stop.set()
        srv2.terminate()

    # ────────────────────────────────────────────────────────────────────────
    # Summary
    # ────────────────────────────────────────────────────────────────────────
    passed = sum(1 for _, ok in results if ok)
    total  = len(results)
    print("\n" + "=" * 60)
    print(f"  Results: {passed} / {total} passed")
    print("=" * 60)
    for name, ok in results:
        print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    print("=" * 60 + "\n")
    return passed == total


if __name__ == "__main__":
    sys.exit(0 if run() else 1)

import socket
import sys
import threading

PORT = 5555

# ── ANSI formatting ─────────────────────────────────────────────────────────
RESET  = "\033[0m"
BOLD   = "\033[1m"
CYAN   = "\033[96m"
GREEN  = "\033[92m"
YELLOW = "\033[93m"

# Consistent labels used by both threads
PROMPT       = f"{CYAN}{BOLD}You{RESET}: "      # outgoing prompt
FRIEND_LABEL = f"{GREEN}{BOLD}Friend{RESET}: "  # incoming label

def _info(msg: str) -> str:
    """Wrap a status/system line in yellow brackets."""
    return f"{YELLOW}[{msg}]{RESET}"

# ── Protocol sentinel ───────────────────────────────────────────────────────
# Sent over the socket before closing so the remote peer can distinguish an
# intentional /quit from an unexpected network drop.
QUIT_SIGNAL = "__QUIT__"

# ── Shared threading primitives ─────────────────────────────────────────────
# stop_event : set by whichever thread detects a disconnect / quit first;
#              the main thread blocks on it, then closes the socket.
# print_lock : ensures the send and receive threads never write to stdout
#              simultaneously and produce garbled output.
stop_event = threading.Event()
print_lock  = threading.Lock()


# ── Receive thread ──────────────────────────────────────────────────────────
def receive_messages(sock: socket.socket) -> None:
    """
    Daemon thread — receives incoming data and prints it.

    Before printing each message it erases the current input line with the
    ANSI sequence  \\r\\033[K  so the Friend:/You: labels never overlap,
    then redraws the You: prompt so the send thread can keep typing.

    When QUIT_SIGNAL arrives the peer has closed intentionally; any OSError
    means the socket was closed by the local side during shutdown.
    """
    while not stop_event.is_set():
        try:
            data = sock.recv(4096)
        except OSError:
            if not stop_event.is_set():
                with print_lock:
                    sys.stdout.write(f"\r\033[K{_info('Connection lost')}\n")
                    sys.stdout.flush()
            stop_event.set()
            return

        if not data:
            # Empty read → peer closed the socket without sending QUIT_SIGNAL
            with print_lock:
                sys.stdout.write(f"\r\033[K{_info('Friend disconnected unexpectedly')}\n")
                sys.stdout.flush()
            stop_event.set()
            return

        text = data.decode("utf-8")

        if text == QUIT_SIGNAL:
            # Peer typed /quit — clean intentional exit
            with print_lock:
                sys.stdout.write(f"\r\033[K{_info('Friend has left the chat')}\n")
                sys.stdout.flush()
            stop_event.set()
            return

        with print_lock:
            # \r     → jump to start of the current line
            # \033[K → erase to end of line  (removes the You: prompt)
            sys.stdout.write(f"\r\033[K{FRIEND_LABEL}{text}\n{PROMPT}")
            sys.stdout.flush()


# ── Send thread ─────────────────────────────────────────────────────────────
def send_messages(sock: socket.socket) -> None:
    """
    Daemon thread — reads from stdin and sends each line to the peer.

    Uses sys.stdout.write + sys.stdin.readline instead of input() so that
    the receive thread can cleanly overwrite the You: prompt (via print_lock)
    while this thread is blocked waiting for the user to press Enter.

    On /quit the QUIT_SIGNAL sentinel is delivered to the peer first so it
    can display a friendly 'Friend has left' message rather than an error.
    """
    while not stop_event.is_set():
        with print_lock:
            sys.stdout.write(PROMPT)
            sys.stdout.flush()

        try:
            line = sys.stdin.readline()
        except (EOFError, OSError):
            stop_event.set()
            return

        if not line:            # EOF  (Ctrl-D / Ctrl-Z)
            stop_event.set()
            return

        message = line.rstrip("\n")

        if stop_event.is_set():
            return

        if message.lower() in ("/quit", "/exit"):
            # Notify the peer before closing so it exits gracefully too
            try:
                sock.sendall(QUIT_SIGNAL.encode("utf-8"))
            except OSError:
                pass
            with print_lock:
                sys.stdout.write(f"{_info('You have left the chat')}\n")
                sys.stdout.flush()
            stop_event.set()
            return

        if not message:         # skip blank lines
            continue

        try:
            sock.sendall(message.encode("utf-8"))
        except OSError:
            if not stop_event.is_set():
                with print_lock:
                    sys.stdout.write(f"\n{_info('Send failed — connection closed')}\n")
                    sys.stdout.flush()
            stop_event.set()
            return


# ── Entry point ─────────────────────────────────────────────────────────────
def main() -> None:
    border = f"{CYAN}{'=' * 50}{RESET}"
    print(border)
    print(f"{BOLD}  Terminal Talk — CLIENT{RESET}")
    print(border)
    print(f"  Type  {YELLOW}/quit{RESET}  to disconnect.")
    print(border)

    host = input("  Enter server IP address (e.g. 192.168.1.10): ").strip()
    if not host:
        print(_info("Error: no IP address entered"))
        sys.exit(1)

    print(f"\n{_info(f'Connecting to {host}:{PORT} …')}")

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(10)     # fail fast if host is unreachable

    try:
        sock.connect((host, PORT))
    except socket.timeout:
        print(_info(f"Connection timed out — is server.py running at {host}:{PORT}?"))
        sys.exit(1)
    except ConnectionRefusedError:
        print(_info(f"Connection refused — is server.py running on {host}?"))
        sys.exit(1)
    except OSError as exc:
        print(_info(f"Error: {exc}"))
        sys.exit(1)

    sock.settimeout(None)   # switch to blocking mode for chat
    print(_info(f"Connected to server at {host}:{PORT}") + "\n")

    # Both threads are daemon=True: automatically killed when main exits.
    recv_thread = threading.Thread(
        target=receive_messages,
        args=(sock,),
        daemon=True,
        name="recv",
    )
    send_thread = threading.Thread(
        target=send_messages,
        args=(sock,),
        daemon=True,
        name="send",
    )

    recv_thread.start()
    send_thread.start()

    # Main thread waits here until either thread signals done.
    try:
        stop_event.wait()
    except KeyboardInterrupt:
        print(f"\n{_info('Client shutting down')}")
        stop_event.set()
    finally:
        sock.close()
        print(_info("Session ended"))


if __name__ == "__main__":
    main()

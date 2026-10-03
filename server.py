import argparse
import random
import socket
import sys
import threading


def udp_loop(sock, loss=0.0, reorder=0.0):
    """Run the UDP echo loop on an already-bound socket."""
    pending = None  # holds one datagram to deliver out of order
    while True:
        try:
            data, addr = sock.recvfrom(1400)
        except OSError:
            break  # socket closed (teardown)
        if random.random() < loss:      # silently drop (simulated loss)
            continue
        if reorder > 0 and pending is not None and random.random() < reorder:
            sock.sendto(data, addr)      # newer one goes out first
            sock.sendto(pending, addr)   # then the held older one
            pending = None
            continue
        if reorder > 0 and pending is None and random.random() < reorder:
            pending = data              # hold this one, send newer first
            continue
        sock.sendto(data, addr)


def udp_server(host, port, loss=0.0, reorder=0.0):
    """UDP echo server. Optionally drops and/or inverts consecutive replies."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((host, port))
    print(f"UDP echo on {host}:{port}  (loss={loss}, reorder={reorder})", flush=True)
    udp_loop(sock, loss, reorder)


def tcp_handle(conn):
    try:
        while True:
            data = conn.recv(1400)
            if not data:
                break
            conn.sendall(data)          # TCP guarantees delivery + order
    except OSError:
        pass
    finally:
        conn.close()


def tcp_serv(sock):
    """Accept loop for an already-bound TCP socket: one handler thread per client."""
    while True:
        try:
            conn, _ = sock.accept()
        except OSError:
            break  # socket closed (teardown)
        threading.Thread(target=tcp_handle, args=(conn,), daemon=True).start()


def tcp_server(host, port):
    """Threaded TCP echo server, for comparison with UDP."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((host, port))
    sock.listen()
    print(f"TCP echo on {host}:{port}", flush=True)
    tcp_serv(sock)


def main(argv=None):
    parser = argparse.ArgumentParser(description="echo servers for latency testing")
    parser.add_argument("proto", choices=["udp", "tcp"], help="which server to run")
    parser.add_argument("port", type=int, help="port to listen on")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--loss", type=float, default=0.0,
                        help="UDP: probability of dropping a datagram (0.0-1.0)")
    parser.add_argument("--reorder", type=float, default=0.0,
                        help="UDP: probability of delivering consecutive replies out of order")
    args = parser.parse_args(argv)

    if args.proto == "udp":
        udp_server(args.host, args.port, args.loss, args.reorder)
    else:
        tcp_server(args.host, args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
import argparse
import socket
import statistics
import struct
import sys
import time

POLL = 0.02          # UDP receive poll interval (seconds)
MAX_DATAGRAM = 1400  # we stay under the IPv4 datagram limit

def build_packet(seq, size):
    """A probe packet: 4-byte sequence number + filler bytes."""
    if size < 4:
        size = 4
    return struct.pack("!I", seq) + b"\x41" * (size - 4)


def udp_ping(host, port, count=100, size=60, interval=0.0, timeout=1.0,
             settle=0.5, sequential=True):
    """
    Fire `count` UDP datagrams at the echo server and measure round trips.
    sequential=True: send one, wait for its echo, then the next (fair vs TCP).
    sequential=False: burst everything, then collect (shows loss/reorder best).
    Returns a report dict.
    """
    if sequential:
        return udp_ping_seq(host, port, count, size, timeout)
    return udp_ping_burst(host, port, count, size, interval, settle)


def udp_ping_seq(host, port, count, size, timeout):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    replies = {}
    arrival_order = []
    for i in range(count):
        start = time.perf_counter()
        sock.sendto(build_packet(i, size), (host, port))
        try:
            while True:
                data, _ = sock.recvfrom(MAX_DATAGRAM)
                if len(data) >= 4:
                    seq = struct.unpack("!I", data[:4])[0]
                    if seq == i:                 # the echo for this probe
                        rtt = (time.perf_counter() - start) * 1000
                        replies[seq] = round(rtt, 3)
                        arrival_order.append(seq)
                        break
        except socket.timeout:
            pass                                  # lost datagram
    sock.close()
    return build_report(count, replies, arrival_order)


def udp_ping_burst(host, port, count, size, interval, settle):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(POLL)

    sent = {}
    for i in range(count):
        sent[i] = time.perf_counter()
        sock.sendto(build_packet(i, size), (host, port))
        if interval > 0:
            time.sleep(interval)

    # collect replies until all are in or the wire goes quiet
    replies = {}                          # seq -> rtt in ms (arrival order)
    arrival_order = []
    last_activity = time.perf_counter()
    while time.perf_counter() - last_activity < settle:
        try:
            data, _ = sock.recvfrom(MAX_DATAGRAM)
            if len(data) >= 4:
                seq = struct.unpack("!I", data[:4])[0]
                if seq in sent and seq not in replies:
                    rtt = (time.perf_counter() - sent[seq]) * 1000
                    replies[seq] = round(rtt, 3)
                    arrival_order.append(seq)
                    last_activity = time.perf_counter()
        except socket.timeout:
            time.sleep(POLL)
    sock.close()

    return build_report(count, replies, arrival_order)


def tcp_ping(host, port, count=100, size=60, timeout=2.0):
    """Echo pings over a single TCP connection. Ordered, reliable by design."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect((host, port))
    except OSError as e:
        return {"error": str(e)}
    packet = None
    replies = {}
    arrival_order = []
    for i in range(count):
        packet = build_packet(i, size)
        start = time.perf_counter()
        sock.sendall(packet)
        got = b""
        while len(got) < len(packet):   # TCP is a stream: echo may be split
            try:
                chunk = sock.recv(len(packet) - len(got))
            except socket.timeout:
                break
            if not chunk:
                break
            got += chunk
        rtt = (time.perf_counter() - start) * 1000
        if len(got) >= 4:
            seq = struct.unpack("!I", got[:4])[0]
            replies[seq] = round(rtt, 3)
            arrival_order.append(seq)
    sock.close()
    return build_report(count, replies, arrival_order)


def build_report(sent_count, replies, arrival_order):
    rtts = [replies[seq] for seq in arrival_order]
    reordered = 0
    max_seen = -1
    for seq in arrival_order:
        if seq < max_seen:
            reordered += 1
        max_seen = max(max_seen, seq)

    loss = sent_count - len(replies)
    return {
        "sent": sent_count,
        "received": len(replies),
        "lost": loss,
        "loss_pct": round(100.0 * loss / sent_count, 2),
        "min_ms": round(min(rtts), 3) if rtts else None,
        "avg_ms": round(statistics.mean(rtts), 3) if rtts else None,
        "max_ms": round(max(rtts), 3) if rtts else None,
        "median_ms": round(statistics.median(rtts), 3) if rtts else None,
        "jitter_ms": round(mean_abs_diff(rtts), 3) if len(rtts) > 1 else 0.0,
        "reordered": reordered,
        "rtts": rtts,
    }


def mean_abs_diff(values):
    return sum(abs(b - a) for a, b in zip(values, values[1:])) / max(1, len(values) - 1)


def print_histogram(report, buckets=10):
    rtts = report["rtts"]
    if not rtts:
        print("  (no samples to histogram)")
        return
    lo, hi = min(rtts), max(rtts)
    if hi == lo:
        hi = lo + 0.001
    width = (hi - lo) / buckets
    counts = [0] * buckets
    for r in rtts:
        idx = int((r - lo) / width)
        if idx >= buckets:
            idx = buckets - 1
        counts[idx] += 1
    top = max(counts) or 1
    labels = [lo + width * i for i in range(buckets)]
    for i, c in enumerate(counts):
        bar = "#" * round(30 * c / top)
        print(f"  {labels[i]:8.2f} | {bar} {c}")


def print_report(title, report):
    print(f"\n== {title} ==")
    print(f"  sent={report['sent']} received={report['received']} "
          f"lost={report['lost']} loss={report['loss_pct']}% reordered={report['reordered']}")
    print(f"  min={report['min_ms']:>7} ms  avg={report['avg_ms']:>7} ms  "
          f"max={report['max_ms']:>7} ms  median={report['median_ms']:>7} ms  jitter={report['jitter_ms']:.3f} ms")
    print_histogram(report)


def print_compare(udp_report, tcp_report):
    hdr = f"  {'proto':<5} {'sent':>5} {'recv':>5} {'loss%':>6} {'min':>7} {'avg':>7} {'max':>7} {'reorder':>8}"
    print("\n== UDP vs TCP ==")
    print(hdr)
    print("  " + "-" * (len(hdr) - 2))
    row = lambda name, r: (
        f"  {name:<5} {r['sent']:>5} {r['received']:>5} {r['loss_pct']:>6} "
        f"{format(r['min_ms']):>7} {format(r['avg_ms']):>7} {format(r['max_ms']):>7} {r['reordered']:>8}"
    )
    print(row("udp", udp_report))
    print(row("tcp", tcp_report))


def format(v):
    return "  -  " if v is None else f"{v:>7.3f}".rstrip("0").rstrip(".")


def main(argv=None):
    parser = argparse.ArgumentParser(description="latency analyzer for UDP vs TCP")
    parser.add_argument("mode", choices=["udp", "tcp", "compare"],
                        help="udp: ping UDP server | tcp: ping TCP server | compare: both")
    parser.add_argument("port", type=int, help="server port")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--count", type=int, default=100, help="probes to send")
    parser.add_argument("--size", type=int, default=60, help="payload bytes per probe")
    parser.add_argument("--interval", type=float, default=0.0,
                        help="UDP: seconds between sends (0 = as fast as possible)")
    parser.add_argument("--settle", type=float, default=0.5,
                        help="UDP: seconds of silence before giving up")
    parser.add_argument("--burst", action="store_true",
                        help="UDP: fire all probes, then collect (can hide true per-probe RTT)")
    parser.add_argument("--timeout", type=float, default=1.0,
                        help="seconds to wait for a single reply (sequential mode)")
    parser.add_argument("--tcp-port", type=int, default=9001,
                        help="compare: TCP server port")
    args = parser.parse_args(argv)

    if args.mode == "udp":
        rep = udp_ping(args.host, args.port, args.count, args.size, args.interval,
                       timeout=args.timeout, settle=args.settle, sequential=not args.burst)
        print_report("UDP echo", rep)
    elif args.mode == "tcp":
        rep = tcp_ping(args.host, args.port, args.count, args.size)
        print_report("TCP echo", rep)
    else:
        udp = udp_ping(args.host, args.port, args.count, args.size, args.interval,
                       timeout=args.timeout, settle=args.settle)
        tcp = tcp_ping(args.host, args.tcp_port, args.count, args.size)
        print_compare(udp, tcp)
    return 0


if __name__ == "__main__":
    sys.exit(main())
import socket
import threading
import unittest

from server import udp_loop, tcp_serv
from analyzer import udp_ping, tcp_ping, build_report, mean_abs_diff


def start_udp(loss=0.0, reorder=0.0):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    threading.Thread(target=udp_loop, args=(s, loss, reorder), daemon=True).start()
    return s, port


def start_tcp():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", 0))
    s.listen()
    port = s.getsockname()[1]
    threading.Thread(target=tcp_serv, args=(s,), daemon=True).start()
    return s, port


class TestUDP(unittest.TestCase):
    def test_sequential_no_loss(self):
        sock, port = start_udp()
        try:
            rep = udp_ping("127.0.0.1", port, count=30, timeout=2)
            self.assertEqual(rep["lost"], 0)
            self.assertEqual(rep["received"], 30)
            self.assertEqual(rep["reordered"], 0)
            self.assertGreater(rep["avg_ms"], 0)
        finally:
            sock.close()

    def test_loss_detected(self):
        sock, port = start_udp(loss=0.5)
        try:
            rep = udp_ping("127.0.0.1", port, count=100, sequential=False, settle=0.5)
            self.assertGreater(rep["lost"], 0, "should observe some loss at 50%")
            self.assertLess(rep["received"], 100)
            self.assertGreaterEqual(rep["loss_pct"], 5)
        finally:
            sock.close()

    def test_reorder_detected(self):
        sock, port = start_udp(reorder=1.0)
        try:
            rep = udp_ping("127.0.0.1", port, count=60, sequential=False, settle=0.5)
            self.assertGreater(rep["reordered"], 0, "always-swap server must reorder")
        finally:
            sock.close()


class TestTCP(unittest.TestCase):
    def test_echo_ordered(self):
        sock, port = start_tcp()
        try:
            rep = tcp_ping("127.0.0.1", port, count=30, timeout=2)
            self.assertEqual(rep["received"], 30)
            self.assertEqual(rep["lost"], 0)
            self.assertEqual(rep["reordered"], 0)
        finally:
            sock.close()


class TestStats(unittest.TestCase):
    def test_report_fields(self):
        replies = {0: 1.0, 1: 2.5, 2: 3.0}
        rep = build_report(3, replies, [0, 1, 2])
        self.assertEqual(rep["min_ms"], 1.0)
        self.assertEqual(rep["max_ms"], 3.0)
        self.assertEqual(rep["median_ms"], 2.5)
        self.assertGreaterEqual(rep["jitter_ms"], 0)

    def test_jitter_positive_for_variance(self):
        values = [1.0, 2.0, 4.0]
        self.assertAlmostEqual(mean_abs_diff(values), 1.5)

    def test_loss_pct(self):
        replies = {1: 1.0}
        rep = build_report(4, replies, [1])
        self.assertEqual(rep["loss_pct"], 75.0)


if __name__ == "__main__":
    unittest.main()
# Observations — Latency Analyzer

Every entry below is a real observation from running the actual tool.

---

## 1. My first attempt measured UDP at ~4.9ms vs TCP at ~0.04ms. That was wrong.

The first comparison run sent all 300 UDP probes in one burst, recording each
probe's send time, and *then* started collecting replies. Probe 0's "round
trip" therefore included the time it took to fire the other 299 datagrams plus
the poll delay. The UDP average looked 100x slower than TCP — a lie caused by
my measuring method, not by UDP.

Fix: sequential mode sends one probe, waits for its echo, records the round
trip, then sends the next. After the fix both protocols measured around
0.04-0.06 ms on loopback. Lesson: **you measure what your instrumentation
does, not necessarily what the network does.**

## 2. On loopback, TCP can beat UDP.

After the fix: UDP avg 0.060 ms, TCP avg 0.044 ms. On a loopback interface
there is no congestion, no loss, and no distance, so the textbook "UDP is
faster" advantage disappears. TCP's connected stream lost < 0.24 ms here.
The classic UDP speedup shows up on real networks with packet loss and long
paths, not on localhost. Good thing to verify rather than assume.

## 3. A 25% simulated loss showed up as 27% measured loss.

Ran 200 probes into a server dropping 25% of datagrams: 146 received, 54 lost.
Close to expected. Crucially, the client *kept sending all 200 before noticing
anything* — UDP has no retry, no resend, nothing. Every drop just vanishes.

## 4. TCP returned all 300, in order, zero loss, zero reordering.

The same route, the same echo server — but over TCP every probe came back
exactly once, in sequence. The transport did the reliability work invisibly.
That's the whole difference in one row of a table.

## 5. My first reorder simulator didn't reorder. I found my own bug.

The server "always swapped" by holding the older datagram and sending it only
when the next one arrived — which means it always sent 0, then 1, then 2...
perfectly in order. The analyzer correctly reported `reordered=0`, proving the
detector works. Fixed the server to sometimes ship the new datagram *before*
the held one. Isolated: always-swap then measured 100 of 200 reordered.

## 6. Loopback genuinely never reorders or drops on its own.

Real networks occasionally deliver UDP datagrams out of order or not at all.
Loopback does not, which is why loss and reorder had to be *simulated* in the
server. That simulation is honest: it stands in for network hardware this
machine doesn't have, and it's clearly labelled as a probability-based drop.

## 7. UDP server code is thinner than TCP server code.

The UDP server is a single `recvfrom` loop — no accept, no threads, no shared
state. Structure it: the TCP server needs an accept loop plus one handler
thread per client. That structural difference is why "10,000 UDP clients"
server designs don't need 10,000 threads.

## 8. TCP echoes can arrive split.

`recv()` on a stream returns whatever's available, not necessarily one full
echo. The TCP client loops `recv` until it has `len(packet)` bytes. With 60
byte packets on loopback it usually came whole, but the code must handle the
split case — that's the framing problem in miniature.
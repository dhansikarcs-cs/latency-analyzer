# Latency Analyzer — UDP vs TCP, measured, not assumed

A UDP echo server plus a measurement client that fires probes, tracks each
round trip, and reports loss, latency stats, jitter, reordering — then runs
the identical test over TCP so the two transports can be compared honestly.

## Why I Built It

Earlier projects used TCP everywhere, and touched UDP exactly once (the raw
DNS query). UDP is the other half of the transport layer and behaves
completely differently: no handshake, no delivery guarantee, no ordering. You
read claims about this in every textbook; this tool lets you *measure* them on
your own machine.

## How It Works

1. Server echoes probes back. Two flavours:
   - **UDP** (`server.py udp`) — a single `recvfrom` loop, no threads. Can
     simulate a lossy network (`--loss`) or reordering (`--reorder`).
   - **TCP** (`server.py tcp`) — threaded echo server over a connected stream.
2. Client (`analyzer.py`) sends a probe (4-byte sequence number + payload),
   measures the round trip, and knows which sequence numbers came back.
   - Sequential mode: one send, one await, one measurement (fair vs TCP).
   - Burst mode: fire everything, then collect (shows loss / reorder best).
3. Report: sent/received/lost/loss%, min/avg/max/median RTT, jitter (mean
   absolute difference of consecutive RTTs), reordering count, and an ASCII
   latency histogram.

## Features

- 300-probe comparison on loopback in under a second
- Loss detection: inferred from sequence numbers that never come back
- Reorder detection: a sequence number smaller than one already seen
- Fair measurement: sequential await per probe (burst mode still available)
- TCP stream handling: `recv` loops until a full echo is reassembled
- Compare mode prints the UDP vs TCP story side by side

## Tech Stack

- Python 3.11 stdlib only (`socket`, `struct`, `statistics`, `argparse`)
- `unittest` for tests

## Installation

No packages needed. Python 3.8+.

## Usage

```powershell
# terminal 1: start the servers
python server.py udp 9000
python server.py tcp 9001      # second terminal

# terminal 2 (any of these)
python analyzer.py udp 9000
python analyzer.py udp 9000 --burst          # fire-and-forget mode
python analyzer.py tcp 9001
python analyzer.py compare 9000 --tcp-port 9001

# simulate a lossy network
python server.py udp 9010 --loss 0.25
python analyzer.py udp 9010 --burst

# simulate reordering
python server.py udp 9011 --reorder 1.0
python analyzer.py udp 9011 --burst
```

## Example

```
== UDP vs TCP ==
  proto  sent  recv  loss%     min     avg     max  reorder
  ---------------------------------------------------------
  udp     300   300    0.0   0.041   0.060   0.679        0
  tcp     300   300    0.0   0.031   0.044   0.238        0
```

## Project Structure

```
latency-analyzer/
├── server.py               # UDP echo (loss/reorder sim) + TCP echo server
├── analyzer.py             # probe client, stats, histogram, UDP vs TCP compare
├── tests/
│   └── test_latency.py     # 7 tests (loss, reorder, stats, both transports)
├── docs/
│   └── OBSERVATIONS.md     # what was observed running the real system
├── .gitignore
├── LICENSE
└── README.md
```

## Testing

```powershell
python -m unittest discover -s tests -v
```

Latest run: **7 tests, 7 passed.** Tests spin up real echo servers on random
loopback ports and verify the analyzer's loss, reorder, ordering, and stat
computation against actual kernel behaviour.

## Results / Observations

| What was tried | What happened |
|---|---|
| Burst measurement | UDP looked 100x slower than TCP — instrumentation bug, not network |
| Sequential measurement (fixed) | UDP 0.060 ms avg, TCP 0.044 ms avg — basically tied on loopback |
| 300 probes over TCP | All 300 returned, in order, zero loss |
| 25% simulated UDP loss | 27% measured loss — client kept sending, never retried |
| Simulated reorder | Analyzer flagged 100/200 reordered |
| Loopback alone | Never drops or reorders — had to simulate those |

Full detail: [docs/OBSERVATIONS.md](docs/OBSERVATIONS.md).

## Limitations

- **Loopback only** — no real network loss, latency, or reordering; those are
  simulated in the server.
- **No ICMP** — this measures echo-protocol RTT, not a ping.
- **Single client** — no concurrent measurement or load testing yet.
- **UDP echo is request-reply** — real UDP workloads (streaming, gaming) have
  different patterns.
- **Reading the first echo only** — duplicates are treated as loss.

## Future Work

- Measure a real remote host (shut the loopback door once — open it with care)
- RFC 2544-style throughput testing
- Plot latency over time with a real chart
- Add a TCP-fastlane comparison (Nagle on/off)
- Transfer a large file over UDP vs TCP and compare completion time + integrity

## License

MIT — see [LICENSE](LICENSE).
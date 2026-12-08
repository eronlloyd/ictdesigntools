"""Benchmark optical.otdr against the performance objectives of issue #153.

Until the library's SR-4731 table (data/sor.toml) is merged, it reads the made-up toy format
from tests/otdr_toy.py, which has the same kinds of structure, so the numbers measure the
engine. With ``--files DIR`` it reads every ``.sor`` there with the library's table instead.

    uv run python scripts/bench_otdr.py [--files DIR] [--batch 10000] [--processes 4]

It prints the median and 99th percentile parse time for a typical (64k-sample) and a large
(256k-sample) file, the time to read only the events, a batch run, and peak memory against
4 × file size + 1 MiB.
"""

import argparse
import statistics
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ictdesigntools.optical import otdr  # noqa: E402 (after the path is set)
from tests.otdr_toy import TOY_TABLE, Toy, build  # noqa: E402 (after the path is set)


def timed(data, runs: int, **kwargs) -> tuple[float, float]:
    times = []
    for _ in range(runs):
        start = time.perf_counter()
        otdr.read(data, **kwargs)
        times.append((time.perf_counter() - start) * 1000)
    times.sort()
    return statistics.median(times), times[min(len(times) - 1, int(len(times) * 0.99))]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--files", type=Path, help="a folder of .sor files to read instead")
    parser.add_argument("--batch", type=int, default=1000, help="files in the batch run")
    parser.add_argument("--processes", type=int, default=1, help="worker processes for it")
    parser.add_argument("--runs", type=int, default=200, help="runs per timing")
    args = parser.parse_args()

    if args.files:
        files = sorted(args.files.glob("*.sor"))
        kwargs: dict = {}
        cases = [(f.name, f.read_bytes()) for f in files]
    else:
        kwargs = {"layout": otdr.Layout.from_toml(TOY_TABLE)}
        events = list(Toy().events) * 10
        cases = [
            (
                "typical, 64k samples",
                build(Toy(samples=[i % 60000 for i in range(65536)], events=events)),
            ),  # fmt: skip
            (
                "large, 256k samples",
                build(Toy(samples=[i % 60000 for i in range(262144)], events=events)),
            ),  # fmt: skip
        ]

    print(f"{'file':<28} {'median ms':>10} {'p99 ms':>8} {'events ms':>10} {'peak/limit':>11}")
    for name, data in cases:
        median, p99 = timed(data, args.runs, **kwargs)
        events, _ = timed(data, args.runs, samples=False, **kwargs)
        tracemalloc.start()
        otdr.read(data, **kwargs)
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        limit = 4 * len(data) + 2**20
        print(f"{name[:28]:<28} {median:>10.2f} {p99:>8.2f} {events:>10.2f} "
              f"{peak / limit:>10.0%}")  # fmt: skip

    data = cases[0][1]
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for i in range(args.batch):
            path = Path(tmp) / f"{i}.sor"
            path.write_bytes(data)
            paths.append(path)
        start = time.perf_counter()
        n = sum(1 for _ in otdr.read_many(paths, processes=args.processes, **kwargs))
        seconds = time.perf_counter() - start
    print(f"batch: {n} files in {seconds:.1f} s with {args.processes} process(es); "
          f"10,000 would take {seconds / n * 10_000:.0f} s")  # fmt: skip


if __name__ == "__main__":
    main()

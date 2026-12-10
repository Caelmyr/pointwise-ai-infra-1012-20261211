from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from time import perf_counter
import tracemalloc

from .overhead.service import run
from .ledger.service import Ledger
from .sweeps.contracts import Sweep


def load_sample(root, ledger):
    import json
    from .timing.service import read_jsonl

    registry = Path(root) / "observer-beds.json"
    ledger.install(json.loads(registry.read_text()))
    ledger.append(read_jsonl(Path(root) / "observer-crossover.jsonl"))
    return ledger


def laboratory(rows, seed):
    rng = Random(seed)
    for index in range(rows):
        first = index % 2 == 0
        yield {
            "host": "shed" if index % 7 else "vault",
            "experiment": "lab",
            "pair": f"input-{index//2}",
            "shape": "short" if index % 3 else "longer",
            "phase": 1 if first else 2,
            "observer": "revised",
            "enabled": first,
            "start": index,
            "arrived": index + 1,
            "laps": [rng.randrange(1, 200) for _ in range(3)],
            "omitted": 1,
        }


def bench(root, rows):
    with TemporaryDirectory() as tmp:
        ledger = load_sample(root, Ledger(Path(tmp) / "watch.json"))
        ledger.append(laboratory(rows, 109))
        sweep = Sweep("lab", "revised", rows + 2)
        elapsed = []
        tracemalloc.start()
        try:
            for _ in range(5):
                begin = perf_counter()
                output = run(ledger, sweep)
                elapsed.append(perf_counter() - begin)
            _, maximum = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
    return {
        "runs": rows,
        "observed": sum(row["measured_laps"] for row in output["observed"]),
        "runs_per_second": rows * len(elapsed) / sum(elapsed),
        "p95_ms": max(elapsed) * 1000,
        "peak_bytes": maximum,
    }


def replay(root, rounds, seed):
    rng = Random(seed)
    checked = 0
    with TemporaryDirectory() as tmp:
        ledger = load_sample(root, Ledger(Path(tmp) / "watch.json"))
        for index in range(rounds):
            rows = list(laboratory(rng.randrange(4, 50), rng.randrange(2**32)))
            key = f"lab-{index}"
            for sample in rows:
                sample["experiment"] = key
            sweep = Sweep(key, "revised", 100)
            ledger.append(rows)
            expected = run(ledger, sweep)
            rng.shuffle(rows)
            split = rng.randrange(1, len(rows))
            ledger.append(rows[:split])
            ledger.append(rows[split:])
            if run(ledger, sweep) != expected:
                raise ValueError(
                    f"replay changed timing report on seed {seed} round {index}"
                )
            checked += len(rows)
    return {"checks": rounds, "seed": seed, "run_replays": checked}

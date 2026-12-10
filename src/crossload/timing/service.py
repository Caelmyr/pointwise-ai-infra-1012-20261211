from collections import Counter
import csv
import json
from pathlib import Path
from .contracts import Timing


class Collision(ValueError):
    """The same experimental run was reported with two payloads."""


def recorded(raw, inventory):
    capture = Timing.read(raw)
    inventory.installable(capture.key.host, capture.observer)
    return capture


def earliest(first, second):
    if first.key != second.key:
        raise ValueError("cannot combine different run identities")
    if first.raw_signature() != second.raw_signature():
        raise Collision(f"conflicting timing at {first.key.database_key()}")
    return first if first.arrived <= second.arrived else second


def read_jsonl(file_path):
    file_path = Path(file_path)
    with file_path.open(encoding="utf8") as reader:
        for number, line in enumerate(reader, 1):
            if not line.strip():
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{file_path.name} line {number}: {exc.msg}") from exc
            yield message


def line_inventory(receipts):
    sizes = Counter()
    by_phase = Counter()
    for row in receipts:
        sizes[row.key.host] += len(row.observed())
        by_phase[(row.key.host, row.key.phase)] += 1
    return [
        {
            "host": host,
            "measured_laps": sizes[host],
            "phase_1": by_phase[host, 1],
            "phase_2": by_phase[host, 2],
        }
        for host in sorted(sizes)
    ]


def format_trace(receipts, writer):
    sink = csv.writer(writer, lineterminator="\n")
    sink.writerow(
        (
            "host",
            "experiment",
            "input_shape",
            "pair",
            "phase",
            "observer",
            "enabled",
            "start",
            "arrival",
            "observed",
        )
    )
    for item in sorted(receipts, key=lambda item: (item.key, item.arrived)):
        source = item.key
        sink.writerow(
            (
                source.host,
                source.experiment,
                source.shape,
                source.pair,
                source.phase,
                item.observer,
                int(item.enabled),
                item.start,
                item.arrived,
                len(item.observed()),
            )
        )


def fold_batch(payloads, inventory):
    combined = {}
    for payload in payloads:
        timing = recorded(payload, inventory)
        if timing.key in combined:
            timing = earliest(combined[timing.key], timing)
        combined[timing.key] = timing
    return combined


def latency_extent(sample):
    laps = sample.observed()
    if not laps:
        return {"status": "no-measured-laps", "min": None, "max": None, "total": 0}
    return {
        "status": "measured",
        "min": min(laps),
        "max": max(laps),
        "total": sum(laps),
    }


def capture_digest(receipts):
    import hashlib

    hasher = hashlib.sha256()
    for timing in sorted(receipts, key=lambda row: row.key):
        serialized = json.dumps(timing.record(), sort_keys=True, separators=(",", ":"))
        hasher.update(serialized.encode())
        hasher.update(b"\n")
    return hasher.hexdigest()


def by_transport(receipts):
    delays = {}
    for timing in receipts:
        key = timing.key.host, timing.observer
        transit = timing.arrived - timing.start
        minimum, maximum, count = delays.get(key, (transit, transit, 0))
        delays[key] = min(minimum, transit), max(maximum, transit), count + 1
    return [
        {
            "host": host,
            "observer": observer,
            "min_delay": minimum,
            "max_delay": maximum,
            "received_runs": count,
        }
        for (host, observer), (minimum, maximum, count) in sorted(delays.items())
    ]

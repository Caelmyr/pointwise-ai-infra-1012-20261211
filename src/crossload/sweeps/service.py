from collections import Counter, defaultdict
from dataclasses import dataclass
from ..timing.service import earliest
from .contracts import Trial


@dataclass(frozen=True)
class SweepSelection:
    hosts: tuple
    timings: tuple
    excluded: dict
    trials: tuple
    incomplete: tuple


def evaluate(inventory, messages, sweep):
    hosts = sweep.hosts or tuple(
        sorted(
            host
            for host, bed in inventory.beds.items()
            if sweep.observer in bed.observers
        )
    )
    if not hosts:
        raise ValueError("selected observer does not have a participating host")
    for host in hosts:
        inventory.installable(host, sweep.observer)
    reasons = Counter()
    matches = {}
    for row in messages:
        if not sweep.accepts(row):
            reasons[exclusion(row, sweep)] += 1
            continue
        if row.key in matches:
            row = earliest(row, matches[row.key])
        matches[row.key] = row
    recovered, incomplete = pairs(matches)
    return SweepSelection(
        hosts,
        tuple(matches[key] for key in sorted(matches)),
        dict(reasons),
        recovered,
        incomplete,
    )


def exclusion(row, sweep):
    if row.key.experiment != sweep.experiment:
        return "experiment"
    if row.observer != sweep.observer:
        return "observer"
    if row.start < sweep.earliest or row.arrived >= sweep.cutoff:
        return "time"
    return "host"


def pairs(known):
    visited = set()
    accepted = []
    gaps = []
    for key in sorted(known):
        if key in visited:
            continue
        mate = key.opposite()
        visited.update((key, mate))
        if mate not in known:
            gaps.append((key.host, key.pair, key.shape, "one-phase"))
            continue
        try:
            entry = Trial(key.host, key.pair, key.shape, known[key], known[mate])
        except ValueError:
            gaps.append((key.host, key.pair, key.shape, "phase-order"))
            continue
        accepted.append(entry)
    return tuple(accepted), tuple(gaps)


def coverage(selection):
    results = defaultdict(Counter)
    for trial in selection.trials:
        results[trial.host][trial.direction] += 1
    for host, _, _, _ in selection.incomplete:
        results[host]["incomplete"] += 1
    return {
        host: {
            key: results[host][key]
            for key in ("off-on", "on-off", "same-mode", "incomplete")
        }
        for host in selection.hosts
    }


def shape_coverage(selection):
    groups = defaultdict(Counter)
    for trial in selection.trials:
        key = trial.host, trial.shape
        observed = bool(trial.first.observed()) and bool(trial.second.observed())
        groups[key][trial.direction] += 1
        if not observed:
            groups[key]["empty-phase"] += 1
    for host, _, shape, _ in selection.incomplete:
        groups[host, shape]["incomplete"] += 1
    items = []
    for (host, shape), counts in sorted(groups.items()):
        items.append(
            {
                "host": host,
                "shape": shape,
                "off_on": counts["off-on"],
                "on_off": counts["on-off"],
                "same_mode": counts["same-mode"],
                "empty_phase": counts["empty-phase"],
                "incomplete": counts["incomplete"],
            }
        )
    return items

from collections import defaultdict
from ..sweeps.service import coverage, evaluate, shape_coverage
from ..timing.service import by_transport, capture_digest, line_inventory
from ..verdict.service import judge_shift
from .contracts import Mode, Totals, exact


def compute(selection):
    modes = {host: Mode() for host in selection.hosts}
    for timing in selection.timings:
        group = timing.key.host
        modes[group] = modes[group].add(timing.enabled, Totals.laps(timing.observed()))
    return modes


def by_shape(selection):
    groups = defaultdict(Mode)
    for timing in selection.timings:
        group = timing.key.host, timing.key.shape
        groups[group] = groups[group].add(
            timing.enabled, Totals.laps(timing.observed())
        )
    return [
        {"host": host, "shape": shape, **mode.render()}
        for (host, shape), mode in sorted(groups.items())
    ]


def run(ledger, sweep):
    inventory, messages = ledger.experiment(sweep.experiment)
    selected = evaluate(inventory, messages, sweep)
    modes = compute(selected)
    verdict = judge_shift(selected, sweep.limit)
    report = {
        "sweep": sweep.document(),
        "registry": inventory.identity(),
        "verdict": verdict,
        "raw_modes": {host: cell.render() for host, cell in modes.items()},
        "shapes": by_shape(selected),
        "observed": line_inventory(selected.timings),
        "trial_coverage": coverage(selected),
        "unmatched": [
            dict(zip(("host", "pair", "shape", "reason"), row))
            for row in selected.incomplete
        ],
        "excluded": selected.excluded,
        "timing_digest": capture_digest(selected.timings),
        "transport": by_transport(selected.timings),
        "shape_coverage": shape_coverage(selected),
        "system": pooled(selected),
        "phase_gaps": gap_extent(selected),
    }
    # Record the judgment as the station's current shift evidence so the
    # deployment and claim chain can enforce it.  The report payload itself is
    # fully determined by the sweep selection.
    ledger.record_verdict(sweep.document(), verdict)
    return report


def rank_modes(modes, minimum):
    eligible = []
    for group, pair in modes.items():
        if pair.off.count < minimum or pair.on.count < minimum:
            continue
        eligible.append((group, pair.contrast(), min(pair.off.count, pair.on.count)))
    eligible.sort(key=lambda item: (-item[1], -item[2], item[0]))
    return [
        {"host": group, "raw_delta": exact(contrast), "support": support}
        for group, contrast, support in eligible
    ]


def compare_shapes(selection, first, second):
    modes = defaultdict(Mode)
    for row in selection.timings:
        if row.key.shape in (first, second):
            modes[row.key.host, row.key.shape] = modes[row.key.host, row.key.shape].add(
                row.enabled, Totals.laps(row.observed())
            )
    output = []
    for host in selection.hosts:
        a, b = modes[host, first], modes[host, second]
        contrasts = a.contrast(), b.contrast()
        difference = (
            contrasts[1] - contrasts[0]
            if all(value is not None for value in contrasts)
            else None
        )
        output.append(
            {
                "host": host,
                "first": first,
                "second": second,
                "delta_change": exact(difference),
            }
        )
    return output


def pooled(selection):
    summaries = compute(selection)
    system = Mode()
    populated = []
    for host, summary in summaries.items():
        system = system.add(False, summary.off).add(True, summary.on)
        if summary.off.count or summary.on.count:
            populated.append(host)
    return {
        "all_flows": system.render(),
        "hosts_sampled": populated,
        "hosts_missing": [host for host in selection.hosts if host not in populated],
    }


def gap_extent(selection):
    spans = defaultdict(list)
    for trial in selection.trials:
        interval = trial.second.start - trial.first.start
        spans[trial.host, trial.direction].append(interval)
    return [
        {
            "host": host,
            "direction": label,
            "observed": len(values),
            "min_phase_gap": min(values),
            "max_phase_gap": max(values),
        }
        for (host, label), values in sorted(spans.items())
    ]

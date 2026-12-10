"""Shift evidence verdict for observer crossover trials.

A valid crossover pairs the two phases of one run identity
(``host + experiment + pair + shape + observer``) with a legal start order and
usable measurements on both trips.  Within one host/shape the two switch orders
(off->on and on->off) each support an observer extra-time contrast; averaging the
two order supports with equal weight cancels the phase-common warmup drift
between the two trips.  Orders are weighted equally so an order cannot dominate
merely because it produced more receipts or laps.

The judgment is a pure function of the committed sweep selection, so receipt
order, packet splits and duplicate replays cannot change it.
"""

from collections import defaultdict
from fractions import Fraction

from ..overhead.contracts import exact

CONFIRMED_DISTURBANCE = "confirmed_disturbance"
WITHIN_LIMIT = "within_limit"
INSUFFICIENT_EVIDENCE = "insufficient_evidence"

#: The shift limit named by the station task: an overhead strictly above 3
#: clock units on any judgeable shape is a confirmed measurement disturbance.
DEFAULT_LIMIT = 3

#: The two legal switch orders, in the canonical report order.
ORDER_LABELS = ("off-on", "on-off")


def observed_mean(timing):
    """Exact mean of the laps left after the timing's declared warmup."""
    laps = timing.observed()
    if not laps:
        return None
    return Fraction(sum(laps), len(laps))


def crossover_contrast(trial):
    """On-minus-off mean contrast for one paired trial.

    Returns ``None`` when either switch position has no usable measurement
    (empty phase or a same-mode pair that never switches the observer).
    """
    off_mean = on_mean = None
    off_laps = on_laps = 0
    for phase in (trial.first, trial.second):
        mean = observed_mean(phase)
        if phase.enabled:
            on_mean = mean
            on_laps = len(phase.observed())
        else:
            off_mean = mean
            off_laps = len(phase.observed())
    if off_mean is None or on_mean is None:
        return None
    return {
        "off_mean": off_mean,
        "on_mean": on_mean,
        "delta": on_mean - off_mean,
        "off_laps": off_laps,
        "on_laps": on_laps,
    }


def _direction_support(values):
    """Equal-weight mean of one contrast per valid crossover in an order."""
    if not values:
        return None
    support = sum(values, Fraction(0)) / len(values)
    return {
        "trials": len(values),
        "overhead": exact(support),
        "contrasts": [exact(value) for value in values],
    }


def _fraction(cell):
    return Fraction(cell["num"], cell["den"]) if cell else None


def judge_shape(host, shape, trials, incomplete, limit):
    """Judge one host/shape from its valid crossovers and coverage gaps."""
    per_direction = defaultdict(list)
    crossovers = []
    notes = []

    for trial in trials:
        contrast = crossover_contrast(trial)
        entry = {
            "pair": trial.pair,
            "direction": trial.direction,
            "observer": trial.first.observer,
            "phase_order": [trial.first.key.phase, trial.second.key.phase],
        }
        if contrast is None:
            if not trial.first.observed() or not trial.second.observed():
                notes.append("empty_phase")
                entry["status"] = "empty_phase"
            else:
                notes.append("same_mode")
                entry["status"] = "same_mode"
            entry["delta"] = None
            crossovers.append(entry)
            continue

        entry.update(
            {
                "status": "paired",
                "off_mean": exact(contrast["off_mean"]),
                "on_mean": exact(contrast["on_mean"]),
                "delta": exact(contrast["delta"]),
                "off_measured_laps": contrast["off_laps"],
                "on_measured_laps": contrast["on_laps"],
            }
        )
        crossovers.append(entry)
        per_direction[trial.direction].append(contrast["delta"])

    for pair, reason in incomplete:
        notes.append(f"unpaired:{reason}")

    directions = {}
    supports = {}
    for label in ORDER_LABELS:
        values = per_direction.get(label, [])
        support = _direction_support(values)
        directions[label] = support
        if support is not None:
            supports[label] = sum(values, Fraction(0)) / len(values)

    missing = [label for label in ORDER_LABELS if label not in supports]
    if missing:
        # One order cannot cancel the shared phase warmup drift, and another
        # shape/generation must not be borrowed to fill the gap.
        status = INSUFFICIENT_EVIDENCE
        controlled = None
        notes.append("missing_order:" + "+".join(missing))
    else:
        # Equal weight per switch order: the crossover balance that removes
        # the phase-common drift without letting receipt counts set weights.
        controlled = (supports["off-on"] + supports["on-off"]) / 2
        status = (
            CONFIRMED_DISTURBANCE
            if controlled > limit
            else WITHIN_LIMIT
        )

    return {
        "host": host,
        "shape": shape,
        "status": status,
        "limit": exact(limit),
        "overhead": exact(controlled),
        "method": "equal_weight_mean_of_order_contrasts",
        "directions": directions,
        "crossovers": crossovers,
        "reasons": sorted(set(notes)),
    }


def judge_host(host, shape_documents):
    """Aggregate shapes for one machine: one confirming shape is enough."""
    judgeable = [
        doc
        for doc in shape_documents
        if doc["status"] in (CONFIRMED_DISTURBANCE, WITHIN_LIMIT)
    ]
    disturbed = [
        doc for doc in shape_documents if doc["status"] == CONFIRMED_DISTURBANCE
    ]
    gaps = [
        {
            "shape": doc["shape"],
            "reasons": doc["reasons"],
            "off_on": (doc["directions"]["off-on"] or {}).get("trials", 0),
            "on_off": (doc["directions"]["on-off"] or {}).get("trials", 0),
        }
        for doc in shape_documents
        if doc["status"] == INSUFFICIENT_EVIDENCE
    ]

    if disturbed:
        status = CONFIRMED_DISTURBANCE
        worst = max(disturbed, key=lambda doc: _fraction(doc["overhead"]))
        overhead = worst["overhead"]
    elif judgeable:
        status = WITHIN_LIMIT
        worst = max(judgeable, key=lambda doc: _fraction(doc["overhead"]))
        overhead = worst["overhead"]
    else:
        status = INSUFFICIENT_EVIDENCE
        overhead = None

    return {
        "host": host,
        "status": status,
        "overhead": overhead,
        "limit": shape_documents[0]["limit"] if shape_documents else exact(DEFAULT_LIMIT),
        "disturbed_shapes": [doc["shape"] for doc in disturbed],
        "judgeable_shapes": [doc["shape"] for doc in judgeable],
        "evidence_gaps": gaps,
        # Policy flags consumed by the deployment/claim chain.
        "revised_live_allowed": status == WITHIN_LIMIT,
        "revised_live_blocked": status == CONFIRMED_DISTURBANCE,
        "shapes": shape_documents,
    }


def judge_shift(selection, limit=DEFAULT_LIMIT):
    """Build the full shift evidence verdict for a :class:`SweepSelection`."""
    threshold = limit if isinstance(limit, Fraction) else Fraction(limit)

    buckets = defaultdict(lambda: {"trials": [], "incomplete": []})
    for trial in selection.trials:
        buckets[trial.host, trial.shape]["trials"].append(trial)
    for host, _pair, shape, reason in selection.incomplete:
        buckets[host, shape]["incomplete"].append((_pair, reason))

    documents_by_host = defaultdict(list)
    for (host, shape), bucket in sorted(buckets.items()):
        documents_by_host[host].append(
            judge_shape(
                host,
                shape,
                bucket["trials"],
                bucket["incomplete"],
                threshold,
            )
        )

    hosts = []
    for host in selection.hosts:
        documents = sorted(
            documents_by_host.get(host, []), key=lambda doc: doc["shape"]
        )
        hosts.append(judge_host(host, documents))

    return {
        "rule": "paired-crossover-balance-v1",
        "limit": exact(threshold),
        "hosts": hosts,
        "gate": {
            CONFIRMED_DISTURBANCE: [
                host["host"]
                for host in hosts
                if host["status"] == CONFIRMED_DISTURBANCE
            ],
            WITHIN_LIMIT: [
                host["host"]
                for host in hosts
                if host["status"] == WITHIN_LIMIT
            ],
            INSUFFICIENT_EVIDENCE: [
                host["host"]
                for host in hosts
                if host["status"] == INSUFFICIENT_EVIDENCE
            ],
        },
    }

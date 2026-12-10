"""Tests for the shift paired-crossover evidence verdict in ``report``."""

import json
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from crossload.ledger.service import Ledger
from crossload.overhead.service import run
from crossload.sweeps.contracts import Sweep
from crossload.timing.service import read_jsonl
from station_case import DATA, Station, registry


def ledger_with(directory, name, rows):
    ledger = Ledger(Path(directory) / name)
    ledger.install(registry())
    ledger.append(rows)
    return ledger


def verdict_of(rows, directory, sweep=None, name="verdict.json"):
    ledger = ledger_with(directory, name, rows)
    report = run(ledger, sweep or Sweep("b3", "revised", 50))
    return report["verdict"], report


def host_verdict(verdict, host):
    matches = [item for item in verdict["hosts"] if item["host"] == host]
    assert len(matches) == 1, verdict["hosts"]
    return matches[0]


def paired_row(host, pair, shape, phase, enabled, start, arrived, measured,
               experiment="b3", observer="revised", warmup=9000):
    """One timing with a discarded warmup lap plus measured lap(s)."""
    if isinstance(measured, int):
        measured = [measured]
    return {
        "host": host,
        "experiment": experiment,
        "pair": pair,
        "shape": shape,
        "phase": phase,
        "observer": observer,
        "enabled": enabled,
        "start": start,
        "arrived": arrived,
        "laps": [warmup, *measured],
        "omitted": 1,
    }


class TestShiftVerdict(Station):
    def test_observer_crossover_distinguishes_the_two_machines(self):
        self.ledger.append(self.messages)
        report = run(self.ledger, Sweep("b3", "revised", 50))
        verdict = report["verdict"]

        self.assertEqual(verdict["rule"], "paired-crossover-balance-v1")
        self.assertEqual(verdict["limit"], {"num": 3, "den": 1})
        self.assertEqual(
            verdict["gate"],
            {
                "confirmed_disturbance": ["vault"],
                "within_limit": ["shed"],
                "insufficient_evidence": [],
            },
        )

        vault = host_verdict(verdict, "vault")
        self.assertEqual(vault["status"], "confirmed_disturbance")
        self.assertTrue(vault["revised_live_blocked"])
        self.assertFalse(vault["revised_live_allowed"])
        self.assertEqual(vault["overhead"], {"num": 5, "den": 1})
        self.assertEqual(vault["disturbed_shapes"], ["decode"])

        shape = vault["shapes"][0]
        self.assertEqual(shape["status"], "confirmed_disturbance")
        self.assertEqual(shape["overhead"], {"num": 5, "den": 1})
        self.assertEqual(shape["reasons"], [])
        self.assertEqual(
            shape["directions"]["off-on"]["overhead"], {"num": 7, "den": 1}
        )
        self.assertEqual(
            shape["directions"]["on-off"]["overhead"], {"num": 3, "den": 1}
        )
        self.assertEqual(shape["directions"]["off-on"]["trials"], 1)
        self.assertEqual(shape["directions"]["on-off"]["trials"], 1)
        self.assertEqual(
            [item["pair"] for item in shape["crossovers"]], ["input-0", "input-1"]
        )

        shed = host_verdict(verdict, "shed")
        self.assertEqual(shed["status"], "within_limit")
        self.assertTrue(shed["revised_live_allowed"])
        self.assertEqual(shed["overhead"], {"num": 2, "den": 1})
        self.assertEqual(shed["disturbed_shapes"], [])

        # The raw summaries and the shared "enabled mean 16" observation survive.
        self.assertEqual(report["raw_modes"]["vault"]["enabled"]["mean"],
                         {"num": 16, "den": 1})
        self.assertEqual(report["raw_modes"]["shed"]["enabled"]["mean"],
                         {"num": 16, "den": 1})
        self.assertEqual(report["raw_modes"]["vault"]["raw_delta"],
                         {"num": 5, "den": 1})
        self.assertEqual(report["raw_modes"]["shed"]["raw_delta"],
                         {"num": 2, "den": 1})
        for key in (
            "sweep", "registry", "verdict", "raw_modes", "shapes", "observed",
            "trial_coverage", "unmatched", "excluded", "timing_digest",
            "transport", "shape_coverage", "system", "phase_gaps",
        ):
            self.assertIn(key, report)

    def test_low_overhead_shift_clears_both_machines(self):
        rows = list(read_jsonl(DATA / "low-overhead-crossover.jsonl"))
        self.ledger.append(rows)
        verdict = run(self.ledger, Sweep("b3", "revised", 50))["verdict"]
        for host in ("vault", "shed"):
            machine = host_verdict(verdict, host)
            self.assertEqual(machine["status"], "within_limit", host)
            self.assertEqual(machine["overhead"], {"num": 2, "den": 1}, host)
            shape = machine["shapes"][0]
            self.assertEqual(shape["directions"]["off-on"]["overhead"],
                             {"num": 4, "den": 1})
            self.assertEqual(shape["directions"]["on-off"]["overhead"],
                             {"num": 0, "den": 1})

    def test_verdict_is_stable_under_order_split_and_duplicate_receipts(self):
        self.ledger.append(self.messages)
        expected = run(self.ledger, Sweep("b3", "revised", 50))["verdict"]
        expected_text = json.dumps(expected, sort_keys=True)

        with TemporaryDirectory() as directory:
            reversed_rows = list(reversed(self.messages))
            reversed_verdict, _ = verdict_of(reversed_rows, directory,
                                             name="reversed.json")
            self.assertEqual(json.dumps(reversed_verdict, sort_keys=True),
                             expected_text)

            split = ledger_with(directory, "split.json", self.messages[:4])
            split.append(self.messages[4:])
            split_verdict = run(split, Sweep("b3", "revised", 50))["verdict"]
            self.assertEqual(json.dumps(split_verdict, sort_keys=True),
                             expected_text)

            duplicated = ledger_with(directory, "duplicated.json", self.messages)
            duplicated.append(deepcopy(self.messages))
            duplicated_verdict = run(
                duplicated, Sweep("b3", "revised", 50)
            )["verdict"]
            self.assertEqual(json.dumps(duplicated_verdict, sort_keys=True),
                             expected_text)

    def test_moved_onoff_pair_to_earlier_generation_is_insufficient(self):
        rows = [deepcopy(row) for row in self.messages]
        # messages[2:4] are vault pair input-1, the on-off order.
        for index in (2, 3):
            rows[index]["experiment"] = "b2"
        self.ledger.append(rows)

        b3 = run(self.ledger, Sweep("b3", "revised", 50))["verdict"]
        vault = host_verdict(b3, "vault")
        self.assertEqual(vault["status"], "insufficient_evidence")
        self.assertFalse(vault["revised_live_blocked"])
        self.assertEqual(vault["disturbed_shapes"], [])
        shape = vault["shapes"][0]
        self.assertEqual(shape["status"], "insufficient_evidence")
        self.assertIn("missing_order:on-off", shape["reasons"])
        self.assertIsNone(shape["directions"]["on-off"])
        self.assertEqual(
            shape["directions"]["off-on"]["overhead"], {"num": 7, "den": 1}
        )
        shed = host_verdict(b3, "shed")
        self.assertEqual(shed["status"], "within_limit")
        self.assertEqual(
            b3["gate"]["insufficient_evidence"], ["vault"]
        )

        # The earlier generation alone holds only that on-off pair and is
        # likewise not self-sufficient for the drift-controlled judgment.
        with TemporaryDirectory() as directory:
            b2_rows = [deepcopy(row) for row in rows if row["experiment"] == "b2"]
            b2_verdict, _ = verdict_of(b2_rows, directory,
                                       sweep=Sweep("b2", "revised", 50),
                                       name="b2.json")
            b2_vault = host_verdict(b2_verdict, "vault")
            self.assertEqual(b2_vault["status"], "insufficient_evidence")
            self.assertIn(
                "missing_order:off-on", b2_vault["shapes"][0]["reasons"]
            )

    def test_limit_boundary_is_strict_and_configurable(self):
        # off-on support +4, on-off support +2 -> balanced exactly 3.
        rows = [
            paired_row("vault", "bound-a", "decode", 1, False, 1, 4, 10),
            paired_row("vault", "bound-a", "decode", 2, True, 2, 5, 14),
            paired_row("vault", "bound-b", "decode", 1, True, 11, 14, 12),
            paired_row("vault", "bound-b", "decode", 2, False, 12, 15, 10),
        ]
        with TemporaryDirectory() as directory:
            at_limit, _ = verdict_of(
                rows, directory, sweep=Sweep("b3", "revised", 50, limit=3),
                name="at-limit.json",
            )
            vault = host_verdict(at_limit, "vault")
            self.assertEqual(vault["status"], "within_limit")
            self.assertEqual(vault["overhead"], {"num": 3, "den": 1})

            over_tighter, _ = verdict_of(
                rows, directory, sweep=Sweep("b3", "revised", 50, limit=2),
                name="tighter.json",
            )
            vault = host_verdict(over_tighter, "vault")
            self.assertEqual(vault["status"], "confirmed_disturbance")
            self.assertEqual(vault["overhead"], {"num": 3, "den": 1})

    def test_orders_are_weighted_equally_regardless_of_trial_or_lap_counts(self):
        rows = [
            # Two off-on crossovers with contrasts 10 and 4 -> order support 7.
            paired_row("vault", "many-offon-a", "decode", 1, False, 1, 4, [0]),
            paired_row("vault", "many-offon-a", "decode", 2, True, 2, 5, [10, 10]),
            paired_row("vault", "many-offon-b", "decode", 1, False, 3, 6, [0]),
            paired_row("vault", "many-offon-b", "decode", 2, True, 4, 7, [4]),
            # One on-off crossover with contrast 1.
            paired_row("vault", "one-onoff", "decode", 1, True, 11, 14, [1]),
            paired_row("vault", "one-onoff", "decode", 2, False, 12, 15, [0]),
        ]
        with TemporaryDirectory() as directory:
            verdict, _ = verdict_of(rows, directory, name="weight.json")
            shape = host_verdict(verdict, "vault")["shapes"][0]
            self.assertEqual(shape["status"], "confirmed_disturbance")
            self.assertEqual(shape["overhead"], {"num": 4, "den": 1})
            self.assertEqual(
                shape["directions"]["off-on"]["overhead"], {"num": 7, "den": 1}
            )
            self.assertEqual(shape["directions"]["off-on"]["trials"], 2)
            self.assertEqual(
                shape["directions"]["off-on"]["contrasts"],
                [{"num": 10, "den": 1}, {"num": 4, "den": 1}],
            )
            self.assertEqual(
                shape["directions"]["on-off"]["overhead"], {"num": 1, "den": 1}
            )

    def test_any_disturbed_shape_makes_the_machine_confirmed(self):
        rows = [
            # Shape decode: balanced overhead 2 -> within limit.
            paired_row("vault", "d-a", "decode", 1, False, 1, 4, 13),
            paired_row("vault", "d-a", "decode", 2, True, 2, 5, 17),
            paired_row("vault", "d-b", "decode", 1, True, 11, 14, 15),
            paired_row("vault", "d-b", "decode", 2, False, 12, 15, 15),
            # Shape longer: order supports +10 and +4 -> balanced 7 > 3.
            paired_row("vault", "l-a", "longer", 1, False, 21, 24, 10),
            paired_row("vault", "l-a", "longer", 2, True, 22, 25, 20),
            paired_row("vault", "l-b", "longer", 1, True, 31, 34, 12),
            paired_row("vault", "l-b", "longer", 2, False, 32, 35, 8),
        ]
        with TemporaryDirectory() as directory:
            verdict, _ = verdict_of(rows, directory, name="multi-shape.json")
            vault = host_verdict(verdict, "vault")
            self.assertEqual(vault["status"], "confirmed_disturbance")
            self.assertEqual(vault["disturbed_shapes"], ["longer"])
            self.assertEqual(vault["judgeable_shapes"], ["decode", "longer"])
            self.assertEqual(vault["overhead"], {"num": 7, "den": 1})
            by_shape = {doc["shape"]: doc for doc in vault["shapes"]}
            self.assertEqual(by_shape["decode"]["status"], "within_limit")
            self.assertEqual(by_shape["decode"]["overhead"], {"num": 2, "den": 1})
            self.assertEqual(by_shape["longer"]["status"], "confirmed_disturbance")
            self.assertEqual(by_shape["longer"]["overhead"], {"num": 7, "den": 1})
            self.assertEqual(verdict["gate"]["confirmed_disturbance"], ["vault"])

    def test_empty_phase_and_unpaired_are_reported_as_gaps(self):
        self.ledger.append([self.row(omitted=2), self.row(1), self.row(2)])
        verdict = run(self.ledger, Sweep("b3", "revised", 50))["verdict"]
        vault = host_verdict(verdict, "vault")
        self.assertEqual(vault["status"], "insufficient_evidence")
        shape = vault["shapes"][0]
        self.assertIn("empty_phase", shape["reasons"])
        self.assertTrue(
            any(reason.startswith("unpaired:") for reason in shape["reasons"]),
            shape["reasons"],
        )
        self.assertEqual(set(verdict["gate"]["insufficient_evidence"]),
                         {"shed", "vault"})

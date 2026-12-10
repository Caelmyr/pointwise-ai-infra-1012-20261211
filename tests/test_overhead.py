from fractions import Fraction
from crossload.overhead.contracts import Mode, Totals
from crossload.overhead.service import run
from crossload.sweeps.contracts import Sweep
from station_case import Station


class TestOverhead(Station):
    def test_subtracts_warmup_from_observed_statistics(self):
        self.ledger.append(self.messages)
        output = run(self.ledger, Sweep("b3", "revised", 50))
        self.assertEqual(
            output["raw_modes"]["vault"]["enabled"]["mean"], {"num": 16, "den": 1}
        )
        self.assertEqual(
            output["raw_modes"]["shed"]["enabled"]["mean"], {"num": 16, "den": 1}
        )

    def test_near_constant_at_large_offsets_retains_variance(self):
        sample = Totals.laps([10**12, 10**12 - 1, 10**12 - 2])
        self.assertEqual(sample.mean(), 10**12 - 1)
        self.assertEqual(sample.variance(), Fraction(2, 3))

    def test_all_excluded_yields_missing_contrast(self):
        self.ledger.append([self.row(omitted=2)])
        output = run(self.ledger, Sweep("b3", "revised", 50))
        self.assertIsNone(output["raw_modes"]["vault"]["raw_delta"])
        self.assertEqual(output["raw_modes"]["vault"]["disabled"]["count"], 0)

    def test_packet_boundaries_do_not_change_moments(self):
        pieces = [Totals.laps([10, 102]), Totals.laps([]), Totals.laps([1, 0, 1])]
        expected = Totals.laps([10, 102, 1, 0, 1])
        self.assertEqual(pieces[0].merge(pieces[1]).merge(pieces[2]), expected)
        self.assertEqual(pieces[2].merge(pieces[0]).merge(pieces[1]), expected)

    def test_mode_aggregation_uses_all_active_laps(self):
        raw = (
            Mode()
            .add(False, Totals.laps([2]))
            .add(False, Totals.laps([5, 5]))
            .add(True, Totals.laps([6]))
        )
        self.assertEqual(raw.contrast(), 2)
        self.assertEqual(raw.off.count, 3)

    def test_missing_mode_is_not_zero_overhead(self):
        result = Mode().add(False, Totals.laps([0]))
        self.assertIsNone(result.contrast())
        self.assertEqual(result.off.mean(), 0)
        self.assertIsNone(result.on.mean())

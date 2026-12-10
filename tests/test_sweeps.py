from crossload.beds.service import Inventory
from crossload.sweeps.contracts import Sweep
from crossload.sweeps.service import coverage, evaluate
from crossload.timing.contracts import Timing
from station_case import Station, registry


class TestSweeps(Station):
    def selection(self, raw, sweep=None):
        request = sweep or Sweep("b3", "revised", 50)
        return evaluate(Inventory.read(registry()), map(Timing.read, raw), request)

    def test_cutoff_excludes_equal_arrival(self):
        selected = self.selection([self.row(), self.row(1, arrived=50)])
        self.assertEqual(selected.excluded, {"time": 1})
        self.assertEqual(selected.incomplete[0][-1], "one-phase")

    def test_experiment_identity_bounds_pairing(self):
        selected = self.selection([self.row(), self.row(1, experiment="a2")])
        self.assertEqual(selected.excluded, {"experiment": 1})
        self.assertEqual(selected.trials, ())

    def test_cutoff_is_used_before_normal_coverage(self):
        selected = self.selection(self.messages, Sweep("b3", "revised", 12))
        self.assertEqual(coverage(selected)["vault"]["off-on"], 1)
        self.assertEqual(coverage(selected)["vault"]["on-off"], 0)

    def test_requires_correct_phase_start_order(self):
        selected = self.selection([self.row(start=2), self.row(1, start=1)])
        self.assertEqual(
            selected.incomplete, (("vault", "input-0", "decode", "phase-order"),)
        )

    def test_shards_and_arrival_order_keep_trial_membership(self):
        expected = self.selection(self.messages)
        actual = self.selection([*self.messages[::-1], self.row(arrived=45)])
        self.assertEqual(actual, expected)
        self.assertEqual(coverage(actual)["vault"]["on-off"], 1)

    def test_missing_host_still_has_coverage_class(self):
        selected = self.selection([self.row(), self.row(1)])
        self.assertEqual(
            coverage(selected)["shed"],
            {"off-on": 0, "on-off": 0, "same-mode": 0, "incomplete": 0},
        )

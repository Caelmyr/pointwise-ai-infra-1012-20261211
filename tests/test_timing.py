from io import StringIO
from crossload.beds.service import Inventory
from crossload.timing.contracts import Timing
from crossload.timing.service import (
    Collision,
    earliest,
    fold_batch,
    format_trace,
    latency_extent,
)
from station_case import Station, registry


class TestTiming(Station):
    def test_warmup_lap_stays_out_of_statistics(self):
        row = Timing.read(self.row(laps=[9000, 10, 13], omitted=1))
        self.assertEqual(row.observed(), (10, 13))
        self.assertEqual(
            latency_extent(row),
            {"status": "measured", "min": 10, "max": 13, "total": 23},
        )

    def test_all_warmup_has_explicit_no_laps_label(self):
        row = Timing.read(self.row(omitted=2))
        self.assertEqual(row.observed(), ())
        self.assertIsNone(latency_extent(row)["min"])
        self.assertEqual(latency_extent(row)["status"], "no-measured-laps")

    def test_conflicting_replay_is_not_overwritten(self):
        old = Timing.read(self.row())
        update = Timing.read(self.row(laps=[0, 27]))
        with self.assertRaises(Collision):
            earliest(old, update)

    def test_transport_replay_reuses_first_arrival(self):
        old = Timing.read(self.row(arrived=10))
        update = Timing.read(self.row(arrived=20))
        self.assertEqual(earliest(update, old).arrived, 10)
        self.assertEqual(earliest(old, update).arrived, 10)

    def test_parallel_runs_keep_input_shape_in_identity(self):
        payloads = [self.row(), self.row(shape="long")]
        grouped = fold_batch(payloads, Inventory.read(registry()))
        self.assertEqual(len(grouped), 2)

    def test_reused_pair_in_another_experiment_has_new_identity(self):
        original = Timing.read(self.row())
        later = Timing.read(self.row(experiment="b4"))
        self.assertNotEqual(original.key, later.key)
        self.assertNotEqual(original.key.opposite(), later.key.opposite())

    def test_trace_renders_actual_sample_count(self):
        result = StringIO()
        format_trace([Timing.read(self.row())], result)
        header, data = result.getvalue().splitlines()
        self.assertTrue(header.endswith(",observed"))
        self.assertTrue(data.endswith(",1"))

from crossload.ledger.contracts import StaleState
from crossload.ledger.service import Ledger
from crossload.timing.service import Collision
from station_case import Station, registry


class TestLedger(Station):
    def test_replay_and_chunks_keep_distinct_probe_count(self):
        self.ledger.append(self.messages[:3])
        self.ledger.append(self.messages[3:])
        self.ledger.append(self.messages[::-1])
        self.assertEqual(Ledger(self.path).details()["runs"], len(self.messages))

    def test_conflicting_batch_leaves_prior_snapshot(self):
        self.ledger.append([self.row()])
        prior = self.path.read_bytes()
        with self.assertRaises(Collision):
            self.ledger.append([self.row(1), self.row(laps=[999, 1])])
        self.assertEqual(self.path.read_bytes(), prior)

    def test_checksum_detects_corruption(self):
        self.ledger.append([self.row()])
        self.path.write_bytes(self.path.read_bytes().replace(b"9000", b"9001", 1))
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.ledger.snapshot()

    def test_stale_write_compare_and_swap(self):
        sequence = self.ledger.details()["sequence"]
        self.ledger.append([self.row()])
        with self.assertRaises(StaleState):
            with self.ledger.edit(sequence):
                self.fail("stale edit must not begin")

    def test_selection_recovers_experiment_across_process_state(self):
        self.ledger.append([self.row(), self.row(experiment="older")])
        _, observations = Ledger(self.path).experiment("older")
        self.assertEqual(len(observations), 1)
        self.assertEqual(observations[0].key.experiment, "older")

    def test_registry_replacement_is_rejected(self):
        updated = registry()
        updated["observers"][0]["rate"] = 50
        with self.assertRaisesRegex(ValueError, "cannot be replaced"):
            self.ledger.install(updated)
        self.assertEqual(self.ledger.snapshot().inventory["observers"][1]["rate"], 100)

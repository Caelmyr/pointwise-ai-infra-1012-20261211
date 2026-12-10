from crossload.dispatch.contracts import Claim, Finish, Plan
from crossload.dispatch.service import Dispatcher
from crossload.ledger.contracts import ClosedLease, StaleState
from crossload.ledger.service import Ledger
from station_case import Station, installed_plan


class TestDispatch(Station):
    def setUp(self):
        super().setUp()
        self.dispatcher = Dispatcher(self.ledger)
        self.dispatcher.deploy(Plan.read(installed_plan()))

    def test_switch_keeps_old_job_lease_identity(self):
        first = self.dispatcher.claim(Claim("old", "live", "vault"))
        later = installed_plan()
        later["number"] = 2
        later["workers"][0]["observer"] = "stable"
        self.dispatcher.deploy(Plan.read(later))
        runner = Dispatcher(Ledger(self.path))
        self.assertEqual(runner.claim(Claim("old", "live", "vault")), first)
        self.assertEqual(
            runner.claim(Claim("new", "live", "vault"))["observer"], "stable"
        )
        self.assertEqual(
            runner.finish(Finish("old", "vault", 1, "complete"))["observer"], "revised"
        )

    def test_plan_cannot_assign_worker_to_two_queues(self):
        plan = installed_plan()
        plan["workers"].append({**plan["workers"][0], "queue": "isolation"})
        with self.assertRaisesRegex(ValueError, "exactly one"):
            Plan.read(plan)

    def test_capacity_computed_with_running_prior_claims(self):
        self.dispatcher.claim(Claim("job-a", "live", "vault"))
        self.dispatcher.claim(Claim("job-b", "live", "vault"))
        with self.assertRaises(LookupError):
            self.dispatcher.claim(Claim("job-c", "live", "vault"))
        self.assertEqual(self.dispatcher.claim(Claim("job-c", "live"))["host"], "shed")

    def test_old_deploy_number_cannot_replace_active_workers(self):
        proposed = installed_plan()
        proposed["workers"][0]["observer"] = "stable"
        with self.assertRaises(StaleState):
            self.dispatcher.deploy(Plan.read(proposed))

    def test_completion_replay_requires_same_result(self):
        self.dispatcher.claim(Claim("job-a", "live", "vault"))
        finished = self.dispatcher.finish(Finish("job-a", "vault", 1, "complete"))
        self.assertEqual(
            self.dispatcher.finish(Finish("job-a", "vault", 1, "complete")), finished
        )
        with self.assertRaises(ClosedLease):
            self.dispatcher.finish(Finish("job-a", "vault", 1, "aborted"))

    def test_wrong_plan_token_cannot_free_slot(self):
        self.dispatcher.claim(Claim("job-a", "live", "vault"))
        with self.assertRaisesRegex(ValueError, "runtime identity"):
            self.dispatcher.finish(Finish("job-a", "vault", 3, "complete"))
        self.assertEqual(self.ledger.details()["active_leases"], 1)

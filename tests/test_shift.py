from crossload.__main__ import act, cli
from crossload.control.service import Control
from crossload.dispatch.contracts import Claim, Finish, Plan
from crossload.dispatch.service import Dispatcher
from crossload.ledger.service import Ledger
from crossload.overhead.service import run
from crossload.sweeps.contracts import Sweep
from station_case import DATA, Station, installed_plan


class TestShift(Station):
    def invoke(self, *args):
        return act(
            cli().parse_args(["--state", str(self.path), "--samples", str(DATA), *args])
        )

    def test_calibration_workflow_produces_live_lease(self):
        self.invoke("collect", str(DATA / "low-overhead-crossover.jsonl"))
        report = self.invoke("report", "b3", "revised", "50")
        for row in report["raw_modes"].values():
            self.assertEqual(row["raw_delta"], {"num": 2, "den": 1})
        deployment = self.invoke("deploy", str(DATA / "live-plan.json"))
        claimed = self.invoke("claim", "new-job", "live", "--host", "vault")
        completed = self.invoke("finish", "new-job", "vault", "1", "complete")
        self.assertEqual(claimed["plan"], deployment["deployment"])
        self.assertEqual(completed["observer"], "revised")
        self.assertEqual(self.invoke("status")["completed_leases"], 1)

    def test_report_transport_inventory_uses_earliest_retries(self):
        self.ledger.append([self.row(arrived=12), self.row()])
        report = run(self.ledger, Sweep("b3", "revised", 50))
        (entry,) = report["transport"]
        self.assertEqual(entry["min_delay"], 3)
        self.assertEqual(entry["max_delay"], 3)
        self.assertEqual(entry["received_runs"], 1)

    def test_experiment_catalog_separates_reused_trial_ids(self):
        self.ledger.append([self.row(), self.row(experiment="b4", arrived=11)])
        catalog = Control(self.ledger).exchange("GET", "/station/experiments")
        self.assertEqual(catalog.status, 200)
        rows = catalog.value["experiments"]
        self.assertEqual([item["experiment"] for item in rows], ["b3", "b4"])
        self.assertEqual([item["last_receipt"] for item in rows], [4, 11])
        self.assertEqual([item["hosts"] for item in rows], [["vault"], ["vault"]])

    def test_readiness_shows_inventory_capacity(self):
        api = Control(self.ledger)
        result = api.exchange("POST", "/station/readiness", b'{"observer":"revised"}')
        self.assertEqual(result.status, 200)
        self.assertEqual(result.value["ready"], ["shed", "vault"])
        self.assertEqual(result.value["slots_by_rack"], {"inference": 4})
        unknown = api.exchange("POST", "/station/readiness", b'{"observer":"unknown"}')
        self.assertEqual(unknown.status, 400)

    def test_job_catalog_and_lease_index_survive_restart(self):
        dispatch = Dispatcher(self.ledger)
        dispatch.deploy(Plan.read(installed_plan()))
        dispatch.claim(Claim("archived-job", "live", "vault"))
        dispatch.finish(Finish("archived-job", "vault", 1, "complete"))
        dispatch.claim(Claim("active-job", "live", "shed"))
        reopened = Dispatcher(Ledger(self.path))
        records = reopened.jobs("vault")
        self.assertFalse(records["active"])
        self.assertEqual(records["completed"][0]["job"], "archived-job")
        self.assertEqual(reopened.retrieve("active-job")["stage"], "active")

    def test_empty_phase_is_distinct_from_missing_pair(self):
        self.ledger.append([self.row(omitted=2), self.row(1), self.row(2)])
        report = run(self.ledger, Sweep("b3", "revised", 50))
        (coverage,) = report["shape_coverage"]
        self.assertEqual(coverage["off_on"], 1)
        self.assertEqual(coverage["empty_phase"], 1)
        self.assertEqual(coverage["incomplete"], 1)
        self.assertEqual(report["system"]["hosts_missing"], ["shed"])

    def test_digest_binds_eligible_measurements_to_sweep(self):
        self.ledger.append(self.messages)
        first = run(self.ledger, Sweep("b3", "revised", 50))
        second = run(self.ledger, Sweep("b3", "revised", 6))
        self.assertNotEqual(first["timing_digest"], second["timing_digest"])
        self.ledger.append(self.messages[::-1])
        self.assertEqual(
            run(self.ledger, Sweep("b3", "revised", 50))["timing_digest"],
            first["timing_digest"],
        )

    def test_plan_switch_reserves_running_slots_in_new_queue(self):
        dispatch = Dispatcher(self.ledger)
        newer = installed_plan()
        dispatch.deploy(Plan.read(newer))
        dispatch.claim(Claim("live-first", "live", "vault"))
        dispatch.claim(Claim("live-second", "live", "vault"))
        newer["number"] = 2
        newer["workers"][0]["queue"] = "isolation"
        dispatch.deploy(Plan.read(newer))
        after_switch = Dispatcher(Ledger(self.path))
        with self.assertRaises(LookupError):
            after_switch.claim(Claim("isolation-first", "isolation", "vault"))
        after_switch.finish(Finish("live-first", "vault", 1, "complete"))
        self.assertEqual(
            after_switch.claim(Claim("isolation-first", "isolation", "vault"))["plan"],
            2,
        )

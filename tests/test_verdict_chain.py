"""Tests that the shift verdict takes effect on the deploy and claim chain."""

import json

from crossload.control.service import Control
from crossload.dispatch.contracts import Claim, Finish, Plan
from crossload.dispatch.service import Dispatcher
from crossload.ledger.contracts import DisturbedObserver
from crossload.ledger.service import Ledger
from crossload.overhead.service import run
from crossload.sweeps.contracts import Sweep
from station_case import DATA, Station, installed_plan


def verdicted_plan():
    return json.loads((DATA / "shift-plan-verdicted.json").read_text(encoding="utf8"))


def stable_plan(number=2):
    document = json.loads(
        (DATA / "shift-plan-stable-live.json").read_text(encoding="utf8")
    )
    document["number"] = number
    return document


class TestVerdictChain(Station):
    def test_disturbed_revised_cannot_reenter_live_but_keeps_old_lease(self):
        dispatch = Dispatcher(self.ledger)
        dispatch.deploy(Plan.read(installed_plan()))
        hold = dispatch.claim(Claim("switch-hold", "live", "vault"))
        self.assertEqual(hold["plan"], 1)
        self.assertEqual(hold["observer"], "revised")

        self.ledger.append(self.messages)
        report = run(self.ledger, Sweep("b3", "revised", 50))
        self.assertEqual(
            report["verdict"]["gate"]["confirmed_disturbance"], ["vault"]
        )

        # A new plan that keeps the disturbed revised observer on vault live
        # is refused at deployment time.
        bad = installed_plan()
        bad["number"] = 2
        with self.assertRaisesRegex(DisturbedObserver, "confirmed measurement disturbance"):
            dispatch.deploy(Plan.read(bad))
        self.assertEqual(self.ledger.details()["active_plan"], 1)

        # The claim entry has the same evidence backstop for the still-active
        # pre-verdict plan; the rejected claim rents nothing.
        with self.assertRaises(DisturbedObserver):
            dispatch.claim(Claim("late-vault-job", "live", "vault"))
        self.assertNotIn("late-vault-job", self.ledger.snapshot().leases)
        self.assertIn("switch-hold", self.ledger.snapshot().leases)

        # The verdict-driven arrangement is accepted: shed -> revised/live,
        # vault -> revised/isolation for re-verification.
        dispatch.deploy(Plan.read(verdicted_plan()))

        # A fresh process reopens the checksummed state and sees the new plan.
        reopened = Dispatcher(Ledger(self.path))
        capacity = {row["host"]: row for row in reopened.occupancy()}
        self.assertEqual(capacity["shed"]["queue"], "live")
        self.assertEqual(capacity["shed"]["observer"], "revised")
        self.assertEqual(
            (capacity["shed"]["used"], capacity["shed"]["available"]), (0, 2)
        )
        self.assertEqual(capacity["vault"]["queue"], "isolation")
        self.assertEqual(capacity["vault"]["observer"], "revised")
        # The pre-switch lease still occupies one vault slot under the new
        # worker limit, so slots are never double-rented across the switch.
        self.assertEqual(
            (capacity["vault"]["used"], capacity["vault"]["available"]), (1, 1)
        )

        lease = reopened.retrieve("switch-hold")
        self.assertEqual(lease["stage"], "active")
        self.assertEqual(
            (lease["host"], lease["queue"], lease["plan"], lease["observer"]),
            ("vault", "live", 1, "revised"),
        )

        # The pre-switch work is continued and completed with its original token
        # after the restart; the receipt reports the runtime actually used.
        finished = reopened.finish(Finish("switch-hold", "vault", 1, "complete"))
        self.assertEqual(
            (finished["host"], finished["plan"], finished["observer"],
             finished["result"]),
            ("vault", 1, "revised", "complete"),
        )

        # New online work routes to the clear shed worker on plan 2.
        online = reopened.claim(Claim("online-new", "live"))
        self.assertEqual(
            (online["host"], online["queue"], online["plan"], online["observer"]),
            ("shed", "live", 2, "revised"),
        )

        # Vault's revised observer stays available only in isolation.
        iso_a = reopened.claim(Claim("iso-a", "isolation", "vault"))
        iso_b = reopened.claim(Claim("iso-b", "isolation", "vault"))
        self.assertEqual(iso_a["plan"], 2)
        self.assertEqual(iso_b["queue"], "isolation")
        with self.assertRaises(LookupError):
            reopened.claim(Claim("iso-c", "isolation", "vault"))
        with self.assertRaises(LookupError):
            reopened.claim(Claim("vault-live-now", "live", "vault"))

        capacity = {row["host"]: row for row in reopened.occupancy()}
        self.assertEqual(
            (capacity["vault"]["used"], capacity["vault"]["available"]), (2, 0)
        )
        self.assertEqual(
            (capacity["shed"]["used"], capacity["shed"]["available"]), (1, 1)
        )

        # Re-claiming the completed pre-switch job returns its retained receipt
        # instead of creating a new lease under the new plan.
        replayed = reopened.claim(Claim("switch-hold", "live", "vault"))
        self.assertEqual(replayed["observer"], "revised")
        self.assertEqual(replayed["plan"], 1)

    def test_disturbed_host_can_fall_back_to_validated_stable_on_live(self):
        self.ledger.append(self.messages)
        run(self.ledger, Sweep("b3", "revised", 50))
        dispatch = Dispatcher(self.ledger)

        dispatch.deploy(Plan.read(stable_plan(2)))
        lease = dispatch.claim(Claim("stable-job", "live", "vault"))
        self.assertEqual(
            (lease["host"], lease["queue"], lease["plan"], lease["observer"]),
            ("vault", "live", 2, "stable"),
        )
        receipt = dispatch.finish(Finish("stable-job", "vault", 2, "complete"))
        self.assertEqual(receipt["observer"], "stable")

        # A mixed plan where the disturbed host keeps revised in isolation and
        # the clear host stays revised on live is the other allowed choice.
        dispatch2 = Dispatcher(self.ledger)
        # Plan number must advance past 2; the verdicted fixture is number 2.
        plan3 = verdicted_plan()
        plan3["number"] = 3
        dispatch2.deploy(Plan.read(plan3))
        isolation = dispatch2.claim(Claim("recheck", "isolation", "vault"))
        self.assertEqual((isolation["observer"], isolation["plan"]),
                         ("revised", 3))

    def test_http_entry_reports_verdict_and_enforces_gate(self):
        api = Control(self.ledger)
        # Plan 1 and its pre-switch lease exist before the evidence report.
        Dispatcher(self.ledger).deploy(Plan.read(installed_plan()))
        self.assertEqual(
            api.exchange(
                "POST", "/experiment/timings", json.dumps(self.messages).encode()
            ).status,
            200,
        )
        response = api.exchange(
            "POST",
            "/experiment/report",
            json.dumps({"experiment": "b3", "observer": "revised",
                        "cutoff": 50, "limit": 3}).encode(),
        )
        self.assertEqual(response.status, 200)
        self.assertEqual(
            response.value["verdict"]["gate"]["confirmed_disturbance"], ["vault"]
        )

        blocked_claim = api.exchange(
            "POST",
            "/dispatch/claim",
            json.dumps({"job": "http-late", "queue": "live",
                        "host": "vault"}).encode(),
        )
        self.assertEqual(blocked_claim.status, 400)
        self.assertIn("evidence gate", blocked_claim.value["error"])

        bad = installed_plan()
        bad["number"] = 2
        rejected = api.exchange(
            "POST", "/dispatch/deploy", json.dumps(bad).encode()
        )
        self.assertEqual(rejected.status, 400)
        self.assertIn("confirmed measurement disturbance", rejected.value["error"])

        accepted = api.exchange(
            "POST", "/dispatch/deploy", json.dumps(verdicted_plan()).encode()
        )
        self.assertEqual(accepted.status, 200, accepted.value)
        claimed = api.exchange(
            "POST",
            "/dispatch/claim",
            json.dumps({"job": "http-online", "queue": "live"}).encode(),
        )
        self.assertEqual(claimed.status, 200)
        self.assertEqual(claimed.value["host"], "shed")
        self.assertEqual(claimed.value["observer"], "revised")

        lease = api.exchange(
            "POST", "/dispatch/lease",
            json.dumps({"job": "http-online"}).encode(),
        )
        self.assertEqual(lease.status, 200)
        self.assertEqual(lease.value["plan"], 2)
        self.assertEqual(lease.value["stage"], "active")

        capacity = api.exchange("GET", "/dispatch/capacity")
        self.assertEqual(capacity.status, 200)
        hosts = {row["host"]: row for row in capacity.value["workers"]}
        self.assertEqual(hosts["shed"]["used"], 1)
        self.assertEqual(hosts["vault"]["queue"], "isolation")

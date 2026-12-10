from collections import Counter
from ..beds.service import Inventory
from ..ledger.contracts import ClosedLease, DisturbedObserver, StaleState, verdict_key
from ..verdict.service import CONFIRMED_DISTURBANCE
from .contracts import Plan


class Dispatcher:
    def __init__(self, ledger):
        self.ledger = ledger

    @staticmethod
    def enforce_evidence(state, worker):
        """Block a confirmed-disturbed observer from taking new live work.

        Isolation routes remain available for re-verification, and hosts with
        no recorded judgment or a within-limit judgment are untouched.
        Existing leases are checked before this gate, so a job accepted under
        an earlier plan always keeps its original device/observer identity.
        """
        if worker.queue != "live":
            return
        record = state.verdicts.get(verdict_key(worker.host, worker.observer))
        if record is None or record.get("status") != CONFIRMED_DISTURBANCE:
            return
        overhead = record.get("overhead")
        delta = (
            f"{overhead['num']}/{overhead['den']}"
            if isinstance(overhead, dict) and overhead
            else "?"
        )
        shapes = ", ".join(record.get("disturbed_shapes", ())) or "unclassified shape"
        raise DisturbedObserver(
            f"evidence gate: {worker.host} observer {worker.observer} is a confirmed "
            f"measurement disturbance on shape(s) [{shapes}] with crossover overhead "
            f"{delta} above the shift limit; deploy the validated stable observer on "
            f"live or keep {worker.observer} in the isolation queue for re-check"
        )

    def deploy(self, proposed):
        with self.ledger.edit() as state:
            if state.inventory is None:
                raise ValueError("install inventory before deploying")
            inventory = Inventory.read(state.inventory)
            for route in proposed.workers:
                inventory.installable(route.host, route.observer)
                if route.limit > inventory.host(route.host).slots:
                    raise ValueError("plan exceeds physical worker slots")
            deployed = state.plan
            if (
                deployed is not None
                and proposed.number <= deployed["number"]
                and proposed.record() != deployed
            ):
                raise StaleState("deployment number must advance")
            for route in proposed.workers:
                self.enforce_evidence(state, route)
            state.plan = proposed.record()
        return {"deployment": proposed.number, "workers": len(proposed.workers)}

    def claim(self, request):
        with self.ledger.edit() as state:
            known = state.leases.get(request.job) or state.completed.get(request.job)
            if known is not None:
                if request.queue != known["queue"] or request.host not in (
                    None,
                    known["host"],
                ):
                    raise ValueError("a prior lease uses a different route")
                return known
            if state.plan is None:
                raise LookupError("no deployed routing plan")
            plan = Plan.read(state.plan)
            occupancy = Counter(item["host"] for item in state.leases.values())
            possible = [
                worker
                for worker in plan.workers
                if request.queue == worker.queue
                and (request.host is None or worker.host == request.host)
                and occupancy[worker.host] < worker.limit
            ]
            if not possible:
                raise LookupError("no worker available for this queue and host")
            chosen = min(
                possible, key=lambda worker: (occupancy[worker.host], worker.host)
            )
            self.enforce_evidence(state, chosen)
            lease = {
                "job": request.job,
                "host": chosen.host,
                "queue": chosen.queue,
                "plan": plan.number,
                "observer": chosen.observer,
            }
            state.leases[request.job] = lease
        return lease

    def finish(self, template):
        with self.ledger.edit() as state:
            known = state.leases.get(template.job) or state.completed.get(template.job)
            if known is None:
                raise LookupError("unknown job")
            if known["host"] != template.host or known["plan"] != template.plan:
                raise ValueError("finish token has a different runtime identity")
            if "result" in known and known["result"] != template.result:
                raise ClosedLease("job already finished with a different result")
            receipt = {**known, "result": template.result}
            state.completed[template.job] = receipt
            state.leases.pop(template.job, None)
        return receipt

    def occupancy(self):
        state = self.ledger.snapshot()
        by_host = Counter(record["host"] for record in state.leases.values())
        target = Plan.read(state.plan).workers if state.plan else []
        output = []
        for worker in target:
            used = by_host.pop(worker.host, 0)
            output.append(
                {
                    "host": worker.host,
                    "queue": worker.queue,
                    "observer": worker.observer,
                    "used": used,
                    "available": max(worker.limit - used, 0),
                }
            )
        for host, used in sorted(by_host.items()):
            output.append(
                {
                    "host": host,
                    "queue": None,
                    "observer": None,
                    "used": used,
                    "available": 0,
                }
            )
        return output

    def jobs(self, host=None):
        state = self.ledger.snapshot()
        if host is not None:
            if state.inventory is None:
                raise ValueError("install inventory before querying jobs")
            Inventory.read(state.inventory).host(host)
        active = []
        completed = []
        for job, receipt in sorted(state.leases.items()):
            if host is None or host == receipt["host"]:
                active.append(dict(receipt, stage="active"))
        for job, receipt in sorted(state.completed.items()):
            if host is None or host == receipt["host"]:
                completed.append(dict(receipt, stage="completed"))
        return {
            "station_plan": state.plan["number"] if state.plan else None,
            "active": active,
            "completed": completed,
        }

    def retrieve(self, job):
        state = self.ledger.snapshot()
        if job in state.completed:
            return {"stage": "completed", **state.completed[job]}
        if job in state.leases:
            return {"stage": "active", **state.leases[job]}
        raise LookupError("job is unknown to the station")

from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from ..beds.service import Inventory
from ..timing.contracts import Timing
from ..timing.service import earliest, fold_batch
from .contracts import State, StaleState, canonical, verdict_key


class Ledger:
    def __init__(self, path):
        self.path = Path(path)
        self.lock_path = self.path.with_name(self.path.name + ".lck")

    def _read(self):
        try:
            with self.path.open(encoding="utf8") as reader:
                envelope = json.load(reader)
        except FileNotFoundError:
            return State.blank()
        if not isinstance(envelope, dict) or envelope.keys() != {"body", "sha256"}:
            raise ValueError("invalid ledger header")
        return State.checked(envelope["body"], envelope["sha256"])

    def _replace(self, state):
        candidate = None
        try:
            with NamedTemporaryFile(
                mode="w", encoding="utf8", dir=self.path.parent, delete=False
            ) as staged:
                candidate = Path(staged.name)
                staged.write(canonical(state.as_document()))
                staged.flush()
                os.fsync(staged.fileno())
            os.replace(candidate, self.path)
        finally:
            if candidate is not None:
                candidate.unlink(missing_ok=True)

    @contextmanager
    def edit(self, expected=None):
        with self.lock_path.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            state = self._read()
            if expected is not None and state.sequence != expected:
                raise StaleState(f"ledger is at sequence {state.sequence}")
            yield state
            state.sequence += 1
            self._replace(state)

    def snapshot(self):
        return self._read()

    def install(self, raw):
        inventory = Inventory.read(raw)
        with self.edit() as state:
            document = inventory.record()
            if state.inventory is not None and state.inventory != document:
                raise ValueError("inventory cannot be replaced after installation")
            state.inventory = document
        return {"inventory": inventory.identity()}

    def append(self, payloads):
        accepted = duplicated = 0
        with self.edit() as state:
            if state.inventory is None:
                raise ValueError("initialize the inventory first")
            inventory = Inventory.read(state.inventory)
            incoming = fold_batch(payloads, inventory)
            for identity, item in incoming.items():
                key = canonical(identity.database_key())
                if key in state.timings:
                    duplicated += 1
                    item = earliest(Timing.read(state.timings[key]), item)
                else:
                    accepted += 1
                state.timings[key] = item.record()
        return {"new_runs": accepted, "known_runs": duplicated}

    def experiment(self, experiment):
        state = self.snapshot()
        if state.inventory is None:
            raise ValueError("initialize the inventory first")
        observer_inventory = Inventory.read(state.inventory)
        messages = tuple(
            Timing.read(raw)
            for raw in state.timings.values()
            if raw["experiment"] == experiment
        )
        return observer_inventory, messages

    def record_verdict(self, sweep_document, verdict):
        """Persist the latest shift verdict for every host/observer pair.

        The deployment and claim chains consult these records to enforce the
        evidence gate.  Re-running the same sweep replaces the record with the
        identical judgment; no timestamp or sequence-dependent content is kept
        in the verdict document itself.
        """
        with self.edit() as state:
            for host_report in verdict["hosts"]:
                key = verdict_key(host_report["host"], sweep_document["observer"])
                state.verdicts[key] = {
                    "sweep": sweep_document,
                    "status": host_report["status"],
                    "overhead": host_report["overhead"],
                    "limit": host_report["limit"],
                    "disturbed_shapes": host_report["disturbed_shapes"],
                    "judgeable_shapes": host_report["judgeable_shapes"],
                    "verdict": host_report,
                }
        return {"recorded_hosts": len(verdict["hosts"])}

    def verdict_record(self, host, observer):
        return self.snapshot().verdicts.get(verdict_key(host, observer))

    def details(self):
        state = self.snapshot()
        return {
            "sequence": state.sequence,
            "inventory_ready": state.inventory is not None,
            "runs": len(state.timings),
            "active_leases": len(state.leases),
            "completed_leases": len(state.completed),
            "active_plan": (state.plan or {}).get("number"),
        }

    def experiments(self):
        observations = self.snapshot().timings.values()
        gathered = {}
        for row in observations:
            label = row["experiment"]
            if label not in gathered:
                gathered[label] = {
                    "experiment": label,
                    "first_start": row["start"],
                    "last_receipt": row["arrived"],
                    "hosts": set(),
                    "runs": 0,
                }
            summary = gathered[label]
            summary["first_start"] = min(summary["first_start"], row["start"])
            summary["last_receipt"] = max(summary["last_receipt"], row["arrived"])
            summary["runs"] += 1
            summary["hosts"].add(row["host"])
        return [
            {**item, "hosts": sorted(item["hosts"])}
            for _, item in sorted(gathered.items())
        ]

    def inventory(self):
        config = self.snapshot().inventory
        if config is None:
            raise LookupError("station has no inventory yet")
        return Inventory.read(config)

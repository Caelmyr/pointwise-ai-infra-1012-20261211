from dataclasses import asdict, dataclass, field
import hashlib
import json


class StaleState(ValueError):
    """A caller attempted to write against an expired control generation."""


class ClosedLease(ValueError):
    """A completed task was submitted again with different completion facts."""


class DisturbedObserver(ValueError):
    """A confirmed measurement-disturbance verdict blocks a live revised route."""


def canonical(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def checksum(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def verdict_key(host, observer):
    """Storage key for the latest shift verdict of one host/observer pair."""
    return f"{host}|{observer}"


@dataclass
class State:
    sequence: int
    inventory: dict | None
    timings: dict
    plan: dict | None
    leases: dict
    completed: dict
    verdicts: dict = field(default_factory=dict)

    @classmethod
    def blank(cls):
        return cls(0, None, {}, None, {}, {}, {})

    @classmethod
    def checked(cls, body, digest):
        if checksum(body) != digest:
            raise ValueError("ledger content checksum differs from the stored header")
        if not isinstance(body, dict):
            raise ValueError("ledger body must be an object")
        try:
            state = cls(**body)
        except TypeError as exc:
            raise ValueError("invalid ledger body fields") from exc
        if type(state.sequence) is not int or state.sequence < 0:
            raise ValueError("invalid ledger sequence")
        if any(
            not isinstance(value, dict)
            for value in (state.timings, state.leases, state.completed, state.verdicts)
        ):
            raise ValueError("ledger timings, leases, completed and verdicts must be objects")
        if state.inventory is not None and not isinstance(state.inventory, dict):
            raise ValueError("stored inventory must be an object")
        if state.plan is not None and not isinstance(state.plan, dict):
            raise ValueError("stored plan must be an object")
        return state

    def as_document(self):
        body = asdict(self)
        return {"body": body, "sha256": checksum(body)}

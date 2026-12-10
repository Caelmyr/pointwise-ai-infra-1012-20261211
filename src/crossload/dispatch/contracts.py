from dataclasses import asdict, dataclass
from ..beds.contracts import fields, integer, name


_QUEUES = ("live", "isolation")


def lane(text):
    if text not in _QUEUES:
        raise ValueError("queue must be live or isolation")
    return text


@dataclass(frozen=True)
class Worker:
    host: str
    queue: str
    observer: str
    limit: int

    def __post_init__(self):
        name(self.host, "worker")
        lane(self.queue)
        name(self.observer, "observer")
        integer(self.limit, "concurrency limit", least=1, most=128)

    @classmethod
    def read(cls, raw):
        return cls(**fields(raw, ("host", "queue", "observer", "limit")))


@dataclass(frozen=True)
class Plan:
    number: int
    workers: tuple

    def __post_init__(self):
        integer(self.number, "deployment number", least=1)
        if not self.workers:
            raise ValueError("plan must provide at least one worker")
        if len({route.host for route in self.workers}) != len(self.workers):
            raise ValueError(
                "an assigned host must have exactly one queue and observer"
            )
        if not any(item.queue == "live" for item in self.workers):
            raise ValueError("a plan must keep live jobs serviceable")

    @classmethod
    def read(cls, raw):
        fields(raw, ("number", "workers"))
        if not isinstance(raw["workers"], list):
            raise ValueError("workers must be an array")
        workers = sorted(map(Worker.read, raw["workers"]), key=lambda row: row.host)
        return cls(raw["number"], tuple(workers))

    def record(self):
        return {
            "number": self.number,
            "workers": [asdict(worker) for worker in self.workers],
        }


@dataclass(frozen=True)
class Claim:
    job: str
    queue: str
    host: str | None = None

    def __post_init__(self):
        name(self.job, "job")
        lane(self.queue)
        if self.host is not None:
            name(self.host, "requested worker")

    @classmethod
    def read(cls, raw):
        return cls(**fields(raw, ("job", "queue"), ("host",)))


@dataclass(frozen=True)
class Finish:
    job: str
    host: str
    plan: int
    result: str

    def __post_init__(self):
        name(self.job, "job")
        name(self.host, "worker")
        integer(self.plan, "deployment number", least=1)
        if self.result not in ("complete", "aborted"):
            raise ValueError("finish state must be complete or aborted")

    @classmethod
    def read(cls, raw):
        return cls(**fields(raw, ("job", "host", "plan", "result")))

from dataclasses import asdict, dataclass
from ..beds.contracts import fields, integer, name
from ..timing.contracts import Timing


@dataclass(frozen=True)
class Sweep:
    experiment: str
    observer: str
    cutoff: int
    earliest: int = 0
    hosts: tuple = ()
    limit: int = 3

    def __post_init__(self):
        name(self.experiment, "experiment")
        name(self.observer, "observer")
        integer(self.earliest, "earliest start")
        integer(self.cutoff, "receipt cutoff", least=self.earliest + 1)
        integer(self.limit, "disturbance limit", least=0)
        for address in self.hosts:
            name(address, "selected host")
        if tuple(sorted(set(self.hosts))) != self.hosts:
            raise ValueError("host filters must be unique and sorted")

    @classmethod
    def read(cls, raw):
        fields(
            raw,
            ("experiment", "observer", "cutoff"),
            ("earliest", "hosts", "limit"),
        )
        hosts = raw.get("hosts", [])
        if not isinstance(hosts, list) or any(
            not isinstance(host, str) for host in hosts
        ):
            raise ValueError("hosts filter requires names")
        return cls(**{**raw, "hosts": tuple(sorted(hosts))})

    def document(self):
        body = asdict(self)
        body["hosts"] = list(self.hosts)
        return body

    def accepts(self, row):
        return (
            row.key.experiment == self.experiment
            and row.observer == self.observer
            and self.earliest <= row.start
            and row.arrived < self.cutoff
            and (not self.hosts or row.key.host in self.hosts)
        )


@dataclass(frozen=True)
class Trial:
    host: str
    pair: str
    shape: str
    first: Timing
    second: Timing

    def __post_init__(self):
        if self.first.key.opposite() != self.second.key or self.first.key.phase != 1:
            raise ValueError("trial requires both phases of one run identity")
        if self.first.start >= self.second.start:
            raise ValueError("trial phases are out of start order")
        if self.first.observer != self.second.observer:
            raise ValueError("mixed observers in trial")

    @property
    def direction(self):
        active = self.first.enabled, self.second.enabled
        return {(True, False): "on-off", (False, True): "off-on"}.get(
            active, "same-mode"
        )

    def index(self):
        return {
            "host": self.host,
            "pair": self.pair,
            "shape": self.shape,
            "direction": self.direction,
            "first_laps": len(self.first.observed()),
            "second_laps": len(self.second.observed()),
        }

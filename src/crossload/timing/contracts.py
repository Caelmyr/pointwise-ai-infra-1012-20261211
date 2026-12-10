from dataclasses import asdict, dataclass, replace
from ..beds.contracts import fields, integer, name


@dataclass(frozen=True, order=True)
class RunKey:
    host: str
    experiment: str
    pair: str
    shape: str
    phase: int

    def __post_init__(self):
        name(self.host, "host")
        name(self.experiment, "experiment")
        name(self.pair, "pair")
        name(self.shape, "input shape")
        integer(self.phase, "phase", least=1, most=2)

    def opposite(self):
        return replace(self, phase=3 - self.phase)

    def database_key(self):
        return self.host, self.experiment, self.pair, self.shape, self.phase


@dataclass(frozen=True)
class Timing:
    key: RunKey
    observer: str
    enabled: bool
    start: int
    arrived: int
    laps: tuple
    omitted: int = 0

    def __post_init__(self):
        name(self.observer, "observer")
        if type(self.enabled) is not bool:
            raise ValueError("enabled must be a boolean")
        integer(self.start, "start")
        integer(self.arrived, "arrival", least=self.start)
        integer(self.omitted, "warmup laps", most=len(self.laps))
        if len(self.laps) > 8192:
            raise ValueError("too many laps")
        for duration in self.laps:
            integer(duration, "duration", most=10**12)

    @classmethod
    def read(cls, raw):
        key_names = ("host", "experiment", "pair", "shape", "phase")
        data_names = ("observer", "enabled", "start", "arrived", "laps")
        fields(raw, key_names + data_names, ("omitted",))
        if not isinstance(raw["laps"], list):
            raise ValueError("laps must be an array")
        key = RunKey(*(raw[field] for field in key_names))
        return cls(
            key,
            raw["observer"],
            raw["enabled"],
            raw["start"],
            raw["arrived"],
            tuple(raw["laps"]),
            raw.get("omitted", 0),
        )

    def record(self):
        row = asdict(self)
        row.update(row.pop("key"))
        row["laps"] = list(self.laps)
        return row

    def raw_signature(self):
        return self.observer, self.enabled, self.start, self.laps, self.omitted

    def observed(self):
        return self.laps[self.omitted :]

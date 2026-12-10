from dataclasses import asdict, dataclass
import re


_TAG = re.compile(r"[a-z][a-z0-9-]{0,39}\Z")


def name(raw, description):
    if not isinstance(raw, str) or _TAG.fullmatch(raw) is None:
        raise ValueError(f"{description} requires a lowercase identifier")
    return raw


def integer(raw, description, *, least=0, most=2**53 - 1):
    if type(raw) is not int or not least <= raw <= most:
        raise ValueError(f"{description} outside [{least}, {most}]")
    return raw


def fields(raw, required, optional=()):
    if not isinstance(raw, dict):
        raise ValueError("expected an object")
    missing = set(required) - raw.keys()
    extra = raw.keys() - set(required) - set(optional)
    if missing or extra:
        raise ValueError(
            f"missing fields {sorted(missing)}; unexpected fields {sorted(extra)}"
        )
    return raw


@dataclass(frozen=True)
class Observer:
    key: str
    family: str
    generation: int
    rate: int
    flags: tuple

    def __post_init__(self):
        name(self.key, "observer")
        name(self.family, "observer family")
        integer(self.generation, "generation", least=1)
        integer(self.rate, "sampling rate", least=1, most=100000)
        for value in self.flags:
            name(value, "observer flag")
        if len(self.flags) != len(set(self.flags)):
            raise ValueError("observer flags must be unique")

    @classmethod
    def read(cls, raw):
        fields(raw, ("key", "family", "generation", "rate"), ("flags",))
        flags = raw.get("flags", [])
        if not isinstance(flags, list):
            raise ValueError("flags must be an array")
        return cls(
            raw["key"], raw["family"], raw["generation"], raw["rate"], tuple(flags)
        )

    def record(self):
        row = asdict(self)
        row["flags"] = list(self.flags)
        return row


@dataclass(frozen=True)
class Bed:
    host: str
    rack: str
    engine: str
    slots: int
    observers: tuple

    def __post_init__(self):
        name(self.host, "host")
        name(self.rack, "rack")
        name(self.engine, "engine")
        integer(self.slots, "slot capacity", least=1, most=128)
        for observer in self.observers:
            name(observer, "supported observer")
        if not self.observers or len(set(self.observers)) != len(self.observers):
            raise ValueError("host needs unique supported observers")

    @classmethod
    def read(cls, raw):
        fields(raw, ("host", "rack", "engine", "slots", "observers"))
        if not isinstance(raw["observers"], list):
            raise ValueError("observers must be an array")
        return cls(**{**raw, "observers": tuple(raw["observers"])})

    def record(self):
        row = asdict(self)
        row["observers"] = list(self.observers)
        return row

import hashlib
import json
from collections import defaultdict
from .contracts import Bed, Observer, fields, name


class Inventory:
    def __init__(self, observers, beds):
        self.observers = self._index(observers, "key")
        self.beds = self._index(beds, "host")
        used_families = set()
        for observer in self.observers.values():
            incarnation = observer.family, observer.generation
            if incarnation in used_families:
                raise ValueError(f"duplicate observer generation {incarnation}")
            used_families.add(incarnation)
        for workbed in self.beds.values():
            unknown = set(workbed.observers) - self.observers.keys()
            if unknown:
                raise ValueError(
                    f"{workbed.host} has uninstalled observers {sorted(unknown)}"
                )

    @staticmethod
    def _index(items, attribute):
        result = {}
        for item in items:
            key = getattr(item, attribute)
            if key in result:
                raise ValueError(f"duplicate {attribute} {key}")
            result[key] = item
        if not result:
            raise ValueError(f"at least one {attribute} is required")
        return result

    @classmethod
    def read(cls, raw):
        fields(raw, ("observers", "beds"))
        if not all(isinstance(raw[key], list) for key in raw):
            raise ValueError("inventory sections must be arrays")
        return cls(map(Observer.read, raw["observers"]), map(Bed.read, raw["beds"]))

    def record(self):
        return {
            "observers": [
                self.observers[key].record() for key in sorted(self.observers)
            ],
            "beds": [self.beds[key].record() for key in sorted(self.beds)],
        }

    def identity(self):
        serialized = json.dumps(
            self.record(), separators=(",", ":"), sort_keys=True
        ).encode()
        return hashlib.sha256(serialized).hexdigest()

    def host(self, address):
        name(address, "host")
        if address not in self.beds:
            raise ValueError(f"host {address} is not inventoried")
        return self.beds[address]

    def installable(self, host, observer):
        bed = self.host(host)
        name(observer, "observer")
        if observer not in bed.observers:
            raise ValueError(f"{observer} is not installed on {host}")
        return self.observers[observer]

    def rack_sizes(self):
        racks = defaultdict(int)
        for bed in self.beds.values():
            racks[bed.rack] += bed.slots
        return dict(sorted(racks.items()))

    def matching(self, engine, observer=None):
        name(engine, "engine")
        if observer is not None:
            name(observer, "observer")
        return tuple(
            sorted(
                host
                for host, bed in self.beds.items()
                if bed.engine == engine
                and (observer is None or observer in bed.observers)
            )
        )

    def readiness(self, observer):
        if observer not in self.observers:
            raise ValueError("unknown observer for readiness check")
        ready = []
        unavailable = []
        rack_slots = defaultdict(int)
        for host, bed in sorted(self.beds.items()):
            if observer in bed.observers:
                ready.append(host)
                rack_slots[bed.rack] += bed.slots
            else:
                unavailable.append(host)
        return {
            "observer": observer,
            "ready": ready,
            "unavailable": unavailable,
            "slots_by_rack": dict(sorted(rack_slots.items())),
        }

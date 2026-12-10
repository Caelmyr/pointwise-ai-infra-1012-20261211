from dataclasses import dataclass
from fractions import Fraction
from math import isqrt


def exact(number):
    if number is None:
        return None
    return {"num": number.numerator, "den": number.denominator}


@dataclass(frozen=True)
class Totals:
    count: int = 0
    total: int = 0
    squared: int = 0
    minimum: int | None = None
    maximum: int | None = None

    @classmethod
    def laps(cls, series):
        count = total = squared = 0
        extrema = None
        for value in series:
            count += 1
            total += value
            squared += value**2
            if extrema is None:
                extrema = value, value
            else:
                extrema = min(extrema[0], value), max(extrema[1], value)
        if extrema is None:
            return cls()
        return cls(count, total, squared, *extrema)

    def merge(self, other):
        if not self.count:
            return other
        if not other.count:
            return self
        return Totals(
            self.count + other.count,
            self.total + other.total,
            self.squared + other.squared,
            min(self.minimum, other.minimum),
            max(self.maximum, other.maximum),
        )

    def mean(self):
        return Fraction(self.total, self.count) if self.count else None

    def variance(self):
        if not self.count:
            return None
        numerator = self.squared * self.count - self.total**2
        return Fraction(numerator, self.count**2)

    def rms_floor(self):
        return isqrt(self.squared // self.count) if self.count else None

    def render(self):
        return {
            "count": self.count,
            "minimum": self.minimum,
            "maximum": self.maximum,
            "mean": exact(self.mean()),
            "variance": exact(self.variance()),
            "rms_floor": self.rms_floor(),
        }


@dataclass(frozen=True)
class Mode:
    off: Totals = Totals()
    on: Totals = Totals()

    def add(self, active, summary):
        if active:
            return Mode(self.off, self.on.merge(summary))
        return Mode(self.off.merge(summary), self.on)

    def contrast(self):
        if not self.off.count or not self.on.count:
            return None
        return self.on.mean() - self.off.mean()

    def render(self):
        return {
            "disabled": self.off.render(),
            "enabled": self.on.render(),
            "raw_delta": exact(self.contrast()),
        }

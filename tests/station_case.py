from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from crossload.ledger.service import Ledger
from crossload.timing.service import read_jsonl

DATA = Path(__file__).resolve().parents[1] / "sample_data"


def registry():
    return json.loads((DATA / "observer-beds.json").read_text())


def fixtures():
    return list(read_jsonl(DATA / "observer-crossover.jsonl"))


def installed_plan():
    return json.loads((DATA / "live-plan.json").read_text())


class Station(TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "station.json"
        self.ledger = Ledger(self.path)
        self.ledger.install(registry())
        self.messages = fixtures()

    def row(self, index=0, **details):
        return {**deepcopy(self.messages[index]), **details}

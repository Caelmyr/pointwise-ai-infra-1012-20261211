from dataclasses import dataclass
import json
from .routes import ROUTES


@dataclass(frozen=True)
class Exchange:
    status: int
    value: object

    def utf8(self):
        return (
            json.dumps(self.value, sort_keys=True, ensure_ascii=False).encode() + b"\n"
        )


def classify(verb, path):
    if path not in ROUTES:
        return Exchange(404, {"error": "unknown control resource"})
    accepted = ROUTES[path][0]
    if verb != accepted:
        return Exchange(405, {"error": "method is unsupported", "allow": accepted})
    return None


def decode(verb, payload):
    if len(payload) > 2 * 1024**2:
        raise ValueError("request exceeds the control message limit")
    if verb == "GET":
        if payload:
            raise ValueError("GET requests do not take a payload")
        return None
    return json.loads(payload)

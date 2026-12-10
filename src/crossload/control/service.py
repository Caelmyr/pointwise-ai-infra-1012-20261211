from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from ..beds.contracts import fields, name
from ..dispatch.contracts import Claim, Finish, Plan
from ..dispatch.service import Dispatcher
from ..ledger.contracts import ClosedLease, StaleState
from ..overhead.service import run
from ..sweeps.contracts import Sweep
from ..timing.service import Collision
from .contracts import Exchange, classify, decode
from .routes import ROUTES, describe


class Control:
    def __init__(self, ledger):
        self.ledger = ledger
        self.dispatcher = Dispatcher(ledger)
        self.actions = {
            "station": lambda _: ledger.details(),
            "experiments": lambda _: {"experiments": ledger.experiments()},
            "readiness": self._readiness,
            "jobs": self._jobs,
            "lease": self._lease,
            "timings": self._append,
            "report": self._report,
            "deploy": lambda data: self.dispatcher.deploy(Plan.read(data)),
            "claim": lambda data: self.dispatcher.claim(Claim.read(data)),
            "finish": lambda data: self.dispatcher.finish(Finish.read(data)),
            "capacity": lambda _: {"workers": self.dispatcher.occupancy()},
            "routes": lambda _: describe(),
            "health": lambda _: {"ready": True},
        }

    def _readiness(self, payload):
        fields(payload, ("observer",))
        observer = name(payload["observer"], "observer")
        return self.ledger.inventory().readiness(observer)

    def _jobs(self, payload):
        fields(payload, (), ("host",))
        host = payload.get("host")
        if host is not None:
            name(host, "host")
        return self.dispatcher.jobs(host)

    def _lease(self, payload):
        fields(payload, ("job",))
        return self.dispatcher.retrieve(name(payload["job"], "job"))

    def _append(self, data):
        if not isinstance(data, list):
            raise ValueError("timing upload uses an array")
        return self.ledger.append(data)

    def _report(self, data):
        return run(self.ledger, Sweep.read(data))

    def exchange(self, verb, address, payload=b""):
        try:
            target = urlsplit(address)
            if target.scheme or target.netloc or target.query or target.fragment:
                raise ValueError("control requests use a plain resource path")
            error = classify(verb, target.path)
            if error:
                return error
            _, action = ROUTES[target.path]
            return Exchange(200, self.actions[action](decode(verb, payload)))
        except (StaleState, Collision, ClosedLease) as exc:
            return Exchange(409, {"error": str(exc)})
        except LookupError as exc:
            return Exchange(404, {"error": str(exc)})
        except ValueError as exc:
            return Exchange(400, {"error": str(exc)})


def wire(control):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.deliver()

        def do_POST(self):
            self.deliver()

        def deliver(self):
            length_header = self.headers.get_all("Content-Length", [])
            chunks = self.headers.get("Transfer-Encoding")
            try:
                length = parse_message_length(length_header, chunks)
                data = self.rfile.read(length)
                if len(data) != length:
                    raise ValueError("incomplete request payload")
            except ValueError as exc:
                reply = Exchange(400, {"error": str(exc)})
            else:
                reply = control.exchange(self.command, self.path, data)
            self.write_reply(reply)

        def write_reply(self, reply):
            body = reply.utf8()
            self.send_response(reply.status)
            self.send_header("Content-Type", "application/json; charset=utf8")
            self.send_header("Content-Length", str(len(body)))
            if reply.status == 405:
                self.send_header("Allow", reply.value["allow"])
            self.end_headers()
            self.wfile.write(body)

    return Handler


def parse_message_length(headers, transfer):
    if transfer is not None:
        raise ValueError("transfer encoding is unsupported")
    if not headers:
        return 0
    if (
        len(headers) != 1
        or not headers[0].isascii()
        or not headers[0].isdigit()
        or len(headers[0]) > 7
    ):
        raise ValueError("content length must be one decimal value")
    length = int(headers[0])
    if length > 2 * 1024**2:
        raise ValueError("request is too large")
    return length


def listen(ledger, address, port):
    with ThreadingHTTPServer((address, port), wire(Control(ledger))) as listener:
        listener.serve_forever()

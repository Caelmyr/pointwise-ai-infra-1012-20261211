import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .control.service import listen
from .dispatch.contracts import Claim, Finish, Plan
from .dispatch.service import Dispatcher
from .ledger.service import Ledger
from .loadlab import bench, replay
from .overhead.service import run
from .sweeps.contracts import Sweep
from .timing.service import read_jsonl


def file_json(path):
    return json.loads(Path(path).read_text(encoding="utf8"))


def cli():
    argument = argparse.ArgumentParser(prog="crossload")
    argument.add_argument("--state", default="station.json")
    argument.add_argument("--samples", default="sample_data")
    commands = argument.add_subparsers(dest="command", required=True)
    for verb in ("install", "collect", "deploy"):
        commands.add_parser(verb).add_argument("file")
    commands.add_parser("demo")
    commands.add_parser("status")
    commands.add_parser("capacity")
    run_cmd = commands.add_parser("report")
    run_cmd.add_argument("experiment")
    run_cmd.add_argument("observer")
    run_cmd.add_argument("cutoff", type=int)
    run_cmd.add_argument("--earliest", type=int, default=0)
    run_cmd.add_argument("--limit", type=int, default=3,
                         help="crossover overhead limit in clock units (default 3)")
    run_cmd.add_argument("--host", action="append", default=[])
    take = commands.add_parser("claim")
    take.add_argument("job")
    take.add_argument("queue")
    take.add_argument("--host")
    done = commands.add_parser("finish")
    done.add_argument("job")
    done.add_argument("host")
    done.add_argument("plan", type=int)
    done.add_argument("result")
    commands.add_parser("bench").add_argument("--rows", type=int, default=1200)
    fuzz = commands.add_parser("fuzz")
    fuzz.add_argument("--rounds", type=int, default=10)
    fuzz.add_argument("--seed", type=int, default=320)
    serve = commands.add_parser("serve")
    serve.add_argument("--bind", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8090)
    return argument


def act(args):
    if args.command == "bench":
        if not 1 <= args.rows <= 200000:
            raise ValueError("expected a positive size up to 200000")
        return bench(args.samples, args.rows)
    if args.command == "fuzz":
        if not 1 <= args.rounds <= 500:
            raise ValueError("expected between 1 and 500 rounds")
        return replay(args.samples, args.rounds, args.seed)
    if args.command == "demo":
        with TemporaryDirectory() as temp:
            # The demo is the clean calibration shift: both machines have
            # complete dual-order evidence within the limit, so the original
            # revised-on-live plan remains valid and the vault claim succeeds.
            ledger = Ledger(Path(temp) / "demo.json")
            ledger.install(file_json(Path(args.samples) / "observer-beds.json"))
            ledger.append(
                read_jsonl(Path(args.samples) / "low-overhead-crossover.jsonl")
            )
            dispatch = Dispatcher(ledger)
            plan = Plan.read(file_json(Path(args.samples) / "live-plan.json"))
            return {
                "report": run(ledger, Sweep("b3", "revised", 50)),
                "deployed": dispatch.deploy(plan),
                "claimed": dispatch.claim(Claim("sample-job", "live", "vault")),
            }
    ledger = Ledger(args.state)
    dispatch = Dispatcher(ledger)
    if args.command == "install":
        return ledger.install(file_json(args.file))
    if args.command == "collect":
        return ledger.append(read_jsonl(args.file))
    if args.command == "deploy":
        return dispatch.deploy(Plan.read(file_json(args.file)))
    if args.command == "report":
        return run(
            ledger,
            Sweep(
                args.experiment,
                args.observer,
                args.cutoff,
                args.earliest,
                tuple(sorted(args.host)),
                args.limit,
            ),
        )
    if args.command == "claim":
        return dispatch.claim(Claim(args.job, args.queue, args.host))
    if args.command == "finish":
        return dispatch.finish(Finish(args.job, args.host, args.plan, args.result))
    if args.command == "capacity":
        return {"workers": dispatch.occupancy()}
    if args.command == "status":
        return ledger.details()
    listen(ledger, args.bind, args.port)


def main():
    parser = cli()
    try:
        result = act(parser.parse_args())
    except (ValueError, LookupError, OSError) as failure:
        parser.exit(2, json.dumps({"error": str(failure)}) + "\n")
    if result is not None:
        print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()

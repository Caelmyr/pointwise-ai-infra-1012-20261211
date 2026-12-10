#!/usr/bin/env python3
"""Reproducible Crossload shift-verification walkthrough.

Drives the README path end to end and asserts the two deliverable outcomes:

1. ``low-overhead-crossover.jsonl`` -- a dual-order, fully evidenced shift on
   both machines; the report clears both for the revised observer and both can
   take new live jobs under the shipped plan.
2. ``observer-crossover.jsonl`` replayed in a fresh station state -- the report
   distinguishes vault (balanced crossover overhead 5 > limit 3, confirmed
   disturbance) from shed (overhead 2, within limit).  The evidence gate then
   rejects a plan that would put the disturbed revised observer back on vault's
   live queue, while the verdict-driven plan routes shed -> revised/live and
   vault -> revised/isolation.  A job accepted under the pre-switch plan keeps
   its plan-1/revised credential across a real HTTP service restart and is
   finished with its original token; capacity is checked before and after.
3. The vault ``on-off`` pair is moved to the earlier ``b2`` experiment
   generation; the current ``b3`` receipt window then lacks one switch order and
   must report the vault shape as insufficient evidence rather than judging it.

Usage:
    python3 scripts/verify_shift.py [--workdir DIR]

Only the Python standard library is required; the Crossload package is taken
from ``src/`` next to this repository.
"""

import argparse
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
DATA = ROOT / "sample_data"
sys.path.insert(0, str(SRC))

from crossload.ledger.service import Ledger  # noqa: E402

ENV = {**os.environ, "PYTHONPATH": str(SRC), "PYTHONDONTWRITEBYTECODE": "1"}


class VerifyFailure(AssertionError):
    pass


def check(condition, message):
    if not condition:
        raise VerifyFailure(message)
    print(f"  PASS  {message}")


def cli(state, *args, expect_ok=True):
    """Run a Crossload CLI command against ``state`` and parse its JSON."""
    command = [
        sys.executable,
        "-m",
        "crossload",
        "--state",
        str(state),
        "--samples",
        str(DATA),
        *args,
    ]
    proc = subprocess.run(
        command, cwd=ROOT, env=ENV, text=True, capture_output=True, timeout=120
    )
    stream = proc.stdout if proc.returncode == 0 else proc.stderr
    try:
        payload = json.loads(stream.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError):
        payload = None
    if expect_ok and proc.returncode != 0:
        raise VerifyFailure(
            f"CLI failed ({proc.returncode}): {' '.join(args)}\n"
            f"stdout={proc.stdout}\nstderr={proc.stderr}"
        )
    if not expect_ok and proc.returncode == 0:
        raise VerifyFailure(
            f"CLI unexpectedly succeeded: {' '.join(args)} -> {proc.stdout}"
        )
    return proc, payload


def report_verdict(state, experiment="b3", observer="revised", cutoff=50, limit=3):
    _, report = cli(
        state, "report", experiment, observer, str(cutoff), "--limit", str(limit)
    )
    check(report is not None and "verdict" in report, "report carries the shift verdict")
    return report["verdict"], report


def verdict_host(verdict, host):
    matches = [item for item in verdict["hosts"] if item["host"] == host]
    check(len(matches) == 1, f"verdict contains exactly one {host} record")
    return matches[0]


def exact_cell(cell, expected_num, expected_den=1, label="exact value"):
    check(
        cell == {"num": expected_num, "den": expected_den},
        f"{label} is {expected_num}/{expected_den} (got {cell})",
    )


def free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


class HttpStation:
    def __init__(self, state, workdir, port):
        self.state = state
        self.port = port
        self.base = f"http://127.0.0.1:{port}"
        self.log_handle = (workdir / f"server-{port}.log").open("w", encoding="utf8")
        self.proc = None

    def start(self):
        self.proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "crossload",
                "--state",
                str(self.state),
                "serve",
                "--bind",
                "127.0.0.1",
                "--port",
                str(self.port),
            ],
            cwd=ROOT,
            env=ENV,
            stdout=self.log_handle,
            stderr=subprocess.STDOUT,
        )
        deadline = time.time() + 30
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(self.base + "/healthz", timeout=1) as reply:
                    if reply.status == 200:
                        return
            except OSError:
                if self.proc.poll() is not None:
                    raise VerifyFailure(
                        f"server exited early; see {self.log_handle.name}"
                    )
                time.sleep(0.1)
        self.stop()
        raise VerifyFailure("HTTP station did not become healthy")

    def call(self, method, path, payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        request = urllib.request.Request(
            self.base + path,
            data=data,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=15) as reply:
                return reply.status, json.loads(reply.read().decode())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode())

    def stop(self):
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=10)
        if self.log_handle is not None:
            self.log_handle.close()
            self.log_handle = None


def stage_low_overhead(workdir):
    print("\n[Stage 1] low-overhead-crossover: dual orders, both machines online")
    state = workdir / "state-a.json"
    cli(state, "install", str(DATA / "observer-beds.json"))
    _, collected = cli(state, "collect", str(DATA / "low-overhead-crossover.jsonl"))
    check(collected == {"new_runs": 8, "known_runs": 0}, "collected 8 low-overhead rows")

    verdict, report = report_verdict(state)
    for host in ("vault", "shed"):
        machine = verdict_host(verdict, host)
        check(machine["status"] == "within_limit", f"{host} verdict within_limit")
        check(machine["revised_live_allowed"] is True, f"{host} cleared for revised live")
        exact_cell(machine["overhead"], 2, 1, f"{host} balanced overhead")
        shape = machine["shapes"][0]
        check(shape["status"] == "within_limit", f"{host} shape decode within_limit")
        exact_cell(shape["directions"]["off-on"]["overhead"], 4, label=f"{host} off-on support")
        exact_cell(shape["directions"]["on-off"]["overhead"], 0, label=f"{host} on-off support")
        exact_cell(
            report["raw_modes"][host]["raw_delta"], 2, label=f"{host} raw summary preserved"
        )
    check(
        verdict["gate"]["within_limit"] == ["shed", "vault"],
        "gate clears both machines (sorted order)",
    )

    _, deployed = cli(state, "deploy", str(DATA / "live-plan.json"))
    check(deployed == {"deployment": 1, "workers": 2}, "plan 1 deployed with two workers")

    _, vault_job = cli(state, "claim", "low-vault", "live", "--host", "vault")
    check(
        (vault_job["host"], vault_job["queue"], vault_job["plan"], vault_job["observer"])
        == ("vault", "live", 1, "revised"),
        "vault takes a new live revised lease under plan 1",
    )
    _, shed_job = cli(state, "claim", "low-shed", "live", "--host", "shed")
    check(
        (shed_job["host"], shed_job["queue"], shed_job["plan"], shed_job["observer"])
        == ("shed", "live", 1, "revised"),
        "shed takes a new live revised lease under plan 1",
    )
    _, capacity = cli(state, "capacity")
    by_host = {row["host"]: row for row in capacity["workers"]}
    check(
        (by_host["vault"]["used"], by_host["vault"]["available"]) == (1, 1),
        "vault capacity shows one occupied / one free",
    )
    check(
        (by_host["shed"]["used"], by_host["shed"]["available"]) == (1, 1),
        "shed capacity shows one occupied / one free",
    )
    _, done_v = cli(state, "finish", "low-vault", "vault", "1", "complete")
    check(done_v["observer"] == "revised" and done_v["result"] == "complete",
          "vault job finishes with its revised credential")
    _, done_s = cli(state, "finish", "low-shed", "shed", "1", "complete")
    check(done_s["observer"] == "revised", "shed job finishes with its revised credential")
    _, status = cli(state, "status")
    check(status["completed_leases"] == 2, "two low-overhead jobs completed")
    return state


def stage_observer_crossover(workdir):
    print("\n[Stage 2] observer-crossover: verdict drives the new plan")
    state = workdir / "state-b.json"
    cli(state, "install", str(DATA / "observer-beds.json"))
    _, collected = cli(state, "collect", str(DATA / "observer-crossover.jsonl"))
    check(collected == {"new_runs": 8, "known_runs": 0}, "collected 8 observer-crossover rows")

    # The shift was running under the original plan; keep one job accepted
    # before the verdict-driven switch.
    _, deployed = cli(state, "deploy", str(DATA / "live-plan.json"))
    check(deployed["deployment"] == 1, "original plan 1 active before the switch")
    _, hold = cli(state, "claim", "switch-hold", "live", "--host", "vault")
    check(
        (hold["host"], hold["plan"], hold["observer"], hold["queue"])
        == ("vault", 1, "revised", "live"),
        "pre-switch job switch-hold retained on vault plan 1 / revised",
    )

    verdict, report = report_verdict(state)
    vault = verdict_host(verdict, "vault")
    shed = verdict_host(verdict, "shed")

    check(vault["status"] == "confirmed_disturbance", "vault is confirmed disturbed")
    check(vault["revised_live_blocked"] is True, "vault revised-live blocked flag set")
    exact_cell(vault["overhead"], 5, label="vault balanced crossover overhead")
    check(vault["disturbed_shapes"] == ["decode"], "vault disturbance proven on shape decode")
    vshape = vault["shapes"][0]
    check(vshape["status"] == "confirmed_disturbance", "vault decode shape confirmed")
    exact_cell(vshape["overhead"], 5, label="vault decode controlled overhead")
    exact_cell(
        vshape["directions"]["off-on"]["overhead"], 7, label="vault off-on order support"
    )
    exact_cell(
        vshape["directions"]["on-off"]["overhead"], 3, label="vault on-off order support"
    )
    check(
        vshape["directions"]["off-on"]["trials"] == 1
        and vshape["directions"]["on-off"]["trials"] == 1,
        "each vault order contributes one equal-weight crossover",
    )

    check(shed["status"] == "within_limit", "shed is within the limit")
    check(shed["revised_live_allowed"] is True, "shed cleared for revised live")
    exact_cell(shed["overhead"], 2, label="shed balanced crossover overhead")
    sshapes = shed["shapes"][0]
    exact_cell(sshapes["directions"]["off-on"]["overhead"], 4, label="shed off-on support")
    exact_cell(sshapes["directions"]["on-off"]["overhead"], 0, label="shed on-off support")

    # Both machines literally report the same enabled-mode mean 16, while the
    # paired judgment separates their observer overhead.
    exact_cell(report["raw_modes"]["vault"]["enabled"]["mean"], 16,
               label="vault enabled raw mean (the 'reports 16' observation)")
    exact_cell(report["raw_modes"]["shed"]["enabled"]["mean"], 16,
               label="shed enabled raw mean (the 'reports 16' observation)")
    exact_cell(report["raw_modes"]["vault"]["raw_delta"], 5, label="vault raw delta")
    exact_cell(report["raw_modes"]["shed"]["raw_delta"], 2, label="shed raw delta")
    check(
        verdict["gate"] == {
            "confirmed_disturbance": ["vault"],
            "within_limit": ["shed"],
            "insufficient_evidence": [],
        },
        "verdict gate lists vault blocked and shed clear",
    )

    # The judgment must take effect on the real deploy entry: a plan that keeps
    # the confirmed-disturbed revised observer on vault's live queue is refused.
    bad_plan = workdir / "bad-live-vault.json"
    bad_plan.write_text(
        json.dumps(
            {
                "number": 2,
                "workers": [
                    {"host": "vault", "queue": "live", "observer": "revised", "limit": 2},
                    {"host": "shed", "queue": "live", "observer": "revised", "limit": 2},
                ],
            }
        ),
        encoding="utf8",
    )
    proc, error = cli(state, "deploy", str(bad_plan), expect_ok=False)
    check(proc.returncode == 2, "bad live-revised plan exits non-zero")
    check(
        isinstance(error, dict)
        and "confirmed measurement disturbance" in error.get("error", "")
        and "vault" in error.get("error", ""),
        f"deploy error names the vault disturbance gate (got {error})",
    )
    _, status = cli(state, "status")
    check(status["active_plan"] == 1, "refused plan left active deployment at number 1")

    # Claim entry backstop: even while plan 1 is still active, a NEW vault live
    # claim using the judged observer is refused and creates no lease.
    proc, error = cli(state, "claim", "late-vault-job", "live", "--host", "vault",
                      expect_ok=False)
    check(proc.returncode == 2, "post-verdict vault live claim exits non-zero")
    check(
        isinstance(error, dict) and "evidence gate" in error.get("error", ""),
        f"claim error enforces the evidence gate (got {error})",
    )
    ledger = Ledger(state)
    check("late-vault-job" not in ledger.snapshot().leases,
          "blocked claim did not rent a slot or create a lease")
    check("switch-hold" in ledger.snapshot().leases,
          "pre-switch lease remains active")

    # The chosen arrangement: shed (clear) serves revised on live; vault
    # (disturbed) keeps revised only in isolation for re-verification.
    _, deployed = cli(state, "deploy", str(DATA / "shift-plan-verdicted.json"))
    check(deployed == {"deployment": 2, "workers": 2},
          "verdict-driven plan 2 deployed (shed live / vault isolation)")

    port1 = free_port()
    station = HttpStation(state, workdir, port1)
    try:
        station.start()
        print("  -- HTTP station process #1 is serving the new plan --")

        code, capacity = station.call("GET", "/dispatch/capacity")
        check(code == 200, "HTTP capacity query succeeds")
        cap = {row["host"]: row for row in capacity["workers"]}
        check(
            cap["shed"] == {
                "host": "shed", "queue": "live", "observer": "revised",
                "used": 0, "available": 2,
            },
            f"shed live capacity is 0 used / 2 free (got {cap['shed']})",
        )
        check(
            cap["vault"] == {
                "host": "vault", "queue": "isolation", "observer": "revised",
                "used": 1, "available": 1,
            },
            f"vault isolation counts the retained switch-hold slot "
            f"(got {cap['vault']})",
        )

        code, lease = station.call("POST", "/dispatch/lease", {"job": "switch-hold"})
        check(code == 200 and lease["stage"] == "active",
              "lease lookup finds switch-hold active")
        check(
            (lease["host"], lease["queue"], lease["plan"], lease["observer"])
            == ("vault", "live", 1, "revised"),
            "retained credential still names vault / live / plan 1 / revised",
        )

        code, online = station.call(
            "POST", "/dispatch/claim", {"job": "online-new", "queue": "live"}
        )
        check(code == 200, "new live claim accepted from the HTTP entry")
        check(
            (online["host"], online["queue"], online["plan"], online["observer"])
            == ("shed", "live", 2, "revised"),
            "live claim without host routes to the clear shed worker on plan 2",
        )

        code, iso = station.call(
            "POST", "/dispatch/claim",
            {"job": "iso-recheck", "queue": "isolation", "host": "vault"},
        )
        check(code == 200, "vault revised isolation claim accepted for re-check")
        check(
            (iso["host"], iso["queue"], iso["plan"], iso["observer"])
            == ("vault", "isolation", 2, "revised"),
            "isolation lease uses vault / isolation / plan 2 / revised",
        )

        # Vault now holds switch-hold (old plan) + iso-recheck (new plan):
        # the shared per-host slot limit must not double-rent across plans.
        code, full = station.call(
            "POST", "/dispatch/claim",
            {"job": "iso-third", "queue": "isolation", "host": "vault"},
        )
        check(code == 404 and "no worker available" in full["error"],
              "third vault isolation claim is rejected when slots are full")

        code, blocked_live = station.call(
            "POST", "/dispatch/claim",
            {"job": "vault-live-now", "queue": "live", "host": "vault"},
        )
        check(code == 404 and "no worker available" in blocked_live["error"],
              "vault has no live route in the new plan")

        code, capacity = station.call("GET", "/dispatch/capacity")
        cap = {row["host"]: row for row in capacity["workers"]}
        check((cap["shed"]["used"], cap["shed"]["available"]) == (1, 1),
              "shed capacity reflects online-new")
        check((cap["vault"]["used"], cap["vault"]["available"]) == (2, 0),
              "vault capacity is full from old + new leases without double rent")

        # Restart the serving process against the same state file.
        station.stop()
        print("  -- HTTP station process #1 stopped; restarting from persisted state --")
        port2 = free_port()
        station.port = port2
        station.base = f"http://127.0.0.1:{port2}"
        station.log_handle = (workdir / f"server-{port2}.log").open("w", encoding="utf8")
        station.start()

        code, capacity = station.call("GET", "/dispatch/capacity")
        cap = {row["host"]: row for row in capacity["workers"]}
        check(
            (cap["shed"]["used"], cap["shed"]["available"], cap["vault"]["used"],
             cap["vault"]["available"]) == (1, 1, 2, 0),
            "capacity survives service restart unchanged",
        )
        code, lease = station.call("POST", "/dispatch/lease", {"job": "switch-hold"})
        check(
            code == 200 and lease["stage"] == "active"
            and (lease["plan"], lease["observer"]) == (1, "revised"),
            "switch-hold credential survives restart with plan 1 / revised",
        )

        # Continuation + completion of the pre-switch work using its original
        # deployment token; the finish response reports the real observer.
        code, finished = station.call(
            "POST", "/dispatch/finish",
            {"job": "switch-hold", "host": "vault", "plan": 1, "result": "complete"},
        )
        check(code == 200, "pre-switch job finishes after restart")
        check(
            finished["host"] == "vault" and finished["plan"] == 1
            and finished["observer"] == "revised" and finished["result"] == "complete",
            "finish receipt records the actual vault/revised/plan-1 runtime",
        )
        code, lease = station.call("POST", "/dispatch/lease", {"job": "switch-hold"})
        check(code == 200 and lease["stage"] == "completed",
              "switch-hold is now visible as completed")
        code, capacity = station.call("GET", "/dispatch/capacity")
        cap = {row["host"]: row for row in capacity["workers"]}
        check((cap["vault"]["used"], cap["vault"]["available"]) == (1, 1),
              "finishing the old lease frees exactly one vault slot")

        code, done_online = station.call(
            "POST", "/dispatch/finish",
            {"job": "online-new", "host": "shed", "plan": 2, "result": "complete"},
        )
        check(code == 200 and done_online["observer"] == "revised",
              "new online job on shed completes on plan 2 revised")
        code, done_iso = station.call(
            "POST", "/dispatch/finish",
            {"job": "iso-recheck", "host": "vault", "plan": 2, "result": "complete"},
        )
        check(code == 200 and done_iso["observer"] == "revised",
              "isolation re-check job completes on plan 2 revised")
    finally:
        station.stop()

    # The stable fallback arrangement is also valid after the verdict and is
    # exercised through the CLI claim entry.  Plan 2 is already stored (the
    # verdicted arrangement), so the alternative stable routing is submitted
    # as advancing deployment number 3.
    stable3 = workdir / "shift-plan-stable-live-3.json"
    stable_doc = json.loads((DATA / "shift-plan-stable-live.json").read_text(encoding="utf8"))
    stable_doc["number"] = 3
    stable3.write_text(json.dumps(stable_doc), encoding="utf8")
    _, stable_deploy3 = cli(state, "deploy", str(stable3))
    check(stable_deploy3 == {"deployment": 3, "workers": 2},
          "stable fallback plan 3 (vault stable live / shed revised live) deployed")
    _, stable_claim = cli(state, "claim", "stable-vault-job", "live", "--host", "vault")
    check(
        (stable_claim["observer"], stable_claim["plan"]) == ("stable", 3),
        "disturbed vault can still take online work on the validated stable observer",
    )
    _, stable_done = cli(
        state, "finish", "stable-vault-job", "vault", "3", "complete"
    )
    check(stable_done["observer"] == "stable", "stable fallback job completes on stable")
    return state


def stage_earlier_generation(workdir):
    print("\n[Stage 3] vault on-off pair moved to earlier experiment generation b2")
    mutation_dir = workdir / "mutation"
    mutation_dir.mkdir(exist_ok=True)
    mutated = mutation_dir / "observer-crossover-earlier-gen.jsonl"
    changed = 0
    lines = []
    for line in (DATA / "observer-crossover.jsonl").read_text(encoding="utf8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row["host"] == "vault" and row["pair"] == "input-1":
            row["experiment"] = "b2"
            changed += 1
        lines.append(json.dumps(row, sort_keys=True))
    mutated.write_text("\n".join(lines) + "\n", encoding="utf8")
    check(changed == 2, "exactly the two vault on-off (input-1) rows were re-generalled")

    state = workdir / "state-c.json"
    cli(state, "install", str(DATA / "observer-beds.json"))
    _, collected = cli(state, "collect", str(mutated))
    check(collected["new_runs"] == 8, "mutated fixture collected with all 8 rows")

    verdict, _ = report_verdict(state, experiment="b3", limit=3)
    vault = verdict_host(verdict, "vault")
    shed = verdict_host(verdict, "shed")
    check(vault["status"] == "insufficient_evidence",
          "vault is insufficient evidence inside the b3 window")
    vshape = vault["shapes"][0]
    check(vshape["status"] == "insufficient_evidence",
          "vault decode shape cannot be judged with one order")
    check(
        any("missing_order:on-off" in reason for reason in vshape["reasons"]),
        f"shape reasons name the missing on-off order (got {vshape['reasons']})",
    )
    check(vshape["directions"]["on-off"] is None, "on-off support is absent for vault b3")
    check(
        vshape["directions"]["off-on"]["overhead"] == {"num": 7, "den": 1},
        "the surviving off-on order still shows its raw support but cannot judge alone",
    )
    check(vault["disturbed_shapes"] == [] and vault["revised_live_blocked"] is False,
          "insufficient vault is not labelled confirmed disturbance")
    check(shed["status"] == "within_limit" and shed["overhead"] == {"num": 2, "den": 1},
          "shed still judges clean from its complete dual orders")
    check(
        verdict["gate"]["insufficient_evidence"] == ["vault"],
        "gate routes vault to insufficient-evidence rather than blocked/clear",
    )

    catalog = Ledger(state).experiments()
    by_experiment = {item["experiment"]: item for item in catalog}
    check(set(by_experiment) == {"b2", "b3"}, f"catalog records b2 and b3 ({sorted(by_experiment)})")
    check(
        by_experiment["b2"]["hosts"] == ["vault"]
        and by_experiment["b2"]["last_receipt"] == 15,
        "the moved on-off pair is retained under earlier generation b2",
    )
    print("  NOTE: the current b3 receipt window intentionally cannot use b2 receipts.")
    return state


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--workdir",
        default="/tmp/crossload-shift-verify",
        help="directory for states, plans and server logs (default: %(default)s)",
    )
    args = parser.parse_args(argv)
    workdir = Path(args.workdir)
    workdir.mkdir(parents=True, exist_ok=True)

    try:
        stage_low_overhead(workdir)
        stage_observer_crossover(workdir)
        stage_earlier_generation(workdir)
    except VerifyFailure as exc:
        print(f"\nVERIFICATION FAILED: {exc}", file=sys.stderr)
        return 1
    print("\nALL SHIFT VERIFICATION STAGES PASSED")
    print(f"Artifacts and state files are under {workdir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

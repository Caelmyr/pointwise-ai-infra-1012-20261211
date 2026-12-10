# Crossload

Crossload records paired inference runs for profiling labs and keeps track of observer deployments and live job leases.

## Python 3.11

```sh
export PYTHONPATH=src
python3 -m unittest discover -s tests -v
python3 -m crossload demo
python3 -m crossload bench --rows 1200
python3 -m crossload fuzz --rounds 10
```

## Operate a lab station

The README path is `install → collect → report → deploy → claim → finish`:

```sh
export PYTHONPATH=src
STATE=/tmp/crossload.json
python3 -m crossload --state "$STATE" install sample_data/observer-beds.json
python3 -m crossload --state "$STATE" collect sample_data/low-overhead-crossover.jsonl
python3 -m crossload --state "$STATE" report b3 revised 50 --limit 3
python3 -m crossload --state "$STATE" deploy sample_data/live-plan.json
python3 -m crossload --state "$STATE" claim demo-job live --host vault
python3 -m crossload --state "$STATE" finish demo-job vault 1 complete
```

Serve HTTP with `python3 -m crossload serve`. See `docs/SPEC.md` for resource names.

## Shift evidence verdict

`report` keeps the receipt window (`cutoff` excludes equal arrivals, `--earliest`),
the declared warmup exclusion and every raw summary, and adds a `verdict` block
that judges the new observer from valid paired crossovers.

A valid crossover pairs the two phases of one run identity — same host,
experiment generation, input shape, trial pair and observer — with exactly one
phase-1 and phase-2 receipt, a legal start order, receipt before the cutoff and
usable measured laps on both trips. Within each host/shape the two switch orders
(`off-on` and `on-off`) each support an observer extra-time contrast; the shape
overhead is the equal-weight mean of the two order supports, which cancels the
shared warmup drift between the two trips without letting an order dominate from
extra receipts. A shape with both orders and overhead strictly above `--limit`
(default `3`) is `confirmed_disturbance`; one with both orders at or below the
limit is `within_limit`; anything missing an order or a usable phase is
`insufficient_evidence` with explicit reasons. Across shapes a machine is
confirmed disturbed when **any** judgeable shape exceeds the limit; another
shape or experiment generation is never borrowed to fill a gap.

### Calibration shift: both machines clear

`sample_data/low-overhead-crossover.jsonl` has complete dual orders on `vault`
and `shed`; the balanced overhead is `2/1` on both machines, so the shipped
`sample_data/live-plan.json` (revised on `live` for both, limit 2) keeps taking
online jobs on both workstations.

### Observer shift: the verdict drives the new plan

Replay `sample_data/observer-crossover.jsonl` in a fresh state:

```sh
export PYTHONPATH=src
SHIFT=/tmp/crossload-shift.json
rm -f "$SHIFT" "$SHIFT.lck"
python3 -m crossload --state "$SHIFT" install sample_data/observer-beds.json
python3 -m crossload --state "$SHIFT" collect sample_data/observer-crossover.jsonl
python3 -m crossload --state "$SHIFT" report b3 revised 50 --limit 3 \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["verdict"]["gate"])'
# {"confirmed_disturbance": ["vault"], "within_limit": ["shed"],
#  "insufficient_evidence": []}
```

Both machines show the same enabled-mode raw mean (`16`), but the paired
judgment separates them: `vault` balances order supports `+7` (off-on) and
`+3` (on-off) to overhead `5` (> 3, confirmed disturbance on shape `decode`);
`shed` balances `+4` and `0` to `2` (within limit).

The report records the verdict in the station ledger, and the deployment/claim
chain enforces it:

- A plan that assigns the confirmed-disturbed `revised` observer to `vault` on
  the `live` queue is rejected at `deploy` (exit 2 / HTTP 400), and a new
  `claim` for that route is refused as well. Existing leases are unaffected and
  still finish under their original host/plan/observer credential.
- The delivered verdict-driven plan `sample_data/shift-plan-verdicted.json`
  routes `shed → revised / live` (clear, online capacity) and
  `vault → revised / isolation` (re-verification lane). Each host appears in
  exactly one queue with one loadable observer version.
- The validated old stable observer is the other allowed choice for a
  disturbed host: `sample_data/shift-plan-stable-live.json` routes
  `vault → stable / live` together with `shed → revised / live` (deploy it
  with an advancing `number`).

### Earlier generation cannot rescue a shape

Moving the vault `on-off` pair (`pair: input-1`) to experiment `b2` puts it
outside the current `b3` receipt window. A `b3` report then sees only the
`off-on` order on vault's `decode` shape and reports
`insufficient_evidence` (`missing_order:on-off`) — the `b2` receipts stay
visible in `/station/experiments` but are never used to judge the `b3` shape.

### One-command reproducible verification

```sh
python3 scripts/verify_shift.py --workdir /tmp/crossload-verify
```

The script runs the full `install → collect → report → deploy → claim →
finish` walkthrough for both datasets in fresh states, asserts every verdict
number, exercises the gate rejection through the real CLI, starts the HTTP
station, restarts it against the same state file, verifies the retained
pre-switch lease (`vault / live / plan 1 / revised`), capacity and slot
reservation, completes that job with its original plan token, and checks the
earlier-generation mutation. It exits non-zero on the first failed assertion.
The same scenario is covered by `tests/test_verdict.py`,
`tests/test_verdict_chain.py` and `tests/test_verify_script.py`.

## Optional container

Start the station with `docker compose up --build`. The named volume retains the station state.

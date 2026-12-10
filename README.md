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

```sh
python3 -m crossload --state /tmp/crossload.json install sample_data/observer-beds.json
python3 -m crossload --state /tmp/crossload.json collect sample_data/observer-crossover.jsonl
python3 -m crossload --state /tmp/crossload.json report b3 revised 50
python3 -m crossload --state /tmp/crossload.json deploy sample_data/live-plan.json
python3 -m crossload --state /tmp/crossload.json claim demo-job live --host vault
python3 -m crossload --state /tmp/crossload.json finish demo-job vault 1 complete
```

Serve HTTP with `python3 -m crossload serve`. See `docs/SPEC.md` for resource names.

## Optional container

Start the station with `docker compose up --build`. The named volume retains the station state.

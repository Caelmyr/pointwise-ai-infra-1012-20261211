# Station file and API

An inventory has `observers` and `beds` arrays. An observer has `key`, `family`, `generation`, `rate`, and optional `flags`. A bed has `host`, `rack`, `engine`, `slots`, and the names of its `observers`.

`collect` reads one JSON object per line. A timing identifies `host`, `experiment`, `pair`, `shape`, `phase` (1 or 2), `observer` and `enabled`. It supplies the probe `start`, transport `arrived`, integer `laps`, and optional warmup count `omitted`. An experiment and pair identity can be issued again on another host. Durations are measured in one consistent local clock unit.

`report` uses `experiment`, `observer`, `cutoff`, optional `earliest`, optional `hosts`, and optional `limit` (default `3`). It includes probe coverage, absent phases and raw timing by mode and shape. Times equal to the receipt cutoff are excluded. A station can show zero valid laps for a selected machine. Quantities from nonempty laps are exact rationals in `num` and `den`.

The report additionally returns a `verdict` shift-evidence block. A valid crossover is a `Trial` whose two phases both have nonempty observed laps; same-mode pairs and empty phases are evidence gaps, not overhead samples. For each host/shape the per-pair contrast is the exact on-mean minus off-mean of observed laps; contrasts are averaged with equal weight per trial inside each switch order, and the shape overhead is the equal-weight mean of the `off-on` and `on-off` order supports. A shape is `confirmed_disturbance` when both orders exist and the balanced overhead is strictly greater than `limit`; `within_limit` when both orders exist and it is at or below `limit`; otherwise `insufficient_evidence` with `reasons` (for example `missing_order:on-off`, `empty_phase`, `unpaired:one-phase`). A host is `confirmed_disturbance` if any judgeable shape is; otherwise `within_limit` if at least one shape is judgeable; otherwise `insufficient_evidence`. The verdict is a pure function of the selected rows, so receipt ordering, packet splits and duplicate receipts leave it unchanged. Running `report` stores the host verdict per `host|observer` in the checksummed ledger state as the current shift evidence.

The deployment plan validates workers against inventory and physical slots and advances `number`. Before a plan is stored, every `live` worker whose `host|observer` record is `confirmed_disturbance` is rejected with a value error (HTTP 409 is reserved for stale/conflict states; the evidence rejection is a 400). The claim path applies the same gate to the chosen new worker; an existing job lease is returned before the gate, so credentials issued by an earlier plan keep their host, queue, plan number and observer and can finish with the original `finish` token. Isolation workers are never gated, which lets a disturbed revised observer stay in the isolation queue for re-verification; a disturbed host may instead be routed to the already validated `stable` observer on `live`. A plan still allows exactly one worker entry per host (one queue and observer per workstation per shift) and at least one live worker. Active leases are counted per host against the current worker limit, so slots occupied by pre-switch leases are not re-rented after a plan change or process restart; `GET /dispatch/capacity` reports used/available per current worker plus orphaned prior hosts.

Sample verdict-driven plans: `sample_data/shift-plan-verdicted.json` (plan 2: `shed` revised/live, `vault` revised/isolation) and `sample_data/shift-plan-stable-live.json` (plan 2 alternative: `vault` stable/live, `shed` revised/live). `scripts/verify_shift.py` replays the full calibration and observer shifts plus the earlier-generation mutation and asserts the report and claim outcomes.

An explicit deployment plan has a positive sequence `number` and `workers` entries with `host`, `queue`, `observer` and `limit`. A deployed worker occupies one queue. A claim uses `job`, `queue` and optional `host`. A finish uses `job`, `host`, `plan` and `result` (`complete` or `aborted`).

| Method | HTTP route | Request |
|---|---|---|
| GET | /station | empty |
| POST | /experiment/timings | array of timings |
| POST | /experiment/report | sweep object |
| POST | /dispatch/deploy | plan object |
| POST | /dispatch/claim | claim object |
| POST | /dispatch/finish | finish object |
| GET | /dispatch/capacity | empty |

Use GET `/station/experiments` to list recorded experiments and their receipt extents. Post `observer` to `/station/readiness` to find compatible workers. Post an optional `host` to `/dispatch/jobs` to see available lease history, or a `job` to `/dispatch/lease` to read its retained observer. The sweep response includes coverage by workload shape, phase gaps, transport delay and a hash of the exact accepted timing rows.

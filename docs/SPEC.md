# Station file and API

An inventory has `observers` and `beds` arrays. An observer has `key`, `family`, `generation`, `rate`, and optional `flags`. A bed has `host`, `rack`, `engine`, `slots`, and the names of its `observers`.

`collect` reads one JSON object per line. A timing identifies `host`, `experiment`, `pair`, `shape`, `phase` (1 or 2), `observer` and `enabled`. It supplies the probe `start`, transport `arrived`, integer `laps`, and optional warmup count `omitted`. An experiment and pair identity can be issued again on another host. Durations are measured in one consistent local clock unit.

`report` uses `experiment`, `observer`, `cutoff`, optional `earliest`, and optional `hosts`. It includes probe coverage, absent phases and raw timing by mode and shape. Times equal to the receipt cutoff are excluded. A station can show zero valid laps for a selected machine. Quantities from nonempty laps are exact rationals in `num` and `den`.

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

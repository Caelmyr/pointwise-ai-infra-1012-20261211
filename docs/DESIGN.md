# Profiling station design

The bed inventory maps installed observers and available slots for each inference worker. Timing records preserve probe phase and workload identity. The ledger folds exact retries and stores the earliest accepted transport arrival. Its checksum-protected snapshot is replaced after a successful write under a station lock, so workers can query a complete snapshot while operator updates are in flight.

The sweep selects timings for one experiment and observer before its receipt cutoff. Coverage describes which two-phase trial identifiers arrived. Mode statistics summarize the measured laps for each observer switch position. Setup laps are omitted according to each timing's declared warmup count.

The shift verdict layers a crossover judgment on top of the same selection: valid paired trials are balanced across the two switch orders with equal weight per order, producing an exact per-shape observer overhead that cancels the phase-common warmup drift. Only complete dual-order shapes are judgeable; the first shape over the limit marks its machine as confirmed disturbed. The latest verdict per host/observer is committed in the checksummed ledger and gates new live deployments and claims, while isolation re-verification and the validated stable fallback remain open. Lease identity and per-host occupancy are independent of the active plan, so jobs accepted before a switch complete under their original runtime and their slots stay reserved.

The deployment path validates a submitted plan against the installed observers and physical capacity. Updated plans apply to subsequent claims. A job acquired under an earlier plan keeps the host, plan and observer in its lease, allowing the same job to finish while the next plan is active.

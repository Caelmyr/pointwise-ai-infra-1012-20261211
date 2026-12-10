# Profiling station design

The bed inventory maps installed observers and available slots for each inference worker. Timing records preserve probe phase and workload identity. The ledger folds exact retries and stores the earliest accepted transport arrival. Its checksum-protected snapshot is replaced after a successful write under a station lock, so workers can query a complete snapshot while operator updates are in flight.

The sweep selects timings for one experiment and observer before its receipt cutoff. Coverage describes which two-phase trial identifiers arrived. Mode statistics summarize the measured laps for each observer switch position. Setup laps are omitted according to each timing's declared warmup count.

The deployment path validates a submitted plan against the installed observers and physical capacity. Updated plans apply to subsequent claims. A job acquired under an earlier plan keeps the host, plan and observer in its lease, allowing the same job to finish while the next plan is active.

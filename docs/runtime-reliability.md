# Runtime reliability and release checks

The public client coalesces same-key cache misses, caps concurrent upstream requests at four, rejects server cookies, bounds decoded JSON to 8 MiB, and uses per-phase I/O timeouts. The four named workflows have a cooperative 35-second upstream budget, including private forecasts. Budget checks prevent additional network work after exhaustion; they cannot interrupt an already-blocked synchronous DNS/socket read or CPU processing. Legacy tools do not yet have a total workflow deadline. No automatic retries or stale fallback are added.

Opt-in HEXFPL_WORKFLOW_LOGGING=1 emits fixed tool/status/duration and aggregate upstream, cache-hit and upstream-error counters, without arguments or IDs. This is diagnostic telemetry, not a complete metrics system. Benchmark actual workload before adjusting concurrency or cache policy.

The hosted process runs a local, network-free MCP initialize/list/invalid-call preflight before binding the Unix socket. It does not expose a new route or bypass mTLS. The existing external denial probe remains necessary; successful local checks do not prove a valid remote ChatGPT connection or live FPL data quality. Verify both with authorized client acceptance tests before release.

The public cache retains at most 32 MiB of sanitized serialized JSON and 256 entries (TTL plus LRU); individual entries larger than the cache budget are not retained. The bound covers cached payload bytes, not Python process RSS or in-flight decoding. Forecast season remains intentionally pinned to the provider's 2026/27 model; review season compatibility before a future season rollover.

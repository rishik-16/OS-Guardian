# OS Guardian Incident Report

Window: `16:16:06` -> `16:17:01`  |  14 events logged.

## Summary
- predictive_throttle: 5
- throttle: 5
- group_created: 2
- daemon_start: 1
- daemon_stop: 1

## Timeline
- `16:16:06` Registered group **web-api** (role=latency_sensitive, weight=100).
- `16:16:06` Registered group **batch-etl** (role=batch, weight=100).
- `16:16:06` Governor daemon started (interval=0.5s).
- `16:16:21` Pre-emptively throttled **batch-etl**: forecast pressure on web-api was 9.38% (above threshold), new quota 2.865 cores.
- `16:16:22` Throttled **batch-etl**: web-api pressure was 7.77%, new quota 2.69 cores.
- `16:16:22` Pre-emptively throttled **batch-etl**: forecast pressure on web-api was 10.67% (above threshold), new quota 2.286 cores.
- `16:16:22` Throttled **batch-etl**: web-api pressure was 8.53%, new quota 2.076 cores.
- `16:16:22` Pre-emptively throttled **batch-etl**: forecast pressure on web-api was 11.65% (above threshold), new quota 1.764 cores.
- `16:16:23` Throttled **batch-etl**: web-api pressure was 9.26%, new quota 1.518 cores.
- `16:16:23` Pre-emptively throttled **batch-etl**: forecast pressure on web-api was 12.22% (above threshold), new quota 1.29 cores.
- `16:16:23` Throttled **batch-etl**: web-api pressure was 9.95%, new quota 1.011 cores.
- `16:16:23` Pre-emptively throttled **batch-etl**: forecast pressure on web-api was 12.76% (above threshold), new quota 0.86 cores.
- `16:16:24` Throttled **batch-etl**: web-api pressure was 10.61%, new quota 0.56 cores.
- `16:17:01` Governor daemon stopped.

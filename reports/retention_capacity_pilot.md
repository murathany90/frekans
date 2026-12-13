# Retention capacity pilot — 2026-12-13

Reference data: commit `6d2b00b13f9ab6790ba5c39d82c5f8beb7f1c389`, both sources on 2026-12-07.

Read the actual little-endian daily binary and existing minute summaries. For each minute, calculate signed int32 sum of valid encoded samples, int16 minimum, int16 maximum, uint16 count (10 bytes). Missing values are represented by count zero; min/max are ignored in that case. The mean is reconstructed from the integer sum divided by count and the existing 10,000 scale. This preserves the quantized one-second samples and derived numerical precision.

| Source | Minutes | Original JSON bytes | Minified JSON bytes | Proposed binary bytes | Max mean error (Hz) | Min/max/count mismatches |
|---|---:|---:|---:|---:|---:|---:|
| TEİAŞ | 1440 | 194179 | 142252 | 14400 | 7.11e-15 | 0 |
| Netztransparenz | 1440 | 194612 | 142705 | 14400 | 7.11e-15 | 0 |

This is a two-day-source arithmetic/size pilot, not a new archive format or browser benchmark. The existing JSON remains in production; no archive migration, source download or data removal was performed. Binary summary format headers, versioning, loader compatibility, DST and browser timing must be tested before adoption.

Baseline Pages CI build: 771,225,075 bytes. At 650,000 bytes/day, unmitigated remaining capacity to 850 MiB is about 184 days. Actual future size depends on source publication, qualifying retention blocks, leap days and non-data assets. The retention planner never automatically deletes newer data to stay below the limit.

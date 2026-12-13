# Changelog

This log begins with a documented baseline; it does not imply earlier version tags or a stable release certification.

## Unreleased — analysis and data integrity

- Hardened TEİAŞ CSV schema recognition and kept existing days when a new source revision contains fewer measurements.
- Isolated Netztransparenz validation by day. Routine runs consult the official inventory before downloading ZIPs, with periodic and manual revision checks.
- Validated live-series parameters and bounded GridRadar delta queries. Electrical time deviation now lowers confidence for long gaps and separates imputed seconds from measured coverage.
- Added four independent damping estimators, support checks for paired statistics and a consistent phase convention. Multi-day Welch PSD and spectrogram calculations preserve calendar gaps.
- Repaired 361 TEİAŞ days from hash-matched originals. Replaced 1,083 erroneous samples and restored 2,167 missing measurements, including a verified 48.959 Hz excursion.
- Preserved the 23-hour and 25-hour Berlin days during UTC alignment, counted missing days in monthly coverage, and made archive indexes and status work across year boundaries.
- Retained delayed GridRadar samples and revisions, bounded live raw caches, and reduced redundant polling and status processing.
- Reduced the Pages build size by compacting JSON summaries in the publication copy. Stored measurements and summary values are preserved.
- Added accessible, responsive chart controls and an analysis report with PDF printing, JSON and CSV. Frontend CI builds the site once and runs the browser and numerical regression suites.

## Unreleased — repository documentation

- English-first README and preserved Turkish technical reference.
- Added optimized desktop regional and mobile daily interface captures to both language guides.
- Documented the implemented damping choices, multi-day spectral gap handling, UTC/DST alignment, coverage-aware monthly electrical time deviation, year-indexed data pipeline, delayed live-feed behavior, accessibility support and browser report exports.
- Reworked the README static contract to check the English guide and Turkish reference against documented capabilities and tracked screenshot assets.
- Contribution and vulnerability-reporting guidance.
- Clear source attribution, data-rights boundaries, architecture and test entry points.

No application, workflow, data archive or analysis algorithm changes are included in this documentation update.

## Baseline — 2026-12-13

Reference: [e7185936](https://github.com/murathany90/frekans/commit/e71859363e84ffc968b8aec1b9dd71218be62ecd).

Existing capabilities documented at this baseline: browser-based daily frequency comparison and analysis, regional views, data quality and reports, automated historical updates, and a delayed GridRadar view. See the [commit history](https://github.com/murathany90/frekans/commits/main/) for individual changes. This entry records the observed baseline rather than inventing a retrospective release.

### Retention and update safety (unreleased)

- Preserve validated TEİAŞ days on mixed-success runs; keep partial source alerts open.
- Retry incomplete automatic Netztransparenz days and report their coverage separately.
- Add guarded, calendar-based retention plans, persisted cutoff and Pages capacity forecasts without external storage.
- Skip heartbeat-only Pages builds when the deployed commit can be verified.
- Preserve daily source failure status during historical maintenance, require fresh recovery evidence before closing alerts, and restrict Pages publication to main.

- Require fresh (48-hour) source health before retention, preserve live health during explicit historical ranges and cache-only checks, and report blocked retirement dates.

## Unreleased — analysis performance, scientific & UI release engineering

- Increased the bounded decoded source-day LRU budget to 64 entries / 32 MiB; versioned daily binary/meta HTTP requests with per-day `sha256` tokens, parallelized independent fetches, added subscriber-counted in-flight deduplication, and eliminated unrelated source downloads on single-source analyses.
- Decoupled Analysis Lab state from Daily Comparison (`state.dailyCurrent` vs `state.analysis.current`), skipped display interpolation during analysis-only reads, offloaded RoCoF detection to the persistent Web Worker, reused memoized `Intl` formatters, removed duplicate spectrogram matrix storage and stats tuple allocations, lazily initialized ECharts and report previews, and stopped TR/EN language switches from re-triggering `runAnalysisLab()`.
- Corrected scientific semantics across all 10 analyses: zero-centered `diff` (`TR−CE`) and half-scale `differential` (`(TR−CE)/2` with exact `−6.0206 dB` PSD ratio), independent non-overlapping dual-series `both` across statistics, Welch PSD, spectrogram, oscillation candidates (including custom hours offset), daily trend, quality, band violations, and RoCoF, signed RoCoF extrema, negative correlation classification, and common cross-spectrum reuse for coherence/cross-PSD.
- Preserved calendar range endpoints and internal gaps across trend presets and multi-day aggregations, merged midnight-crossing quality/violation events accurately, refined Analysis Lab KPI cards (`<= 4` primary KPIs, collapsed secondary details, uncluttered charts), hardened CSV formula-injection neutralization and export sanitization, updated 48h source-health gating, Live Worker CORS/window validation, and main-only CI deployment guards.
- Verified with Python pytest, NumPy/SciPy differential checks, Node static/scientific regressions, all 20 Playwright frontend specs, 10-analysis E2E acceptance, 3-version Chromium benchmarks (`c19a38ba` vs `259fcd38` vs release), and Live Worker Vitest/TypeScript checks.

### PFK/FCR simulation (feature branch)
- Add BESS and zero-deadband conventional historical replay, native source days, SOC/headroom limits, hourly required SOC and optional bounded reserve scan.
- Add compact inputs, linked UTC plots, local-hour results, full on-demand CSV/JSON, deterministic regression and targeted browser test. No historical data, retention, cron or live Worker configuration changes.

### PFK v2 — SOC recovery and reserve readiness
- Add optional SOC recovery (10% deadband / 20% supporting direction), 15-minute readiness and separate 1.25 usable AC energy screen; preserve default replay and conventional zero deadband.
- Add BESS hourly model classification, four compact KPI cards, adaptive raw-second zoom and exact timestamp tooltips, complete hourly PDF and expanded full exports.
- Add deterministic edge tests and reproducible archive-based acceptance. No archive, retention, cron or live Worker configuration changes.

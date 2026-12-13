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

## Unreleased — targeted post-merge analysis fixes

- Increased the bounded decoded source-day LRU budget; versioned daily binary/meta HTTP requests and parallelized independent day fetches.
- Reused the trend date formatter and used measured rather than display-interpolated trend input.
- Corrected differential-mode scaling, signed RoCoF extrema and negative correlation classification; reused cross spectra for coherence and cross PSD.
- Selected spectrogram region KPIs numerically, counted significant window centers per hour, and separated raw coverage, accepted-window ratio and accepted-window validity.
- Used current date and actual successful source-check timestamps for source health; restricted production Worker deployment to main and fail explicitly when credentials are missing.
- Added targeted regression checks. Full browser/performance acceptance and independent dual-series rendering remain pending.

- Separated lightweight analysis contexts from daily-report summaries; single-source analyses no longer fetch the unrelated archive. Preserved explicit range endpoints and internal gaps in trend presets. Independent quality, violation and RoCoF dual-source selection accepts non-overlapping days. Updated the static coherence contract and added cache/calendar regressions.

<p align="center">
  <a href="https://gridfreq.com/"><img src="assets/brand/gridfreq-logo-horizontal.svg" width="260" alt="GridFreq"></a>
</p>

# GridFreq

**Open-source power grid frequency analytics for Türkiye and Continental Europe.**

Explore real-world, one-second historical frequency measurements, compare aligned time series, and investigate power-system frequency quality in a browser. GridFreq combines transparent signal-processing methods, automated data pipelines and interactive visualizations for research, education and engineering exploration.

[**Open GridFreq ↗**](https://gridfreq.com/) · [Türkçe dokümantasyon](README.tr.md) · [Contributing](CONTRIBUTING.md)

[![MIT License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Frontend tests](https://github.com/murathany90/frekans/actions/workflows/frontend_tests.yml/badge.svg?branch=main)](https://github.com/murathany90/frekans/actions/workflows/frontend_tests.yml)
[![Data validation](https://github.com/murathany90/frekans/actions/workflows/validate_data.yml/badge.svg?branch=main)](https://github.com/murathany90/frekans/actions/workflows/validate_data.yml)
[![TEİAŞ updates](https://github.com/murathany90/frekans/actions/workflows/teias_daily_update.yml/badge.svg?branch=main)](https://github.com/murathany90/frekans/actions/workflows/teias_daily_update.yml)
[![Netztransparenz updates](https://github.com/murathany90/frekans/actions/workflows/netztransparenz_daily_update.yml/badge.svg?branch=main)](https://github.com/murathany90/frekans/actions/workflows/netztransparenz_daily_update.yml)

[![GridFreq project identity and social preview](assets/brand/gridfreq-social-card.png)](https://gridfreq.com/)

*Project social preview from the existing brand assets, not a captured application screenshot. Explore the live interfaces: [Regions](https://gridfreq.com/#/regions?country=TR) or [open the application](https://gridfreq.com/).*

### Interface examples

These are Chromium browser captures of the Turkish interface at desktop and mobile widths.

| Regional comparison | Daily view on mobile |
| --- | --- |
| ![GridFreq regional comparison view at desktop width](docs/screenshots/gridfreq-regional-comparison.webp) | ![GridFreq daily frequency view at mobile width](docs/screenshots/gridfreq-daily-mobile.webp) |

## Why GridFreq?

Power-system frequency reflects the balance between generation and demand. Accessing historical measurements, aligning source time zones and reproducing scientific analyses can require substantial preparation. GridFreq brings these tasks together in a publicly accessible tool, with inspectable source code, explicit data provenance and browser-based analysis. Türkiye and Continental Europe normally participate in the same synchronous area; comparisons are between measurement series, not necessarily independent grids.

The project is intended to help developers, students and researchers explore frequency quality and signal-processing workflows. It is an independent project, not an official transmission system operator (TSO) product, operational control tool or certified measurement system. Technical relevance is not a claim of institutional adoption.

## Capabilities

| Workspace | What it provides |
| --- | --- |
| Frequency regions | Interactive regional map, source status and electrical time deviation |
| Daily frequency | Source selection, UTC/local/manual alignment, frequency difference, min/max envelope and hourly metrics |
| Analysis laboratory | Data coverage, basic statistics, band violations, rate of change of frequency (RoCoF), Welch PSD, spectrogram, oscillation candidates, cross-correlation, coherence and phase, daily trends |
| Live frequency | Delayed Continental Europe measurements via GridRadar, with status and bounded history |
| Reports | Browser-generated report preview, JSON and event CSV export, PDF/print workflow |
| Data | Source health, archive dates, quality information and manual CSV import |

The interface supports Turkish and English. Features above describe the current published code, not pending development branches.

## Data sources and coverage

| Source | Role | Archive / resolution |
| --- | --- | --- |
| TEİAŞ | Historical Türkiye frequency | Daily archive, normalized to 1-second samples |
| Netztransparenz | Historical Continental Europe frequency | Daily archive, normalized to 1-second samples |
| GridRadar | Live/delayed Continental Europe view | 1-second source metric, approximately 15-minute delay; bounded access |

The [data manifest](data/manifest.json) is the authoritative catalog. The baseline snapshot (13 December 2026, data commit [e7185936](https://github.com/murathany90/frekans/commit/e71859363e84ffc968b8aec1b9dd71218be62ecd)) lists 1,070 TEİAŞ days from 2024-01-01 through 2026-12-08 and 1,076 Netztransparenz days from 2024-01-01 through 2026-12-11. These are cataloged days, not a guarantee of complete measurements. Publication delays and missing intervals are possible.

The static archive is distinct from the live GridRadar feed. Raw third-party CSV/ZIP files are not intended for repository or Pages publication. See [source notes](docs/veri_kaynaklari.md) and [data quality methodology](docs/veri_kalitesi_metodolojisi.md).

## Scientific methods and limitations

- Frequency deviation is evaluated relative to 50 Hz. Electrical time deviation uses the integral of (f − 50 Hz) / 50 Hz over observed time.
- Basic statistics, band violations and RoCoF support frequency-quality exploration; thresholds and measurement validity are distinct concepts.
- Welch PSD and spectrograms explore spectral content; cross-correlation and coherence require paired, aligned series.
- At 1-second sampling, the theoretical Nyquist frequency is 0.5 Hz. Sub-second RoCoF, exact disturbance location, generation loss and system inertia cannot be established from these measurements alone.
- Missing measurements, source delay, timestamp differences, measurement resolution and historical parsing limitations must be considered before interpreting extremes or oscillations. Do not treat the current implementation as independently certified.

### Sampling, alignment and multi-day spectra

The archived daily arrays represent elapsed one-second samples: normally 86,400 slots per day, with missing or invalid seconds kept as missing values. Netztransparenz source days are indexed in Europe/Berlin local time, including the 23-hour and 25-hour daylight-saving transitions; comparisons can use UTC alignment, same-local-time alignment or a manual offset. A display or resampling choice does not create additional measurement resolution.

Welch PSD and short-time Fourier transform (STFT) spectrogram analyses process available day blocks over a selected date range. Calendar gaps and missing samples remain visible to coverage and segment-validity checks; separate days are not joined across an absent day to invent continuous observations. Interpret spectral results with the selected sample interval, Nyquist limit, valid-segment coverage and source quality in view.

Oscillation damping estimates provide four selectable methods: envelope regression, logarithmic decrement, damped-sinusoid fit and Matrix Pencil (single mode). Each is an estimate from the selected data and is subject to the event window, gaps and signal quality.

Electrical time deviation is calculated from observed frequency samples relative to 50 Hz. The latest-month view enumerates the calendar month through the selected latest date, reports coverage against expected daily seconds, and does not treat a missing day or sample as a nominal 50 Hz observation. Large gaps lower coverage and confidence.

### Data handling and interface

The daily pipeline normalizes source timestamps, writes per-day binary and summary files, then rebuilds source-year indexes, yearly manifest shards and the summary manifest. Month and year boundaries are handled as separate calendar segments; unpublished periods are not assumed to be source failures. The live GridRadar view is a delayed, bounded feed: the worker merges late-arriving samples into retained history and the interface labels measurement age rather than presenting the feed as instantaneous.

The interface provides Turkish and English labels, keyboard-operable tab and calendar controls, accessible names for compact mobile buttons, focus handling for dialogs, and responsive daily controls. The Reports workspace creates an analysis preview in the browser, with JSON report export, event CSV export and a print-to-PDF workflow.

## Architecture

```mermaid
flowchart LR
    T[TEİAŞ] --> P[Python normalization and validation]
    N[Netztransparenz] --> P
    P --> D[Daily binary archive and JSON summaries]
    D --> W[GitHub Pages web application]
    G[GridRadar] --> C[Cloudflare Worker and SQLite Durable Object]
    C --> W
    W --> A[JavaScript analysis and Web Worker]
    A --> V[Charts and reports]
```

| Component | Location |
| --- | --- |
| Static application | [frekans_rapor_v1.html](frekans_rapor_v1.html) |
| Analysis engine / worker | [assets/analysis-core.mjs](assets/analysis-core.mjs), [assets/analysis-worker.mjs](assets/analysis-worker.mjs) |
| Regional calculations | [assets/frequency-regions.mjs](assets/frequency-regions.mjs) |
| Data processing | [scripts/](scripts/) |
| Live data adapter | [live-frequency-worker/](live-frequency-worker/) |
| Data catalog | [data/manifest.json](data/manifest.json) |
| Automated checks | [tests/](tests/), [.github/workflows/](.github/workflows/) |

Daily measurements use little-endian int16 encoding relative to 50 Hz, with scale 10,000 and missing sentinel −32768. Minute/hour summaries and metadata accompany binary files. The frontend does not need direct access to source credentials. GitHub Actions handles historical collection, normalization, validation and Pages publication.

## Quick start

Use the hosted application for the fastest start. To serve the existing repository locally, install Git and Python 3.12 (the CI reference version):

```sh
git clone https://github.com/murathany90/frekans.git
cd frekans
python -m http.server 8080
```

Open [http://127.0.0.1:8080/frekans_rapor_v1.html](http://127.0.0.1:8080/frekans_rapor_v1.html). The repository includes historical binary archives; a full clone can be sizable. No live-source token is required for local historical analysis. Live source access may depend on the hosted service and its terms.

For data-processing development:

```sh
python -m pip install -r scripts/requirements.txt
python -m pytest tests
node tests/readme_documentation_static.mjs
node tests/synthetic_signal_analysis.mjs
node tests/spectral_methods.mjs
python scripts/validate_frequency.py
python scripts/build_site.py
```

Node.js is needed for JavaScript tests; Python test dependencies and Playwright installation may be required. See [the existing Turkish technical reference](README.tr.md#testler) for the full test commands and workflow definitions for exact CI dependencies.

## Reliability and maintenance

The TEİAŞ archive repair matched 361 source files to their recorded hashes. See the [repair log](reports/teias_legacy_repair.csv) and the [15-day UTC comparison](reports/real_data_acceptance.csv) for measured results. To regenerate the comparison, install NumPy and SciPy and run `python scripts/verify_archive_acceptance.py`.

The public [commit history](https://github.com/murathany90/frekans/commits/main/) and [Actions history](https://github.com/murathany90/frekans/actions) document maintenance and automated source updates. A successful workflow does not by itself establish data freshness, full test coverage or scientific correctness. The source-health view distinguishes availability and delayed publication.

Maintained by the repository owner, [murathany90](https://github.com/murathany90). Review the [contribution guide](CONTRIBUTING.md) for issue reporting and proposed changes, and [security guidance](SECURITY.md) for sensitive reports.

## Roadmap

Areas for further work include source quality and time-zone robustness, independent scientific reference tests, performance of long-range analysis and accessible visualization. These are proposed directions, not promises or released functionality.

## License and data usage

GridFreq application code is available under the [MIT License](LICENSE). **The code license does not grant rights to third-party source data.** TEİAŞ, Netztransparenz, GridRadar, ENTSO-E and other source providers retain their own applicable terms. Review the relevant terms before redistribution or use.

GridRadar live data is presented for personal, non-commercial and unfunded academic research viewing; commercial or professional use requires appropriate prior permission from GridRadar. The live view is not a bulk data export service.

## Documentation

- [Full Turkish technical documentation](README.tr.md)
- [Data architecture](docs/veri_mimarisi.md)
- [Data sources](docs/veri_kaynaklari.md)
- [GridRadar setup](GRIDRADAR_LIVE_FREQUENCY_SETUP.md)
- [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md)

<details>
<summary>Türkçe teknik başvuru — Technical reference in Turkish</summary>

Türkiye ve Kıta Avrupası Şebeke Frekansı Analiz Platformu

Ana canlı uygulama: https://gridfreq.com/

GitHub Pages custom domain: `gridfreq.com`. Ayrıntılı dokümantasyon: [README.tr.md](README.tr.md).

## Uygulama Sekmeleri ve Kullanım Akışı

Türkiye · TEİAŞ ve Kıta Avrupası · Netztransparenz günlük kaynakları ayrı tutulur. Canlı Frekans, Günlük, Analiz, Raporlar ve Veri sekmeleri bulunur. Tarihsel/Günlük Kıta Avrupası verisi Netztransparenz; canlı/gecikmeli Kıta Avrupası verisi GridRadar üzerinden gelir. GridRadar metriği `frequency-ucte-median-1s`, 1 saniye kaynak çözünürlüğü ve yaklaşık 15 dakika gecikme ile sunulur. Ana son 24 saatlik görünüm dakika özetini kullanır; Cloudflare Worker + SQLite Durable Object, 24 saatlik döner veri tamponu ve 60 saniyelik frontend yenileme ile çalışır.

## Grafik Yapısı

Günlük grafik, Türkiye + Kıta Avrupası ve Türkiye − Kıta Avrupası serilerini, Fark bileşeni ve min/maks zarflarını sunar. Türkiye–Kıta Avrupası saat farkı ayarlanabilir. Saatlik metrik etiketleri Kıta Avrupası Ortalama, Kıta Avrupası Ort. |Δf|, Kıta Avrupası min ve Kıta Avrupası maks şeklindedir. Kaynak etiketleri Kıta Avrupası (Netztransparenz) / Continental Europe (Netztransparenz) olarak kullanılır.

## Analiz Laboratuvarı

Veri kapsamı, temel istatistikler, bant ihlali, RoCoF, Welch PSD, Spektrogram, Osilasyon adayı, Çapraz korelasyon, Koherens ve faz ile günlük trend analizleri bulunur.

## Otomatik İndirme Süreçleri

### TEİAŞ otomatik güncelleme

`scripts/fetch_teias.py` günlük kaynak güncellemesini yönetir.

### Netztransparenz otomatik güncelleme

`scripts/fetch_netztransparenz.py` ve `scripts/netztransparenz_client.py` kullanılır. OAuth token check ve `official_zip` kaynak yöntemi, kaynak durumuna göre değerlendirilir.

## Veri Şeması ve Optimize Dosya Yapısı

Günlük `.frequency.i16`, `minute.json`, `hourly.json`, `meta.json` ve `manifest-summary.json` dosyaları veri kataloğunun parçasıdır.

## GitHub Actions ve Yayın Akışı

Fallback adresi https://murathany90.github.io/frekans/; ana domain gridfreq.com, www.gridfreq.com yönlendirmesi DNS ve Pages üzerinden sağlanır. Settings > Pages > Custom domain ve Enforce HTTPS ayarları kullanılır. DNS yönetimi TürkTicaret panelindedir; DNS doğrulama tokenları repoda tutulmaz. `assets/brand/` GridFreq SVG logo ve ikonlarını içerir. `site.webmanifest` mobil manifesttir.

## Lisans

Uygulama kodu MIT lisansı altındadır; MIT lisansı veri kaynaklarının kullanım haklarını kapsamaz. GridRadar: Veriler yalnızca kişisel, ticari olmayan ve fonlanmamış akademik araştırma amaçlarıyla görüntülenmek üzere sunulur. Ticari veya profesyonel kullanım için GridRadar’dan uygun izin alınmalıdır.

</details>

## Archive retention and Pages capacity

Historical maintenance preserves daily source health. Pages publication runs on main, and issue recovery requires a fresh successful source check.

The active archive stays on GitHub Pages, with a three-calendar-year rolling window beginning in 2027. Each contiguous 10-day block of new data must qualify for **both** sources (at least 98% observed seconds, quality score ≥95, non-critical status, consistent binary counts); incomplete blocks pause retirement. The last block of each year may be shorter. The cutoff is exclusive for deletion and persisted in `data/retention.json` once applied. `python scripts/retention_manager.py` is a read-only plan; automated apply is restricted to successful main data workflows. Old Git commits retain their history. No external archive storage is used.

Run `python scripts/pages_capacity.py` after building `dist` for measured size and planning forecasts. The 850 MiB publication guard remains in place. A source outage can delay retirement and increase size; capacity warnings do not authorize deleting newer data.

Retention also requires both sources to have a successful check within the preceding 48 hours. Historical date-range maintenance and local-cache-only checks cannot attest current source recovery. The plan reports the first blocked source/date and health blockers; no later block bypasses a missing day.

### Analysis performance, scientific accuracy and release hardening

- Decoupled Analysis Lab state from Daily Comparison (`state.dailyCurrent` vs `state.analysis.current`) and skipped display interpolation in analysis-only context reads.
- Increased decoded source-day cache budget to 64 source-days / 32 MiB, added per-day `sha256` cache-key versioning and subscriber-safe in-flight request deduplication, eliminated cross-source downloads on single-source runs, and shared cached series across regional calculations.
- Moved RoCoF event detection to the persistent Web Worker alongside spectral/trend/damping pipelines, reused cached `Intl` formatters, avoided tuple/matrix duplication, lazily initialized ECharts instances and report previews, and eliminated blocking main-thread recalculation on TR/EN switches.
- Enforced consistent source semantics across all ten analyses: zero-centered `diff` (`TR−CE`) and half-scale `differential` (`(TR−CE)/2`, `−6.0206 dB` PSD ratio), independent dual-series `both` on statistics, Welch PSD, spectrogram, oscillation candidates, trend, band violations, quality and RoCoF without forcing paired overlap, and paired-only support reserved for cross-correlation and coherence.
- Hardened CSV formula-injection neutralization, timezone-aware DST/calendar gap preservation, 48-hour source-health checks, Live Worker CORS/bounded-window validation, and main-only CI production deploys.

### FCR / PFK simulation (engineering replay)

The PFK analysis uses native 1-second TR/CE archive days, separately for each source (Berlin DST days retain 23/25 hours). BESS inputs: rated MW, nominal MWh, symmetric reserve MW and initial SOC. Conventional inputs: rated MW, reserve, base MW and minimum generation. The Turkish reference model uses 50 Hz, saturation at ±200 mHz, KPR = reserve/0.2, default time constant 7.5 s; BESS deadband ±10 mHz, conventional deadband 0 mHz (test reference). The default BESS model is lossless, SOC 5–95%, zero base power; optional efficiencies and a bounded reserve scan are in advanced settings. This is historical open-loop replay, not measured plant performance, official prequalification or CE-specific regulatory compliance. Missing data invalidates subsequent BESS state; partial results are marked. Conventional replay restarts reference state after a gap. Hourly required SOC is an engineering estimate from cumulative requested energy, not an official SOC methodology. A reserve scan reports only the highest successful *tested* reserve for this history and initial state. Range limit: 31 calendar days. Summary PDF/CSV/JSON and on-demand one-second CSV/JSON are available. Time plots use UTC; hourly tables use source local time with offset. Sources: [Turkish Grid Code amendment, 13 July 2023](https://www.resmigazete.gov.tr/eskiler/2023/07/20230713-3.htm); [TEİAŞ PFK test templates](https://www.teias.gov.tr/duyurular/primer-frekans-kontrol-hizmeti-tutanak-ve-rapor-formatlari). The default time constant and energy integration are model assumptions.

#### PFK v2 — reserve readiness and SOC management

BESS recovery modes: off (default, legacy replay), deadband (up to 10% of reserve), and combined (deadband plus up to 20% extra frequency-supporting power). Target SOC 50%, tolerance 1 percentage point by default. Primary activation and recovery are separately integrated; net power is checked against asymmetric tolerance. The 15-minute readiness calculation uses start-of-second stored energy, zero base power and interruptible recovery. It is separate from historical activation delivery. The 1.25 MWh/MW screen uses usable AC discharge energy across SOC limits assuming all available capacity is allocated to PFK; it does not establish measured capacity, official compliance or the five-pulse test outcome. Hourly classifications use the 10% / 50% thresholds for fully simulated BESS hours; partial hours are unknown. Required hourly SOC remains a no-recovery historical reference. CE replay still uses the Turkish reference, not a CE-specific certification. Source: [TEİAŞ technical criteria, Article 7 and Annexes 1–2](https://webim.teias.gov.tr/file/70ddcfe5-9018-43f3-b708-4c69399a18a6). Full exports include recovery, net power, energy, readiness, tolerance and validity; readiness is start-of-second and SOC end-of-second. Constraint flags: 1 missing measurement, 2 unknown state after a gap, 4 primary power constrained. Zoom to one hour or less for raw samples. PDF includes all hours with per-day/source grouping. Reproducible real-data check: `node tests/pfk_real_data_acceptance.mjs` with a running local HTTP server.

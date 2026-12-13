# GridFreq Astra continuation

- Base commit is `e71859363e84ffc968b8aec1b9dd71218be62ecd`. Branch is `develop/gridfreq-astra-scientific-ui-enhancement`. The worktree is `~/.codex/worktrees/astra63/frekans`.
- Commits `339ce9a8`, `257fc733`, `38044a7a` and `3e0d2ea7` capture the live worker, analysis core, data pipeline and browser integration. Merge `f4e81f18` includes the English-first documentation from `c19a38bad`.
- GitHub run [49130026281](https://github.com/murathany90/frekans/actions/runs/49130026281) stopped in the static suite because ReportLab was missing. Frontend CI now installs the project's Python dependencies and NumPy/SciPy before running the checks.
- [The historical repair report](reports/teias_legacy_repair.csv) records 361 hash-matched repairs, 1,083 replaced erroneous observations and 2,167 restored missing observations. The extra observation was 48.959 Hz on 2024-11-12. Day packages and archive indexes were rebuilt, and both affected years were checked in Chromium.
- [The real-data acceptance summary](reports/real_data_acceptance.csv) covers 15 common UTC days from 2026-11-24 to 2026-12-08. Fourteen days had 86,400 paired seconds and the last day had 75,600. Daily Pearson correlations ranged from 0.9083 to 0.9613.
- Local verification passed 64 Python tests including four NumPy/SciPy checks, 35 Node scripts, 20 Playwright scripts, 29 Vitest tests, TypeScript, the Wrangler dry run and the Pages build. Archive validation reported zero errors and three pre-existing excluded days in May 2026.
- The archive repair is commit `1bd3c27e`. The [branch Actions view](https://github.com/murathany90/frekans/actions?query=branch%3Adevelop%2Fgridfreq-astra-scientific-ui-enhancement) tracks remote CI.
- The archived daily summaries retain their on-disk format. The Pages build removes JSON formatting whitespace from its staging copies and CI checks the existing size threshold.
- The source checkout has its own user changes and a stale Codex ref. Use the isolated worktree and check GitHub main separately. Keep the deployed site and the draft baseline release unchanged.

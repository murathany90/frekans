# Contributing to GridFreq

[Project README](README.md) · [Türkçe](README.tr.md)

Contributions that improve scientific reliability, accessibility, documentation and reproducible data processing are welcome.

## Before opening a change

- Check existing issues and describe the problem with the source, date/time zone, expected result and observed result. For UI issues include browser/device details and a screenshot if useful.
- For scientific changes provide the equation, assumptions, units, sample interval and a reproducible fixture or independent reference.
- Do not include source credentials, private operational records or third-party data without permission. Use small synthetic fixtures when possible.

## Local development

```sh
git clone https://github.com/murathany90/frekans.git
cd frekans
python -m pip install -r scripts/requirements.txt
python -m http.server 8080
```

Open http://127.0.0.1:8080/frekans_rapor_v1.html. Node.js is needed for JavaScript tests. Consult [README.tr.md](README.tr.md) and [.github/workflows](.github/workflows/) for full dependencies and test commands.

Run relevant tests, for example:

```sh
python -m pytest tests
node tests/synthetic_signal_analysis.mjs
node tests/spectral_methods.mjs
node tests/readme_documentation_static.mjs
```

For data changes also run `python scripts/validate_frequency.py`. For visual changes include browser validation. Report tests that were not run.

## Pull requests

Fork the repository, create a focused branch and open a pull request describing what changed, why, and how it was verified. Keep unrelated archive updates out of code changes. Do not commit raw downloads, credentials, generated site output or large test artifacts. Preserve source attribution, missing-data semantics and the Turkish/English interface. Discuss major architectural or scientific changes before undertaking them.

Application code is MIT-licensed; contributions must respect existing code and third-party data rights. See [LICENSE](LICENSE) and the [data usage notes](README.md#license-and-data-usage).

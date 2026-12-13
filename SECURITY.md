# Security

GridFreq separates the static historical-data frontend from its live-data service. The repository must not contain source credentials, OAuth tokens, Cloudflare secrets, private operational records or personal information.

## Reporting a vulnerability

Please use the repository's [Security tab](https://github.com/murathany90/frekans/security) if private vulnerability reporting is enabled. Otherwise contact the repository maintainer through a contact method published on their [GitHub profile](https://github.com/murathany90) before sharing sensitive details. Do not post secrets, exploit details or private data in public issues. For non-sensitive defects, use [Issues](https://github.com/murathany90/frekans/issues).

Include the affected component, commit or version, impact, steps to reproduce and a minimal sanitized example. Do not test against production services in ways that disrupt availability or violate data provider terms. No response-time SLA or bounty is promised.

## Scope

This guidance covers the application, data-processing scripts, automated workflows and live-frequency adapter maintained here. Third-party services and their data are subject to the providers' own policies. For the latest maintained code refer to the default branch; no separate supported-version guarantee is made.

# Security Policy

The vast majority of security vulnerabilities will be handled via the Paradox Interactive with the game engine. We do use utilities that should be reported if there is a known vulnerability.

## Reporting a Vulnerability

If you discover a security vulnerability in Millennium Dawn, please report it responsibly:

1. **Do not** open a public issue or pull request
2. **Do not** discuss the vulnerability in public channels
3. Report the issue privately to the development team

### How to Report

To report a security vulnerability, please contact the development team at:

- **Email**: [millenniumdawnmod@gmail.com](mailto:millenniumdawnmod@gmail.com)
- **GitHub**: Create a draft security advisory on the [Millennium Dawn repository](https://github.com/MillenniumDawn/Millennium-Dawn/security/advisories)

When reporting a vulnerability, please include:

- A clear description of the vulnerability
- Steps to reproduce the issue
- Potential impact assessment

## Dependency Vulnerability Monitoring and Updates

This project uses Dependabot alerts from GitHub's dependency graph to monitor dependencies for known vulnerabilities, alongside Dependabot version updates and `bun audit` checks.

### Alerts and Dependency Graph Coverage

- **Python (`pyproject.toml`)**: Direct dependencies in `[dependency-groups]` are reported through Dependabot alerts. Python has no lockfile, so transitive Python packages are not tracked by Dependabot.
- **JavaScript / Bun (`package.json` and `bun.lock`)**: GitHub's dependency graph does not read `bun.lock` on its own, so Dependabot alerts only cover the direct version ranges declared in `/package.json` and `/docs/package.json`, not transitive packages at their locked versions. Run `bun audit` in `/` and `/docs` to check full lockfiles against known vulnerabilities, and apply fixes with `bun audit fix` or version constraints.
- **GitHub Actions**: Workflows are in the dependency graph, but GitHub only generates Dependabot alerts for actions referenced by semantic version tags, not commit SHAs. Because this repository pins actions to commit SHAs, Dependabot security alerts do not fire for actions; weekly SHA updates are the mitigation.

### Version Update Configuration (`.github/dependabot.yml`)

All version updates run weekly on Monday:

- **GitHub Actions**: Workflows and composite actions under `.github/actions/`.
- **Python (`pip`)**: `pyproject.toml` dependency groups.
- **Bun**: Root `package.json` / `bun.lock` and `docs/package.json` / `bun.lock`.
- **pre-commit**: Hook revisions and `additional_dependencies` in `.pre-commit-config.yaml`.

### Security Update Pull Requests

- **Dependabot security-update PRs** require the repository's Dependabot security updates setting in GitHub settings (not enabled by `dependabot.yml` alone). They are supported for Python (`pip`), not for `bun` or `pre-commit`.
- For Bun and pre-commit, dependency fixes land through the weekly version-update PRs above (and manual `bun audit fix` or pre-commit updates). Python security-update groups are preconfigured in `dependabot.yml` for when the repository setting is enabled.

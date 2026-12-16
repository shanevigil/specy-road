# Dependency and supply-chain verification

## Agent quickstart

**Use this doc when:** changing a Python or npm dependency, running or reporting an audit, or inspecting a Dependabot PR in this toolkit repo.
**Not for:** the exact local audit commands — [`contributor-guide.md`](contributor-guide.md#supply-chain--dependency-audits).

**Must know without reading on:**
- Do not auto-upgrade or replace a dependency. A person decides each merge after the checks.
- After editing dependencies in `pyproject.toml`, regenerate the lock: `pip-compile requirements-ci.in -o requirements-ci.txt`. A single security pin to the lowest fixed version is the one allowed hand edit.
- Report `pip-audit -r requirements-ci.txt` results separately from unscoped host findings; never mix them in one severity list.
- Prefer official registries; flag git URLs, floating versions and install-time scripts.

**Read further for:**
- which surfaces CI audits → "Scope"
- audit steps, sources and rules → "Policy"
- CI vs local vs periodic review → "What is automated vs manual"
- the lock file and when to recompile → "Frozen Python resolution (maintainers)"
- why an RC is installed as one checked wheel, not from two indexes → "Release candidates from TestPyPI"
- auditing the optional extras → "Optional extras audit procedure (`review`, `gui`, `gui-next`)"
- how to write up a finding → "Finding report template"
- the calendar review → "Quarterly manual checklist (supplemental)"

**Related:** [`contributor-guide.md`](contributor-guide.md), [`install-and-usage.md`](install-and-usage.md), [`../README.md`](../README.md).

This document describes how the **specy-road** toolkit repository approaches dependency risk: what is automated in CI, what maintainers run locally, and what a person checks by hand. It applies to **Python** (this package and its dev dependencies) and **npm** (the PM Gantt UI under `gui/pm-gantt/`).

## Scope

| Surface | Location | CI default |
|--------|-----------|------------|
| Python runtime + dev/test | [`pyproject.toml`](../pyproject.toml), installed via [`requirements-ci.txt`](../requirements-ci.txt) | Yes |
| Optional extras (`gui`, `gui-next`, `review`) | Same `pyproject.toml` | Not installed in default CI — if you use them locally or in a custom env, audit that environment separately |
| npm (Gantt) | [`gui/pm-gantt/package.json`](../gui/pm-gantt/package.json) + `package-lock.json` | Yes (`npm ci`, prod deps for `npm audit`) |

## Policy

In addition to code review, audit **direct and transitive** Python and npm dependencies used in the contexts above.

For each dependency, the audit should:

1. Identify **package name**, **resolved version**, and whether it is **direct** or **transitive**.
2. Check authoritative advisory sources for known vulnerabilities, malware advisories, takedowns, compromise reports, or unsafe/deprecated status.
3. Check for known **malicious-package** indicators, including typosquatting, brand impersonation, sudden maintainer or publisher changes, suspicious install/postinstall scripts, credential theft behavior, obfuscation, remote-code download behavior, and unexpected network/system access.
4. Verify package **provenance** and publisher trust signals where available.
5. Flag packages that are **unmaintained**, **deprecated**, **archived**, or have materially weak trust signals when they are **security-relevant**.
6. Distinguish:
   - known exploitable vulnerability,
   - known malicious package,
   - elevated supply-chain risk / suspicious indicators,
   - policy violation due to unapproved source or version.

### Minimum acceptable sources (tool mapping)

| Source | How this repo uses it |
|--------|------------------------|
| PyPA Advisory Database / PyPI advisories, **OSV**, GitHub Advisory Database | **[pip-audit](https://pypi.org/project/pip-audit/)** (Python environment) — consult upstream docs for the exact advisory pipelines. |
| npm advisory data, **OSV**, GitHub Advisory Database | **`npm audit`** on the Gantt tree; optional second pass with **[OSV-Scanner](https://google.github.io/osv-scanner/)** on lockfiles (see CI). |
| OpenSSF malicious-packages corpus | Overlaps with **OSV** for many entries; **no single OSS tool** replaces judgment — use a periodic manual check (the checklist below) and optional commercial feeds (below). |
| Optional supplemental intelligence | Socket, Phylum, ReversingLabs, or equivalent — **not** required for this repo; adopt if your organization mandates them. |

### Policy rules

- Prefer **official registries** and **official publisher namespaces/scopes**.
- Treat **third-party mirrors**, **ad hoc tarballs**, **git URLs**, and **unpinned floating versions** as higher risk unless explicitly approved.
- Flag **npm lifecycle scripts** (especially `preinstall` / `install` / `postinstall` / `prepare`) and **Python setup/build hooks** when they execute shell commands, download remote content, alter credentials, or touch sensitive files.
- Flag dependencies with **recent compromise reports** even if a CVE is not yet assigned.
- Dependabot may open PRs. **Do not** auto-upgrade or replace dependencies. A person decides each merge after the checks.

## What is automated vs manual

| Tier | What | Notes |
|------|------|--------|
| **CI** | `pip-audit` on the **frozen** install from `requirements-ci.txt`; `npm ci` + `npm audit --omit=dev` + `npm run lint` (Gantt); optional OSV-Scanner on lockfiles; lockfile-lint for npm | Gates merges to protected branches |
| **Local** | Same commands as [contributor-guide.md](contributor-guide.md#supply-chain--dependency-audits) | Run before release or when changing dependencies |
| **Periodic / release** | A person works through the checklist below | Typosquatting, maintainer churn, script review, rumors before CVEs |
| **Optional vendor** | Socket, Phylum, etc. | Org policy |

## Frozen Python resolution (maintainers)

CI and reproducible audits use **[`requirements-ci.txt`](../requirements-ci.txt)** — a **compiled** lock produced from `pyproject.toml` with the **`dev`** extra.

**Regenerate** after changing dependencies in `pyproject.toml`:

```bash
pip install pip-tools
pip-compile requirements-ci.in -o requirements-ci.txt
```

`build-system` requirements are outside the compiled lock and need no recompile.

**One exception — targeted security pins.** When `pip-audit` or OSV-Scanner flags a
transitive package, you may edit that single pin to the lowest fixed version
instead of recompiling, provided the result still satisfies every declared
constraint (verify with a clean `pip install -r requirements-ci.txt`). A full
recompile pulls unrelated upgrades across the whole tree, which is the wrong risk
to take when the goal is closing one advisory — especially mid-release, where it
would conflate dependency churn with the change under test. Fold the pin into the
next full recompile. Dependabot PRs remain the route for routine upgrades, and a
person still decides each one.

**Install** like CI:

```bash
pip install -r requirements-ci.txt
```

Then run `pip-audit` (see [contributor-guide.md](contributor-guide.md#supply-chain--dependency-audits)).

**Gate tools outside the lock.** The lean-code gate tools (`ruff`, `pylint` in `validate.yml`;
`mutmut`, `coverage` in `mutation.yml`) are exact-pinned in the workflows, installed after
`pip-audit`, and are not in `requirements-ci.txt`, so their transitive dependencies are neither locked nor audited.

## Release candidates from TestPyPI

Release candidates publish to TestPyPI, an index anyone can upload to. An install that names TestPyPI as `--index-url` and PyPI as `--extra-index-url` lets pip take **any** package in the resolution from either index (and uv's `--index-strategy unsafe-best-match` does the same), so a squatted dependency name on TestPyPI can replace the real one.
The supported recipe ([install-and-usage.md](install-and-usage.md#install-a-release-candidate-testpypi)) downloads only the pinned `specy-road` wheel from TestPyPI with `--no-deps`, compares its sha256 with the value published in the RC announcement ([release-runbook.md](release-runbook.md), A.3), and installs the dependencies from PyPI alone.
`tests/repo/test_docs_rc_install_recipe.py` fails if a doc reintroduces the two-index form.

## Reporting discipline: repo-scoped first

When reporting Python audit results, separate findings into two buckets:

1. **Repo-scoped (authoritative)** — `pip-audit -r requirements-ci.txt` after installing from the same file.
2. **Host/global environment (informational only)** — unscoped `pip-audit` from a developer machine.

Do not mix these in a single severity list. If unscoped host findings appear, explicitly mark them as **out of repo lock context** unless the package is also present in `requirements-ci.txt`.

## Optional extras audit procedure (`review`, `gui`, `gui-next`)

Default CI does not install optional extras. If you use them, run a separate audit in an isolated environment and report it as an **extras-scoped** pass:

```bash
python -m venv .venv-audit-extras
source .venv-audit-extras/bin/activate
pip install -e ".[review,gui]"
python -m pip install --upgrade 'pip>=25.3'
pip install pip-audit
pip-audit -f json
```

Use the same reporting split as above (extras-scoped vs host/global noise).

## Direct vs transitive (optional deep dive)

CI tools do not always print a combined “direct vs transitive” column. For a one-off report:

- **Python:** `pipdeptree --json-tree` (or `pip list -v`) and join with `pip-audit -f json`.
- **npm:** `npm ls --all --json` and compare package names to top-level `dependencies` in `package.json`.

## npm registry policy (lockfile)

The Gantt UI uses **`npm ci`** with a committed **`package-lock.json`**. CI runs **lockfile-lint** to reduce risk from unexpected registry hosts or schemes — see [`.github/workflows/validate.yml`](../.github/workflows/validate.yml).

## Pre-commit

Supply-chain scans are **not** part of the default pre-commit hooks (network use and latency). Run audits **locally** when changing dependencies or rely on **CI**.

## Finding report template

For each dependency finding (human or tool), record:

| Field | Content |
|-------|---------|
| **Severity** | CRITICAL / HIGH / MEDIUM / LOW |
| **Ecosystem** | PyPI / npm |
| **Package** | Name |
| **Installed version** | Resolved version |
| **Advisory or source** | CVE, GHSA, OSV id, npm advisory, blog, vendor report |
| **Why it is risky** | CVE, malware advisory, suspicious behavior, untrusted publisher, unsafe script, policy violation, etc. |
| **Realistic impact** | What could happen in **this** repo’s usage |
| **Remediation** | Pin safe version, replace package, remove, block publisher, disable script, vendor review, allowlist with expiry, etc. |

Machine-readable inputs: `pip-audit -f json`, `npm audit --json` (and OSV-Scanner JSON if used). CI may upload these as workflow artifacts for traceability.

## Quarterly manual checklist (supplemental)

Use when dependencies change little but calendar time passes, or after industry incidents:

- [ ] Skim release notes / security lists for **direct** dependencies.
- [ ] Spot-check **transitive** packages that execute code at install time (npm scripts; Python sdist/build).
- [ ] Confirm no **git:** or **http:** npm sources unless explicitly approved (lockfile-lint helps).
- [ ] Re-run advisory scans in a **clean** venv and fresh `npm ci`.

## See also

- [install-and-usage.md](install-and-usage.md) — end-user install
- [contributor-guide.md](contributor-guide.md) — exact local audit commands
- [README.md](../README.md) — maintainer verification summary  
- [`.github/workflows/validate.yml`](../.github/workflows/validate.yml) — CI steps and artifacts  

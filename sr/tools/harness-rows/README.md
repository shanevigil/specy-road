# Host clean environment for the harness rows

`clean_env.py` builds a clean environment on the host for the pre-release rows that need a signed-in coding harness. Those rows are pre-release E5, sandbox runbook sections 5 and 6, and the harness steps of sections 1, 2, 3, 4, 7.2 and 9 (`docs/agentic-sandbox-runbook.md`). The script prepares them. It does not run them.

## What the result counts as

A successful `--apply` is a clean environment on the host, not a guest run. It is a new container with an empty home, a new virtual environment, and only the given wheel installed (plus the dependencies that wheel declares). The harness binaries are mounted from the host without their state directories. Nothing in this result is a pass or a fail of a sandbox-guest scenario, and it does not close a guest row.

## How a host-driven review is recorded

A person files a review record with `specy-road review record`. That is the only record of a host-driven review. The script does not write a review record, a READY file, or a harness marker, and it does not change gate status.

## How often

Run it once to prove the script, after the plan below has been approved, and once in the pre-final pass. It is not part of an ordinary rc run.

## Plan, then approval, then apply

`--plan` prints every step, every mount and every credential source. It does not write the setup record, build the harness image, start a container, or pull an image. A wheel's own markers are evaluated for CPython 3.12 on Linux (`python_full_version` 3.12.0, and the `gui` extra when the wheel declares it). Host `pip --dry-run` resolves those requirement strings and does not install them. Transitive markers follow the host interpreter. A wheel with no `Requires-Dist` is checked with `--no-index --no-deps`. The first `--apply` waits until the maintainer has approved that plan and the credential handling. Until then, do not apply.

```text
python3 sr/tools/harness-rows/clean_env.py --wheel PATH --plan
python3 sr/tools/harness-rows/clean_env.py --wheel PATH --apply
python3 sr/tools/harness-rows/clean_env.py --self-check
```

`--apply` removes any existing `harness-rows-clean` container first, then creates a new container and a new virtual environment. A second apply with the same wheel, the same base image id, the same pins and the same harness bytes builds that same setup again rather than reusing the old container filesystem. Two plan runs print the same text, including the same setup id. Apply refuses when the local base image id is no longer the id the plan recorded.

The wheel stays under the filename that was supplied, at `/opt/harness-rows/<basename>`. Plan refuses a basename pip rejects. It does not rename the file to `wheel.whl`. The wheel's own pin is matched by PEP 503 name, so a difference in case or in `-` / `_` / `.` does not also fetch that distribution from the index. When the wheel declares a `gui` extra, both the dry-run and the install request `[gui]`.

Plan prints every apply step and every path apply creates. The image build context is a new directory `<results-parent>/image-context-<unique>`, removed after the build. An existing directory is not reused or removed. `toolkit.tar` beside the results file is scratch output when `toolkit.tar.marker` is `harness-rows-scratch` plus the sha256 of that tar. A second apply replaces that archive. Any other `toolkit.tar`, including one placed where a scratch tar was deleted and the old marker left behind, is an unrelated file: plan and apply refuse it, the plan prints the refusal, and the file is not written. The tar is read only to compute that sha256. The other paths are the Dockerfile in the new context, the toolkit archive, the prepared-row file, the virtual environment, the wheel path, the toolkit directory, the wrappers under `/home/harness/.local/bin`, and the three app repositories and their bare remotes. Plan does not create those paths.

The image build runs `apt-get` and the deb checksum before the group-existence fallback, and that fallback is in its own `{ ... }` group. An earlier failure in the download, the checksum, or the install stops the build.

The container publishes `127.0.0.1:8765` for section 6.8. The row, when it is run, is `specy-road gui --host 0.0.0.0 --port 8765`. The script does not start the panel.

The setup id is the sha256 of the base image id, the wheel sha256, the pip-reported pins, the sha256 of the node binary and each harness entrypoint, the toolkit commit, and the git snapshot inputs (timestamp `20261105T000000Z`, suite `trixie`, arch `amd64`, version `1:2.47.3-0+deb13u1`, deb sha256). Debian `git` is the only added OS package. It is downloaded from that snapshot and installed only when the deb sha256 matches. The live Debian mirror is not configured. Dependency debs are that snapshot's and are not hashed one by one. A library file that changes while the harness entrypoints stay byte-for-byte the same does not change the id.

The three disposable apps (`todo`, `calculator`, `notes`) are git repositories with a bare remote and `origin/HEAD`. The toolkit tree is a `git archive` of the recorded commit, extracted to `/opt/harness-rows/toolkit`. Filling a moderate roadmap is itself a harness row; the script does not generate that roadmap and does not run it.

The setup record is written only by `--apply`, at `sr/work/harness-rows-clean/setup.txt` under the git root (gitignored). It holds the wheel sha256, the image id, the git snapshot, the toolkit commit, the pins, the binary hashes, the setup id, the harness version lines and the row ids. It does not hold credential bytes.

## Credential handling

Each login is a single file, bind-mounted read-only into an otherwise empty container home:

| Harness | File lent read-only |
| --- | --- |
| claude-code | `$CLAUDE_CONFIG_DIR/.credentials.json`, or `~/.claude/.credentials.json` |
| codex | `$CODEX_HOME/auth.json`, or `~/.codex/auth.json` |
| cursor | `~/.config/cursor/auth.json` |

The image is built from a Dockerfile that has no `COPY` and no login file in its build context. The script does not `docker commit`. It does not read those files, and it does not write them into the image, a log, or the setup record. State directories (`~/.claude`, `~/.codex`, `~/.cursor`, `~/.config/cursor` apart from the one login file), `~/.ssh`, and GitHub tokens are not mounted and are not passed into the container. A login path that is a directory is refused rather than mounted.

The node binary's library directory is mounted read-only because that binary loads its libraries from there. That directory is the runtime, not the harness state. Cursor's version directory is mounted the same way. The container reaches them under `/opt/harness`, not under the host home.

The script never claims a sandbox guest, never copies a login onto a guest, and never logs in on a guest.

## Network and firewall

Checked on 2026-11-30, before this script was written. The probes were unauthenticated GETs from the host and from a fresh `python:3.12-slim` container on Docker's default bridge. The image was already local; nothing was pulled. No login file was read. No sandbox guest was started. Firewall and sandbox settings were not changed. The host firewall rules could not be listed without root, so the container responses are the evidence.

| Target | Host | Fresh container |
| --- | --- | --- |
| `https://pypi.org/simple/pip/` | DNS ok, HTTP 200, 0.06s | DNS ok, HTTP 200, 0.05s |
| `https://files.pythonhosted.org/` | DNS ok, HTTP 404, 0.07s | DNS ok, HTTP 404, 0.03s |
| `https://test.pypi.org/simple/pip/` | DNS ok, HTTP 200, 0.18s | DNS ok, HTTP 200, 0.19s |
| `https://api.anthropic.com/v1/models` | DNS ok, HTTP 401, 0.06s | DNS ok, HTTP 401, 0.08s |
| `https://api.openai.com/v1/models` | DNS ok, HTTP 401, 0.13s | DNS ok, HTTP 401, 0.12s |
| `https://api2.cursor.sh/` | DNS ok, HTTP 200, 0.15s | DNS ok, HTTP 200, 0.51s |
| `https://api.cursor.com/` | DNS ok, HTTP 200, 0.17s | DNS ok, HTTP 200, 0.16s |

An HTTP status means the path is open. 401 is the API answering a request that sent no login. 404 on the files host is that host answering for `/`; the index used for installs is `pypi.org`, which returned 200. No blocking network or firewall condition was found.

A fresh host user was not created. `sudo` cannot run here (the no-new-privileges flag is set), and creating an account needs root. The container is the clean environment the script builds. That limit did not block the route.

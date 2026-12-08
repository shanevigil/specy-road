# Text round-trip audit (M22.82)

Every `Path.read_text`, `Path.write_text`, and `str.splitlines` / `bytes.splitlines` call under `specy_road/` (the package, including `bundled_scripts/` and `orchestration/`). Tests, `gui/`, and `sr/tools/` are outside the package and are not listed. No package or test file is changed by this leaf.

M22.81 already reads front matter, the registry, and managed blocks through `read_text_exact` and `split_lines` in `specy_road/fs_atomic.py`, and it writes a managed block with `newline=""`. Those calls are not `read_text` / `splitlines`, so they do not appear below. The managed-block `write_text(..., newline="")` and `write_registry` do appear, and both already keep the five characters.

## How a site is classified

- **read-only.** The call parses, compares, counts, or displays. It does not write that text back over the file it came from.
- **round-trip.** specy-road writes the data and later reads it back (a session, a registry, a capsule, a capture, a generated hand-off).
- **rewrite.** A file a user owns is rewritten (a planning sheet, `constraints/review-lessons.md`, `roadmap/orchestration.yaml`, `roadmap/git-workflow.yaml`, a model profile, a file under `shared/`).

The five characters are CRLF (`\r\n`), a lone CR (`\r`), U+0085, U+2028, and U+2029. `read_text` with no `newline` translates CRLF and a lone CR to `\n` and leaves the three Unicode breaks in the string. `splitlines()` without `keepends` turns all five into a break that `"\n".join` writes back as `\n`. `"".join(text.splitlines(keepends=True))` keeps all five. A `splitlines` that then drops or matches lines, and whose result is written, is still a rewrite or a round-trip: the break decides which line survives (S11). On this host `os.linesep` is `\n`, so `write_text` without `newline` does not itself change any of the five, including a string that still contains CRLF. When `os.linesep` is `\r\n`, that same write expands every `\n`, and a preserved CRLF becomes `\r\r\n` (S12). A generated body that copies a roadmap title verbatim can contain all five; `read_text` then makes `digest --check` and `export --check` disagree with that body for CR and CRLF (S12). A brief copies that title too, and `finish_pr_body` reads the brief with `read_text` before placing it in the PR body, which also copies the title (S13). One rule covers every later read of such a generated file, which is data specy-road wrote and so a round-trip under A1: `read_text` translates CR and CRLF before the text is returned or written onward, and that read is on the fix list. A read that only searches the file for a marker is not (S14). The site is where text is written (A1, narrowed by the maintainer on 2026-12-07). A read that quotes an authored file into a generated file is read-only at the read, and the generated file's write is the classified site. A read is a round-trip site only when it reads back data specy-road itself wrote (a session, a capsule, a brief, a packet, a prompt, a digest it checks); it is not one only because some later write could include its text. A read that is part of rewriting the same user file is a rewrite. A line marked **read-only (generated-file input)** names the write its text reaches and states what the read or split does to the five (S16). That is a note for the reader, not a reason to put the file on the fix list. One rule covers a `write_text` without `newline=""` of a string that can still contain a raw CRLF, including a temporary file: when `os.linesep` is `\r\n` that write changes the text before the next read, so the file is on the fix list. A write of text that cannot still contain a raw CRLF stays off.

## Enumeration

AST walk of every `*.py` file under `specy_road/`. A call counts when it is an `ast.Call` whose function is an attribute named `read_text`, `write_text`, or `splitlines`.

```python
import ast
from pathlib import Path
root = Path("specy_road")
counts = {"read_text": 0, "write_text": 0, "splitlines": 0}
for path in root.rglob("*.py"):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in counts:
            counts[node.func.attr] += 1
print(counts)
```

Result on the tree merged with `WIP/improvements-0-3-1` (2026-12-07): `{'read_text': 162, 'write_text': 51, 'splitlines': 156}` (369 calls). The planning sheet's "about 159" and "about 143" were counted before that merge.

## Scratch runs

Run from a checkout of this package (`import specy_road` resolves that tree). Each probe uses `tempfile.mkdtemp()` and deletes nothing the package ships. Results below are from this host, Python 3.11, `os.linesep == "\n"`, re-run on the tree merged with `WIP/improvements-0-3-1` on 2026-12-07 (`PYTHONPATH=<checkout> python <probe>.py`).

```python
import os, tempfile
from pathlib import Path
CHARS = {"CRLF": "\r\n", "CR": "\r", "U+0085": "\u0085", "U+2028": "\u2028", "U+2029": "\u2029"}
td = Path(tempfile.mkdtemp())
def roundtrip(raw):
    p = td / "f.txt"
    p.write_bytes(raw.encode())
    got = p.read_text(encoding="utf-8")
    p.write_text(got, encoding="utf-8")
    return p.read_bytes().decode()
for name, ch in CHARS.items():
    raw = f"keep{ch}tail\n"
    print("S1", name, roundtrip(raw) == raw, "split", "\n".join(raw.splitlines()) + "\n" == raw,
          "keepends", "".join(raw.splitlines(keepends=True)) == raw)
```

**S1.** `read_text` then `write_text`: CRLF and a lone CR become `\n` (`False` for those two). U+0085, U+2028, and U+2029 stay (`True`). A separate `write_text` of a string that still contains all five, and the same call with `newline=""`, both store the string unchanged on this host.

**S2.** `"\n".join(text.splitlines())` turns all five into `\n`. `"".join(text.splitlines(keepends=True))` is an identity for all five.

**S3.** `_replace_section` and `_insert_entry` drop every one of the five from an untouched line (`False` means the character is gone).

```python
from specy_road.brainstorm_promote import _replace_section
from specy_road.orchestration.records.review_lessons import _insert_entry
CHARS = [("CRLF","\r\n"),("CR","\r"),("U+0085","\u0085"),("U+2028","\u2028"),("U+2029","\u2029")]
for name, c in CHARS:
    sheet = f"# T\n\n## Intent\n\nkeep{c}tail\n\n## Approach\n\nleave\n"
    lessons = f"# L\n\n## Lessons\n\n- old{c}rule\n"
    print(name, "sheet", c in _replace_section(sheet, "Approach", "new body"),
          "lessons", c in _insert_entry(lessons, "- new rule"))
```

Result: `CRLF sheet False lessons False`, and the same `False False` for CR, U+0085, U+2028, and U+2029.

**S4.** `write_entries` rewrites a CRLF roster as `\n` only. A quoted U+0085 survives. A quoted lone CR does not.

```python
import tempfile
from pathlib import Path
from specy_road.orchestration.roster_generate import write_entries
from specy_road.orchestration_config import ORCHESTRATION_REL
entry = {"id":"new","family":"grok","profile":"p.md","harness":"cursor","roles":["executor"]}
td = Path(tempfile.mkdtemp())
base = "version: 1\nroster:\n  - id: existing\n    harness: cursor\n    model: m\n"
def roster(label, raw):
    root = td / label
    root.mkdir()
    path = root / ORCHESTRATION_REL
    path.parent.mkdir(parents=True)
    path.write_bytes(raw.encode())
    write_entries(root, [entry])
    back = path.read_bytes().decode()
    print(label, "crlf_left", "\r\n" in back, "probe_left", raw.split("keep")[-1][:1] in back if "keep" in raw else False)
roster("CRLF", base.replace("\n", "\r\n"))
roster("U+0085", 'version: 1\nnote: "keep\u0085tail"\n' + base[len("version: 1\n"):])
roster("CR", 'version: 1\nnote: "keep\rtail"\n' + base[len("version: 1\n"):])
```

Result: `CRLF crlf_left False probe_left False`. `U+0085 crlf_left False probe_left True`. `CR crlf_left False probe_left False`.

**S5.** `read_snapshot` then `write_snapshot` turns CRLF and a lone CR into `\n` and leaves the three Unicode breaks. These two functions do not call `read_text` or `write_text`. They repeat the translation: `replace("\r\n","\n").replace("\r","\n")` on read, `replace("\n", os.linesep)` on write.

```python
import tempfile
from pathlib import Path
from specy_road.gui_app_routes_planning import read_snapshot, write_snapshot
CHARS = [("CRLF","\r\n"),("CR","\r"),("U+0085","\u0085"),("U+2028","\u2028"),("U+2029","\u2029")]
td = Path(tempfile.mkdtemp())
for name, c in CHARS:
    raw = "keep\r\ntail\r\n" if name == "CRLF" else f"keep{c}tail\n"
    path = td / f"{name}.txt"
    path.write_bytes(raw.encode())
    text, _hash = read_snapshot(path)
    write_snapshot(path, text)
    print(name, path.read_bytes().decode() == raw)
```

Result: `CRLF False`, `CR False`, `U+0085 True`, `U+2028 True`, `U+2029 True`.

**S6.** `json.dumps` / `json.loads` keeps all five in a string value. `stage_rename` of `line\r\nkeep\u0085x\n` writes `line\nkeep\u0085x\n`.

```python
import json, tempfile
from pathlib import Path
from specy_road.bundled_scripts.roadmap_chunk_atomic import AtomicWritePlan
CHARS = [("CRLF","\r\n"),("CR","\r"),("U+0085","\u0085"),("U+2028","\u2028"),("U+2029","\u2029")]
for name, c in CHARS:
    raw = json.dumps({"note": f"keep{c}tail"})
    print("json", name, json.loads(raw)["note"] == f"keep{c}tail")
root = Path(tempfile.mkdtemp())
src = root / "sheet.md"
src.write_bytes("line\r\nkeep\u0085x\n".encode())
plan = AtomicWritePlan(root)
dst = root / "moved.md"
plan.stage_rename(src, dst)
plan.write()
print("rename", dst.read_bytes() == "line\nkeep\u0085x\n".encode())
```

Result: `json` is `True` for all five. `rename True`.

**S7.** `dump_registry_text` then `yaml.safe_load` returns the same note for all five. U+0085 is not raw in the file. U+2028 and U+2029 are raw and still load back. This is the M22.81 registry writer.

```python
import yaml
from specy_road.registry_yaml import dump_registry_text
CHARS = [("CRLF","\r\n"),("CR","\r"),("U+0085","\u0085"),("U+2028","\u2028"),("U+2029","\u2029")]
for name, c in CHARS:
    text = dump_registry_text({"version": 1, "entries": [{"id": "x", "note": f"keep{c}tail"}]})
    got = yaml.safe_load(text)["entries"][0]["note"]
    print(name, got == f"keep{c}tail", "raw", c in text)
```

Result: every name prints `True` for the value. `raw` is `False` for CRLF, CR, and U+0085, and `True` for U+2028 and U+2029.

**S8.** `yaml.dump(..., allow_unicode=True)` then `yaml.safe_load`, which `roadmap_id_rewrite_staging`, `brainstorm_session.write_session`, and `session_file_io.write_session_file` use. U+0085 loads back as a space. U+2028, U+2029, and a lone CR load back unchanged.

```python
import yaml
CHARS = [("CRLF","\r\n"),("CR","\r"),("U+0085","\u0085"),("U+2028","\u2028"),("U+2029","\u2029")]
for name, c in CHARS:
    text = yaml.dump({"version": 1, "entries": [{"node_id": "M1", "note": f"keep{c}tail"}]},
                     default_flow_style=False, allow_unicode=True, sort_keys=False)
    got = yaml.safe_load(text)["entries"][0]["note"]
    print(name, repr(got))
```

Result: `CRLF 'keep\r\ntail'`, `CR 'keep\rtail'`, `U+0085 'keep tail'`, `U+2028 'keep\u2028tail'`, `U+2029 'keep\u2029tail'`.

**S9.** `write_marker` (`yaml.safe_dump`) then `yaml.safe_load` returns the same finding for all five.

```python
import tempfile
from pathlib import Path
import yaml
from specy_road.review_defer_rules import write_marker
CHARS = [("CRLF","\r\n"),("CR","\r"),("U+0085","\u0085"),("U+2028","\u2028"),("U+2029","\u2029")]
td = Path(tempfile.mkdtemp())
for name, c in CHARS:
    path = td / f"{name}.yaml"
    write_marker(path, {"node_id": "M1", "finding": f"keep{c}tail"})
    got = yaml.safe_load(path.read_text(encoding="utf-8"))["finding"]
    print(name, got == f"keep{c}tail")
```

Result: `True` for all five.

**S10.** `write_owned_file(..., replace=True)` whose new text matches the file after `read_text` returns `unchanged` and leaves the original bytes, including CRLF.

```python
import tempfile
from pathlib import Path
from specy_road.managed_block import write_owned_file
CHARS = [("CRLF","\r\n"),("CR","\r"),("U+0085","\u0085"),("U+2028","\u2028"),("U+2029","\u2029")]
root = Path(tempfile.mkdtemp())
for name, c in CHARS:
    rel = f"{name}.md"
    raw = f"same{c}text\n"
    (root / rel).write_bytes(raw.encode())
    logical = raw.replace("\r\n", "\n").replace("\r", "\n")
    print(name, write_owned_file(root, rel, logical, replace=True), (root / rel).read_bytes().decode() == raw)
```

Result: each line is `<name> unchanged True`.

**S11.** `migrate_text` drives `checks_config.py:98`, `:112`, and `:163`. A `# keep` line, then one of the five, then `verify_cmd: innocent`, drops that key line. The checks entry's run is `innocent`. The break stays in the comment instead of becoming `\n`. A real `\n` in that position produces the same shape with `\n`.

```python
from specy_road.checks_config import migrate_text
CHARS = [("CRLF","\r\n"),("CR","\r"),("U+0085","\u0085"),("U+2028","\u2028"),("U+2029","\u2029")]
plain = "verify_cmd: echo ok\n# keep\nverify_cmd: innocent\nother: yes\n"
print("plain", repr(migrate_text(plain)))
for name, c in CHARS:
    text = f"verify_cmd: echo ok\n# keep{c}verify_cmd: innocent\nother: yes\n"
    print(name, repr(migrate_text(text)))
```

Result: `plain` is `Migration(text='checks:\n- name: verify\n  run: innocent\n  when: prompt\n# keep\nother: yes\n', layout_kept=True)`. Each of the five prints the same Migration with that character still inside `# keep...` and with `verify_cmd: innocent` absent as its own line. `upgrade_reports.py`'s `read_text` (line 38) removes CRLF and CR before this split, and does not remove U+0085, U+2028, or U+2029.

When the first legacy key is the one after the break, `_first_key_line` puts the block right after the break:

```python
from specy_road.checks_config import migrate_text
CH = [("LF","\n"),("CRLF","\r\n"),("CR","\r"),("U+0085","\x85"),("U+2028","\u2028"),("U+2029","\u2029")]
for n, c in CH:
    print(n, repr(migrate_text(f"other: yes\n# keep{c}verify_cmd: innocent\nlast: 1\n")))
```

Result: `LF` gives `'other: yes\n# keep\nchecks:\n- name: verify\n  run: innocent\n  when: prompt\nlast: 1\n'`. CR, U+0085, U+2028, and U+2029 give the same text with that character in place of the `\n` after `# keep`: for example `'other: yes\n# keep\rchecks:\n- name: verify\n...'`. A `\n`-only reader sees `checks:` inside the comment line. Every result has `layout_kept=True`, because PyYAML also reads those characters as line breaks.

The other `splitlines(keepends=True)` calls are not this drop. `review_packet._split_files`, `refresh_stubs._print_diffs`, `harness_instruction_files.claude_memory_loaded`, and `managed_block.agent_file_lines_outside_block` do not write a filtered copy of a user file. `agent_guide_block.strip_provenance` does write its filtered text; a provenance line ending in any of the five is kept, and the 36 files under `specy_road/templates/specyrd` contain none of the five. `upgrade._with_grind_keys` keeps the five in a comment and does not drop the following line.

**S12.** A roadmap title is copied verbatim into the digest outline and into `roadmap.md`. CR and CRLF in that title are in the rendered body. Writing the body as UTF-8 bytes (what `safe_write.write` does) and reading it back with `read_text` does not match the body. U+0085, U+2028, and U+2029 are in the body and the check still matches. `render_canonical_json` escapes CR and CRLF, so that comparison stays equal. A `TextIOWrapper` with `newline="\r\n"` is what `write_text` does when `os.linesep` is `\r\n`: `keep\r\ntail\n` becomes `b"keep\r\r\ntail\r\n"`.

```python
import io, tempfile
from pathlib import Path
from specy_road.digest import _section_outline, _label
from specy_road.bundled_scripts.export_roadmap_md import render_index
from specy_road.roadmap_json import render_canonical_json
CHARS = [("CRLF","\r\n"),("CR","\r"),("U+0085","\u0085"),("U+2028","\u2028"),("U+2029","\u2029")]

def matches(body):
    path = Path(tempfile.mkdtemp()) / "f.md"
    path.write_bytes(body.encode())
    return path.read_text(encoding="utf-8") == body

for name, c in CHARS:
    node = {"id": "M1", "title": f"keep{c}tail", "type": "task", "status": "open"}
    outline = "\n".join(_section_outline([node]))
    index = render_index([node])
    chunk = render_canonical_json({"nodes": [{"id": "M1", "title": f"keep{c}tail"}]})
    print(name, "outline", c in outline, matches(outline), "label", c in _label(node),
          "index", c in index, matches(index), "json_raw", c in chunk, matches(chunk))
buf = io.BytesIO()
wrapper = io.TextIOWrapper(buf, encoding="utf-8", newline="\r\n")
wrapper.write("keep\r\ntail\n")
wrapper.flush()
print("windows", buf.getvalue())
```

Result: CRLF and CR print `outline True False` and `index True False` (the character is in the body, and `read_text` does not match it). U+0085, U+2028, and U+2029 print `True True` for both. `label` is `True` for all five. `json_raw` is `False` for CRLF and CR and `True` for the three Unicode breaks, and `matches(chunk)` is `True` for all five. `windows` is `b'keep\r\r\ntail\r\n'`. `_reconcile_digest` uses the same `read_text` comparison against `render_digest`, which includes this outline. `upgrade_generated.regenerate` compares `read_bytes()` to `body.encode("utf-8")`, so a title's CR matches there.

**S13.** The brief header and the metadata line copy the title, so all five are in the brief. `read_text` of that file drops CR and CRLF and keeps the three Unicode breaks. `compose_pr_body` copies the title into the heading, so the PR body still contains each of the five, including when the inlined brief has already lost CR or CRLF. `own_contract` compares equal for all five after that read, because `splitlines` drops the break on both sides.

```python
import tempfile
from pathlib import Path
from specy_road.brief_generation import _section_header, _section_metadata
from specy_road.finish_pr_body import compose_pr_body
from specy_road.orchestration.workers.worker_reconcile import own_contract
CHARS = [("CRLF","\r\n"),("CR","\r"),("U+0085","\u0085"),("U+2028","\u2028"),("U+2029","\u2029")]
td = Path(tempfile.mkdtemp())

def universal(text):
    path = td / "f.md"
    path.write_bytes(text.encode())
    return path.read_text(encoding="utf-8")

for name, c in CHARS:
    node = {"id": "M1", "title": f"keep{c}tail", "type": "task", "status": "open", "codename": "code"}
    header = "\n".join(_section_header("M1", node["title"], "code"))
    meta = "\n".join(_section_metadata(node))
    brief = header + "\n" + meta + "\n"
    work = td / name
    work.mkdir()
    (work / "brief-M1.md").write_bytes(brief.encode())
    (work / "implementation-summary-M1.md").write_text("sum\n", encoding="utf-8")
    body = compose_pr_body(work_dir=work, node_id="M1", title=node["title"], codename="code",
                           branch="feature/x", integration_branch="dev")
    fresh = "## 1. Execution target\n\n- **Title:** keep" + c + "tail\n\n## 2. x\n### This node's planning sheet:\n\nsheet\n\n## 4. y\n"
    print(name, "header", c in header, "meta", c in meta, "after_read", c in universal(brief),
          "pr", c in body, "contract_same", own_contract(fresh) == own_contract(universal(fresh)))
```

Result: every name prints `header True`, `meta True`, and `pr True`. `after_read` is `False` for CRLF and CR and `True` for U+0085, U+2028, and U+2029. `contract_same` is `True` for all five. `render_brief` uses this header and this metadata line. `build_prompt` inlines `render_brief`. `do_next_prompt` and `review_packet` each put the title in a heading the same way.

**S14.** `reviewer_packet` reads `PACKET.md` with `read_text` and returns that string into the reviewer prompt. The packet heading copies the title, so CR and CRLF are in the file and absent from the returned text. The three Unicode breaks stay. `delta_problem`, `fix_carry_problem`, and `ensure_packet` read the same file only to search for a mark or a commit, and those searches still succeed. `_text` is the same `read_text` of a prompt file the harness then receives.

```python
import tempfile
from pathlib import Path
from specy_road.review_gate import FULL_MARK
from specy_road.review_delegate_packet import packet_commit
CHARS = [("CRLF","\r\n"),("CR","\r"),("U+0085","\u0085"),("U+2028","\u2028"),("U+2029","\u2029")]
td = Path(tempfile.mkdtemp())
for name, c in CHARS:
    body = f"# Review packet: `M1` — keep{c}tail\n{FULL_MARK}\n**Commit under review:** `abcdef1234567`\n"
    path = td / f"{name}.md"
    path.write_bytes(body.encode())
    text = path.read_text(encoding="utf-8")
    print(name, "in_read", c in text, "mark", FULL_MARK in text, "commit", packet_commit(text))
```

Result: `in_read` is `False` for CRLF and CR and `True` for U+0085, U+2028, and U+2029. `mark` is `True` and `commit` is `abcdef1234567` for all five. On the non-delta path `reviewer_packet` returns this read. On the delta path line 205 writes a new `build_packet`, whose heading copies the title again, so the five can be in `PACKET-<model>.md`.

**S15.** `json.dumps` then `json.loads` returns the same string value for all five, and none of them are raw in the dumped text. `write_text` of a hand-off, then `read_text_exact`, returns the same text for all five on this host. The hand-off is not restricted to `\n`.

```python
import json, tempfile
from pathlib import Path
from specy_road.fs_atomic import read_text_exact
CHARS = [("CRLF","\r\n"),("CR","\r"),("U+0085","\u0085"),("U+2028","\u2028"),("U+2029","\u2029")]
td = Path(tempfile.mkdtemp())
for name, c in CHARS:
    raw = json.dumps({"note": f"keep{c}tail"}, indent=2) + "\n"
    print("json", name, json.loads(raw)["note"] == f"keep{c}tail", "raw", c in raw)
    text = f"---\nnode_id: M1\n---\nkeep{c}tail\n"
    path = td / f"{name}.md"
    path.write_text(text, encoding="utf-8")
    print("ready", name, read_text_exact(path) == text)
```

Result: `json` is `True` and `raw False` for all five. `ready` is `True` for all five. When `os.linesep` is `\r\n`, that `write_text` expands every `\n` before `read_text_exact` sees the file (S12).

**S16.** Generated-file inputs. Each probe puts one of the five inside a line of an authored sheet, record, allocation, lesson or JSONL file and checks whether `keep<char>tail` is still whole in what the function returns for the generated file.

```python
import tempfile
from pathlib import Path
from specy_road.bundled_scripts.do_next_prompt import _leaf_planning_excerpt_lines
from specy_road.bundled_scripts.brief_dependency_context import (
    extract_intent_block, without_placeholder_intent, _fallback_snippet)
from specy_road.text_sections import read_text_safely
from specy_road.review_rca import _record_lines
from specy_road.review_files import ReviewFile
from specy_road.bundled_scripts.brainstorm_prompt_diverge import allocation_cells
from specy_road.bundled_scripts.brainstorm_cli_args import _read_records
from specy_road.orchestration.records.review_lessons import parse_lessons
CHARS = [("CRLF","\r\n"),("CR","\r"),("U+0085","\u0085"),("U+2028","\u2028"),("U+2029","\u2029")]
td = Path(tempfile.mkdtemp())
for name, c in CHARS:
    root = td / name
    (root / "planning").mkdir(parents=True)
    sheet = f"## Intent\n\nkeep{c}tail\n\n## Approach\n\nx\n"
    (root / "planning" / "M1_s.md").write_bytes(sheet.encode())
    excerpt = "\n".join(_leaf_planning_excerpt_lines({"planning_dir": "planning/M1_s.md"}, root))
    text, _ok = read_text_safely(root / "planning" / "M1_s.md")
    intent = extract_intent_block(text, "task") or ""
    whole = without_placeholder_intent(f"## Intent\n\nRewrite this section once the slice is properly scoped.\n\n## Approach\n\nkeep{c}tail\n", {"id": "M1", "type": "task"})
    snip = _fallback_snippet(f"keep{c}tail\n")
    rec = "\n".join(_record_lines(ReviewFile(Path("r.md"), {"model": "m", "verdict": "block"}, f"keep{c}tail")))
    cells = allocation_cells(f"s1: keep{c}tail")
    lessons = parse_lessons(f"## Lessons\n\n- keep{c}tail\n")
    jl = root / "ideas.jsonl"
    jl.write_bytes(('{"title": "keep' + c + 'tail"}\n').encode()) if name.startswith("U") else jl.write_text('{"title": "keep\\rtail"}\n')
    try:
        recs = _read_records(str(jl), "add-idea"); jsonl = repr(recs[0].get("title") if isinstance(recs[0], dict) else recs)
    except Exception as e:
        jsonl = type(e).__name__
    print(name, "excerpt", f"keep{c}tail" in excerpt, "read_safely", c in text,
          "intent", f"keep{c}tail" in intent, "placeholder", f"keep{c}tail" in whole,
          "snippet", f"keep{c}tail" in snip, "rca", f"keep{c}tail" in rec,
          "alloc", cells.get(1) == f"keep{c}tail", "lessons", lessons[0]["rule"] == f"keep{c}tail", "jsonl", jsonl)
```

Result:

```text
CRLF excerpt False read_safely False intent False placeholder False snippet False rca False alloc False lessons False jsonl 'keep\rtail'
CR excerpt False read_safely False intent False placeholder False snippet False rca False alloc False lessons False jsonl 'keep\rtail'
U+0085 excerpt False read_safely True intent False placeholder False snippet False rca False alloc False lessons False jsonl BrainstormError
U+2028 excerpt False read_safely True intent False placeholder False snippet False rca False alloc False lessons False jsonl BrainstormError
U+2029 excerpt False read_safely True intent False placeholder False snippet False rca False alloc False lessons False jsonl BrainstormError
```

The executor-prompt excerpt (`do_next_prompt` lines 122 and 124), an Intent the brief or the approach prompt copies, an ancestor sheet whose placeholder Intent the brief swaps, a dependency snippet, an RCA record quote, a shard cell and a reviewer lesson each lose all five. `read_text_safely` loses CRLF and a lone CR and keeps the three Unicode breaks. For CR and CRLF the JSONL probe writes the escape `\r`, because a raw CR is not valid inside a JSON string, and the value comes back whole. A raw U+0085, U+2028 or U+2029 inside a JSONL string is valid JSON, but `_read_records` refuses the file (`BrainstormError`) instead of writing a changed value.

**S17.** Shipped data. Every file under `specy_road/` other than `*.py` and `*.pyc`, checked for the five as bytes.

```python
from pathlib import Path
CH = {"CRLF": b"\r\n", "CR": b"\r", "U+0085": "\u0085".encode(), "U+2028": "\u2028".encode(), "U+2029": "\u2029".encode()}
n = 0; hits = []
for p in Path("specy_road").rglob("*"):
    if p.is_file() and p.suffix not in {".py", ".pyc"}:
        b = p.read_bytes(); n += 1
        hits += [(str(p), k) for k, v in CH.items() if v in b]
print(n, "files", hits)
```

Result: `147 files [('specy_road/pm_gantt_static/assets/EditModal-BsexlVuq.js', 'U+0085')]`. The template reads (agent guide, AGENTS block and rules, the project `.gitignore`, the `.specyrd` README, command templates, the lessons header, harness facts) do not read that file.

**S18.** PyYAML reads a raw CR or CRLF as the same line break as `\n`.

```python
import yaml
print(repr(yaml.safe_load('a: "x\ry"')), repr(yaml.safe_load('a: "x\ny"')))
print(repr(yaml.safe_load('a: |\n  x\r\n  y\r\n')), repr(yaml.safe_load('a: |\n  x\n  y\n')))
```

Result: `{'a': 'x y'} {'a': 'x y'}` and `{'a': 'x\ny\n'} {'a': 'x\ny\n'}`. `read_text`'s translation of CR and CRLF before `safe_load` does not change the parsed value.

**S19.** `_repair_launch` reads back a reviewer prompt whose heading copies the title. The probe checks the `-repair` file, then an inlined prompt (`sh -c 'agent <quoted prompt>'`, which does not name the file).

```python
import tempfile, shlex
from dataclasses import dataclass
from pathlib import Path
from specy_road.review_record_write import _repair_launch
@dataclass(frozen=True)
class L:
    argv: list
    stdin: str | None = None
CH = [("LF","\n"),("CRLF","\r\n"),("CR","\r"),("U+0085","\u0085"),("U+2028","\u2028"),("U+2029","\u2029")]
td = Path(tempfile.mkdtemp())
for n, c in CH:
    p = td / f"{n}.md"; body = f"# Prompt: M1 — keep{c}tail\nbody\n"; p.write_bytes(body.encode())
    _repair_launch(L(["agent", "--prompt", str(p)]), p, "bad json")
    rep = p.with_name(f"{p.stem}-repair.md").read_bytes().decode()
    q = ["sh", "-c", "agent " + shlex.quote(body)]
    p2 = td / f"{n}-x.md"; p2.write_bytes(body.encode())
    inl = _repair_launch(L(q), p2, "bad json")
    print(n, "file_kept", f"keep{c}tail" in rep, "inline_repaired", inl.argv != q)
```

Result: `LF`, U+0085, U+2028, and U+2029 print `file_kept True inline_repaired True`. CRLF and CR print `file_kept False inline_repaired False`.

## Call sites

279 read-only, 53 round-trip, 37 rewrite. Of the read-only lines, 83 are marked generated-file inputs; under A1 none of them is a site.

- `specy_road/agent_guide_block.py:52` splitlines [keepends=True] — **read-only (generated-file input).** strip_provenance drops provenance lines from a shipped template, and the result is written into the user's agent file by the managed-block write, which is the site under A1. A provenance line that ends in any of the five would be kept where a `\n` line is removed, but the shipped data contains none of the five (S17).
- `specy_road/agent_guide_block.py:64` read_text [encoding='utf-8'] — **read-only (generated-file input).** block_template copies a template shipped in the package into a file specy-road writes. The 147 data files under `specy_road/` contain none of the five except one bundled GUI script that this call does not read (S17), so nothing reaches the copy to change. Not on the fix list.
- `specy_road/agent_guide_block.py:67` read_text [encoding='utf-8'] — **read-only (generated-file input).** block_template copies a template shipped in the package into a file specy-road writes. The 147 data files under `specy_road/` contain none of the five except one bundled GUI script that this call does not read (S17), so nothing reaches the copy to change. Not on the fix list.
- `specy_road/agent_guide_block.py:100` splitlines — **read-only (generated-file input).** render_guide_lines copies a template shipped in the package into a file specy-road writes. The 147 data files under `specy_road/` contain none of the five except one bundled GUI script that this call does not read (S17), so nothing reaches the copy to change. Not on the fix list.
- `specy_road/agents_md_block.py:116` read_text [encoding='utf-8'] — **read-only.** agents_block_mode parses JSON or YAML. The file's original bytes are not written back, and a value's five line-break characters are a parser concern only when a later dump uses them.
- `specy_road/agents_md_block.py:133` splitlines — **read-only (generated-file input).** render_agents_lines copies a template shipped in the package into a file specy-road writes. The 147 data files under `specy_road/` contain none of the five except one bundled GUI script that this call does not read (S17), so nothing reaches the copy to change. Not on the fix list.
- `specy_road/agents_md_block.py:174` read_text [encoding='utf-8'] — **read-only (generated-file input).** apply_agents_files reads the team-addendum template shipped in the package and passes it to write_owned_file. Under A1 the managed-block write is the site; it leaves a matching file unchanged (S10). The shipped data contains none of the five (S17).
- `specy_road/agents_md_block.py:182` read_text [encoding='utf-8'] — **read-only.** _read reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/agents_md_block.py:261` splitlines — **read-only.** _headings splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/agents_md_block.py:295` read_text [encoding='utf-8'] — **read-only.** print_rules_overlap reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/agents_md_block.py:326` splitlines — **read-only.** print_migration splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/agents_md_block.py:327` splitlines — **read-only.** print_migration splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/agents_md_block.py:365` splitlines — **read-only.** warn_missing_load_order_paths splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/agents_md_block.py:408` splitlines — **read-only.** _measure splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/agents_md_block.py:408` splitlines — **read-only.** _measure splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/archive_deep.py:117` read_text [encoding='utf-8'] — **rewrite.** Reads a stored planning sheet into the capsule. CRLF and a lone CR become \n; the three Unicode breaks stay in the string (S1) and survive JSON (S6).
- `specy_road/archive_deep.py:164` write_text [encoding='utf-8'] — **round-trip.** Writes the capsule JSON specy-road later reads. Values of the five survive JSON (S6). CRLF and CR in a sheet body were already changed at line 117.
- `specy_road/archive_deep.py:174` write_text [encoding='utf-8'] — **round-trip.** Writes a reference JSON document this command builds. The five are not in that renderer output except as JSON string escapes, which parse back (S6).
- `specy_road/archive_deep.py:190` read_text [encoding='utf-8'] — **round-trip.** Parses the capsule JSON. The five inside string values survive (S6). This read does not restore CRLF that line 117 already removed.
- `specy_road/archive_deep.py:275` write_text [encoding='utf-8'] — **rewrite.** Writes the capsule's sheet body back into the archive planning directory. On this host write_text does not add a further change (S1); CRLF and CR were already \n.
- `specy_road/archive_index.py:170` write_text [encoding='utf-8'] — **round-trip.** Writes render_canonical_json. CR and CRLF in a title are escaped. U+0085, U+2028, and U+2029 are raw and still compare equal (S12). Not on the fix list.
- `specy_road/archive_plan.py:390` splitlines — **read-only.** merge_commit_for splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/archive_restore.py:104` read_text [encoding='utf-8'] — **read-only (generated-file input).** _deep_view parses a JSON file and writes values from it. JSON does not allow a raw CR in a string, and a string's five are escapes that json.loads restores, so read_text changes only whitespace between tokens and the values keep all five (S6, S15). Not on the fix list.
- `specy_road/brainstorm_promote.py:100` splitlines — **rewrite.** Splits a user planning sheet and the replacement is joined with \n. CRLF, CR, U+0085, U+2028 and U+2029 in an untouched line become \n (scratch S2, S3).
- `specy_road/brainstorm_promote.py:104` splitlines — **rewrite.** The new section body is split and joined with \n inside the same sheet rewrite, so those five in the body become \n (S2).
- `specy_road/brainstorm_promote.py:141` read_text [encoding='utf-8'] — **rewrite.** Reads the user sheet with read_text before the section replace. CRLF and a lone CR become \n; the three Unicode breaks are kept by this call and then removed by splitlines (S1, S3).
- `specy_road/brainstorm_promote.py:150` write_text [encoding='utf-8'] — **rewrite.** Writes that sheet back. On this host write_text does not add a further change (S1); the five were already turned into \n.
- `specy_road/brainstorm_promote.py:163` read_text [encoding='utf-8'] — **rewrite.** Same read of a user sheet as line 141, for the brainstorm-frame section (S1, S3).
- `specy_road/brainstorm_promote.py:164` write_text [encoding='utf-8'] — **rewrite.** Writes that sheet back. This host's write_text does not add a further change (S1).
- `specy_road/brainstorm_promote.py:183` read_text [encoding='utf-8'] — **rewrite.** Same read of a user sheet as line 141, for decided policies (S1, S3).
- `specy_road/brainstorm_promote.py:184` splitlines — **rewrite.** Splits the sheet the same way as line 100 before the policies rewrite (S2, S3).
- `specy_road/brainstorm_promote.py:199` write_text [encoding='utf-8'] — **rewrite.** Writes the policies text. This host's write_text does not add a further change (S1).
- `specy_road/brainstorm_prompt.py:399` write_text [encoding='utf-8'] — **round-trip.** Writes the brainstorm prompt. Session values loaded from YAML can still contain a raw CR or CRLF (S8). On this host write_text keeps them (S1); when os.linesep is \r\n, that CRLF expands (S12).
- `specy_road/brainstorm_session.py:283` read_text [encoding='utf-8'] — **round-trip.** Reads a brainstorm session specy-road wrote with yaml.dump(allow_unicode=True). A value containing U+0085 loads back as a space; U+2028, U+2029 and CR in the value survive (S8). File-level CRLF would become \n at this read (S1).
- `specy_road/bundled_scripts/abort_task_pickup.py:58` splitlines — **read-only.** _tracked_changes splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/bundled_scripts/abort_task_pickup.py:232` splitlines — **read-only.** _exit_if_unpushed_commits_without_force splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/bundled_scripts/abort_task_pickup.py:342` splitlines — **read-only.** only_own_registration_ahead splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/bundled_scripts/author_approach.py:31` read_text [encoding='utf-8'] — **read-only (generated-file input).** _sheet reads each ancestor's planning sheet, and extract_intent_block (through text_sections.py:72) copies its Intent into the approach prompt written at line 112. This read turns CRLF and a lone CR into `\n`, and that split turns all five into `\n` (S16). Under A1 this read is not a site; the write it feeds is classified on its own line.
- `specy_road/bundled_scripts/author_approach.py:112` write_text [encoding='utf-8'] — **round-trip.** Writes a new approach prompt. Each ancestor heading copies the parent's roadmap title, so a raw CR or CRLF can be in this string (S12). The sheet read is not written back. This write does not alter the five on this host (S1); when os.linesep is \r\n, every \n expands and a CRLF becomes \r\r\n (S12).
- `specy_road/bundled_scripts/brainstorm_cli_args.py:564` read_text [encoding='utf-8'] — **read-only.** _read_records reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/bundled_scripts/brainstorm_cli_args.py:565` splitlines — **read-only.** _read_records splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/bundled_scripts/brainstorm_promote_plan.py:116` read_text [encoding='utf-8'] — **read-only (generated-file input).** _read_plan parses a YAML file and writes values from it. PyYAML reads a raw CR or CRLF as the same line break as `\n`, so read_text's translation does not change what safe_load returns (S18). The Unicode breaks are a parser concern, covered where the values are dumped (S8, S9). Not on the fix list.
- `specy_road/bundled_scripts/brainstorm_prompt_diverge.py:311` splitlines — **read-only (generated-file input).** allocation_cells splits the session's recorded allocation, and each `sN:` cell goes into the shard prompt written at brainstorm_prompt.py:399. A cell containing any of the five is cut there and its tail is dropped (S16). Under A1 this read is not a site; the write it feeds is classified on its own line.
- `specy_road/bundled_scripts/brainstorm_verify.py:226` splitlines — **read-only.** quote_in_file splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/bundled_scripts/brief_dependency_context.py:114` splitlines — **read-only (generated-file input).** without_placeholder_intent splits an ancestor sheet that the brief inlines. When its Intent is still a placeholder, the sheet is joined back with `\n` into the brief (the render_brief writers above), and all five become `\n` in the rest of that sheet (S16). Otherwise the text is returned unsplit. Under A1 this read is not a site; the write it feeds is classified on its own line.
- `specy_road/bundled_scripts/brief_dependency_context.py:159` splitlines — **read-only (generated-file input).** _fallback_snippet quotes up to 8 lines of a dependency sheet with no Intent into the brief's dependency context. Each of the five ends a quoted line, and the lines are joined with `\n` (S16). Under A1 this read is not a site; the write it feeds is classified on its own line.
- `specy_road/bundled_scripts/chore_garden.py:176` splitlines — **read-only.** _add_node splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/bundled_scripts/digest_cli.py:53` write_text [encoding='utf-8'] — **round-trip.** Writes the digest when the path is absolute and outside the checkout. The body copies a roadmap title verbatim, so all five can be in it (S12). On this host write_text keeps them (S1). When os.linesep is \r\n, every \n in that body expands (S12).
- `specy_road/bundled_scripts/digest_cli.py:80` read_text [encoding='utf-8'] — **round-trip.** digest --check compares this read with the rendered body. safe_write.write stores the body unchanged, including a title's CR or CRLF. read_text translates those two, so the check reports drift (S12). U+0085, U+2028, and U+2029 stay, and the check matches.
- `specy_road/bundled_scripts/do_next_finished_unmerged.py:46` splitlines — **read-only.** feature_refs_by_codename splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/bundled_scripts/do_next_prompt.py:122` read_text [encoding='utf-8'] — **read-only (generated-file input).** _leaf_planning_excerpt_lines reads the leaf's planning sheet and quotes its body into the executor prompt that write_agent_prompt writes at line 339 and a worker reads. This read turns CRLF and a lone CR into `\n` before the excerpt is built (S1, S16). The sheet is not rewritten; the change is in the prompt. Under A1 this read is not a site; the write it feeds is classified on its own line.
- `specy_road/bundled_scripts/do_next_prompt.py:124` splitlines — **read-only (generated-file input).** The sheet body is split here and the excerpt lines are joined with `\n` into the executor prompt at line 339. All five become `\n` in the excerpt (S16). The sheet is not rewritten; the change is in the prompt. Under A1 this read is not a site; the write it feeds is classified on its own line.
- `specy_road/bundled_scripts/do_next_prompt.py:339` write_text [encoding='utf-8'] — **round-trip.** Writes the executor prompt. The heading copies the roadmap title, so all five can be in the file (S13). The sheet itself is not rewritten.
- `specy_road/bundled_scripts/do_next_task.py:509` splitlines — **read-only.** branches_in_other_worktrees splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/bundled_scripts/do_next_task_pickup_helpers.py:35` write_text [encoding='utf-8'] — **round-trip.** write_brief stores render_brief. The title is copied into the header and the metadata line, so all five are in the brief (S13). On this host write_text keeps them (S1). When os.linesep is \r\n, every \n expands (S12). finish_pr_body reads this file back.
- `specy_road/bundled_scripts/doctor.py:60` splitlines — **read-only.** _worktree_tops splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/bundled_scripts/doctor.py:69` splitlines — **read-only.** env_python splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/bundled_scripts/doctor.py:69` read_text [encoding='utf-8'] — **read-only.** env_python reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/bundled_scripts/export_roadmap_md.py:113` read_text [encoding='utf-8'] — **round-trip.** export --check compares this read with export_markdown, which copies the title verbatim (only `|` is escaped). A title's CR or CRLF is in the body, safe_write.write stores it, and read_text makes the check report drift (S12). The three Unicode breaks stay and the check matches.
- `specy_road/bundled_scripts/generate_brief.py:80` write_text [encoding='utf-8'] — **round-trip.** The brief CLI writes the same render_brief text. All five can be in it (S13). On this host write_text keeps them (S1). When os.linesep is \r\n, every \n expands (S12).
- `specy_road/bundled_scripts/mark_implementation_reviewed.py:65` splitlines — **read-only.** extract_walkthrough splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/bundled_scripts/mark_implementation_reviewed.py:132` read_text [encoding='utf-8'] — **read-only.** _load_summary_text reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/bundled_scripts/orchestrate_cli.py:89` splitlines — **read-only.** preference_lines splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/bundled_scripts/planning_rename.py:83` splitlines [keepends=True] — **rewrite.** keepends walk over sheet text to find fences. The join of those slices keeps all five (S2). CRLF and CR are already gone if the text came from line 157.
- `specy_road/bundled_scripts/planning_rename.py:157` read_text [encoding='utf-8'] — **rewrite.** Reads a user planning sheet and stages the translated text when an id is rewritten. CRLF and a lone CR become \n; the three Unicode breaks stay (S1, S6 rename).
- `specy_road/bundled_scripts/planning_rename.py:195` read_text [encoding='utf-8'] — **read-only (generated-file input).** _load_id_map parses a JSON file and writes values from it. JSON does not allow a raw CR in a string, and a string's five are escapes that json.loads restores, so read_text changes only whitespace between tokens and the values keep all five (S6, S15). Not on the fix list.
- `specy_road/bundled_scripts/refresh_profiles.py:129` write_text [encoding='utf-8'] — **rewrite.** Writes the profile or README text plan_render read. On this host write_text does not add a further change (S1); CRLF and CR were already \n.
- `specy_road/bundled_scripts/refresh_schemas.py:131` read_text [encoding='utf-8'] — **read-only.** refresh_schemas reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/bundled_scripts/refresh_schemas.py:131` read_text [encoding='utf-8'] — **read-only.** refresh_schemas reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/bundled_scripts/refresh_stubs.py:144` read_text [encoding='utf-8'] — **read-only.** _write_if_changed compares the existing stub with the rendered package text. When they differ it writes the rendered text, never this read; a file that matches after read_text is left unchanged (S10).
- `specy_road/bundled_scripts/refresh_stubs.py:333` read_text [encoding='utf-8'] — **read-only.** _block_previews reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/bundled_scripts/refresh_stubs.py:351` read_text [encoding='utf-8'] — **read-only.** _print_diffs reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/bundled_scripts/refresh_stubs.py:354` splitlines [keepends=True] — **read-only.** _print_diffs splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/bundled_scripts/refresh_stubs.py:354` splitlines [keepends=True] — **read-only.** _print_diffs splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/bundled_scripts/review_cli.py:623` splitlines — **read-only.** _review_list_lines splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/bundled_scripts/review_node.py:154` read_text [encoding='utf-8'] — **read-only.** _constraints_text reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/bundled_scripts/review_node.py:267` splitlines — **read-only.** shared_catalog_cache_key splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/bundled_scripts/review_node.py:386` read_text [encoding='utf-8'] — **read-only.** _feature_sheet_for_prompt reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/bundled_scripts/review_node.py:469` write_text [encoding='utf-8'] — **round-trip.** Writes a new report file this command rendered. The five are not in that rendering (S1).
- `specy_road/bundled_scripts/review_packet.py:131` splitlines — **read-only (generated-file input).** _tail splits command output (git, a verifier, ssh-keygen or a harness), not a file's text, and writes the lines specy-road chose into a record, event or packet. That written text is `\n`-only text specy-road wrote itself. Not on the fix list.
- `specy_road/bundled_scripts/review_packet.py:196` read_text [encoding='utf-8'] — **read-only (generated-file input).** _read_summary returns the leaf worktree's implementation summary, which summary() inlines into the packet written at line 976. CRLF and a lone CR become `\n` here (S1). The summary file is not rewritten. Under A1 this read is not a site; the write it feeds is classified on its own line.
- `specy_road/bundled_scripts/review_packet.py:198` read_text [encoding='utf-8'] — **read-only (generated-file input).** _read_summary returns the working tree's implementation summary, which summary() inlines into the packet written at line 976. CRLF and a lone CR become `\n` here (S1). The summary file is not rewritten. Under A1 this read is not a site; the write it feeds is classified on its own line.
- `specy_road/bundled_scripts/review_packet.py:292` splitlines [keepends=True] — **read-only (generated-file input).** _split_files splits command output (git, a verifier, ssh-keygen or a harness), not a file's text, and writes the lines specy-road chose into a record, event or packet. That written text is `\n`-only text specy-road wrote itself. Not on the fix list.
- `specy_road/bundled_scripts/review_packet.py:375` write_text [encoding='utf-8'] — **round-trip.** Writes a git diff to DIFF.patch. The diff can still contain a raw CRLF. On this host write_text keeps it (S1). When os.linesep is \r\n, that CRLF becomes \r\r\n before anyone reads the patch (S12). The source files are not rewritten.
- `specy_road/bundled_scripts/review_packet.py:605` write_text [encoding='utf-8'] — **round-trip.** Same DIFF.patch write as line 375 (S12).
- `specy_road/bundled_scripts/review_packet.py:764` read_text [encoding='utf-8'] — **read-only (generated-file input).** _committed_or_disk carries a path, id, model name or signature, not prose, into a file specy-road writes. Not on the fix list.
- `specy_road/bundled_scripts/review_packet.py:792` splitlines — **read-only.** _glob_matches splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/bundled_scripts/review_packet.py:795` splitlines — **read-only.** _glob_matches splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/bundled_scripts/review_packet.py:871` splitlines — **read-only (generated-file input).** build_packet splits the rendered brief and joins its lines with `\n` into the packet at line 976. The brief holds the title (S13) and inlined sheet text, so all five become `\n` there (S2). Under A1 this read is not a site; the write it feeds is classified on its own line.
- `specy_road/bundled_scripts/review_packet.py:976` write_text [encoding='utf-8'] — **round-trip.** The packet heading copies the roadmap title, so all five can be in the packet (S13). On this host write_text keeps them (S1). The filename starts with review, so this file matches TRUST.
- `specy_road/bundled_scripts/roadmap_apply_entries.py:132` read_text [encoding='utf-8'] — **read-only (generated-file input).** parse_change_file parses a YAML file and writes values from it. PyYAML reads a raw CR or CRLF as the same line break as `\n`, so read_text's translation does not change what safe_load returns (S18). The Unicode breaks are a parser concern, covered where the values are dumped (S8, S9). Not on the fix list.
- `specy_road/bundled_scripts/roadmap_chunk_atomic.py:67` read_text [encoding='utf-8'] — **rewrite.** stage_rename reads any staged file, including a user sheet or chunk, and the plan writes that string. CRLF and a lone CR become \n; U+0085 stays (S6).
- `specy_road/bundled_scripts/roadmap_edit_fields.py:91` splitlines — **read-only (generated-file input).** _parse_touch_zone_lines splits a CLI `--set` value into list items, one per line, and stores them in a roadmap chunk. A lone CR, U+0085, U+2028 or U+2029 inside a value starts a new item, as `\n` does. That is the documented line-to-item conversion, and nothing is read back or compared, so it is not on the fix list; the summary of this leaf asks the maintainer whether it should be.
- `specy_road/bundled_scripts/roadmap_edit_fields.py:96` splitlines — **read-only (generated-file input).** _nonempty_lines splits a CLI `--set` value into list items, one per line, and stores them in a roadmap chunk. A lone CR, U+0085, U+2028 or U+2029 inside a value starts a new item, as `\n` does. That is the documented line-to-item conversion, and nothing is read back or compared, so it is not on the fix list; the summary of this leaf asks the maintainer whether it should be.
- `specy_road/bundled_scripts/roadmap_edit_list_fields.py:25` read_text [encoding='utf-8'] — **read-only.** _item_validator parses JSON or YAML. The file's original bytes are not written back, and a value's five line-break characters are a parser concern only when a later dump uses them.
- `specy_road/bundled_scripts/roadmap_edit_list_fields.py:41` splitlines — **read-only (generated-file input).** set_planned_test_changes splits a CLI `--set` value into list items, one per line, and stores them in a roadmap chunk. A lone CR, U+0085, U+2028 or U+2029 inside a value starts a new item, as `\n` does. That is the documented line-to-item conversion, and nothing is read back or compared, so it is not on the fix list; the summary of this leaf asks the maintainer whether it should be.
- `specy_road/bundled_scripts/roadmap_id_rewrite_staging.py:67` read_text [encoding='utf-8'] — **rewrite.** Copies a user planning sheet into the atomic plan. CRLF and a lone CR become \n; U+0085 stays (S6 stage_rename).
- `specy_road/bundled_scripts/roadmap_id_rewrite_staging.py:151` read_text [encoding='utf-8'] — **rewrite.** Reads registry.yaml and a later yaml.dump(allow_unicode=True) rewrites it. A note containing U+0085 loads back as a space; U+2028, U+2029 and CR in the value survive; file-level CRLF becomes \n (S8).
- `specy_road/bundled_scripts/roadmap_rebalance.py:218` read_text [encoding='utf-8'] — **read-only.** _diff_summary reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/bundled_scripts/roadmap_rebalance.py:274` read_text [encoding='utf-8'] — **read-only.** build_normalize_plan reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/bundled_scripts/roadmap_rebalance.py:377` read_text [encoding='utf-8'] — **read-only.** _is_noop_plan reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/bundled_scripts/role_prompt.py:200` read_text [encoding='utf-8'] — **round-trip.** reviewer_packet reads PACKET.md and returns that text into the reviewer prompt. The packet heading can contain a title's CR or CRLF, and this read turns them into \n (S14). U+0085, U+2028, and U+2029 stay.
- `specy_road/bundled_scripts/role_prompt.py:205` write_text [encoding='utf-8'] — **round-trip.** The delta path writes a new build_packet, not the string read at line 200. That packet's heading copies the title, so all five can be in PACKET-<model>.md (S14). On this host write_text keeps them (S1).
- `specy_road/bundled_scripts/role_prompt.py:475` write_text [encoding='utf-8'] — **round-trip.** build_prompt inlines render_brief, so the prompt contains the title's five characters (S13). On this host write_text keeps them (S1). When os.linesep is \r\n, every \n expands (S12).
- `specy_road/bundled_scripts/scaffold_planning.py:74` write_text [encoding='utf-8'] — **round-trip.** Creates a planning sheet from the \n-only package template. The five are not in that template (S1).
- `specy_road/bundled_scripts/search_cli.py:49` splitlines — **read-only.** _print_results splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/bundled_scripts/session_cli.py:241` splitlines — **read-only.** _staged splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/bundled_scripts/upgrade.py:301` read_text [encoding='utf-8'] — **read-only.** _tracked_work_notice reads `.gitignore` only to find the managed block and test one entry. Nothing is written from this text.
- `specy_road/bundled_scripts/upgrade.py:304` splitlines — **read-only.** _tracked_work_notice tests whether `<work>/*` is a line of the managed block. The lines are not written.
- `specy_road/bundled_scripts/upgrade.py:330` read_text [encoding='utf-8'] — **read-only.** _recorded_paths parses JSON or YAML. The file's original bytes are not written back, and a value's five line-break characters are a parser concern only when a later dump uses them.
- `specy_road/bundled_scripts/upgrade.py:370` splitlines — **read-only.** _mirror_extras splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/bundled_scripts/upgrade.py:539` splitlines — **read-only.** _other_worktrees splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/bundled_scripts/upgrade_generated.py:31` splitlines — **read-only.** checked splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/bundled_scripts/upgrade_generated.py:82` splitlines — **read-only (generated-file input).** use_live_history splits command output (git, a verifier, ssh-keygen or a harness), not a file's text, and writes the lines specy-road chose into a record, event or packet. That written text is `\n`-only text specy-road wrote itself. Not on the fix list.
- `specy_road/bundled_scripts/upgrade_generated.py:87` write_text [encoding='utf-8'] — **round-trip.** Writes a one-line git alternates path this command builds. The five are not in it (S1).
- `specy_road/bundled_scripts/upgrade_generated.py:90` write_text [encoding='utf-8'] — **round-trip.** Writes packed-refs text gathered from git. On this host write_text keeps the five if that text has them (S1). It is git metadata, not a user document.
- `specy_road/bundled_scripts/upgrade_plan.py:143` splitlines — **read-only.** _ignored splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/bundled_scripts/upgrade_reports.py:38` read_text [encoding='utf-8'] — **rewrite.** Reads the user's roadmap/git-workflow.yaml and the migration is written back. CRLF and a lone CR become \n here (S1). U+0085, U+2028, and U+2029 are not removed by this read; `checks_config.py:98`, `:112` and `:163` can still split on them (S11).
- `specy_road/bundled_scripts/upgrade_reports.py:77` splitlines [keepends=True] — **rewrite.** Finds the `grind:` block by line while rewriting the same file. In the S11 grind probe the five stay in a kept comment and the following line is not dropped.
- `specy_road/bundled_scripts/upgrade_reports.py:92` splitlines [keepends=True] — **rewrite.** keepends join of a dumped grind block appended to that text. The dump is \n-only; kept lines keep their endings (S11).
- `specy_road/bundled_scripts/upgrade_reports.py:103` read_text [encoding='utf-8'] — **read-only.** _file_limits_config parses JSON or YAML. The file's original bytes are not written back, and a value's five line-break characters are a parser concern only when a later dump uses them.
- `specy_road/bundled_scripts/upgrade_templates.py:33` splitlines — **read-only.** copy_missing_docs splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/bundled_scripts/upgrade_templates.py:94` read_text [encoding='utf-8'] — **read-only.** referenced_work_template_names reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/bundled_scripts/upgrade_templates.py:105` splitlines — **read-only.** upgrade_help_step_labels splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/bundled_scripts/worker_cli.py:293` read_text [encoding='utf-8'] — **read-only (generated-file input).** cmd_message reads `--file`. The text becomes the follow-up prompt written at worker_ops.py:765 (_turn_prompt), or waits as the worker record's queued message until that write. CRLF and a lone CR become `\n` here (S1). Under A1 this read is not a site; the write it feeds is classified on its own line.
- `specy_road/bundled_scripts/worker_cli.py:392` splitlines — **read-only.** cmd_reclaim splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/checks_config.py:98` splitlines [keepends=True] — **rewrite.** `_without_keys` drops legacy-key lines and `migrate_text` writes the result over `roadmap/git-workflow.yaml`. With `# keep` followed by one of the five and then `verify_cmd: innocent`, that key line is removed and the checks entry's run is `innocent`. The break itself stays in the comment; it is not rewritten to `\n` (S11). `upgrade_reports.py`'s `read_text` (line 38) does not strip U+0085, U+2028, or U+2029, so this file stays on the fix list. It does not match `TRUST`.
- `specy_road/checks_config.py:112` splitlines [keepends=True] — **rewrite.** _first_key_line counts lines of the user's `roadmap/git-workflow.yaml` to choose where migrate_text puts the `checks:` block. It counts a lone CR, U+0085, U+2028 or U+2029 as a line end, so the block can land straight after one of them, inside what a `\n`-only reader sees as a comment line (S11).
- `specy_road/checks_config.py:163` splitlines [keepends=True] — **rewrite.** migrate_text splits the rewritten text at the index from line 112 and inserts the block there; the result is written over the workflow file. The keepends join keeps the five (S2), but the insertion point can follow one of them (S11).
- `specy_road/claude_code_limits.py:137` splitlines — **read-only (generated-file input).** _evidence splits command output (git, a verifier, ssh-keygen or a harness), not a file's text, and writes the lines specy-road chose into a record, event or packet. That written text is `\n`-only text specy-road wrote itself. Not on the fix list.
- `specy_road/cleanup_plan.py:78` splitlines — **read-only.** feature_branches splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/cleanup_plan.py:294` splitlines — **read-only.** _drop_stash splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/cleanup_plan.py:304` splitlines — **read-only.** _stash_findings splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/cli_init.py:49` read_text [encoding='utf-8'] — **read-only.** specy_road_repo_root_for_editable_install reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/constitution_scaffold.py:39` read_text [encoding='utf-8'] — **read-only (generated-file input).** Reads a package constitution template that the scaffold writes into the user's tree. Under A1 the writes at lines 70 and 76 are the sites. The template contains none of the five (S17), so read_text does not change it (S1).
- `specy_road/constitution_scaffold.py:70` write_text [encoding='utf-8'] — **round-trip.** Writes that \n-only purpose template into the user's tree (S1).
- `specy_road/constitution_scaffold.py:76` write_text [encoding='utf-8'] — **round-trip.** Writes that \n-only principles template (S1).
- `specy_road/context_notice_cache.py:82` splitlines — **read-only.** report_context_warnings splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/doctor_worktrees.py:55` splitlines — **read-only.** _all_upstream splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/doctor_worktrees.py:80` splitlines — **read-only.** _finish_merge_brought splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/doctor_worktrees.py:91` splitlines — **read-only.** _since_creation splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/doctor_worktrees.py:199` splitlines — **read-only.** _worktrees splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/doctor_worktrees.py:255` splitlines — **read-only.** _ignored_note splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/file_limits_engine.py:167` read_text [encoding='utf-8'] — **read-only.** line_count reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/file_limits_engine.py:175` read_text [encoding='utf-8'] — **read-only.** python_function_metrics reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/file_limits_js.py:294` read_text [encoding='utf-8'] — **read-only.** js_function_metrics reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/finish_bookkeeping_undo.py:56` splitlines — **read-only.** one_line splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/finish_land_deterministic.py:89` splitlines — **read-only.** unmerged_paths splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/finish_land_deterministic.py:253` read_text [encoding='utf-8'] — **round-trip.** _reconcile_digest compares this read with render_digest, the same body as digest --check. A title's CR or CRLF makes them differ, and the function then writes the digest again (S12). The filename starts with finish, so this file matches TRUST.
- `specy_road/finish_land_integration.py:99` splitlines — **read-only.** integration_worktree splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/finish_land_roadmap_graph.py:90` splitlines — **read-only.** _changed splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/finish_land_roadmap_graph.py:133` splitlines — **read-only.** branch_roadmap_edits splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/finish_land_roadmap_graph.py:209` splitlines — **read-only.** _graph_paths_at splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/finish_modes.py:118` splitlines — **read-only.** landing_error_line splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/finish_modes.py:305` splitlines — **read-only.** stray_finish_paths splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/finish_pr_body.py:30` read_text [encoding='utf-8'] — **round-trip.** _read_or_placeholder reads the generated brief and the implementation summary, and compose_pr_body writes that text into the PR body. CR and CRLF in the brief become \n here (S13). U+0085, U+2028, and U+2029 stay. The filename starts with finish, so this file matches TRUST.
- `specy_road/finish_pr_body.py:114` write_text [encoding='utf-8'] — **round-trip.** Writes the PR body. The heading copies the title, so all five can be in it (S13). The inlined brief has already lost CR and CRLF at line 30. On this host write_text keeps a character that is still in the string (S1). When os.linesep is \r\n, every \n expands (S12).
- `specy_road/fs_atomic.py:24` write_text [encoding='utf-8'] — **round-trip.** atomic_write_text. On this host os.linesep is \n, so the five stay, including a string that still contains CRLF (S1). When os.linesep is \r\n, a preserved CRLF expands to \r\r\n (S12). AtomicWritePlan.write sends a renamed planning sheet through this call. newline="" on this write is what keeps that CRLF.
- `specy_road/git_milestone_delivery.py:25` splitlines — **read-only.** resolve_remote_tip_sha splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/git_subprocess.py:126` splitlines — **read-only (generated-file input).** checked splits command output (git, a verifier, ssh-keygen or a harness), not a file's text, and writes the lines specy-road chose into a record, event or packet. That written text is `\n`-only text specy-road wrote itself. Not on the fix list.
- `specy_road/git_workflow_config.py:40` read_text [encoding='utf-8'] — **read-only.** _schema_validator parses JSON or YAML. The file's original bytes are not written back, and a value's five line-break characters are a parser concern only when a later dump uses them.
- `specy_road/git_workflow_config.py:63` read_text [encoding='utf-8'] — **read-only (generated-file input).** load_git_workflow_config parses a YAML file and writes values from it. PyYAML reads a raw CR or CRLF as the same line break as `\n`, so read_text's translation does not change what safe_load returns (S18). The Unicode breaks are a parser concern, covered where the values are dumped (S8, S9). Not on the fix list.
- `specy_road/governance_completion.py:22` read_text [encoding='utf-8'] — **read-only.** _project_vision_template_text reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/governance_completion.py:27` read_text [encoding='utf-8'] — **read-only.** _constitution_template reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/governance_completion.py:35` read_text [encoding='utf-8'] — **read-only.** vision_needs_completion reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/governance_completion.py:54` read_text [encoding='utf-8'] — **read-only.** constitution_needs_completion reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/governance_completion.py:55` read_text [encoding='utf-8'] — **read-only.** constitution_needs_completion reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/gui_app_routes_planning.py:184` read_text [encoding='utf-8'] — **rewrite.** Rollback copy of a user planning file. CRLF and a lone CR become \n; U+0085, U+2028 and U+2029 do not (S1, S5). The success path is read_snapshot/write_snapshot in this file, which does the same to CRLF and CR.
- `specy_road/gui_app_routes_planning.py:192` write_text [encoding='utf-8'] — **rewrite.** Writes that rollback string. On this host write_text does not add a further change (S1).
- `specy_road/gui_app_routes_workspace.py:141` read_text [encoding='utf-8'] — **rewrite.** Rollback copy of a user file under shared/. CRLF and a lone CR become \n; the three Unicode breaks do not (S1). A successful save uses write_snapshot in gui_app_routes_planning.py.
- `specy_road/gui_app_routes_workspace.py:152` write_text [encoding='utf-8'] — **rewrite.** Writes that rollback string. On this host write_text does not add a further change (S1).
- `specy_road/harness_instruction_files.py:129` read_text [encoding='utf-8'] — **read-only.** _frontmatter reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/harness_instruction_files.py:148` read_text [encoding='utf-8'] — **read-only.** _imports_in reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/harness_instruction_files.py:153` splitlines — **read-only.** _imports_in splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/harness_instruction_files.py:239` splitlines [keepends=True] — **read-only.** claude_memory_loaded splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/harness_instruction_files.py:240` splitlines — **read-only.** claude_memory_loaded splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/history_cache.py:79` read_text [encoding='utf-8'] — **read-only (generated-file input).** load_cache parses a JSON file and writes values from it. JSON does not allow a raw CR in a string, and a string's five are escapes that json.loads restores, so read_text changes only whitespace between tokens and the values keep all five (S6, S15). Not on the fix list.
- `specy_road/history_git.py:86` splitlines — **read-only.** is_first_parent_ancestor splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/history_git.py:140` splitlines — **read-only.** ls_tree_blobs splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/history_walk.py:72` splitlines — **read-only (generated-file input).** parse_log splits command output (git, a verifier, ssh-keygen or a harness), not a file's text, and writes the lines specy-road chose into a record, event or packet. That written text is `\n`-only text specy-road wrote itself. Not on the fix list.
- `specy_road/init_project.py:136` read_text [encoding='utf-8'] — **read-only.** _record_layout compares the manifest with json.dumps of the new one. A mismatch writes that fresh dump through _save_manifest, not this read. The five inside a JSON string load back equal (S15).
- `specy_road/init_project.py:248` read_text [encoding='utf-8'] — **read-only (generated-file input).** _scaffold copies a template shipped in the package into a file specy-road writes. The 147 data files under `specy_road/` contain none of the five except one bundled GUI script that this call does not read (S17), so nothing reaches the copy to change. Not on the fix list.
- `specy_road/managed_block.py:129` splitlines — **read-only (generated-file input).** render_block carries a path, id, model name or signature, not prose, into a file specy-road writes. Not on the fix list.
- `specy_road/managed_block.py:219` write_text [encoding='utf-8',newline=''] — **rewrite.** Rewrites a user file specy-road manages, with newline=''. All five are stored unchanged (S10 write). M22.81 already fixed this write.
- `specy_road/managed_block.py:252` read_text [encoding='utf-8'] — **read-only.** write_owned_file reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/managed_block.py:272` splitlines [keepends=True] — **read-only.** agent_file_lines_outside_block splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/nested_repos.py:362` splitlines — **read-only (generated-file input).** nested_changes splits command output (git, a verifier, ssh-keygen or a harness), not a file's text, and writes the lines specy-road chose into a record, event or packet. That written text is `\n`-only text specy-road wrote itself. Not on the fix list.
- `specy_road/nested_repos.py:411` splitlines — **read-only.** checked_out_in splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/nested_repos.py:638` splitlines — **read-only.** unpushed_branches splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/node_activity.py:79` splitlines — **read-only.** last_commit_dates splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/orchestration/claims.py:36` read_text [encoding='utf-8'] — **read-only.** read_claims parses JSON or YAML. The file's original bytes are not written back, and a value's five line-break characters are a parser concern only when a later dump uses them.
- `specy_road/orchestration/guard/session_presence.py:127` read_text [encoding='utf-8'] — **read-only.** load_session parses the YAML record. start_session's yaml.safe_dump write is the site, and every value it writes loads back with all five (S9).
- `specy_road/orchestration/harness/harness_facts.py:83` read_text [encoding='utf-8'] — **read-only.** schema_errors parses JSON or YAML. The file's original bytes are not written back, and a value's five line-break characters are a parser concern only when a later dump uses them.
- `specy_road/orchestration/harness/harness_facts.py:92` read_text [encoding='utf-8'] — **read-only (generated-file input).** load_facts copies a template shipped in the package into a file specy-road writes. The 147 data files under `specy_road/` contain none of the five except one bundled GUI script that this call does not read (S17), so nothing reaches the copy to change. Not on the fix list.
- `specy_road/orchestration/harness/harness_facts.py:272` read_text [encoding='utf-8'] — **rewrite.** Reads a model profile and, when access.cli is rewritten, the translated text is written back. CRLF and a lone CR become \n; the three Unicode breaks stay in the slices (S1).
- `specy_road/orchestration/harness/harness_facts.py:281` read_text [encoding='utf-8'] — **rewrite.** Same read of the profiles README before the harness block is replaced (S1).
- `specy_road/orchestration/harness/harness_facts.py:302` splitlines — **read-only.** identifiers splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/orchestration/harness/harness_facts.py:305` splitlines — **read-only.** identifiers splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/orchestration/harness/harness_facts.py:326` read_text [encoding='utf-8'] — **round-trip.** Reads a capture specy-road stored. CRLF and a lone CR in that file become \n; the three Unicode breaks do not (S1). A capture this host just wrote with write_text is \n-only, so those two arrive only if the tool output contained them.
- `specy_road/orchestration/harness/harness_facts.py:387` write_text [encoding='utf-8'] — **round-trip.** Writes that capture. On this host write_text keeps all five if they are in the string (S1).
- `specy_road/orchestration/model_profiles.py:130` splitlines — **read-only (generated-file input).** _split parses a YAML file and writes values from it. PyYAML reads a raw CR or CRLF as the same line break as `\n`, so read_text's translation does not change what safe_load returns (S18). The Unicode breaks are a parser concern, covered where the values are dumped (S8, S9). Not on the fix list.
- `specy_road/orchestration/model_profiles.py:142` splitlines — **read-only.** _sections splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/orchestration/model_profiles.py:247` read_text [encoding='utf-8'] — **read-only (generated-file input).** load_profile parses a YAML file and writes values from it. PyYAML reads a raw CR or CRLF as the same line break as `\n`, so read_text's translation does not change what safe_load returns (S18). The Unicode breaks are a parser concern, covered where the values are dumped (S8, S9). Not on the fix list.
- `specy_road/orchestration/records/__init__.py:23` read_text [encoding='utf-8'] — **rewrite.** Shared reader used by add_lesson on constraints/review-lessons.md. read_text turns CRLF and a lone CR into \n before the split (S1). Chore JSON reads through it do not write the bytes back.
- `specy_road/orchestration/records/__init__.py:29` write_text [encoding='utf-8'] — **rewrite.** Shared writer for that lessons text and for a generated decisions dump. On this host it does not add a further change (S1); the lessons damage is already in the string.
- `specy_road/orchestration/records/chore_garden_due.py:34` read_text [encoding='utf-8'] — **read-only.** garden_due parses JSON or YAML. The file's original bytes are not written back, and a value's five line-break characters are a parser concern only when a later dump uses them.
- `specy_road/orchestration/records/decisions.py:85` read_text [encoding='utf-8'] — **read-only.** _validator parses JSON or YAML. The file's original bytes are not written back, and a value's five line-break characters are a parser concern only when a later dump uses them.
- `specy_road/orchestration/records/decisions.py:268` splitlines — **read-only.** _unfenced_lines splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/orchestration/records/decisions.py:296` splitlines — **read-only.** recorded_on_sheet splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/orchestration/records/review_lessons.py:33` read_text [encoding='utf-8'] — **read-only (generated-file input).** bundled_header copies a template shipped in the package into a file specy-road writes. The 147 data files under `specy_road/` contain none of the five except one bundled GUI script that this call does not read (S17), so nothing reaches the copy to change. Not on the fix list.
- `specy_road/orchestration/records/review_lessons.py:39` splitlines — **read-only (generated-file input).** parse_lessons splits the Lessons section, and each rule, example and from value goes into the reviewer prompt (reviewer_lesson_lines, role_prompt.py:475). A rule containing any of the five is cut there and its tail is dropped (S16). Under A1 this read is not a site; the write it feeds is classified on its own line.
- `specy_road/orchestration/records/review_lessons.py:74` splitlines — **rewrite.** Splits the user lessons file and rejoins with \n. All five in an existing line become \n (S2, S3).
- `specy_road/orchestration/records/review_lessons.py:86` splitlines — **rewrite.** The inserted block is split the same way and joined into that file (S2).
- `specy_road/orchestration/role_prompt_cli.py:176` splitlines — **read-only (generated-file input).** claimed_worktree splits command output (git, a verifier, ssh-keygen or a harness), not a file's text, and writes the lines specy-road chose into a record, event or packet. That written text is `\n`-only text specy-road wrote itself. Not on the fix list.
- `specy_road/orchestration/roster_generate.py:115` read_text [encoding='utf-8'] — **rewrite.** Reads roadmap/orchestration.yaml. A CRLF file and a lone CR inside a quoted value become \n when an entry is added; a quoted U+0085 survives (S4).
- `specy_road/orchestration/roster_generate.py:120` splitlines [keepends=True] — **rewrite.** keepends join is an identity for all five (S2). It does not itself change them; the read on line 115 already turned CRLF and CR into \n.
- `specy_road/orchestration/roster_generate.py:131` write_text [encoding='utf-8'] — **rewrite.** Writes the spliced roster. On this host write_text does not add a further change (S1, S4).
- `specy_road/orchestration/roster_local.py:43` read_text [encoding='utf-8'] — **read-only (generated-file input).** load_local_roster parses a YAML file and writes values from it. PyYAML reads a raw CR or CRLF as the same line break as `\n`, so read_text's translation does not change what safe_load returns (S18). The Unicode breaks are a parser concern, covered where the values are dumped (S8, S9). Not on the fix list.
- `specy_road/orchestration/state.py:243` splitlines — **read-only.** _git_worktrees splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/orchestration/state.py:353` splitlines — **read-only.** _config_assignment splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/orchestration/state.py:606` splitlines — **read-only.** _hold_lines splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/orchestration/workers/worker_adapter_codex.py:80` splitlines — **read-only (generated-file input).** thread_model carries a path, id, model name or signature, not prose, into a file specy-road writes. Not on the fix list.
- `specy_road/orchestration/workers/worker_adapter_codex.py:80` read_text — **read-only (generated-file input).** thread_model carries a path, id, model name or signature, not prose, into a file specy-road writes. Not on the fix list.
- `specy_road/orchestration/workers/worker_adapter_parsers.py:25` read_text [encoding='utf-8'] — **round-trip.** _text reads the launch prompt and returns it to the harness. The prompt can contain a title's five characters (S13). CR and CRLF become \n on this read (S14). U+0085, U+2028, and U+2029 stay.
- `specy_road/orchestration/workers/worker_adapters.py:188` read_text [encoding='utf-8'] — **read-only.** reviewer_launch parses JSON or YAML. The file's original bytes are not written back, and a value's five line-break characters are a parser concern only when a later dump uses them.
- `specy_road/orchestration/workers/worker_adapters.py:296` splitlines — **read-only (generated-file input).** transcript_limit quotes one line, or a short snippet, of a log, transcript or note into a diagnostic (an event, a run reason or a refusal). The line is cut where the check that found it cut it, so the quote points at the line refused. Not on the fix list.
- `specy_road/orchestration/workers/worker_adapters.py:296` read_text [encoding='utf-8'] — **read-only (generated-file input).** transcript_limit quotes one line, or a short snippet, of a log, transcript or note into a diagnostic (an event, a run reason or a refusal). The line is cut where the check that found it cut it, so the quote points at the line refused. Not on the fix list.
- `specy_road/orchestration/workers/worker_adapters.py:366` splitlines — **read-only (generated-file input).** create_chat splits command output (git, a verifier, ssh-keygen or a harness), not a file's text, and writes the lines specy-road chose into a record, event or packet. That written text is `\n`-only text specy-road wrote itself. Not on the fix list.
- `specy_road/orchestration/workers/worker_lease.py:229` splitlines — **read-only.** _hook_lines splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/orchestration/workers/worker_lease.py:229` read_text [encoding='utf-8'] — **read-only.** _hook_lines reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/orchestration/workers/worker_lease.py:238` splitlines — **read-only (generated-file input).** _hook_prompts splits a JSONL file that specy-road writes with json.dumps and its default ensure_ascii, which escapes all five, so no split falls inside a record and each parsed value keeps them. Values are written onward through json.dumps again. Not on the fix list.
- `specy_road/orchestration/workers/worker_lease.py:238` read_text [encoding='utf-8'] — **read-only (generated-file input).** _hook_prompts splits a JSONL file that specy-road writes with json.dumps and its default ensure_ascii, which escapes all five, so no split falls inside a record and each parsed value keeps them. Values are written onward through json.dumps again. Not on the fix list.
- `specy_road/orchestration/workers/worker_lease.py:253` splitlines — **read-only (generated-file input).** _diff_stat splits command output (git, a verifier, ssh-keygen or a harness), not a file's text, and writes the lines specy-road chose into a record, event or packet. That written text is `\n`-only text specy-road wrote itself. Not on the fix list.
- `specy_road/orchestration/workers/worker_lease.py:362` write_text [encoding='utf-8'] — **round-trip.** Writes a uuid this process generated. The five are not in it (S1).
- `specy_road/orchestration/workers/worker_lease.py:383` read_text [encoding='utf-8'] — **read-only.** _read_id reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/orchestration/workers/worker_lease.py:407` splitlines — **read-only (generated-file input).** _why splits command output (git, a verifier, ssh-keygen or a harness), not a file's text, and writes the lines specy-road chose into a record, event or packet. That written text is `\n`-only text specy-road wrote itself. Not on the fix list.
- `specy_road/orchestration/workers/worker_lease.py:426` splitlines — **read-only.** _lease_refs splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/orchestration/workers/worker_ops.py:300` write_text [encoding='utf-8'] — **round-trip.** Copies the generated brief into the worker tree. The read on this line turns CR and CRLF into \n before the write (S13). Both the read and the write on this line are this copy.
- `specy_road/orchestration/workers/worker_ops.py:300` read_text [encoding='utf-8'] — **round-trip.** The read half of that brief copy. CR and CRLF in the brief become \n (S13). U+0085, U+2028, and U+2029 stay.
- `specy_road/orchestration/workers/worker_ops.py:302` write_text [encoding='utf-8'] — **round-trip.** Writes render_brief when the source brief is missing. All five can be in that text (S13). On this host write_text keeps them (S1). When os.linesep is \r\n, every \n expands (S12).
- `specy_road/orchestration/workers/worker_ops.py:454` write_text [encoding='utf-8'] — **round-trip.** Writes the launch prompt from build_prompt, which inlines render_brief, so the title's five characters can be in the file (S13). On this host write_text keeps them (S1).
- `specy_road/orchestration/workers/worker_ops.py:765` write_text [encoding='utf-8'] — **round-trip.** Writes the follow-up prompt from the caller's text. That string is not a roadmap title and can still contain a raw CRLF. On this host write_text keeps it (S1). When os.linesep is \r\n, that CRLF expands (S12).
- `specy_road/orchestration/workers/worker_outbox.py:67` read_text [encoding='utf-8'] — **read-only.** begin_op returns the loaded op as the replay result. That value is not written back. The write in this function is a new pending record when the file is absent.
- `specy_road/orchestration/workers/worker_outbox.py:92` read_text [encoding='utf-8'] — **read-only.** lookup_op parses JSON or YAML. The file's original bytes are not written back, and a value's five line-break characters are a parser concern only when a later dump uses them.
- `specy_road/orchestration/workers/worker_outbox.py:103` read_text [encoding='utf-8'] — **read-only.** complete_op parses the op record. Its yaml.safe_dump write is the site, and every value loads back with all five (S9).
- `specy_road/orchestration/workers/worker_process.py:153` splitlines — **read-only.** group_members splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/orchestration/workers/worker_process.py:326` splitlines — **read-only.** _process_table splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/orchestration/workers/worker_reconcile.py:84` splitlines — **read-only (generated-file input).** _untracked splits command output (git, a verifier, ssh-keygen or a harness), not a file's text, and writes the lines specy-road chose into a record, event or packet. That written text is `\n`-only text specy-road wrote itself. Not on the fix list.
- `specy_road/orchestration/workers/worker_reconcile.py:112` splitlines — **read-only.** own_contract splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/orchestration/workers/worker_reconcile.py:123` read_text [encoding='utf-8'] — **read-only.** _brief_unchanged reads the generated brief and compares own_contract with a fresh render. It does not write the brief back. CR and CRLF become \n on this read, and own_contract still compares equal for all five because splitlines drops the break on both sides (S13).
- `specy_road/orchestration/workers/worker_reconcile.py:260` read_text [encoding='utf-8'] — **read-only (generated-file input).** sync_marks parses a YAML file and writes values from it. PyYAML reads a raw CR or CRLF as the same line break as `\n`, so read_text's translation does not change what safe_load returns (S18). The Unicode breaks are a parser concern, covered where the values are dumped (S8, S9). Not on the fix list.
- `specy_road/orchestration/workers/worker_runner.py:527` read_text [encoding='utf-8'] — **read-only.** main parses JSON or YAML. The file's original bytes are not written back, and a value's five line-break characters are a parser concern only when a later dump uses them.
- `specy_road/orchestration/workers/worker_runner.py:571` splitlines — **read-only (generated-file input).** last_error_line quotes one line, or a short snippet, of a log, transcript or note into a diagnostic (an event, a run reason or a refusal). The line is cut where the check that found it cut it, so the quote points at the line refused. Not on the fix list.
- `specy_road/orchestration/workers/worker_sandbox.py:187` read_text [encoding='utf-8'] — **read-only.** linked_worktree reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/orchestration/workers/worker_sandbox.py:189` read_text [encoding='utf-8'] — **read-only.** linked_worktree reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/orchestration/workers/worker_sandbox.py:247` read_text [encoding='utf-8'] — **read-only.** _refresh_claude_config reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/orchestration/workers/worker_sandbox.py:251` write_text [encoding='utf-8'] — **round-trip.** Writes a directory path this command records. The five are not in it (S1).
- `specy_road/orchestration/workers/worker_state.py:84` read_text [encoding='utf-8'] — **read-only.** _validator parses JSON or YAML. The file's original bytes are not written back, and a value's five line-break characters are a parser concern only when a later dump uses them.
- `specy_road/orchestration/workers/worker_state.py:377` splitlines — **read-only.** _last_logged_seq splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/orchestration/workers/worker_state.py:377` read_text [encoding='utf-8'] — **read-only.** _last_logged_seq reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/orchestration/workers/worker_state.py:391` splitlines — **read-only (generated-file input).** events_since splits a JSONL file that specy-road writes with json.dumps and its default ensure_ascii, which escapes all five, so no split falls inside a record and each parsed value keeps them. Values are written onward through json.dumps again. Not on the fix list.
- `specy_road/orchestration/workers/worker_state.py:391` read_text [encoding='utf-8'] — **read-only (generated-file input).** events_since splits a JSONL file that specy-road writes with json.dumps and its default ensure_ascii, which escapes all five, so no split falls inside a record and each parsed value keeps them. Values are written onward through json.dumps again. Not on the fix list.
- `specy_road/orchestration_config.py:68` read_text [encoding='utf-8'] — **read-only.** _schema_validator parses JSON or YAML. The file's original bytes are not written back, and a value's five line-break characters are a parser concern only when a later dump uses them.
- `specy_road/orchestration_config.py:168` read_text [encoding='utf-8'] — **read-only.** _overlay_roster parses JSON or YAML. The file's original bytes are not written back, and a value's five line-break characters are a parser concern only when a later dump uses them.
- `specy_road/orchestration_config.py:267` read_text [encoding='utf-8'] — **read-only.** load_orchestration_config reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/orchestration_pinned.py:137` read_text [encoding='utf-8'] — **read-only.** roster_report reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/orchestration_pinned.py:224` read_text [encoding='utf-8'] — **read-only.** _pinned_at reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/orchestration_pinned.py:425` read_text [encoding='utf-8'] — **read-only.** _worktree_source reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/orchestration_pinned.py:428` read_text [encoding='utf-8'] — **read-only.** _worktree_source reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/planning_scaffold_check.py:39` read_text [encoding='utf-8'] — **read-only.** scaffold_sheet reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/planning_scaffold_check.py:73` read_text [encoding='utf-8'] — **read-only.** needs_approach_line reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/planning_sheet_bootstrap.py:45` splitlines — **read-only.** _level2_titles_from_template splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/planning_sheet_bootstrap.py:45` read_text [encoding='utf-8'] — **read-only.** _level2_titles_from_template reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/planning_sheet_bootstrap.py:132` read_text [encoding='utf-8'] — **read-only (generated-file input).** render_planning_sheet_template returns the package planning template, which scaffold_planning writes into a new sheet. Under A1 that write is the site. The template contains none of the five (S17).
- `specy_road/planning_sheet_bootstrap.py:140` read_text [encoding='utf-8'] — **read-only (generated-file input).** render_feature_sheet_template returns the package feature-sheet template, written the same way. It contains none of the five (S17).
- `specy_road/planning_sheet_bootstrap.py:211` splitlines — **read-only.** _section_bodies splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/planning_sheet_bootstrap.py:271` read_text [encoding='utf-8'] — **read-only.** placeholder_sheet reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/pm_publish.py:66` splitlines — **read-only.** _collect_changed_paths splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/pm_publish.py:67` splitlines — **read-only.** _collect_changed_paths splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/pm_publish.py:69` splitlines — **read-only.** _collect_changed_paths splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/pm_publish.py:105` splitlines — **read-only.** _push_remote_missing splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/pm_publish.py:112` splitlines — **read-only.** _push_remote_missing splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/ready_run_checks.py:24` splitlines — **read-only (generated-file input).** tail_warning splits command output (git, a verifier, ssh-keygen or a harness), not a file's text, and writes the lines specy-road chose into a record, event or packet. That written text is `\n`-only text specy-road wrote itself. Not on the fix list.
- `specy_road/ready_run_checks.py:31` splitlines — **read-only (generated-file input).** _tail splits command output (git, a verifier, ssh-keygen or a harness), not a file's text, and writes the lines specy-road chose into a record, event or packet. That written text is `\n`-only text specy-road wrote itself. Not on the fix list.
- `specy_road/red_green.py:75` splitlines — **read-only.** _test_sources splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/red_green.py:206` write_text [encoding='utf-8'] — **round-trip.** Writes front matter this command renders. The five are not left raw in that rendering (S7 is the same dumper family).
- `specy_road/registry_remote_overlay_merge.py:72` splitlines — **read-only.** list_remote_feature_rm_refs splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/registry_yaml.py:80` write_text [encoding='utf-8'] — **round-trip.** Rewrites registry.yaml with dump_registry_text. A value's CRLF, CR, U+0085, U+2028 and U+2029 all load back; U+0085 is escaped, not written raw (S7). M22.81 already fixed this pair.
- `specy_road/repo_lock.py:74` splitlines — **read-only.** _read_holder splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/repo_lock.py:74` read_text [encoding='utf-8'] — **read-only.** _read_holder reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/repo_lock.py:100` read_text [encoding='utf-8'] — **read-only.** _prune_dead_tickets reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/repo_lock.py:113` write_text [encoding='utf-8'] — **round-trip.** Writes a pid token this process builds. The five are not in it (S1).
- `specy_road/repo_ops.py:56` splitlines — **read-only.** dirty_paths splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/review_answer.py:56` read_text [encoding='utf-8'] — **read-only.** output_schema parses JSON or YAML. The file's original bytes are not written back, and a value's five line-break characters are a parser concern only when a later dump uses them.
- `specy_road/review_answer.py:233` read_text [encoding='utf-8'] — **read-only (generated-file input).** _final_answer parses a JSON file and writes values from it. JSON does not allow a raw CR in a string, and a string's five are escapes that json.loads restores, so read_text changes only whitespace between tokens and the values keep all five (S6, S15). Not on the fix list.
- `specy_road/review_caller.py:66` splitlines — **read-only.** _attestation_problem splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/review_defer_rules.py:233` read_text [encoding='utf-8'] — **read-only (generated-file input).** load_markers parses a YAML file and writes values from it. PyYAML reads a raw CR or CRLF as the same line break as `\n`, so read_text's translation does not change what safe_load returns (S18). The Unicode breaks are a parser concern, covered where the values are dumped (S8, S9). Not on the fix list.
- `specy_road/review_defer_rules.py:253` write_text [encoding='utf-8'] — **round-trip.** Rewrites a deferral marker with yaml.safe_dump. All five in a string value load back; they are escaped in the file (S9).
- `specy_road/review_delegate.py:211` splitlines — **read-only (generated-file input).** _attempts quotes one line, or a short snippet, of a log, transcript or note into a diagnostic (an event, a run reason or a refusal). The line is cut where the check that found it cut it, so the quote points at the line refused. Not on the fix list.
- `specy_road/review_delegate_packet.py:35` read_text [encoding='utf-8'] — **read-only.** ensure_packet reads the packet only to extract the commit hash. A title's CR or CRLF becomes \n, and the hash still matches (S14). The packet text is not returned.
- `specy_road/review_files.py:74` read_text [encoding='utf-8'] — **read-only.** _main_checkout reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/review_files.py:79` read_text [encoding='utf-8'] — **read-only.** _main_checkout reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/review_files.py:167` read_text [encoding='utf-8'] — **read-only.** _validator parses JSON or YAML. The file's original bytes are not written back, and a value's five line-break characters are a parser concern only when a later dump uses them.
- `specy_road/review_gate.py:278` read_text [encoding='utf-8'] — **read-only.** delta_problem reads the packet only to search for the full-review mark and the commit line. A title's CR or CRLF becomes \n, and the mark still matches (S14). The packet text is not returned.
- `specy_road/review_gate.py:460` read_text [encoding='utf-8'] — **read-only.** fix_carry_problem does the same search. The mark still matches after the read (S14). The packet text is not returned.
- `specy_road/review_gate_ready.py:205` write_text [encoding='utf-8'] — **round-trip.** Writes the hand-off under test to a temporary READY.md, then load_ready reads that file. The hand-off can still contain a raw CRLF. On this host write_text then read_text_exact returns the same text (S15). When os.linesep is \r\n, `---\nkeep\r\ntail\n` is stored as `b'---\r\nkeep\r\r\ntail\r\n'` before validation (S12). The temporary file is removed. The user's hand-off file is not rewritten. The filename starts with review, so this file matches TRUST.
- `specy_road/review_gate_ready.py:571` read_text [encoding='utf-8'] — **read-only.** _exempt_text reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/review_gate_ready.py:657` splitlines — **read-only.** _unreleased_nonblank splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/review_override.py:121` read_text [encoding='utf-8'] — **read-only.** _markers parses JSON or YAML. The file's original bytes are not written back, and a value's five line-break characters are a parser concern only when a later dump uses them.
- `specy_road/review_override.py:192` splitlines — **read-only.** sheet_tier splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/review_policy_pin.py:138` splitlines — **read-only.** _hint_branch splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/review_policy_pin.py:329` splitlines — **read-only.** _unreadable_as splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/review_policy_pin.py:417` splitlines — **read-only.** newest_registration_commit splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/review_policy_pin.py:430` splitlines — **read-only.** pin_of splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/review_policy_pin.py:486` read_text [encoding='utf-8'] — **read-only.** read_acceptance parses JSON or YAML. The file's original bytes are not written back, and a value's five line-break characters are a parser concern only when a later dump uses them.
- `specy_road/review_pre_existing.py:196` write_text [encoding='utf-8'] — **round-trip.** Round-trip of text this command builds with \n. CRLF, CR, U+0085, U+2028 and U+2029 are not in that output; write_text of an \n-only string reads back identical on this host (S1).
- `specy_road/review_rca.py:366` splitlines — **read-only (generated-file input).** _record_lines quotes a review record's body into the RCA prompt (rca_evidence, role_prompt.py:475), one `> ` line per split line. Each of the five starts a new `> ` line (S16). Under A1 this read is not a site; the write it feeds is classified on its own line.
- `specy_road/review_record_rules.py:254` splitlines — **read-only (generated-file input).** offending_lines quotes one line, or a short snippet, of a log, transcript or note into a diagnostic (an event, a run reason or a refusal). The line is cut where the check that found it cut it, so the quote points at the line refused. Not on the fix list.
- `specy_road/review_record_write.py:354` splitlines — **read-only (generated-file input).** refusal_summary quotes one line, or a short snippet, of a log, transcript or note into a diagnostic (an event, a run reason or a refusal). The line is cut where the check that found it cut it, so the quote points at the line refused. Not on the fix list.
- `specy_road/review_record_write.py:568` read_text [encoding='utf-8'] — **round-trip.** _repair_launch reads back the reviewer prompt specy-road wrote and writes it, plus the parse section, to the `-repair` sibling with replace_file, or swaps it into an inlined argv. The prompt carries the roadmap title (S13). CRLF and a lone CR are dropped from the repair file, and an inlined prompt no longer matches its argv, so the launch is repeated without the repair section (S19). The three Unicode breaks survive.
- `specy_road/review_rejected.py:76` read_text [encoding='utf-8'] — **read-only.** read_rejected_marker reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/review_rejected.py:180` splitlines — **read-only.** _notes_normalised splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/review_signing.py:64` splitlines — **read-only.** notes_digest splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/review_signing.py:104` read_text [encoding='utf-8'] — **read-only (generated-file input).** sign carries a path, id, model name or signature, not prose, into a file specy-road writes. Not on the fix list.
- `specy_road/review_signing.py:130` write_text [encoding='utf-8'] — **round-trip.** Writes a signature file this command just produced. The text is a single signature line, not user prose (S1).
- `specy_road/review_signing.py:132` write_text [encoding='utf-8'] — **round-trip.** Writes one allowed-signers line this command builds (S1).
- `specy_road/review_signing.py:139` splitlines — **read-only (generated-file input).** verify splits command output (git, a verifier, ssh-keygen or a harness), not a file's text, and writes the lines specy-road chose into a record, event or packet. That written text is `\n`-only text specy-road wrote itself. Not on the fix list.
- `specy_road/review_tally.py:109` splitlines — **read-only.** tally_trailers splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/review_tally.py:161` splitlines — **read-only.** completed_leaves splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/review_tally.py:178` splitlines — **read-only.** merge_tally splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/review_target.py:203` splitlines — **read-only.** milestone_review_base splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/review_usage.py:104` read_text [encoding='utf-8'] — **read-only.** _log_turns reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/reviewer_auth.py:77` read_text [encoding='utf-8'] — **read-only.** load_user_settings parses JSON or YAML. The file's original bytes are not written back, and a value's five line-break characters are a parser concern only when a later dump uses them.
- `specy_road/reviewer_run_failure.py:40` read_text [encoding='utf-8'] — **read-only (generated-file input).** _read_json parses a JSON file and writes values from it. JSON does not allow a raw CR in a string, and a string's five are escapes that json.loads restores, so read_text changes only whitespace between tokens and the values keep all five (S6, S15). Not on the fix list.
- `specy_road/roadmap_chunk_utils.py:107` write_text [encoding='utf-8'] — **round-trip.** Writes a JSON rendering. The five inside string values survive JSON (S6). The file's own line endings are the renderer's \n, not a rejoin of the previous bytes.
- `specy_road/roadmap_chunk_utils.py:122` write_text [encoding='utf-8'] — **round-trip.** Writes a JSON rendering. The five inside string values survive JSON (S6). The file's own line endings are the renderer's \n, not a rejoin of the previous bytes.
- `specy_road/roadmap_chunk_utils.py:128` read_text [encoding='utf-8'] — **read-only (generated-file input).** load_json_chunk parses a JSON file and writes values from it. JSON does not allow a raw CR in a string, and a string's five are escapes that json.loads restores, so read_text changes only whitespace between tokens and the values keep all five (S6, S15). Not on the fix list.
- `specy_road/roadmap_crud_ops.py:131` splitlines — **read-only.** run_validate_raise splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/roadmap_gui_settings.py:201` read_text [encoding='utf-8'] — **read-only.** read_settings_file_struct parses the settings JSON. save_settings and set_git_remote_tested_ok write json.dumps at line 222, which is the classified site. The five inside a string value load back equal (S15).
- `specy_road/roadmap_gui_settings.py:222` write_text [encoding='utf-8'] — **round-trip.** Writes a JSON rendering. The five inside string values survive JSON (S6). The file's own line endings are the renderer's \n, not a rejoin of the previous bytes. The settings file is replaced by that rendering. Not on the fix list: the file's own CRLF becomes `\n` because the renderer emits `\n`, the same as every JSON render below.
- `specy_road/runtime_paths.py:132` read_text [encoding='utf-8'] — **read-only.** recorded_project_root parses JSON or YAML. The file's original bytes are not written back, and a value's five line-break characters are a parser concern only when a later dump uses them.
- `specy_road/schema_revision.py:42` read_text [encoding='utf-8'] — **read-only.** _installed_text reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/schema_revision.py:60` read_text [encoding='utf-8'] — **read-only.** revision_text reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/search_sources.py:255` read_text [encoding='utf-8'] — **read-only (generated-file input).** _nodes_in parses a JSON file and writes values from it. JSON does not allow a raw CR in a string, and a string's five are escapes that json.loads restores, so read_text changes only whitespace between tokens and the values keep all five (S6, S15). Not on the fix list.
- `specy_road/search_sources.py:298` read_text [encoding='utf-8'] — **read-only (generated-file input).** _capsule_chunks parses a JSON file and writes values from it. JSON does not allow a raw CR in a string, and a string's five are escapes that json.loads restores, so read_text changes only whitespace between tokens and the values keep all five (S6, S15). Not on the fix list.
- `specy_road/session_file_io.py:37` read_text [encoding='utf-8'] — **round-trip.** Reads a work session file written by yaml.dump(allow_unicode=True) in this module. U+0085 in a value loads back as a space; U+2028, U+2029 and CR survive (S8).
- `specy_road/specyrd_cli.py:29` read_text [encoding='utf-8'] — **read-only.** _note_if_already_initialized parses JSON or YAML. The file's original bytes are not written back, and a value's five line-break characters are a parser concern only when a later dump uses them.
- `specy_road/specyrd_hooks.py:59` read_text [encoding='utf-8'] — **read-only (generated-file input).** _load_json parses a JSON file and writes values from it. JSON does not allow a raw CR in a string, and a string's five are escapes that json.loads restores, so read_text changes only whitespace between tokens and the values keep all five (S6, S15). Not on the fix list.
- `specy_road/specyrd_hooks.py:91` read_text [encoding='utf-8'] — **read-only (generated-file input).** install_orchestration_hooks reads the hook README template and safe_write.write copies it into the user's tree. Under A1 that write is the site. The template contains none of the five (S17).
- `specy_road/specyrd_hooks.py:117` read_text [encoding='utf-8'] — **read-only (generated-file input).** install_pre_push_hook reads the pre-push template, which is written into .git/hooks. The template contains none of the five (S17).
- `specy_road/specyrd_init.py:136` read_text [encoding='utf-8'] — **read-only (generated-file input).** _read_dot_specyrd_readme copies a template shipped in the package into a file specy-road writes. The 147 data files under `specy_road/` contain none of the five except one bundled GUI script that this call does not read (S17), so nothing reaches the copy to change. Not on the fix list.
- `specy_road/specyrd_init.py:139` read_text [encoding='utf-8'] — **read-only (generated-file input).** _read_dot_specyrd_readme copies a template shipped in the package into a file specy-road writes. The 147 data files under `specy_road/` contain none of the five except one bundled GUI script that this call does not read (S17), so nothing reaches the copy to change. Not on the fix list.
- `specy_road/specyrd_init.py:166` read_text [encoding='utf-8'] — **read-only (generated-file input).** _parse parses a JSON file and writes values from it. JSON does not allow a raw CR in a string, and a string's five are escapes that json.loads restores, so read_text changes only whitespace between tokens and the values keep all five (S6, S15). Not on the fix list.
- `specy_road/specyrd_init.py:190` read_text [encoding='utf-8'] — **read-only.** record_running_version parses the manifest JSON and writes json.dumps of it with safe_write.write. The five inside a string value load back equal (S15); the file's own line endings become the renderer's `\n`, as for every JSON render below.
- `specy_road/specyrd_init.py:282` write_text [encoding='utf-8'] — **round-trip.** Writes the default GUI settings JSON constant. The five are not in it (S1).
- `specy_road/specyrd_skills.py:55` read_text [encoding='utf-8'] — **read-only (generated-file input).** _read_template copies a template shipped in the package into a file specy-road writes. The 147 data files under `specy_road/` contain none of the five except one bundled GUI script that this call does not read (S17), so nothing reaches the copy to change. Not on the fix list.
- `specy_road/specyrd_skills.py:55` read_text [encoding='utf-8'] — **read-only (generated-file input).** _read_template copies a template shipped in the package into a file specy-road writes. The 147 data files under `specy_road/` contain none of the five except one bundled GUI script that this call does not read (S17), so nothing reaches the copy to change. Not on the fix list.
- `specy_road/specyrd_skills.py:171` read_text [encoding='utf-8'] — **read-only.** ensure_link compares the existing file with render_skill, the package template. A match after read_text leaves the file unchanged (S10); a mismatch writes render_skill, not this read.
- `specy_road/specyrd_skills.py:203` read_text [encoding='utf-8'] — **read-only.** _is_generated reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/text_sections.py:72` splitlines — **read-only (generated-file input).** split_sections splits a sheet into sections and joins each body with `\n`. Those bodies go into the brief (extract_intent_block), the approach prompt (author_approach.py:112), the lessons in the reviewer prompt (find_section, then parse_lessons, role_prompt.py:475), and the search index. All five become `\n` in a body (S16). Under A1 this read is not a site; the write it feeds is classified on its own line.
- `specy_road/text_sections.py:111` read_text [encoding='utf-8'] — **read-only (generated-file input).** read_text_safely returns planning-sheet and shared-contract text that render_brief inlines into every brief (generate_brief.py:80, do_next_task_pickup_helpers.py:35, worker_ops.py:302) and from there into the role prompt (role_prompt.py:475) and the review packet (review_packet.py:976). search_sources also stores it in the search index. CRLF and a lone CR become `\n` here (S16). Under A1 this read is not a site; the write it feeds is classified on its own line.
- `specy_road/validate_roadmap_runner.py:90` read_text [encoding='utf-8'] — **read-only.** warn_research_register reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/validate_stale_commands.py:261` splitlines — **read-only.** unregistered_commands splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/validate_stale_commands.py:279` read_text [encoding='utf-8'] — **read-only.** _lines_outside_block reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/version_pin.py:31` splitlines — **read-only.** pinned_version splits text to parse, count, quote, or display. The lines are not joined back over the source file.
- `specy_road/version_pin.py:31` read_text [encoding='utf-8'] — **read-only.** pinned_version reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/version_skew.py:61` read_text [encoding='utf-8'] — **read-only.** _read_text reads text to parse, compare, count, or display. This call's text is not written back over the file.
- `specy_road/workflow_prefs.py:58` splitlines — **read-only.** leaf_root splits command or error output for a check or a list. That output is not written back over a source file.
- `specy_road/workflow_prefs.py:93` splitlines — **read-only.** summary_ignore_rules splits command or error output for a check or a list. That output is not written back over a source file.


## What the fix leaf needs

M22.85 should apply M22.81's helper (`read_text_exact`, `split_lines`, and a write that does not translate newlines) on the paths below, and should escape U+0085 in the three `yaml.dump(allow_unicode=True)` writers (`roadmap_id_rewrite_staging`, `brainstorm_session`, `session_file_io`) the way `dump_registry_text` already does. A path whose scratch shows the five already survive is not on this list.

Trust paths are `sr/tools/tier.py`'s `TRUST` expression: a file or directory under `specy_road/` whose name starts with `review`, `finish`, `worker_sandbox`, `worker_runner`, `worker_launch`, `worker_resume`, `runner`, `sandbox`, `launch`, `resume`, `harness_launch`, `secret`, `net`, `signing`, `policy_pin`, `mark_implementation_reviewed`, `orchestration_pinned`, `tool_call_guard`, `role_guard`, `guard`, `nested_repos_land`, `gui_settings_tokens`, `gui_app_routes_publish`, or `llm_client`. Six files on this list match.

| File | What changes | Trust path |
| --- | --- | --- |
| `specy_road/brainstorm_promote.py` | All five, in a user planning sheet (`read_text` plus `splitlines` joined with `\n`). | no |
| `specy_road/orchestration/records/review_lessons.py` | All five, in `constraints/review-lessons.md`. | yes (`review_lessons.py`) |
| `specy_road/orchestration/records/__init__.py` | CRLF and a lone CR, because `add_lesson` reads and writes the lessons file through these two wrappers. | no |
| `specy_road/orchestration/roster_generate.py` | CRLF and a lone CR in `roadmap/orchestration.yaml`. A quoted U+0085 survives the keepends splice. | no |
| `specy_road/gui_app_routes_planning.py` | CRLF and a lone CR in a user planning file. The rollback is `read_text`/`write_text`. The save path is `read_snapshot`/`write_snapshot` in this same file (S5); those two are not `read_text`/`write_text` calls and still change the file. | no |
| `specy_road/gui_app_routes_workspace.py` | CRLF and a lone CR in a user file under `shared/`, on the rollback. A successful save goes through `write_snapshot` above. | no |
| `specy_road/archive_deep.py` | CRLF and a lone CR in a planning-sheet body stored in the capsule and written back on restore. The three Unicode breaks survive JSON. | no |
| `specy_road/bundled_scripts/planning_rename.py` | CRLF and a lone CR in a user planning sheet that is staged after an id rewrite. | no |
| `specy_road/bundled_scripts/roadmap_id_rewrite_staging.py` | CRLF and a lone CR when a sheet is copied into the plan. U+0085 in a registry value becomes a space because this file dumps with `yaml.dump(allow_unicode=True)` instead of `dump_registry_text` (S8). | no |
| `specy_road/bundled_scripts/upgrade_reports.py` | `_migrate_git_workflow` (line 38) reads the user's `roadmap/git-workflow.yaml` with `read_text`, so CRLF and a lone CR become `\n` in the rewritten file. This read does not remove U+0085, U+2028, or U+2029. The merged tree moved this read out of `upgrade.py`, which no longer reads that file. | no |
| `specy_road/checks_config.py` | U+0085, U+2028, and U+2029 in that workflow split a line in `_without_keys` (line 98), so the next legacy key is dropped from the rewritten file. `_first_key_line` (line 112) and the splice in `migrate_text` (line 163) count those characters, and a lone CR, as line ends, so the `checks:` block can be written straight after one of them, inside a comment line for a `\n`-only reader (S11). Fixing only `upgrade_reports.py`'s read leaves these splits in place. | no |
| `specy_road/orchestration/harness/harness_facts.py` | CRLF and a lone CR in a model profile or the profiles README when a render writes them back, and in a capture that actually contains them. | no |
| `specy_road/bundled_scripts/refresh_profiles.py` | The write of that profile or README text. | no |
| `specy_road/bundled_scripts/roadmap_chunk_atomic.py` | CRLF and a lone CR in any file `stage_rename` stages, including a user sheet. The staged text is then written by `fs_atomic.atomic_write_text`. | no |
| `specy_road/bundled_scripts/digest_cli.py` | A roadmap title is copied verbatim into the digest. CR and CRLF in that title are in the body. `digest --check` compares `read_text` with that body, so it reports drift after `safe_write.write` stored the body unchanged (S12). U+0085, U+2028, and U+2029 stay and the check matches. The absolute-path write uses `write_text`, which expands `\n` when `os.linesep` is `\r\n`. | no |
| `specy_road/bundled_scripts/export_roadmap_md.py` | The same check for `roadmap.md`. The title is copied with only `\|` escaped. CR and CRLF make `export --check` report drift (S12). | no |
| `specy_road/finish_land_deterministic.py` | `_reconcile_digest` compares `read_text` with `render_digest`. A title's CR or CRLF makes them differ, and the function writes the digest again (S12). | yes (`finish_land_deterministic.py`) |
| `specy_road/fs_atomic.py` | `atomic_write_text` uses `write_text` with no `newline`. When `os.linesep` is `\r\n`, `keep\r\ntail\n` is stored as `b"keep\r\r\ntail\r\n"` (S12). This host's `\n` linesep does not show that. `AtomicWritePlan.write` sends the renamed planning sheet through this function, so fixing only the read in `roadmap_chunk_atomic.py` still loses CRLF on Windows. `newline=""` on this write keeps the preserved CRLF for every caller. | no |
| `specy_road/bundled_scripts/do_next_task_pickup_helpers.py` | `write_brief` stores `render_brief`. The title's five characters are in that file (S13). `finish_pr_body` reads it back. | no |
| `specy_road/bundled_scripts/generate_brief.py` | The brief CLI writes the same text. | no |
| `specy_road/finish_pr_body.py` | Line 30 reads the brief with `read_text`, so CR and CRLF become `\n` before the brief is placed in the PR body. The heading copies the title, so all five can still be in the body (S13). The write at line 114 must keep them. | yes (`finish_pr_body.py`) |
| `specy_road/orchestration/workers/worker_ops.py` | The brief copy at line 300 reads with `read_text` and writes the translated text. Line 302 writes `render_brief` when the source brief is missing. Line 454 writes the launch prompt, which inlines that brief (S13). Line 765 writes the caller's follow-up text, which can still contain CRLF; Windows expands that write (S12). | no |
| `specy_road/bundled_scripts/role_prompt.py` | `build_prompt` inlines `render_brief`. `reviewer_packet` reads `PACKET.md` with `read_text` and returns that text into the reviewer prompt, so a title's CR or CRLF becomes `\n` before the prompt is written (S14). The delta write is a new `build_packet`, which copies the title again. | no |
| `specy_road/orchestration/workers/worker_adapter_parsers.py` | `_text` reads the launch prompt with `read_text` and returns it to the harness. CR and CRLF in that prompt become `\n` (S14). | no |
| `specy_road/bundled_scripts/do_next_prompt.py` | The executor-prompt heading copies the title, so all five can be in that file (S13). | no |
| `specy_road/bundled_scripts/review_packet.py` | The packet heading copies the title, so all five can be in the packet (S13). DIFF.patch at lines 375 and 605 is `write_text` of a git diff that can still contain CRLF; Windows expands that before the patch is read (S12). | yes (`review_packet.py`) |
| `specy_road/bundled_scripts/author_approach.py` | Line 112 writes the approach prompt with `write_text`. Each ancestor heading copies the parent's roadmap title, so a raw CR or CRLF can be in the string, and that write turns a CRLF into `\r\r\n` when `os.linesep` is `\r\n` (S12). | no |
| `specy_road/brainstorm_prompt.py` | Line 399 writes the shard and session prompts. Session values loaded from YAML can still contain a raw CR or CRLF (S8), which `write_text` expands when `os.linesep` is `\r\n` (S12). | no |
| `specy_road/review_record_write.py` | `_repair_launch` (line 568) reads back the reviewer prompt with `read_text` and writes it into the `-repair` prompt. A title's CR or CRLF is dropped from that file, and an inlined prompt then fails to match its argv, so the launch is repeated without the parse section (S19). | yes (`review_record_write.py`) |
| `specy_road/review_gate_ready.py` | `_ready_errors` writes the hand-off to a temporary READY.md and `load_ready` reads it back. On Windows `---\nkeep\r\ntail\n` becomes `b'---\r\nkeep\r\r\ntail\r\n'` before validation (S12). The temporary file is removed and the user's hand-off file is not rewritten. | yes (`review_gate_ready.py`) |
| `specy_road/brainstorm_session.py` | U+0085 in a session value becomes a space on the next read (`yaml.dump(allow_unicode=True)` plus `read_text` and `yaml.safe_load`, S8). | no |
| `specy_road/session_file_io.py` | U+0085 in a work-session value becomes a space, same dump and read (S8). | no |

`specy_road/orchestration/records/review_lessons.py`, `specy_road/finish_land_deterministic.py`, `specy_road/finish_pr_body.py`, `specy_road/bundled_scripts/review_packet.py`, `specy_road/review_record_write.py`, and `specy_road/review_gate_ready.py` match `TRUST`. The other twenty-six files do not.

These were checked and are not on the list:

- `specy_road/managed_block.py` writes with `newline=""` and its equality check leaves a CRLF file in place (S10). `specy_road/registry_yaml.py` already round-trips all five (S7).
- `specy_road/bundled_scripts/upgrade_generated.py` `regenerate` compares `read_bytes()` with `body.encode("utf-8")`. A title's CR matches. `render_canonical_json` escapes CR and CRLF, so `roadmap_rebalance.py`'s `read_text` comparison stays equal for those two, and the three Unicode breaks are raw and still compare equal (S12).
- `specy_road/agent_guide_block.py` `strip_provenance` (line 52) is the same drop-split, and the result is written into the user's agent file. It reads a shipped template, so it is read-only under A1, and the shipped data contains none of the five (S17).
- `yaml.safe_dump` writers (`review_defer_rules.write_marker`, worker outbox and reconcile marks, session presence) escape the five and load them back (S9). The reads in `complete_op` and `start_session` only parse the record (read-only under A1), and their dumps stay off this list. File-level CRLF becomes `\n` because the dump emits `\n`.
- JSON renders (`roadmap_chunk_utils`, GUI settings at `roadmap_gui_settings.py:222`, hook merges, the manifest in `specyrd_init.record_running_version` and `init_project._record_layout`) keep the five inside string values (S6). Replacing a file with that render changes the file's own line endings to `\n` because the renderer emits `\n`, not because a kept line was split.
- Generated-file inputs (each marked on its line above). Under A1 a read that quotes an authored file into a generated file is read-only at the read, so none of them puts a file on this list. A1 applies even where S16 shows the read or split changing the five: the executor-prompt excerpt (`do_next_prompt.py` lines 122 and 124), the brief's sheet and contract excerpts (`text_sections.py`, `brief_dependency_context.py`), the approach prompt's Intent, the reviewer lessons, the RCA quote, the brainstorm shard cell, the summary in the packet, and `worker message --file`. A file named here is on the list only for a write-site reason given in its row. The other inputs do not change the five: the shipped templates contain none of them (S17); JSON and YAML parses keep the five in their values, and `read_text`'s CR and CRLF translation matches what the parser does (S6, S15, S18); the worker events and interventions JSONL escape them through `json.dumps`; `brainstorm_cli_args._read_records` refuses a JSONL file with a raw U+0085, U+2028 or U+2029 instead of writing a changed value (S16). Command-output splits write `\n`-only text specy-road chose. One-line diagnostic quotes are cut where their check cut them. Paths, ids and signatures are not prose. The CLI `--set` list splits in `roadmap_edit_fields.py` and `roadmap_edit_list_fields.py` make each of the five an item break by design. They are off the list until the maintainer says otherwise.
- The brief, the PR body, the executor prompt, the role prompt, and the review packet also copy the roadmap title, and those files are on the list above (S13). `upgrade_generated.py`'s packed-refs write is git metadata and is not read back to validate a hand-off.

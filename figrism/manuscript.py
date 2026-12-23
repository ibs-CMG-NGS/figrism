"""Checks that a manuscript still agrees with its figures (``figrism manuscript``).

A manuscript is a folder of Markdown files, by default
``docs/manuscripts/<topic>/``. Its text refers to what the repository already
records: result numbers as ``{claim_name}`` placeholders (figrism.claims),
figures and panels of the storyline (``Fig. 2b``), references by citation key
(``[@key]``). Those references go out of date silently when a figure is
rebuilt, renumbered or retired.

``check`` looks each reference up and reports the ones that no longer hold.
The same text and the same build records always give the same report. It says
nothing about whether the prose is right: what a result means, and whether a
sentence stays within a figure's ``claim_boundary``, is the author's to judge.

``preview`` writes a copy with the numbers filled in, for reading.

What is read as text: everything but the YAML front matter, HTML comments, code
blocks and ``inline code``. Working notes in a manuscript file are left out
between ``<!-- check: off -->`` and ``<!-- check: on -->``.
"""
from __future__ import annotations

import csv
import difflib
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml

from .claims import PLACEHOLDER, scan, table_digest, table_record
from .projects import ProjectError, find_project

MANUSCRIPTS = Path("docs") / "manuscripts"
SETTINGS = "manuscript.yaml"
DEFAULT_FILES = ("outline*.md", "[0-9][0-9]_*/*.md")
TOPIC_CARDS = "00_"                        # working notes on the literature, not manuscript text
PREVIEW_MARK = "<!-- figrism manuscript preview:"
CHECKED_STATES = ("verified", "locked")    # a module in one of these has no open references
LEVELS = ("error", "warning", "info")


# ------------------------------------------------------------------ settings --
@dataclass(frozen=True)
class Manuscript:
    topic: str
    folder: Path
    storyline: Path
    files: list[Path]
    bibliography: Path
    forbidden: list[tuple[re.Pattern, str]]


def _folder(root: Path, topic: str | None) -> Path:
    base = root / MANUSCRIPTS
    if topic:
        for cand in (base / topic, root / topic):
            if cand.is_dir():
                return cand.resolve()
        raise ProjectError(f"no manuscript folder {(MANUSCRIPTS / topic).as_posix()} (or {topic})")
    found = sorted(p for p in base.iterdir() if p.is_dir()) if base.is_dir() else []
    if len(found) == 1:
        return found[0].resolve()
    raise ProjectError(f"no manuscript folder under {MANUSCRIPTS.as_posix()}/" if not found else
                       "name the manuscript: " + ", ".join(p.name for p in found))


def load(root: Path, topic: str | None = None) -> Manuscript:
    """The manuscript of ``topic`` (a folder name under docs/manuscripts/, or a
    folder path in the repository), with its optional ``manuscript.yaml``."""
    root = root.resolve()
    folder = _folder(root, topic)
    path = folder / SETTINGS
    try:
        raw = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}) if path.is_file() else {}
    except yaml.YAMLError as exc:
        raise ProjectError(f"{SETTINGS}: invalid YAML ({exc})") from exc
    known = {"storyline", "files", "bibliography", "forbidden"}
    if not isinstance(raw, dict) or set(raw) - known:
        extra = ", ".join(sorted(map(str, set(raw) - known))) if isinstance(raw, dict) else "not a mapping"
        raise ProjectError(f"{SETTINGS}: unknown key(s): {extra} (known: {', '.join(sorted(known))})")

    name = raw.get("storyline") or folder.name
    storyline = root / "docs" / "storylines" / name / "storyline.yaml"
    if not storyline.is_file():
        raise ProjectError(f"no storyline {storyline.relative_to(root).as_posix()}; name it in {SETTINGS} "
                           "(storyline: <name>)")

    files: list[Path] = []
    for pattern in raw.get("files") or DEFAULT_FILES:
        hits = sorted(p.resolve() for p in folder.glob(pattern) if p.is_file())
        if raw.get("files"):
            if not hits:
                raise ProjectError(f"{SETTINGS}: files: {pattern!r} matches nothing in the manuscript folder")
        else:
            hits = [p for p in hits if not p.parent.name.startswith(TOPIC_CARDS)]
        files += [p for p in hits if p not in files]
    if not files:
        raise ProjectError(f"no manuscript text in {folder.relative_to(root).as_posix()} "
                           f"({', '.join(DEFAULT_FILES)}); list it in {SETTINGS} (files:)")
    outside = [p for p in files if not p.is_relative_to(folder)]
    if outside:
        raise ProjectError(f"{SETTINGS}: files: {outside[0].name} is outside the manuscript folder")

    forbidden = []
    for item in raw.get("forbidden") or []:
        try:
            forbidden.append((re.compile(item["pattern"]), str(item.get("why") or "not for publication")))
        except (TypeError, KeyError, re.error) as exc:
            raise ProjectError(f"{SETTINGS}: forbidden: each item needs a valid 'pattern' ({exc})") from exc
    return Manuscript(folder.name, folder, storyline, files,
                      folder / (raw.get("bibliography") or "references.bib"), forbidden)


# ---------------------------------------------------------------------- text --
_FRONT = re.compile(r"\A---\n(.*?)\n---[ \t]*(?:\n|\Z)", re.S)
_OFF = re.compile(r"<!--\s*check:\s*off\s*-->.*?(?:<!--\s*check:\s*on\s*-->|\Z)", re.S)
_FENCE = re.compile(r"^[ \t>]*(`{3,}|~{3,}).*?(?:^[ \t>]*\1[^\n]*$|\Z)", re.S | re.M)
_COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.S)
_CODE = re.compile(r"(`+)(?!`).+?(?<!`)\1(?!`)", re.S)


def _blank(m: re.Match) -> str:
    return re.sub(r"[^\n]", " ", m.group(0))


def visible(text: str, off: bool = True, code: bool = True) -> str:
    """``text`` with what is not manuscript prose blanked out, same length and
    lines. ``off=False`` keeps the parts between check: off/on, ``code=False``
    inline code."""
    text = _FRONT.sub(_blank, text)
    if off:
        text = _OFF.sub(_blank, text)
    text = _COMMENT.sub(_blank, _FENCE.sub(_blank, text))
    return _CODE.sub(_blank, text) if code else text


def _line(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


# ---------------------------------------------------------- figure citations --
_HEAD = re.compile(r"\b(?:(?P<group>Supplementary|Suppl?\.?|Extended\s+Data|ED|Main)\s+)?"
                   r"(?P<kind>Figures?|Figs?\.?|Tables?)\s+(?=S?\d)")
_NUMBER = re.compile(r"(S?)(\d+)(?!\.?\d)")
_NUMBER_RANGE = re.compile(r"\s?[–—-]\s?S?(\d+)(?![\w.]*\d)(?![a-zA-Z])")
_PANEL = re.compile(r"([a-z])(?:\s?[–—-]\s?([a-z]))?(?![A-Za-z0-9]|[–—-]\w)")
_COMMA = re.compile(r"\s*,\s*(?!and\b)")
_AND = re.compile(r"\s*(?:,\s*)?(?:and\b|&)\s*")
_AFTER_LISTED = re.compile(r"\s*(?:[,;:.)\]*&]|and\b|\Z)")
_NOT_A_PANEL = re.compile(r"\s*[=<>≤≥]")          # "Fig. 1b, p < 0.05"

Slot = tuple[str, str, int]               # ("figure" | "table", "main" | "supp" | "ed", number)


def _letters(first: str, last: str | None) -> list[str]:
    return [chr(c) for c in range(ord(first), ord(last or first) + 1)]


def _panels(text: str, pos: int) -> tuple[list[str], int]:
    """Panel letters right after a figure number: ``b``, ``a-c``, ``a, b and d``."""
    m = _PANEL.match(text, pos)
    if not m:
        return [], pos
    out, pos = _letters(*m.groups()), m.end()
    while True:
        for sep, strict in ((_COMMA, True), (_AND, False)):
            s = sep.match(text, pos)
            m = _PANEL.match(text, s.end()) if s else None
            # after a comma only a letter that ends the list or is followed by more of it
            # ("Fig. 1a, a second array" names one panel)
            if m and m.group(1) != "a" and not _NOT_A_PANEL.match(text, m.end()) \
                    and (not strict or _AFTER_LISTED.match(text, m.end())):
                break
        else:
            return out, pos
        out += _letters(*m.groups())
        pos = m.end()


def figure_citations(text: str) -> list[tuple[int, Slot, list[str]]]:
    """``(position, slot, panels)`` for every figure and table the text cites.

    Reads ``Fig 3a``, ``Figs. 1–3``, ``Fig. S1a, b``, ``Fig 5b, 5c``,
    ``Supplementary Fig. 2``, ``Extended Data Fig. 1c``, ``Tables 1 and 2``."""
    out = []
    for head in _HEAD.finditer(text):
        word, group = head.group("kind"), (head.group("group") or "").lower()
        kind = "table" if word.startswith("Table") else "figure"
        plural = word.rstrip(".").endswith("s")
        base = "supp" if group.startswith("sup") else "ed" if group.startswith("e") else "main"
        pos, first = head.end(), None
        while True:
            m = _NUMBER.match(text, pos)
            if not m:
                break
            number, where = int(m.group(2)), base if base == "ed" else "supp" if m.group(1) else base
            attached = _PANEL.match(text, m.end())
            # "Fig. 5b, 5c" and "Fig 5, S3" go on; "Fig. 5b, 3 h" does not
            if first is not None and not plural and not m.group(1) and not (attached and number == first):
                break
            at = pos
            pos = m.end()
            numbers = [number]
            if plural and not attached and (r := _NUMBER_RANGE.match(text, pos)) and int(r.group(1)) > number:
                numbers, pos = list(range(number, int(r.group(1)) + 1)), r.end()
            panels, pos = _panels(text, pos)
            out += [(at, (kind, where, n), panels) for n in numbers]
            first = number
            sep = _AND.match(text, pos) or _COMMA.match(text, pos)
            if not sep:
                break
            pos = sep.end()
    return out


def slot_name(slot: Slot) -> str:
    kind, group, n = slot
    kind = kind.capitalize()
    return {"main": f"Main {kind} {n}", "supp": f"Supplementary {kind} S{n}", "ed": f"Extended Data {kind} {n}"}[group]


def _slot(label: str) -> Slot | None:
    found = figure_citations(label)
    return found[0][1] if found else None


_PANEL_NOTE = re.compile(r"\W*Panels?\s+(?=[A-Za-z]\b)", re.I)


def spec_panels(notes: list[str]) -> set[str]:
    """Panel letters a FigureSpec describes: its notes start ``Panel a: ...`` or ``Panels b-d: ...``."""
    out: set[str] = set()
    for note in notes:
        if m := _PANEL_NOTE.match(note):
            out.update(_panels(note.lower(), m.end())[0])
    return out


# ---------------------------------------------------------------- references --
_CITE = re.compile(r"(?<![\w@./:])@([A-Za-z0-9_](?:[\w:.#$%&+?<>~/-]*\w)?)")
_BIB_ENTRY = re.compile(r"^[ \t]*@(\w+)\s*[{(]\s*([^,\s{}()]+)\s*,", re.M)


def bib_keys(text: str) -> list[str]:
    return [m.group(2) for m in _BIB_ENTRY.finditer(text) if m.group(1).lower() not in ("comment", "string", "preamble")]


# -------------------------------------------------------------- what is known --
@dataclass
class Evidence:
    """What the storyline's figures and tables have recorded."""
    slots: dict[Slot, str] = field(default_factory=dict)              # slot -> its label in the storyline
    panels: dict[Slot, set[str]] = field(default_factory=dict)        # only figures whose spec names panels
    claims: dict[str, dict[str, dict]] = field(default_factory=dict)  # name -> {slot label: {"value", "source"}}
    problems: list[tuple[str, str, str]] = field(default_factory=list)      # (level, code, message)


def evidence(root: Path, ms: Manuscript) -> Evidence:
    from .cli import _specs
    from .config import get_config
    try:
        story = yaml.safe_load(ms.storyline.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ProjectError(f"{ms.storyline.name}: invalid YAML ({exc})") from exc
    ev = Evidence()
    for entry in [*(story.get("figures") or []), *(story.get("tables") or [])]:
        if slot := _slot(str(entry.get("slot", ""))):
            ev.slots[slot] = entry["slot"]
    for entry in story.get("figures") or []:
        label, number = str(entry.get("slot", "")), int(entry.get("figure_number") or 1)
        try:
            project = find_project(root, entry.get("project", ""))
        except ProjectError as exc:
            ev.problems.append(("error", "figure-project", f"{label}: {exc}"))
            continue
        spec = next((s for s in _specs(root, project) if s.number == number), None)
        slot = _slot(label)
        if spec is not None and slot and (letters := spec_panels(spec.panel_notes)):
            ev.panels[slot] = letters
        hits = sorted(get_config(project.config).figures_root.glob(
            f"figure_{number:02d}_*/figure_{number:02d}.provenance.json"))
        try:
            record = json.loads(hits[0].read_text(encoding="utf-8")) if hits else None
        except ValueError:
            record = None
        if record is None:
            ev.problems.append(("warning", "figure-not-built", f"{label} has no build record here, so its numbers are "
                                f"unknown; run `figrism build {project.name}`"))
            continue
        for name, v in (record.get("claims") or {}).items():
            ev.claims.setdefault(name, {})[label] = v
    for entry in story.get("tables") or []:
        table = root / str(entry.get("file") or "")
        record_file = table_record(table) if entry.get("file") else None
        if record_file is None or not record_file.is_file():
            continue                                    # a table need not record numbers
        label = str(entry.get("slot", ""))
        try:
            record = json.loads(record_file.read_text(encoding="utf-8"))
            current = table.is_file() and record["sha256"] == table_digest(table)
            recorded = dict(record["claims"])
        except (ValueError, KeyError, TypeError):
            current = False
        if not current:
            again = f"run {entry['generator']}" if entry.get("generator") else "run its generator"
            ev.problems.append(("error", "table-claims-stale", f"{label}: {record_file.name} does not belong to the "
                                f"present {table.name}, so its numbers are not used; {again} again"))
            continue
        for name, v in recorded.items():
            ev.claims.setdefault(name, {})[label] = v
    return ev


def _values(ev: Evidence, name: str) -> list:
    """The distinct values the figures and tables recorded under ``name``."""
    out: list = []
    for v in ev.claims.get(name, {}).values():
        if not any(type(v.get("value")) is type(o) and v.get("value") == o for o in out):
            out.append(v.get("value"))
    return out


def _filled(ev: Evidence, name: str, spec: str) -> tuple[str | None, tuple[str, str] | None]:
    """The text a placeholder becomes, or ``(code, message)`` saying why it has none."""
    values = _values(ev, name)
    if not values:
        near = difflib.get_close_matches(name, ev.claims, n=3, cutoff=0.75)
        return None, ("claim-missing", f"{{{name}}}: no figure or table of the storyline records this number"
                      + (f" (similar: {', '.join(near)})" if near else ""))
    if len(values) > 1:
        each = "; ".join(f"{label}: {v.get('value')}" for label, v in ev.claims[name].items())
        return None, ("claim-conflict", f"{{{name}}}: recorded with different values ({each})")
    try:
        return format(values[0], spec), None
    except (ValueError, TypeError) as exc:
        return None, ("claim-format", f"{{{name}:{spec}}}: cannot format {values[0]!r} ({exc})")


# --------------------------------------------------------------------- check --
@dataclass(frozen=True)
class Finding:
    level: str
    code: str
    file: str
    line: int
    message: str


def _front_matter(text: str) -> tuple[dict, str | None]:
    m = _FRONT.match(text)
    if not m:
        return {}, None
    try:
        data = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError as exc:
        return {}, str(exc).splitlines()[0]
    return (data, None) if isinstance(data, dict) else ({}, "not a mapping")


def _list(value) -> list:
    return value if isinstance(value, list) else [] if value in (None, "") else [value]


def check(root: Path, topic: str | None = None) -> dict:
    """Look up every number, figure, panel and citation key the manuscript refers
    to. Returns ``{"manuscript", "files", "findings", "summary", "hand_typed"}``;
    a finding of level ``error`` is a reference that does not hold."""
    root = root.resolve()
    ms = load(root, topic)
    ev = evidence(root, ms)
    findings = [Finding(level, code, ms.storyline.relative_to(root).as_posix(), 1, msg)
                for level, code, msg in ev.problems]
    bib = bib_keys(ms.bibliography.read_text(encoding="utf-8")) if ms.bibliography.is_file() else []
    bib_rel = ms.bibliography.relative_to(root).as_posix() if ms.bibliography.is_relative_to(root) else str(ms.bibliography)
    for key in sorted({k for k in bib if bib.count(k) > 1}):
        findings.append(Finding("error", "reference-duplicate", bib_rel, 1, f"{key} is defined more than once"))

    used: set[str] = set()
    unresolved: set[str] = set()
    cited: dict[Slot, set[str]] = {}
    keys: set[str] = set()
    hand_typed: list[dict] = []
    for path in ms.files:
        rel = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8")
        prose = visible(text)

        def add(level: str, code: str, pos: int, message: str) -> None:
            findings.append(Finding(level, code, rel, _line(text, pos), message))

        for m in PLACEHOLDER.finditer(prose):
            name, spec = m.group(1), m.group(2) or ""
            used.add(name)
            shown, problem = _filled(ev, name, spec)
            if problem:
                unresolved.add(name)
                add("error", problem[0], m.start(), problem[1])
            elif not spec and isinstance(_values(ev, name)[0], float) and re.search(r"\.\d{5}|e[+-]?\d", shown):
                add("warning", "claim-unformatted", m.start(), f"{{{name}}} prints as {shown}; give it a format, "
                    f"e.g. {{{name}:.2f}}")

        def cite(pos: int, slot: Slot, panels: list[str]) -> None:
            if slot not in ev.slots:
                add("error", f"{slot[0]}-missing", pos, f"{slot_name(slot)} is not in the storyline")
                return
            cited.setdefault(slot, set()).update(panels)
            wrong = [p for p in panels if slot in ev.panels and p not in ev.panels[slot]]
            if wrong:
                add("error", "panel-missing", pos, f"{ev.slots[slot]} has no panel {', '.join(wrong)} "
                    f"(its spec describes {', '.join(sorted(ev.panels[slot]))})")

        for pos, slot, panels in figure_citations(prose):
            cite(pos, slot, panels)
        for m in _CITE.finditer(prose):
            keys.add(m.group(1))
            if m.group(1) not in bib:
                add("error", "reference-missing", m.start(), f"@{m.group(1)} is not in {ms.bibliography.name}")

        published = PLACEHOLDER.sub(_blank, visible(text, code=False))
        for pattern, why in ms.forbidden:
            for m in pattern.finditer(published):
                add("error", "forbidden-text", m.start(), f"{m.group(0)!r}: {why}")

        front, bad = _front_matter(text)
        if bad:
            add("error", "front-matter", 0, f"the YAML front matter cannot be read ({bad})")
        for key in _list(front.get("verified_refs")):
            if str(key).lstrip("@") not in bib:
                add("error", "reference-missing", 0, f"verified_refs: {key} is not in {ms.bibliography.name}")
        still_open = _list(front.get("unverified_refs"))
        if front.get("status") in CHECKED_STATES and still_open:
            add("error", "reference-open", 0, f"status is {front['status']} but unverified_refs lists "
                f"{len(still_open)} reference(s)")
        for label in [*_list(front.get("cites_figures")), *_list(front.get("cites_tables"))]:
            slot = _slot(str(label))
            if slot and slot not in ev.slots:
                add("error", f"{slot[0]}-missing", 0, f"front matter cites {label}, which is not in the storyline")

        for h in scan(prose):
            if h["kind"] == "claim":
                hand_typed.append({"file": rel, "number": h["number"], "context": h["context"].strip()})

    story_rel = ms.storyline.relative_to(root).as_posix()
    uncited_panels = {}
    for slot, label in ev.slots.items():
        if slot not in cited:
            findings.append(Finding("warning", f"{slot[0]}-uncited", story_rel, 1, f"{label} is never cited"))
        elif left := sorted(ev.panels.get(slot, set()) - cited[slot]):
            uncited_panels[label] = left
            findings.append(Finding("info", "panel-uncited", story_rel, 1,
                                    f"{label}: panel {', '.join(left)} never cited by letter"))
    findings.sort(key=lambda f: (LEVELS.index(f.level), f.file, f.line, f.code, f.message))
    return {
        "manuscript": ms.topic,
        "files": [p.relative_to(root).as_posix() for p in ms.files],
        "findings": [asdict(f) for f in findings],
        "summary": {
            **{level + "s" if level != "info" else level: sum(f.level == level for f in findings) for level in LEVELS},
            "claims_used": len(used), "claims_unresolved": len(unresolved),
            "figures_cited": sum(s[0] == "figure" for s in cited), "figures": sum(s[0] == "figure" for s in ev.slots),
            "panels_uncited": sum(map(len, uncited_panels.values())),
            "references_cited": len(keys), "references": len(set(bib)),
            "hand_typed_numbers": len(hand_typed)},
        "hand_typed": hand_typed,
    }


# ------------------------------------------------------------------- preview --
def preview(root: Path, topic: str | None = None) -> dict:
    """Write the manuscript with its numbers filled in to
    ``outputs/manuscripts/<topic>/preview/``, and ``claims.csv`` beside it: which
    figure or table each number came from. The manuscript itself is not touched."""
    root = root.resolve()
    ms = load(root, topic)
    ev = evidence(root, ms)
    out = root / "outputs" / "manuscripts" / ms.topic / "preview"
    out.mkdir(parents=True, exist_ok=True)
    rows, written, missing = [], [], 0
    for path in ms.files:
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(root).as_posix()
        parts, last = [], 0
        for m in PLACEHOLDER.finditer(visible(text, off=False)):
            name, spec = m.group(1), m.group(2) or ""
            shown, problem = _filled(ev, name, spec)
            if problem:
                shown, missing = f"**[{problem[0]}: {name}]**", missing + 1
            recorded = ev.claims.get(name, {})
            rows.append({"file": rel, "line": _line(text, m.start()), "claim": name, "shown": "" if problem else shown,
                         "recorded_by": "; ".join(recorded),
                         "source": next(iter(recorded.values()), {}).get("source", ""),
                         "problem": problem[0] if problem else ""})
            parts += [text[last:m.start()], shown]
            last = m.end()
        filled = "".join(parts) + text[last:]
        front = _FRONT.match(filled)
        at = front.end() if front else 0
        note = f"{PREVIEW_MARK} generated from {rel}; edit that file, not this one -->\n"
        dst = out / path.relative_to(ms.folder)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(filled[:at] + note + filled[at:], encoding="utf-8", newline="\n")
        written.append(dst)
    # a module that was renamed or removed leaves no old copy behind
    for old in out.rglob("*.md"):
        if old not in written and PREVIEW_MARK in old.read_text(encoding="utf-8"):
            old.unlink()
    table = out / "claims.csv"
    with table.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["file", "line", "claim", "shown", "recorded_by", "source", "problem"])
        w.writeheader()
        w.writerows(rows)
    return {"manuscript": ms.topic, "files": [p.relative_to(root).as_posix() for p in written],
            "claims": table.relative_to(root).as_posix(), "filled": len(rows) - missing, "missing": missing}

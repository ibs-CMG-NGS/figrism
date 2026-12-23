"""`figrism manuscript check|preview` (figrism/manuscript.py) on a synthetic
manuscript: two figures with build records, one clean text, and one fault of
each kind put into it."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from figrism import claims
from figrism import manuscript as ms
from figrism.cli import EXIT_FAILED, EXIT_OK, EXIT_USAGE, main

STORY = """storyline: demo
figures:
  - {slot: "Main Figure 1", project: "lab-fig1", figure_number: 1}
  - {slot: "Supplementary Figure S1", project: "lab-supp1", figure_number: 1}
tables:
  - {slot: "Main Table 1", file: "t.csv"}
"""
CLEAN = """---
status: verified
verified_refs: [lee2020]
cites_figures: ["Fig 1"]
---
# Results

<!-- draft: {not_a_claim} Fig. 9 -->
The treatment raised {n_up:,} genes, {share:.0%} of all (Fig. 1a, b), as before [@lee2020].
Write `{claim_name}` for a number. See Supplementary Fig. S1 and Table 1.

<!-- check: off -->
This was Fig. 7, with {old_name}.
<!-- check: on -->
"""


def _figure(root: Path, name: str, notes: list[str], claims: dict | None):
    for d in ("configs", "figure_specs"):
        (root / d).mkdir(exist_ok=True)
    (root / "configs" / f"config_{name}.yaml").write_text(
        f'project:\n  name: "{name}"\n  spec_pattern: "figure_*_{name}.py"\npaths:\n'
        f'  output_root: "outputs"\n  figures_dir: "{name}/figures"\n', encoding="utf-8")
    (root / "figure_specs" / f"figure_01_{name}.py").write_text(
        "from figrism.spec import FigureSpec\n"
        f"SPEC = FigureSpec(number=1, slug='x', title='t', source_stem='s', primary_code='c', panel_notes={notes!r})\n")
    if claims is not None:
        from figrism.config import get_config
        out = get_config(root / "configs" / f"config_{name}.yaml").figures_root / "figure_01_x"
        out.mkdir(parents=True)
        (out / "figure_01.provenance.json").write_text(json.dumps(
            {"claims": {k: {"value": v, "source": f"{name} table"} for k, v in claims.items()}}), encoding="utf-8")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CONFIG_PATH", raising=False)
    (tmp_path / ".figrism").write_text("")
    _figure(tmp_path, "lab-fig1", ["Panel a: counts.", "Panels b-d: each group."],
            {"n_up": 1234, "share": 0.25, "raw": 0.123456789, "shared": 1, "split": 1, "word": "two"})
    _figure(tmp_path, "lab-supp1", ["All samples."], {"shared": 1, "split": 2})
    (tmp_path / "docs/storylines/demo").mkdir(parents=True)
    (tmp_path / "docs/storylines/demo/storyline.yaml").write_text(STORY, encoding="utf-8")
    folder = tmp_path / "docs/manuscripts/demo"
    (folder / "02_results").mkdir(parents=True)
    (folder / "00_topics").mkdir()
    (folder / "00_topics" / "T01.md").write_text("Fig. 99 and {nothing}", encoding="utf-8")
    (folder / "02_results" / "R01.md").write_text(CLEAN, encoding="utf-8")
    (folder / "references.bib").write_text("@article{lee2020,\n title={x}}\n", encoding="utf-8")
    return tmp_path


def _text(repo: Path) -> Path:
    return repo / "docs/manuscripts/demo/02_results/R01.md"


def _codes(res: dict, level: str = "error") -> list[str]:
    return [f["code"] for f in res["findings"] if f["level"] == level]


def test_a_consistent_manuscript_has_no_errors(repo, capsys):
    res = ms.check(repo, "demo")
    assert _codes(res) == [] and _codes(res, "warning") == []
    assert res["files"] == ["docs/manuscripts/demo/02_results/R01.md"]            # topic cards are not text
    assert [f["message"] for f in res["findings"]] == ["Main Figure 1: panel c, d never cited by letter"]
    assert res["summary"]["claims_used"] == 2 and res["summary"]["figures_cited"] == 2
    assert main(["manuscript", "check"]) == EXIT_OK                                  # the only manuscript
    assert "0 error(s)" in capsys.readouterr().out
    assert ms.check(repo, "demo") == res                                             # same input, same report


@pytest.mark.parametrize("sentence,code", [
    ("{n_upp} genes", "claim-missing"),
    ("{split} genes", "claim-conflict"),
    ("{word:.2f} genes", "claim-format"),
    ("genes (Fig. 2)", "figure-missing"),
    ("genes (Figs. 1–3)", "figure-missing"),
    ("genes (Supplementary Fig. S4b)", "figure-missing"),
    ("genes (Fig. 1e)", "panel-missing"),
    ("genes (Table S1)", "table-missing"),
    ("as before [see @kim2021; @lee2020]", "reference-missing"),
    ("in animal M-0042", "forbidden-text"),
])
def test_each_kind_of_fault_is_found(repo, sentence, code):
    (repo / "docs/manuscripts/demo/manuscript.yaml").write_text(
        "forbidden:\n  - {pattern: 'M-\\d{4}', why: 'internal ID'}\n", encoding="utf-8")
    _text(repo).write_text(CLEAN + sentence + "\n", encoding="utf-8")
    res = ms.check(repo, "demo")
    assert set(_codes(res)) == {code}
    line = next(f["line"] for f in res["findings"] if f["code"] == code)
    assert line == CLEAN.count("\n") + 1
    assert main(["manuscript", "check", "demo"]) == EXIT_FAILED


def test_the_same_value_in_two_figures_is_no_conflict(repo):
    _text(repo).write_text("{shared} (Fig. 1)\n", encoding="utf-8")
    assert _codes(ms.check(repo, "demo")) == []


def test_a_number_without_a_format_is_a_warning(repo):
    _text(repo).write_text(CLEAN + "{raw} and {raw:.2f}\n", encoding="utf-8")
    assert _codes(ms.check(repo, "demo"), "warning") == ["claim-unformatted"]


@pytest.fixture
def table(repo, monkeypatch) -> Path:
    """The storyline's table, whose generator recorded two numbers and saved one."""
    monkeypatch.setattr(claims, "REGISTRY", {})
    path = repo / "t.csv"
    path.write_bytes(b"line,share\na,61.19\n")
    claims.record("table_share", 61.19, source="column share, line a")
    claims.record("other", 1)
    assert claims.save_table(path, ["table_share"]) == repo / "t.claims.json"
    _text(repo).write_text(CLEAN + "{table_share:.1f}% (Table 1)\n", encoding="utf-8")
    return path


def test_a_number_recorded_with_a_table(repo, table):
    assert _codes(ms.check(repo, "demo")) == []
    table.write_bytes(table.read_bytes().replace(b"\n", b"\r\n"))                    # line endings are no change
    assert _codes(ms.check(repo, "demo")) == []
    ms.preview(repo, "demo")
    out = repo / "outputs/manuscripts/demo/preview"
    assert "61.2% (Table 1)" in (out / "02_results/R01.md").read_text(encoding="utf-8")
    assert "Main Table 1,\"column share, line a\"" in (out / "claims.csv").read_text(encoding="utf-8")
    _text(repo).write_text(CLEAN + "{other}\n", encoding="utf-8")                    # recorded, not saved
    assert _codes(ms.check(repo, "demo")) == ["claim-missing"]


@pytest.mark.parametrize("fault", ["rewritten", "gone", "unreadable"])
def test_numbers_of_another_version_of_the_table_are_not_used(repo, table, fault):
    if fault == "rewritten":
        table.write_bytes(b"line,share\na,58.0\n")
    elif fault == "gone":
        table.unlink()
    else:
        claims.table_record(table).write_text("[]", encoding="utf-8")
    assert sorted(_codes(ms.check(repo, "demo"))) == ["claim-missing", "table-claims-stale"]


def test_a_table_and_a_figure_can_disagree(repo, table):
    claims.record("n_up", 1235)
    claims.save_table(table)
    assert "claim-conflict" in _codes(ms.check(repo, "demo"))


def test_save_table_refuses_a_number_that_was_not_recorded(repo, table):
    with pytest.raises(ValueError, match="nope"):
        claims.save_table(table, ["nope"])


def test_front_matter_states(repo):
    open_refs = CLEAN.replace("status: verified", "status: verified\nunverified_refs: [{note: x}]")
    _text(repo).write_text(open_refs, encoding="utf-8")
    assert _codes(ms.check(repo, "demo")) == ["reference-open"]
    _text(repo).write_text(open_refs.replace("status: verified", "status: draft"), encoding="utf-8")
    assert _codes(ms.check(repo, "demo")) == []
    _text(repo).write_text(CLEAN.replace("[lee2020]", "[gone1999]"), encoding="utf-8")
    assert _codes(ms.check(repo, "demo")) == ["reference-missing"]
    _text(repo).write_text(CLEAN.replace("status: verified", "status: [verified"), encoding="utf-8")
    assert _codes(ms.check(repo, "demo")) == ["front-matter"]


def test_storyline_side(repo):
    """A figure not built here, a retired project, a duplicate key, a figure nobody cites."""
    story = repo / "docs/storylines/demo/storyline.yaml"
    _figure(repo, "lab-fig2", ["Panel a: x."], None)
    story.write_text(STORY.replace("tables:", '  - {slot: "Main Figure 2", project: "lab-fig2"}\n'
                                              '  - {slot: "Main Figure 3", project: "gone"}\ntables:'), encoding="utf-8")
    (repo / "docs/manuscripts/demo/references.bib").write_text("@article{lee2020,}\n@book{lee2020,}\n")
    res = ms.check(repo, "demo")
    assert sorted(_codes(res)) == ["figure-project", "reference-duplicate"]
    assert sorted(_codes(res, "warning")) == ["figure-not-built", "figure-uncited", "figure-uncited"]


@pytest.mark.parametrize("text,expected", [
    ("Fig 3a", [("main", 3, "a")]),
    ("Fig. 1a, 1c", [("main", 1, "a"), ("main", 1, "c")]),
    ("Figs. 1–3 and 5", [("main", 1, ""), ("main", 2, ""), ("main", 3, ""), ("main", 5, "")]),
    ("Fig. S1a, b)", [("supp", 1, "ab")]),
    ("Fig. 4b,c,d;", [("main", 4, "bcd")]),
    ("Fig. 5a, c and d show", [("main", 5, "acd")]),
    ("Supplementary Figs. 1a–c and 2", [("supp", 1, "abc"), ("supp", 2, "")]),
    ("Extended Data Fig. 2c", [("ed", 2, "c")]),
    ("Fig 5, S3", [("main", 5, ""), ("supp", 3, "")]),
    ("(Fig.\n7c)", [("main", 7, "c")]),
    # what follows a citation is not part of it
    ("Fig. 1b, p < 0.05", [("main", 1, "b")]),
    ("Fig. 1a, a second array", [("main", 1, "a")]),
    ("Fig. 1b, c-Fos staining", [("main", 1, "b")]),
    ("Fig. 5b, 3 h later", [("main", 5, "b")]),
    ("Fig. 2, 10 animals", [("main", 2, "")]),
    ("Figure legends and configuration 3", []),
])
def test_figure_citations(text, expected):
    assert [(g, n, "".join(p)) for _, (_, g, n), p in ms.figure_citations(text)] == expected


def test_spec_panels():
    assert ms.spec_panels(["Panel a: x, as in Panel z.", "Panels b-d: y", "Panels e, f: w", "Event names"]) == set("abcdef")


def test_preview_fills_numbers_and_leaves_the_manuscript_alone(repo):
    _text(repo).write_text(CLEAN + "{gone} genes\n", encoding="utf-8")
    before = _text(repo).read_bytes()
    res = ms.preview(repo, "demo")
    out = repo / "outputs/manuscripts/demo/preview"
    text = (out / "02_results/R01.md").read_text(encoding="utf-8")
    assert "raised 1,234 genes, 25% of all" in text and "**[claim-missing: gone]** genes" in text
    assert "`{claim_name}`" in text and "<!-- draft: {not_a_claim}" in text           # code and comments stay
    assert text.startswith("---\nstatus: verified")                                  # front matter stays first
    assert _text(repo).read_bytes() == before
    assert (res["filled"], res["missing"]) == (2, 2)                                 # {old_name}, {gone}
    assert "Main Figure 1,lab-fig1 table" in (out / "claims.csv").read_text(encoding="utf-8")
    _text(repo).rename(_text(repo).with_name("R02.md"))
    ms.preview(repo, "demo")
    assert [p.name for p in out.rglob("*.md")] == ["R02.md"]


def test_settings(repo, capsys):
    settings = repo / "docs/manuscripts/demo/manuscript.yaml"
    for bad, says in (("filez: []", "unknown key"), ("files: ['no.md']", "matches nothing"),
                      ("storyline: other", "no storyline"), ("forbidden: [{pattern: '('}]", "valid 'pattern'")):
        settings.write_text(bad, encoding="utf-8")
        assert main(["manuscript", "check", "demo"]) == EXIT_USAGE
        assert says in capsys.readouterr().err
    # a manuscript elsewhere in the repository, in one file
    paper = repo / "docs/paper"
    paper.mkdir()
    (paper / "manuscript.md").write_text("{n_up} genes (Fig. 1)\n", encoding="utf-8")
    (paper / "manuscript.yaml").write_text("storyline: demo\nfiles: [manuscript.md]\n", encoding="utf-8")
    assert ms.check(repo, "docs/paper")["files"] == ["docs/paper/manuscript.md"]
    assert main(["manuscript", "check", "nowhere"]) == EXIT_USAGE

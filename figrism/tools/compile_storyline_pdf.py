#!/usr/bin/env python3
"""Compile a manuscript storyline markdown file and its referenced figure PDFs
into a unified, publication-grade multi-page vector PDF compendium.

All pages are A4 (COMPENDIUM_PAGE_PRESET). Each figure is placed 1:1 in the page's
content box with a journal-style legend below it ("Figure N | Title", then one
bold-lettered paragraph per panel) at the figures' own print scale; a legend that
doesn't fit under its figure moves to the top of the next page.

Usage:
    figrism storyline compile --plan docs/storylines/figure_plan_<topic>.md
    python scripts/compile_storyline_pdf.py --all
"""

from __future__ import annotations

import argparse
import csv
import datetime
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

# On Windows without conda activate, matplotlib Agg backend requires DLLs in Library\bin
_lib_bin = str(Path(sys.executable).resolve().parent / "Library" / "bin")
if os.path.exists(_lib_bin) and _lib_bin not in os.environ.get("PATH", ""):
    os.environ["PATH"] = _lib_bin + ";" + os.environ.get("PATH", "")

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.font_manager import FontProperties
from pypdf import PageObject, PdfReader, PdfWriter, Transformation
from figrism.config import style_path  # noqa: E402
from figrism.tools import project_root  # noqa: E402  (the project repository, not this package)


PROJECT_ROOT = project_root()
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))     # figrism (provenance freshness checks)


def _snapshot_module():
    spec = importlib.util.spec_from_file_location("storyline_snapshot", Path(__file__).with_name("storyline_snapshot.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _figrism_version() -> str:
    from importlib.metadata import PackageNotFoundError, version
    try:
        return version("figrism")
    except PackageNotFoundError:
        return "(not installed)"

# Every compendium page uses this page preset (styles/<name>.yaml): the same
# paper the figures are drawn for, so each figure places 1:1 in its content box.
COMPENDIUM_PAGE_PRESET = "page_a4_portrait_narrow"

_REVISION_RE = re.compile(r"(?:개편|Revision)\s?\((\d+)\)")   # Korean or English revision log


def storyline_revision(content: str, records_dir: Path | None = None) -> str:
    """Revision ID of a storyline: the highest "개편(N)" entry it records, as
    "R035". Every storyline change is logged as a numbered 개편 entry, so the
    highest number identifies the current state of the plan. Revision records
    (``revisions/RNNN.md``, `figrism storyline revisions`) count too."""
    nums = [int(n) for n in _REVISION_RE.findall(content)]
    if records_dir is not None and records_dir.is_dir():
        nums += [int(m.group(1)) for f in records_dir.glob("R*.md") if (m := re.fullmatch(r"R(\d+)", f.stem))]
    return f"R{max(nums):03d}" if nums else "R000"


def _git_state(paths: list[Path]) -> dict:
    """HEAD commit and whether any of ``paths`` differ from it (uncommitted
    edits). Returns empty values outside a git checkout."""
    def run(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=PROJECT_ROOT, capture_output=True,
                              text=True, encoding="utf-8", errors="replace").stdout.strip()
    try:
        commit = run("rev-parse", "--short", "HEAD")
        rel = [str(p.relative_to(PROJECT_ROOT)) for p in paths]
        dirty = bool(run("status", "--porcelain", "--", *rel)) if rel else False
    except (OSError, ValueError):
        return {"commit": "", "dirty": False}
    return {"commit": commit, "dirty": dirty}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def archive_revision(md_path: Path, out_pdf: Path, story_data: dict, items: list[dict]) -> Path:
    """Keep this compile under outputs/storylines/<storyline>/<revision>/.

    The working copy (docs/storylines/<storyline>.pdf) is overwritten on every
    compile, so without this a later 개편 erases the previous compendium. Each
    revision folder keeps the compendium PDF, the storyline markdown exactly as
    it was compiled, and revision.json (git state plus the hash of every
    figure PDF placed), so two revisions can be compared later.
    """
    rev = story_data["revision"]
    rev_dir = PROJECT_ROOT / "outputs" / "storylines" / md_path.stem / rev
    rev_dir.mkdir(parents=True, exist_ok=True)
    old = rev_dir / "revision.json"
    if old.is_file():
        prev = json.loads(old.read_text(encoding="utf-8"))
        if prev.get("compendium_sha256") != _sha256(out_pdf):
            print(f"  [i] Snapshot {rev} (compiled {prev.get('compiled', '?')}) is replaced. Add a numbered "
                  f"개편 entry to the storyline first to keep it as a separate revision.")
    shutil.copy2(out_pdf, rev_dir / f"{md_path.stem}_{rev}.pdf")
    shutil.copy2(md_path, rev_dir / f"{md_path.stem}_{rev}.md")
    record = {
        "schema": "fig-atlas/storyline-revision@2",
        "storyline": md_path.stem,
        "revision": rev,
        "compiled": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "git_commit": story_data["git"]["commit"],
        "storyline_uncommitted": story_data["git"]["dirty"],
        "storyline_sha256": _sha256(md_path),
        "compendium_sha256": _sha256(out_pdf),
        "figures": [
            {"role": it["meta"]["role"], "project": it["meta"]["project"],
             "figure_number": it["meta"]["figure_number"],
             "source_pdf": str(it["source_pdf"].relative_to(PROJECT_ROOT)).replace("\\", "/"),
             "source_sha256": _sha256(it["source_pdf"]), "state": it["state"]}
            for it in items
        ],
        "tables": [t["file"] for t in story_data.get("tables", [])],
        "health": story_data.get("health"),
    }
    _snapshot_module().snapshot_extras(PROJECT_ROOT, rev_dir, storyline_yaml_path(md_path), record["figures"])
    (rev_dir / "revision.json").write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    return rev_dir


def storyline_yaml_path(md_path: Path) -> Path:
    """docs/storylines/figure_plan_<topic>.md -> docs/storylines/<topic>/storyline.yaml"""
    return md_path.parent / md_path.stem.removeprefix("figure_plan_") / "storyline.yaml"


PAPER_NAME = re.compile(r"\b([a-z0-9]+-paper-(main|supp)-fig(\d+)-[a-z0-9-]+)\b")


def paper_slots(content: str) -> list[dict]:
    """The paper projects a storyline text names, as slots ordered main ->
    supplementary, by figure number (a draft for storyline.yaml)."""
    known = {p.stem.removeprefix("config_") for p in (PROJECT_ROOT / "configs").rglob("config_*.yaml")
             if "archive" not in p.parts}
    seen = {}
    for m in PAPER_NAME.finditer(content):
        name, kind, n = m.group(1), m.group(2), int(m.group(3))
        if name in known and name not in seen:
            seen[name] = (0 if kind == "main" else 1, n)
    order = sorted(seen, key=lambda k: seen[k])
    return [{"role": ("Main Figure " if seen[p][0] == 0 else "Supplementary Figure S") + str(seen[p][1]),
             "project": p, "figure_number": 1, "description": ""} for p in order]


def default_storyline() -> Path:
    """The storyline of this repository: its only docs/storylines/figure_plan_*.md
    (pass --plan when there are several)."""
    plans = sorted((PROJECT_ROOT / "docs" / "storylines").glob("figure_plan_*.md"))
    if len(plans) == 1:
        return plans[0]
    raise SystemExit("no storyline (docs/storylines/figure_plan_<topic>.md)" if not plans else
                     "several storylines; pass --plan: " + ", ".join(p.name for p in plans))


def parse_storyline_md(md_path: Path, use_yaml: bool = True) -> dict:
    """Parse a storyline markdown file to extract metadata, hypothesis, and figure mapping.

    The figure/table assignment comes from the storyline's storyline.yaml
    (scripts/storyline.py) when it exists; the hardcoded lists below are the
    legacy fallback and the source `figrism storyline init` converts."""
    content = md_path.read_text(encoding="utf-8")
    
    # Extract title
    title_match = re.search(r"^#\s+(.+)$", content, re.MULTILINE)
    title = title_match.group(1).strip() if title_match else md_path.stem
    
    # Extract hypothesis if present
    hypo_match = re.search(r"###\s+핵심 가설[^\n]*\n+([^#\n][^\n]+)", content)
    if not hypo_match:
        hypo_match = re.search(r"가설[^\n]*:\s*([^\n]+)", content)
    hypothesis = hypo_match.group(1).strip() if hypo_match else ""
    
    # Without a storyline.yaml (`figrism storyline init` writes one from this draft):
    # the paper projects the storyline text names, in manuscript order -- main
    # figures, then supplementary -- by their names <domain>-paper-<main|supp>-fig<N>-<slug>.
    figures = paper_slots(content)
    tables = []
    source, retired, narrative = "legacy", [], ""

    yml = storyline_yaml_path(md_path)
    if use_yaml and yml.is_file():
        import yaml
        sl = yaml.safe_load(yml.read_text(encoding="utf-8")) or {}
        figures = [{"role": f["slot"], "project": f["project"], "figure_number": int(f.get("figure_number", 1)),
                    "description": f.get("description", ""), "status": f.get("status", "Active")}
                   for f in sl.get("figures", [])]
        tables = [{"role": t["slot"], "file": t["file"], "generator": t.get("generator", ""),
                   "description": t.get("description", ""), "render": dict(t.get("render") or {})}
                  for t in sl.get("tables", [])]
        retired = list(sl.get("retired") or [])
        narrative = str(sl.get("narrative") or "").rstrip("\n")
        source = "yaml"

    return {
        "title": title,
        "hypothesis": hypothesis,
        "narrative": narrative,
        "figures": figures,
        "tables": tables,
        "retired": retired,
        "source": source,
        "path": md_path,
        "revision": storyline_revision(content, storyline_yaml_path(md_path).parent / "revisions"),
    }


def get_figure_metadata(project: str, figure_number: int | None) -> dict:
    """Extract FigureSpec title, panel notes, and slug for caption rendering."""
    fn = figure_number or 1
    exact_path = PROJECT_ROOT / f"figure_specs/figure_{fn:02d}_{project}.py"
    fpath = exact_path if exact_path.exists() else None
    if not fpath:
        # Recursive: figure_specs/ may be namespaced under <domain>/<category>/.
        cands = list((PROJECT_ROOT / "figure_specs").glob(f"**/figure_{fn:02d}_*{project}*.py"))
        fpath = cands[0] if cands else None
        
    title = ""
    panel_notes = []
    slug = ""
    if fpath and fpath.exists():
        try:
            mod_name = f"spec_{project}_{fn}".replace("-", "_")
            spec_mod = importlib.util.spec_from_file_location(mod_name, fpath)
            mod = importlib.util.module_from_spec(spec_mod)
            spec_mod.loader.exec_module(mod)
            spec = getattr(mod, "SPEC", None)
            if spec:
                title = getattr(spec, "title", "")
                panel_notes = getattr(spec, "panel_notes", [])
                slug = getattr(spec, "slug", "")
        except Exception:
            pass
            
    if not title:
        manifest_path = PROJECT_ROOT / "outputs/clean_atlas_manifest.csv"
        if manifest_path.exists():
            try:
                with open(manifest_path, encoding="utf-8") as f:
                    for r in csv.DictReader(f):
                        if r.get("project") == project and int(r.get("figure", 1)) == fn:
                            title = r.get("title", "")
                            break
            except Exception:
                pass
                
    # Live numbers (figrism claims): fill {name} placeholders from the values the
    # build recorded, as publish does for the README.
    pdf = find_figure_pdf(project, fn)
    rec = pdf.with_name(pdf.stem + ".provenance.json") if pdf else None
    if rec and rec.is_file():
        from figrism.claims import fill
        values = json.loads(rec.read_text(encoding="utf-8")).get("claims") or {}
        title = fill(title, values)[0]
        panel_notes = [fill(n, values)[0] for n in panel_notes]

    return {
        "title": title or project,
        "panel_notes": panel_notes,
        "slug": slug or f"figure_{fn:02d}",
    }


def _find_project_figures_dir(project_name: str) -> Path | None:
    """Locate a project's outputs/.../<project_name>/figures dir, whether it sits
    flat under outputs/ or namespaced under outputs/<domain>/<category>/."""
    outputs_root = PROJECT_ROOT / "outputs"
    flat = outputs_root / project_name / "figures"
    if flat.exists():
        return flat
    for cand in outputs_root.glob(f"**/{project_name}/figures"):
        if cand.is_dir():
            return cand
    return None


def find_figure_pdf(project_name: str, figure_number: int | None = None) -> Path | None:
    """Locate the published figure PDF for a given project and optional figure number."""
    pattern = _find_project_figures_dir(project_name)
    if pattern is None:
        return None
        
    if figure_number is not None:
        num_str = f"{figure_number:02d}"
        for cand in pattern.glob(f"figure_{num_str}_*/figure_{num_str}.pdf"):
            if cand.exists():
                return cand
        for cand in pattern.glob(f"**/figure_{num_str}.pdf"):
            if cand.exists():
                return cand
        for cand in pattern.glob(f"figure{figure_number}_*.pdf"):
            if cand.exists():
                return cand
                
    pdfs = list(pattern.glob("**/figure_*.pdf"))
    if pdfs:
        f1 = [p for p in pdfs if p.name == "figure_01.pdf"]
        return f1[0] if f1 else pdfs[0]
        
    direct_pdfs = list(pattern.glob("*.pdf"))
    if direct_pdfs:
        return direct_pdfs[0]
        
    return None


def generate_cover_page(story_data: dict, out_cover_pdf: Path) -> None:
    """Generate an elegant executive summary / cover page."""
    with PdfPages(out_cover_pdf) as pdf:
        pg = _compendium_page()
        fig = plt.figure(figsize=(pg["w"] / 72.0, pg["h"] / 72.0), dpi=300)  # same paper as the figure pages
        fig.patch.set_facecolor("#ffffff")
        
        ax = fig.add_axes([0, 0, 1, 1])
        ax.axis("off")
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        
        # Header category badge
        ax.text(0.08, 0.94, "MANUSCRIPT FIGURE STORYLINE & ATLAS COMPENDIUM", 
                fontsize=9.5, fontweight="bold", color="#2563eb")
                
        # Main Title (wrapped safely within bounds)
        clean_title = story_data["title"]
        for prefix in ["#", "통합 논문 스토리라인 및 피겨 구성안", "Manuscript Figure Plan:", "Manuscript Storyline:"]:
            clean_title = clean_title.replace(prefix, "").strip(" :()-")
        if not clean_title:
            clean_title = story_data["path"].stem.replace("figure_plan_", "").replace("_", " ")
            
        wrapped_title = "\n".join(textwrap.wrap(clean_title, width=56))
        title = ax.text(0.08, 0.91, wrapped_title,
                        fontsize=13.5, fontweight="bold", color="#0f172a", va="top", linespacing=1.25)
        renderer = fig.canvas.get_renderer()
        # A long title pushes the divider, banner and card down by the same amount.
        title_bottom = ax.transAxes.inverted().transform((0, title.get_window_extent(renderer=renderer).y0))[1]
        dy = max(0.0, 0.85 - (title_bottom - 0.012))

        # Divider rule
        ax.plot([0.08, 0.92], [0.85 - dy, 0.85 - dy], color="#cbd5e1", lw=1.5)
        
        # Metadata banner
        date_str = datetime.date.today().strftime("%Y-%m-%d")
        git = story_data.get("git", {})
        commit = git.get("commit") or "no git"
        if git.get("dirty"):
            commit += "*"       # explained on the build-state line (the full note overran the page)
        ax.text(0.08, 0.83 - dy, f"Storyline Source: {story_data['path'].name}  |  Revision: {story_data['revision']}  |  "
                            f"Compiled: {date_str}  |  Commit: {commit}",
                fontsize=8, color="#64748b")
        health = story_data.get("health")
        if health:
            bad = health["stale"] or health["preflight_errors"]
            line = _snapshot_module().health_line(health)
            if git.get("dirty"):
                line += "  |  * storyline uncommitted"
            ax.text(0.08, 0.814 - dy, line, fontsize=7.5,
                    color="#b91c1c" if bad else "#64748b", fontweight="bold" if bad else "normal")

        fig_w_pt = fig.get_size_inches()[0] * 72.0

        def pt_width(s: str, font: FontProperties) -> float:
            w_px = renderer.get_text_width_height_descent(s, font, ismath=False)[0]
            return w_px * 72.0 / fig.dpi

        # Core Hypothesis Card
        # The card itself is drawn further down, once the narrative has been laid
        # out and its height is known; a fixed height cut long narratives off.
        ax.text(0.10, 0.793 - dy, "CORE HYPOTHESIS & NARRATIVE",
                fontsize=8.5, fontweight="bold", color="#1e293b", va="top")
        # The storyline's own words: storyline.yaml `narrative` (line breaks kept), else its hypothesis.
        hypo_text = story_data.get("narrative") or story_data.get("hypothesis") or ""
        fp_hypo = FontProperties(family="sans-serif", size=6.6)
        max_w_hypo = 0.80 * fig_w_pt

        def wrap_para(text: str, max_w: float, font: FontProperties) -> str:
            out_lines = []
            for paragraph in text.split("\n"):
                if not paragraph.strip():
                    out_lines.append("")
                    continue
                words = paragraph.split()
                cur = ""
                for w in words:
                    trial = f"{cur} {w}" if cur else w
                    if cur and pt_width(trial, font) > max_w:
                        out_lines.append(cur)
                        cur = w
                    else:
                        cur = trial
                if cur:
                    out_lines.append(cur)
            return "\n".join(out_lines)

        wrapped_hypo = wrap_para(hypo_text, max_w_hypo, fp_hypo)
        hypo = ax.text(0.10, 0.774 - dy, wrapped_hypo, fontproperties=fp_hypo, color="#334155", va="top", linespacing=1.20)
        # The card grows to hold the narrative; everything below moves down by the same amount.
        text_bottom = ax.transAxes.inverted().transform((0, hypo.get_window_extent(renderer=renderer).y0))[1]
        card_bottom = min(0.690 - dy, text_bottom - 0.012)
        shift = 0.690 - card_bottom
        hypo_rect = plt.Rectangle((0.08, card_bottom), 0.84, 0.805 - dy - card_bottom,
                                  facecolor="#f8fafc", edgecolor="#94a3b8", lw=1.0)
        ax.add_patch(hypo_rect)

        # Figure Allocation Table
        ax.text(0.08, 0.668 - shift, "FIGURES AND TABLES, IN ORDER",
                fontsize=9.0, fontweight="bold", color="#0f172a")

        table_w_pt = 0.84 * fig_w_pt
        col_widths = [0.15, 0.25, 0.60]
        col1_max_pt = 105.0
        col2_max_pt = 255.0

        n_rows = len(story_data["figures"]) + len(story_data.get("tables", [])) + 1
        f_size = 5.4 if n_rows >= 18 else max(5.6, min(7.2, 70.0 / n_rows))

        fp_desc = FontProperties(family="sans-serif", size=f_size)
        fp_mono = FontProperties(family="monospace", size=f_size - 0.4)

        def wrap_mono(n: str, max_w: float) -> str:
            if "/" in n:
                fname = n.split("/")[-1]
                tokens = fname.split("_")
                mid = len(tokens) // 2
                return "_".join(tokens[:mid]) + "_\n" + "_".join(tokens[mid:])
            if pt_width(n, fp_mono) <= max_w:
                return n
            for sep in ("-", "_"):              # project names use "-", table file names "_"
                tokens = n.split(sep)
                if len(tokens) > 1:
                    mid = len(tokens) // 2
                    return sep.join(tokens[:mid]) + sep + "\n" + sep.join(tokens[mid:])
            return n                            # nothing to break at: leave it whole

        def wrap_desc(s: str, max_w: float) -> str:
            lines, cur = [], ""
            for word in s.split():
                trial = f"{cur} {word}" if cur else word
                if cur and pt_width(trial, fp_desc) > max_w:
                    lines.append(cur)
                    cur = word
                else:
                    cur = trial
            lines.append(cur)
            return "\n".join(lines)

        table_rows = [["Figure / Table", "Project / File", "What it shows"]]
        for f in story_data["figures"]:
            p_wrap = wrap_mono(f["project"], col1_max_pt)
            d_wrap = wrap_desc(f["description"], col2_max_pt)
            r_label = f["role"].replace("Supplementary Figure ", "Suppl. Figure ")
            table_rows.append([r_label, p_wrap, d_wrap])
        for t in story_data.get("tables", []):
            f_wrap = wrap_mono(t["file"], col1_max_pt)
            d_wrap = wrap_desc(t["description"], col2_max_pt)
            table_rows.append([t["role"].replace("Supplementary ", "Suppl. "), f_wrap, d_wrap])
            
        n_rows = len(table_rows)
        # Calculate dynamic row height weights based on line count of each row
        row_lines = [max(cell_text.count("\n") + 1 for cell_text in row) for row in table_rows]
        total_lines = sum(row_lines)
        
        line_unit_h = 0.0125 if n_rows >= 18 else 0.0150
        t_height = min(0.48, max(0.08, total_lines * line_unit_h))     # a short table keeps natural row heights
        t_top = 0.655 - shift
        t_height = min(t_height, t_top - 0.135)     # leave room for the notes above the footer

        tab = ax.table(cellText=table_rows, loc="center", cellLoc="left",
                       bbox=[0.08, t_top - t_height, 0.84, t_height],
                       colWidths=col_widths)
        tab.auto_set_font_size(False)
        tab.set_fontsize(f_size)
        
        for (r, c), cell in tab.get_celld().items():
            cell.set_edgecolor("#cbd5e1")
            row_h = t_height * (row_lines[r] / total_lines)
            cell.set_height(row_h)
            if r == 0:
                cell.set_facecolor("#1e293b")
                cell.set_text_props(color="white", weight="bold", size=f_size + 0.6)
            else:
                is_main = "Main" in table_rows[r][0]
                cell.set_facecolor("#f1f5f9" if is_main else ("#f8fafc" if r % 2 == 1 else "#ffffff"))
                if c == 0:
                    cell.set_text_props(weight="bold", color="#0f172a" if is_main else "#475569", size=f_size + 0.2)
                elif c == 1:
                    cell.set_text_props(color="#0284c7", size=f_size - 0.4, family="monospace")
                else:
                    cell.set_text_props(color="#1e293b", size=f_size)

        # Verification & Quality Statement below table
        v_top = (t_top - t_height) - 0.015
        ax.text(0.08, v_top, "HOW THIS COMPENDIUM IS BUILT",
                fontsize=8.0, fontweight="bold", color="#0f172a")
        mm = 25.4 / 72.0
        notes = (   # only what this compiler does or reads; the build state is on the line under the title
            "• Each figure page carries its legend below the figure; tables follow, one page each (the full tables are CSV).\n"
            f"• Figures are placed 1:1 at their printed size on {pg['w'] * mm:.0f} x {pg['h'] * mm:.0f} mm pages "
            f"({pg['content_w'] * mm:.1f} mm content width), as vector PDF.\n"
            "• Each figure's inputs, code and settings are in its provenance record; the last page lists the data,\n"
            "  the live numbers in the legends, the source data and the data requests behind them."
        )
        ax.text(0.08, v_top - 0.046, notes, fontsize=6.8, color="#475569", linespacing=1.2)
        
        # Footer
        ax.plot([0.08, 0.92], [0.045, 0.045], color="#e2e8f0", lw=1.0)
        ax.text(0.08, 0.025, f"Figrism {_figrism_version()} | storyline compendium",
                fontsize=7.0, color="#94a3b8")
        ax.text(0.92, 0.025, "Page 1 of Compendium",
                fontsize=7.0, color="#94a3b8", ha="right")
                
        pdf.savefig(fig)
        fig.savefig(out_cover_pdf.with_suffix(".png"), dpi=200)
        plt.close(fig)


def _evidence_module():
    spec = importlib.util.spec_from_file_location("storyline_evidence", Path(__file__).with_name("storyline_evidence.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def appendix_rows(items: list[dict]) -> list[dict]:
    """Per placed figure: build, live numbers, source data and the data
    requests that delivered what it read (from its provenance record and the
    data-request ledger, docs/data_contracts/)."""
    ev = _evidence_module()
    requests = ev.load_requests(PROJECT_ROOT / "docs" / "data_contracts")
    rows = []
    for it in items:
        meta = it["meta"]
        rec_path = it["source_pdf"].with_name(it["source_pdf"].stem + ".provenance.json")
        rec = json.loads(rec_path.read_text(encoding="utf-8")) if rec_path.is_file() else {}
        delivered = sorted({r["name"].removesuffix("_request.md") for i in rec.get("inputs", [])
                            if i["path"].startswith("raw_data/") for r in requests if ev.link(r, i["path"]) == "declared"})
        rows.append({"role": meta["role"], "project": meta["project"],
                     "built": ((rec.get("run") or {}).get("finished") or "")[:10],
                     "commit": ((rec.get("git") or {}).get("commit") or "")[:7],
                     "claims": len(rec.get("claims") or {}),
                     "source_data": ", ".join(e["panel"] for e in rec.get("source_data", [])),
                     "inputs": len(rec.get("inputs", [])), "requests": delivered, "recorded": bool(rec)})
    return rows


def generate_appendix_page(story_data: dict, rows: list[dict], out_pdf: Path, page_no: int, total: int) -> None:
    """Closing page: what each figure was built from and what it ships."""
    pg = _compendium_page()
    fig = plt.figure(figsize=(pg["w"] / 72.0, pg["h"] / 72.0), dpi=300)
    fig.patch.set_facecolor("#ffffff")
    ax = fig.add_axes([0, 0, 1, 1])
    ax.axis("off")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.text(0.08, 0.94, "APPENDIX · DATA, NUMBERS AND EVIDENCE BEHIND EACH FIGURE", fontsize=9.5, fontweight="bold",
            color="#2563eb")
    ax.text(0.08, 0.915, f"Revision {story_data['revision']}. Read from each figure's provenance record and the "
                         "data-request ledger (docs/data_contracts/).", fontsize=7.2, color="#64748b")
    header = ["Figure", "Project", "Built\n(commit)", "Inputs", "Live\nnumbers", "Source\ndata", "Data requests delivering its inputs"]
    table = [header]
    for r in rows:
        proj = re.sub(r"^[a-z0-9]+-paper-", "", r["project"])
        req = "\n".join(textwrap.wrap(", ".join(r["requests"]) or "none on record", width=40))
        table.append([r["role"].replace("Supplementary", "Suppl."), "\n".join(textwrap.wrap(proj, width=22)),
                      f"{r['built']}\n{r['commit']}" if r["recorded"] else "no record",
                      str(r["inputs"]), str(r["claims"]), r["source_data"] or "-", req])
    n = len(table)
    t_h = min(0.70, 0.045 * n)
    tab = ax.table(cellText=table, cellLoc="left", bbox=[0.08, 0.89 - t_h, 0.84, t_h],
                   colWidths=[0.13, 0.20, 0.11, 0.07, 0.08, 0.07, 0.34])
    tab.auto_set_font_size(False)
    tab.set_fontsize(6.0)
    for (r, c), cell in tab.get_celld().items():
        cell.set_edgecolor("#cbd5e1")
        cell.set_height(t_h / n)
        if r == 0:
            cell.set_facecolor("#1e293b")
            cell.set_text_props(color="white", weight="bold", size=6.3)
        else:
            cell.set_facecolor("#f8fafc" if r % 2 else "#ffffff")
            cell.set_text_props(color="#0f172a" if c == 0 else "#334155", weight="bold" if c == 0 else "normal")
    notes = ("• Inputs: repository files the build read (raw data, configs, styles), each recorded with its sha256.\n"
             "• Live numbers: values the build recorded and the legend quotes (figrism.claims), so legend and data cannot drift.\n"
             "• Source data: per-panel tables of the plotted values, published as figure_NN_source_data/ (CSV).\n"
             "• Data requests: requests whose delivered or derived files the figure read (`figrism storyline evidence`).")
    ax.text(0.08, 0.89 - t_h - 0.03, notes, fontsize=6.8, color="#475569", va="top", linespacing=1.35)
    ax.plot([0.08, 0.92], [0.045, 0.045], color="#e2e8f0", lw=1.0)
    ax.text(0.08, 0.025, f"Figrism {_figrism_version()} | storyline compendium", fontsize=7.0, color="#94a3b8")
    ax.text(0.92, 0.025, f"Page {page_no} of {total}", fontsize=7.0, color="#94a3b8", ha="right")
    with PdfPages(out_pdf) as pdf:
        pdf.savefig(fig)
    fig.savefig(out_pdf.with_suffix(".png"), dpi=200)
    plt.close(fig)


# Caption (figure legend) typography, in pt. Figures are drawn at final print
# size, so the legend under each compendium page uses the same scale as the
# figure's own text (styles/print.yaml: 7 pt body, 8 pt titles).
CAPTION_STYLE = {
    "font_family": "DejaVu Sans",
    "meta_size": 6.0,          # Header line: figure role, compendium page, source project
    "title_size": 8.0,         # "Figure N | Title"
    "body_size": 7.0,          # Panel legends
    "linespacing": 1.3,
    "panel_gap_pt": 2.5,       # Between panel legends
    "letter_indent_pt": 9.0,   # Hanging indent: bold panel letter -> legend text
    "rule_lw": 0.8,
    "top_pad_pt": 6.0,
    "bottom_pad_pt": 4.0,
    "figure_gap_pt": 10.0,     # Figure bottom -> legend top on the same page
    "text_color": "#1f2937",
    "meta_color": "#64748b",
    "accent": {"main": "#2563eb", "supple": "#d97706", "other": "#059669"},
}

_PANEL_RE = re.compile(r"^\s*Panels?\s+([a-z](?:\s*[-–/,&]\s*[a-z])*)\s*[:.]\s*(.*)$", re.S)
_TITLE_PREFIX_RE = re.compile(r"^\s*(?:Main\s+|Extended\s+Data\s+|Supplementary\s+)?Figure\s+[\w.-]+\s*[:|.]\s*", re.I)


def _clean_caption_text(s: str) -> str:
    """Drop characters the PDF font can't draw (emoji colour dots, variation
    selectors) and collapse the whitespace they leave behind."""
    s = "".join(ch for ch in str(s) if ord(ch) < 0x2600 or 0x2190 <= ord(ch) <= 0x22FF)
    s = re.sub(r"\(\s+", "(", s)
    return re.sub(r"[ \t]+", " ", s).strip()


def _figure_label(role: str) -> str:
    """'Main Figure 3' -> 'Figure 3' (the legend label a journal would print)."""
    return re.sub(r"^Main\s+", "", role).strip()


def generate_caption_page(fig_meta: dict, width_pt: float, inset_pt: float, out_pdf: Path) -> float:
    """Render a journal-style legend block for one compendium page.

    Layout (top to bottom): a thin accent rule; a small meta line (figure
    role, compendium page, source project); the legend title "Figure N |
    Title" in bold; then one paragraph per panel with its letter in bold and
    a hanging indent. Text is wrapped by measured width to the figure's own
    width (``inset_pt`` left/right, matching the figure's page margins), and
    the block's height is whatever the text needs. Returns that height (pt).
    """
    cs = CAPTION_STYLE
    role = fig_meta["role"]
    kind = "main" if "Main" in role else ("supple" if "Supple" in role else "other")
    accent = cs["accent"][kind]
    x0, x1 = inset_pt, width_pt - inset_pt
    text_w = x1 - x0

    plt.rcParams["font.family"] = cs["font_family"]
    fig = plt.figure(figsize=(width_pt / 72.0, 20.0), dpi=72)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.axis("off")
    ax.set_xlim(0, width_pt)
    ax.set_ylim(-20.0 * 72.0, 0)
    renderer = fig.canvas.get_renderer()

    def width_of(s, size, weight="normal"):
        fp = FontProperties(family=cs["font_family"], size=size, weight=weight)
        return renderer.get_text_width_height_descent(s, fp, ismath=False)[0]

    def wrap(s, size, width, weight="normal"):
        lines, cur = [], ""
        for word in s.split():
            trial = f"{cur} {word}" if cur else word
            if cur and width_of(trial, size, weight) > width:
                lines.append(cur)
                cur = word
            else:
                cur = trial
        lines.append(cur)
        return "\n".join(lines)

    def put(x, y, s, size, width=None, weight="normal", color=None, ha="left"):
        if width:
            s = wrap(s, size, width, weight)
        t = ax.text(x, y, s, fontsize=size, fontweight=weight, color=color or cs["text_color"],
                    ha=ha, va="top", linespacing=cs["linespacing"])
        return t.get_window_extent(renderer).height

    y = -cs["top_pad_pt"]
    ax.plot([x0, x1], [y, y], color=accent, lw=cs["rule_lw"])
    y -= 4.0

    # Meta line: role (accent, bold) on the left, page + source on the right.
    meta_right = (f"Compendium page {fig_meta['page_num']} of {fig_meta['total_pages']}   ·   "
                  f"{fig_meta['project']} (figure {fig_meta['figure_number']})")
    role_label = role.upper()
    if fig_meta.get("continued"):
        # Legend moved to the page after its figure (didn't fit below it).
        role_label += f" \u2014 LEGEND (FIGURE ON PAGE {fig_meta['figure_page']})"
    h_meta = put(x0, y, role_label, cs["meta_size"], weight="bold", color=accent)
    put(x1, y, meta_right, cs["meta_size"], color=cs["meta_color"], ha="right")
    y -= h_meta + 5.0

    # Legend title
    title = _clean_caption_text(_TITLE_PREFIX_RE.sub("", fig_meta["title"].strip()))
    title = title.rstrip(".") + "."
    y -= put(x0, y, f"{_figure_label(role)} | {title}", cs["title_size"], width=text_w, weight="bold") + 3.0

    # Panel legends: bold letter + hanging-indented text
    notes = fig_meta.get("panel_notes") or [fig_meta.get("description", "")]
    for note in notes:
        note = _clean_caption_text(note)
        m = _PANEL_RE.match(note)
        if m:
            letter = re.sub(r"\s+", "", m.group(1))
            put(x0, y, letter, cs["body_size"], weight="bold")
            indent = max(cs["letter_indent_pt"], width_of(letter, cs["body_size"], "bold") + 3.0)
            h = put(x0 + indent, y, m.group(2).strip(), cs["body_size"], width=text_w - indent)
        else:
            h = put(x0, y, note, cs["body_size"], width=text_w)
        y -= h + cs["panel_gap_pt"]

    height = -y + cs["bottom_pad_pt"]
    fig.set_size_inches(width_pt / 72.0, height / 72.0)
    ax.set_ylim(-height, 0)
    with PdfPages(out_pdf) as pdf:
        pdf.savefig(fig)
    plt.close(fig)
    return height


# [Table pages] Summary tables follow the figures, drawn by the `table` renderer in
# its classic look, one page per table. A table longer than a page shows the rows
# that fit and says so under it: how many of how many, in which order, and that the
# rest are in the CSV file. A storyline.yaml `tables:` entry may carry a `render:`
# block of renderer params (columns, column_labels, column_format, column_align, ...)
# plus `sort_by` / `sort_ascending` (which rows a long table shows first),
# `orientation` (auto | portrait | landscape) and `transpose` (first column becomes
# the headings); these keys are the defaults it falls back to.
TABLE_PAGE = {
    "probe_rows_max": 120,         # most rows tried when measuring what fits a page (more never fit at 5.5 pt)
    "landscape_min_columns": 9,    # this many columns or more: drawn rotated 90 deg on the portrait page
    "max_lines": 6,                # lines a cell may wrap to on a compendium page (cut cells end in the mark)
    "inset_pt": 4.0,               # padding inside the table box, so glyphs at its edge are not clipped
    "shown_note": "Showing the first {shown:,} of {total:,} rows{order}; the other {{n:,}} are in the CSV file below.",
    # Said the same way for columns: a wide table shows the columns a reader reads
    # off a page, and the machine-readable rest stay in the CSV (`render.columns`).
    "shown_columns_note": "Showing {shown} of {total} columns; the other {left} are in the CSV file below.",
}
_TABLE_KEYS = ("orientation", "max_rows", "transpose", "sort_by", "sort_ascending")   # compendium keys, not renderer params


def _auto_formats(df) -> dict:
    """Column formats for a table nobody formatted: whole-number floats (a column
    of integers with a gap reads back as float) without decimals; a column reaching
    into the thousands with one decimal and digit grouping, so 40.3 and 32,623.4 sit
    in one notation; other floats to four significant digits (small P values read
    as 7.978e-27). Text and integer columns print as they are."""
    import pandas as pd

    fmts = {}
    for c in df.columns:
        if pd.api.types.is_integer_dtype(df[c]):
            # A genomic coordinate or a length prints unreadably as 7301884, and the
            # same table writes its text coordinates as chr1:24,905,310. Group the
            # digits from five figures up; counts and small codes stay plain.
            vals = df[c].dropna()
            if len(vals) and vals.abs().max() >= 10000:
                fmts[c] = ",d"
            continue
        if not pd.api.types.is_float_dtype(df[c]):
            continue
        vals = df[c].dropna()
        if len(vals) and (vals == vals.round()).all():
            fmts[c] = ".0f"
        elif len(vals) and vals.abs().max() >= 1000:
            fmts[c] = ",.1f"
        else:
            fmts[c] = ".4g"
    return fmts


def _load_table(entry: dict):
    """(DataFrame, path) for a storyline table entry; (None, path) if the file is missing."""
    import pandas as pd

    path = PROJECT_ROOT / entry["file"]
    if not path.is_file():
        return None, path
    return pd.read_csv(path), path


def table_layout(entry: dict, df) -> str:
    """How a table goes on its page: 'portrait', or 'landscape' (turned 90 deg)."""
    render = entry.get("render") or {}
    orient = render.get("orientation", "auto")
    if orient in ("portrait", "landscape"):
        return orient
    n_cols = len(render.get("columns") or (df.index if render.get("transpose") else df.columns))
    return "landscape" if n_cols >= TABLE_PAGE["landscape_min_columns"] else "portrait"


def _table_data(entry: dict, df):
    """The rows as drawn, in order: the CSV (sorted by `render.sort_by` if given),
    or with `render.transpose` its first column as the headings."""
    render = entry.get("render") or {}
    if render.get("transpose"):
        first = df.columns[0]
        data = df.set_index(first).T
        data.columns = [str(c) for c in data.columns]
        data.insert(0, str(first), data.index.astype(str))
        return data.reset_index(drop=True)
    key = render.get("sort_by")
    if key:
        if key not in df.columns:
            raise ValueError(f"{entry['role']}: render.sort_by {key!r} is not a column of {entry['file']}")
        df = df.sort_values(key, ascending=bool(render.get("sort_ascending", True)), kind="stable",
                            na_position="last").reset_index(drop=True)
    return df


def generate_table_page(entry: dict, df, layout: str, pg: dict, out_pdf: Path, page_no: int, total: int,
                        shown: int | None = None) -> float:
    """Draw one table -- its first ``shown`` rows, with a note naming what is left
    out -- into a PDF the size of the page's content box (turned on its side for
    'landscape'); returns the height it took, in pt."""
    from figrism.renderers import render_table

    render = {k: v for k, v in (entry.get("render") or {}).items() if k not in _TABLE_KEYS}
    data = _table_data(entry, df)
    n_rows = len(data)
    shown = n_rows if shown is None else min(shown, n_rows)
    fmt = {**_auto_formats(data), **(render.get("column_format") or {})}
    key = (entry.get("render") or {}).get("sort_by")
    order = ""
    if key:
        way = "ascending" if (entry.get("render") or {}).get("sort_ascending", True) else "descending"
        order = f", sorted by {key} ({way})"
    rel = Path(entry["file"]).as_posix()
    n_cols = len(render.get("columns") or data.columns)
    col_note = ([] if n_cols >= len(data.columns) else
                [TABLE_PAGE["shown_columns_note"].format(shown=n_cols, total=len(data.columns),
                                                         left=len(data.columns) - n_cols)])
    params = {
        "font_family": CAPTION_STYLE["font_family"], "max_lines": TABLE_PAGE["max_lines"],
        **render, "column_format": fmt,
        "title": render.get("title") or f"{entry['role']} | {entry['description']}",
        "max_rows": shown,
        "truncation_note": TABLE_PAGE["shown_note"].format(shown=shown, total=n_rows, order=order),
        "footnotes": [*(render.get("footnotes") or []), *col_note,
                      f"{rel} ({len(df):,} rows x {len(df.columns)} columns) · compendium page {page_no} of {total}"],
    }
    box_w, box_h = (pg["content_w"], pg["content_h"]) if layout == "portrait" else (pg["content_h"], pg["content_w"])
    inset = TABLE_PAGE["inset_pt"]
    fig = plt.figure(figsize=(box_w / 72.0, box_h / 72.0))
    ax = fig.add_axes([inset / box_w, inset / box_h, 1 - 2 * inset / box_w, 1 - 2 * inset / box_h])
    fig.canvas.draw()
    drawn = render_table(ax, data, params)
    fig.savefig(out_pdf)
    plt.close(fig)
    return float(drawn.attrs.get("height_pt", 0.0)) + 2 * inset


def rows_that_fit(entry: dict, df, layout: str, pg: dict, probe_pdf: Path) -> int:
    """How many leading rows fit one page, measured by drawing them (a row's height
    depends on how its cells wrap); a binary search over the first rows. At least one
    row is shown even when it alone is too tall, and that is reported."""
    room = pg["content_h"] if layout == "portrait" else pg["content_w"]
    n = len(_table_data(entry, df))

    def fits(k: int) -> bool:
        return generate_table_page(entry, df, layout, pg, probe_pdf, 999, 999, shown=k) <= room

    hi = min(n, TABLE_PAGE["probe_rows_max"])      # never draw a long table whole just to learn it does not fit
    if hi == n and fits(n):
        return n
    lo = 1
    if not fits(lo):
        print(f"  [!] {entry['role']}: its first row alone is taller than a page and will be clipped; "
              f"narrow it with `render.columns` in storyline.yaml")
        return 1
    while lo < hi:                     # largest k in [lo, hi] that fits
        mid = (lo + hi + 1) // 2
        if fits(mid):
            lo = mid
        else:
            hi = mid - 1
    return lo


def _compendium_page() -> dict:
    """Paper size and margins (pt) of the compendium pages, from the same page
    preset the figures are drawn on, so a figure's content box and the page's
    content box are the same size."""
    import yaml

    preset = yaml.safe_load((style_path(PROJECT_ROOT, COMPENDIUM_PAGE_PRESET)).read_text(encoding="utf-8"))
    page = preset["page"]
    to_pt = 72.0 / 25.4
    paper_w, paper_h = (float(v) * to_pt for v in page["paper_mm"])
    margin = float(page.get("margin_mm", 0.0)) * to_pt
    return {"w": paper_w, "h": paper_h, "margin": margin,
            "content_w": paper_w - 2 * margin, "content_h": paper_h - 2 * margin}


OUTLINE_TITLE_CHARS = 90   # a bookmark longer than this is cut at a word and ends in an ellipsis


def _outline_group(role: str, fallback: str) -> str:
    """The heading a slot is listed under: its role without the number, made plural
    ("Main Figure 1" -> "Main Figures", "Supplementary Table S3" -> "Supplementary Tables")."""
    head = re.sub(r"\s+\S*\d\S*$", "", role.strip())
    return f"{head}s" if head and head != role.strip() else fallback


def _outline_title(role: str, title: str) -> str:
    title = " ".join(_clean_caption_text(title or "").split()).rstrip(".")
    text = f"{role} — {title}" if title else role
    if len(text) <= OUTLINE_TITLE_CHARS:
        return text
    return text[:OUTLINE_TITLE_CHARS].rsplit(" ", 1)[0].rstrip(",;:—- ") + "…"


def outline_entries(items: list[dict], table_items: list[dict], total_pages: int) -> list[tuple[str | None, str, int]]:
    """The compendium's bookmarks as (group, title, 0-based page): the cover, each figure
    (at the page it starts on) under its slot kind, each table, and the appendix.
    A group of None is a top-level bookmark."""
    out: list[tuple[str | None, str, int]] = [(None, "Cover", 0)]
    for it in items:
        m = it["meta"]
        out.append((_outline_group(m["role"], "Figures"), _outline_title(m["role"], m["title"]),
                    it["figure_page_no"] - 1))
    for ti in table_items:
        e = ti["entry"]
        out.append((_outline_group(e["role"], "Tables"), _outline_title(e["role"], e.get("description", "")),
                    ti["page_no"] - 1))
    out.append((None, "Appendix — data, live numbers, source data, data requests", total_pages - 1))
    return out


def add_outline(writer: PdfWriter, entries: list[tuple[str | None, str, int]]) -> None:
    """Write the bookmarks; a group opens at its first entry's page and starts expanded.
    The viewer is asked to show the bookmark panel when the file opens."""
    parents: dict[str, object] = {}
    for group, title, page in entries:
        parent = None
        if group is not None:
            if group not in parents:
                parents[group] = writer.add_outline_item(group, page, is_open=True)
            parent = parents[group]
        writer.add_outline_item(title, page, parent=parent)
    writer.page_mode = "/UseOutlines"


def compile_storyline_pdf(md_path: Path, strict: bool = False) -> Path | None:
    """Compile a storyline markdown into a multi-page A4 PDF compendium.

    Every page has the same paper size (COMPENDIUM_PAGE_PRESET, A4 portrait).
    Each figure is placed 1:1 at the top-left of the page's content box --
    figures are saved at exactly that width (figrism.save_page_figure) --
    and its legend follows below it. When the legend doesn't fit under the
    figure, it goes to the top of the next page instead.
    """
    print(f"\nProcessing storyline: {md_path.name}")
    story_data = parse_storyline_md(md_path)
    story_data["git"] = _git_state([md_path])
    snap = _snapshot_module()
    from figrism.provenance import HashCache
    cache = HashCache(PROJECT_ROOT)
    states = {}
    for item in story_data["figures"]:
        pdf = find_figure_pdf(item["project"], item.get("figure_number", 1))
        if pdf and pdf.exists():
            states[(item["project"], item.get("figure_number", 1))] = snap.figure_state(PROJECT_ROOT, pdf, cache)
    cache.save()
    story_data["health"] = snap.health_summary(list(states.values()))
    print(f"  {snap.health_line(story_data['health'])}")
    for (proj, num), st in states.items():
        if st["fresh"] is False:
            print(f"  [!] stale: {proj} fig {num} -- {'; '.join(st['stale_reasons'][:3])}")
        if st["preflight_errors"]:
            print(f"  [!] preflight: {proj} has {st['preflight_errors']} error(s)")
    if strict and (story_data["health"]["stale"] or story_data["health"]["preflight_errors"]):
        print("  [x] --strict: not compiling with stale figures or preflight errors "
              "(rebuild with `figrism build <project> --preflight`)")
        return None
    pg = _compendium_page()
    gap_pt = CAPTION_STYLE["figure_gap_pt"]

    temp_dir = PROJECT_ROOT / "outputs/.temp"
    temp_dir.mkdir(parents=True, exist_ok=True)
    cover_pdf = temp_dir / f"cover_{md_path.stem}.pdf"
    generate_cover_page(story_data, cover_pdf)

    # Pass 1: load each figure, measure its legend, and plan the pages.
    items = []
    page_no = 1  # cover
    for item in story_data["figures"]:
        proj = item["project"]
        f_num = item.get("figure_number", 1)
        fig_pdf = find_figure_pdf(proj, f_num)
        if not (fig_pdf and fig_pdf.exists()):
            print(f"  [-] Warning: Figure PDF not found for {proj} (Fig {f_num})")
            continue
        spec_info = get_figure_metadata(proj, f_num)
        fig_page = PdfReader(fig_pdf).pages[0]
        w_pt, h_pt = float(fig_page.mediabox.width), float(fig_page.mediabox.height)
        if w_pt > pg["content_w"] + 1.0 or h_pt > pg["content_h"] + 1.0:
            print(f"  [!] {item['role']}: figure is {w_pt * 25.4 / 72:.1f} x {h_pt * 25.4 / 72:.1f} mm, larger than the "
                  f"page content box ({pg['content_w'] * 25.4 / 72:.1f} x {pg['content_h'] * 25.4 / 72:.1f} mm); "
                  f"it will run into the margin.")
        meta = {
            "role": item["role"], "project": proj, "figure_number": f_num,
            "title": spec_info["title"], "panel_notes": spec_info["panel_notes"],
            "slug": spec_info["slug"], "description": item["description"],
            "page_num": 0, "total_pages": 0, "figure_page": 0, "continued": False,
        }
        cap_h = generate_caption_page(meta, pg["content_w"], 0.0, temp_dir / "caption_probe.pdf")
        page_no += 1
        legend_on_next = h_pt + gap_pt + cap_h > pg["content_h"]
        if legend_on_next:
            print(f"  [i] {item['role']}: figure + legend exceed the page by {(h_pt + gap_pt + cap_h - pg['content_h']) * 25.4 / 72:.1f} mm")
        items.append({"meta": meta, "fig_page": fig_page, "w": w_pt, "h": h_pt, "source_pdf": fig_pdf,
                      "figure_page_no": page_no, "legend_on_next": legend_on_next,
                      "state": states[(proj, f_num)]})
        if legend_on_next:
            page_no += 1

    # Tables after the figures (gate G2 of the table-rendering plan): one page per
    # table; a table longer than a page shows the rows that fit and names the rest.
    table_items = []
    for entry in story_data.get("tables", []):
        df, path = _load_table(entry)
        if df is None:
            print(f"  [-] Warning: table file not found for {entry['role']}: {entry['file']}")
            continue
        layout = table_layout(entry, df)
        shown = rows_that_fit(entry, df, layout, pg, temp_dir / "table_probe.pdf")
        page_no += 1
        table_items.append({"entry": entry, "df": df, "layout": layout, "page_no": page_no, "shown": shown})
    total_pages = page_no + 1          # + the closing appendix page

    # Pass 2: render legends with final page numbers and assemble A4 pages.
    writer = PdfWriter()
    writer.add_page(PdfReader(cover_pdf).pages[0])
    left, top = pg["margin"], pg["h"] - pg["margin"]
    for it in items:
        meta, n = it["meta"], it["figure_page_no"]
        meta.update(total_pages=total_pages, figure_page=n,
                    page_num=n + 1 if it["legend_on_next"] else n, continued=it["legend_on_next"])
        cap_pdf = temp_dir / f"caption_p{n}_{meta['project']}_{meta['figure_number']}.pdf"
        cap_h = generate_caption_page(meta, pg["content_w"], 0.0, cap_pdf)
        cap_page = PdfReader(cap_pdf).pages[0]

        # Expand the figure page's boxes so pypdf's clip path never trims glyph ascents at its edges.
        fig_page, pad_box = it["fig_page"], 36.0
        fig_page.cropbox.lower_left = (-pad_box, -pad_box)
        fig_page.cropbox.upper_right = (it["w"] + pad_box, it["h"] + pad_box)
        fig_page.mediabox.lower_left = (-pad_box, -pad_box)
        fig_page.mediabox.upper_right = (it["w"] + pad_box, it["h"] + pad_box)

        page = PageObject.create_blank_page(width=pg["w"], height=pg["h"])
        page.merge_transformed_page(fig_page, Transformation().translate(tx=left, ty=top - it["h"]))
        if it["legend_on_next"]:
            writer.add_page(page)
            page = PageObject.create_blank_page(width=pg["w"], height=pg["h"])
            page.merge_transformed_page(cap_page, Transformation().translate(tx=left, ty=top - cap_h))
        else:
            page.merge_transformed_page(cap_page, Transformation().translate(tx=left, ty=top - it["h"] - gap_pt - cap_h))
        writer.add_page(page)
        where = f"legend on page {n + 1}" if it["legend_on_next"] else "legend below"
        print(f"  [+] {meta['role']} -> page {n}/{total_pages} ({meta['project']} Fig {meta['figure_number']}; {where})")

    for ti in table_items:
        entry, n, layout = ti["entry"], ti["page_no"], ti["layout"]
        tab_pdf = temp_dir / f"table_p{n}_{Path(entry['file']).stem}.pdf"
        generate_table_page(entry, ti["df"], layout, pg, tab_pdf, n, total_pages, shown=ti["shown"])
        tab_page = PdfReader(tab_pdf).pages[0]
        page = PageObject.create_blank_page(width=pg["w"], height=pg["h"])
        if layout == "portrait":
            page.merge_transformed_page(tab_page, Transformation().translate(tx=left, ty=pg["margin"]))
        else:   # turned 90 deg: the table's top faces the page's left edge, as journals set wide tables
            page.merge_transformed_page(tab_page, Transformation().rotate(90).translate(
                tx=left + pg["content_w"], ty=pg["margin"]))
        writer.add_page(page)
        n_rows = len(_table_data(entry, ti["df"]))
        part = "" if ti["shown"] == n_rows else f"; first {ti['shown']} of {n_rows:,} rows, the rest named under it"
        print(f"  [+] {entry['role']} -> page {n}/{total_pages} ({layout}{part})")

    appendix_pdf = temp_dir / f"appendix_{md_path.stem}.pdf"
    generate_appendix_page(story_data, appendix_rows(items), appendix_pdf, total_pages, total_pages)
    writer.add_page(PdfReader(appendix_pdf).pages[0])
    print(f"  [+] Appendix -> page {total_pages}/{total_pages} (data, live numbers, source data, data requests)")
    add_outline(writer, outline_entries(items, table_items, total_pages))

    out_pdf = md_path.with_suffix(".pdf")
    with open(out_pdf, "wb") as f:
        writer.write(f)
    print(f"  ==> Compiled A4 compendium ({total_pages} pages, {len(items)} figures):\n      {out_pdf}")
    rev_dir = archive_revision(md_path, out_pdf, story_data, items)
    print(f"  ==> Revision {story_data['revision']} archived: {rev_dir.relative_to(PROJECT_ROOT)}\n")
    return out_pdf


def main() -> None:
    parser = argparse.ArgumentParser(description="Compile storyline multi-page PDF compendium with captions.")
    parser.add_argument("--plan", type=str, help="Path to specific storyline markdown file.")
    parser.add_argument("--all", action="store_true", help="Compile all storylines under docs/storylines/.")
    parser.add_argument("--strict", action="store_true",
                        help="Refuse to compile when a placed figure is stale or its project has preflight errors.")
    args = parser.parse_args()
    
    storylines_dir = PROJECT_ROOT / "docs/storylines"
    
    if args.plan:
        plan_file = Path(args.plan)
        if not plan_file.is_absolute():
            plan_file = PROJECT_ROOT / plan_file
        if not plan_file.exists():
            print(f"Error: Storyline file not found at {plan_file}")
            sys.exit(1)
        if compile_storyline_pdf(plan_file, args.strict) is None:
            sys.exit(1)
    else:
        md_files = sorted(storylines_dir.glob("figure_plan_*.md"))
        if not md_files:
            print(f"No storyline markdown files (figure_plan_*.md) found in {storylines_dir}")
            sys.exit(0)
        failed = [md for md in md_files if compile_storyline_pdf(md, args.strict) is None]
        if failed:
            sys.exit(1)


if __name__ == "__main__":
    main()

"""flow_diagram command lines, declared fonts in the PDF check, and the preflight save hook."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402

from figrism.preflight import check_pdf, declared_fonts  # noqa: E402
from figrism.renderers import render_flow_diagram  # noqa: E402

NODE = pd.DataFrame([{"id": "a", "x": 0, "y": 0, "w": 60, "h": 30, "title": "Build",
                      "body": "plain line\n$ figrism build\n`figrism verify`\nend"}])


def _texts(params):
    fig, ax = plt.subplots()
    render_flow_diagram(ax, NODE, params)
    out = {t.get_text(): t for t in ax.texts}
    plt.close(fig)
    return out


def test_command_lines_use_the_code_font():
    t = _texts({})
    code = t["$ figrism build\nfigrism verify"]          # two command lines in a row, backticks dropped
    assert "mono" in code.get_fontfamily()[0].lower()
    assert t["plain line"].get_fontfamily() != code.get_fontfamily()
    assert "end" in t


def test_no_code_font_keeps_one_body_text():
    t = _texts({"code_font": None})
    assert "plain line\n$ figrism build\n`figrism verify`\nend" in t


def test_declared_fonts_are_read_from_nested_config():
    cfg = {"plots": {"flow": {"code_font": "DejaVu Sans Mono"}}, "other": [{"code_font": "Courier"}]}
    assert declared_fonts(cfg) == ["Courier", "DejaVu Sans Mono"]


def test_a_declared_font_is_not_reported_as_not_allowed(tmp_path):
    fig, ax = plt.subplots()
    ax.text(0.1, 0.5, "$ run", family="DejaVu Sans Mono")
    pdf = tmp_path / "f.pdf"
    matplotlib.rcParams["pdf.fonttype"] = 42
    fig.savefig(pdf)
    plt.close(fig)
    base = {"allowed_fonts": ["Arial"]}
    assert any(f.check == "pdf_font_not_allowed" for f in check_pdf(pdf, base))
    declared = {**base, "declared_fonts": ["DejaVu Sans Mono", "DejaVu Sans"]}
    assert not any(f.check == "pdf_font_not_allowed" for f in check_pdf(pdf, declared))


def test_preflight_passes_a_pdfpages_save_through(tmp_path):
    """An analysis script that also writes a PDF through PdfPages (a compendium cover, say) must not fail the
    preflight run: the recorder took the PdfPages object for a file path (OSError on Windows)."""
    import os
    import subprocess
    import sys
    from pathlib import Path

    from figrism.repo_commands import plan_init, plan_new_project

    plan_init(tmp_path).apply()
    plan_new_project(tmp_path, "demo", domain="lab", category="exploratory").apply()
    script = tmp_path / "analysis" / "lab" / "exploratory" / "demo_analysis.py"
    script.write_text(
        "import matplotlib\nmatplotlib.use('Agg')\nimport matplotlib.pyplot as plt\n"
        "from matplotlib.backends.backend_pdf import PdfPages\n"
        "fig, ax = plt.subplots(figsize=(3, 2))\nax.plot([0, 1], [0, 1])\n"
        "with PdfPages('cover.pdf') as pdf:\n    pdf.savefig(fig)\n", encoding="utf-8")
    src = str(Path(__file__).resolve().parents[1])
    env = {**os.environ, "PYTHONPATH": src, "PYTHONUTF8": "1"}
    done = subprocess.run([sys.executable, "-m", "figrism.tools.preflight", "--projects", "demo"], cwd=tmp_path,
                          env=env, capture_output=True, text=True, timeout=300)
    assert "OSError" not in done.stderr + done.stdout, done.stdout + done.stderr
    assert (tmp_path / "cover.pdf").stat().st_size > 0


def test_cover_table_of_a_one_figure_storyline_keeps_natural_row_heights(tmp_path, monkeypatch):
    """The table's minimum height was 0.35 of the page: one figure made a header of ~35 mm and a row of ~69 mm."""
    from pathlib import Path

    from figrism.tools import compile_storyline_pdf as c

    caught = []

    class Capture:                                   # stands in for PdfPages: keep the figure, write nothing
        def __init__(self, *_a, **_k): pass
        def __enter__(self): return self
        def __exit__(self, *_a): return False
        def savefig(self, fig, **_k): caught.append(fig)

    monkeypatch.setattr(c, "PdfPages", Capture)
    story = {"title": "# Manuscript Storyline: demo", "path": Path("figure_plan_demo.md"), "revision": "R001",
             "git": {}, "hypothesis": "A hypothesis.", "tables": [],
             "figures": [{"project": "demo-project", "role": "Main Figure 1", "description": "What it shows."}]}
    c.generate_cover_page(story, tmp_path / "cover.pdf")
    cells = caught[0].axes[0].tables[0].get_celld()
    tallest = max(cell.get_height() for cell in cells.values())
    assert tallest < 0.1, tallest                    # the page is 1.0 high; the old floor gave ~0.23 per row
    plt.close(caught[0])

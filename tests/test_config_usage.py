"""Config-key usage (figrism.config_usage, roadmap 2.1): what a build read,
what it asked for but the config lacked, and what figrism lint makes of that."""
from __future__ import annotations

import copy
import json

import pytest

from figrism import config_usage as cu


@pytest.fixture(autouse=True)
def _clean():
    for reg in (cu.READ, cu.MISSED, cu.DEFAULTS):
        reg.clear()
    yield
    for reg in (cu.READ, cu.MISSED, cu.DEFAULTS):
        reg.clear()


def test_tracking_dict_records_reads_and_misses():
    d = cu.TrackingDict({"plots": {"volcano": {"lfc_min": 1.0, "fdr_max": 0.05}, "pca": {"n": 2}},
                         "figures": {"dpi": 300}}, owner="c.yaml")
    v = d.get("plots", {}).get("volcano", {})
    assert v.get("lfc_min", 0.5) == 1.0
    assert v.get("legend_fontsize", 7) == 7                 # absent: default used
    assert d["figures"]["dpi"] == 300
    assert cu.READ["c.yaml"] == {"plots", "plots.volcano", "plots.volcano.lfc_min", "figures", "figures.dpi"}
    assert cu.MISSED["c.yaml"] == {"plots.volcano.legend_fontsize"}
    merged = {**d["plots"]["pca"]}                           # bulk copy counts as reading
    assert merged == {"n": 2} and "plots.pca.n" in cu.READ["c.yaml"]
    assert isinstance(d["plots"], dict)
    assert json.loads(json.dumps(d))["figures"]["dpi"] == 300   # still serialisable
    assert type(copy.deepcopy(d)) is dict


def test_lint_reports_unread_typos_and_defaults():
    config = {"project": {"name": "p"}, "plots": {"volcano": {"lfc_min": 1.0, "legend_font_size": 8, "old_key": 1}},
              "figures": {"dpi": 300, "palette": ["#000", "#fff"]}}
    read = {"plots", "plots.volcano", "plots.volcano.lfc_min", "figures.dpi", "figures.palette"}
    missed = {"plots.volcano.legend_fontsize", "figures.title_size"}
    res = cu.lint(config, read, missed)
    assert res["unread"] == ["plots.volcano.legend_font_size", "plots.volcano.old_key"]   # project.* is tooling
    assert res["typos"] == [{"key": "plots.volcano.legend_font_size", "code_reads": "plots.volcano.legend_fontsize"}]
    assert res["missed"] == ["figures.title_size", "plots.volcano.legend_fontsize"]


def test_unread_keys_are_grouped_by_reason():
    config = {"plots": {"old_heatmap": {"term_col": "x", "title_pad": 3},
                        "strip": {"show_band": False, "band": {"width": 1, "color": "k"}, "size": 2},
                        "panel": {"mode": "bars", "venn": {"alpha": 0.5}}}}
    read = {"plots.strip.show_band", "plots.strip.size", "plots.panel.mode"}
    code = 'cfg.get("strip"); s.get("show_band"); s.get("band"); p.get("venn"); p.get("mode")'
    unread = cu.lint(config, read, set())["unread"]
    groups = {g["key"]: g for g in cu.classify_unread(config, unread, read, code)}
    assert groups["plots.old_heatmap"] == {"key": "plots.old_heatmap", "keys": 2, "why": "no_code"}
    assert groups["plots.strip.band"]["why"] == "switched_off" and groups["plots.strip.band"]["toggle"] == "plots.strip.show_band"
    assert groups["plots.panel.venn"]["why"] == "not_reached"


def test_instrumented_renderers_record_the_defaults_they_fall_back_on():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import pandas as pd
    from figrism import renderers as R
    cu.instrument_renderers()
    cu.instrument_renderers()                                # idempotent
    assert R.render_stacked_share_hbar._fa_tracked
    fig, ax = plt.subplots()
    counts = pd.DataFrame({"a": [3, 1], "b": [1, 3]}, index=["g1", "g2"])
    R.render_stacked_share_hbar(ax, counts, {"colors": {"a": "#000000", "b": "#ffffff"}})
    plt.close(fig)
    used = cu.DEFAULTS["renderer:render_stacked_share_hbar"]
    assert used and "colors" not in used                    # given keys are not defaults
    assert all(isinstance(k, str) for k in used)


def test_packs_are_wrapped_only_when_a_script_imports_them():
    """A build that never uses the omics pack must not load it (its files would
    join the figure's provenance as code); one that does gets it wrapped."""
    import subprocess
    import sys
    code = (
        "import sys\n"
        "from figrism import config_usage as cu\n"
        "cu.instrument_renderers()\n"
        "print('loaded_before', 'figrism_omics' in sys.modules)\n"
        "from figrism_omics.renderers import render_volcano\n"
        "print('wrapped_after', getattr(render_volcano, '_fa_tracked', False))\n"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert "loaded_before False" in out and "wrapped_after True" in out


def test_core_renderers_are_wrapped_only_when_a_script_imports_them():
    """The core renderer package loads seaborn and scipy; a build whose script
    never imports it must not pay for that (paper evidence E11)."""
    import subprocess
    import sys
    code = (
        "import sys\n"
        "from figrism import config_usage as cu\n"
        "cu.instrument_renderers()\n"
        "print('loaded_before', 'figrism.renderers' in sys.modules)\n"
        "from figrism.renderers import render_stacked_share_hbar\n"
        "print('wrapped_after', getattr(render_stacked_share_hbar, '_fa_tracked', False))\n"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert "loaded_before False" in out and "wrapped_after True" in out
# A plots block holds the renderer's parameters next to keys the analysis script reads itself, so
# "the schema does not declare it" is not a fault on its own. The pair of conditions is: the
# renderer's schema does not declare it AND this build never read it -- then nothing reads it, and
# a parameter that looks set is doing nothing with no signal anywhere.
PLOTS = {"plots": {"panel": {"renderer": "figrism.renderers:render_dot_matrix",
                             "bundle": "raw_data/x/inputs/data.csv",
                             "row_col": "gene",            # declared, read
                             "bundle_path": "elsewhere",   # undeclared, but the script reads it
                             "colour_order": ["a"]}}}      # undeclared and read by nobody: dead


def test_a_plot_key_no_schema_declares_and_nobody_read_is_reported_dead():
    from figrism.config_usage import dead_plot_keys
    unread = ["plots.panel.colour_order"]
    found = dead_plot_keys(PLOTS, unread)
    assert [d["key"] for d in found] == ["plots.panel.colour_order"]
    assert found[0]["schema"] == "dot_matrix"


def test_an_undeclared_key_is_judged_only_when_nothing_read_it():
    from figrism.config_usage import dead_plot_keys
    # bundle_path is undeclared by the renderer, but the script reads it, so it is never unread
    # and the check never sees it. With nothing unread, nothing is dead.
    assert dead_plot_keys(PLOTS, []) == []
    # Should the script stop reading it, the same key becomes dead -- which is the point: the
    # verdict follows what was read, not what the schema happens to list.
    assert [d["key"] for d in dead_plot_keys(PLOTS, ["plots.panel.bundle_path"])] == \
        ["plots.panel.bundle_path"]


def test_a_renderer_that_cannot_be_imported_is_left_alone():
    from figrism.config_usage import dead_plot_keys
    cfg = {"plots": {"p": {"renderer": "no_such_module:render_nothing", "whatever": 1}}}
    assert dead_plot_keys(cfg, ["plots.p.whatever"]) == []

"""Preflight's checks that data are shown as they are (family C9) and ``figrism audit`` (figrism.integrity)."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pytest  # noqa: E402

from figrism.cli import main as cli_main  # noqa: E402
from figrism.integrity import audit, data_inputs, scan_source  # noqa: E402
from figrism.preflight import preflight  # noqa: E402

C9 = {"bar_truncated_baseline", "data_clipped_by_axis", "dual_axis_detected"}
BAR, CLIP, DUAL = sorted(C9)


def _found(draw, params: dict | None = None):
    fig, ax = plt.subplots(figsize=(3.2, 2.4))
    try:
        draw(ax)
        return [f for f in preflight(fig, "tight", params=params) if f.check in C9]
    finally:
        plt.close(fig)


# -------------------------------------------------------- the drawn figure --
def _twin_labels(ax):
    ax.scatter([1, 2], [1, 2])
    ax.twinx().set_yticks([0, 1], ["low", "high"])


def _twin_same_scale(ax):
    ax.plot([1, 2, 3])
    twin = ax.twinx()
    twin.plot([1, 3, 2])
    twin.set_ylim(ax.get_ylim())


XS = np.linspace(0.1, 3, 60)
CASES = [
    # what is drawn, the finding expected (None: no finding)
    ("bars_cut", BAR, lambda ax: (ax.bar([0, 1], [95, 100]), ax.set_ylim(90, 105))),
    ("barh_cut_inverted", BAR, lambda ax: (ax.barh([0, 1], [95, 100]), ax.set_xlim(105, 90))),
    ("reference_cut", BAR, lambda ax: (ax.bar([0, 1], [2, 3], bottom=1), ax.set_ylim(1.5, 5))),
    ("bars_whole", None, lambda ax: (ax.bar([0, 1], [95, 100]), ax.set_ylim(0, 105))),
    ("bars_from_reference", None, lambda ax: (ax.bar([0, 1], [.6, -.4], bottom=1), ax.set_ylim(.4, 2))),
    ("bars_log", None, lambda ax: (ax.bar([0, 1], [95, 100]), ax.set_yscale("log"), ax.set_ylim(10, 200))),
    ("intervals", None, lambda ax: (ax.barh([0, 1, 2], [20, 15, 30], left=[100, 140, 190]), ax.set_xlim(90, 230))),
    ("line_cut", CLIP, lambda ax: (ax.plot([0, 1, 2, 3], [1, 2, 20, 3]), ax.set_ylim(0, 10))),
    ("scatter_cut", CLIP, lambda ax: (ax.scatter([0, 1, 2], [1, 5, 50]), ax.set_ylim(0, 10))),
    ("bar_end_cut", CLIP, lambda ax: (ax.bar(["A", "B"], [5, 20]), ax.set_ylim(0, 10))),
    ("categories_cut", CLIP, lambda ax: (ax.plot(["A", "B", "C"], [1, 2, 30], "o-"), ax.set_ylim(0, 10))),
    ("categories", None, lambda ax: ax.plot(["A", "B", "C"], [1, 2, 3])),
    ("window_on_a_track", None, lambda ax: (ax.plot(range(100), [1.0 if 40 <= x <= 60 else 999.0 for x in range(100)]),
                                            ax.set_xlim(40, 60), ax.set_ylim(0, 2))),
    ("identity_line", None, lambda ax: (ax.scatter([1, 2], [1, 2]), ax.plot([-9, 9], [-9, 9], color="k"),
                                        ax.set_xlim(0, 3), ax.set_ylim(0, 3))),
    ("threshold_curve", None, lambda ax: (ax.scatter([1, 2], [1, 2]), ax.plot(XS, 1 / XS, "--"), ax.set_ylim(0, 3))),
    ("masked_point", None, lambda ax: (ax.scatter(np.ma.array([1, 2, 99], mask=[0, 0, 1]), [1, 2, 3]),
                                       ax.set_xlim(0, 3))),
    ("unclipped_marks", None, lambda ax: (ax.scatter([1, 9], [1, 1], clip_on=False), ax.set_xlim(0, 3))),
    ("two_scales", DUAL, lambda ax: (ax.plot([1, 2, 3]), ax.twinx().plot([100, 300, 200]))),
    ("twin_for_labels", None, _twin_labels),
    ("twin_same_scale", None, _twin_same_scale),
    ("secondary_axis", None, lambda ax: (ax.plot([1, 2]), ax.secondary_yaxis(
        "right", functions=(lambda v: v * 2, lambda v: v / 2)))),
]


@pytest.mark.parametrize("expected,draw", [c[1:] for c in CASES], ids=[c[0] for c in CASES])
def test_data_shown_as_they_are(expected, draw) -> None:
    assert [f.check for f in _found(draw)] == ([expected] if expected else [])


def test_findings_are_warnings_with_their_numbers() -> None:
    (cut,) = _found(lambda ax: (ax.scatter([0, 1, 2, 3], [1, 5, 50, 60]), ax.set_ylim(0, 10)))
    assert (cut.severity, cut.measured) == ("warn", 2.0) and "2 of 4 scatter point(s)" in cut.message
    (bars,) = _found(lambda ax: (ax.bar([0, 1], [95, 100]), ax.set_ylim(90, 105)))
    assert (bars.severity, bars.measured, bars.threshold) == ("warn", 90.0, 0.0)


def test_a_defect_shown_on_purpose_is_info() -> None:
    (f,) = _found(lambda ax: (ax.bar([0, 1], [95, 100]), ax.set_ylim(90, 105), ax.set_gid("figrism-allow:zoom")),
                  {"allow": {"zoom": "teaching example"}})
    assert f.severity == "info" and "teaching example" in f.message


def test_axes_of_different_subfigures_do_not_share_a_frame() -> None:
    fig = plt.figure(figsize=(6, 4))
    for i, sub in enumerate(fig.subfigures(2, 2).flat):
        sub.add_axes([0.18, 0.20, 0.72, 0.68]).plot([0, 1, 2], [0, i, 2 * i])
    found = [f.check for f in preflight(fig, "tight")]
    plt.close(fig)
    assert DUAL not in found


# ----------------------------------------------------------- random numbers --
def _checks(source: str) -> list[tuple[str, int, bool]]:
    return [(f["check"], f["line"], f["allowed"] is not None) for f in scan_source(source)]


@pytest.mark.parametrize("source,expected", [
    ("import numpy as np\nrng = np.random.default_rng(1)\nx = rng.normal(size=5)\n", [("random_values", 3)]),
    ("import numpy as np\nrng = np.random.default_rng()\n", [("rng_unseeded", 2)]),
    ("import numpy as np\nrng = np.random.default_rng(seed=None)\n", [("rng_unseeded", 2)]),
    ("import numpy as np\nx = np.random.rand(3)\n", [("random_values", 2), ("rng_unseeded", 2)]),
    ("import numpy as np\nnp.random.seed(4)\nx = np.random.rand(3)\n", [("random_values", 3)]),
    ("from numpy.random import default_rng as make\ng = make(1)\ny = g.choice([1, 2])\n", [("random_values", 3)]),
    ("import random\nrandom.seed(1)\nx = random.choice([1, 2])\n", [("random_values", 3)]),
    ("def jitter(rng, n):\n    return rng.uniform(-1, 1, n)\n", [("random_values", 2)]),
    ("from scipy import stats\nx = stats.norm.rvs(size=3)\n", [("random_values", 2), ("rng_unseeded", 2)]),
    ("from scipy import stats\nx = stats.norm.rvs(size=3, random_state=1)\n", [("random_values", 2)]),
    ("def f(df):\n    return df.sample(n=9, random_state=0)\n", [("random_values", 2)]),
    ("def f(df):\n    return df.sample(frac=.5)\n", [("random_values", 2), ("rng_unseeded", 2)]),
    # names that only look like a draw
    ("def f(model, box):\n    return model.gamma(2), box.choice('a'), box.sample()\n", []),
    ("import numpy as np\nrng = np.random.default_rng(1)\n", []),
])
def test_scan_source(source, expected) -> None:
    assert [(c, line) for c, line, _ in _checks(source)] == expected


HEAD = "import numpy as np\nrng = np.random.default_rng(1)\n"


def test_each_call_needs_its_own_reason() -> None:
    src = (HEAD + "a = rng.uniform()  # figrism: allow-rng jitter on x\n"
                  "# figrism: allow-rng null distribution of the permutation test,\n"
                  "# 1,000 rounds\n"
                  "b = rng.permutation(\n    9)\n"
                  "c = rng.normal(  # noqa\n    size=2)  # figrism: allow-rng: bootstrap\n"
                  "d = rng.normal()\n")
    assert _checks(src) == [("random_values", 3, True), ("random_values", 6, True), ("random_values", 8, True),
                            ("random_values", 10, False)]
    assert scan_source(src)[0]["allowed"] == "jitter on x"
    assert scan_source(src)[2]["allowed"] == "bootstrap"


def test_a_comment_after_code_does_not_cover_the_next_line() -> None:
    assert _checks(HEAD + "a = rng.uniform()  # figrism: allow-rng jitter\nb = rng.uniform()\n")[1][2] is False


def test_allowing_without_a_reason_allows_nothing() -> None:
    assert _checks(HEAD + "a = rng.uniform()  # figrism: allow-rng\n") == [("allow_without_reason", 3, False)]


def test_a_reason_does_not_excuse_a_missing_seed() -> None:
    src = "import numpy as np\nx = np.random.rand(3)  # figrism: allow-rng jitter\n"
    assert _checks(src) == [("random_values", 2, True), ("rng_unseeded", 2, False)]


# ------------------------------------------------- data inputs and command --
def _repo(root: Path, figures: dict[str, tuple[list[str], str]], scripts: dict[str, str] | None = None) -> Path:
    """A repository with published figures: project -> (inputs its build recorded, extra config text)."""
    (root / ".figrism").write_text("", encoding="utf-8")
    (root / "configs").mkdir()
    for name, (inputs, extra) in figures.items():
        cfg = f"configs/config_{name}.yaml"
        (root / cfg).write_text(f"project: {{name: {name}}}\n{extra}", encoding="utf-8")
        out = root / "outputs" / name / "figures" / "figure_01_main"
        out.mkdir(parents=True)
        (out / "figure_01.provenance.json").write_text(json.dumps(
            {"config": {"path": cfg}, "inputs": [{"path": p} for p in [cfg, *inputs]]}), encoding="utf-8")
    for rel, text in (scripts or {}).items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    return root


def test_data_inputs_leaves_out_settings_and_text() -> None:
    paths = ["configs/config_a.yaml", "styles/print.yaml", "analysis/a.py", "raw_data/x/metadata/metadata.yaml",
             "docs/data/table.csv"]
    assert data_inputs({"inputs": [{"path": p} for p in paths]}) == ["raw_data/x/metadata/metadata.yaml",
                                                                    "docs/data/table.csv"]


def test_figures_without_raw_data(tmp_path) -> None:
    root = _repo(tmp_path, {
        "good": (["raw_data/x/inputs/data.csv", "tmp/cache.csv"], ""),
        "none": ([], ""),
        "outside": (["docs/data/t.csv"], ""),
        "schematic": ([], "audit: {allow: {no_data_input: 'schematic; no data'}}\n"),
        "unsaid": ([], "audit: {allow: {no_data_input: }}\n"),
        "other_reason": ([], "audit: {allow: {data_outside_raw: 'measured table'}}\n"),
        "moved": ([], ""),
    })
    (root / "configs" / "config_moved.yaml").unlink()                # left from a project that was renamed
    res = audit(root, rng=False)
    assert {f["where"].split("/")[1]: (f["check"], f["allowed"]) for f in res["findings"]} == {
        "none": ("no_data_input", None), "outside": ("data_outside_raw", None),
        "schematic": ("no_data_input", "schematic; no data"), "unsaid": ("allow_without_reason", None),
        "other_reason": ("no_data_input", None)}
    assert (res["figures"], res["unexplained"], res["allowed"], res["ok"]) == (6, 4, 1, False)


def test_command(tmp_path, capsys) -> None:
    root = _repo(tmp_path, {"good": (["raw_data/x/inputs/data.csv"], "")}, {
        "analysis/clean.py": "\ufeffimport pandas as pd\n",
        "analysis/jitter.py": HEAD + "a = rng.uniform()  # figrism: allow-rng jitter on x\n",
        "scripts/broken.py": "def f(:\n",
    })
    base = ["--root", str(root), "audit"]
    assert cli_main([*base, "--json"]) == 1
    out = json.loads(capsys.readouterr().out)
    assert [(f["check"], f["where"]) for f in out["findings"] if f["allowed"] is None] == [
        ("script_unreadable", "scripts/broken.py")]
    assert (out["files"], out["figures"], out["allowed"]) == (3, 1, 1)

    assert cli_main([*base, "--inputs"]) == 0
    assert cli_main([*base, "analysis"]) == 0                        # a path: scripts only
    text = capsys.readouterr().out
    assert "jitter on x" not in text and "1 explained" in text
    assert cli_main([*base, "analysis", "--all"]) == 0
    assert "reason: jitter on x" in capsys.readouterr().out
    assert cli_main([*base, "no_such_folder"]) == 2
    assert cli_main([*base, "analysis", "--inputs"]) == 2


def test_this_repository_explains_its_random_numbers() -> None:
    res = audit(Path(__file__).resolve().parents[1], inputs=False)
    assert res["ok"], [f"{f['where']}:{f['line']} {f['message']}" for f in res["findings"] if f["allowed"] is None]

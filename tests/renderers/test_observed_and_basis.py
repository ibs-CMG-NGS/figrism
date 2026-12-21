"""The observed-value line of the histogram and the length-basis marks of segment_array."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from figrism.renderers import render_histogram  # noqa: E402
from figrism_omics.renderers import render_segment_array  # noqa: E402


def test_observed_row_is_a_line_and_is_not_binned():
    df = pd.DataFrame({"n": [1, 2, 3, 4, 50], "perm_id": ["1", "2", "3", "4", "observed"],
                       "perm_p": [None, None, None, None, 0.2]})
    fig, ax = plt.subplots()
    counts = render_histogram(ax, df, {"x_col": "n", "bins": 3, "observed_col": "perm_id",
                                       "observed_label": "P = {perm_p:.2f}"})
    assert counts["count"].sum() == 4
    assert counts["bin_right"].max() == 4
    assert [line.get_xdata()[0] for line in ax.lines] == [50]
    assert [t.get_text() for t in ax.texts] == ["P = 0.20"]
    plt.close(fig)


def test_basis_hatches_only_the_uncertain_segments():
    df = pd.DataFrame({"length_bp": [100, 200, 300], "kind": ["a", "a", "a"], "basis": ["measured", "estimate", None]})
    fig, ax = plt.subplots()
    render_segment_array(ax, df, {"basis_col": "basis", "label_col": None, "flank_kinds": []})
    assert [p.get_hatch() for p in ax.patches] == [None, "///", None]
    assert [p.get_linestyle() for p in ax.patches] == ["-", "--", "-"]
    plt.close(fig)

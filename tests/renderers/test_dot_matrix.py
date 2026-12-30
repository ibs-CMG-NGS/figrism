"""render_dot_matrix places one dot per filled cell, sized by count and coloured by category."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from figrism.renderers import render_dot_matrix  # noqa: E402

DATA = pd.DataFrame({"gene": ["A", "A", "B", "C"], "feature": ["CDS", "CDS", "UTR", "CDS"],
                     "n": [2, 1, 1, 4], "origin": ["x", "y", "y", "x"], "line": ["L1", "L1", "L1", "L2"]})


def test_cells_are_summed_and_take_the_first_category():
    fig, ax = plt.subplots()
    cells = render_dot_matrix(ax, DATA, {"row_col": "gene", "col_col": "feature", "size_col": "n",
                                         "color_col": "origin", "color_order": ["y", "x"],
                                         "row_group_col": "line"})
    a = cells[(cells["gene"] == "A") & (cells["feature"] == "CDS")].iloc[0]
    assert a["n"] == 3 and a["kind"] == "y"
    assert len(cells) == 3
    assert [t.get_text() for t in ax.get_yticklabels()] == ["A", "B", "C"]
    assert ax.get_legend() is not None
    plt.close(fig)


def test_orders_drop_unlisted_cells():
    fig, ax = plt.subplots()
    cells = render_dot_matrix(ax, DATA, {"row_col": "gene", "col_col": "feature", "row_order": ["A", "C"],
                                         "col_order": ["CDS"], "show_legend": False})
    assert set(cells["gene"]) == {"A", "C"}
    plt.close(fig)


def test_split_cells_show_one_dot_per_category():
    fig, ax = plt.subplots()
    cells = render_dot_matrix(ax, DATA, {"row_col": "gene", "col_col": "feature", "size_col": "n",
                                         "color_col": "origin", "multi": "split", "split_offset": 0.3})
    a = cells[(cells["gene"] == "A") & (cells["feature"] == "CDS")].sort_values("x")
    assert list(a["kind"]) == ["x", "y"] and list(a["n"]) == [2, 1]
    assert abs((a["x"].iloc[1] - a["x"].iloc[0]) - 0.3) < 1e-9
    plt.close(fig)


def test_a_numeric_colour_column_draws_a_colourbar():
    df = pd.DataFrame({"gene": ["A", "A", "B"], "feature": ["L1", "L2", "L1"],
                       "n": [1, 2, 3], "expr": [0.5, 2.5, 1.5]})
    fig, ax = plt.subplots()
    cells = render_dot_matrix(ax, df, {"row_col": "gene", "col_col": "feature", "size_col": "n",
                                       "color_col": "expr", "colorbar_label": "mean expression"})
    assert "value" in cells.columns and list(cells["value"]) == [0.5, 2.5, 1.5]
    assert len(fig.axes) >= 2                       # the colourbar is its own axes
    plt.close(fig)


def test_color_mode_categorical_keeps_a_numeric_column_a_category():
    fig, ax = plt.subplots()
    df = DATA.assign(batch=[1, 1, 2, 2])
    cells = render_dot_matrix(ax, df, {"row_col": "gene", "col_col": "feature", "color_col": "batch",
                                       "color_mode": "categorical", "show_legend": True})
    assert "kind" in cells.columns and set(cells["kind"]) == {1, 2}
    plt.close(fig)
# An axis whose categories are positions -- coordinates along a chromosome, time points, doses --
# says where things are, so the order it defaults to is a claim and not a cosmetic choice. The
# renderer sorts its frame by colour category (that is how ``multi="first"`` picks the winner of a
# shared cell); reading the default axis order off that sorted frame reordered the axis by colour.
ORDERED = pd.DataFrame({"pos": ["p1", "p2", "p3"], "sample": ["s1", "s2", "s3"],
                        "call": ["b", "b", "a"]})


def test_axis_order_defaults_to_the_data_order_not_the_colour_order():
    fig, ax = plt.subplots()
    cells = render_dot_matrix(ax, ORDERED, {"row_col": "sample", "col_col": "pos",
                                            "color_col": "call", "color_order": ["a", "b"],
                                            "show_legend": False})
    # "a" ranks first, so the sorted frame starts at p3/s3; the axes must not follow it.
    assert [t.get_text() for t in ax.get_xticklabels()] == ["p1", "p2", "p3"]
    assert [t.get_text() for t in ax.get_yticklabels()] == ["s1", "s2", "s3"]
    # And the cells still sit under the labels they belong to.
    x = dict(zip(cells["pos"], cells["x"]))
    assert x["p1"] < x["p2"] < x["p3"]
    plt.close(fig)


def test_an_explicit_order_still_wins():
    fig, ax = plt.subplots()
    render_dot_matrix(ax, ORDERED, {"row_col": "sample", "col_col": "pos", "color_col": "call",
                                    "col_order": ["p3", "p2", "p1"], "show_legend": False})
    assert [t.get_text() for t in ax.get_xticklabels()] == ["p3", "p2", "p1"]
    plt.close(fig)

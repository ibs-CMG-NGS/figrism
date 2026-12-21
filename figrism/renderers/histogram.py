"""Histogram: how a value is distributed, one histogram per group drawn over
each other (outlines or translucent bars) on shared bins.

Data: one row per observation -- ``x_col`` (the value) and optionally
``group_col``. With ``observed_col``, the rows marked ``observed_value`` in that
column are not binned but drawn as a vertical line -- an observed statistic
against its permutation null, both from the analysis (decision 0007). Returns the counts drawn (group, bin_left, bin_right, count or
density), ready for ``figrism.source_data.add``.
"""
from __future__ import annotations

FAMILY = "column"    # gallery family (figrism/family.py): the shape this module draws

import numpy as np
import pandas as pd

from ..schema import Param, Schema, uses_schema
from ._basic import GROUPS, TEXT, X_AXIS, Y_AXIS, finish, groups, legend

SCHEMA = Schema("histogram", extends=[GROUPS, X_AXIS, Y_AXIS, TEXT], params=[
    # [Data]
    Param("x_col", str, "value", role="Column with the values"),
    Param("bins", int, 20, unit="number of bins", range=(1, None), role="Number of equal-width bins (shared by all groups)",
          tune="lower for small samples, raise for large ones"),
    Param("bin_min", float, None, unit="data coords", role="Left edge of the first bin (default: smallest value)"),
    Param("bin_max", float, None, unit="data coords", role="Right edge of the last bin (default: largest value)"),
    Param("density", bool, False, role="Show density (area 1 per group) instead of counts, so groups of different size compare"),
    # [Bars]
    Param("style", ("step", "bar"), "step", role="Outlines (step) or filled bars (bar); outlines read better with several groups"),
    Param("line_width", float, 1.0, unit="pt", range=(0, None), role="Outline width"),
    Param("fill_alpha", float, 0.35, unit="[0-1] opacity", range=(0, 1), role="Fill opacity of bars (style bar)"),
    # [Observed value]
    Param("observed_col", str, None, role="Column that marks the observed rows (none: every row is binned)"),
    Param("observed_value", str, "observed", role="Value of observed_col that marks an observed row"),
    Param("observed_label", str, None,
          role="Text at the line, with the row's columns in braces, e.g. 'observed, P = {perm_p:.3f}' (none: no text)"),
    Param("observed_color", "color", None, unit="hex color", role="Line and text colour (default: the group's colour)"),
    Param("observed_width", float, 1.2, unit="pt", range=(0, None), role="Observed line width"),
    Param("observed_style", str, "--", role="Observed line style (matplotlib)"),
    Param("observed_label_size", float, 6.0, unit="pt", range=(0, None), role="Size of the observed label"),
    Param("observed_label_y", float, 0.97, unit="fraction of the axes height", range=(0, 1),
          role="Height of the first label; further groups step down"),
])


@uses_schema(SCHEMA)
def render_histogram(ax, df, params):
    """Draw the histograms onto ``ax``; returns the counts drawn."""
    x_col = params.get("x_col", "value")
    values = pd.to_numeric(df[x_col], errors="coerce")
    obs_col, observed = params.get("observed_col"), df.iloc[0:0]
    if obs_col:
        mask = df[obs_col].astype(str) == str(params.get("observed_value", "observed"))
        observed, df, values = df[mask].assign(**{x_col: values[mask]}), df[~mask], values[~mask]
    lo = params.get("bin_min") if params.get("bin_min") is not None else float(values.min())
    hi = params.get("bin_max") if params.get("bin_max") is not None else float(values.max())
    edges = np.linspace(lo, hi, int(params.get("bins", 20)) + 1)
    density, style = params.get("density", False), params.get("style", "step")
    rows = []
    grouped = bool(params.get("group_col"))
    for g, sub, color, label in groups(df.assign(**{x_col: values}).dropna(subset=[x_col]), params):
        v = sub[x_col].to_numpy()
        counts, _ = np.histogram(v, bins=edges, density=density)
        if style == "step":
            ax.hist(v, bins=edges, density=density, histtype="step", color=color, label=label,
                    linewidth=params.get("line_width", 1.0))
        else:
            ax.hist(v, bins=edges, density=density, histtype="stepfilled", color=color, label=label,
                    alpha=params.get("fill_alpha", 0.35), edgecolor=color, linewidth=params.get("line_width", 1.0))
        rows += [{"group": g, "bin_left": a, "bin_right": b, "density" if density else "count": c}
                 for a, b, c in zip(edges[:-1], edges[1:], counts)]
    finish(ax, params, x_col, "density" if density else "count")
    if len(observed):
        _observed_lines(ax, observed, df, x_col, params)
    legend(ax, params, grouped)
    return pd.DataFrame(rows)


def _observed_lines(ax, observed, null, x_col, params):
    """One vertical line per observed row, in its group's colour, with the label."""
    group_col = params.get("group_col")
    colors = {g: color for g, _, color, _ in groups(null, params)}
    size = params.get("observed_label_size", 6.0)
    step = size * 1.4 / 72.0 / (ax.get_window_extent().height / ax.figure.dpi)    # one text line, in axes height
    for i, (_, row) in enumerate(observed.iterrows()):
        v = float(row[x_col])
        color = params.get("observed_color") or (colors.get(row[group_col]) if group_col else None) or "#111827"
        ax.axvline(v, color=color, linewidth=params.get("observed_width", 1.2),
                   linestyle=params.get("observed_style", "--"))
        template = params.get("observed_label")
        if not template:
            continue
        left, right = ax.get_xlim()
        past_middle = v > (left + right) / 2
        ax.annotate(template.format(**row.to_dict()), xy=(v, params.get("observed_label_y", 0.97) - i * step),
                    xycoords=ax.get_xaxis_transform(), xytext=(-2 if past_middle else 2, 0),
                    textcoords="offset points", ha="right" if past_middle else "left", va="top",
                    fontsize=size, color=color)

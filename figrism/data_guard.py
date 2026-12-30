"""Lightweight runtime data-contract validator (zero external dependencies).

Provides fail-fast checks on DataFrames during analysis and right before plotting,
without requiring Pandera or Great Expectations::

    from figrism import data_guard

    df = data_guard.check_dataframe(
        df,
        name="cohort_expression",
        required_cols=["sample_id", "value"],
        expected_n=6,
        sample_col="sample_id",
        expected_samples=["WT_1", "WT_2", "WT_3", "KO_1", "KO_2", "KO_3"],
        max_nan_frac=0.05,
        disallow_constant=["value"],
    )

    df = data_guard.check_against_raw(
        df,
        raw_df,
        name="filtered_cohort",
        sample_col="sample_id",
        value_cols=["value"],
        flag_nan_disappeared=True,
    )

Passing checks are recorded in ``PENDING`` and captured into ``provenance.json``
under ``data_checks`` when run through ``figrism.provenance``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

import numpy as np
import pandas as pd

PENDING: list[dict] = []


class DataContractError(ValueError):
    """Raised when a DataFrame violates a runtime data-integrity contract."""


def take() -> list[dict]:
    """Return and clear runtime data-check records registered since the last call."""
    out = PENDING[:]
    PENDING.clear()
    return out


def _fmt_sample_set(items: set, limit: int = 8) -> str:
    ordered = sorted(str(x) for x in items)
    if len(ordered) <= limit:
        return ", ".join(ordered)
    return ", ".join(ordered[:limit]) + f" (+{len(ordered) - limit} more)"


def check_dataframe(
    df: pd.DataFrame,
    *,
    name: str = "",
    required_cols: Iterable[str] = (),
    expected_n: int | None = None,
    min_rows: int = 1,
    max_rows: int | None = None,
    sample_col: str | None = None,
    expected_samples: Iterable | None = None,
    exact_samples: bool = True,
    non_null_cols: Iterable[str] = (),
    max_nan_frac: dict[str, float] | float | None = None,
    numeric_cols: Iterable[str] = (),
    disallow_constant: Iterable[str] = (),
    allow_inf: bool = False,
    bounds: dict[str, tuple[float | None, float | None]] | None = None,
    unique_cols: Iterable[str] | None = None,
) -> pd.DataFrame:
    """Validate structural and statistical invariants on ``df``; raise on any failure.

    Returns ``df`` unchanged so calls can be chained directly onto loaders.
    """
    label = name or "dataframe"
    violations: list[str] = []
    checks_run: list[str] = []

    req = list(required_cols)
    if req:
        checks_run.append("required_cols")
        missing = [c for c in req if c not in df.columns]
        if missing:
            violations.append(f"missing required column(s): {', '.join(missing)}")

    n_rows = int(len(df))
    if expected_n is not None:
        checks_run.append("expected_n")
        if n_rows != expected_n:
            violations.append(f"row count {n_rows} != expected_n {expected_n}")
    if min_rows is not None and n_rows < min_rows:
        checks_run.append("min_rows")
        violations.append(f"row count {n_rows} < min_rows {min_rows}")
    if max_rows is not None and n_rows > max_rows:
        checks_run.append("max_rows")
        violations.append(f"row count {n_rows} > max_rows {max_rows}")

    if sample_col is not None and expected_samples is not None:
        checks_run.append("expected_samples")
        if sample_col not in df.columns:
            violations.append(f"sample_col {sample_col!r} not found in columns")
        else:
            actual_set = set(df[sample_col].dropna().tolist())
            expected_set = set(expected_samples)
            extra = actual_set - expected_set
            missing_s = expected_set - actual_set
            if extra:
                violations.append(
                    f"unexpected/unlisted sample ID(s) in {sample_col!r}: {_fmt_sample_set(extra)}"
                )
            if exact_samples and missing_s:
                violations.append(
                    f"missing expected sample ID(s) in {sample_col!r}: {_fmt_sample_set(missing_s)}"
                )

    nn_cols = list(non_null_cols)
    if nn_cols:
        checks_run.append("non_null_cols")
        for col in nn_cols:
            if col not in df.columns:
                violations.append(f"non_null_cols entry {col!r} not found in columns")
                continue
            n_null = int(df[col].isna().sum())
            if n_null > 0:
                violations.append(f"column {col!r} has {n_null} null/NaN value(s)")

    if max_nan_frac is not None:
        checks_run.append("max_nan_frac")
        if isinstance(max_nan_frac, dict):
            limits = max_nan_frac
        else:
            limits = {c: float(max_nan_frac) for c in df.columns}
        for col, limit in limits.items():
            if col not in df.columns:
                violations.append(f"max_nan_frac entry {col!r} not found in columns")
                continue
            frac = float(df[col].isna().mean()) if n_rows > 0 else 0.0
            if frac > float(limit):
                violations.append(
                    f"column {col!r} NaN fraction {frac:.3f} > limit {float(limit):.3f}"
                )

    num_cols = list(numeric_cols)
    if num_cols:
        checks_run.append("numeric_cols")
        for col in num_cols:
            if col not in df.columns:
                violations.append(f"numeric_cols entry {col!r} not found in columns")
                continue
            if not pd.api.types.is_numeric_dtype(df[col]):
                violations.append(f"column {col!r} is not numeric (dtype={df[col].dtype})")
                continue
            if not allow_inf:
                vals = df[col].to_numpy(dtype=float, na_value=np.nan)
                n_inf = int(np.isinf(vals).sum())
                if n_inf > 0:
                    violations.append(f"column {col!r} contains {n_inf} infinite value(s)")

    const_cols = list(disallow_constant)
    if const_cols:
        checks_run.append("disallow_constant")
        for col in const_cols:
            if col not in df.columns:
                violations.append(f"disallow_constant entry {col!r} not found in columns")
                continue
            if not pd.api.types.is_numeric_dtype(df[col]):
                continue
            non_null = df[col].dropna()
            if len(non_null) >= 2:
                if non_null.nunique() <= 1 or float(non_null.std(ddof=0)) == 0.0:
                    violations.append(
                        f"column {col!r} is constant across {len(non_null)} non-null rows (possible dummy fill)"
                    )

    if bounds:
        checks_run.append("bounds")
        for col, (lo, hi) in bounds.items():
            if col not in df.columns:
                violations.append(f"bounds entry {col!r} not found in columns")
                continue
            if not pd.api.types.is_numeric_dtype(df[col]):
                violations.append(f"bounds column {col!r} is not numeric (dtype={df[col].dtype})")
                continue
            arr = df[col].to_numpy(dtype=float, na_value=np.nan)
            finite = arr[np.isfinite(arr)]
            if finite.size == 0:
                continue
            if lo is not None and float(finite.min()) < float(lo):
                violations.append(f"column {col!r} min {float(finite.min()):.6g} < lower bound {float(lo):.6g}")
            if hi is not None and float(finite.max()) > float(hi):
                violations.append(f"column {col!r} max {float(finite.max()):.6g} > upper bound {float(hi):.6g}")

    if unique_cols is not None:
        ucols = list(unique_cols)
        checks_run.append("unique_cols")
        missing_u = [c for c in ucols if c not in df.columns]
        if missing_u:
            violations.append(f"unique_cols missing column(s): {', '.join(missing_u)}")
        elif ucols:
            n_dup = int(df.duplicated(subset=ucols).sum())
            if n_dup > 0:
                violations.append(f"{n_dup} duplicate row(s) on key column(s) {ucols}")

    if violations:
        details = "\n".join(f"  - {v}" for v in violations)
        raise DataContractError(f"Data contract failed for {label!r}:\n{details}")

    PENDING.append({
        "name": label,
        "rows": n_rows,
        "cols": int(len(df.columns)),
        "checks": checks_run,
    })
    return df


def check_against_raw(
    df: pd.DataFrame,
    raw_df: pd.DataFrame,
    *,
    name: str = "",
    sample_col: str | None = None,
    exact_samples: bool = True,
    max_row_loss_frac: float | None = None,
    value_cols: Iterable[str] = (),
    flag_nan_disappeared: bool = True,
) -> pd.DataFrame:
    """Verify a derived DataFrame preserves integrity relative to its raw source."""
    label = name or "derived_dataframe"
    violations: list[str] = []
    checks_run: list[str] = []

    raw_n = int(len(raw_df))
    cur_n = int(len(df))
    if cur_n > raw_n:
        checks_run.append("row_count_not_expanded")
        violations.append(f"derived row count {cur_n} exceeds raw row count {raw_n}")
    if max_row_loss_frac is not None:
        checks_run.append("max_row_loss_frac")
        loss = (raw_n - cur_n) / max(raw_n, 1)
        if loss > float(max_row_loss_frac):
            violations.append(
                f"row loss fraction {loss:.3f} ({raw_n} -> {cur_n}) > limit {float(max_row_loss_frac):.3f}"
            )

    if sample_col is not None:
        checks_run.append("sample_id_match")
        if sample_col not in raw_df.columns:
            violations.append(f"sample_col {sample_col!r} missing from raw_df")
        elif sample_col not in df.columns:
            violations.append(f"sample_col {sample_col!r} missing from derived df")
        else:
            raw_set = set(raw_df[sample_col].dropna().tolist())
            cur_set = set(df[sample_col].dropna().tolist())
            extra = cur_set - raw_set
            missing_s = raw_set - cur_set
            if extra:
                violations.append(
                    f"fabricated/unknown sample ID(s) not in raw_df: {_fmt_sample_set(extra)}"
                )
            if exact_samples and missing_s:
                violations.append(
                    f"dropped sample ID(s) relative to raw_df: {_fmt_sample_set(missing_s)}"
                )

    vcols = list(value_cols)
    if flag_nan_disappeared and vcols:
        checks_run.append("flag_nan_disappeared")
        for col in vcols:
            if col not in raw_df.columns or col not in df.columns:
                continue
            raw_nans = int(raw_df[col].isna().sum())
            cur_nans = int(df[col].isna().sum())
            if raw_nans > 0 and cur_n == raw_n and cur_nans == 0:
                violations.append(
                    f"column {col!r} had {raw_nans} NaN(s) in raw_df but 0 NaNs with identical row count "
                    f"({cur_n}); possible silent imputation"
                )

    if violations:
        details = "\n".join(f"  - {v}" for v in violations)
        raise DataContractError(f"Raw-consistency check failed for {label!r}:\n{details}")

    PENDING.append({
        "name": label,
        "kind": "against_raw",
        "rows": cur_n,
        "raw_rows": raw_n,
        "checks": checks_run,
    })
    return df


@dataclass(frozen=True)
class DataContract:
    """Declarative reusable contract wrapping :func:`check_dataframe`."""

    name: str = ""
    required_cols: tuple[str, ...] = ()
    expected_n: int | None = None
    min_rows: int = 1
    max_rows: int | None = None
    sample_col: str | None = None
    expected_samples: tuple = ()
    exact_samples: bool = True
    non_null_cols: tuple[str, ...] = ()
    max_nan_frac: dict[str, float] | float | None = None
    numeric_cols: tuple[str, ...] = ()
    disallow_constant: tuple[str, ...] = ()
    allow_inf: bool = False
    bounds: dict[str, tuple[float | None, float | None]] = field(default_factory=dict)
    unique_cols: tuple[str, ...] | None = None

    def validate(self, df: pd.DataFrame) -> pd.DataFrame:
        """Validate ``df`` against this contract and return ``df`` unchanged."""
        return check_dataframe(
            df,
            name=self.name,
            required_cols=self.required_cols,
            expected_n=self.expected_n,
            min_rows=self.min_rows,
            max_rows=self.max_rows,
            sample_col=self.sample_col,
            expected_samples=self.expected_samples if self.expected_samples else None,
            exact_samples=self.exact_samples,
            non_null_cols=self.non_null_cols,
            max_nan_frac=self.max_nan_frac,
            numeric_cols=self.numeric_cols,
            disallow_constant=self.disallow_constant,
            allow_inf=self.allow_inf,
            bounds=self.bounds if self.bounds else None,
            unique_cols=self.unique_cols,
        )

"""Tests for figrism.data_guard (runtime data-contract validator + provenance capture)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from figrism import data_guard
from figrism.data_guard import DataContract, DataContractError, check_against_raw, check_dataframe


def setup_function() -> None:
    data_guard.PENDING.clear()


def test_check_dataframe_passes_and_records() -> None:
    df = pd.DataFrame({
        "sample_id": ["WT_1", "WT_2", "KO_1", "KO_2"],
        "value": [1.0, 2.0, 4.5, 5.2],
    })
    out = check_dataframe(
        df,
        name="cohort",
        required_cols=["sample_id", "value"],
        expected_n=4,
        sample_col="sample_id",
        expected_samples=["WT_1", "WT_2", "KO_1", "KO_2"],
        non_null_cols=["sample_id", "value"],
        max_nan_frac=0.0,
        numeric_cols=["value"],
        disallow_constant=["value"],
        bounds={"value": (0.0, 10.0)},
        unique_cols=["sample_id"],
    )
    assert out is df
    assert len(data_guard.PENDING) == 1
    assert data_guard.PENDING[0]["name"] == "cohort"


def test_check_dataframe_catches_all_violations() -> None:
    df = pd.DataFrame({
        "sample_id": ["WT_1", "WT_1", "FAKE_1"],
        "value": [5.0, 5.0, 5.0],
        "score": [1.0, np.nan, np.inf],
    })
    with pytest.raises(DataContractError) as exc:
        check_dataframe(
            df,
            name="bad",
            required_cols=["sample_id", "missing_col"],
            expected_n=4,
            sample_col="sample_id",
            expected_samples=["WT_1", "KO_1"],
            non_null_cols=["score"],
            max_nan_frac={"score": 0.1},
            numeric_cols=["score"],
            disallow_constant=["value"],
            bounds={"value": (0.0, 2.0)},
            unique_cols=["sample_id"],
        )
    msg = str(exc.value)
    for token in (
        "missing_col",
        "expected_n",
        "FAKE_1",
        "KO_1",
        "null/NaN",
        "NaN fraction",
        "infinite",
        "constant",
        "upper bound",
        "duplicate",
    ):
        assert token in msg, f"Expected {token!r} in:\n{msg}"


def test_declarative_data_contract() -> None:
    contract = DataContract(
        name="expr",
        required_cols=("sample", "expr"),
        expected_n=3,
        numeric_cols=("expr",),
        disallow_constant=("expr",),
    )
    df = pd.DataFrame({"sample": ["a", "b", "c"], "expr": [1.0, 2.0, 3.0]})
    assert contract.validate(df) is df
    with pytest.raises(DataContractError):
        contract.validate(pd.DataFrame({"sample": ["a", "b", "c"], "expr": [1.0, 1.0, 1.0]}))


def test_check_against_raw_detects_fabrication_and_silent_imputation() -> None:
    raw = pd.DataFrame({
        "sample_id": ["S1", "S2", "S3"],
        "val": [1.0, np.nan, 3.0],
    })
    # Valid exact copy passes.
    assert check_against_raw(raw.copy(), raw, name="ok", sample_col="sample_id", value_cols=["val"]) is not None

    # Fabricated sample ID fails.
    fab = pd.DataFrame({"sample_id": ["S1", "S2", "S_FAKE"], "val": [1.0, np.nan, 3.0]})
    with pytest.raises(DataContractError, match="S_FAKE"):
        check_against_raw(fab, raw, name="fab", sample_col="sample_id")

    # Silent NaN -> 0% imputation with identical row count fails.
    imputed = pd.DataFrame({"sample_id": ["S1", "S2", "S3"], "val": [1.0, 2.0, 3.0]})
    with pytest.raises(DataContractError, match="silent imputation"):
        check_against_raw(imputed, raw, name="imp", sample_col="sample_id", value_cols=["val"])

    # Row loss beyond limit fails.
    dropped = raw.iloc[:1].copy()
    with pytest.raises(DataContractError, match="row loss fraction"):
        check_against_raw(dropped, raw, name="drop", sample_col="sample_id", exact_samples=False, max_row_loss_frac=0.5)


def test_provenance_records_data_checks(tmp_path: Path) -> None:
    (tmp_path / ".figrism").write_text("", encoding="utf-8")
    (tmp_path / "configs").mkdir()
    (tmp_path / "raw_data").mkdir()
    (tmp_path / "raw_data" / "data.csv").write_text("sample_id,value\nA,1\nB,2\nC,5\n", encoding="utf-8")
    script_dir = tmp_path / "analysis"
    script_dir.mkdir()
    script = script_dir / "demo_analysis.py"
    script.write_text(
        """
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from pathlib import Path
from figrism import data_guard

df = pd.read_csv(Path("raw_data/data.csv"))
data_guard.check_dataframe(df, name="demo_input", required_cols=["sample_id", "value"], expected_n=3, disallow_constant=["value"])
fig, ax = plt.subplots()
ax.plot(df["sample_id"], df["value"])
out = Path("outputs/figures")
out.mkdir(parents=True, exist_ok=True)
fig.savefig(out / "figure1_demo.png")
plt.close(fig)
""".lstrip(),
        encoding="utf-8",
    )
    env = os.environ.copy()
    lib_bin = Path(sys.executable).resolve().parent / "Library" / "bin"
    if lib_bin.is_dir():
        env["PATH"] = str(lib_bin) + os.pathsep + env.get("PATH", "")
    proc = subprocess.run(
        [sys.executable, "-m", "figrism.provenance", str(script)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert proc.returncode == 0, proc.stderr
    rec = json.loads((tmp_path / "outputs" / "figures" / "figure1_demo.provenance.json").read_text(encoding="utf-8"))
    assert rec["data_checks"] == [
        {
            "name": "demo_input",
            "rows": 3,
            "cols": 2,
            "checks": ["required_cols", "expected_n", "disallow_constant"],
        }
    ]

"""Tests for figrism.integrity (static AST guards, pre-exec gate, distortion, perturbation, hook)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest

from figrism.cli import EXIT_FAILED, EXIT_OK, main
from figrism.integrity import (
    HOOK_MARKER,
    IntegrityError,
    audit_figure_distortion,
    check_provenance_inputs,
    check_raw_data_unmodified,
    check_renderer_purity,
    check_script_pre_exec,
    find_stale_policy_entries,
    install_pre_commit_hook,
    load_policy,
    scan_file,
    verify_perturbation,
)


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.lstrip("\n"), encoding="utf-8")
    return path


# ------------------------------------------------------------------ RNG rule ---
def test_rng_rule_detects_and_allows_inline(tmp_path: Path) -> None:
    bad = _write(
        tmp_path / "bad_rng.py",
        """
import random
import numpy as np
from faker import Faker
rng = np.random.default_rng(0)
x = rng.standard_normal(5)
y = np.random.normal(0, 1, 5)
z = stats.norm.rvs(size=5)
""",
    )
    findings = [f for f in scan_file(bad) if f.rule == "rng_call"]
    assert len(findings) >= 5
    assert all(f.level == "error" for f in findings)

    ok = _write(
        tmp_path / "ok_rng.py",
        """
import numpy as np
rng = np.random.default_rng(0)  # figrism: allow-random umap seed
x = rng.uniform(-0.1, 0.1, 5)  # allow-random x-axis dot jitter
""",
    )
    assert [f for f in scan_file(ok) if f.rule == "rng_call"] == []


# ------------------------------------------------------- hardcoded data rule ---
def test_hardcoded_data_rule_and_get_default_exclusion(tmp_path: Path) -> None:
    bad = _write(
        tmp_path / "bad_lit.py",
        """
import pandas as pd
import numpy as np
df1 = pd.DataFrame({"x": [1, 2, 3], "y": [4.0, 5.0, 6.0]})
df2 = pd.DataFrame([[1, 2], [3, 4], [5, 6]])
vec = np.array([1.1, 2.2, 3.3, 4.4, 5.5, 6.6, 7.7, 8.8])
""",
    )
    hits = [f for f in scan_file(bad) if f.rule == "hardcoded_data"]
    assert len(hits) == 3
    assert all(f.level == "error" for f in hits)

    ok = _write(
        tmp_path / "ok_lit.py",
        """
import pandas as pd
acfg = {}
hr = [float(x) for x in acfg.get("height_ratios", [1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.8, 0.85])]
df = pd.DataFrame({"x": [1, 2, 3], "y": [4, 5, 6]})  # figrism: allow-literal-data layout table
""",
    )
    assert [f for f in scan_file(ok) if f.rule == "hardcoded_data"] == []


# ------------------------------------------------------ silent fallback rule ---
def test_silent_fallback_error_warn_and_reraise(tmp_path: Path) -> None:
    swallow = _write(
        tmp_path / "swallow.py",
        """
try:
    x = 1 / 0
except:
    pass
""",
    )
    hits = [f for f in scan_file(swallow) if f.rule == "silent_fallback"]
    assert len(hits) == 1 and hits[0].level == "error"

    ret_dummy = _write(
        tmp_path / "ret_dummy.py",
        """
def load():
    try:
        return 1
    except Exception:
        return []
""",
    )
    hits = [f for f in scan_file(ret_dummy) if f.rule == "silent_fallback"]
    assert len(hits) == 1 and hits[0].level == "error"

    log_only = _write(
        tmp_path / "log_only.py",
        """
try:
    x = 1
except Exception as exc:
    print(f"warn: {exc}")
""",
    )
    hits = [f for f in scan_file(log_only) if f.rule == "silent_fallback"]
    assert len(hits) == 1 and hits[0].level == "warn"

    reraise = _write(
        tmp_path / "reraise.py",
        """
try:
    x = 1
except Exception as exc:
    print(exc)
    raise
""",
    )
    assert [f for f in scan_file(reraise) if f.rule == "silent_fallback"] == []

    suppressed = _write(
        tmp_path / "suppressed.py",
        """
try:
    x = 1
except Exception:  # figrism: allow-fallback optional step
    pass
""",
    )
    assert [f for f in scan_file(suppressed) if f.rule == "silent_fallback"] == []


# ---------------------------------------------------------- policy & stale ---
def test_policy_allowed_legacy_and_stale(tmp_path: Path) -> None:
    _write(tmp_path / "analysis" / "demo.py", "import random\n")
    _write(tmp_path / "scripts" / "old.py", "import random\n")
    _write(tmp_path / "scripts" / "clean.py", "x = 1\n")
    _write(
        tmp_path / ".figrism-integrity.yaml",
        """
allowed:
  analysis/demo.py:
    rules: [rng_call]
    reason: "demo"
  scripts/clean.py:
    rules: [rng_call]
    reason: "stale entry"
legacy_violations:
  scripts/old.py:
    rules: [rng_call]
    reason: "tracked legacy"
""",
    )
    policy = load_policy(tmp_path)
    assert scan_file(tmp_path / "analysis" / "demo.py", root=tmp_path, policy=policy) == []
    old_hits = scan_file(tmp_path / "scripts" / "old.py", root=tmp_path, policy=policy)
    assert len(old_hits) == 1 and old_hits[0].level == "legacy"

    stale = find_stale_policy_entries(tmp_path, policy=policy)
    assert len(stale) == 1 and "scripts/clean.py" in stale[0]


# ----------------------------------------------------- pre-execution gate ---
def test_provenance_blocks_script_before_executing_a_single_line(tmp_path: Path) -> None:
    (tmp_path / ".figrism").write_text("", encoding="utf-8")
    (tmp_path / "configs").mkdir()
    sentinel = tmp_path / "should_not_exist.txt"
    bad_script = _write(
        tmp_path / "analysis" / "bad_analysis.py",
        f"""
from pathlib import Path
import random
Path({str(sentinel)!r}).write_text("executed!", encoding="utf-8")
""",
    )
    with pytest.raises(IntegrityError, match="rng_call"):
        check_script_pre_exec(bad_script, tmp_path)

    proc = subprocess.run(
        [sys.executable, "-m", "figrism.provenance", str(bad_script)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert proc.returncode == 1
    assert "BLOCKED" in proc.stderr
    assert not sentinel.exists()


def test_cli_integrity_check_strict_and_json(tmp_path: Path, capsys) -> None:
    (tmp_path / ".figrism").write_text("", encoding="utf-8")
    (tmp_path / "configs").mkdir()
    _write(
        tmp_path / "analysis" / "warn_only.py",
        """
try:
    a = 1
except Exception as exc:
    print(exc)
""",
    )
    assert main(["--root", str(tmp_path), "integrity", "check", "--json"]) == EXIT_OK
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True and payload["warnings"] == 1 and payload["errors"] == 0

    assert main(["--root", str(tmp_path), "integrity", "check", "--strict", "--json"]) == EXIT_FAILED
    payload2 = json.loads(capsys.readouterr().out)
    assert payload2["ok"] is False


# ---------------------------------------- provenance, raw_data, purity ---
def test_provenance_inputs_and_renderer_purity(tmp_path: Path) -> None:
    good_prov = _write(
        tmp_path / "outputs" / "study" / "figures" / "figure_01_a" / "figure_01.provenance.json",
        json.dumps({"inputs": [{"path": "raw_data/b/inputs/data.csv"}]}),
    )
    bad_prov = _write(
        tmp_path / "outputs" / "study" / "figures" / "figure_02_b" / "figure_02.provenance.json",
        json.dumps({"inputs": [{"path": "configs/c.yaml"}]}),
    )
    assert good_prov.exists() and bad_prov.exists()
    hits = check_provenance_inputs(tmp_path)
    assert len(hits) == 1 and "figure_02_b" in hits[0].path

    pure = _write(tmp_path / "renderers" / "pure.py", "import matplotlib.pyplot as plt\n")
    impure = _write(tmp_path / "renderers" / "impure.py", "from scipy import stats\n")
    purity_hits = check_renderer_purity([pure, impure], root=tmp_path)
    assert len(purity_hits) == 1 and purity_hits[0].path == "renderers/impure.py"

    assert check_raw_data_unmodified(tmp_path) == []


# ------------------------------------------------------ distortion checks ---
def test_audit_figure_distortion_checks() -> None:
    fig, ax = plt.subplots()
    ax.bar(["A", "B"], [95, 100])
    ax.set_ylim(90, 105)
    assert len([f for f in audit_figure_distortion(fig) if f.check == "bar_truncated_baseline"]) == 1
    plt.close(fig)

    fig2, ax2 = plt.subplots()
    ax2.plot([0, 1, 2, 3], [1, 2, 20, 3])
    ax2.set_xlim(-0.5, 3.5)
    ax2.set_ylim(0, 10)
    clip_hits = [f for f in audit_figure_distortion(fig2) if f.check == "data_clipped_by_axis"]
    plt.close(fig2)
    assert len(clip_hits) == 1 and clip_hits[0].count == 1 and clip_hits[0].total == 4

    # Genomic x-window zoom should not trigger false positives.
    fig3, ax3 = plt.subplots()
    xs = np.linspace(0, 100, 101)
    ys = np.where((xs >= 40) & (xs <= 60), 1.0, 999.0)
    ax3.plot(xs, ys)
    ax3.set_xlim(40, 60)
    ax3.set_ylim(0, 2)
    assert [f for f in audit_figure_distortion(fig3) if f.check == "data_clipped_by_axis"] == []
    plt.close(fig3)

    # Dual axis detection.
    fig4, ax4 = plt.subplots()
    ax4.plot([0, 1], [1, 2])
    ax4b = ax4.twinx()
    ax4b.plot([0, 1], [100, 200])
    assert len([f for f in audit_figure_distortion(fig4) if f.check == "dual_axis_detected"]) == 1
    plt.close(fig4)


# ----------------------------------------------------- perturbation check ---
def test_verify_perturbation_positive_and_negative(tmp_path: Path) -> None:
    def _make_proj(name: str, body: str) -> tuple[Path, Path]:
        proj = tmp_path / name
        proj.mkdir(parents=True, exist_ok=True)
        (proj / ".figrism").write_text("", encoding="utf-8")
        _write(proj / "raw_data" / "demo" / "inputs" / "data.csv", "x,y\n1,10\n2,20\n")
        script = _write(proj / "analysis" / "run.py", body)
        cfg = _write(
            proj / "configs" / "config_demo.yaml",
            f"""
project:
  name: "{name}"
  figure_count: 1
  analysis_script: "{script.as_posix()}"
paths:
  raw_root: "{(proj / 'raw_data').as_posix()}"
  output_root: "{(proj / 'outputs').as_posix()}"
""",
        )
        return proj, cfg

    pos_proj, pos_cfg = _make_proj(
        "pos",
        """
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from figrism import claims, get_config, source_data

cfg = get_config()
df = pd.read_csv(cfg.raw_root / "demo" / "inputs" / "data.csv")
claims.record("max_y", float(df["y"].max()), source="demo")
source_data.add(df, panel="a", name="pts", title="points")
fig, ax = plt.subplots()
ax.plot(df["x"], df["y"])
cfg.figures_root.mkdir(parents=True, exist_ok=True)
fig.savefig(cfg.figures_root / "figure1_pos.png")
plt.close(fig)
""",
    )
    res_pos = verify_perturbation(
        pos_cfg,
        "demo/inputs/data.csv",
        "y",
        lambda s: pd.to_numeric(s, errors="coerce") * 2.5,
        tmp_path / "pos_tmp",
        project_cwd=pos_proj,
    )
    assert res_pos.sensitive is True
    assert any(k.endswith(":max_y") for k in res_pos.changed_claims)
    assert any("panel_a_pts.csv" in p for p in res_pos.changed_source_files)

    neg_proj, neg_cfg = _make_proj(
        "neg",
        """
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from figrism import claims, get_config, source_data

cfg = get_config()
_ = pd.read_csv(cfg.raw_root / "demo" / "inputs" / "data.csv")
df = pd.DataFrame({"x": [1, 2], "y": [42, 84]})  # figrism: allow-literal-data negative control
claims.record("max_y", 84, source="hardcoded")
source_data.add(df, panel="a", name="pts", title="hardcoded")
fig, ax = plt.subplots()
ax.plot(df["x"], df["y"])
cfg.figures_root.mkdir(parents=True, exist_ok=True)
fig.savefig(cfg.figures_root / "figure1_neg.png")
plt.close(fig)
""",
    )
    res_neg = verify_perturbation(
        neg_cfg,
        "demo/inputs/data.csv",
        "y",
        lambda s: pd.to_numeric(s, errors="coerce") * 10.0,
        tmp_path / "neg_tmp",
        project_cwd=neg_proj,
    )
    assert res_neg.sensitive is False


# -------------------------------------------------------- pre-commit hook ---
def test_install_pre_commit_hook(tmp_path: Path) -> None:
    (tmp_path / ".git" / "hooks").mkdir(parents=True)
    hook = install_pre_commit_hook(tmp_path)
    assert hook.is_file()
    raw = hook.read_bytes()
    assert b"\r\n" not in raw
    text = raw.decode("utf-8")
    assert HOOK_MARKER in text
    assert "integrity check --staged --raw-unmodified" in text

    # Idempotent overwrite when marker is present.
    assert install_pre_commit_hook(tmp_path) == hook

    # Refuses to overwrite foreign hook unless force=True.
    hook.write_text("#!/bin/sh\necho custom\n", encoding="utf-8")
    with pytest.raises(FileExistsError):
        install_pre_commit_hook(tmp_path)
    install_pre_commit_hook(tmp_path, force=True)
    assert HOOK_MARKER in hook.read_text(encoding="utf-8")


# ---------------------------------------------- review-hardening regressions ---
def test_verify_perturbation_rewrites_plots_bundle_paths(tmp_path: Path) -> None:
    proj = tmp_path / "p1"
    proj.mkdir()
    (proj / ".figrism").write_text("", encoding="utf-8")
    _write(proj / "raw_data" / "study" / "b1" / "inputs" / "data.csv", "x,y\n1,10\n2,20\n")
    script = _write(
        proj / "analysis" / "run.py",
        """
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from figrism import claims, get_config, source_data

cfg = get_config()
bundle_rel = cfg.settings["plots"]["main"]["bundle"]
df = pd.read_csv(bundle_rel + "/inputs/data.csv")
claims.record("max_y", float(df["y"].max()), source="plots.main.bundle")
source_data.add(df, panel="a", name="pts", title="bundle points")
fig, ax = plt.subplots()
ax.plot(df["x"], df["y"])
cfg.figures_root.mkdir(parents=True, exist_ok=True)
fig.savefig(cfg.figures_root / "figure1_p1.png")
plt.close(fig)
""",
    )
    cfg = _write(
        proj / "configs" / "config_p1.yaml",
        f"""
project:
  name: "p1"
  figure_count: 1
  analysis_script: "{script.as_posix()}"
paths:
  raw_root: "raw_data"
  output_root: "outputs"
plots:
  main:
    bundle: "raw_data/study/b1"
""",
    )
    res = verify_perturbation(
        cfg,
        "study/b1/inputs/data.csv",
        "y",
        lambda s: pd.to_numeric(s, errors="coerce") * 3.0,
        tmp_path / "p1_tmp",
        project_cwd=proj,
    )
    assert res.sensitive is True
    max_keys = [k for k in res.changed_claims if k.endswith(":max_y")]
    assert len(max_keys) == 1
    assert res.changed_claims[max_keys[0]] == (20.0, 60.0)
    assert any("panel_a_pts.csv" in p for p in res.changed_source_files)


def test_skip_integrity_env_recorded_and_fails_verify(tmp_path: Path) -> None:
    from figrism import FigureSpec, ProjectConfig, publish, verify_atlas

    (tmp_path / ".figrism").write_text("", encoding="utf-8")
    (tmp_path / "configs").mkdir()
    cfg_path = _write(
        tmp_path / "configs" / "config_skip.yaml",
        """
project:
  name: "skip"
  figure_count: 1
  analysis_script: "analysis/skip_analysis.py"
paths:
  raw_root: "raw_data"
  output_root: "outputs"
figures:
  formats: ["png"]
""",
    )
    script = _write(
        tmp_path / "analysis" / "skip_analysis.py",
        """
import random
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path
out = Path("outputs/skip/figures")
out.mkdir(parents=True, exist_ok=True)
fig, ax = plt.subplots()
ax.plot([0, 1], [0, random.random()])
fig.savefig(out / "figure1_skip.png")
plt.close(fig)
""",
    )
    env = os.environ.copy()
    lib_bin = Path(sys.executable).resolve().parent / "Library" / "bin"
    if lib_bin.is_dir():
        env["PATH"] = str(lib_bin) + os.pathsep + env.get("PATH", "")
    env["CONFIG_PATH"] = str(cfg_path)
    env["FIGRISM_SKIP_INTEGRITY"] = "1"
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
    prov_path = tmp_path / "outputs" / "skip" / "figures" / "figure1_skip.provenance.json"
    rec = json.loads(prov_path.read_text(encoding="utf-8"))
    assert rec["run"]["integrity_skipped"] is True

    config = ProjectConfig(cfg_path)
    spec = FigureSpec(
        number=1,
        slug="skip",
        title="Skip",
        source_stem="skip/figures/figure1_skip",
        primary_code="analysis/skip_analysis.py",
        panel_notes=["Panel a."],
    )
    publish(spec, config)
    rows = verify_atlas(config)
    int_rows = {r["id"]: r["status"] for r in rows if r["kind"] == "integrity"}
    assert int_rows["figure_01:integrity_skipped"] == "FAIL"
    assert int_rows["figure_01:no_raw_input"] == "WARN"

    # Allowlisting the schematic suppresses no_raw_input WARN, while integrity_skipped remains FAIL.
    _write(
        tmp_path / ".figrism-integrity.yaml",
        """
schematic_allowlist:
  outputs/skip/figures/figure_01_skip/figure_01.provenance.json: "schematic test"
""",
    )
    rows2 = verify_atlas(config)
    int_rows2 = {r["id"]: r["status"] for r in rows2 if r["kind"] == "integrity"}
    assert int_rows2 == {"figure_01:integrity_skipped": "FAIL"}


def test_check_provenance_inputs_uses_only_policy_allowlist(tmp_path: Path) -> None:
    _write(
        tmp_path / "outputs" / "meta" / "exploratory" / "demo" / "figures" / "figure_01_x" / "figure_01.provenance.json",
        json.dumps({"inputs": [{"path": "configs/c.yaml"}]}),
    )
    hits = check_provenance_inputs(tmp_path)
    assert len(hits) == 1 and "outputs/meta/exploratory/demo" in hits[0].path

    _write(
        tmp_path / ".figrism-integrity.yaml",
        """
schematic_allowlist:
  "outputs/meta/exploratory/demo/**": "explicit glob allowlist"
""",
    )
    assert check_provenance_inputs(tmp_path, policy=load_policy(tmp_path)) == []


def test_hardcoded_data_catches_stringio_and_nan_mixed_lists(tmp_path: Path) -> None:
    bad = _write(
        tmp_path / "bypass.py",
        """
import io
from io import StringIO
import numpy as np
import pandas as pd

df_io1 = pd.read_csv(io.StringIO("a,b\\n1,2\\n3,4\\n"))
buf = StringIO("a,b\\n5,6\\n7,8\\n")
df_io2 = pd.read_table(buf)
df_none = pd.DataFrame({"x": [1.2, 3.4, None, 5.6]})
df_nan = pd.DataFrame({"x": [1.2, np.nan, 3.4, 5.6]})
vec_nan = [1.0, 2.0, None, 4.0, 5.0, 6.0, np.nan, 8.0]
""",
    )
    hits = [f for f in scan_file(bad) if f.rule == "hardcoded_data"]
    assert len(hits) == 5, f"Expected 5 hardcoded_data hits, got {hits}"

    ok = _write(
        tmp_path / "null_only.py",
        """
empty_slots = [None, None, None, None, None, None, None, None]
""",
    )
    assert [f for f in scan_file(ok) if f.rule == "hardcoded_data"] == []


def test_rng_does_not_false_positive_on_scipy_special_or_math(tmp_path: Path) -> None:
    ok = _write(
        tmp_path / "math_calls.py",
        """
import math
import scipy.special
from scipy import special

a = scipy.special.gamma(2.5)
b = special.beta(1.0, 2.0)
c = math.gamma(5)
d = obj.choice("label")
""",
    )
    assert [f for f in scan_file(ok) if f.rule == "rng_call"] == []

    bad = _write(
        tmp_path / "real_rng.py",
        """
import numpy as np
my_gen = np.random.default_rng(0)
x = my_gen.normal(0, 1, 5)
y = my_gen.gamma(2.0, 1.0, 5)
z = np.random.beta(1.0, 2.0, 5)
""",
    )
    hits = [f for f in scan_file(bad) if f.rule == "rng_call"]
    assert any("call .normal()" in h.message for h in hits)
    assert any("call .gamma()" in h.message for h in hits)
    assert any("call .beta()" in h.message for h in hits)


def test_allow_rng_marker_and_readonly_perturbation(tmp_path: Path) -> None:
    import stat

    ok = _write(
        tmp_path / "allow_rng.py",
        """
import numpy as np
rng = np.random.default_rng(0)  # figrism: allow-rng demo colour scatter
x = rng.normal(0, 1, 5)  # allow-rng demo points
""",
    )
    assert [f for f in scan_file(ok) if f.rule == "rng_call"] == []

    proj = tmp_path / "ro_proj"
    proj.mkdir()
    (proj / ".figrism").write_text("", encoding="utf-8")
    raw_csv = _write(proj / "raw_data" / "demo" / "inputs" / "data.csv", "x,y\n1,5\n2,10\n")
    script = _write(
        proj / "analysis" / "run.py",
        """
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from figrism import claims, get_config, source_data

cfg = get_config()
df = pd.read_csv(cfg.raw_root / "demo" / "inputs" / "data.csv")
claims.record("max_y", float(df["y"].max()), source="ro demo")
source_data.add(df, panel="a", name="pts", title="ro pts")
fig, ax = plt.subplots()
ax.plot(df["x"], df["y"])
cfg.figures_root.mkdir(parents=True, exist_ok=True)
fig.savefig(cfg.figures_root / "figure1_ro.png")
plt.close(fig)
""",
    )
    cfg = _write(
        proj / "configs" / "config_ro.yaml",
        f"""
project:
  name: "ro"
  figure_count: 1
  analysis_script: "{script.as_posix()}"
paths:
  raw_root: "raw_data"
  output_root: "outputs"
""",
    )
    orig_mode = raw_csv.stat().st_mode
    os.chmod(raw_csv, orig_mode & ~stat.S_IWRITE)
    try:
        res = verify_perturbation(
            cfg,
            "demo/inputs/data.csv",
            "y",
            lambda s: pd.to_numeric(s, errors="coerce") * 2.0,
            tmp_path / "ro_tmp",
            project_cwd=proj,
        )
        assert res.sensitive is True
    finally:
        os.chmod(raw_csv, orig_mode | stat.S_IWRITE)

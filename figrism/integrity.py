"""Data-integrity guards for Figrism pipelines and project repositories.

Provides three layers of defense without adding external dependencies:

1. **Static AST guards** (pre-execution & pre-commit):
   - ``rng_call``        — blocks RNG / synthetic-data imports and calls
                           (``random``, ``np.random``, ``faker``, ``.rvs()``, etc.).
   - ``hardcoded_data``  — blocks literal data tables (``pd.DataFrame({...})`` with
                           numeric lists, record lists) and long numeric vectors (>= 8)
                           outside ``.get(...)`` / ``.setdefault(...)`` defaults.
   - ``silent_fallback`` — blocks bare ``except:`` / ``except Exception:`` handlers
                           that swallow errors or substitute fallback values without
                           re-raising; warns on logging-only broad handlers.
   - ``renderer_purity`` — blocks ``scipy``/``sklearn``/``statsmodels`` imports in
                           project renderer modules (mirrors ADR 0007).

2. **Provenance & raw-data guards**:
   - ``check_provenance_inputs``  — ensures published research figures read ``raw_data/``.
   - ``check_raw_data_unmodified``— ensures tracked files under ``raw_data/`` are clean.

3. **Dynamic checks**:
   - ``audit_figure_distortion`` / ``audit_script_distortion`` — detects truncated bar
     baselines, data clipped by axis limits, and overlapping dual axes (``twinx``/``twiny``).
   - ``verify_perturbation`` — sandbox perturbation check proving outputs respond to
     changes in ``raw_data/`` instead of hardcoded constants.

Project-level policy lives in ``.figrism-integrity.yaml`` at the repository root.
Inline suppressions (case-insensitive comments on the flagged line):
  - ``# figrism: allow-random``       (or ``# allow-random``)
  - ``# figrism: allow-literal-data`` (or ``# allow-literal-data``)
  - ``# figrism: allow-fallback``     (or ``# allow-fallback``)
"""
from __future__ import annotations

import ast
import fnmatch
import json
import os
import runpy
import shutil
import stat
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

import yaml

POLICY_FILENAME = ".figrism-integrity.yaml"
DEFAULT_SCAN_ROOTS = ("analysis", "scripts", "renderers")
HOOK_MARKER = "# figrism-integrity-hook"

UNAMBIGUOUS_RNG_ATTRS = frozenset({
    "default_rng",
    "RandomState",
    "randint",
    "randn",
    "rand",
    "standard_normal",
    "shuffle",
    "permutation",
    "rvs",
})
AMBIGUOUS_RNG_ATTRS = frozenset({
    "normal",
    "uniform",
    "choice",
    "binomial",
    "poisson",
    "exponential",
    "beta",
    "gamma",
})
RNG_ATTRS = UNAMBIGUOUS_RNG_ATTRS | AMBIGUOUS_RNG_ATTRS
TABULAR_READER_FUNCS = frozenset({"read_csv", "read_table", "read_fwf", "read_json"})
STRINGIO_NAMES = frozenset({"StringIO", "BytesIO"})

INLINE_ALLOW_MARKERS: dict[str, tuple[str, ...]] = {
    "rng_call": ("figrism: allow-random", "allow-random", "figrism: allow-rng", "allow-rng"),
    "hardcoded_data": ("figrism: allow-literal-data", "allow-literal-data"),
    "silent_fallback": ("figrism: allow-fallback", "allow-fallback"),
}

FALLBACK_NUMPY_FUNCS = frozenset({"zeros", "ones", "empty", "full", "array", "nan"})
ANALYSIS_ROOTS = ("scipy", "sklearn", "statsmodels")


@dataclass(frozen=True)
class IntegrityFinding:
    """A single static, provenance, or raw-data integrity finding."""

    rule: str
    level: str  # "error" | "warn" | "legacy"
    path: str
    line: int
    message: str


@dataclass(frozen=True)
class DistortionFinding:
    """A semantic data-distortion finding on a rendered Matplotlib figure."""

    check: str
    severity: str
    axes_title: str
    message: str
    count: int = 0
    total: int = 0


@dataclass(frozen=True)
class PerturbationResult:
    """Result of perturbing one column in a sandbox copy of raw_data."""

    changed_claims: dict[str, tuple[object, object]]
    changed_source_files: list[str]
    sensitive: bool


@dataclass
class IntegrityPolicy:
    """Repository policy loaded from ``.figrism-integrity.yaml``."""

    allowed: dict[str, tuple[frozenset[str] | None, str]] = field(default_factory=dict)
    legacy_violations: dict[str, tuple[frozenset[str] | None, str]] = field(default_factory=dict)
    schematic_allowlist: dict[str, str] = field(default_factory=dict)


class IntegrityError(RuntimeError):
    """Raised when pre-execution static integrity checks find blocking errors."""


# ------------------------------------------------------------------ policy ---
def _normalize_rel(path: str | Path) -> str:
    return str(path).replace("\\", "/").lstrip("./")


def _parse_policy_entries(raw: object) -> dict[str, tuple[frozenset[str] | None, str]]:
    out: dict[str, tuple[frozenset[str] | None, str]] = {}
    if not isinstance(raw, dict):
        return out
    for key, val in raw.items():
        norm = _normalize_rel(key)
        if isinstance(val, str):
            out[norm] = (None, val)
        elif isinstance(val, dict):
            rules_raw = val.get("rules", "all")
            reason = str(val.get("reason", ""))
            if rules_raw == "all" or rules_raw is None:
                out[norm] = (None, reason)
            elif isinstance(rules_raw, (list, tuple, set)):
                out[norm] = (frozenset(str(r) for r in rules_raw), reason)
            else:
                out[norm] = (frozenset({str(rules_raw)}), reason)
    return out


def _rule_matches(entry_rules: frozenset[str] | None, rule: str) -> bool:
    return entry_rules is None or rule in entry_rules


def load_policy(root: Path | None) -> IntegrityPolicy:
    """Load ``<root>/.figrism-integrity.yaml`` if present, else an empty policy."""
    if root is None:
        return IntegrityPolicy()
    path = Path(root) / POLICY_FILENAME
    if not path.is_file():
        return IntegrityPolicy()
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        return IntegrityPolicy()
    schematic_raw = data.get("schematic_allowlist") or {}
    schematic = (
        {_normalize_rel(k): str(v) for k, v in schematic_raw.items()}
        if isinstance(schematic_raw, dict)
        else {}
    )
    return IntegrityPolicy(
        allowed=_parse_policy_entries(data.get("allowed")),
        legacy_violations=_parse_policy_entries(data.get("legacy_violations")),
        schematic_allowlist=schematic,
    )


def _display_rel(path: Path, root: Path | None) -> str:
    if root is not None:
        try:
            return path.resolve().relative_to(Path(root).resolve()).as_posix()
        except ValueError:
            pass
    return path.as_posix()


def _line_suppressed(lines: list[str], lineno: int, rule: str) -> bool:
    markers = INLINE_ALLOW_MARKERS.get(rule, ())
    if not markers or not (1 <= lineno <= len(lines)):
        return False
    line = lines[lineno - 1].lower()
    return any(m in line for m in markers)


# ----------------------------------------------------------- AST rule helpers ---
def _is_np_random_chain(node: ast.AST) -> bool:
    if isinstance(node, ast.Attribute) and node.attr == "random":
        if isinstance(node.value, ast.Name) and node.value.id in ("np", "numpy"):
            return True
    return False


def _is_numeric_literal(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant):
        return isinstance(node.value, (int, float)) and not isinstance(node.value, bool)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        return isinstance(node.operand, ast.Constant) and (
            isinstance(node.operand.value, (int, float)) and not isinstance(node.operand.value, bool)
        )
    return False


def _is_dataframe_call(node: ast.Call) -> bool:
    fn = node.func
    if isinstance(fn, ast.Attribute) and fn.attr == "DataFrame":
        return True
    if isinstance(fn, ast.Name) and fn.id == "DataFrame":
        return True
    return False


def _matches_allowlist(rel: str, patterns: Iterable[str]) -> bool:
    norm = _normalize_rel(rel)
    return any(fnmatch.fnmatch(norm, _normalize_rel(pat)) for pat in patterns)


def _is_null_literal(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant) and node.value is None:
        return True
    if isinstance(node, ast.Attribute) and node.attr == "nan":
        return True
    if isinstance(node, ast.Call):
        fn = node.func
        if isinstance(fn, ast.Name) and fn.id == "float" and len(node.args) == 1:
            a0 = node.args[0]
            if isinstance(a0, ast.Constant) and isinstance(a0.value, str):
                return a0.value.strip().lower() in ("nan", "+nan", "-nan", "inf", "+inf", "-inf")
    return False


def _is_numeric_or_null(node: ast.AST) -> bool:
    return _is_numeric_literal(node) or _is_null_literal(node)


def _is_stringio_call(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    fn = node.func
    if isinstance(fn, ast.Name) and fn.id in STRINGIO_NAMES:
        return True
    if isinstance(fn, ast.Attribute) and fn.attr in STRINGIO_NAMES:
        return True
    return False


def _is_rng_constructor_or_mod(node: ast.AST, random_aliases: set[str]) -> bool:
    if _is_np_random_chain(node):
        return True
    if isinstance(node, ast.Name) and node.id in random_aliases:
        return True
    if isinstance(node, ast.Call):
        fn = node.func
        if isinstance(fn, ast.Name) and fn.id in ("default_rng", "RandomState", "Faker"):
            return True
        if isinstance(fn, ast.Attribute) and fn.attr in ("default_rng", "RandomState", "Faker"):
            return True
    return False


def _collect_rng_context(tree: ast.AST) -> tuple[set[str], set[str]]:
    random_aliases: set[str] = {"random"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "random" or alias.name.startswith("numpy.random"):
                    random_aliases.add(alias.asname or alias.name.split(".")[-1])
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod == "numpy":
                for alias in node.names:
                    if alias.name == "random":
                        random_aliases.add(alias.asname or alias.name)
    rng_vars: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and _is_rng_constructor_or_mod(node.value, random_aliases):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    rng_vars.add(target.id)
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            if _is_rng_constructor_or_mod(node.value, random_aliases) and isinstance(node.target, ast.Name):
                rng_vars.add(node.target.id)
    return random_aliases, rng_vars


def _is_rng_receiver(node: ast.AST, random_aliases: set[str], rng_vars: set[str]) -> bool:
    if _is_np_random_chain(node):
        return True
    if isinstance(node, ast.Name):
        if node.id in random_aliases or node.id in rng_vars:
            return True
        low = node.id.lower()
        return any(tok in low for tok in ("rng", "rand", "prng"))
    if isinstance(node, ast.Call):
        fn = node.func
        if isinstance(fn, ast.Name) and fn.id in ("default_rng", "RandomState"):
            return True
        if isinstance(fn, ast.Attribute) and fn.attr in ("default_rng", "RandomState"):
            return True
    return False


def _is_rng_call(node: ast.AST, random_aliases: set[str] | None = None, rng_vars: set[str] | None = None) -> bool:
    if not isinstance(node, ast.Call):
        return False
    fn = node.func
    aliases = random_aliases if random_aliases is not None else {"random"}
    rvars = rng_vars if rng_vars is not None else set()
    if isinstance(fn, ast.Attribute):
        if fn.attr in UNAMBIGUOUS_RNG_ATTRS:
            return True
        if fn.attr in AMBIGUOUS_RNG_ATTRS:
            return _is_rng_receiver(fn.value, aliases, rvars)
        if fn.attr == "random" and _is_np_random_chain(fn.value):
            return True
    elif isinstance(fn, ast.Name) and fn.id in ("default_rng", "RandomState"):
        return True
    return False


def _is_get_default_arg(node: ast.AST, parent_map: dict[int, ast.AST]) -> bool:
    """True if ``node`` is the fallback default argument of a ``.get()`` or ``.setdefault()`` call."""
    parent = parent_map.get(id(node))
    if isinstance(parent, ast.Call) and isinstance(parent.func, ast.Attribute):
        if parent.func.attr in ("get", "setdefault"):
            if len(parent.args) >= 2 and parent.args[1] is node:
                return True
            for kw in parent.keywords:
                if kw.arg == "default" and kw.value is node:
                    return True
    return False


def _scan_rng(tree: ast.AST, lines: list[str], rel: str) -> list[IntegrityFinding]:
    random_aliases, rng_vars = _collect_rng_context(tree)
    found: set[tuple[int, str]] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "random" or alias.name.startswith("numpy.random") or alias.name == "faker":
                    found.add((node.lineno, f"import {alias.name}"))
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if (
                mod == "random"
                or mod.startswith("numpy.random")
                or mod == "faker"
                or (mod == "numpy" and any(a.name == "random" for a in node.names))
            ):
                names = ", ".join(a.name for a in node.names)
                found.add((node.lineno, f"from {mod} import {names}"))
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Attribute):
                if func.attr in UNAMBIGUOUS_RNG_ATTRS:
                    found.add((node.lineno, f"call .{func.attr}()"))
                elif func.attr in AMBIGUOUS_RNG_ATTRS and _is_rng_receiver(func.value, random_aliases, rng_vars):
                    found.add((node.lineno, f"call .{func.attr}()"))
                elif func.attr == "seed" and _is_np_random_chain(func.value):
                    found.add((node.lineno, "call np.random.seed()"))
                elif func.attr == "seed" and isinstance(func.value, ast.Name) and func.value.id in random_aliases:
                    found.add((node.lineno, "call random.seed()"))
                elif func.attr == "random" and _is_np_random_chain(func.value):
                    found.add((node.lineno, "call np.random.random()"))
            elif isinstance(func, ast.Name) and func.id in ("default_rng", "RandomState"):
                found.add((node.lineno, f"call {func.id}()"))
        elif isinstance(node, ast.Attribute) and _is_np_random_chain(node):
            found.add((node.lineno, "access np.random"))

    out: list[IntegrityFinding] = []
    for lineno, desc in sorted(found):
        if _line_suppressed(lines, lineno, "rng_call"):
            continue
        out.append(IntegrityFinding("rng_call", "error", rel, lineno, f"RNG/synthetic-data pattern: {desc}"))
    return out


def _contains_numeric_literal(node: ast.AST) -> bool:
    if isinstance(node, ast.Dict):
        return any(v is not None and _is_numeric_literal(v) for v in node.values)
    if isinstance(node, (ast.List, ast.Tuple)):
        return any(_is_numeric_literal(e) for e in node.elts)
    return False


def _scan_hardcoded_data(tree: ast.AST, lines: list[str], rel: str) -> list[IntegrityFinding]:
    parent_map: dict[int, ast.AST] = {}
    stringio_vars: set[str] = set()
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parent_map[id(child)] = parent
        if isinstance(parent, ast.Assign) and _is_stringio_call(parent.value):
            for target in parent.targets:
                if isinstance(target, ast.Name):
                    stringio_vars.add(target.id)
        elif isinstance(parent, ast.AnnAssign) and parent.value is not None and _is_stringio_call(parent.value):
            if isinstance(parent.target, ast.Name):
                stringio_vars.add(parent.target.id)

    reported_list_ids: set[int] = set()
    found: list[tuple[int, str]] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fn = node.func
            fn_name = fn.attr if isinstance(fn, ast.Attribute) else (fn.id if isinstance(fn, ast.Name) else "")
            # Pattern D: inline StringIO/BytesIO passed to read_csv/read_table/read_fwf/read_json
            if fn_name in TABULAR_READER_FUNCS:
                buf_arg: ast.AST | None = node.args[0] if node.args else None
                if buf_arg is None:
                    for kw in node.keywords:
                        if kw.arg == "filepath_or_buffer":
                            buf_arg = kw.value
                            break
                if buf_arg is not None and (
                    _is_stringio_call(buf_arg)
                    or (isinstance(buf_arg, ast.Name) and buf_arg.id in stringio_vars)
                ):
                    if not _line_suppressed(lines, node.lineno, "hardcoded_data"):
                        found.append((
                            node.lineno,
                            f"inline StringIO/BytesIO passed to {fn_name}() (load from raw_data/ instead)",
                        ))
            # Pattern A & B: DataFrame literals (allowing None / np.nan mixed in)
            if _is_dataframe_call(node) and node.args:
                arg0 = node.args[0]
                if isinstance(arg0, ast.Dict):
                    for val in arg0.values:
                        if (
                            isinstance(val, (ast.List, ast.Tuple))
                            and all(_is_numeric_or_null(e) for e in val.elts)
                            and sum(_is_numeric_literal(e) for e in val.elts) >= 3
                        ):
                            n_num = sum(_is_numeric_literal(e) for e in val.elts)
                            reported_list_ids.add(id(val))
                            if not _line_suppressed(lines, node.lineno, "hardcoded_data"):
                                found.append((
                                    node.lineno,
                                    f"hardcoded DataFrame dict column with {n_num} numeric literals",
                                ))
                            for v2 in arg0.values:
                                if isinstance(v2, (ast.List, ast.Tuple)):
                                    reported_list_ids.add(id(v2))
                            break
                elif isinstance(arg0, (ast.List, ast.Tuple)) and len(arg0.elts) >= 3:
                    if (
                        all(isinstance(e, (ast.Dict, ast.List, ast.Tuple)) for e in arg0.elts)
                        and sum(_contains_numeric_literal(e) for e in arg0.elts) >= 3
                    ):
                        reported_list_ids.add(id(arg0))
                        for e in arg0.elts:
                            reported_list_ids.add(id(e))
                        if not _line_suppressed(lines, node.lineno, "hardcoded_data"):
                            found.append((
                                node.lineno,
                                f"hardcoded DataFrame literal with {len(arg0.elts)} rows",
                            ))

    # Pattern C: standalone numeric (or numeric + null) list/tuple of length >= 8 (>= 6 numeric literals)
    for node in ast.walk(tree):
        if (
            isinstance(node, (ast.List, ast.Tuple))
            and id(node) not in reported_list_ids
            and len(node.elts) >= 8
            and all(_is_numeric_or_null(e) for e in node.elts)
            and sum(_is_numeric_literal(e) for e in node.elts) >= 6
        ):
            if _is_get_default_arg(node, parent_map):
                continue
            if _line_suppressed(lines, node.lineno, "hardcoded_data"):
                continue
            found.append((
                node.lineno,
                f"hardcoded numeric sequence literal of length {len(node.elts)}",
            ))

    out: list[IntegrityFinding] = []
    for lineno, msg in sorted(set(found)):
        out.append(IntegrityFinding("hardcoded_data", "error", rel, lineno, msg))
    return out


def _is_broad_except(handler: ast.ExceptHandler) -> bool:
    if handler.type is None:
        return True
    if isinstance(handler.type, ast.Name) and handler.type.id in ("Exception", "BaseException"):
        return True
    if isinstance(handler.type, ast.Tuple):
        return any(
            isinstance(e, ast.Name) and e.id in ("Exception", "BaseException")
            for e in handler.type.elts
        )
    return False


def _direct_nodes(stmts: list[ast.stmt]) -> Iterable[ast.AST]:
    """Yield AST nodes within ``stmts`` without descending into nested ``def``/``class``."""
    stack: list[ast.AST] = list(stmts)
    while stack:
        node = stack.pop()
        yield node
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        stack.extend(ast.iter_child_nodes(node))


def _is_fallback_value(expr: ast.AST | None) -> bool:
    if expr is None:
        return False
    if isinstance(expr, (ast.Constant, ast.List, ast.Tuple, ast.Dict, ast.Set)):
        return True
    if isinstance(expr, ast.UnaryOp) and _is_numeric_literal(expr):
        return True
    if isinstance(expr, ast.Attribute) and expr.attr == "nan":
        return True
    if isinstance(expr, ast.Call):
        if _is_dataframe_call(expr) or _is_rng_call(expr):
            return True
        fn = expr.func
        if isinstance(fn, ast.Attribute) and fn.attr in FALLBACK_NUMPY_FUNCS:
            return True
    return False


def _is_noop_or_continue(stmt: ast.stmt) -> bool:
    if isinstance(stmt, (ast.Pass, ast.Continue)):
        return True
    if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and stmt.value.value is Ellipsis:
        return True
    return False


def _scan_silent_fallback(tree: ast.AST, lines: list[str], rel: str) -> list[IntegrityFinding]:
    out: list[IntegrityFinding] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ExceptHandler) or not _is_broad_except(handler := node):
            continue
        if _line_suppressed(lines, handler.lineno, "silent_fallback"):
            continue
        direct = list(_direct_nodes(handler.body))
        if any(isinstance(n, ast.Raise) for n in direct):
            continue
        only_noop = bool(handler.body) and all(_is_noop_or_continue(s) for s in handler.body)
        substitutes = False
        for n in direct:
            if isinstance(n, ast.Return) and _is_fallback_value(n.value):
                substitutes = True
                break
            if isinstance(n, ast.Assign) and _is_fallback_value(n.value):
                substitutes = True
                break
            if isinstance(n, ast.AnnAssign) and _is_fallback_value(n.value):
                substitutes = True
                break
            if isinstance(n, ast.AugAssign) and _is_fallback_value(n.value):
                substitutes = True
                break
        if only_noop or substitutes:
            out.append(IntegrityFinding(
                "silent_fallback",
                "error",
                rel,
                handler.lineno,
                "broad except silently swallows error or substitutes fallback value without re-raising",
            ))
        else:
            out.append(IntegrityFinding(
                "silent_fallback",
                "warn",
                rel,
                handler.lineno,
                "broad except catches Exception without re-raising",
            ))
    return sorted(out, key=lambda f: (f.line, f.level, f.message))


def _scan_file_raw(path: Path, rel: str) -> list[IntegrityFinding]:
    try:
        source = path.read_text(encoding="utf-8")
    except OSError as exc:
        return [IntegrityFinding("syntax_error", "error", rel, 0, f"could not read file: {exc}")]
    try:
        tree = ast.parse(source, filename=str(path))
    except SyntaxError as exc:
        return [IntegrityFinding("syntax_error", "error", rel, exc.lineno or 0, f"syntax error: {exc.msg}")]
    lines = source.splitlines()
    findings: list[IntegrityFinding] = []
    findings.extend(_scan_rng(tree, lines, rel))
    findings.extend(_scan_hardcoded_data(tree, lines, rel))
    findings.extend(_scan_silent_fallback(tree, lines, rel))
    return sorted(findings, key=lambda f: (f.line, f.rule))


def _apply_policy(findings: list[IntegrityFinding], policy: IntegrityPolicy | None) -> list[IntegrityFinding]:
    if policy is None:
        return findings
    out: list[IntegrityFinding] = []
    for f in findings:
        rel = _normalize_rel(f.path)
        allow_entry = policy.allowed.get(rel)
        if allow_entry is not None and _rule_matches(allow_entry[0], f.rule):
            continue
        legacy_entry = policy.legacy_violations.get(rel)
        if legacy_entry is not None and _rule_matches(legacy_entry[0], f.rule):
            out.append(IntegrityFinding(f.rule, "legacy", f.path, f.line, f"{f.message} [legacy: {legacy_entry[1]}]"))
            continue
        out.append(f)
    return out


# ----------------------------------------------------------- public static API ---
def scan_file(
    path: Path,
    root: Path | None = None,
    policy: IntegrityPolicy | None = None,
) -> list[IntegrityFinding]:
    """Run all static AST integrity rules on a single Python file."""
    p = Path(path)
    rel = _display_rel(p, root)
    if policy is None and root is not None:
        policy = load_policy(root)
    return _apply_policy(_scan_file_raw(p, rel), policy)


def scan_paths(
    paths: Iterable[Path] | None = None,
    root: Path | None = None,
    policy: IntegrityPolicy | None = None,
    scan_roots: tuple[str, ...] = DEFAULT_SCAN_ROOTS,
) -> list[IntegrityFinding]:
    """Scan ``paths`` (or default repository folders, skipping ``archive/``) for static violations."""
    if policy is None and root is not None:
        policy = load_policy(root)
    targets: list[Path] = []
    if paths is not None:
        for item in paths:
            p = Path(item)
            if p.is_file() and p.suffix == ".py":
                targets.append(p)
            elif p.is_dir():
                targets.extend(sorted(p.rglob("*.py")))
    elif root is not None:
        r = Path(root)
        for name in scan_roots:
            folder = r / name
            if not folder.exists():
                continue
            for py in sorted(folder.rglob("*.py")):
                if "archive" in py.parts:
                    continue
                targets.append(py)

    findings: list[IntegrityFinding] = []
    seen: set[Path] = set()
    for p in targets:
        rp = p.resolve()
        if rp in seen:
            continue
        seen.add(rp)
        rel = _display_rel(p, root)
        findings.extend(_apply_policy(_scan_file_raw(p, rel), policy))
    return sorted(findings, key=lambda f: (f.path, f.line, f.rule))


def find_stale_policy_entries(
    root: Path,
    policy: IntegrityPolicy | None = None,
    scan_roots: tuple[str, ...] = DEFAULT_SCAN_ROOTS,
) -> list[str]:
    """Return ``allowed`` or ``legacy_violations`` entries that no longer exist or match nothing."""
    r = Path(root)
    pol = policy if policy is not None else load_policy(r)
    raw_by_path: dict[str, set[str]] = {}
    for name in scan_roots:
        folder = r / name
        if not folder.exists():
            continue
        for py in sorted(folder.rglob("*.py")):
            rel = _display_rel(py, r)
            hits = _scan_file_raw(py, rel)
            if hits:
                raw_by_path[rel] = {h.rule for h in hits}

    stale: list[str] = []
    for section, mapping in (("allowed", pol.allowed), ("legacy_violations", pol.legacy_violations)):
        for rel, (rules, reason) in sorted(mapping.items()):
            file_path = r / rel
            if not file_path.is_file():
                stale.append(f"{section}: {rel} (file missing; {reason})")
                continue
            hit_rules = raw_by_path.get(rel)
            if not hit_rules:
                # Also scan directly if the file sits outside default scan_roots (e.g. archive/).
                direct_hits = _scan_file_raw(file_path, rel)
                hit_rules = {h.rule for h in direct_hits}
            if not hit_rules or (rules is not None and not (rules & hit_rules)):
                rule_desc = "all" if rules is None else ", ".join(sorted(rules))
                stale.append(f"{section}: {rel} [rules={rule_desc}] (no matching finding; {reason})")
    return stale


def check_script_pre_exec(script: Path, root: Path) -> list[IntegrityFinding]:
    """Pre-execution static gate run before executing an analysis script.

    Raises :class:`IntegrityError` if any blocking ``error`` finding is detected.
    Returns any remaining non-blocking findings (``warn`` / ``legacy``).
    """
    policy = load_policy(root)
    findings = scan_file(script, root=root, policy=policy)
    errors = [f for f in findings if f.level == "error"]
    if errors:
        lines = [f"Static integrity guard blocked execution of {_display_rel(Path(script), root)}:"]
        for f in errors:
            lines.append(f"  [{f.rule}] {f.path}:{f.line}: {f.message}")
        lines.append(
            "Fix the code, suppress a verified legitimate line with `# figrism: allow-random` / "
            "`# figrism: allow-literal-data` / `# figrism: allow-fallback`, or document the file in "
            f"{POLICY_FILENAME}."
        )
        raise IntegrityError("\n".join(lines))
    return findings


# ------------------------------------------------ provenance & raw-data guards ---
def check_provenance_inputs(root: Path, policy: IntegrityPolicy | None = None) -> list[IntegrityFinding]:
    """Verify every published research figure recorded at least one ``raw_data/`` input."""
    r = Path(root)
    pol = policy if policy is not None else load_policy(r)
    outputs_root = r / "outputs"
    if not outputs_root.exists():
        return []
    findings: list[IntegrityFinding] = []
    for prov_path in sorted(outputs_root.rglob("figure_*/figure_*.provenance.json")):
        rel = _display_rel(prov_path, r)
        if _matches_allowlist(rel, pol.schematic_allowlist.keys()):
            continue
        try:
            rec = json.loads(prov_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            findings.append(IntegrityFinding("no_raw_input", "error", rel, 0, f"unreadable provenance record: {exc}"))
            continue
        inputs = rec.get("inputs") or []
        raw_inputs = [
            item for item in inputs
            if str(item.get("path", "")).replace("\\", "/").startswith("raw_data/")
        ]
        if not raw_inputs:
            findings.append(IntegrityFinding(
                "no_raw_input",
                "error",
                rel,
                0,
                f"published figure recorded zero raw_data/ inputs (total recorded inputs={len(inputs)})",
            ))
    return findings


def check_raw_data_unmodified(root: Path, staged_only: bool = False) -> list[IntegrityFinding]:
    """Verify tracked files inside ``raw_data/`` have not been modified directly."""
    r = Path(root)
    if not (r / ".git").exists() or not (r / "raw_data").exists():
        return []
    cmd = ["git", "diff", "--name-only"]
    if staged_only:
        cmd.append("--cached")
    cmd.extend(["--", "raw_data"])
    try:
        proc = subprocess.run(cmd, cwd=r, capture_output=True, text=True, encoding="utf-8", errors="replace")
    except OSError:
        return []
    if proc.returncode != 0:
        return []
    findings: list[IntegrityFinding] = []
    for line in proc.stdout.splitlines():
        rel = line.strip()
        if rel:
            findings.append(IntegrityFinding(
                "raw_data_modified",
                "error",
                rel,
                0,
                "tracked file under raw_data/ was modified directly (raw data must remain read-only)",
            ))
    return findings


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            if "." in node.module:
                out.add(node.module)
            else:
                out.update(f"{node.module}.{alias.name}" for alias in node.names)
    return out


def check_renderer_purity(
    paths: Iterable[Path],
    root: Path | None = None,
    allowed: dict[tuple[str, str], str] | None = None,
) -> list[IntegrityFinding]:
    """Flag ``scipy``, ``sklearn``, or ``statsmodels`` imports in renderer modules (ADR 0007)."""
    allow = allowed or {}
    findings: list[IntegrityFinding] = []
    for p in sorted(Path(x) for x in paths):
        if p.name == "__init__.py" or not p.is_file():
            continue
        rel = _display_rel(p, root)
        allowed_mods = {m for (k, m) in allow if _normalize_rel(k) == rel}
        for mod in sorted(_imported_modules(p)):
            if mod.split(".")[0] in ANALYSIS_ROOTS:
                if any(mod == a or mod.startswith(a + ".") for a in allowed_mods):
                    continue
                findings.append(IntegrityFinding(
                    "renderer_purity",
                    "error",
                    rel,
                    0,
                    f"renderer imports analysis library {mod!r} (compute results outside renderers, ADR 0007)",
                ))
    return findings


# ------------------------------------------- dynamic data-distortion auditing ---
def _axes_label(ax, index: int) -> str:
    title = (ax.get_title() or "").strip().replace("\n", " ")
    if title:
        return f"ax[{index}] '{title[:48]}'"
    xlabel = (ax.get_xlabel() or "").strip()
    ylabel = (ax.get_ylabel() or "").strip()
    parts = [p for p in (ylabel, xlabel) if p]
    return f"ax[{index}] ({' / '.join(parts)})" if parts else f"ax[{index}]"


def _axes_limits(ax) -> tuple[float, float, float, float]:
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    return min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)


def _check_bar_baseline(ax, label: str) -> list[DistortionFinding]:
    from matplotlib.container import BarContainer

    findings: list[DistortionFinding] = []
    bars = [c for c in ax.containers if isinstance(c, BarContainer) and len(c.patches) > 0]
    if not bars:
        return findings

    x_lo, x_hi, y_lo, y_hi = _axes_limits(ax)
    orientations = {getattr(b, "orientation", "vertical") for b in bars}
    for orient in sorted(orientations):
        if orient == "horizontal":
            if ax.get_xscale() == "log":
                continue
            lo, hi, axis_name = x_lo, x_hi, "x"
        else:
            if ax.get_yscale() == "log":
                continue
            lo, hi, axis_name = y_lo, y_hi, "y"
        span = max(hi - lo, 1.0)
        tol = 1e-9 * span
        if not (lo <= tol and hi >= -tol):
            findings.append(DistortionFinding(
                check="bar_truncated_baseline",
                severity="warn",
                axes_title=label,
                message=(
                    f"{orient} bar {axis_name}-axis [{lo:.4g}, {hi:.4g}] excludes 0; "
                    "bar lengths may exaggerate relative differences"
                ),
                count=1,
                total=1,
            ))
    return findings


def _check_clipped_data(ax, label: str) -> list[DistortionFinding]:
    import numpy as np
    from matplotlib.container import BarContainer

    findings: list[DistortionFinding] = []
    x_lo, x_hi, y_lo, y_hi = _axes_limits(ax)
    x_tol = 1e-6 * max(abs(x_hi - x_lo), 1e-12)
    y_tol = 1e-6 * max(abs(y_hi - y_lo), 1e-12)

    line_clipped = 0
    line_total = 0
    for line in ax.lines:
        if not line.get_visible() or not line.get_clip_on():
            continue
        if line.get_transform() is not ax.transData:
            continue
        xd = np.asarray(line.get_xdata(orig=True), dtype=float)
        yd = np.asarray(line.get_ydata(orig=True), dtype=float)
        if xd.size == 0 or yd.size == 0 or xd.size != yd.size:
            continue
        finite = np.isfinite(xd) & np.isfinite(yd)
        if not np.any(finite):
            continue
        xd, yd = xd[finite], yd[finite]
        in_x = (xd >= x_lo - x_tol) & (xd <= x_hi + x_tol)
        if not np.any(in_x):
            continue
        yin = yd[in_x]
        line_total += int(yin.size)
        line_clipped += int(np.sum((yin < y_lo - y_tol) | (yin > y_hi + y_tol)))

    if line_clipped > 0:
        findings.append(DistortionFinding(
            check="data_clipped_by_axis",
            severity="warn",
            axes_title=label,
            message=f"{line_clipped} of {line_total} in-window line point(s) lie outside y-limits [{y_lo:.4g}, {y_hi:.4g}]",
            count=line_clipped,
            total=line_total,
        ))

    scat_clipped = 0
    scat_total = 0
    for col in ax.collections:
        if not col.get_visible() or not col.get_clip_on():
            continue
        off_tf = col.get_offset_transform() if hasattr(col, "get_offset_transform") else col.get_transOffset()
        if off_tf is not ax.transData and off_tf != ax.transData:
            continue
        offsets = col.get_offsets()
        if offsets is None or len(offsets) == 0:
            continue
        arr = np.asarray(offsets, dtype=float)
        if arr.ndim != 2 or arr.shape[1] != 2:
            continue
        finite = np.isfinite(arr[:, 0]) & np.isfinite(arr[:, 1])
        if not np.any(finite):
            continue
        pts = arr[finite]
        scat_total += int(pts.shape[0])
        out = (
            (pts[:, 0] < x_lo - x_tol)
            | (pts[:, 0] > x_hi + x_tol)
            | (pts[:, 1] < y_lo - y_tol)
            | (pts[:, 1] > y_hi + y_tol)
        )
        scat_clipped += int(np.sum(out))

    if scat_clipped > 0:
        findings.append(DistortionFinding(
            check="data_clipped_by_axis",
            severity="warn",
            axes_title=label,
            message=(
                f"{scat_clipped} of {scat_total} scatter point(s) lie outside "
                f"x=[{x_lo:.4g}, {x_hi:.4g}], y=[{y_lo:.4g}, {y_hi:.4g}]"
            ),
            count=scat_clipped,
            total=scat_total,
        ))

    bar_clipped = 0
    bar_total = 0
    for container in ax.containers:
        if not isinstance(container, BarContainer):
            continue
        orient = getattr(container, "orientation", "vertical")
        for patch in container.patches:
            if not patch.get_visible():
                continue
            if orient == "horizontal":
                end = patch.get_x() + patch.get_width()
                if np.isfinite(end):
                    bar_total += 1
                    if end < x_lo - x_tol or end > x_hi + x_tol:
                        bar_clipped += 1
            else:
                end = patch.get_y() + patch.get_height()
                if np.isfinite(end):
                    bar_total += 1
                    if end < y_lo - y_tol or end > y_hi + y_tol:
                        bar_clipped += 1

    if bar_clipped > 0:
        findings.append(DistortionFinding(
            check="data_clipped_by_axis",
            severity="warn",
            axes_title=label,
            message=f"{bar_clipped} of {bar_total} bar endpoint(s) exceed axis limits",
            count=bar_clipped,
            total=bar_total,
        ))

    return findings


def _check_dual_axes(fig) -> list[DistortionFinding]:
    findings: list[DistortionFinding] = []
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    mm_per_px = 25.4 / float(fig.dpi)
    buckets: dict[tuple[float, float, float, float], list[tuple[int, object]]] = {}
    for idx, ax in enumerate(fig.axes):
        if not ax.get_visible() or not ax.axison:
            continue
        bb = ax.get_window_extent(renderer)
        key = (
            round(float(bb.x0) * mm_per_px * 2.0) / 2.0,
            round(float(bb.y0) * mm_per_px * 2.0) / 2.0,
            round(float(bb.x1) * mm_per_px * 2.0) / 2.0,
            round(float(bb.y1) * mm_per_px * 2.0) / 2.0,
        )
        buckets.setdefault(key, []).append((idx, ax))

    for key, members in buckets.items():
        if len(members) >= 2:
            idxs = ", ".join(_axes_label(ax, i) for i, ax in members)
            findings.append(DistortionFinding(
                check="dual_axis_detected",
                severity="warn",
                axes_title=idxs,
                message=f"{len(members)} overlapping visible axes at {key} mm (possible twinx/twiny dual scale)",
                count=len(members),
                total=len(members),
            ))
    return findings


def audit_figure_distortion(fig) -> list[DistortionFinding]:
    """Run semantic data-distortion checks on a single Matplotlib ``Figure``."""
    findings: list[DistortionFinding] = []
    for idx, ax in enumerate(fig.axes):
        if not ax.get_visible() or not ax.axison:
            continue
        label = _axes_label(ax, idx)
        findings.extend(_check_bar_baseline(ax, label))
        findings.extend(_check_clipped_data(ax, label))
    findings.extend(_check_dual_axes(fig))
    return findings


def audit_script_distortion(
    analysis_script: Path,
    config_path: Path | None = None,
    out_dir: Path | None = None,
    repo_root: Path | None = None,
) -> list[DistortionFinding]:
    """Execute ``analysis_script`` while intercepting ``Figure.savefig`` to audit every figure."""
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.figure import Figure

    base_root = Path(repo_root).resolve() if repo_root is not None else Path.cwd().resolve()
    seen_figs: set[int] = set()
    captured: list[DistortionFinding] = []
    orig_savefig = Figure.savefig

    def _hooked_savefig(self: Figure, *args, **kwargs):
        if id(self) not in seen_figs:
            seen_figs.add(id(self))
            captured.extend(audit_figure_distortion(self))
        return orig_savefig(self, *args, **kwargs)

    old_env = os.environ.get("CONFIG_PATH")
    old_cwd = Path.cwd()
    try:
        if config_path is not None:
            if out_dir is not None:
                out_dir.mkdir(parents=True, exist_ok=True)
                cfg = yaml.safe_load(Path(config_path).read_text(encoding="utf-8"))
                paths_cfg = cfg.setdefault("paths", {})
                for k, v in list(paths_cfg.items()):
                    if k != "output_root" and isinstance(v, str) and v and not Path(v).is_absolute():
                        paths_cfg[k] = str((base_root / v).resolve())
                paths_cfg["output_root"] = str(out_dir.resolve())
                temp_cfg_file = out_dir / "_audit_config.yaml"
                temp_cfg_file.write_text(
                    yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True),
                    encoding="utf-8",
                )
                os.environ["CONFIG_PATH"] = str(temp_cfg_file.resolve())
            else:
                os.environ["CONFIG_PATH"] = str(Path(config_path).resolve())

        os.chdir(base_root)
        if str(base_root) not in sys.path:
            sys.path.insert(0, str(base_root))
        Figure.savefig = _hooked_savefig  # type: ignore[method-assign]
        runpy.run_path(str(Path(analysis_script).resolve()), run_name="__main__")
    finally:
        Figure.savefig = orig_savefig  # type: ignore[method-assign]
        os.chdir(old_cwd)
        if old_env is None:
            os.environ.pop("CONFIG_PATH", None)
        else:
            os.environ["CONFIG_PATH"] = old_env

    return captured


# ---------------------------------------------- sandbox perturbation checking ---
def _collect_perturbation_outputs(out_root: Path) -> tuple[dict[str, object], dict[str, bytes]]:
    claims: dict[str, object] = {}
    for prov in sorted(out_root.rglob("*.provenance.json")):
        rec = json.loads(prov.read_text(encoding="utf-8"))
        for k, v in (rec.get("claims") or {}).items():
            val = v.get("value") if isinstance(v, dict) and "value" in v else v
            claims[f"{prov.name}:{k}"] = val
    source_data: dict[str, bytes] = {}
    for csv_path in sorted(out_root.rglob("*.source_data/*.csv")):
        source_data[csv_path.relative_to(out_root).as_posix()] = csv_path.read_bytes()
    return claims, source_data


def _rewrite_plot_bundles(
    plots_cfg: object,
    real_raw_root: Path,
    raw_root_override: Path,
    cwd: Path,
) -> None:
    """Redirect ``plots.<name>.bundle`` entries inside ``real_raw_root`` to ``raw_root_override``."""
    if not isinstance(plots_cfg, dict):
        return
    base = real_raw_root.resolve()
    target = raw_root_override.resolve()
    for block in plots_cfg.values():
        if not isinstance(block, dict):
            continue
        bundle = block.get("bundle")
        if not isinstance(bundle, str) or not bundle.strip():
            continue
        bpath = Path(bundle)
        resolved = bpath.resolve() if bpath.is_absolute() else (cwd / bpath).resolve()
        if resolved.is_relative_to(base):
            block["bundle"] = str((target / resolved.relative_to(base)).resolve())


def _run_provenance_build(
    config_path: Path,
    real_raw_root: Path,
    raw_root_override: Path,
    out_root: Path,
    tmp_yaml: Path,
    cwd: Path,
) -> tuple[dict[str, object], dict[str, bytes]]:
    cfg = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    paths_cfg = cfg.setdefault("paths", {})
    for k, v in list(paths_cfg.items()):
        if k not in ("output_root", "raw_root") and isinstance(v, str) and v and not Path(v).is_absolute():
            paths_cfg[k] = str((cwd / v).resolve())
    paths_cfg["raw_root"] = str(raw_root_override.resolve())
    paths_cfg["output_root"] = str(out_root.resolve())
    _rewrite_plot_bundles(cfg.get("plots"), real_raw_root, raw_root_override, cwd)
    tmp_yaml.write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True), encoding="utf-8")

    script_path = Path(cfg["project"]["analysis_script"])
    if not script_path.is_absolute():
        script_path = cwd / script_path

    env = os.environ.copy()
    lib_bin = Path(sys.executable).resolve().parent / "Library" / "bin"
    if lib_bin.is_dir() and str(lib_bin) not in env.get("PATH", ""):
        env["PATH"] = str(lib_bin) + os.pathsep + env.get("PATH", "")
    env["CONFIG_PATH"] = str(tmp_yaml.resolve())
    env["PYTHONUTF8"] = "1"
    proc = subprocess.run(
        [sys.executable, "-m", "figrism.provenance", str(script_path)],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"Build failed for {config_path.name}:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return _collect_perturbation_outputs(out_root)


def _make_writable_tree(root: Path) -> None:
    for dirpath, dirnames, filenames in os.walk(root):
        d = Path(dirpath)
        try:
            os.chmod(d, d.stat().st_mode | stat.S_IWRITE)
        except OSError:
            pass
        for name in filenames:
            p = d / name
            try:
                os.chmod(p, p.stat().st_mode | stat.S_IWRITE)
            except OSError:
                pass


def _rmtree_readonly(path: Path) -> None:
    def _on_exc(func, p, _exc):
        try:
            os.chmod(p, os.stat(p).st_mode | stat.S_IWRITE)
        except OSError:
            pass
        func(p)

    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_on_exc)
    else:
        shutil.rmtree(path, onerror=_on_exc)


def verify_perturbation(
    config_path: Path,
    bundle_rel_csv: str,
    column: str,
    perturb_fn: Callable,
    tmp_dir: Path,
    project_cwd: Path | None = None,
) -> PerturbationResult:
    """Perturb ``column`` in a sandbox copy of ``raw_root`` and verify outputs move."""
    import pandas as pd

    cwd = (project_cwd or Path.cwd()).resolve()
    cfg_path = Path(config_path)
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    raw_root_cfg = Path(cfg["paths"]["raw_root"])
    real_raw_root = raw_root_cfg if raw_root_cfg.is_absolute() else (cwd / raw_root_cfg).resolve()

    tmp = Path(tmp_dir)
    tmp.mkdir(parents=True, exist_ok=True)
    sandbox_raw = tmp / "sandbox_raw"
    if sandbox_raw.exists():
        _rmtree_readonly(sandbox_raw)
    shutil.copytree(real_raw_root, sandbox_raw)
    _make_writable_tree(sandbox_raw)

    target_csv = sandbox_raw / bundle_rel_csv
    if not target_csv.is_file():
        raise FileNotFoundError(f"Sandbox CSV not found: {target_csv}")

    base_claims, base_sd = _run_provenance_build(
        cfg_path, real_raw_root, real_raw_root, tmp / "baseline_out", tmp / "baseline.yaml", cwd
    )

    df = pd.read_csv(target_csv)
    if column not in df.columns:
        raise KeyError(f"Column '{column}' not found in {bundle_rel_csv}; columns={list(df.columns)}")
    df[column] = perturb_fn(df[column])
    df.to_csv(target_csv, index=False)

    pert_claims, pert_sd = _run_provenance_build(
        cfg_path, real_raw_root, sandbox_raw, tmp / "perturbed_out", tmp / "perturbed.yaml", cwd
    )

    changed_claims = {
        k: (base_claims.get(k), pert_claims.get(k))
        for k in sorted(set(base_claims) | set(pert_claims))
        if base_claims.get(k) != pert_claims.get(k)
    }
    changed_sd = [
        k for k in sorted(set(base_sd) | set(pert_sd))
        if base_sd.get(k) != pert_sd.get(k)
    ]
    return PerturbationResult(
        changed_claims=changed_claims,
        changed_source_files=changed_sd,
        sensitive=bool(changed_claims or changed_sd),
    )


# ------------------------------------------------------- git pre-commit hook ---
def install_pre_commit_hook(root: Path, force: bool = False) -> Path:
    """Install a portable Git ``pre-commit`` hook running ``figrism integrity check``."""
    r = Path(root)
    git_dir = r / ".git"
    if not git_dir.is_dir():
        raise FileNotFoundError(f"Not a git repository (missing .git/): {r}")
    hooks_dir = git_dir / "hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    hook_path = hooks_dir / "pre-commit"

    if hook_path.exists() and not force:
        existing = hook_path.read_text(encoding="utf-8", errors="replace")
        if HOOK_MARKER not in existing:
            raise FileExistsError(
                f"Existing pre-commit hook found at {hook_path}. Re-run with --force to replace it."
            )

    py_exe = sys.executable.replace("\\", "/")
    script = (
        "#!/bin/sh\n"
        f"{HOOK_MARKER}\n"
        "set -e\n"
        f'if [ -x "{py_exe}" ]; then\n'
        f'  exec "{py_exe}" -m figrism integrity check --staged --raw-unmodified\n'
        "elif command -v figrism >/dev/null 2>&1; then\n"
        "  exec figrism integrity check --staged --raw-unmodified\n"
        "else\n"
        "  exec python -m figrism integrity check --staged --raw-unmodified\n"
        "fi\n"
    )
    with hook_path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(script)
    try:
        os.chmod(hook_path, 0o755)
    except OSError:
        pass
    return hook_path


# ===========================================================================
# Audit API (merged from origin/main v0.7.0 -- ``figrism audit``)
# ===========================================================================
import io
import re
import tokenize
from .provenance import is_orphan, published_records
RAW_ROOT = "raw_data/"
# What a build reads besides data: settings and text.
NOT_DATA_ROOTS = ("configs/", "styles/", "figure_specs/")
NOT_DATA_SUFFIXES = (".py", ".yaml", ".yml", ".md", ".mplstyle", ".ttf", ".otf")

ALLOW_RNG = re.compile(r"figrism:\s*allow-rng\b[\s:,-]*(.*)")

# Methods of a NumPy Generator / RandomState and of Python's random module that draw values.
DRAWS = frozenset("""
    beta betavariate binomial binomialvariate bytes chisquare choice choices dirichlet expovariate exponential f gamma
    gammavariate gauss geometric getrandbits gumbel hypergeometric integers laplace logistic lognormal lognormvariate
    logseries multinomial multivariate_hypergeometric multivariate_normal negative_binomial noncentral_chisquare
    noncentral_f normal normalvariate pareto paretovariate permutation permuted poisson power rand randbytes randint
    randn random random_integers random_sample randrange ranf rayleigh sample shuffle standard_cauchy
    standard_exponential standard_gamma standard_normal standard_t triangular uniform vonmises vonmisesvariate wald
    weibull weibullvariate zipf
""".split())
MAKERS = frozenset({"default_rng", "RandomState", "Random", "SeedSequence", "PCG64", "PCG64DXSM", "MT19937", "Philox",
                    "SFC64"})
# A generator handed in under one of these names is one even when its making is not in the file.
RNG_NAMES = frozenset({"rng", "_rng", "random_state", "random_generator"})
NUMPY, PYTHON = "numpy.random", "random"           # the modules whose functions share one global state

EXPLAIN = ("say what they are for in a comment on this line: # figrism: allow-rng <reason>; "
           "values that stand for data are read from raw_data/")


def _finding(check: str, where: str, message: str, hint: str, line: int | None = None) -> dict:
    return {"check": check, "where": where, "line": line, "message": message, "hint": hint, "allowed": None}


# ----------------------------------------------------------- random numbers --
class _Names(ast.NodeVisitor):
    """What the names of a file stand for: imported modules and functions, and generators made in it."""

    def __init__(self) -> None:
        self.names: dict[str, str] = {}            # local name -> dotted origin
        self.generators: set[str] = set()

    def visit_Import(self, node: ast.Import) -> None:
        for a in node.names:
            top = a.name.split(".")[0]
            self.names[a.asname or top] = a.name if a.asname else top

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module and not node.level:
            for a in node.names:
                self.names[a.asname or a.name] = f"{node.module}.{a.name}"

    def origin(self, node: ast.AST) -> str:
        """Dotted origin of an expression such as ``np.random.normal`` ('' when it is not a plain name)."""
        parts = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if not isinstance(node, ast.Name):
            return ""
        return ".".join([self.names.get(node.id, node.id), *reversed(parts)])

    def is_maker(self, node: ast.AST) -> bool:
        if not isinstance(node, ast.Call):
            return False
        module, _, name = self.origin(node.func).rpartition(".")
        return (name in MAKERS and module in (NUMPY, PYTHON)) or (module == NUMPY and name == "Generator")

    def _bind(self, target: ast.AST, value: ast.AST | None) -> None:
        if value is not None and self.is_maker(value):
            self.generators.add(ast.unparse(target))

    def visit_Assign(self, node: ast.Assign) -> None:
        for t in node.targets:
            self._bind(t, node.value)
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self._bind(node.target, node.value)
        self.generic_visit(node)

    def visit_NamedExpr(self, node: ast.NamedExpr) -> None:
        self._bind(node.target, node.value)
        self.generic_visit(node)

    def is_generator(self, node: ast.AST) -> bool:
        if self.is_maker(node):
            return True
        if not isinstance(node, (ast.Name, ast.Attribute)):
            return False
        last = node.id if isinstance(node, ast.Name) else node.attr
        return ast.unparse(node) in self.generators or last in RNG_NAMES


def _is_none(node: ast.AST | None) -> bool:
    return isinstance(node, ast.Constant) and node.value is None


def _has_seed(call: ast.Call) -> bool:
    """A first argument or a seed keyword that is not a literal None."""
    given = [*call.args[:1], *(k.value for k in call.keywords if k.arg in ("seed", "x", "a", "entropy", None))]
    return any(not _is_none(g) for g in given)


def _no_state(call: ast.Call) -> bool:
    state = next((k.value for k in call.keywords if k.arg == "random_state"), None)
    return state is None or _is_none(state)


def _comments(source: str) -> tuple[dict[int, str], set[int]]:
    """(line -> its comment, lines that hold only a comment)."""
    found, alone = {}, set()
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        if tok.type == tokenize.COMMENT:
            found[tok.start[0]] = tok.string
            if not tok.line[:tok.start[1]].strip():
                alone.add(tok.start[0])
    return found, alone


def scan_source(source: str, where: str = "<script>") -> list[dict]:
    """The random-number findings of one Python source; an explained one has its reason in ``allowed``."""
    tree = ast.parse(source, filename=where)
    names = _Names()
    names.visit(tree)
    comments, alone = _comments(source)
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
    seeded = {names.origin(c.func).rpartition(".")[0] for c in calls
              if names.origin(c.func) in (f"{NUMPY}.seed", f"{PYTHON}.seed") and _has_seed(c)}
    out: list[dict] = []

    def explanation(node: ast.Call) -> str | None:
        """The reason beside the call: None without a comment, '' for a comment that gives none."""
        lines = [*range(node.lineno, (node.end_lineno or node.lineno) + 1)]
        above = node.lineno - 1
        while above in alone:                      # a comment of several lines above the call
            lines.append(above)
            above -= 1
        hits = [m.group(1).strip() for ln in lines if (m := ALLOW_RNG.search(comments.get(ln, "")))]
        return next((h for h in hits if h), "" if hits else None)

    def unseeded(node: ast.Call, message: str, hint: str) -> None:
        out.append(_finding("rng_unseeded", where, message, hint, node.lineno))

    def draws(node: ast.Call, message: str) -> None:
        reason = explanation(node)
        if reason == "":
            out.append(_finding("allow_without_reason", where, f"{message}; it is allowed without a reason",
                                "write the reason after figrism: allow-rng", node.lineno))
        else:
            out.append({**_finding("random_values", where, message, EXPLAIN, node.lineno), "allowed": reason})

    for c in calls:
        origin = names.origin(c.func)
        module, _, name = origin.rpartition(".")
        shown = ast.unparse(c.func) if len(ast.unparse(c.func)) <= 60 else f"....{getattr(c.func, 'attr', '')}"
        if names.is_maker(c):
            if name != "Generator" and not _has_seed(c):
                unseeded(c, f"{shown}() has no seed",
                         "give it a seed from the config, so that a rebuild draws the same figure")
        elif module in (NUMPY, PYTHON) and name in DRAWS:
            draws(c, f"{shown}() draws random numbers")
            if module not in seeded:
                unseeded(c, f"{shown}() uses the global state of {module}, which this file does not seed",
                         "make a generator with a seed: rng = np.random.default_rng(seed)")
        elif origin == f"{PYTHON}.SystemRandom" or module == "secrets" or origin.startswith("faker."):
            draws(c, f"{shown}() makes random values")
        elif not isinstance(c.func, ast.Attribute):
            continue
        elif c.func.attr in DRAWS and names.is_generator(c.func.value):
            draws(c, f"{shown}() draws random numbers")
        elif c.func.attr == "rvs" or (                                          # scipy.stats, DataFrame.sample
                c.func.attr == "sample" and {k.arg for k in c.keywords} & {"n", "frac", "random_state"}):
            draws(c, f"{shown}() draws random numbers" if c.func.attr == "rvs" else f"{shown}() takes a random sample")
            if _no_state(c) and NUMPY not in seeded:
                unseeded(c, f"{shown}() has no random_state", "pass random_state=<seed>")

    unique = [f for i, f in enumerate(out) if f not in out[:i]]
    return sorted(unique, key=lambda f: (f["line"], f["check"]))


def scan_rng(root: Path, scan_roots: tuple[str, ...] | list[str] = DEFAULT_SCAN_ROOTS) -> tuple[list[dict], int]:
    """(findings, number of files read) for the Python files under ``scan_roots`` (folders or files)."""
    files: list[Path] = []
    for entry in scan_roots:
        base = root / entry
        files += [base] if base.is_file() else sorted(base.rglob("*.py"))
    files = list(dict.fromkeys(files))
    out = []
    for py in files:
        try:
            where = py.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            where = py.as_posix()
        try:
            with tokenize.open(py) as fh:          # honours a coding line and a byte-order mark
                out += scan_source(fh.read(), where)
        except (SyntaxError, ValueError, tokenize.TokenError) as exc:
            out.append(_finding("script_unreadable", where, f"not checked: {exc}", "fix the file, or move it away",
                                getattr(exc, "lineno", None)))
    return out, len(files)


# ------------------------------------------------------------- data inputs --
def data_inputs(record: dict) -> list[str]:
    """The data files a build read: its inputs without configs, styles, code and text. Everything
    under raw_data/ counts, whatever its type."""
    paths = [str(i.get("path", "")).replace("\\", "/") for i in record.get("inputs") or []]
    return [p for p in paths if p.startswith(RAW_ROOT)
            or not (p.startswith(NOT_DATA_ROOTS) or p.lower().endswith(NOT_DATA_SUFFIXES))]


def _allowed(root: Path, record: dict) -> dict:
    """``audit.allow`` of the figure's project config (check -> reason)."""
    cfg = (record.get("config") or {}).get("path")
    if not cfg:
        return {}
    try:
        raw = yaml.safe_load((root / cfg).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return {}
    block = raw.get("audit") if isinstance(raw, dict) else None
    allow = block.get("allow") if isinstance(block, dict) else None
    return allow if isinstance(allow, dict) else {}


def check_inputs(root: Path) -> tuple[list[dict], int]:
    """(findings, number of figures checked) for the published figures of the projects that exist.
    Folders left from a project that was moved or removed are passed over, as in ``figrism status``."""
    out, n = [], 0
    for path, rec in published_records(root):
        if is_orphan(root, rec):
            continue
        n += 1
        where = path.parent.relative_to(root).as_posix()
        data = data_inputs(rec)
        if any(p.startswith(RAW_ROOT) for p in data):
            continue
        if data:
            check = "data_outside_raw"
            message = "reads data, but none from raw_data/: " + ", ".join(data[:3]) \
                + (f", ... {len(data) - 3} more" if len(data) > 3 else "")
            hint = "bring the data in as a bundle, or say in the config where they come from: "
        else:
            check, message = "no_data_input", "the build read no data file"
            hint = "read the values from raw_data/, or say in the config why there are none: "
        f = _finding(check, where, message, hint + f"audit: {{allow: {{{check}: \"<reason>\"}}}}")
        allow = _allowed(root, rec)
        if check in allow:
            reason = allow[check]
            if isinstance(reason, str) and reason.strip():
                f["allowed"] = reason.strip()
            else:
                f = _finding("allow_without_reason", where, f"{message}; it is allowed without a reason",
                             f"write the reason in the config: audit.allow.{check}")
        out.append(f)
    return out, n


# ------------------------------------------------------------------- report --
def audit(root: Path, rng: bool = True, inputs: bool = True,
          scan_roots: tuple[str, ...] | list[str] = DEFAULT_SCAN_ROOTS) -> dict:
    """The report of ``figrism audit``. ``ok``: nothing is left without an explanation."""
    findings, n_files, n_figures = [], None, None
    if rng:
        found, n_files = scan_rng(root, scan_roots)
        findings += found
    if inputs:
        found, n_figures = check_inputs(root)
        findings += found
    unexplained = [f for f in findings if f["allowed"] is None]
    return {"ok": not unexplained, "files": n_files, "figures": n_figures, "unexplained": len(unexplained),
            "allowed": len(findings) - len(unexplained), "findings": findings}

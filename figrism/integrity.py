"""Where do a figure's values come from? (``figrism audit``)

Preflight looks at the drawn figure. This module looks at what stands behind it:

    rng_unseeded          random numbers whose seed is not set: the figure changes at every build
    random_values         a call that draws random numbers in a script of the repository
    no_data_input         a published figure whose build read no data file at all
    data_outside_raw      a published figure that read data files, none of them under ``raw_data/``
    script_unreadable     a Python file that does not parse, so it was not checked
    allow_without_reason  something is allowed, but no reason is given (it stays reported)

None of these is a verdict. A jitter, a bootstrap or a permutation test draws random numbers for good
reasons, and a schematic has no data. The audit asks for the reason to be written down once, where a
reader of the script or the config finds it, and reports what has none:

- random numbers: a comment on the line of the call, or on the lines above it::

      x = k + rng.uniform(-w, w, n)   # figrism: allow-rng jitter on the x axis; the values are not touched

  Every call needs its own comment, so a new call in an explained file is reported again. The comment
  says what the numbers are for; it does not excuse a missing seed.
- a figure without raw data: the reason in the project's config::

      audit:
        allow:
          no_data_input: "schematic; no data"

It reads the scripts without running them. It cannot see values typed into a script or a data file made
outside the repository, or tell what a random number is used for.
"""
from __future__ import annotations

import ast
import io
import re
import tokenize
from pathlib import Path

import yaml

from .provenance import is_orphan, published_records

DEFAULT_SCAN_ROOTS = ("analysis", "scripts", "renderers")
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

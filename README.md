# Figrism

**Config-driven, verifiable and provenance-tracked publication figures — across a paper's lifecycle.**

Figrism (FIGures Reproducible In Scientific Manuscripts) is a layer above matplotlib. Each figure is a
reproducible build product of a *data bundle*, a *commented configuration* and a *renderer*:

- **Every visual value lives in the config** — colours, sizes, thresholds, layout — each with a
  comment giving its role, unit and how to tune it. Researchers change figures without reading code.
- **Figures are drawn at final print size** (1:1 on page presets) and **checked before print**:
  35 pre-print checks find text overlaps, clipping, too-small text, colours that colour-blind
  readers cannot tell apart, Type 3 fonts and low resolution, with an overlay showing where.
- **Every figure records its provenance** — the data files it actually read (with hashes), the
  code and configuration — so `figrism status` tells which figures a data change made stale, and the
  same inputs rebuild to byte-identical files.
- **Numbers, statistics and images stay honest**: legend numbers are filled from the analysis,
  significance marks come with a published test table, and microscope images are adjusted in the
  panel with every adjustment recorded.
- **The paper's storyline is a ledger**: which project is Main Figure N, numbered revision records
  with the evidence behind each change, snapshots and diffs, a compiled compendium PDF.
- **Procedures are commands** (`figrism new project`, `figrism ingest bundle`, `figrism build --preflight`,
  `figrism promote`, `figrism retire`, ...): deterministic, with `--dry-run` and `--json`. AI agents call
  the same commands as MCP tools (`figrism mcp`) — Claude Code, Gemini CLI, opencode, Antigravity,
  Cursor, Codex — and changes need the user's approval of a dry-run diff.

The core is domain-neutral (bars, lines with error bands, scatter, heatmaps, Venn diagrams, image
panels, ...); field-specific readers, bundle contracts and recipes come as plug-in packs. An omics
pack (`figrism_omics`: volcano, MA, GO enrichment, motifs, ...) is included.

*Formerly fig-atlas (up to 0.4.x): [what to change, and when](https://ibs-cmg-ngs.github.io/figrism/howto/move_from_fig_atlas/).*

## Install

Python 3.10+ on Linux, macOS or Windows (CI tests all three, on Python 3.12). Install
it from [PyPI](https://pypi.org/project/figrism/) into the environment you use for your figures:

```bash
conda create -n figures python=3.12 && conda activate figures      # or a venv
pip install figrism
figrism --version
```

Pin the release in your project repository's `requirements.txt` (`figrism==0.6.0`) so co-authors
and reviewers install the same version. The journal presets use Arial: macOS and Windows have it; on Linux
install it (for example `ttf-mscorefonts-installer`), or preflight reports the substituted font.
Rebuilds are byte-identical on one platform with one set of fonts, not across platforms.

**The full guide** -- venv, optional parts, upgrading, troubleshooting, in English and Korean:
[docs/howto/install.md](https://ibs-cmg-ngs.github.io/figrism/howto/install/), online at
https://ibs-cmg-ngs.github.io/figrism/howto/install/.

**With an AI agent** (Claude Code, Codex, Gemini CLI, ...), install a release the same way: the
agent works in your project repository, where `figrism init` writes the rules it reads (`AGENTS.md`),
and calls the installed `figrism` commands, directly or as MCP tools
([docs/howto/ai_agents.md](https://ibs-cmg-ngs.github.io/figrism/howto/ai_agents/)). A clone of this repository is for changing
Figrism itself.

To change Figrism itself, install a copy of the source *editable*:

```bash
git clone https://github.com/ibs-CMG-NGS/figrism
cd figrism
pip install -r requirements.txt
pip install -e ".[docs,test]"
```

With conda: `conda env create -f environment.yml` creates the environment `figrism` with this
package installed editable; then `conda activate figrism`, from any folder.

## Quick start

Your figures live in a *project repository*, separate from this package:

```bash
figrism init my-figures && cd my-figures
figrism new project first-figure
# copy your data bundle (inputs/data.csv + metadata/metadata.yaml) to raw_data/first-figure/my-bundle
figrism bundle check raw_data/first-figure/my-bundle
figrism ingest bundle raw_data/first-figure/my-bundle --project first-figure
figrism build first-figure --preflight
```

The figure, its README (panel notes, statistics, data provenance) and the check results appear
under `outputs/first-figure/`. Change any value in `configs/config_first-figure.yaml` and rebuild.

This repository is itself a project repository with two worked examples: the tutorial's example
bundles (`examples/`) and an imaging figure from public microscope images (`pilot-imaging`).

## Documentation

Online: **https://ibs-cmg-ngs.github.io/figrism/** — or locally: `pip install -e .[docs]`, then `mkdocs serve`
and open http://127.0.0.1:8000.

- **Guide for researchers** (`docs/guide/`, English with a Korean version): what the tool does and how a figure flows from data
  to paper, for scientists with no programming background.
- **Tutorials**: [first figure](https://ibs-cmg-ngs.github.io/figrism/tutorials/first_figure/) (run by CI as written),
  [arrange the panels with a layout](https://ibs-cmg-ngs.github.io/figrism/tutorials/layouts/),
  [imaging figure](https://ibs-cmg-ngs.github.io/figrism/tutorials/imaging_figure/).
- **How-to**: [connect AI agents](https://ibs-cmg-ngs.github.io/figrism/howto/ai_agents/), [write a domain pack](https://ibs-cmg-ngs.github.io/figrism/howto/new_domain_pack/).
- **Reference** (generated from the code): [commands](https://ibs-cmg-ngs.github.io/figrism/reference/cli/), [Python functions](https://ibs-cmg-ngs.github.io/figrism/reference/api/),
  [config keys](https://ibs-cmg-ngs.github.io/figrism/reference/config/), [renderer gallery](https://ibs-cmg-ngs.github.io/figrism/reference/gallery/),
  [data bundle contracts](https://ibs-cmg-ngs.github.io/figrism/contracts/).
- **Design decisions**: [docs/decisions/](https://ibs-cmg-ngs.github.io/figrism/decisions/).
- **Rules for people and AI agents** working in a project repository: [AGENTS.md](https://github.com/ibs-CMG-NGS/figrism/blob/main/AGENTS.md).

## Development

```bash
pip install -e .[docs]
pytest                         # unit, renderer snapshot, tutorial and documentation tests
figrism reference --check && figrism inventory --check && figrism lint --hardcoded --check && figrism claims --check
mkdocs build --strict
```

New renderers start with `figrism new renderer <name>` (a module with its parameter schema, a test and
the package export). Renderers are shapes, not fields: see design decision 0003.

## Licence and citation

Code: MIT, © 2026 ibs-CMG-NGS ([LICENSE](https://github.com/ibs-CMG-NGS/figrism/blob/main/LICENSE)). Please cite as in [CITATION.cff](https://github.com/ibs-CMG-NGS/figrism/blob/main/CITATION.cff).

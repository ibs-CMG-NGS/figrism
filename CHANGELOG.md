# Changelog

All notable changes are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.7.0] — 2026-12-29

### Added

- Preflight checks that data are shown as they are (family C9, warnings): `bar_truncated_baseline` (a linear axis
  leaves out where the bars start), `data_clipped_by_axis` (points, line vertices or bar ends outside the axis
  limits) and `dual_axis_detected` (data on different scales in one frame). Existing figures can get new warnings.
- `figrism audit`: lists random numbers without a seed, calls that draw random numbers, and published figures that
  read no data or none from `raw_data/`, unless a reason is written down -- a comment `# figrism: allow-rng <reason>`
  beside the call, `audit: {allow: {no_data_input: "<reason>"}}` in the project config. It exits with 1 while a
  finding has no reason. Also an MCP tool (`figrism_audit`); see chapter 10 of the guide. It asks for reasons; it
  does not detect made-up data.

## [0.6.0] — 2026-12-28

### Added

- `figrism manuscript check`: looks up what a manuscript's text refers to -- live numbers (`{name}`), figures and
  panels of the storyline, tables, citation keys in the `.bib` file, text that must not be published -- and reports
  what no longer holds, by file and line. It checks references, not prose. `figrism manuscript preview` writes a copy
  with the numbers filled in and a table of the figure or table each came from. Both are MCP tools
  (`figrism_manuscript_check`, `figrism_manuscript_preview`); how-to: `docs/howto/manuscript.md`.
- `figrism.claims.save_table`: a table generator writes the numbers it recorded beside its CSV
  (`<table>.claims.json`, with the table's checksum); `figrism manuscript` reads them for the storyline's tables and
  reports a table that changed since (`table-claims-stale`).

## [0.5.4] — 2026-12-21

### Added

- Bundle contracts for `grouped_hbar` and `pca_scores`: `figrism ingest bundle` draws them (PCA scores as a group
  scatter of PC1 against PC2).
- `histogram`: `observed_col` draws the observed value of a permutation test as a line over its null, with a label.
- `flow_diagram`: command lines in a box body (`$ ...` or wrapped in backticks) are set in `code_font` (default
  DejaVu Sans Mono; none for the body font) with `code_color`. A `code_font` a config declares is accepted by the
  PDF font check without an `allowed_fonts` exception. Only whole lines are command lines, not a span inside one.
- `segment_array` (omics pack): `basis_col` hatches and dashes segments whose length is an estimate or a bound.

### Fixed

- The compendium cover's table of contents no longer stretches for a storyline of one to three figures (its
  minimum height was 0.35 of the page).
- `figrism preflight` no longer fails on Windows when an analysis script saves through `PdfPages` (the
  recorder took the object for a file path); such a save is passed through unchanged.
- A gallery picture of a plot type drawn by a renderer of another name was given no family.
- The README's quick start puts the data bundle under `raw_data/`, where `figrism ingest bundle` needs it. It
  showed a path outside the project repository, which the command refuses.

## [0.5.3] — 2026-12-18

### Added

- **Figrism is on PyPI**: `pip install figrism`, without Git. Each version tag now publishes the package there
  as well as the GitHub release. The package's code is that of 0.5.2; pins to a GitHub tag keep working.

### Changed

- The README and the install guides, in both languages, install from PyPI. The README's links are full
  addresses, so they also work on the PyPI page, and it gives the present number of pre-print checks (35).

## [0.5.2] — 2026-12-17

### Fixed

- **Storyline registry tables written by fig-atlas are recognised again.** 0.5.0 and 0.5.1 looked for the
  table's marker with the new command's name only, so `figrism storyline check` called an unchanged table
  out of date and `figrism storyline registry` put a second pair of markers around it. The table itself
  was right. Run `figrism storyline registry` once to remove doubled markers.

## [0.5.1] — 2026-12-17

### Fixed

- **Three names of 0.4.1 that 0.5.0 had dropped are back**, until 1.0 like the other old names:
  `preflight.ALLOW_GID`, `param_tools.ALLOW` and `mcp_server.run_fa`. With 0.5.0 an analysis script that
  marks its axes with `ALLOW_GID + "<name>"` stops with an `AttributeError`; with 0.5.1 it builds
  unchanged. A test now holds every public name of 0.4.1.

## [0.5.0] — 2026-12-17

**fig-atlas is now Figrism** (FIGures Reproducible In Scientific Manuscripts;
[decision 0010](docs/decisions/0010-the-package-is-named-figrism.md)). Figures come out the same, and
project repositories keep working as they are until 1.0.

**Do not install this version over fig-atlas.** Run `pip uninstall fig-atlas` first, or make a new
environment; removing fig-atlas afterwards takes the old import names and `fa` with it. The steps, and
what to look for in your own scripts: [Move from fig-atlas](docs/howto/move_from_fig_atlas.md).

### Changed

- **Package**: the distribution is `figrism`; the imports are `figrism` and `figrism_omics`.
- **Command**: `figrism`, with the same subcommands and options as `fa`.
- **MCP tools**: `figrism_build`, `figrism_list`, ... instead of `fa_build`, `fa_list`, .... An agent
  client that allows tools by name asks once more.
- **New repositories** (`figrism init`) carry the marker `.figrism`.
- **Marks and variables**: `# figrism: allow-literal`, the axes mark `figrism-allow:<name>`,
  `FIGRISM_ROOT` and `FIGRISM_SCHEMA`.
- **Plugin groups**: `figrism.renderers` and the other entry-point groups of a domain pack.

### Deprecated

- Every old name keeps working until 1.0: `import fig_atlas` and `fig_atlas_omics` (with a
  `DeprecationWarning`), `fa` (with a one-line notice on stderr), the marker `.fig-atlas`, the `fa_*`
  tool names, `renderer:` paths in configs, entry-point groups, marks and `FA_*` variables.
  `figrism/old_names.py` holds all of it.

### Unchanged

- The formats of provenance records and storyline revisions keep their `fig-atlas/...` identifiers, so
  records written by fig-atlas are read as before.

## [0.4.1] — 2026-12-15

### Added

- **Compendium PDF bookmarks**: compiled storyline compendia carry structured PDF bookmarks for
  Cover, Main Figures, Supplementary Figures, Tables, Supplementary Tables, and Appendix.
- **Hanging panel tags (`figures.tags.indent_mm`)**: reserves horizontal space left of panel outer
  edges (`fit_in_cells(..., left_reserve_mm=...)` and `place_panel_tags(..., indent_mm=...)`,
  default `0.0`) so `a/b/c` tags hang cleanly outside panel content on one vertical plumb line.
- **Grouped table rendering (`group_col`, `group_rule_width`, `group_rule_color`,
  `group_stripe`)**: `render_table` deduplicates repeated labels in `group_col`, draws optional
  thin horizontal divider rules between groups, and supports alternating group-level row shading.
- **One data request template** (`docs/contracts/data_request_template.md`): every request for a
  bundle -- new, corrected, a missing column, a rerun -- starts from the same form, written by a person
  or an agent. It carries the front matter `fa storyline requests` reads, the sections a producer needs
  (why, check first, what to deliver, validation, not asked for, questions, delivery, revisions), and
  asks each bundle to state its `upstream` files. Linked from the bundle contracts, the guide (chapter
  12) and `AGENTS.md`. Design decision 0008 (proposed) records why a bundle states where it came from
  and why fig-atlas does not check it.
- **A project's own renderers stay in the project; what they rely on is a contract**
  ([decision 0009](docs/decisions/0009-project-renderers-stay-in-the-project.md), proposed). A renderer
  that `fa new renderer` writes into a project repository's `renderers/` is no longer pointed at the
  core. `fig_atlas/renderer_api.py` lists what such a renderer may rely on (the calling convention,
  `fig_atlas.schema`'s `Schema`/`Param`/`CODE_DEFAULT`/`StyleRef`/`typography`/`uses_schema`,
  `text_param`, `stars`, `fig_atlas.render` and the public `render_*` functions); a release changes
  one only after a release that warns. `fa new renderer --from` lists the copy's imports outside the
  contract (often `fig_atlas.renderers._basic`), and `tests/test_renderer_api.py` guards the list.
- **`fa init` tells people and agents where a new plot shape goes, and checks it**: its `AGENTS.md`
  gains a rule (look in `fa renderers`, start from `fa new renderer --from`, keep the shape in
  `renderers/` with its test, never drawing code in an analysis script or an edit to the installed
  package), and its CI workflow runs `tests/renderers` when the repository has renderers.

### Fixed

- **A request no longer "mentions" every input**: `fa storyline evidence` and `fa storyline requests`
  link a request to an input it names in backticks. A bare `` `raw_data/` ``, or a template placeholder
  left unfilled (`` `raw_data/<study>/<project>/` ``, `` `<name>.csv` ``), matched every input, so such a
  request was listed behind every figure. A mention now needs one part that is not a wildcard or an
  extension.

- **Preflight no longer crashes on a line broken by NaN**: the `legend_covers_data` check sampled
  every segment of a line and failed with `ValueError: cannot convert float NaN to integer` when a
  NaN row made the line stop and start again. Segments with a non-finite end are now skipped, as
  missing scatter points already were, so the gap counts as no data under the legend.
- **`fa promote` and `fa retire` keep a moved project's config path and baselines in step**: the
  analysis script's `CONFIG_PATH` fallback now follows the config into its new folder (promote renamed
  only the file, so the fallback named `configs/<domain>/exploratory/config_<new>.yaml`, which does not
  exist; retire left the fallback untouched). Both commands also carry the project's rows in
  `docs/baselines/`: the hand-typed-number baseline follows a renamed project, and the hard-coded-literal
  baseline follows its moved files, so `fa claims --check` and `fa lint --hardcoded --check` no longer
  fail after a move that changed no number.
- **The README installs the current release**: at 0.4.0 it still pinned v0.3.1 while the install
  guide said v0.4.0, and the guide's `fa --version` example showed 0.3.1. A test now fails when the
  README and the install guide name a release other than the package's own.
- **`fa init` keeps a `.venv/` (or `venv/`) out of git**: the install guide makes the environment in
  the project folder, and the `.gitignore` did not list it. The guide now says what that folder holds
  (fig-atlas is installed under its `site-packages`, which is expected), and that an AI agent needs a
  release installed this way, not a clone of the source; the MCP setup page's `<python>` example names
  the release environment instead of the development one.

## [0.4.0] — 2026-11-09

Four shapes for upstream bundles — a numeric dot colour, scatter cut-offs, colour and size roles on
a threshold scatter, and an UpSet plot — and two renderer options for the manuscript case study (a
second factor on a violin, the y = x line on a threshold scatter); `go_dot` and `dot_matrix` take
bundles; the CLI no longer fails on a console that cannot encode a report's characters.

### Added

- **`go_dot` and `dot_matrix` take data bundles**: contracts `de_go.go_dot` (term, Gene Ratio,
  Fold Enrichment, Gene Count, FDR) and `core.dot_matrix` (row, column, optional size, colour and
  row group), with the ingest entries for both, so `fa bundle check` and `fa ingest bundle` accept
  the two plot types. The renderers already existed; the contract document gained a section for each
  (`de_go_bundle_contract.md`, `table_bundle_contract.md` and its Korean page).
- **`dot_matrix`: a numeric `color_col`** draws a continuous colour scale with a colourbar
  (`color_cmap`, `color_min`, `color_max`, `colorbar_label`); a text column keeps the category
  legend, and `color_mode` forces either reading.
- **`group_scatter`: `x_cutoffs` / `y_cutoffs`** draw config-driven cut-off lines (colour, style,
  width and opacity from `cutoff_line_*`), for quadrant-style scatters.
- **`threshold_scatter`: `color_col` and `size_col`** colour the points by a category (e.g.
  concordance classes) instead of up / down / ns, and scale the point area by a number (e.g. peak
  count) between `size_min` and `size_max`.
- **`upset`**: a new renderer and the `core.upset` contract (`dataset`, `item`). It counts the
  intersections of a long membership table, draws the largest as bars over a dot matrix, and works
  for more sets than a Venn diagram can show.
- **`violin`: a second factor (`hue_col`)** draws one violin per category and hue value, side by
  side inside the category (e.g. a gene's expression per cell type, split by condition), with
  `hue_order`, `hue_colors` and `hue_labels` and a hue legend. Without `hue_col` the renderer draws
  exactly as before.
- **`threshold_scatter`: `show_identity_line`** draws y = x under the points, for scatters of one
  condition against another (TF footprint activity, condition 1 vs condition 2); colour, style,
  width and opacity from `identity_line_*`.

### Fixed

- **CLI text output on a console that cannot encode a character** (a Unicode minus on a cp949
  Windows console, for one) no longer ends the command with `UnicodeEncodeError`: the text report
  falls back to ASCII for such characters (`-`, `>=`, `x`, ...), and `--json` stays UTF-8.

## [0.3.1] — 2026-11-07

A fix of provenance records; nothing else changes from 0.3.0. Released from the
maintenance branch `release/0.3.x`; the fix is on `main` too.

### Fixed

- **Provenance records every data file a build reads, in any repository folder.** The recorder
  counted a read as an input only under a fixed list of folders (`raw_data`, `outputs`, `configs`,
  `styles`, `docs`, ...), so a file elsewhere -- a snapshot of another repository, a project's own
  `data/` -- was read but not recorded, and `fa status` and `fa impact` could not see it. Now any file
  under the repository counts, except code (`.py`), hidden folders, files at the top of the
  repository, and caches and environments (`__pycache__`, `.fa_cache`, `venv`, `env`,
  `node_modules`, `site`, a `fig-atlas` conda prefix).

## [0.3.0] — 2026-11-04

Panels kept at their printed size in layouts (`size_mm`, `layouts.mm_axes`), one-cell drawing for
scripts that use layouts (`draw_plot`, `layouts.panel_cells`) and a layout tutorial; a `table`
renderer and table pages in the compendium; CI for new project repositories (`fa init`); a
domain-neutral compendium cover; `[error]` for preflight errors.

### Added

- **`fa init` writes a CI workflow** (`.github/workflows/fig-atlas.yml`) with the checks that need no
  data (`fa list`, `fa claims --check`, `fa lint --hardcoded --check`, `fa storyline check` once there
  is a storyline), empty baselines in `docs/baselines/` so they pass from the first commit, and a
  `requirements.txt` pinning the installed fig-atlas (its release tag; `@main` for a development
  version, with a note to pin a tag). Building the figures stays where the data is.
- **`layouts.mm_axes(cell, left, top, width, height)`**: axes set out in millimetres from a cell's
  top-left corner. `layouts.finish` keeps a cell drawn this way at its drawn size and only moves it to
  the cell's corner, so a panel whose size comes from what it shows (an image at printed size, a
  table or a set of examples laid out in mm) states its sizes once, where it is drawn; `size_mm` on
  the same cell is an error.
- **`table` renderer** (`fig_atlas.render("table", ...)`, `fa new renderer --family table`): a classic
  summary table drawn at print size -- three horizontal rules, no vertical rules, no fills -- from a
  DataFrame. Per-column order, headings, format, alignment and width; spanning headings with their own
  partial rule; column widths measured from the content, with each column keeping at least its longest
  word; cells wrapped to `max_lines` and marked when cut; a row limit with a note counting what was
  dropped; title and footnotes. The shipped preset `styles/table_classic.yaml` holds the look as 24
  commented keys. It returns the printed rows with `attrs["height_pt"]`, so a caller laying out pages
  can size its axes to the content. A rendered table is for reading and for slides, not for journal
  submission -- the CSV stays the table of record.

- **Table pages in the compiled storyline compendium**: each `tables:` entry of `storyline.yaml` gets a
  page after the figure pages, drawn with the `table` renderer. A per-table `render:` block takes the
  renderer's params plus `sort_by` / `sort_ascending` (which rows a long table shows first),
  `transpose` (the first column becomes the headings -- for a table of few records and many fields) and
  `orientation`. A table too long for its page shows the rows that fit, measured by drawing them, and a
  note under it gives how many of how many, in which order, and that the rest are in the CSV; a table
  too wide names the columns worth reading off paper in `render.columns` and a second note counts the
  ones left in the CSV. Numeric columns are formatted so one notation runs down each column.
- **Fixed-size panels in layouts** (`figures.cells.<letter>.size_mm: [width, height]`): `layouts.finish`
  places that panel at its cell's top-left corner and keeps its printed size instead of scaling it to
  the cell -- for a diagram drawn in millimetres, a matrix of square cells, or a panel shown at printed
  size. `fa layouts fixed_size` (and the `fa_layouts` MCP tool) describes it; example in
  `examples/layouts/fixed_size/`; `fit_in_cells` takes `(cell, axes, (w_mm, h_mm))` for it.
- **Tutorial: arrange the panels with a layout** (`docs/tutorials/layouts.md`, English and Korean;
  run by CI as written): a three-panel project moved from the even grid to `wide_bottom`, then to a
  `stack` whose second row is split by a `row`; the checks go from 1 error to none.
- **`fig_atlas.bundle_figure.draw_plot(cell, name, block, root, load=None)`**: draws one `plots:`
  block into one cell (of a layout); `draw_plots` now uses it, unchanged.
- **`layouts.panel_cells(lay)`**: every panel's cell by letter, the cells of split cells included,
  so a composed figure is drawn with one loop; `layouts.LAYOUTS` names the five layouts.

### Changed

- **Between releases `main` reports the next version as a development release** (`0.3.0.dev0`
  before this one), so a figure built from an unreleased commit is not recorded as built with the
  last release.
- **The compendium cover is domain-neutral and says only what is true.** Its table heading, fallback
  title and footer no longer use the first study's wording ("Biological Role", an ATAC title,
  "Template Automation Suite"); the notes give the page and content size from the page preset and
  point to the provenance records and the appendix, instead of fixed claims ("A4 ... 184.6 mm",
  "verified 100%"). The footer names the fig-atlas version.
- **`fa preflight` (and `fa build --preflight`) no longer print `[ok]` for a project with errors**:
  it prints `[error]`, and under `preflight.mode: report` says that the errors do not fail the build
  and how to make them (`mode: enforce`). The first-figure tutorial said errors always fail the
  build; it now says when they do.
- **New projects' figure title** (`fa new project`) is "Title of the figure ...": "figure 1" was
  counted as a hand-typed number by `fa claims`.

## [0.2.1] — 2026-11-03

### Fixed

- **`fa layouts`, `fa renderers` and `fa bundle contracts` run outside a project repository.**
  They only describe the installed package, so right after installing -- before `fa init` --
  they now show what fig-atlas can draw and arrange instead of asking for a repository.
  Every other command still needs one.

## [0.2.0] — 2026-11-02

The first release. Install it with
`pip install "git+https://github.com/ibs-CMG-NGS/fig-atlas@v0.2.0"` (no PyPI package yet; see
[docs/howto/install.md](docs/howto/install.md)). It contains the first public tree (0.1.0.dev0, below),
the plot catalog's phase 2 (eight plot types), the layout catalog with composition, and:

- **Install guide** (`docs/howto/install.md`, English and Korean) and a rewritten README install
  section: install a tagged release with pip (with or without Git), pin it in a project
  repository, upgrade, or develop fig-atlas itself.
- **`fa --version`**: the installed version and where the package is imported from.

fig-atlas was developed in a private research repository from July 2026 and used for the figures
of one manuscript before being published as a package. This first public tree contains:

- **Projects and builds**: commented YAML configs as the single source of every visual value
  (parameter schemas for all renderers, `fa param scaffold / explain / sync`, `fa lint`),
  final-size rendering on page presets, figures sized by the journal columns they span
  (`figures.page_columns`, column widths named in the journal presets), `fa build` (analysis → publish → pre-print checks →
  verify), byte-identical rebuilds.
- **Pre-print checks** (`fa build --preflight`, `fa preflight`): 24 checks for overlaps, clipping,
  panel intrusion, print sizes, fonts, resolution, panel tags and colour (colour-vision deficiency,
  colormaps, contrast), with overlays and report / enforce modes.
- **Provenance**: automatic records of the files each figure read, its code, configuration and
  environment; `fa status`, `fa impact`, `fa lineage`, `fa diff-figure`; live numbers in legends
  (`fig_atlas.claims`), statistics tables (`fig_atlas.stats`), Source Data, image adjustment
  records, RO-Crate export (`fa export`).
- **Storyline ledger**: `storyline.yaml`, a generated figure–project registry, numbered revision
  records, compile-time snapshots, diffs and evidence tracing (`fa storyline ...`).
- **Commands for every procedure**: `fa init`, `fa new project | renderer`, `fa bundle check`,
  `fa ingest bundle` (Case B), `fa promote`, `fa retire`; dry-run diffs, JSON output, idempotent.
- **AI agents**: `fa mcp` serves the commands as MCP tools; checked with the CLI, opencode and
  Antigravity giving identical files.
- **Domain-neutral core and packs**: plug-in entry points for renderers, contracts, ingest maps,
  recipes and commands; an omics pack; an image panel; generic line-with-band and
  effect-vs-significance shapes.
- **Plot families**: every renderer declares the family its shape belongs to (`FAMILY` next to its
  `SCHEMA`; `fig_atlas/family.py` -- column, xy, grouped, survival, parts of a whole, multiple
  variables, diagnostic, image, schematic, field), a plot type inherits the family of the renderer
  that draws it, the gallery groups its examples and renderer pictures by family, and
  `fa renderers` / `fa new renderer --family` show and set it.
- **Results are data, not renderer code** (`docs/decisions/0007`): a renderer draws the numbers a
  figure prints and does not compute them. `group_scatter` prints its Pearson r and P from the
  `r_col` / `p_col` columns the analysis script writes (the gallery example carries them); the old
  in-renderer calculation runs with a deprecation warning until card E-04 removes it, and
  `tests/test_renderer_purity.py` fails when a renderer starts computing a printed result. The
  how-to page `docs/howto/analysis_recipes.md` gives the six recipes a catalog panel needs (paired
  test, post-hoc, correlation/regression, ROC/AUC, curve fit, contingency), and the project analysis
  template carries a commented case.

### Added — plot types (plans/PLAN_PLOT_CATALOG.md; 0.2.0.dev1)

- **PC-01 `paired_plot`** (column): before and after -- one line per subject across conditions,
  optional mean or median -- a line joining the conditions or a bar per condition behind the subjects,
  with SD, SEM or 95% CI error bars --, groups side by side, lines coloured by group or by direction, and a
  bracket per group from a P value column the analysis writes (`pvalue_col`).
- **PC-02 `grouped_bar`** (grouped): two factors -- a bar per group within each category (mean or
  median, SD, SEM or 95% CI error bar, replicates on top), interleaved or separated, and brackets
  against `control_group` from the P values a post-hoc test in the analysis writes (`pvalue_col`).
- **PC-03 `correlation_scatter`** (xy): two variables -- points by group, a regression line and its
  band from fit rows the analysis writes (`fit_x_col`, `fit_y_col`, `band_lower_col`,
  `band_upper_col`), and r and P per group from columns (`r_col`, `p_col`).
- **PC-04 `raincloud`** (column): per category a half violin, a box and every value as a point,
  horizontal or vertical, and brackets against `control_category` from a P value column (`pvalue_col`).
- **PC-05 `column_scatter`** (column): the values of each category as points -- swarm (no overlap),
  jitter or aligned -- with a mean or median line and SD, SEM, 95% CI or IQR error bars, and brackets
  against `control_category` from `pvalue_col`.
- **PC-06 `roc_curve`** (diagnostic): one ROC curve per marker from fpr/tpr columns, the chance line,
  each curve's AUC and its interval in the legend (`auc_col`, `auc_low_col`, `auc_high_col`) and an
  operating point the analysis picked (`operating_point_col`).
- **PC-07 `bland_altman`** (diagnostic): agreement of two methods -- each sample's difference (or
  percent difference) against its mean, the bias and the limits of agreement from columns the
  analysis writes (`bias_col`, `loa_low_col`, `loa_high_col`), labelled at the right edge.
- **PC-08 `correlation_matrix`** (multivariate): a lower, upper or full triangle of cells coloured by r
  -- squares, or circles with area following |r| -- from a long table of pairs the analysis writes,
  r and stars in the cells, blank cells above a P cut-off (`hide_above_p`), and a colourbar.

### Added — layouts (plans/PLAN_LAYOUT_CATALOG.md)

- **`fig_atlas.layouts`**: tested arrangements of panels for figures a layout script draws --
  `wide_bottom` (panels over one full-width panel), `stack`, `grid` (the cells `draw_plots` makes),
  `matrix` (a wall of small panels) and `row` -- each turning the `figures:` block into named cells,
  and `layouts.finish` to fit the panels into their cells and place the panel letters. Gaps
  (`wspace`, `hspace`) are real separators here; a SubFigure ignores them in a GridSpec.
- **Layout examples and catalog page**: `examples/layouts/<name>/` (commented `config.yaml` and a
  short `script.py`), pictures and `docs/reference/layouts.md` generated by `fa reference`.
- **Guide**: chapters 07-13 renumbered to 08-14 to make room for the layouts chapter.
- **Guide chapter 7, "Arranging panels: layouts"** (English and Korean), linked from chapters 6, 8 and 12.
- **`fa layouts [NAME]` and the `fa_layouts` MCP tool**: the layouts, one line each, or one in full (ASCII
  shape, call, usage, `figures:` keys); `fa layouts composition` for a layout inside a cell. Read from
  the layout docstrings (`fig_atlas.layouts._catalog`), which a test holds to the example configs.
- **`width_ratios` / `height_ratios` on `layouts.grid` and `layouts.matrix`**, as arguments or from
  `figures.grid` / `figures.matrix`; equal by default, so the cells `draw_plots` makes are unchanged.
- **Composition: a layout inside a cell of another.** Call a layout on a cell instead of the figure
  (`layouts.row(lay.cells["b"], fcfg, letters=("b", "c", "d"))`) to split that cell; `layouts.finish`,
  called once on the outer layout, fits the inner panels and lines their letters up with the rest.
  The inner layout's values sit under the cell's letter (`figures.cells.<letter>`); two levels at
  most. Example `examples/layouts/compose/` and a "Composition" section on the layout catalog page.
  Cells split alike in one column (or row) share their inner tag lines, so letters stay aligned
  when a panel cannot fill its cell (found redrawing a real figure with layouts).
- **`scripts/layout_coverage.py --repo <project repository>`**: reads the projects' analysis scripts
  without running them and names the layout that draws each one's arrangement, or why none does
  (manual placement, a grid laid over another, a shape computed at run time, ...), with the lines
  of layout code before and with the layout, and how many more a layout inside a cell of another
  (composition), `ratios` on `grid`/`matrix`, or an align/overlay helper would reach; `--csv` writes
  one row per script.
- **Documentation**: a guide for researchers, tutorials run as tests (Case A, B and C worked
  examples among them), how-to guides, generated reference pages and a renderer gallery, design
  decision records, a documentation site (MkDocs) in English with a Korean version of every page
  (`/ko/`; docs/decisions/0006, kept in step by tests/test_docs_i18n.py).

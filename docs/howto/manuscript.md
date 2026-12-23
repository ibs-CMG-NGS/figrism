# Check a manuscript against its figures

A manuscript refers to its figures all the time: a count from Fig. 1b, a panel, a reference. When a figure is
rebuilt, renumbered or retired, those references go out of date and nothing in the text shows it.
`figrism manuscript check` looks each one up. `figrism manuscript preview` writes a copy with the numbers filled in.

The commands check **references, not prose**. What a result means, and whether a sentence stays within the figure's
`claim_boundary`, is for the author to judge.

## Write the text

Keep the manuscript as Markdown files in `docs/manuscripts/<topic>/`, where `<topic>` is the name of its storyline:

```
docs/manuscripts/dose-study/
  outline_results.md
  02_results/R01_response.md
  references.bib
  00_topics/              # notes on the literature: not checked
```

Refer to results the way a figure legend does:

```markdown
The treatment raised {n_up:,} genes (Fig. 1b), as reported before [@lee2020].
```

- `{n_up:,}` is a number an analysis script recorded with `figrism.claims.record`. The part after the colon is a Python
  format: `{share:.0%}`, `{p:.2g}`. A table can record numbers too (see below).
- `Fig. 1b`, `Figs. 1–3`, `Supplementary Fig. S1a, b` and `Table 1` are looked up in the storyline, and panel letters in
  the figure's spec (its notes that start with `Panel b: ...`).
- `[@lee2020]` is a key in `references.bib`.

## Record the numbers of a table

A number that only a table states is recorded by the script that writes the table:

```python
from figrism import claims

claims.record("n_lines", len(rows), source="rows of the table")
out.to_csv(path, index=False)
claims.save_table(path)
```

`save_table` writes `<table>.claims.json` beside the CSV, with the table's checksum. The check reads it for every table
the storyline lists under `tables:` with its `file:`. A table without this file is fine; its numbers are not known.

## Check it

```bash
figrism manuscript check dose-study
```

| Finding | Level | What to do |
|---|---|---|
| `claim-missing` | error | No figure or table of the storyline records this number: the name is misspelt, or its figure was retired |
| `claim-conflict` | error | Two figures or tables record different values under one name: rename one |
| `table-claims-stale` | error | The table changed after its numbers were recorded: run its generator again |
| `claim-format` | error | The format does not fit the value |
| `claim-unformatted` | warning | The number would print with all its decimals: add a format |
| `figure-missing`, `table-missing`, `panel-missing` | error | The text cites something the storyline does not have |
| `reference-missing`, `reference-duplicate`, `reference-open` | error | A key is not in the `.bib` file, is there twice, or is still unverified in a file marked `verified` or `locked` |
| `forbidden-text` | error | Text that must not be published (see below) |
| `figure-project`, `front-matter` | error | A storyline figure has no project, or a file's front matter is not valid YAML |
| `figure-not-built` | warning | The figure has no build record here, so its numbers are unknown: build it |
| `figure-uncited`, `table-uncited` | warning | It is in the storyline but the text never cites it |
| `panel-uncited` | info | A panel is never cited by its letter |

The command ends with exit code 1 when there is an error. `--numbers` lists the numbers typed by hand that look like
results; the sort is heuristic. `--json` gives the report to a script.

The numbers come from the last build of each figure and the last run of each table's script. `figrism status` says whether a build is out of date.

Working notes in a manuscript file, such as a record of old figure numbers, can be left out of the check:

```markdown
<!-- check: off -->
This was Fig. 7 before the merge.
<!-- check: on -->
```

Front matter, comments, code blocks and `inline code` are never checked as text.

## Read it with the numbers filled in

```bash
figrism manuscript preview dose-study
```

This writes a copy to `outputs/manuscripts/dose-study/preview/`. A number without a value is marked in bold.
`claims.csv` beside it lists every number with the figures and tables that recorded it. Edit the manuscript, never the preview.

## Settings

No settings are needed when the folder has the storyline's name and the layout above. Otherwise, add a
`manuscript.yaml` to the folder:

```yaml
storyline: dose-study                 # docs/storylines/<name>/storyline.yaml
files: ["manuscript.md"]              # the text, in reading order (default: outline*.md, then 01_*/ to 99_*/)
bibliography: references.bib          # relative to this folder
forbidden:                            # regular expressions that must not appear in the text
  - pattern: 'M-\d{4}'
    why: "internal animal ID; name the group instead"
```

A manuscript kept elsewhere in the repository is named by its folder: `figrism manuscript check docs/paper`.

AI agents connected over [MCP](ai_agents.md) have the same commands as `figrism_manuscript_check` and
`figrism_manuscript_preview`.

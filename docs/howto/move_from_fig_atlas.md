# Move from fig-atlas

Figrism was called fig-atlas up to version 0.4.x. Your project repository keeps working as it is:
the old names are understood until 1.0, and the figures come out the same. Only the installation
needs care.

## 1. Install Figrism

Both packages contain a folder `fig_atlas` and a command `fa`. If you install Figrism over
fig-atlas and remove fig-atlas later, that folder and the command go with it. So make a new environment
([Install Figrism](install.md)), or remove the old package first:

```bash
pip uninstall fig-atlas
pip install figrism
figrism --version
```

If `fa` or `import fig_atlas` is missing afterwards, the two were installed over each other: run
the `pip install` line again with `--force-reinstall --no-deps`.

## 2. Change the pin

In your repository's `requirements.txt`, the name and the address both change:

```text
figrism==0.5.4
```

A pin to a release up to `v0.4.1` keeps the name `fig-atlas`. GitHub forwards the old repository
address, so it still installs.

## 3. Look for code that compares names

The old names cannot help code that treats a module's name as text. This line counted 25 renderers
before and counts 0 now, without an error:

```python
sum(row["source"].startswith("fig_atlas_omics") for row in rows)
```

Search your scripts for `"fig_atlas` and `"fa_` inside quotes, and write `figrism` and `figrism_`
there. Then rebuild, and compare the numbers in the legends with the last build:

```bash
figrism build --all --preflight
figrism diff-figure <project>
```

## 4. Change the rest when it suits you

| Before | Now | If you leave it |
|---|---|---|
| `fa build` | `figrism build` | works until 1.0, with a one-line notice |
| `from fig_atlas import ...`, `fig_atlas_omics` | `from figrism import ...`, `figrism_omics` | works until 1.0, with a `DeprecationWarning` |
| `renderer: "fig_atlas.renderers:render_violin"` in a config | `renderer: "figrism.renderers:render_violin"` | works until 1.0 |
| the marker file `.fig-atlas` | `.figrism` | works until 1.0; scripts that look for the file by name must change with it |
| `# fa: allow-literal`, the axes mark `fa-allow:<name>` | `# figrism: allow-literal`, `figrism-allow:<name>` | works until 1.0 |
| `FA_ROOT`, `FA_SCHEMA` | `FIGRISM_ROOT`, `FIGRISM_SCHEMA` | works until 1.0 |
| entry-point groups `fig_atlas.renderers`, ... of your own pack | `figrism.renderers`, ... | works until 1.0 |

Labels drawn in a figure that name a command get five letters longer. Look at such a figure after
changing it: a label can run out of its box without a check reporting it.

## 5. AI agents

The MCP tools are called `figrism_build`, `figrism_list` and so on. Change `fig_atlas` to `figrism` in the
agent's server settings ([Connect AI agents](ai_agents.md)). If you had allowed single tools, such
as `fa_build`, allow them again under the new names; a call by an old name is still answered.

## What does not change

Provenance records and storyline revisions keep their format, so `figrism status`,
`figrism lineage` and `figrism diff-figure` read the records fig-atlas wrote. Figures rebuilt with
the same data and config are the same files.

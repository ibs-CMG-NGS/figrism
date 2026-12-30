---
title: Appendix C. Commands on one page
audience: researchers who use a terminal
reviewed: 2026-10-14
---

# Appendix C. Commands on one page

Everything you can ask an AI to do can also be done with the commands below. Use them in a terminal (Command Prompt or PowerShell on Windows, Terminal on macOS and Linux, or the terminal inside an editor) while in the repository folder. First switch the environment on (`conda activate figrism`, from any folder).

- Every command explains itself with `figrism --help` and `figrism <command> --help`.
- Add `--dry-run` to a command that changes files and it **only shows what would change, writing nothing.**
- Add `--json` and the result comes in a format for programs (the way an AI uses it).

## Projects and data

| You want to | Command | Chapter |
|---|---|---|
| Create a project | `figrism new project name --domain lab --category exploratory` | 4 |
| Check a bundle | `figrism bundle check bundle-folder` | 3 |
| See the kinds of figure and their contracts | `figrism bundle contracts` | 3 |
| Attach a bundle as a panel (+ build) | `figrism ingest bundle bundle-folder --project name` | 4 |
| List projects | `figrism list` | — |
| See the names of figures that can be drawn | `figrism renderers` | — |
| See the panel arrangements (layouts), or one in full | `figrism layouts` / `figrism layouts stack` | — |

## Building and checking

| You want to | Command | Chapter |
|---|---|---|
| Build | `figrism build name` | 4 |
| Build + preflight | `figrism build name --preflight` | 8 |
| Verify only | `figrism verify name` | 8 |
| See where a config value comes from | `figrism param explain name plots.panel.key` | 6 |
| Write into the config the keys a build took from defaults | `figrism param sync name` (preview) → `--apply` | 6 |
| Find unused config keys and typos | `figrism lint name` | 6 |
| Find hand-typed numbers | `figrism claims name --list` | 9 |
| Find random numbers and figures without raw data | `figrism audit` | 10 |
| Check a manuscript against its figures | `figrism manuscript check name` | |
| Audit printed sizes | `figrism audit-print` | 7 |

## Provenance and freshness

| You want to | Command | Chapter |
|---|---|---|
| Find stale figures | `figrism status` | 10 |
| Figures that use this file | `figrism impact file-path` | 10 |
| A figure's sources | `figrism lineage name` | 10 |
| What changed since a snapshot | `figrism diff-figure name` | 10 |
| A package for submission (RO-Crate zip) | `figrism export name --zip` | 7 |

## A paper's life and the storyline

| You want to | Command | Chapter |
|---|---|---|
| Promote | `figrism promote name --figure 2 --slug short-name` | 11 |
| Retire | `figrism retire name` | 11 |
| Rewrite the mapping table | `figrism storyline registry` | 11 |
| Check the storyline's consistency | `figrism storyline check` | 11 |
| Draft what changed | `figrism storyline diff --draft` | 11 |
| Sync the revision records | `figrism storyline revisions --sync` | 11 |
| Compendium PDF (strict; also saves this point's snapshot) | `figrism storyline compile --strict` | 11 |
| Save the record of what changed | `figrism storyline diff --write` | 11 |
| List the saved snapshots | `figrism storyline snapshots` | 11 |
| Trace a figure's evidence | `figrism storyline evidence "Main Figure 3"` | 11 |

## For people who build things

| You want to | Command |
|---|---|
| Start a new kind of figure (a renderer) | `figrism new renderer name --plot-type kind` |
| Check for numbers typed into code | `figrism lint --hardcoded` |
| Offer the tools to an AI assistant | `figrism mcp` ([how to connect](../howto/ai_agents.md)) |

Run `figrism new renderer` in a research repository and the renderer is made in that repository's `renderers/` folder. Without installing or changing the package, `figrism renderers`, `figrism ingest bundle` and `figrism build` find that renderer, and the provenance record keeps its file too. If the shape would serve other research as well (bars, lines, scatter, heatmaps), consider moving it into the Figrism core later.

---
Previous: [Appendix B. Questions and troubleshooting](92-faq.md) · Next: [Appendix D. Further reading](94-reading.md)

---
title: 10. Transparency in numbers, statistics and images
audience: researchers (no programming experience needed)
reviewed: 2026-10-14
---

# 10. Transparency in numbers, statistics and images

> **Has this ever happened to you?**
> - After a reanalysis the figure showed the new data, but the legend's "n = 1,212" was still the old number.
> - A reviewer asked "Which test are the stars from, and did you correct for multiple testing?"
> - A journal asked how the brightness of microscope images had been adjusted.

**The key idea:** the **numbers, stars and image adjustments** in a figure all come from the data and the settings automatically, and are recorded. Nothing is typed by hand or adjusted separately. That is how figure and legend stay in agreement when the data change, and how you can show the basis for any answer.

## Live numbers

Result numbers in a figure's title or panel notes (counts, percentages, statistics) are **not typed by hand**.

| A hand-typed number | A live number |
|---|---|
| `"... 1,240 concordant genes ..."` | `"... {n_concordant:,} concordant genes ..."` |
| When the data change, it stays and becomes wrong. | The value the analysis computed is filled in at the build. When the data change, it changes too. |

- The analysis script records the value (`claims.record("n_concordant", n)`), and the legend writes its name in braces.
- If a legend names a value that was not recorded, verify fails (chapter 9).
- Thresholds (`P < 0.05`), other figure numbers and design values (times, doses) may be typed by hand: they are the design, not the results.
- If hand-typed result numbers increase, CI (the repository's automatic checks) stops it.

💬 **Ask an AI:** "Find hand-typed numbers in Figure 2's legend and have the analysis record them instead."

## The statistics table behind the stars

A figure that draws stars (`*`, `**`) or comparison brackets follows these steps.

1. **Write in the config** which test to use (e.g. Welch's t-test), whether to correct for multiple testing (e.g. Benjamini–Hochberg), and the star thresholds (e.g. `* P < 0.05`).
2. The build runs the tests as set and saves a **test table** (comparison, n, statistic, P, adjusted P, stars) next to the figure.
3. The legend's sentence on the star thresholds is filled in from the config too. Change the config and the stars, the table and the legend change together.
4. Without a test table, verify fails.

So to "which test did you use?", you show the `figure_NN_statistics/` folder of the results.

> Which test and correction are right is **for you to decide**. The tool computes and records what you set.

## Values shown (Source Data)

Some journals ask for the values actually plotted in each figure as tables (Source Data). If the analysis registers the values each panel draws, the build exports them per panel to `figure_NN_source_data/`. They are not the raw data but **exactly the values on the figure**.

## Microscope, blot and gel images

Images go in **as their original files, and adjustments are made in the settings when the figure is drawn**.

| Not this | But this |
|---|---|
| Putting in a copy with adjusted brightness and contrast | Writing, per channel, the display range in the config (which values show as black and as full brightness) |
| Putting in a cropped copy | Writing the region to crop (pixel coordinates) in the config |
| Drawing a scale bar by hand on the figure | Writing the pixel size (µm) in the note: an exact scale bar is drawn automatically |

The build records the original files' fingerprints, the cropped region, the display range and colour per channel in the "Images" part of the README (chapter 8). If an original file changes, verify fails.

A nonlinear brightness adjustment (gamma ≠ 1) makes verify warn. Gamma adjustment is allowed, but under journals' image integrity rules **the legend must say so**.

A worked example: [the microscopy tutorial](../tutorials/imaging_figure.md)

## Where the values come from

`figrism audit` looks behind the figures. It reads the scripts without running them and looks at what each build read, and it lists what needs an explanation.

| What it finds | Why it matters | What to do |
|---|---|---|
| Random numbers without a seed | The figure changes at every build | Give the generator a seed from the config |
| A call that draws random numbers | Fine for spreading points sideways, a bootstrap or a permutation test; wrong where measured values belong | Write what they are for beside the call |
| A figure that read no data, or none from `raw_data/` | Its values may be typed into the script | Bring the data in as a bundle, or write why there are none |

The reason for a random number is a comment on the same line:

```python
x = k + rng.uniform(-w, w, n)   # figrism: allow-rng jitter on the x axis; the values are not touched
```

The reason for a figure without raw data goes into its config:

```yaml
audit:
  allow:
    no_data_input: "schematic; no data"
```

- Every call needs its own reason, so a placeholder added later to a script that is already explained is still listed.
- **A finding is a question, not an accusation**, and an empty list is no proof. The audit cannot see a value typed into a script or a data file made elsewhere, and it does not judge whether a reason is true.

💬 **Ask an AI:** "Run the audit and show me each finding with its line. I will tell you the reasons."

⌨ **Command:** `figrism audit`

## Good to know

The rules of this chapter are not paperwork. They let you **answer from the record** to reviewers' questions, journals' requests for material and any suspicion of misconduct. You do not have to rely on remembering "how did I do that back then".

---
Previous: [9. Reading the check results](09-checks.md) · Next: [11. When the data change](11-freshness.md)

# Install Figrism

Figrism is a Python package with a command-line tool, `figrism`. Most people install a **release** into
the environment they use for their figures, and keep their figures in a separate *project
repository* (made with `figrism init`). Only people who change Figrism itself need a copy of its source
(the last section).

Releases are on [PyPI](https://pypi.org/project/figrism/), so `pip install figrism` installs the newest one.

## What you need

| | |
|---|---|
| Python | 3.10 or newer (the tests run on 3.12), on Windows, macOS or Linux |
| An environment | conda (Miniconda, Anaconda) or Python's own `venv`; one environment per research project is easiest to keep reproducible |
| Git | not needed to install a release; only to install from GitHub or to change Figrism itself |
| Fonts | the journal presets use Arial: Windows and macOS have it; on Linux install it (e.g. `ttf-mscorefonts-installer`), or the checks report the substituted font |

## Install a release

With conda:

```bash
conda create -n figures python=3.12
conda activate figures
pip install figrism
```

With `venv`:

```bash
python -m venv .venv
.venv\Scripts\activate                 # Windows (PowerShell or cmd)
source .venv/bin/activate              # macOS, Linux
pip install figrism
```

Run these in the folder you work in, usually your project repository. `python -m venv .venv`
makes a folder `.venv` that holds a Python of its own, and pip installs Figrism inside it, under
`.venv\Lib\site-packages\figrism` (`.venv/lib/python3.12/site-packages/figrism` on macOS and
Linux). That is expected: it is the installed package, not a copy to edit. Leave the folder alone
and keep it out of git (the `.gitignore` that `figrism init` writes does); to start over, delete it and
run the commands again. Activate it in every new terminal before you run `figrism`.

For a particular release, name its version: `pip install figrism==0.5.4`. What each release changed is on the
[releases page](https://github.com/ibs-CMG-NGS/figrism/releases). Releases before 0.5.3 are not on PyPI;
install those, or a version that is not released yet, from GitHub (needs Git):

```bash
pip install "git+https://github.com/ibs-CMG-NGS/figrism@v0.5.4"
```

Optional parts are named in brackets: `workflow` (Snakemake), `docs` (to build this documentation
site), `test` (pytest).

```bash
pip install "figrism[workflow]"
```

## Check the installation

```bash
figrism --version
figrism --help
```

`figrism --version` prints the version and the folder the package is imported from, for example
`figrism 0.5.4 (.../site-packages)`. `figrism renderers` and `figrism layouts` show what it can draw and arrange, even before you make a project repository. Then make a project repository and a first figure:
[Tutorial: first figure](../tutorials/first_figure.md).

## Pin the version in your project repository

Write the release into a `requirements.txt` at the top of your project repository, so anyone
(a co-author, a reviewer, you in two years) installs the same Figrism:

```text
figrism==0.5.4
```

```bash
pip install -r requirements.txt
```

`pip freeze` shows the exact version that was installed. Each figure's provenance record also keeps
the code it was built with.

## Upgrade

Coming from fig-atlas, the name up to 0.4.x: do not install over it. Follow
[Move from fig-atlas](move_from_fig_atlas.md).

Read the [changelog](https://github.com/ibs-CMG-NGS/figrism/blob/main/CHANGELOG.md) for the new
release, change the version in `requirements.txt`, and install again:

```bash
pip install --upgrade -r requirements.txt
figrism --version
figrism build --all --preflight
```

Rebuild and look at the figures before you send them on: a new release can change defaults, and
the checks report what moved.

## Working with an AI agent

Install a release as above; the agent does not need the Figrism source. It works in your project
repository, where `figrism init` writes the rules it reads (`AGENTS.md`, and `CLAUDE.md` for Claude
Code), and runs the installed `figrism` commands, in a shell or as MCP tools
([Connect AI agents](ai_agents.md)). `figrism <command> --help` and these pages answer what the rules
leave open. Clone Figrism only when you, or the agent, are to change Figrism itself, and keep
the clone in a folder of its own beside the project repository, not inside it, so `figrism` in the
project still runs the release (see the last table).

## Develop Figrism itself

To change Figrism, work on a copy of its source, installed *editable* so your edits take effect
at once:

```bash
git clone https://github.com/ibs-CMG-NGS/figrism
cd figrism
pip install -r requirements.txt
pip install -e ".[docs,test]"
```

Or `conda env create -f environment.yml`, which makes the environment `figrism` with the package
installed editable. Run the tests with `python -m pytest`.

## When something goes wrong

| Problem | Cause and fix |
|---|---|
| `figrism: command not found` (`'figrism' is not recognized` on Windows) | The environment is not active: `conda activate figures` (or activate the `venv`). `python -m figrism` works the same as `figrism`. |
| `git: command not found` during the install | Install from PyPI (`pip install figrism`), which does not need Git, or install Git. |
| `figrism --version` shows a folder you did not expect | Python found another copy of Figrism, often because you ran it inside a Figrism source folder. Run `figrism` from your project repository. |
| On Windows, a DLL error when you run the environment's `python.exe` directly | Activate the environment first; it puts the libraries (`Library\bin`) on the path. |
| The checks report a substituted font | Install Arial (Linux), or use a preset with a font you have. |

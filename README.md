# Ophelia: data pipeline for eCO2R experiments

Combines the potentiostat, GC, LC, flow, temperature and pressure data, calculates Faradaic efficiencies, and plots a summary.

## Installation

Install [uv](https://docs.astral.sh/uv/), then:

```
git clone https://github.com/empaeconversion/ophelia.git
cd ophelia
uv sync
```

## Usage

1. Put each experiment in its own subfolder of `Data/`.
2. Open `Run.ipynb` in VS Code and select this repository's `.venv` as the kernel.
3. Run all cells. Results are written to `Output/`.

File naming conventions and options are described in `Run.ipynb`. Run on a computer set to Swiss time, as some timestamps are read as local time.

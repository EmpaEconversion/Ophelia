# Ophelia: data pipeline for eCO2R experiments

Combines the potentiostat, GC, LC, flow, temperature and pressure data, calculates Faradaic efficiencies, and plots a summary.

## Installation

Install [uv](https://docs.astral.sh/uv/), then:

```
git clone https://github.com/empaeconversion/ophelia.git
cd ophelia
uv sync
```

## Using the python package

```python
from ophelia import analyse

results = analyse("path/to/my/experiment")
```
The results is a dictionary with reactor number as the key (0 if unknown) and a
results object as the value. The results object contains dataframes and some
metadata.

E.g. to plot:
```python
from ophelia.plot import plot_gc
import matplotlib.pyplot as plt

for reactor, result in results.items():
    fig = plot_gc(result)
    fig.savefig(f"gc{reactor}.png")
```

Or e.g. to view individual dataframes for reactor 3:
```python
gc_df = results[3].gc  # polars dataframe
gc_df = results[3].gc.to_pandas()  # if you prefer pandas dataframes
```
Dataframes are `ec`, `gc`, `flow`, `lc`, `resistance`, `pressure`, `temperature`.


## Using on Renku

Open `run.ipynb` and follow the instructions: upload your data, change `data_path` if needed, and run the cells.


## Using the old version

Clone and install the v0.1.0 tag.

```
git clone --branch v0.1.0 https://github.com/empaeconversion/ophelia.git
cd ophelia
uv sync
```

You can also install the original 2025 version and install with pip. You likely need to manually pick the right yadg, dgbowl-schemas, and dgpost versions manually.
```
git clone --branch v0.0.0 https://github.com/empaeconversion/ophelia.git
cd ophelia
pip install -r requirements.txt
```

# Installation

## Requirements

- Python 3.11 or later. Verdhop reads scenario files with `tomllib`, which came with Python 3.11.
- The packages listed in `pyproject.toml`: NumPy, pandas, PyArrow, SciPy and Numba. pip installs them.

The studies in `studies/` were run with Python 3.14.11 on Windows 11. `results/slot-accuracy/machine.csv` records that machine and the package versions.

## Install from a clone

Verdhop is not yet on PyPI. Clone the repository and install it in a virtual environment, from the repository root.

On Windows (Command Prompt):

```
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[test]"
```

On Linux and macOS:

```
python -m venv .venv
source .venv/bin/activate
pip install -e ".[test]"
```

The `-e` flag installs the package in editable mode, so changes to the code take effect without a new install. The install also adds the `verdhop` command (see [command-line.md](command-line.md)).

## Run the tests

```
pytest
```

The tests need no data outside the repository.

## Optional groups

| Group | Installs | Needed for |
|---|---|---|
| `test` | pytest | the tests |
| `verify` | leafsim 0.4.2 | `studies/verification/leaf_check.py`, the cross-check with the LEAF simulator |
| `figures` | matplotlib 3.7 or later | the figure scripts of the studies (`make_figure.py`, `make_inputs_figure.py`) |

Install several at once, for example `pip install -e ".[test,verify,figures]"`.

## Input data

### In the repository

`inputs/host-types.csv` and `inputs/specpower-curves.csv` describe two host types from published SPECpower_ssj2008 results:

| Host type | Server | SPECpower result |
|---|---|---|
| `edge` | Dell PowerEdge XR8620T, 1 x Intel Xeon Gold 6433N, 32 cores | power_ssj2008-20240716-01419 |
| `cloud` | HPE ProLiant DL380 Gen11, 2 x Intel Xeon Gold 6438Y+, 64 cores | power_ssj2008-20230606-01274 |

[scenario-file.md](scenario-file.md) gives the layout of these files, so that other host types can be added.

### Not in the repository

Two data sets come from other projects and stay out of Git. The folder `data/` is ignored by Git and is the usual place for them.

**CarbonCast lifecycle carbon intensity.** The files `<REGION>_lifecycle_emissions.csv` from [github.com/carbonfirst/CarbonCast](https://github.com/carbonfirst/CarbonCast), folder `data/<REGION>/` (Apache-2.0 licence). The studies use DE, ES, NL, PL and SE at commit 12d6989beb30d2d1a48ea8ef8c0c83745d4dac9d and read them from `data/carboncast/`. `studies/slot-accuracy/inputs/SOURCES.md` gives the details and the check that the files match that commit.

**Azure Functions 2019 trace.** Download [azurefunctions_dataset2019](https://github.com/Azure/AzurePublicDataset/releases/download/dataset-functions-2019/azurefunctions_dataset2019_azurefunctions-dataset2019.tar.xz) from the Azure Public Dataset, extract it (for example to `data/raw/azure-functions-2019/`) and prepare the days you need once:

```
verdhop prepare-azure --trace-dir data/raw/azure-functions-2019 --days 1 --out-dir data/azure-functions-2019
```

This writes one pair of Parquet files per day and a summary of what was kept (see [command-line.md](command-line.md)). A scenario file then points its `[workload]` section at the output folder.

Example E1 and the tests need neither data set. Examples E2 and E3 and the studies need the CarbonCast files; E2 and the slot accuracy study also need day 1 of the trace.

## Notes

- The compiled engine is built by Numba on its first use in a new environment and kept in `__pycache__` folders. If you move or rename the package folder, delete those folders, or the stale cache can fail to load.
- The exact solver uses HiGHS through SciPy. HiGHS can print lines such as `HighsMipSolverData::transformNewIntegerFeasibleSolution` while it works; they do not stop the run.
- Every input is checked when it is read. An error names the file, section or key at fault, and the `verdhop` command then exits with status 1.

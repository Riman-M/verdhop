# Contributing

Reports of errors and questions are welcome as GitHub issues. Please give the verdhop version, the Python version, the command or code you ran, and the scenario file if you can share it.

## Changes to the code

1. Install with the test group: `pip install -e ".[test]"`.
2. Make the change and add a test for it under `tests/`.
3. Run `pytest`; every test must pass.
4. If the change adds, removes or renames a scenario key, a command option or an output column, update the page under `docs/` that lists it. `tests/test_docs.py` fails until the two agree.

A new placement policy can be written and run without changing verdhop; see [docs/policies.md](docs/policies.md). A new built-in policy also needs a compiled version in `verdhop/fast.py` that gives the same placements as the plain Python version.

## Results

The files under `results/` come from the studies under `studies/`. Each study's `PLAN.md` was written before its runs and records every later change. Results are changed only by running the study's scripts again, never by hand.

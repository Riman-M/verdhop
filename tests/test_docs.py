"""The documentation against the code it describes.

docs/scenario-file.md must list exactly the keys that verdhop.config and
verdhop.workload accept, with the same required and optional keys, and name
every allowed value of role, hosts, source and model. The other pages must
name every command, policy and output column, their Python examples must
run, and their links must point to files that exist.
"""

import ast
import re
from collections import Counter
import runpy
import tomllib
from pathlib import Path

import pytest

from verdhop import cli, config, policies, workload

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
PAGES = [ROOT / "README.md", ROOT / "CHANGELOG.md", ROOT / "CONTRIBUTING.md", *sorted(DOCS.glob("*.md"))]


def _strings(node, module):
    """String values of a tuple literal, or of a module constant named in the call."""
    if isinstance(node, ast.Name):
        return tuple(getattr(module, node.id))
    if isinstance(node, (ast.Tuple, ast.List)):
        return tuple(e.value for e in node.elts)
    raise AssertionError(f"cannot read the keys of {ast.dump(node)}")


def _key_sets_in_code():
    """One set of (key, required) per _keys call in config.py and workload.py."""
    out = []
    # config._keys(table, where, required, optional); workload._keys(table, required, optional)
    for module, first in ((config, 2), (workload, 1)):
        tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "_keys":
                args = node.args
                required = _strings(args[first], module)
                optional = _strings(args[first + 1], module) if len(args) > first + 1 else ()
                out.append(frozenset({(k, True) for k in required} | {(k, False) for k in optional}))
    return out


def _compared_values(name):
    """Every string that config.py or workload.py compares a variable called name with."""
    values = set()
    for module in (config, workload):
        tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (isinstance(node, ast.Compare) and isinstance(node.left, ast.Name)
                    and node.left.id == name):
                values |= {c.value for c in node.comparators
                           if isinstance(c, ast.Constant) and isinstance(c.value, str)}
    return values


def _key_tables(text):
    """One set of (key, required) per table in the page whose header starts with Key."""
    tables, rows, inside = [], None, False
    for line in text.splitlines():
        if line.startswith("| Key |"):
            rows, inside = set(), True
            continue
        if inside and line.startswith("|---"):
            continue
        if inside and line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            key = re.fullmatch(r"`([^`]+)`", cells[0])
            assert key, f"key cell not in backticks: {line}"
            assert cells[2] in ("yes", "no"), f"required must be yes or no: {line}"
            rows.add((key.group(1), cells[2] == "yes"))
            continue
        if inside:
            tables.append(frozenset(rows))
            inside = False
    if inside:
        tables.append(frozenset(rows))
    return tables


def test_scenario_reference_lists_exactly_the_keys_the_code_accepts():
    docs = Counter(_key_tables((DOCS / "scenario-file.md").read_text(encoding="utf-8")))
    code = Counter(_key_sets_in_code())
    assert docs == code, (
        f"in the reference only: {[sorted(t) for t in docs - code]}; "
        f"in the code only: {[sorted(t) for t in code - docs]}")


def test_scenario_reference_names_every_section_and_allowed_value():
    text = (DOCS / "scenario-file.md").read_text(encoding="utf-8")
    for section in config.TOP:
        heading = "[[site]]" if section == "site" else f"[{section}]"
        assert f"## `{heading}`" in text, heading
    values = (set(config.ROLES) | {config.ON_DEMAND, config.LOCAL_PEAK}
              | _compared_values("source") | _compared_values("model"))
    assert {"carboncast", "hourly-csv", "power", "intensity", "fixed", "task-csv",
            "synthetic", "azure-functions-2019"} <= values
    for value in values:
        assert f'"{value}"' in text, value


def test_scenario_reference_example_is_example_e1():
    text = (DOCS / "scenario-file.md").read_text(encoding="utf-8")
    block = re.search(r"```toml\n(.*?)```", text, re.S).group(1)
    e1 = ROOT / "examples" / "e1-hand-checked" / "scenario.toml"
    assert tomllib.loads(block) == tomllib.loads(e1.read_text(encoding="utf-8"))


def _subcommands():
    tree = ast.parse(Path(cli.__file__).read_text(encoding="utf-8"))
    return {node.args[0].value for node in ast.walk(tree)
            if isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "add_parser"}


def test_command_page_names_every_command_option_and_column():
    text = (DOCS / "command-line.md").read_text(encoding="utf-8")
    commands = _subcommands()
    assert commands == {"check", "run", "prepare-azure"}
    for command in commands:
        assert f"## `verdhop {command}`" in text, command
    tree = ast.parse(Path(cli.__file__).read_text(encoding="utf-8"))
    options = {a.value for node in ast.walk(tree)
               if isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "add_argument"
               for a in node.args if isinstance(a, ast.Constant) and a.value.startswith("--")}
    for option in options:
        assert f"`{option}" in text, option
    for column in cli.RUN_COLUMNS:
        assert f"| `{column}` |" in text, column
    for name in policies.BUILT_IN:
        assert f"`{name}`" in text, name


def test_policy_page_names_every_built_in_policy():
    text = (DOCS / "policies.md").read_text(encoding="utf-8")
    for name in policies.BUILT_IN:
        assert f"| `{name}` |" in text, name


def _python_blocks():
    for page in PAGES:
        for i, block in enumerate(re.findall(r"```python\n(.*?)```",
                                             page.read_text(encoding="utf-8"), re.S)):
            yield pytest.param(block, id=f"{page.name}-{i + 1}")


@pytest.mark.parametrize("block", list(_python_blocks()))
def test_python_examples_run(block, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(ROOT)
    script = tmp_path / "example.py"
    script.write_text(block, encoding="utf-8")
    runpy.run_path(str(script), run_name="__main__")
    assert capsys.readouterr().out.strip(), "the example printed nothing"


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_links_point_to_files_that_exist(page):
    text = page.read_text(encoding="utf-8")
    for target in re.findall(r"\]\(([^)]+)\)", text):
        if target.startswith(("http://", "https://")):
            continue
        assert (page.parent / target.split("#")[0]).exists(), f"{page.name}: {target}"


@pytest.mark.parametrize("path", [*PAGES, ROOT / "CITATION.cff"], ids=lambda p: p.name)
def test_no_long_dashes(path):
    text = path.read_text(encoding="utf-8")
    assert "\u2014" not in text and "\u2013" not in text, path.name

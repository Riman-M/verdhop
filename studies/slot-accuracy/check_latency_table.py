"""Compare the Europe latency table with Microsoft's published page.

Reads the Microsoft Learn page "Azure network round-trip latency statistics",
downloaded by this script, saved from a browser (--html), or as the Markdown
source of the page in the MicrosoftDocs/azure-docs repository (--markdown,
file articles/networking/azure-network-latency.md). Every table whose first
column is the source region is parsed, and each value in the input file is
compared with the page.

Usage, from the repository root:
    python studies/slot-accuracy/check_latency_table.py
    python studies/slot-accuracy/check_latency_table.py --html saved-page.html
    python studies/slot-accuracy/check_latency_table.py --markdown azure-network-latency.md

Writes results/slot-accuracy/latency-table-check.csv. Stops with a message if
the page cannot be read, if a pair of the file is missing from the page, or if
any value differs.
"""

import argparse
import io
import re
import sys
import urllib.request
from pathlib import Path

import pandas as pd

URL = "https://learn.microsoft.com/en-us/azure/networking/azure-network-latency"
HERE = Path(__file__).resolve().parent


def key(name) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def tables_from_html(text):
    try:
        return pd.read_html(io.StringIO(text))
    except ImportError as exc:
        sys.exit(f"ERROR: {exc}\nInstall a parser first: pip install lxml")
    except ValueError:
        sys.exit("ERROR: no tables found in the page")


def tables_from_markdown(text):
    tables, lines = [], text.splitlines()
    for i, line in enumerate(lines):
        if not line.startswith("| Source"):
            continue
        header = [c.strip() for c in line.strip().strip("|").split("|")]
        rows, j = [], i + 2
        while j < len(lines) and lines[j].startswith("|"):
            rows.append([c.strip() for c in lines[j].strip().strip("|").split("|")])
            j += 1
        tables.append(pd.DataFrame(rows, columns=header))
    if not tables:
        sys.exit("ERROR: no tables found in the Markdown source")
    return tables


def load_tables(args):
    if args.markdown:
        if not args.markdown.is_file():
            sys.exit(f"ERROR: file not found: {args.markdown}")
        return tables_from_markdown(args.markdown.read_text(encoding="utf-8"))
    if args.html:
        if not args.html.is_file():
            sys.exit(f"ERROR: file not found: {args.html}")
        return tables_from_html(args.html.read_text(encoding="utf-8", errors="replace"))
    request = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return tables_from_html(response.read().decode("utf-8", errors="replace"))
    except OSError as exc:
        sys.exit(f"ERROR: could not download {URL}: {exc}\n"
                 "Save the page from a browser and rerun with --html <file>.")


def published_values(tables, wanted) -> dict:
    values = {}
    for table in tables:
        first = table.columns[0]
        if "source" not in str(first).lower():
            continue
        for _, row in table.iterrows():
            src = key(row[first])
            if src not in wanted:
                continue
            for col in table.columns[1:]:
                dst = key(col)
                if dst not in wanted or dst == src:
                    continue
                number = pd.to_numeric(row[col], errors="coerce")
                if pd.isna(number):
                    continue
                if (src, dst) in values and values[(src, dst)] != float(number):
                    sys.exit(f"ERROR: the page gives two values for {src} -> {dst}")
                values[(src, dst)] = float(number)
    if not values:
        sys.exit("ERROR: no pairs of the file found; the page layout may have changed")
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--html", type=Path)
    source.add_argument("--markdown", type=Path)
    parser.add_argument("--rtt", type=Path, default=HERE / "inputs" / "azure-rtt-p50-europe-2026-07.csv")
    parser.add_argument("--out", type=Path, default=Path("results/slot-accuracy/latency-table-check.csv"))
    args = parser.parse_args()

    if not args.rtt.is_file():
        sys.exit(f"ERROR: input not found: {args.rtt}")
    entered = pd.read_csv(args.rtt)
    wanted = set(entered["source"]) | set(entered["destination"])
    published = published_values(load_tables(args), wanted)

    rows, problems = [], []
    for r in entered.itertuples():
        page = published.get((r.source, r.destination))
        status = "match" if page == float(r.rtt_ms) else ("missing on page" if page is None else "differs")
        if status != "match":
            problems.append(f"{r.source} -> {r.destination}: file {r.rtt_ms}, page {page}")
        rows.append({"source": r.source, "destination": r.destination,
                     "rtt_ms_file": r.rtt_ms, "rtt_ms_page": page, "status": status})

    args.out.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(args.out, index=False)
    print(f"Pairs in file: {len(entered)}. Matching pairs found on the page: {len(published)}.")
    print(f"Wrote {args.out}")
    if problems:
        sys.exit("ERROR: values do not match the page:\n  " + "\n  ".join(problems))
    print("All values match the published page.")


if __name__ == "__main__":
    main()

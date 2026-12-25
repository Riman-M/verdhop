"""Record the machine that ran the slot accuracy study.

Reads the processor name, core counts, installed memory, operating system and
library versions from the machine itself, checks them against the values in
results/slot-accuracy/timing-pilot.csv, and writes
results/slot-accuracy/machine.csv. Run it on the machine that ran the study;
it stops if the machine differs from the one that ran the timing pilot.

Usage, from the repository root:
    python studies/slot-accuracy/record_machine.py
"""

import ctypes
import datetime
import os
import platform
import subprocess
import sys
from pathlib import Path

import numba
import numpy
import pandas
import scipy

import cells

RESULTS = cells.ROOT / "results" / "slot-accuracy"


def run(command):
    try:
        out = subprocess.run(command, capture_output=True, text=True, check=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        sys.exit(f"ERROR: could not run {' '.join(command)}: {exc}")
    return out.stdout.strip()


def windows():
    import winreg
    key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
    name = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
    kb = ctypes.c_ulonglong()
    if not ctypes.windll.kernel32.GetPhysicallyInstalledSystemMemory(ctypes.byref(kb)):
        sys.exit("ERROR: Windows did not report the installed memory")
    cores = run(["powershell", "-NoProfile", "-Command",
                 "(Get-CimInstance Win32_Processor | Measure-Object -Property NumberOfCores -Sum).Sum"])
    return name, int(cores), kb.value * 1024


def linux():
    text = Path("/proc/cpuinfo").read_text()
    names = [line.split(":", 1)[1].strip() for line in text.splitlines() if line.startswith("model name")]
    pairs = set()
    phys = core = None
    for line in text.splitlines() + [""]:
        if line.startswith("physical id"):
            phys = line.split(":", 1)[1].strip()
        elif line.startswith("core id"):
            core = line.split(":", 1)[1].strip()
        elif not line.strip() and core is not None:
            pairs.add((phys, core))
            phys = core = None
    mem = [line for line in Path("/proc/meminfo").read_text().splitlines() if line.startswith("MemTotal")]
    if not names or not pairs or not mem:
        sys.exit("ERROR: /proc/cpuinfo or /proc/meminfo lacks the processor name, cores or memory")
    return names[0], len(pairs), int(mem[0].split()[1]) * 1024


def macos():
    return (run(["sysctl", "-n", "machdep.cpu.brand_string"]),
            int(run(["sysctl", "-n", "hw.physicalcpu"])),
            int(run(["sysctl", "-n", "hw.memsize"])))


def main():
    system = platform.system()
    readers = {"Windows": windows, "Linux": linux, "Darwin": macos}
    if system not in readers:
        sys.exit(f"ERROR: no reader for the operating system {system}")
    processor_name, physical_cores, memory_bytes = readers[system]()

    record = {
        "recorded_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M"),
        "processor_name": processor_name,
        "physical_cores": physical_cores,
        "logical_cpus": os.cpu_count(),
        "memory_gib": round(memory_bytes / 2**30, 1),
        "os": f"{system} {platform.release()}",
        "machine": platform.platform(),
        "processor": platform.processor(),
        "python": platform.python_version(),
        "numpy": numpy.__version__,
        "numba": numba.__version__,
        "scipy": scipy.__version__,
        "pandas": pandas.__version__,
        "verdhop_commit": run(["git", "-C", str(cells.ROOT), "rev-parse", "--short", "HEAD"]),
    }

    pilot_path = RESULTS / "timing-pilot.csv"
    if not pilot_path.is_file():
        sys.exit(f"ERROR: {pilot_path} not found")
    pilot = pandas.read_csv(pilot_path, dtype=str).iloc[0]
    for field in ("machine", "processor", "logical_cpus", "python", "numpy"):
        if str(record[field]) != str(pilot[field]):
            sys.exit(f"ERROR: {field} is {record[field]} here but {pilot[field]} in {pilot_path.name}; "
                     "run this on the machine that ran the study")

    out = RESULTS / "machine.csv"
    pandas.DataFrame([record]).to_csv(out, index=False)
    for key, value in record.items():
        print(f"{key}: {value}")
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()

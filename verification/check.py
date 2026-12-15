"""Check immutable planning data. --release diagnoses prerequisites and fails closed."""
import argparse
import csv
import hashlib
import itertools
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--release", action="store_true")
args = parser.parse_args()
receipt = root / "verification/ao.sha256"
if hashlib.sha256(receipt.read_bytes()).hexdigest() != "4dbd94d359c0829d4ae814866124b546d3939ab53431198743e9c3ea09619ece":
    sys.exit("Unexpected R01 receipt")
for line in receipt.read_text().splitlines():
    digest, path = line.split("  ")
    if hashlib.sha256((root / path).read_bytes()).hexdigest() != digest:
        sys.exit("Changed input " + path)
with tempfile.TemporaryDirectory() as folder:
    output = Path(folder) / "grid.csv"
    subprocess.run([sys.executable, "-I", root / "project/reference/ao/r01/screen.py",
                    "--csv", output], check=True)
    with output.open() as stream:
        rows = list(csv.reader(stream))[1:]
    levels = [-5, 0, 5]
    grid = itertools.product([-1, -.5, 0, .5, 1], levels, levels, levels)
    for row, expected in zip(rows, grid, strict=True):
        gain, signal, manual, cv, ideal = map(float, row[:-1])
        region = "overload" if abs(ideal) >= 12 else "clip-region" if abs(ideal) >= 10 else "nominal-study"
        if (gain, signal, manual, cv) != expected or ideal != gain*signal+manual+cv or row[-1] != region:
            sys.exit("Bad stimulus " + str(row))
    for polarity in [-1, 1]:
        if sum(row[-1] == "overload" and polarity*float(row[-2]) > 0 for row in rows) != 4:
            sys.exit("Missing overloads")
if args.release:
    print("KiCad CLI", shutil.which("kicad-cli") or "missing")
    hardware = root / "hardware"
    print("Shared schematics", list((hardware / "shared").rglob("*.kicad_sch")) or "missing")
    for variant in ("tzdm-ao-1u", "tzdm-ao-3u"):
        board = hardware / variant
        print(variant, "boards", list((board / "cad").glob("*.kicad_pcb")) or "missing")
        print("Test files", [p.name for p in (board / "test").iterdir() if p.name != "README.md"] or "missing")
    sys.exit("HOLD: revision-bound ERC, DRC, placement, fit, simulation and physical approval not verified")

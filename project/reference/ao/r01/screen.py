"""Frozen AO arithmetic preflight. Standard library, Python 3.10+. No CAD pass implied."""
import argparse
import csv
import hashlib
import itertools
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent

def load(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))

def require(ok, message):
    if not ok:
        raise ValueError(message)

def check_sources(root, source):
    for row in source["files"]:
        blob = subprocess.check_output(["git", "-C", str(root), "cat-file", "blob",
                                        source["commit"] + ":" + row["path"]])
        require(hashlib.sha256(blob).hexdigest() == row["sha256"], row["path"])
    print(len(source["files"]), "pinned source hashes match")

def vectors():
    oracle = load("linear-oracle.json")
    for g, x, m, cv, ideal in oracle["runs"]:
        require(g*x + m + cv == ideal, "check the frozen equation")
    require(len(oracle["runs"]) == 7, "unexpected frozen case count")
    out = []
    for g, x, m, cv in itertools.product((-1, -.5, 0, .5, 1), (-5, 0, 5), (-5, 0, 5), (-5, 0, 5)):
        s = g*x + m + cv
        tag = ("overload" if abs(s) >= 12 else
               "clip-region" if abs(s) >= 10 else "nominal-study")
        out.append([g, x, m, cv, s, tag])
    require(len(out) == 135 and {r[4] for r in out} >= {-15, 0, 15}, "range")
    require(sum(r[5] == "overload" for r in out) == 8, "overload count")
    return [oracle["columns"] + ["region"], *out]

def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--upstream", type=Path, help="Local Git repo containing the pinned objects. No checkout change.")
    cli.add_argument("--csv", type=Path, help="Create a fresh CSV of ideal stimuli. Never overwrites.")
    args = cli.parse_args()
    src = load("upstream.json")
    if args.upstream:
        check_sources(args.upstream, src)
    for part in ("offset", "offset_tssop"):
        doc = load(part + "-historical.json")
        refs = doc["references"]
        require(doc["sha"] == src["commit"] and doc["status"] == "HISTORICAL_ONLY", part)
        require(len(refs) == len({p["ref"] for p in refs}) == 90, part)
        require(sum(p["units"] for p in refs) == 118, part)
        require(sum(p["MPN"] == "TMUX7412FRRPR" for p in refs) == 2, part)
        print(part, "·", len(refs), "reference fields,", sum(not p["MPN"] for p in refs), "missing MPN")
    # Original orientation, no rotations. Courtyards are from frozen library geometry.
    pot_pad_span = 2 * 5.3 + 2.4
    pot_courtyard = 2 * 6.75
    jack_courtyard = 2 * 4.75
    row = 2 * pot_courtyard + 3 * jack_courtyard
    print("\n3U  face mm    spare vs pot pads    spare vs pot courtyard    spare vs jack courtyard")
    for hp, w in [(2, 9.80), (3, 14.90), (4, 20.00)]:
        print(f"{hp}HP   {w:5.2f} {w-pot_pad_span:+15.2f} {w-pot_courtyard:+23.2f} {w-jack_courtyard:+25.2f}")
    print("3HP uses a trial allowance. No positive spare dimension proves a fit.")
    print(f"\n1U trial straight row minimum for courtyards only = {row:.2f} mm")
    for hp, w in [(10, 50.50), (12, 60.60), (14, 70.80)]:
        print(f"{hp}HP  {w:5.2f} mm   spare {w-row:+6.2f} mm")
    vv = vectors()
    print("\n7 frozen sums checked · 135 ideal DC stimuli · 8 rail-exceeding sums")
    print("No layout, electrical, clipping, sourcing or manufacturing pass follows.")
    if args.csv:
        with args.csv.open("x", newline="", encoding="utf-8") as stream:
            csv.writer(stream, lineterminator="\n").writerows(vv)

if __name__ == "__main__":
    main()

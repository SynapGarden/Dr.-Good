#!/usr/bin/env python3
# Copyright 2026 SynapGarden
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""Consistency assertions for a pipeline run. Fails loudly rather than silently
shipping a report whose prose and tables disagree.

Usage:
  python checks.py --run runs/leptomeningeal_2026-10-15
"""
import argparse
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

ERRORS, CHECKS = [], 0
NCT = re.compile(r"^NCT\d{8}$")


def check(cond, msg):
    global CHECKS
    CHECKS += 1
    if not cond:
        ERRORS.append(msg)


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True, help="run directory")
    a = ap.parse_args()
    run = Path(a.run)

    ids = {}
    stage_a_candidates = [
        run / "stage_a" / "studies_with_results.json",
        run / "stage_a_19_studies.json",
    ]
    for sa in stage_a_candidates:
        if sa.exists():
            studies = load_json(sa)
            if isinstance(studies, dict):
                studies = studies.get("studies", list(studies.values()))
            got = [s.get("nctId") or s.get("nct_id") or s.get("nct") for s in studies]
            ids["stage_a"] = {g for g in got if g}
            for g in ids["stage_a"]:
                check(bool(NCT.match(g)), f"malformed NCT ID in stage_a: {g!r}")
            break

    for name in ("stage_b/targets.json", "stage_b_targets.json"):
        p = run / name
        if p.exists():
            txt = p.read_text(encoding="utf-8")
            found = set(re.findall(r"NCT\d+", txt))
            for g in found:
                check(bool(NCT.match(g)), f"malformed NCT ID in {name}: {g!r}")
            if "stage_a" in ids and found:
                extra = found - ids["stage_a"]
                check(not extra, f"{name} references IDs absent from stage_a: {sorted(extra)}")

    rep = run / "REPORT.md"
    if rep.exists():
        text = rep.read_text(encoding="utf-8")
        for m in re.finditer(r"deaths?\s+(\d+)\s+of\s+(\d+)", text, re.I):
            d, n = int(m.group(1)), int(m.group(2))
            check(d <= n, f"REPORT.md reports {d} deaths of {n} enrolled")
        for m in re.finditer(r"serious AEs?\s+(\d+)\s+of\s+(\d+)", text, re.I):
            d, n = int(m.group(1)), int(m.group(2))
            check(d <= n, f"REPORT.md reports {d} serious AEs of {n} enrolled")

    man = None
    for p in [run / "manifest.json", *run.rglob("manifest.json")]:
        if p.exists():
            man = load_json(p)
            break
    if man:
        uniq = man.get("unique_studies")
        withres = man.get("studies_with_posted_results")
        if uniq is not None and withres is not None:
            check(withres <= uniq, f"manifest: {withres} with results exceeds {uniq} unique studies")
        csvs = list(run.glob("trials_*.csv")) or list(run.rglob("trials_*.csv"))
        if csvs and uniq is not None:
            with csvs[0].open(encoding="utf-8", newline="") as handle:
                n = sum(1 for _ in csv.DictReader(handle))
            check(n == uniq, f"{csvs[0].name} has {n} rows but manifest says {uniq} unique studies")
        if "stage_a" in ids and withres is not None and man.get("studies_deep_read") in (None, withres):
            check(
                len(ids["stage_a"]) == withres or len(ids["stage_a"]) == man.get("studies_deep_read"),
                f"stage_a holds {len(ids['stage_a'])} studies but manifest says {withres} have posted results",
            )

    smi = run / "stage_c" / "kermt_input_smiles.csv"
    pred = run / "stage_d" / "predictions.csv"
    if not pred.exists():
        pred = run / "stage_d" / "predictions_lmd_v11.csv"
    if smi.exists() and pred.exists():
        with smi.open(encoding="utf-8", newline="") as handle:
            n_in = sum(1 for _ in csv.DictReader(handle))
        with pred.open(encoding="utf-8", newline="") as handle:
            n_out = sum(1 for _ in csv.DictReader(handle))
        check(n_in == n_out, f"{n_in} molecules submitted to the model but {n_out} predictions returned")

    print(f"{CHECKS} checks run on {run}")
    if ERRORS:
        print(f"\n{len(ERRORS)} FAILED:")
        for e in ERRORS:
            print(f"  - {e}")
        sys.exit(1)
    print("all passed")


if __name__ == "__main__":
    main()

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
"""Consistency and guardrail assertions for the repository and a pipeline run.

Usage:
  python checks.py --repo
  python checks.py --run runs/leptomeningeal_2026-10-15
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from drgood.guardrails import (
    report_flags_unreliable_endpoints,
    report_has_hypothesis_disclaimer,
)

NCT = re.compile(r"^NCT\d{8}$")

REQUIRED_REPO_FILES = {
    "POLICY.md": (
        "Never",
        "hypothesis",
        "upstream",
        "fork",
    ),
    "DISCLAIMER.md": (
        "hypothesis",
        "not medical advice",
    ),
    "MODEL_CARD.md": (
        "non-commercial",
        "hypothesis",
        "CYP2C8_inhibition",
        "CL_total_monkey",
        "POLICY.md",
    ),
    "LICENSES.md": (
        "Apache License 2.0",
        "CC-BY-NC",
        "POLICY.md",
    ),
    "README.md": (
        "hypothesis",
        "POLICY.md",
        "DISCLAIMER.md",
    ),
}


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def check_repo_docs(root: Path | None = None) -> list[str]:
    root = root or ROOT
    errors: list[str] = []
    for name, needles in REQUIRED_REPO_FILES.items():
        path = root / name
        if not path.is_file():
            errors.append(f"missing required file: {name}")
            continue
        text = path.read_text(encoding="utf-8")
        for needle in needles:
            if needle.lower() not in text.lower():
                errors.append(f"{name} is missing required guardrail text: {needle}")
    guardrails = root / "drgood" / "guardrails.py"
    if not guardrails.is_file():
        errors.append("missing required file: drgood/guardrails.py")
    checks_py = root / "checks.py"
    if checks_py.is_file():
        checks_text = checks_py.read_text(encoding="utf-8")
        if "report_has_hypothesis_disclaimer" not in checks_text:
            errors.append("checks.py no longer enforces the hypothesis disclaimer")
    workflow = root / ".github" / "workflows" / "guardrails.yml"
    if not workflow.is_file():
        errors.append("missing required file: .github/workflows/guardrails.yml")
    return errors


def check_run(run: Path) -> list[str]:
    errors: list[str] = []

    def check(cond, msg):
        if not cond:
            errors.append(msg)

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

    reports = [run / "REPORT.md", *sorted(run.glob("REPORT.md"))]
    report = next((path for path in reports if path.is_file()), None)
    if report is not None:
        text = report.read_text(encoding="utf-8")
        check(
            report_has_hypothesis_disclaimer(text),
            f"{report.name} is missing the mandatory hypothesis disclaimer",
        )
        check(
            report_flags_unreliable_endpoints(text),
            f"{report.name} lists CYP2C8_inhibition or CL_total_monkey without flagging them as unreliable",
        )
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

    example_pred = run / "predictions_lmd_v11.csv"
    if example_pred.exists() and report is not None:
        text = report.read_text(encoding="utf-8")
        check(
            report_flags_unreliable_endpoints(text),
            "example report lists unreliable KERMT endpoints without flagging them",
        )

    return errors


def _print_result(label: str, errors: list[str], checks: int | None = None) -> int:
    if checks is None:
        print(f"{label}: {len(errors)} problem(s)")
    else:
        print(f"{checks} checks run on {label}")
    if errors:
        print(f"\n{len(errors)} FAILED:")
        for error in errors:
            print(f"  - {error}")
        return 1
    print("all passed")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", help="run directory")
    ap.add_argument("--repo", action="store_true", help="check repository guardrail files")
    a = ap.parse_args()
    if not a.run and not a.repo:
        ap.error("provide --run or --repo")

    exit_code = 0
    if a.repo:
        exit_code = max(exit_code, _print_result("repository", check_repo_docs(ROOT)))
    if a.run:
        run = Path(a.run)
        errors = check_run(run)
        # Keep a visible check count for the historical CLI.
        print(f"checks run on {run}")
        exit_code = max(exit_code, _print_result(str(run), errors))
    sys.exit(exit_code)


if __name__ == "__main__":
    main()

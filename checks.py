#!/usr/bin/env python3
# Copyright 2026 SynapGarden
# Licensed under the Apache License, Version 2.0.

"""Guardrail assertions for the public Dr. Good trial finder."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

REQUIRED_REPO_FILES = {
    "POLICY.md": (
        "Never",
        "trial",
        "ZIP",
    ),
    "DISCLAIMER.md": (
        "not medical advice",
        "ClinicalTrials.gov",
    ),
    "LICENSES.md": (
        "Apache License 2.0",
        "ClinicalTrials.gov",
    ),
    "README.md": (
        "ZIP",
        "care team",
        "POLICY.md",
        "DISCLAIMER.md",
        "Dr.-Good-Research",
    ),
}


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
    if not (root / "drgood" / "guardrails.py").is_file():
        errors.append("missing required file: drgood/guardrails.py")
    if not (root / ".github" / "workflows" / "guardrails.yml").is_file():
        errors.append("missing required file: .github/workflows/guardrails.yml")
    readme = (root / "README.md").read_text(encoding="utf-8") if (root / "README.md").is_file() else ""
    for banned in ("MolMIM", "DiffDock", "Boltz-2"):
        if banned.lower() in readme.lower():
            errors.append(f"README.md still describes the scientist pipeline term: {banned}")
    return errors


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", action="store_true", help="check repository guardrail files")
    args = parser.parse_args()
    if not args.repo:
        parser.error("provide --repo")
    errors = check_repo_docs(ROOT)
    print(f"repository: {len(errors)} problem(s)")
    if errors:
        print(f"\n{len(errors)} FAILED:")
        for error in errors:
            print(f"  - {error}")
        raise SystemExit(1)
    print("all passed")


if __name__ == "__main__":
    main()

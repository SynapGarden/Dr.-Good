#!/usr/bin/env python3
# Copyright 2026 SynapGarden
# Licensed under the Apache License, Version 2.0.

"""Search public ClinicalTrials.gov listings for a catalog condition."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from drgood.conditions import CONDITION_LABELS, CONDITION_NAMES
from drgood.guardrails import GuardrailBlocked, preflight
from drgood.trial_finder import search
from drgood.zip_geo import resolve_zip_area


def main() -> int:
    parser = argparse.ArgumentParser(description="Find public clinical trials for a catalog condition.")
    parser.add_argument("--condition", required=True, help="Catalog condition name, for example 'Diabetes Mellitus, Type 2'")
    parser.add_argument("--zip", dest="zip_code", help="Optional US ZIP code")
    parser.add_argument("--miles", default="25", help="ZIP search distance in miles")
    parser.add_argument("--open-only", action="store_true", help="Keep only trials listed as recruiting")
    args = parser.parse_args()

    if args.condition not in CONDITION_NAMES:
        labels = ", ".join(CONDITION_LABELS.get(name, name) for name in sorted(CONDITION_NAMES)[:8])
        print("Select a catalog condition. Examples:", labels)
        return 2
    try:
        preflight([args.condition])
    except GuardrailBlocked as exc:
        print(exc)
        return 2

    geo = None
    if args.zip_code:
        resolved = resolve_zip_area(args.zip_code, args.miles)
        if isinstance(resolved, str):
            print(resolved)
            return 2
        geo = (resolved.zip_code, resolved.miles, resolved.lat, resolved.lon)

    page = search(args.condition, recruiting_only=args.open_only, geo=geo)
    print(page.html)
    if page.failed:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

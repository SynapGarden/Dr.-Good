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

"""Run Dr. Good stages A-E from one command on any platform."""

from __future__ import annotations

import argparse
import datetime
import sys
from pathlib import Path

from drgood.envutil import load_env, nvidia_api_key, repo_root
from drgood.guardrails import GuardrailBlocked, preflight
from drgood.io_util import read_json, slugify
from drgood import stage_a, stage_b, stage_c, stage_d, stage_e

STAGES = ("A", "B", "C", "D", "E")


def parse_stages(text: str) -> list[str]:
    stages = [part.strip().upper() for part in text.split(",") if part.strip()]
    unknown = [stage for stage in stages if stage not in STAGES]
    if unknown:
        raise argparse.ArgumentTypeError(f"unknown stages: {', '.join(unknown)}")
    return stages or list(STAGES)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the Dr. Good evidence harness.")
    parser.add_argument("--term", action="append", default=[], help="Search term; repeat for synonyms.")
    parser.add_argument("--slug", help="Short name used in the run folder.")
    parser.add_argument("--field", default="cond", help="ClinicalTrials.gov query field.")
    parser.add_argument("--stages", default="A,B,C,D,E", type=parse_stages, help="Comma-separated stages to run.")
    parser.add_argument("--outdir", default=str(repo_root() / "runs"), help="Parent folder for run output.")
    parser.add_argument("--run", help="Existing run folder. Use this to resume later stages.")
    parser.add_argument("--max-deep-reads", type=int, help="Limit Stage A deep-reads. Default: all studies with results.")
    parser.add_argument("--max-drugs", type=int, help="Limit Stage B drugs. Default: all named interventions.")
    return parser


def main(argv: list[str] | None = None) -> int:
    load_env()
    args = build_parser().parse_args(argv)
    if args.run:
        run_dir = Path(args.run).expanduser().resolve()
        if not run_dir.is_dir():
            raise SystemExit(f"run folder not found: {run_dir}")
        slug = args.slug or run_dir.name
    else:
        if not args.term:
            raise SystemExit("provide --term or --run")
        slug = args.slug or slugify(args.term[0])
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
        run_dir = Path(args.outdir).expanduser().resolve() / f"{slug}_{stamp}"

    resume_terms: list[str] = []
    resume_slug = slug
    manifest_path = run_dir / "manifest.json"
    if manifest_path.is_file():
        manifest = read_json(manifest_path)
        resume_terms = list(manifest.get("search_terms") or [])
        resume_slug = manifest.get("indication_slug") or slug
    try:
        preflight([*(args.term or []), *resume_terms], slug=resume_slug)
    except GuardrailBlocked as exc:
        raise SystemExit(str(exc)) from exc

    if not args.run:
        run_dir.mkdir(parents=True, exist_ok=True)

    print(f"run folder: {run_dir}")
    if "A" in args.stages:
        if not args.term and not (run_dir / "manifest.json").is_file():
            raise SystemExit("Stage A needs --term")
        if args.term:
            manifest = stage_a.run(
                run_dir,
                args.term,
                field=args.field,
                slug=slug,
                max_deep_reads=args.max_deep_reads,
            )
            print(
                f"Stage A: {manifest['unique_studies']} studies, "
                f"{manifest['studies_with_posted_results']} with posted results, "
                f"{manifest['studies_deep_read']} deep-read"
            )
    if "B" in args.stages:
        status = stage_b.run(run_dir, max_drugs=args.max_drugs)
        print(f"Stage B: {status['drugs_considered']} drugs, {status['eligible_for_stage_c']} eligible for Stage C")
    if "C" in args.stages:
        status = stage_c.run(run_dir, api_key=nvidia_api_key())
        print(f"Stage C: {'ran' if status.get('ran') else 'skipped'} — {status.get('reason') or status.get('note') or ''}")
    if "D" in args.stages:
        status = stage_d.run(run_dir)
        print(f"Stage D: {'ran' if status.get('ran') else 'skipped'} — {status.get('reason') or ''}")
    if "E" in args.stages:
        report = stage_e.run(run_dir)
        print(f"Stage E: wrote {report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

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

"""Stage E: assemble a cited report from whatever stages actually ran."""

from __future__ import annotations

from pathlib import Path

from drgood.guardrails import UNRELIABLE_ENDPOINTS
from drgood.io_util import first_existing, read_csv, read_json, write_json, write_text


def _status(run_dir: Path, stage: str) -> dict:
    path = run_dir / f"stage_{stage.lower()}" / "status.json"
    return read_json(path) if path.is_file() else {"stage": stage, "ran": False, "reason": "status file missing"}


def run(run_dir: Path) -> Path:
    manifest = read_json(run_dir / "manifest.json")
    studies = read_json(run_dir / "stage_a" / "studies_with_results.json")
    targets = read_json(run_dir / "stage_b" / "targets.json") if (run_dir / "stage_b" / "targets.json").is_file() else []
    stage_c = _status(run_dir, "C")
    stage_d = _status(run_dir, "D")
    lines = [
        f"# {manifest.get('indication_slug', 'indication')} — evidence report",
        "",
        "This report is research output. It is not medical advice, not a diagnosis, and not a treatment recommendation. Every model score is a hypothesis.",
        "",
        f"Retrieved: {manifest.get('retrieved_utc')}",
        f"Search terms: {', '.join(manifest.get('search_terms') or [])}",
        f"Unique studies: {manifest.get('unique_studies')}",
        f"Studies with posted results: {manifest.get('studies_with_posted_results')}",
        f"Studies deep-read: {manifest.get('studies_deep_read')}",
        "",
        "## Stage status",
        "",
        f"- Stage A: ran. Source: ClinicalTrials.gov API v2, no key.",
        f"- Stage B: {'ran' if targets or (run_dir / 'stage_b' / 'status.json').is_file() else 'did not run'}. Sources: ChEMBL, PubChem, RCSB PDB.",
        f"- Stage C: {'ran' if stage_c.get('ran') else 'did not run'}. {stage_c.get('reason') or stage_c.get('note') or ''}",
        f"- Stage D: {'ran' if stage_d.get('ran') else 'did not run'}. {stage_d.get('reason') or ''}",
        "",
        "## Trial evidence — studies with posted results",
        "",
        "| NCT | Study | Enrollment | Design | Interventions | Primary outcome | Adverse events |",
        "|---|---|---|---|---|---|---|",
    ]
    for study in studies:
        lines.append(
            "| {nct} | {title} | {enr} | {design} | {drugs} | {headline} | {ae} |".format(
                nct=study.get("nct"),
                title=(study.get("briefTitle") or "").replace("|", "/"),
                enr=(study.get("enrollment") or {}).get("count", "not stated"),
                design=study.get("designSummary") or "",
                drugs=", ".join(study.get("interventionNames") or []) or "none listed",
                headline=(study.get("headline") or "").replace("|", "/"),
                ae=((study.get("adverseEvents") or {}).get("summary") or "not posted").replace("|", "/"),
            )
        )
    lines.extend(["", "Each trial row is taken from the ClinicalTrials.gov record linked by its NCT ID.", ""])

    if targets:
        lines.extend(
            [
                "## Targets and structures",
                "",
                "| Drug | Target | PDB | Stage C eligible | Note |",
                "|---|---|---|---|---|",
            ]
        )
        for row in targets:
            lines.append(
                f"| {row.get('drug')} | {row.get('target') or 'not named'} | {row.get('pdb') or 'none'} | {row.get('eligible_for_stage_c')} | {row.get('note') or ''} |"
            )
        lines.append("")

    dock_path = run_dir / "stage_c" / "diffdock_results.csv"
    boltz_path = run_dir / "stage_c" / "boltz2_results.csv"
    if dock_path.is_file():
        lines.extend(["## Molecule scores", "", "DiffDock confidence is pose plausibility, not affinity. Boltz-2 scores are model outputs.", ""])
        docks = read_csv(dock_path)
        lines.extend(["| Drug | Candidate | Role | DiffDock confidence | Status |", "|---|---|---|---|---|"])
        for row in docks:
            lines.append(
                f"| {row.get('drug')} | {row.get('candidate')} | {row.get('role')} | {row.get('diffdock_confidence') or 'missing'} | {row.get('status') or ''} |"
            )
        lines.append("")
    if boltz_path.is_file():
        lines.extend(["| Drug | Candidate | Run | Affinity | Binding probability | Status |", "|---|---|---|---|---|---|"])
        for row in read_csv(boltz_path):
            lines.append(
                f"| {row.get('drug')} | {row.get('candidate')} | {row.get('run')} | {row.get('affinity_pred_value') or 'missing'} | {row.get('binding_probability') or 'missing'} | {row.get('status') or ''} |"
            )
        lines.append("")

    pred = first_existing(
        [
            run_dir / "stage_d" / "predictions.csv",
            run_dir / "stage_d" / "predictions_lmd_v11.csv",
        ]
    )
    if pred:
        rows = read_csv(pred)
        if rows:
            cols = list(rows[0].keys())
            lines.extend(["## KERMT predictions", "", "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)])
            for row in rows:
                lines.append("| " + " | ".join(row.get(col, "") for col in cols) + " |")
            lines.append("")
            flagged = [name for name in UNRELIABLE_ENDPOINTS if name in cols]
            if flagged:
                lines.extend(
                    [
                        "Unreliable endpoints: "
                        + ", ".join(f"`{name}`" for name in flagged)
                        + " perform worse than guessing the dataset average. Do not use them.",
                        "",
                    ]
                )
    else:
        lines.extend(["## KERMT predictions", "", "Stage D did not produce predictions. Nothing was substituted.", ""])

    lines.extend(
        [
            "## Limits",
            "",
            "- Posted trial results are registry records. They do not by themselves prove that a treatment works.",
            "- Docking, binding, and ADMET numbers are model hypotheses.",
            "- A missing stage stays missing. The report does not fill that gap with estimates.",
            "",
            "---",
            "",
            "Research output only. Not medical advice. Model scores are hypotheses, not clinical proof.",
            "",
        ]
    )
    report = run_dir / "REPORT.md"
    write_text(report, "\n".join(lines))
    write_json(run_dir / "stage_e" / "status.json", {"stage": "E", "ran": True})
    _maybe_pdf(report, run_dir / "REPORT.pdf")
    return report


def _maybe_pdf(report: Path, pdf_path: Path) -> None:
    try:
        from reportlab.lib.pagesizes import letter
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
        from reportlab.lib.styles import getSampleStyleSheet
    except ImportError:
        return
    styles = getSampleStyleSheet()
    story = []
    for line in report.read_text(encoding="utf-8").splitlines():
        text = (
            line.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )
        story.append(Paragraph(text or " ", styles["BodyText"]))
        story.append(Spacer(1, 4))
    SimpleDocTemplate(str(pdf_path), pagesize=letter, title=report.stem).build(story)

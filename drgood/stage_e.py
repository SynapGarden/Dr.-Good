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

from datetime import datetime
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer

from drgood.display import (
    kermt_card,
    outcome_values,
    plain,
    public_stage_note,
    short_interventions,
    study_card,
    target_card,
)
from drgood.guardrails import UNRELIABLE_ENDPOINTS
from drgood.io_util import first_existing, read_csv, read_json, write_json, write_text


def _status(run_dir: Path, stage: str) -> dict:
    path = run_dir / f"stage_{stage.lower()}" / "status.json"
    return read_json(path) if path.is_file() else {"stage": stage, "ran": False, "reason": "This stage was not run."}


def _report_title(manifest: dict[str, Any]) -> str:
    terms = [plain(term) for term in (manifest.get("search_terms") or []) if plain(term)]
    if terms:
        label = terms[0]
        return label[:1].upper() + label[1:]
    slug = plain(manifest.get("indication_slug") or "Evidence")
    return slug.replace("-", " ")


def _when(value: Any) -> str:
    text = plain(value)
    if not text:
        return "not stated"
    try:
        stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text
    return stamp.strftime("%d %B %Y, %H:%M UTC")


def run(run_dir: Path) -> Path:
    manifest = read_json(run_dir / "manifest.json")
    studies = read_json(run_dir / "stage_a" / "studies_with_results.json")
    targets = read_json(run_dir / "stage_b" / "targets.json") if (run_dir / "stage_b" / "targets.json").is_file() else []
    stage_c = _status(run_dir, "C")
    stage_d = _status(run_dir, "D")
    title = _report_title(manifest)
    lines = [
        f"# {title} — evidence report",
        "",
        "This report is research output. It is not medical advice, not a diagnosis, and not a treatment recommendation. Every model score is a hypothesis.",
        "",
        f"- Retrieved: {_when(manifest.get('retrieved_utc'))}",
        f"- Search terms: {', '.join(manifest.get('search_terms') or [])}",
        f"- Unique studies: {manifest.get('unique_studies')}",
        f"- Studies with posted results: {manifest.get('studies_with_posted_results')}",
        f"- Studies deep-read: {manifest.get('studies_deep_read')}",
        "",
        "## Stage status",
        "",
        "- Stage A: ran. Source: ClinicalTrials.gov API v2, no key.",
        f"- Stage B: {'ran' if targets or (run_dir / 'stage_b' / 'status.json').is_file() else 'did not run'}. Sources: ChEMBL, PubChem, RCSB PDB.",
        f"- Stage C: {'ran' if stage_c.get('ran') else 'did not run'}. {public_stage_note('C', stage_c)}",
        f"- Stage D: {'ran' if stage_d.get('ran') else 'did not run'}. {public_stage_note('D', stage_d)}",
        "",
        "## Trial evidence — studies with posted results",
        "",
        "Each study is listed as its own block. Open the ClinicalTrials.gov link for the full posted results table.",
        "",
    ]
    if not studies:
        lines.append("No studies with posted results were deep-read.")
        lines.append("")
    for study in studies:
        lines.extend([study_card(study, detail=True), ""])
    lines.extend(["Each trial block is taken from the ClinicalTrials.gov record linked by its NCT ID.", ""])

    if targets:
        lines.extend(["## Targets and structures", ""])
        for row in targets:
            lines.extend([target_card(row), ""])
        if not stage_c.get("ran"):
            lines.extend(
                [
                    "## Why molecule scoring did not run",
                    "",
                    public_stage_note("C", stage_c),
                    "",
                    "Stage C scores small molecules given as SMILES. Vaccines, antibodies, and other large molecules stay outside that path. A small-molecule drug also needs a PubChem structure, a named ChEMBL protein target, and an experimental RCSB structure. Each line below is taken from those lookups.",
                    "",
                ]
            )
            for row in targets:
                drug = row.get("drug") or "unnamed"
                note = row.get("note") or "no lookup note was recorded"
                if row.get("eligible_for_stage_c"):
                    lines.append(f"- {drug}: the lookup records allow scoring. {note}.")
                else:
                    lines.append(f"- {drug}: scoring stayed off. {note}.")
            lines.append("")

    dock_path = run_dir / "stage_c" / "diffdock_results.csv"
    boltz_path = run_dir / "stage_c" / "boltz2_results.csv"
    if dock_path.is_file():
        lines.extend(["## Molecule scores", "", "DiffDock confidence is pose plausibility, not affinity. Boltz-2 scores are model outputs.", ""])
        for row in read_csv(dock_path):
            lines.extend(
                [
                    f"### {plain(row.get('drug') or 'drug')} / {plain(row.get('candidate') or 'candidate')}",
                    f"- Role: {plain(row.get('role') or 'not stated')}",
                    f"- DiffDock confidence: {plain(row.get('diffdock_confidence') or 'missing')}",
                    f"- Status: {plain(row.get('status') or 'not stated')}",
                    "",
                ]
            )
    if boltz_path.is_file():
        for row in read_csv(boltz_path):
            lines.extend(
                [
                    f"### {plain(row.get('drug') or 'drug')} / {plain(row.get('candidate') or 'candidate')} run {plain(row.get('run') or '')}",
                    f"- Affinity: {plain(row.get('affinity_pred_value') or 'missing')}",
                    f"- Binding probability: {plain(row.get('binding_probability') or 'missing')}",
                    f"- Status: {plain(row.get('status') or 'not stated')}",
                    "",
                ]
            )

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
            lines.extend(
                [
                    "## KERMT predictions",
                    "",
                    "Each molecule is listed separately. Values are model hypotheses, not lab measurements.",
                    "",
                ]
            )
            for row in rows:
                lines.extend([kermt_card(row), ""])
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
            "Research output only. Not medical advice. Model scores are hypotheses, not clinical proof.",
            "",
        ]
    )
    report = run_dir / "REPORT.md"
    write_text(report, "\n".join(lines))
    write_json(run_dir / "stage_e" / "status.json", {"stage": "E", "ran": True})
    _write_pdf(run_dir, manifest, studies, targets, stage_c, stage_d, run_dir / "REPORT.pdf")
    return report


def _xml(text: Any) -> str:
    return escape(plain(text))


def _write_pdf(
    run_dir: Path,
    manifest: dict[str, Any],
    studies: list[dict[str, Any]],
    targets: list[dict[str, Any]],
    stage_c: dict[str, Any],
    stage_d: dict[str, Any],
    pdf_path: Path,
) -> None:
    styles = getSampleStyleSheet()
    title = _report_title(manifest)
    story: list[Any] = [
        Paragraph(f"{_xml(title)} — evidence report", styles["Title"]),
        Paragraph(
            "This report is research output. It is not medical advice, not a diagnosis, and not a treatment recommendation. Every model score is a hypothesis.",
            styles["BodyText"],
        ),
        Spacer(1, 8),
        Paragraph(f"Retrieved: {_xml(_when(manifest.get('retrieved_utc')))}", styles["BodyText"]),
        Paragraph(f"Search terms: {_xml(', '.join(manifest.get('search_terms') or []))}", styles["BodyText"]),
        Paragraph(f"Unique studies: {_xml(manifest.get('unique_studies'))}", styles["BodyText"]),
        Paragraph(
            f"Studies with posted results: {_xml(manifest.get('studies_with_posted_results'))}",
            styles["BodyText"],
        ),
        Paragraph(f"Studies deep-read: {_xml(manifest.get('studies_deep_read'))}", styles["BodyText"]),
        Spacer(1, 10),
        Paragraph("Stage status", styles["Heading2"]),
        Paragraph("Stage A ran. Source: ClinicalTrials.gov API v2, no key.", styles["BodyText"]),
        Paragraph(
            f"Stage B {'ran' if targets or (run_dir / 'stage_b' / 'status.json').is_file() else 'did not run'}. Sources: ChEMBL, PubChem, RCSB PDB.",
            styles["BodyText"],
        ),
        Paragraph(
            f"Stage C {'ran' if stage_c.get('ran') else 'did not run'}. {_xml(public_stage_note('C', stage_c))}",
            styles["BodyText"],
        ),
        Paragraph(
            f"Stage D {'ran' if stage_d.get('ran') else 'did not run'}. {_xml(public_stage_note('D', stage_d))}",
            styles["BodyText"],
        ),
        Spacer(1, 10),
        Paragraph("Trial evidence — studies with posted results", styles["Heading2"]),
        Paragraph(
            "Each study is listed separately. Open the ClinicalTrials.gov link for the full posted results table.",
            styles["BodyText"],
        ),
        Spacer(1, 8),
    ]
    if not studies:
        story.append(Paragraph("No studies with posted results were deep-read.", styles["BodyText"]))
    for study in studies:
        nct = plain(study.get("nct") or "NCT unknown")
        url = study.get("url") or f"https://clinicaltrials.gov/study/{nct}"
        story.append(
            Paragraph(
                f'<link href="{_xml(url)}"><font color="blue">{_xml(nct)}</font></link>',
                styles["Heading3"],
            )
        )
        story.append(Paragraph(_xml(study.get("briefTitle") or "Untitled study"), styles["Heading4"]))
        bullets = [
            f"Status: {_xml(study.get('status') or 'not stated')}",
            f"Enrollment: {_xml((study.get('enrollment') or {}).get('count', 'not stated'))}",
            f"Design: {_xml(study.get('designSummary') or 'not stated')}",
            f"Interventions: {_xml(short_interventions(study.get('interventionNames') or []))}",
        ]
        outcome_title, bits, extra = outcome_values(study)
        bullets.append(f"Primary outcome: {_xml(outcome_title)}")
        bullets.extend(_xml(bit) for bit in bits)
        if extra:
            bullets.append(f"{extra} more group values are on the ClinicalTrials.gov record")
        bullets.append(
            f"Adverse events: {_xml(((study.get('adverseEvents') or {}).get('summary') or 'not posted'))}"
        )
        story.append(
            ListFlowable(
                [ListItem(Paragraph(item, styles["BodyText"])) for item in bullets],
                bulletType="bullet",
                leftIndent=18,
            )
        )
        story.append(Spacer(1, 10))

    if targets:
        story.append(Paragraph("Targets and structures", styles["Heading2"]))
        for row in targets:
            story.append(Paragraph(_xml(row.get("drug") or "unnamed"), styles["Heading3"]))
            pdb = row.get("pdb")
            pdb_text = (
                f'<link href="https://www.rcsb.org/structure/{_xml(pdb)}"><font color="blue">{_xml(pdb)}</font></link>'
                if pdb
                else "none"
            )
            story.append(
                ListFlowable(
                    [
                        ListItem(Paragraph(f"Target: {_xml(row.get('target') or 'not named')}", styles["BodyText"])),
                        ListItem(Paragraph(f"PDB: {pdb_text}", styles["BodyText"])),
                        ListItem(
                            Paragraph(
                                f"Stage C eligible: {'yes' if row.get('eligible_for_stage_c') else 'no'}",
                                styles["BodyText"],
                            )
                        ),
                        ListItem(Paragraph(f"Note: {_xml(row.get('note') or 'none')}", styles["BodyText"])),
                    ],
                    bulletType="bullet",
                    leftIndent=18,
                )
            )
            story.append(Spacer(1, 8))
        if not stage_c.get("ran"):
            story.append(Paragraph("Why molecule scoring did not run", styles["Heading2"]))
            story.append(Paragraph(_xml(public_stage_note("C", stage_c)), styles["BodyText"]))
            story.append(
                Paragraph(
                    "Stage C scores small molecules given as SMILES. Vaccines, antibodies, and other large molecules stay outside that path. A small-molecule drug also needs a PubChem structure, a named ChEMBL protein target, and an experimental RCSB structure.",
                    styles["BodyText"],
                )
            )
            for row in targets:
                drug = row.get("drug") or "unnamed"
                note = row.get("note") or "no lookup note was recorded"
                status = "the lookup records allow scoring" if row.get("eligible_for_stage_c") else "scoring stayed off"
                story.append(Paragraph(_xml(f"{drug}: {status}. {note}."), styles["BodyText"]))
            story.append(Spacer(1, 8))

    pred = first_existing(
        [
            run_dir / "stage_d" / "predictions.csv",
            run_dir / "stage_d" / "predictions_lmd_v11.csv",
        ]
    )
    story.append(Paragraph("KERMT predictions", styles["Heading2"]))
    if pred and stage_d.get("ran"):
        story.append(Paragraph(_xml(public_stage_note("D", stage_d)), styles["BodyText"]))
        story.append(
            Paragraph(
                "Each molecule is listed separately. Values are model hypotheses, not lab measurements.",
                styles["BodyText"],
            )
        )
        for row in read_csv(pred):
            story.append(Paragraph(_xml(row.get("name") or "unnamed molecule"), styles["Heading3"]))
            for line in kermt_card(row).splitlines():
                cleaned = line.replace("**", "").lstrip("# ").strip()
                if cleaned:
                    story.append(Paragraph(_xml(cleaned), styles["BodyText"]))
            story.append(Spacer(1, 8))
        story.append(
            Paragraph(
                "Unreliable endpoints: CYP2C8_inhibition and CL_total_monkey perform worse than guessing the dataset average. Do not use them.",
                styles["BodyText"],
            )
        )
    else:
        story.append(
            Paragraph("Stage D did not produce predictions. Nothing was substituted.", styles["BodyText"])
        )
    story.extend(
        [
            Spacer(1, 10),
            Paragraph("Limits", styles["Heading2"]),
            Paragraph("Posted trial results are registry records. They do not by themselves prove that a treatment works.", styles["BodyText"]),
            Paragraph("Docking, binding, and ADMET numbers are model hypotheses.", styles["BodyText"]),
            Paragraph("A missing stage stays missing. The report does not fill that gap with estimates.", styles["BodyText"]),
            Spacer(1, 10),
            Paragraph(
                "Research output only. Not medical advice. Model scores are hypotheses, not clinical proof.",
                styles["Italic"],
            ),
        ]
    )
    SimpleDocTemplate(
        str(pdf_path),
        pagesize=letter,
        title=f"{title} evidence report",
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
        topMargin=0.75 * inch,
        bottomMargin=0.75 * inch,
    ).build(story)

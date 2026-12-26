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

"""Readable markdown cards for the public Space and the cited report."""

from __future__ import annotations

from typing import Any

MAX_INTERVENTIONS = 5
MAX_OUTCOME_VALUES = 3
MAX_FALLBACK_CHARS = 280


def plain(text: Any) -> str:
    cleaned = str(text or "").replace("\n", " ").replace("|", "/").strip()
    return cleaned


def short_interventions(names: list[str] | None, limit: int = MAX_INTERVENTIONS) -> str:
    cleaned = [plain(name) for name in (names or []) if plain(name)]
    if not cleaned:
        return "none listed"
    shown = cleaned[:limit]
    extra = len(cleaned) - len(shown)
    text = ", ".join(shown)
    if extra:
        text += f", and {extra} more"
    return text


def outcome_values(study: dict[str, Any]) -> tuple[str, list[str], int]:
    outcomes = study.get("primaryOutcomes") or []
    if outcomes:
        first = outcomes[0]
        title = plain(first.get("title") or "Primary outcome")
        values = [
            item
            for item in (first.get("values") or [])
            if item.get("value") not in (None, "")
        ]
        bits = []
        for item in values[:MAX_OUTCOME_VALUES]:
            label = plain(item.get("group") or "group")
            unit = f" {plain(item.get('unit'))}" if item.get("unit") else ""
            bits.append(f"{label}: {plain(item.get('value'))}{unit}")
        extra = max(0, len(values) - len(bits))
        if not bits:
            return title, ["no value posted"], 0
        return title, bits, extra
    headline = plain(study.get("headline") or "no primary outcome posted")
    if len(headline) > MAX_FALLBACK_CHARS:
        headline = headline[: MAX_FALLBACK_CHARS - 3].rstrip() + "..."
    return "Primary outcome", [headline], 0


def short_outcome(study: dict[str, Any]) -> str:
    title, bits, extra = outcome_values(study)
    text = f"{title}: " + "; ".join(bits)
    if extra:
        text += f"; and {extra} more group values on the ClinicalTrials.gov record"
    return text


def study_card(study: dict[str, Any], *, detail: bool = False) -> str:
    nct = plain(study.get("nct") or "NCT unknown")
    url = study.get("url") or (f"https://clinicaltrials.gov/study/{nct}" if nct.startswith("NCT") else "")
    title = plain(study.get("briefTitle") or "Untitled study")
    heading = f"### [{nct}]({url})" if url else f"### {nct}"
    lines = [
        heading,
        f"**{title}**",
        "",
        f"- Status: {plain(study.get('status') or 'not stated')}",
    ]
    if detail:
        enrollment = (study.get("enrollment") or {}).get("count", "not stated")
        lines.append(f"- Enrollment: {plain(enrollment)}")
        lines.append(f"- Design: {plain(study.get('designSummary') or 'not stated')}")
    title_text, bits, extra = outcome_values(study)
    lines.extend(
        [
            f"- Interventions: {short_interventions(study.get('interventionNames') or [])}",
            f"- Primary outcome: {title_text}",
        ]
    )
    for bit in bits:
        lines.append(f"  - {bit}")
    if extra:
        lines.append(f"  - {extra} more group values are on the ClinicalTrials.gov record")
    if detail:
        adverse = ((study.get("adverseEvents") or {}).get("summary") or "not posted")
        lines.append(f"- Adverse events: {plain(adverse)}")
    if url:
        lines.append(f"- Full posted results: [{nct} on ClinicalTrials.gov]({url})")
    return "\n".join(lines)


def target_card(row: dict[str, Any]) -> str:
    drug = plain(row.get("drug") or "unnamed")
    pdb = row.get("pdb")
    pdb_text = f"[{pdb}](https://www.rcsb.org/structure/{pdb})" if pdb else "none"
    eligible = "yes" if row.get("eligible_for_stage_c") else "no"
    return "\n".join(
        [
            f"### {drug}",
            f"- Target: {plain(row.get('target') or 'not named')}",
            f"- Source: {plain(row.get('target_source') or 'none')}",
            f"- PDB: {pdb_text}",
            f"- Stage C eligible: {eligible}",
            f"- Note: {plain(row.get('note') or 'none')}",
        ]
    )


KERMT_GROUPS = (
    (
        "Solubility and absorption",
        (
            ("kinetic_logSaq", "Kinetic solubility"),
            ("thermo_logSaq", "Thermodynamic solubility"),
            ("LogD_pH_7.4", "LogD at pH 7.4"),
            ("Papp_Caco2", "Caco-2 permeability"),
            ("Pgp_human", "Human P-gp"),
        ),
    ),
    (
        "Clearance",
        (
            ("CL_microsome_human", "Human microsomal clearance"),
            ("CL_total_human", "Human total clearance"),
            ("CL_microsome_mouse", "Mouse microsomal clearance"),
            ("CL_microsome_rat", "Rat microsomal clearance"),
            ("CL_total_dog", "Dog total clearance"),
            ("CL_total_monkey", "Monkey total clearance"),
            ("CL_total_rat", "Rat total clearance"),
        ),
    ),
    (
        "Liver enzymes",
        (
            ("CYP3A4_inhibition", "CYP3A4 inhibition"),
            ("CYP2D6_inhibition", "CYP2D6 inhibition"),
            ("CYP2C9_inhibition", "CYP2C9 inhibition"),
            ("CYP2C8_inhibition", "CYP2C8 inhibition"),
        ),
    ),
    (
        "Plasma binding and distribution",
        (
            ("Human_fraction_unbound_plasma", "Human unbound plasma fraction"),
            ("Rat_fraction_unbound_plasma", "Rat unbound plasma fraction"),
            ("Dog_fraction_unbound_plasma", "Dog unbound plasma fraction"),
            ("Monkey_fraction_unbound_plasma", "Monkey unbound plasma fraction"),
            ("VDss_human", "Human volume of distribution"),
            ("VDss_rat", "Rat volume of distribution"),
            ("VDss_dog", "Dog volume of distribution"),
            ("VDss_monkey", "Monkey volume of distribution"),
        ),
    ),
    (
        "Heart channel",
        (("hERG_binding", "hERG binding"),),
    ),
)
UNRELIABLE_KERMT = {"CYP2C8_inhibition", "CL_total_monkey"}


def _rounded(value: Any) -> str:
    text = plain(value)
    if not text:
        return "missing"
    try:
        return f"{float(text):.3f}"
    except ValueError:
        return text


def kermt_card(row: dict[str, Any]) -> str:
    name = plain(row.get("name") or "unnamed molecule")
    role = plain(row.get("role") or "molecule")
    target = plain(row.get("target") or "target not named")
    lines = [
        f"### {name}",
        f"- Role: {role}",
        f"- Target named in the lookup: {target}",
        "",
        "These numbers are KERMT hypotheses in the model's own units. They are not clinical measurements.",
        "",
    ]
    for heading, fields in KERMT_GROUPS:
        lines.append(f"**{heading}**")
        for key, label in fields:
            note = " Do not use this endpoint." if key in UNRELIABLE_KERMT else ""
            lines.append(f"- {label}: {_rounded(row.get(key))}{note}")
        lines.append("")
    return "\n".join(lines).rstrip()


def public_stage_note(stage: str, status: dict[str, Any]) -> str:
    if status.get("ran"):
        molecules = status.get("molecules")
        source = plain(status.get("source") or "")
        if molecules:
            extra = f" from {source}" if source else ""
            return f"KERMT wrote predictions for {molecules} molecule(s){extra}."
        return plain(status.get("note") or status.get("reason") or "finished")
    reason = plain(status.get("reason") or status.get("note") or "")
    if stage == "D":
        return reason or "KERMT did not run, so no ADMET numbers were produced."
    if stage == "C" and status.get("blocked"):
        return reason or (
            "The hosted provider refused this call. "
            "That refusal is a hard stop. No substitute scores were generated."
        )
    if stage == "C" and "NVIDIA_API_KEY is missing" in reason:
        return "No NVIDIA key was provided, so molecule scores were skipped. No scores were invented."
    if stage == "C" and (
        "no drug with a small-molecule structure" in reason
        or "scores small molecules given as SMILES" in reason
    ):
        return (
            "Stage C scores small molecules given as SMILES. "
            "Vaccines, antibodies, and other large molecules stay outside that path. "
            "No looked-up drug had a small-molecule structure, a named protein target, "
            "and an experimental structure. No scores were invented."
        )
    return reason or "This stage did not run."

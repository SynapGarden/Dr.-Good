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

"""Stage A: fetch ClinicalTrials.gov records and read studies with posted results."""

from __future__ import annotations

import datetime
import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import fetch_trials
from drgood.display import study_card
from drgood.http import get_json, session
from drgood.io_util import write_csv, write_json, write_text

STUDY_URL = "https://clinicaltrials.gov/api/v2/studies/{nct}"


def _has_results(value: Any) -> bool:
    return value is True or str(value).lower() == "true"


def _design_summary(study: dict[str, Any]) -> str:
    design = ((study.get("protocolSection") or {}).get("designModule") or {}).get("designInfo") or {}
    allocation = design.get("allocation") or "allocation not stated"
    model = design.get("interventionModel") or "model not stated"
    return f"{allocation}, {model}"


def _interventions(study: dict[str, Any]) -> list[dict[str, str]]:
    arms = (study.get("protocolSection") or {}).get("armsInterventionsModule") or {}
    out = []
    for item in arms.get("interventions") or []:
        name = (item.get("name") or "").strip()
        if name:
            out.append({"type": item.get("type") or "", "name": name})
    return out


def _primary_outcomes(study: dict[str, Any]) -> list[dict[str, Any]]:
    results = study.get("resultsSection") or {}
    measures = ((results.get("outcomeMeasuresModule") or {}).get("outcomeMeasures")) or []
    extracted = []
    for measure in measures:
        if (measure.get("type") or "").upper() != "PRIMARY":
            continue
        groups = {g.get("id"): g.get("title") or g.get("id") for g in measure.get("groups") or []}
        values = []
        for klass in measure.get("classes") or []:
            for category in klass.get("categories") or []:
                for measurement in category.get("measurements") or []:
                    group_id = measurement.get("groupId")
                    values.append(
                        {
                            "group": groups.get(group_id, group_id),
                            "value": measurement.get("value"),
                            "unit": measure.get("unitOfMeasure"),
                        }
                    )
        extracted.append(
            {
                "title": measure.get("title") or "",
                "unit": measure.get("unitOfMeasure") or "",
                "time_frame": measure.get("timeFrame") or "",
                "values": values,
            }
        )
    return extracted


def _adverse_events(study: dict[str, Any]) -> dict[str, Any]:
    module = ((study.get("resultsSection") or {}).get("adverseEventsModule")) or {}
    groups = []
    deaths = 0
    serious = 0
    deaths_known = True
    serious_known = True
    at_risk = 0
    for group in module.get("eventGroups") or []:
        row = {
            "title": group.get("title") or group.get("id"),
            "deaths": group.get("deathsNumAffected"),
            "deaths_at_risk": group.get("deathsNumAtRisk"),
            "serious": group.get("seriousNumAffected"),
            "serious_at_risk": group.get("seriousNumAtRisk"),
        }
        groups.append(row)
        if row["deaths"] is None:
            deaths_known = False
        else:
            deaths += int(row["deaths"])
        if row["serious"] is None:
            serious_known = False
        else:
            serious += int(row["serious"])
        if row["deaths_at_risk"] is not None:
            at_risk += int(row["deaths_at_risk"])
    if not groups:
        return {"posted": False, "groups": [], "summary": "not posted"}
    death_text = str(deaths) if deaths_known else f"{deaths}+ (some groups not posted)"
    serious_text = str(serious) if serious_known else f"{serious}+ (some groups not posted)"
    denom = f" of {at_risk}" if at_risk else ""
    return {
        "posted": True,
        "groups": groups,
        "deaths": deaths if deaths_known else None,
        "serious": serious if serious_known else None,
        "at_risk": at_risk or None,
        "summary": f"serious AEs {serious_text}{denom}; deaths {death_text}{denom}",
    }


def _headline(outcomes: list[dict[str, Any]]) -> str:
    if not outcomes:
        return "no primary outcome posted"
    first = outcomes[0]
    bits = []
    for item in first.get("values") or []:
        if item.get("value") in (None, ""):
            continue
        label = item.get("group") or "group"
        unit = f" {item['unit']}" if item.get("unit") else ""
        bits.append(f"{label}: {item['value']}{unit}")
    if not bits:
        return f"{first.get('title')}: no value posted"
    return f"{first.get('title')}: " + "; ".join(bits)


def summarize_study(study: dict[str, Any]) -> dict[str, Any]:
    protocol = study.get("protocolSection") or {}
    ident = protocol.get("identificationModule") or {}
    status = protocol.get("statusModule") or {}
    design = protocol.get("designModule") or {}
    enrollment = design.get("enrollmentInfo") or {}
    outcomes = _primary_outcomes(study)
    interventions = _interventions(study)
    return {
        "nct": ident.get("nctId"),
        "briefTitle": ident.get("briefTitle") or "",
        "status": status.get("overallStatus") or "",
        "phase": design.get("phases") or [],
        "enrollment": enrollment,
        "designSummary": _design_summary(study),
        "interventions": interventions,
        "interventionNames": [item["name"] for item in interventions],
        "primaryOutcomes": outcomes,
        "headline": _headline(outcomes),
        "adverseEvents": _adverse_events(study),
        "url": f"https://clinicaltrials.gov/study/{ident.get('nctId')}",
        "hasResults": study.get("hasResults"),
    }


def run(
    run_dir: Path,
    terms: list[str],
    *,
    field: str = "cond",
    slug: str,
    max_deep_reads: int | None = None,
    agg: str | None = None,
    listing_fields: str | None = None,
    count_all_unique: bool = False,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    retrieved = datetime.datetime.now(datetime.timezone.utc)
    unique_studies = None
    if count_all_unique:
        if progress:
            progress("Counting unique ClinicalTrials.gov studies")
        counted, _ = fetch_trials.fetch(
            terms,
            field,
            fields=fetch_trials.NCT_FIELDS,
            progress=progress,
        )
        unique_studies = len(counted)
        if progress:
            progress(f"Found {unique_studies} unique studies. Fetching studies with posted results")
    studies, provenance = fetch_trials.fetch(
        terms,
        field,
        agg=agg,
        fields=listing_fields,
        progress=progress,
    )
    rows = [fetch_trials.flatten(nct, study) for nct, study in sorted(studies.items())]
    csv_path = run_dir / f"trials_{slug}_{retrieved:%Y-%m-%d}.csv"
    write_csv(csv_path, rows, fieldnames=list(rows[0].keys()) if rows else ["nct"])

    with_results = [row for row in rows if _has_results(row.get("hasResults"))]
    selected = with_results[:max_deep_reads] if max_deep_reads is not None else with_results
    if unique_studies is None:
        unique_studies = len(rows)

    sess = session()
    detailed = []
    raw_dir = run_dir / "stage_a" / "records"
    raw_dir.mkdir(parents=True, exist_ok=True)
    for index, row in enumerate(selected, start=1):
        if progress:
            progress(f"Deep-reading {row['nct']} ({index} of {len(selected)})")
        record = get_json(sess, STUDY_URL.format(nct=row["nct"]))
        write_json(raw_dir / f"{row['nct']}.json", record)
        detailed.append(summarize_study(record))

    write_json(run_dir / "stage_a" / "studies_with_results.json", detailed)
    lines = [
        f"# Stage A — {len(detailed)} studies with posted results",
        "",
        "This summary is research output from public registry records. It is not medical advice.",
        f"Retrieved {retrieved.isoformat()} from ClinicalTrials.gov API v2.",
        f"Search terms: {', '.join(terms)}.",
        f"Unique studies found: {unique_studies}. Studies with posted results: {len(with_results)}.",
        "",
    ]
    for item in detailed:
        lines.extend([study_card(item, detail=True), ""])
    write_text(run_dir / "stage_a" / "summary.md", "\n".join(lines))

    manifest = {
        "indication_slug": slug,
        "search_terms": terms,
        "query_field": f"query.{field}",
        "api_base": fetch_trials.API,
        "retrieved_utc": retrieved.isoformat(),
        "unique_studies": unique_studies,
        "studies_with_posted_results": len(with_results),
        "studies_deep_read": len(detailed),
        "agg_filters": agg,
        "per_term": provenance,
        "csv": csv_path.name,
        "csv_sha256": hashlib.sha256(csv_path.read_bytes()).hexdigest(),
        "platform_note": "Stage A needs no API key.",
    }
    write_json(run_dir / "manifest.json", manifest)
    write_json(
        run_dir / "stage_a" / "status.json",
        {
            "stage": "A",
            "ran": True,
            "unique_studies": unique_studies,
            "studies_with_posted_results": len(with_results),
            "studies_deep_read": len(detailed),
        },
    )
    return manifest

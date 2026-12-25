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

"""Stage B: resolve small-molecule targets and experimental PDB structures."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from urllib.parse import quote

from drgood.http import get_json, request, session
from drgood.io_util import read_json, write_json, write_text

PUBCHEM = "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/{name}/property/CanonicalSMILES,IsomericSMILES/JSON"
CHEMBL_SEARCH = "https://www.ebi.ac.uk/chembl/api/data/molecule/search.json"
CHEMBL_MECH = "https://www.ebi.ac.uk/chembl/api/data/mechanism.json"
CHEMBL_TARGET = "https://www.ebi.ac.uk/chembl/api/data/target/{target_id}.json"
RCSB_SEARCH = "https://search.rcsb.org/rcsbsearch/v2/query"
RCSB_ENTRY = "https://data.rcsb.org/rest/v1/core/entry/{pdb}"
RCSB_POLYMER = "https://data.rcsb.org/rest/v1/core/polymer_entity/{pdb}/{entity}"
DOCKABLE_TARGET_TYPES = {"SINGLE PROTEIN", "PROTEIN COMPLEX", "PROTEIN COMPLEX GROUP"}
RCSB_PDB = "https://files.rcsb.org/download/{pdb}.pdb"

SKIP_TYPES = {"BEHAVIORAL", "DEVICE", "PROCEDURE", "RADIATION", "DIETARY_SUPPLEMENT", "COMBINATION_PRODUCT", "DIAGNOSTIC_TEST"}
DOSAGE_WORDS = {
    "injection",
    "injections",
    "injectable",
    "tablet",
    "tablets",
    "capsule",
    "capsules",
    "liposome",
    "liposomes",
    "liposomal",
    "oral",
    "intravenous",
    "iv",
    "solution",
    "suspension",
    "infusion",
    "for",
    "and",
    "the",
    "of",
    "with",
    "hydrochloride",
    "sodium",
    "potassium",
}


def _safe_json(sess, url: str, **kwargs) -> Any | None:
    try:
        response = request(sess, "GET", url, **kwargs)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()
    except Exception:
        return None


def name_variants(name: str) -> list[str]:
    variants = []
    seen = set()

    def add(value: str) -> None:
        cleaned = " ".join(value.split()).strip(" -_,;/")
        key = cleaned.lower()
        if cleaned and key not in seen:
            seen.add(key)
            variants.append(cleaned)

    add(name)
    tokens = re.findall(r"[A-Za-z0-9]+(?:'[A-Za-z]+)?", name)
    kept = [token for token in tokens if token.lower() not in DOSAGE_WORDS]
    if kept:
        add(" ".join(kept))
        if len(kept) > 1:
            add(kept[0])
    return variants


def significant_tokens(name: str) -> set[str]:
    return {
        token.lower()
        for token in re.findall(r"[A-Za-z0-9]+", name)
        if token.lower() not in DOSAGE_WORDS and len(token) >= 3
    }


def molecule_names(molecule: dict[str, Any]) -> list[str]:
    names = []
    if molecule.get("pref_name"):
        names.append(str(molecule["pref_name"]))
    for item in molecule.get("molecule_synonyms") or []:
        synonym = item.get("molecule_synonym") or item.get("synonyms")
        if synonym:
            names.append(str(synonym))
    return names


def score_molecule(molecule: dict[str, Any], variants: list[str]) -> int:
    names = molecule_names(molecule)
    lowered = {item.lower() for item in names}
    score = 0
    for variant in variants:
        if variant.lower() in lowered:
            score = max(score, 100)
        query_tokens = significant_tokens(variant)
        for candidate in names:
            candidate_tokens = significant_tokens(candidate)
            if query_tokens and query_tokens <= candidate_tokens:
                score = max(score, 60)
            elif query_tokens and query_tokens & candidate_tokens:
                score = max(score, 25)
    if (molecule.get("molecule_type") or "").lower() == "small molecule":
        score += 10
    if molecule.get("pref_name"):
        score += 5
    return score


def lookup_pubchem(sess, name: str) -> dict[str, Any] | None:
    for variant in name_variants(name):
        data = _safe_json(sess, PUBCHEM.format(name=quote(variant)))
        props = ((data or {}).get("PropertyTable") or {}).get("Properties") or []
        if not props:
            continue
        row = props[0]
        smiles = row.get("SMILES") or row.get("CanonicalSMILES") or row.get("ConnectivitySMILES")
        if smiles:
            return {"cid": row.get("CID"), "smiles": smiles, "query": variant}
    return None


def _target_details(sess, target_id: str | None) -> dict[str, Any]:
    if not target_id:
        return {}
    target = _safe_json(sess, CHEMBL_TARGET.format(target_id=target_id)) or {}
    uniprots = []
    for component in target.get("target_components") or []:
        accession = component.get("accession")
        if accession and accession not in uniprots:
            uniprots.append(accession)
    return {
        "target_name": target.get("pref_name"),
        "target_type": target.get("target_type"),
        "uniprot": uniprots[0] if uniprots else None,
        "uniprots": uniprots,
    }


def lookup_chembl(sess, name: str) -> dict[str, Any] | None:
    variants = name_variants(name)
    molecules: dict[str, dict[str, Any]] = {}
    for variant in variants:
        data = _safe_json(sess, CHEMBL_SEARCH, params={"q": variant})
        for molecule in (data or {}).get("molecules") or []:
            chembl_id = molecule.get("molecule_chembl_id")
            if chembl_id:
                molecules[chembl_id] = molecule
    ranked = sorted(
        molecules.values(),
        key=lambda molecule: score_molecule(molecule, variants),
        reverse=True,
    )
    ranked = [molecule for molecule in ranked if score_molecule(molecule, variants) >= 25]
    if not ranked:
        return None

    best: dict[str, Any] | None = None
    top_score = score_molecule(ranked[0], variants)
    candidates = ranked[:1] if top_score >= 60 else ranked[:8]
    for molecule in candidates:
        chembl_id = molecule.get("molecule_chembl_id")
        mech_data = _safe_json(sess, CHEMBL_MECH, params={"molecule_chembl_id": chembl_id}) if chembl_id else None
        mechanisms = (mech_data or {}).get("mechanisms") or []
        chosen_mech = None
        details: dict[str, Any] = {}
        fallback_mech = None
        fallback_details: dict[str, Any] = {}
        for mechanism in mechanisms:
            candidate = _target_details(sess, mechanism.get("target_chembl_id"))
            if (candidate.get("target_type") or "") in DOCKABLE_TARGET_TYPES and candidate.get("uniprots"):
                chosen_mech = mechanism
                details = candidate
                break
            if fallback_mech is None:
                fallback_mech = mechanism
                fallback_details = candidate
            elif not fallback_details.get("uniprots") and candidate.get("uniprots"):
                fallback_mech = mechanism
                fallback_details = candidate
        if chosen_mech is None:
            chosen_mech = fallback_mech
            details = fallback_details
        row = {
            "chembl_id": chembl_id,
            "pref_name": molecule.get("pref_name"),
            "molecule_type": molecule.get("molecule_type"),
            "mechanism": (chosen_mech or {}).get("mechanism_of_action"),
            "target_chembl_id": (chosen_mech or {}).get("target_chembl_id"),
            "target_name": details.get("target_name"),
            "target_type": details.get("target_type"),
            "uniprot": details.get("uniprot"),
            "uniprots": details.get("uniprots") or [],
            "source": "ChEMBL",
            "match_score": score_molecule(molecule, variants),
        }
        if best is None:
            best = row
        if (row.get("target_type") or "") in DOCKABLE_TARGET_TYPES and row.get("uniprots"):
            return row
        if best.get("mechanism") is None and row.get("mechanism"):
            best = row
    return best


def _rcsb_search(sess, query: dict[str, Any], rows: int = 10) -> list[str]:
    payload = {
        "query": query,
        "return_type": "entry",
        "request_options": {
            "paginate": {"start": 0, "rows": rows},
            "results_content_type": ["experimental"],
            "sort": [{"sort_by": "rcsb_entry_info.resolution_combined", "direction": "asc"}],
        },
    }
    response = request(sess, "POST", RCSB_SEARCH, json=payload, headers={"Content-Type": "application/json"})
    if response.status_code != 200:
        return []
    hits = (response.json() or {}).get("result_set") or []
    return [hit["identifier"] for hit in hits if hit.get("identifier")]


def search_rcsb_by_uniprot(sess, uniprot: str) -> list[str]:
    return _rcsb_search(
        sess,
        {
            "type": "terminal",
            "service": "text",
            "parameters": {
                "attribute": "rcsb_polymer_entity_container_identifiers.reference_sequence_identifiers.database_accession",
                "operator": "exact_match",
                "value": uniprot,
            },
        },
        rows=15,
    )


def search_rcsb_by_uniprot_and_name(sess, uniprot: str, name: str) -> list[str]:
    return _rcsb_search(
        sess,
        {
            "type": "group",
            "logical_operator": "and",
            "nodes": [
                {
                    "type": "terminal",
                    "service": "text",
                    "parameters": {
                        "attribute": "rcsb_polymer_entity_container_identifiers.reference_sequence_identifiers.database_accession",
                        "operator": "exact_match",
                        "value": uniprot,
                    },
                },
                {"type": "terminal", "service": "full_text", "parameters": {"value": name}},
            ],
        },
        rows=8,
    )


def search_rcsb_by_name(sess, name: str) -> list[str]:
    return _rcsb_search(
        sess,
        {"type": "terminal", "service": "full_text", "parameters": {"value": name}},
        rows=8,
    )


def structure_matches_target(title: str, polymer_text: str, target_name: str | None) -> bool:
    haystack = f"{title} {polymer_text}".lower()
    if any(bad in haystack for bad in ("fab fragment", "antibody", "immunoglobulin")):
        return False
    tokens = [token for token in significant_tokens(target_name or "") if token not in {"receptor", "protein", "human"}]
    if not tokens:
        return True
    return any(token in haystack for token in tokens)


def choose_structure(
    sess,
    pdb_ids: list[str],
    target_name: str | None,
    uniprots: list[str],
) -> tuple[str | None, str | None]:
    ranked = []
    for pdb_id in pdb_ids:
        entry = _safe_json(sess, RCSB_ENTRY.format(pdb=pdb_id)) or {}
        title = ((entry.get("struct") or {}).get("title")) or ""
        polymer_bits = []
        matched_uniprot = None
        for entity in range(1, 8):
            polymer = _safe_json(sess, RCSB_POLYMER.format(pdb=pdb_id, entity=entity))
            if not polymer:
                break
            polymer_bits.append(((polymer.get("rcsb_polymer_entity") or {}).get("pdbx_description")) or "")
            for accession in polymer_uniprots(polymer):
                if accession in uniprots and matched_uniprot is None:
                    matched_uniprot = accession
        polymer_text = " ".join(polymer_bits)
        if not structure_matches_target(title, polymer_text, target_name) and matched_uniprot is None:
            continue
        title_l = title.lower()
        extracellular = "extracellular" in title_l or "extracellular" in polymer_text.lower()
        ligands = (entry.get("rcsb_entry_info") or {}).get("nonpolymer_entity_count") or 0
        combined = (entry.get("rcsb_entry_info") or {}).get("resolution_combined") or []
        resolution = combined[0] if combined else 99.0
        ranked.append((extracellular, 0 if ligands else 1, resolution, pdb_id, matched_uniprot or (uniprots[0] if uniprots else None)))
    if not ranked:
        return None, None
    ranked.sort()
    best = ranked[0]
    return best[3], best[4]


def search_rcsb_for_target(
    sess,
    uniprots: list[str],
    drug_names: list[str],
    target_name: str | None,
) -> tuple[str | None, str | None]:
    named_hits: list[str] = []
    for uniprot in uniprots:
        for name in drug_names:
            named_hits.extend(search_rcsb_by_uniprot_and_name(sess, uniprot, name))
    pdb_id, uniprot = choose_structure(sess, list(dict.fromkeys(named_hits)), target_name, uniprots)
    if pdb_id:
        return pdb_id, uniprot

    drug_hits: list[str] = []
    for name in drug_names:
        drug_hits.extend(search_rcsb_by_name(sess, name))
    pdb_id, uniprot = choose_structure(sess, list(dict.fromkeys(drug_hits)), target_name, uniprots)
    if pdb_id:
        return pdb_id, uniprot

    fallback: list[str] = []
    for uniprot in uniprots:
        fallback.extend(search_rcsb_by_uniprot(sess, uniprot))
    return choose_structure(sess, list(dict.fromkeys(fallback)), target_name, uniprots)


def polymer_uniprots(polymer: dict[str, Any]) -> list[str]:
    ids = ((polymer.get("rcsb_polymer_entity_container_identifiers") or {}).get("reference_sequence_identifiers") or [])
    return [row.get("database_accession") for row in ids if row.get("database_accession")]


def find_polymer_entity(sess, pdb_id: str, uniprot: str | None) -> dict[str, Any]:
    fallback = {}
    for entity in range(1, 12):
        polymer = _safe_json(sess, RCSB_POLYMER.format(pdb=pdb_id, entity=entity))
        if not polymer:
            break
        if not fallback:
            fallback = polymer
        if uniprot and uniprot in polymer_uniprots(polymer):
            return polymer
    return fallback


def fetch_structure(sess, pdb_id: str, dest_dir: Path, uniprot: str | None = None) -> dict[str, Any]:
    entry = get_json(sess, RCSB_ENTRY.format(pdb=pdb_id))
    polymer = find_polymer_entity(sess, pdb_id, uniprot)
    pdb_response = request(sess, "GET", RCSB_PDB.format(pdb=pdb_id), headers={"Accept": "text/plain"})
    pdb_response.raise_for_status()
    pdb_text = pdb_response.text
    dest_dir.mkdir(parents=True, exist_ok=True)
    pdb_path = dest_dir / f"{pdb_id}.pdb"
    pdb_path.write_text(pdb_text, encoding="utf-8")
    sequence = ((polymer.get("entity_poly") or {}).get("pdbx_seq_one_letter_code_can")) or ""
    sequence = "".join(ch for ch in sequence if ch.isalpha())
    resolution = None
    combined = (entry.get("rcsb_entry_info") or {}).get("resolution_combined") or []
    if combined:
        resolution = combined[0]
    return {
        "pdb": pdb_id,
        "title": ((entry.get("struct") or {}).get("title")) or "",
        "resolution_A": resolution,
        "method": ((entry.get("rcsb_entry_info") or {}).get("experimental_method")) or "",
        "sequence": sequence,
        "pdb_path": str(pdb_path),
    }


def collect_intervention_names(studies: list[dict[str, Any]]) -> list[str]:
    names = []
    seen = set()
    for study in studies:
        for item in study.get("interventions") or []:
            if (item.get("type") or "").upper() in SKIP_TYPES:
                continue
            name = (item.get("name") or "").strip()
            key = name.lower()
            if name and key not in seen:
                seen.add(key)
                names.append(name)
    return names


def run(run_dir: Path, max_drugs: int | None = None) -> dict[str, Any]:
    studies = read_json(run_dir / "stage_a" / "studies_with_results.json")
    names = collect_intervention_names(studies)
    if max_drugs is not None:
        names = names[:max_drugs]
    sess = session()
    rows = []
    structures_dir = run_dir / "stage_b" / "structures"
    for name in names:
        pubchem = lookup_pubchem(sess, name)
        chembl = lookup_chembl(sess, name)
        row: dict[str, Any] = {
            "drug": name,
            "lookup_name": (pubchem or {}).get("query") or name,
            "pubchem_cid": (pubchem or {}).get("cid"),
            "smiles": (pubchem or {}).get("smiles"),
            "chembl_id": (chembl or {}).get("chembl_id"),
            "chembl_name": (chembl or {}).get("pref_name"),
            "molecule_type": (chembl or {}).get("molecule_type"),
            "target": (chembl or {}).get("target_name") or (chembl or {}).get("mechanism"),
            "target_type": (chembl or {}).get("target_type"),
            "target_source": "ChEMBL" if chembl and (chembl.get("target_name") or chembl.get("mechanism")) else None,
            "uniprot": (chembl or {}).get("uniprot"),
            "pdb": None,
            "eligible_for_stage_c": False,
            "note": "",
        }
        if not pubchem:
            row["note"] = "no PubChem small-molecule structure found"
            rows.append(row)
            continue
        if not chembl or not (chembl.get("target_name") or chembl.get("mechanism")):
            row["note"] = "no ChEMBL target named for this molecule"
            rows.append(row)
            continue
        if (chembl.get("target_type") or "") not in DOCKABLE_TARGET_TYPES:
            row["note"] = "ChEMBL named a target, but it is not a single protein or protein complex"
            rows.append(row)
            continue
        if not (chembl.get("uniprots") or []):
            row["note"] = "ChEMBL named a target, but it is not a protein with a UniProt accession"
            rows.append(row)
            continue
        drug_names = []
        for candidate in [name, (chembl or {}).get("pref_name"), (pubchem or {}).get("query")]:
            if candidate and candidate not in drug_names:
                drug_names.append(candidate)
        pdb_id, matched_uniprot = search_rcsb_for_target(
            sess,
            chembl.get("uniprots") or [],
            drug_names,
            chembl.get("target_name"),
        )
        if matched_uniprot:
            row["uniprot"] = matched_uniprot
        if pdb_id:
            structure = fetch_structure(sess, pdb_id, structures_dir, matched_uniprot)
            row.update(
                {
                    "pdb": structure["pdb"],
                    "resolution_A": structure["resolution_A"],
                    "method": structure["method"],
                    "sequence": structure["sequence"],
                    "pdb_path": structure["pdb_path"],
                    "structure_title": structure["title"],
                }
            )
        else:
            row["note"] = "no experimental RCSB structure found for the named protein target"
        row["eligible_for_stage_c"] = bool(row.get("smiles") and row.get("pdb") and row.get("sequence"))
        if row["eligible_for_stage_c"] and not row["note"]:
            row["note"] = "small molecule with a named protein target and an experimental structure"
        rows.append(row)

    write_json(run_dir / "stage_b" / "targets.json", rows)
    lines = [
        "# Stage B — targets and experimental structures",
        "",
        "Target names come from ChEMBL mechanism records when those records exist. Structures come from the RCSB Protein Data Bank. This is research output, not clinical proof.",
        "",
        "| Drug | Target | Source | PDB | Eligible for Stage C | Note |",
        "|---|---|---|---|---|---|",
    ]
    for row in rows:
        lines.append(
            f"| {row['drug']} | {row.get('target') or 'not named'} | {row.get('target_source') or 'none'} | {row.get('pdb') or 'none'} | {row['eligible_for_stage_c']} | {row.get('note') or ''} |"
        )
    write_text(run_dir / "stage_b" / "summary.md", "\n".join(lines) + "\n")
    status = {
        "stage": "B",
        "ran": True,
        "drugs_considered": len(rows),
        "eligible_for_stage_c": sum(1 for row in rows if row["eligible_for_stage_c"]),
    }
    write_json(run_dir / "stage_b" / "status.json", status)
    return status

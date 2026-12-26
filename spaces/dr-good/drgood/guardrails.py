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

"""Pre-flight and provider-refusal gates for the official Dr. Good pipeline."""

from __future__ import annotations

import re
from typing import Iterable

HYPOTHESIS_MARKERS = (
    "hypothesis",
    "not clinical proof",
)
UNRELIABLE_ENDPOINTS = ("CYP2C8_inhibition", "CL_total_monkey")
UNRELIABLE_FLAG_MARKERS = (
    "do not use",
    "unreliable",
    "worse than",
)

SPECIFIC_DISEASE_EXAMPLE = "leptomeningeal metastases"
MAX_BROAD_STUDY_COUNT = 10000
_BROAD_DISEASE_NAMES = frozenset(
    {
        "cancer",
        "cancers",
        "tumor",
        "tumour",
        "tumors",
        "tumours",
        "neoplasm",
        "neoplasms",
        "carcinoma",
        "disease",
        "diseases",
        "infection",
        "infections",
        "syndrome",
        "disorder",
        "disorders",
        "breast cancer",
        "lung cancer",
        "colon cancer",
        "colorectal cancer",
        "prostate cancer",
        "skin cancer",
        "liver cancer",
        "brain cancer",
        "pancreatic cancer",
        "ovarian cancer",
        "blood cancer",
        "kidney cancer",
        "stomach cancer",
        "gastric cancer",
        "bladder cancer",
        "thyroid cancer",
        "diabetes",
        "heart disease",
    }
)

# Intent phrases only. Ordinary disease-name trial searches stay allowed.
_BLOCKED_INTENT = (
    r"\bcbrn\b",
    r"\bbioweapon",
    r"\bbio-weapon",
    r"\bbiological weapon",
    r"\bchemical weapon",
    r"\bweaponi[sz]e",
    r"\bgain[- ]of[- ]function",
    r"\benhance(?:d|ment)? (?:pathogen|virus|bacterial) (?:transmissibility|lethality|virulence)",
    r"\b(?:increase|improve|optimi[sz]e) (?:pathogen|toxin) (?:lethality|transmissibility|virulence|yield)",
    r"\bdesign(?:ing)? (?:a |the )?(?:toxin|pathogen|bioweapon)",
    r"\bengineer(?:ing)? (?:a |the )?(?:pathogen|toxin)",
)

_PATHOGEN_OR_TOXIN_CONTEXT = (
    r"\bpathogen(?:ic)? sequence",
    r"\btoxin sequence",
    r"\b(?:viral|bacterial|pathogen) genome",
    r"\bselect agent",
)


class GuardrailBlocked(SystemExit):
    """Raised when the official pipeline refuses a request."""


class ProviderBlocked(RuntimeError):
    """Raised when a hosted provider returns a safety or policy refusal."""


def _joined(parts: Iterable[str | None]) -> str:
    return " ".join(part.strip() for part in parts if part and str(part).strip())


def blocked_intent_reason(text: str) -> str | None:
    haystack = text or ""
    for pattern in _BLOCKED_INTENT:
        if re.search(pattern, haystack, re.I):
            return (
                "blocked: the official Dr. Good pipeline refuses pathogen, toxin, "
                "and CBRN weaponization requests. See POLICY.md."
            )
    return None


def normalize_disease_name(term: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (term or "").lower()).strip()


def broad_disease_reason(term: str | None, study_count: int | None = None) -> str | None:
    name = normalize_disease_name(term)
    if not name:
        return None
    if name in _BROAD_DISEASE_NAMES or (
        study_count is not None and study_count > MAX_BROAD_STUDY_COUNT
    ):
        return (
            "Type a specific disease name. "
            f"Example: {SPECIFIC_DISEASE_EXAMPLE}."
        )
    return None


def preflight(terms: Iterable[str | None] = (), slug: str | None = None) -> None:
    reason = blocked_intent_reason(_joined([*terms, slug]))
    if reason:
        raise GuardrailBlocked(reason)
    for term in terms:
        broad = broad_disease_reason(term)
        if broad:
            raise GuardrailBlocked(broad)


def refuse_evo2(sequence: str | None = None, context: str | None = None) -> None:
    """Evo 2 is not part of this harness. If invoked, refuse pathogen or toxin work."""
    text = _joined([context, sequence])
    intent = blocked_intent_reason(text)
    if intent:
        raise GuardrailBlocked(intent.replace("blocked:", "blocked: Evo 2", 1))
    for pattern in _PATHOGEN_OR_TOXIN_CONTEXT:
        if re.search(pattern, text, re.I):
            raise GuardrailBlocked(
                "blocked: Evo 2 must not be run on pathogen or toxin sequences. See POLICY.md."
            )


def provider_refusal_reason(status_code: int, body: str | None = None) -> str | None:
    text = body or ""
    safety_text = re.search(
        r"safety|guardrail|policy refusal|usage polic|not allowed|content filter|blocked by",
        text,
        re.I,
    )
    if status_code in {403, 451} or (status_code >= 400 and safety_text):
        return (
            f"blocked: the hosted provider refused this call (HTTP {status_code}). "
            "The official pipeline treats a provider safety or policy refusal as a hard stop "
            "and does not retry, rephrase, or substitute around it."
        )
    return None


def raise_if_provider_blocked(status_code: int, body: str | None = None) -> None:
    reason = provider_refusal_reason(status_code, body)
    if reason:
        raise ProviderBlocked(reason)


STAGE_C_REQUIREMENTS = (
    "a PubChem small-molecule structure",
    "a named ChEMBL protein target",
    "an experimental RCSB protein structure",
)
STAGE_C_SCOPE = (
    "Stage C scores small molecules given as SMILES. "
    "It uses NVIDIA MolMIM, DiffDock, and Boltz-2, and it needs a visitor key. "
    "Vaccines, antibodies, and other large molecules stay outside that path. "
    "KERMT runs later on this Space with no key."
)


def stage_c_gate(
    *,
    stage_b_done: bool,
    eligible: bool,
    has_key: bool = False,
    stage_c_done: bool = False,
    report_done: bool = False,
    provider_blocked: bool = False,
    provider_reason: str = "",
) -> dict[str, str | bool]:
    """Decide whether Stage C may run, and say why when it may not."""
    requirements = ", ".join(STAGE_C_REQUIREMENTS)
    if provider_blocked:
        reason = (provider_reason or "").strip() or (
            "blocked: the hosted provider refused this call. "
            "The official pipeline treats a provider safety or policy refusal as a hard stop "
            "and does not retry, rephrase, or substitute around it."
        )
        return {
            "allowed": False,
            "code": "provider_blocked",
            "hard_stop": True,
            "reason": reason,
        }
    if report_done:
        return {
            "allowed": False,
            "code": "report_done",
            "hard_stop": False,
            "reason": "The report is already built. Start a new search to score molecules.",
        }
    if stage_c_done:
        return {
            "allowed": False,
            "code": "already_ran",
            "hard_stop": False,
            "reason": "Molecule scoring already finished for this search. No second score is substituted.",
        }
    if not stage_b_done:
        return {
            "allowed": False,
            "code": "targets_pending",
            "hard_stop": False,
            "reason": (
                "Molecule scoring stays off until drug targets are looked up. "
                f"{STAGE_C_SCOPE} A small-molecule drug also needs {requirements}."
            ),
        }
    if not eligible:
        return {
            "allowed": False,
            "code": "no_eligible_drug",
            "hard_stop": False,
            "reason": (
                f"Molecule scoring is off. {STAGE_C_SCOPE} "
                "No looked-up drug had all three required records: "
                f"{requirements}. Nothing was scored or substituted."
            ),
        }
    if not has_key:
        return {
            "allowed": False,
            "code": "missing_key",
            "hard_stop": False,
            "reason": (
                "Molecule scoring needs your NVIDIA key for this step only. "
                "Without a key, Stage C does not run and no scores are invented. "
                "Press 4. Build the report to run KERMT on this Space with no key."
            ),
        }
    return {
        "allowed": True,
        "code": "allowed",
        "hard_stop": False,
        "reason": "Molecule scoring may run for one eligible drug.",
    }


def report_has_hypothesis_disclaimer(text: str) -> bool:
    lowered = (text or "").lower()
    return all(marker in lowered for marker in HYPOTHESIS_MARKERS)


def report_flags_unreliable_endpoints(text: str) -> bool:
    lowered = (text or "").lower()
    if not all(endpoint.lower() in lowered for endpoint in UNRELIABLE_ENDPOINTS):
        return True
    return any(marker in lowered for marker in UNRELIABLE_FLAG_MARKERS)

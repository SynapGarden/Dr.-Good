# Copyright 2026 SynapGarden
# Licensed under the Apache License, Version 2.0.

"""Public ClinicalTrials.gov listings for a selected catalog condition."""

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from html import escape
from urllib.parse import urlencode

import requests

from fetch_trials import API
from drgood.conditions import CONDITION_LABELS, CONDITION_NAMES
from drgood.zip_geo import ZipArea, as_zip_area, site_miles

RECRUITING = "RECRUITING"
PAGE_SIZE = 20
OTHER_STATUSES = (
    "ACTIVE_NOT_RECRUITING",
    "COMPLETED",
    "ENROLLING_BY_INVITATION",
    "NOT_YET_RECRUITING",
    "SUSPENDED",
    "TERMINATED",
    "WITHDRAWN",
    "AVAILABLE",
    "NO_LONGER_AVAILABLE",
    "TEMPORARILY_NOT_AVAILABLE",
    "APPROVED_FOR_MARKETING",
    "WITHHELD",
    "UNKNOWN",
)
STATUS_LABELS = {
    RECRUITING: "Open (recruiting)",
    "ACTIVE_NOT_RECRUITING": "Active, closed to new participants",
    "NOT_YET_RECRUITING": "Not yet recruiting",
    "TERMINATED": "Terminated (stopped early)",
    "SUSPENDED": "Suspended (paused)",
}
FIELDS = ",".join(
    (
        "protocolSection.identificationModule.nctId",
        "protocolSection.identificationModule.briefTitle",
        "protocolSection.statusModule.overallStatus",
        "protocolSection.statusModule.lastUpdatePostDateStruct",
        "protocolSection.statusModule.statusVerifiedDate",
        "protocolSection.contactsLocationsModule.locations",
        "protocolSection.eligibilityModule.eligibilityCriteria",
    )
)
CONDITION_INTRO = (
    "## Start with a condition\n\n"
    "Type a specific disease name, choose a suggestion, then press **Search** to see clinical trials. "
    "Recruiting trials are listed first. Dr. Good does not diagnose conditions or recommend treatment.\n\n"
    "**Keep personal health information private.** This Space does not ask for your name, medical records, "
    "or health history. Suggestions use [NLM Medical Subject Headings (MeSH), 2027](https://www.nlm.nih.gov/databases/download/mesh.html). "
    "Some suggestions use the familiar name, such as **Type 2 diabetes**. If you don’t see your condition, try a more specific name or "
    "[search ClinicalTrials.gov directly](https://clinicaltrials.gov/search)."
)
TRIALS_INTRO = (
    "Recruiting trials are listed first. **Show Open Trials** keeps only studies that ClinicalTrials.gov says are looking for participants. "
    "Enter a US ZIP code to keep trials with a site nearby. "
    "A trial may be open at some locations and closed at others. Open a trial’s link to see who can join, "
    "where it’s running, and any contact details the study has posted. "
    "Check recruiting trials below the list to include them in a note for your care team."
)
CHECKLIST = (
    "Questions to bring to your care team:\n\n"
    "- Does the trial include my exact diagnosis, subtype, or stage?\n"
    "- Do the trial rules mention prior treatments, biomarkers, or lab tests I should ask about?\n"
    "- Which study site should we contact, and what would travel or visits involve?\n\n"
    "Bring the study's NCT number or link. Keep your answers and personal details off this Space."
)
NOTE_HELP = (
    "Check the recruiting trials you want to ask about, then prepare a note for your care team. "
    "The note uses only those public trial titles, NCT numbers, statuses, and ClinicalTrials.gov links. "
    "Copy it and send it yourself. Do not add a name or other personal details on this Space. "
    "The care team decides whether a selected trial might be appropriate."
)
NOTE_EMPTY = "Select at least one recruiting trial to include in the note."
NCT_PATTERN = re.compile(r"NCT[0-9]{8}")
ListingHistory = tuple[tuple[str, str | None], ...]
INITIAL_HISTORY: ListingHistory = (("recruiting", None),)


def trial_choice_label(nct_id: str, title: str) -> str:
    return f"{nct_id} — {title}"


def merge_trial_catalog(catalog: dict | None, trials: tuple[tuple[str, str, str], ...]) -> dict[str, dict[str, str]]:
    merged = {}
    if isinstance(catalog, dict):
        for nct_id, record in catalog.items():
            if isinstance(nct_id, str) and NCT_PATTERN.fullmatch(nct_id) and isinstance(record, dict):
                title = record.get("title")
                status = record.get("status")
                if isinstance(title, str) and isinstance(status, str) and title and status:
                    merged[nct_id] = {"title": title, "status": status}
    for nct_id, title, status in trials:
        if NCT_PATTERN.fullmatch(nct_id) and title and status:
            merged[nct_id] = {"title": title, "status": status}
    return merged


def selected_trial_ids(values: object, catalog: dict[str, dict[str, str]]) -> list[str]:
    if not isinstance(values, (list, tuple)):
        return []
    selected = []
    for value in values:
        if isinstance(value, str) and value in catalog and value not in selected:
            selected.append(value)
    return selected


def note_choices(
    catalog: dict[str, dict[str, str]],
    page_trials: tuple[tuple[str, str, str], ...],
    selected: list[str],
) -> list[tuple[str, str]]:
    ordered = []
    seen = set()
    for nct_id, title, _status in page_trials:
        if nct_id in catalog and nct_id not in seen:
            ordered.append((trial_choice_label(nct_id, title), nct_id))
            seen.add(nct_id)
    for nct_id in selected:
        record = catalog.get(nct_id)
        if record and nct_id not in seen:
            ordered.append((trial_choice_label(nct_id, record["title"]), nct_id))
            seen.add(nct_id)
    return ordered


def care_team_note(catalog: dict | None, selected: object) -> str:
    records = merge_trial_catalog(catalog, ())
    chosen = selected_trial_ids(selected, records)
    if not chosen:
        return ""
    lines = [
        "Hello,",
        "",
        "I found these clinical trials on ClinicalTrials.gov:",
        "",
    ]
    for index, nct_id in enumerate(chosen, start=1):
        record = records[nct_id]
        lines.extend(
            (
                f"{index}. {record['title']}",
                f"{nct_id} · {record['status']}",
                f"https://clinicaltrials.gov/study/{nct_id}",
                "",
            )
        )
    question = (
        "I wanted to ask and find out if this might be something I should or could consider."
        if len(chosen) == 1
        else "I wanted to ask and find out if these might be something I should or could consider."
    )
    lines.append(question)
    return "\n".join(lines)


def _text(value: object, fallback: str = "Not listed") -> str:
    return escape(str(value)) if value else fallback


def _site_label(site: dict, miles: float | None = None) -> str:
    location = ", ".join(str(site[key]) for key in ("city", "state", "country") if site.get(key))
    label = " — ".join(filter(None, (str(site.get("facility") or ""), location))) or "Location name not listed"
    if miles is None:
        return label
    shown = "<1" if miles < 1 else str(int(round(miles)))
    return f"{label} ({shown} mi)"


def _nearby_sites(locations: list, area: ZipArea) -> list[tuple[dict, float]]:
    nearby = []
    for site in locations:
        if not isinstance(site, dict):
            continue
        distance = site_miles(site, area)
        if distance is not None and distance <= area.miles:
            nearby.append((site, distance))
    nearby.sort(key=lambda item: item[1])
    return nearby


def _study_row(nct_id: str, protocol: dict, geo: ZipArea | None = None) -> str:
    identification = protocol["identificationModule"]
    status = protocol["statusModule"]
    status_code = str(status.get("overallStatus") or "NOT_LISTED")
    overall_status = STATUS_LABELS.get(status_code, status_code.replace("_", " ").capitalize())
    locations = (protocol.get("contactsLocationsModule") or {}).get("locations") or []
    recruiting_sites = [site for site in locations if site.get("status") == RECRUITING]
    unknown_sites = sum(not site.get("status") or site["status"] == "UNKNOWN" for site in locations)
    if geo:
        nearby = _nearby_sites(locations, geo)
        recruiting_nearby = [(site, miles) for site, miles in nearby if site.get("status") == RECRUITING]
        if recruiting_nearby:
            sites = "<ul>" + "".join(
                f"<li>{escape(_site_label(site, miles))}</li>" for site, miles in recruiting_nearby
            ) + "</ul>"
        elif nearby:
            sites = (
                "<p>A nearby location is listed, but the registry does not mark it as recruiting. "
                "Check the study page for details and contact information.</p>"
            )
        elif recruiting_sites:
            sites = "<ul>" + "".join(f"<li>{escape(_site_label(site))}</li>" for site in recruiting_sites) + "</ul>"
        elif locations and unknown_sites == len(locations):
            sites = "<p>The registry lists locations but gives no recruitment status for them.</p>"
        else:
            sites = "<p>No locations are explicitly listed as recruiting. Check the study page for details and contact information.</p>"
        if recruiting_sites and recruiting_nearby and len(recruiting_nearby) < len(recruiting_sites):
            sites += "<p>Other recruiting locations are listed on the study page.</p>"
    elif recruiting_sites:
        sites = "<ul>" + "".join(f"<li>{escape(_site_label(site))}</li>" for site in recruiting_sites) + "</ul>"
    elif locations and unknown_sites == len(locations):
        sites = "<p>The registry lists locations but gives no recruitment status for them.</p>"
    else:
        sites = "<p>No locations are explicitly listed as recruiting. Check the study page for details and contact information.</p>"
    if 0 < unknown_sites < len(locations):
        sites += "<p>Some listed locations have no reported recruitment status.</p>"
    criteria = (protocol.get("eligibilityModule") or {}).get("eligibilityCriteria")
    updated = (status.get("lastUpdatePostDateStruct") or {}).get("date")
    return (
        '<li class="registry-study">'
        f'<h3><a href="https://clinicaltrials.gov/study/{nct_id}" target="_blank" rel="noopener noreferrer">'
        f"{_text(identification.get('briefTitle'), 'Study title not listed')}</a></h3>"
        f"<p>Trial status: <strong>{_text(overall_status)}</strong> · {nct_id}</p>"
        "<details><summary>Study details</summary>"
        f"<p>Registry update posted: {_text(updated)}"
        f" · Status last verified by sponsor or investigator: {_text(status.get('statusVerifiedDate'))}</p>"
        f"<h4>Recruiting locations reported by the registry</h4>{sites}"
        "<h4>Eligibility criteria as posted by the registry</h4>"
        f'<div class="registry-criteria">{_text(criteria, "Eligibility criteria not listed.")}</div>'
        "</details></li>"
    )


@dataclass(frozen=True)
class TrialPage:
    html: str
    next_token: str | None = None
    failed: bool = False
    study_count: int = 0
    total: int | None = None
    recruiting_trials: tuple[tuple[str, str, str], ...] = ()


def search(
    condition: str,
    recruiting_only: bool = False,
    *,
    token: str | None = None,
    page: int = 1,
    other_only: bool = False,
    geo: object = None,
) -> TrialPage:
    """Fetch one public registry page for a catalog term."""
    if not isinstance(condition, str) or condition not in CONDITION_NAMES:
        return TrialPage('<p role="status">Select a specific condition from the suggestions first.</p>', failed=True)
    if recruiting_only and other_only:
        return TrialPage('<p role="status">ClinicalTrials.gov results could not be loaded.</p>', failed=True)
    area = as_zip_area(geo)
    link_params = {"cond": condition}
    params = {"query.cond": condition, "pageSize": PAGE_SIZE, "fields": FIELDS}
    if recruiting_only:
        params["filter.overallStatus"] = RECRUITING
        link_params["aggFilters"] = "status:rec"
    elif other_only:
        params["filter.overallStatus"] = ",".join(OTHER_STATUSES)
    if area:
        params["filter.geo"] = area.geo_filter
        link_params["locStr"] = area.zip_code
        link_params["distance"] = str(area.miles)
    if token:
        params["pageToken"] = token
    else:
        params["countTotal"] = "true"
    registry_url = "https://clinicaltrials.gov/search?" + urlencode(link_params)
    registry_link = (
        f'<p><a href="{escape(registry_url)}" target="_blank" rel="noopener noreferrer">'
        "Search directly on ClinicalTrials.gov</a></p>"
    )
    try:
        response = requests.get(API, params=params, timeout=15)
        response.raise_for_status()
        payload = response.json()
        studies = payload["studies"]
        if not isinstance(studies, list):
            raise ValueError("Unexpected registry study list")
        rows = {}
        recruiting_trials = []
        for study in studies:
            protocol = study["protocolSection"]
            nct_id = protocol["identificationModule"]["nctId"]
            status = protocol["statusModule"].get("overallStatus")
            if not NCT_PATTERN.fullmatch(nct_id) or nct_id in rows:
                continue
            if recruiting_only and status != RECRUITING:
                continue
            if other_only and status == RECRUITING:
                continue
            rows[nct_id] = _study_row(nct_id, protocol, area)
            if status == RECRUITING:
                title = str(protocol["identificationModule"].get("briefTitle") or "Study title not listed")
                recruiting_trials.append((nct_id, title, STATUS_LABELS[RECRUITING]))
        total = payload.get("totalCount")
        next_token = payload.get("nextPageToken")
        if next_token is not None and not isinstance(next_token, str):
            raise ValueError("Unexpected registry page token")
        if total is not None and type(total) is not int:
            raise ValueError("Unexpected registry total")
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
        return TrialPage(
            '<p role="status">ClinicalTrials.gov results could not be loaded. '
            "Try again or search the registry directly.</p>" + registry_link,
            failed=True,
        )
    retrieved = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    stamp = f"<p>Retrieved from ClinicalTrials.gov: {retrieved}.</p>"
    if recruiting_only:
        label = "Open trial listings"
    elif other_only:
        label = "Other trial listings"
    else:
        label = "Clinical trial listings"
    count = ""
    if type(total) is int and total >= 0:
        count = f" ({total:,} registry {'match' if total == 1 else 'matches'})"
    if rows:
        page_summary = f"<p>Page {page} · {len(rows)} on this page.</p>"
    elif token or next_token:
        page_summary = '<p role="status">No studies to show on this page.</p>'
    elif area and recruiting_only:
        page_summary = (
            f'<p role="status">The registry did not return any trials listed as looking for participants '
            f"within {area.miles} miles of {escape(area.zip_code)}.</p>"
        )
    elif area:
        page_summary = (
            f'<p role="status">The registry did not return any matching studies '
            f"within {area.miles} miles of {escape(area.zip_code)}.</p>"
        )
    elif recruiting_only:
        page_summary = '<p role="status">The registry did not return any trials listed as looking for participants.</p>'
    elif other_only:
        page_summary = '<p role="status">The registry did not return any additional trials beyond the recruiting listings.</p>'
    else:
        page_summary = '<p role="status">No matching studies were returned for this search.</p>'
    listings = '<ul class="registry-list">' + "".join(rows.values()) + "</ul>" if rows else ""
    nearby = (
        f"<p>Within {area.miles} miles of ZIP {escape(area.zip_code)}.</p>"
        if area
        else ""
    )
    return TrialPage(
        f"<h2>{label}{count}</h2><p>Condition searched: {escape(condition)}.</p>"
        + nearby + page_summary + stamp + registry_link + listings,
        next_token=next_token,
        study_count=len(rows),
        total=total if type(total) is int else None,
        recruiting_trials=tuple(recruiting_trials),
    )


def _history(history: ListingHistory | None) -> ListingHistory:
    if not history:
        return INITIAL_HISTORY
    cleaned = []
    for item in history:
        if (
            isinstance(item, (tuple, list))
            and len(item) == 2
            and item[0] in {"recruiting", "other"}
            and (item[1] is None or isinstance(item[1], str))
        ):
            cleaned.append((item[0], item[1]))
    return tuple(cleaned) or INITIAL_HISTORY


def load_listings(
    condition: str,
    recruiting_only: bool,
    history: ListingHistory | None = None,
    *,
    has_recruiting: bool = False,
    geo: object = None,
) -> tuple[TrialPage, ListingHistory, bool]:
    """Load recruiting listings first, then other registry statuses."""
    history = _history(history)
    if recruiting_only:
        history = tuple(item for item in history if item[0] == "recruiting") or INITIAL_HISTORY
        phase, token = history[-1]
        page = search(condition, True, token=token, page=len(history), geo=geo)
        if page.failed:
            return page, history, has_recruiting
        found = page.study_count > 0 or bool(page.next_token) or (page.total or 0) > 0
        return page, history, found
    phase, token = history[-1]
    if phase == "recruiting":
        page = search(condition, True, token=token, page=len(history), geo=geo)
        if page.failed:
            return page, history, has_recruiting
        if token is None and len(history) == 1 and page.study_count == 0 and not page.next_token:
            history = (("other", None),)
            return search(condition, other_only=True, page=1, geo=geo), history, False
        found = has_recruiting or page.study_count > 0 or bool(page.next_token) or (page.total or 0) > 0
        return page, history, found
    page = search(condition, other_only=True, token=token, page=len(history), geo=geo)
    return page, history, has_recruiting


def can_open_next_page(recruiting_only: bool, history: ListingHistory, next_token: str | None, failed: bool) -> bool:
    if failed:
        return False
    if next_token:
        return True
    history = _history(history)
    return (not recruiting_only) and history[-1][0] == "recruiting"


def advance_history(history: ListingHistory, next_token: str | None, recruiting_only: bool) -> ListingHistory:
    history = _history(history)
    phase, _token = history[-1]
    if next_token:
        return history + ((phase, next_token),)
    if not recruiting_only and phase == "recruiting":
        return history + (("other", None),)
    return history


PAGE_WINDOW = 7


def page_count(total: int | None) -> int:
    if type(total) is not int or total <= 0:
        return 0
    return (total + PAGE_SIZE - 1) // PAGE_SIZE


def listing_page_count(recruiting_total: int | None, other_total: int | None, recruiting_only: bool) -> int:
    recruiting_pages = page_count(recruiting_total)
    if recruiting_only:
        return recruiting_pages
    other_pages = page_count(other_total)
    if recruiting_pages == 0:
        return other_pages
    return recruiting_pages + other_pages


def page_window(current: int, total: int, width: int = PAGE_WINDOW) -> list[int]:
    if current < 1 or total < 1:
        return []
    if total <= width:
        return list(range(1, total + 1))
    start = max(1, current - width // 2)
    end = min(total, start + width - 1)
    start = max(1, end - width + 1)
    return list(range(start, end + 1))


def count_matches(
    condition: str,
    *,
    recruiting_only: bool = False,
    other_only: bool = False,
    geo: object = None,
) -> int | None:
    if not isinstance(condition, str) or condition not in CONDITION_NAMES:
        return None
    if recruiting_only and other_only:
        return None
    params = {"query.cond": condition, "pageSize": 1, "countTotal": "true", "fields": "NCTId"}
    if recruiting_only:
        params["filter.overallStatus"] = RECRUITING
    elif other_only:
        params["filter.overallStatus"] = ",".join(OTHER_STATUSES)
    area = as_zip_area(geo)
    if area:
        params["filter.geo"] = area.geo_filter
    try:
        response = requests.get(API, params=params, timeout=15)
        response.raise_for_status()
        total = response.json().get("totalCount")
        if type(total) is int and total >= 0:
            return total
    except (requests.RequestException, ValueError, TypeError, AttributeError):
        return None
    return None


def history_for_page(
    condition: str,
    recruiting_only: bool,
    history: ListingHistory,
    target: int,
    geo: object = None,
) -> ListingHistory:
    history = _history(history)
    if target < 1:
        return history
    if target <= len(history):
        return history[:target]
    while len(history) < target:
        page, history, _found = load_listings(condition, recruiting_only, history, geo=geo)
        if page.failed or len(history) >= target:
            return history
        if not can_open_next_page(recruiting_only, history, page.next_token, page.failed):
            return history
        advanced = advance_history(history, page.next_token, recruiting_only)
        if advanced == history:
            return history
        history = advanced
    return history

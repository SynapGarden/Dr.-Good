# Copyright 2026 SynapGarden
# Licensed under the Apache License, Version 2.0.

"""Public Gradio demo for the Dr. Good evidence pipeline."""

from __future__ import annotations

import base64
import datetime
import json
import queue
import re
import tempfile
import threading
from collections.abc import Callable, Iterator
from functools import partial
from html import escape
from pathlib import Path

# ZeroGPU requires this import before torch. The spaces package is a no-op off ZeroGPU.
import spaces

import fetch_trials
import gradio as gr

from drgood.conditions import CONDITION_CHOICES, CONDITION_LABELS, CONDITION_NAMES
from drgood.display import study_card
from drgood.guardrails import (
    SPECIFIC_DISEASE_EXAMPLE,
    GuardrailBlocked,
    broad_disease_reason,
    preflight,
    stage_c_gate,
)
from drgood.io_util import read_json, slugify
from drgood import stage_a, stage_b, stage_c, stage_d, stage_e, trial_finder
from drgood.zip_geo import DEFAULT_RADIUS, RADIUS_CHOICES, resolve_zip_area

ROOT = Path(__file__).resolve().parent
LOGO = ROOT / "logo.png"
LOGO_HTML = (
    '<div class="drgood-logo-wrap">'
    f'<img src="data:image/png;base64,{base64.b64encode(LOGO.read_bytes()).decode("ascii")}" alt="Dr. Good">'
    "</div>"
)
NVIDIA_KEY_URL = "https://build.nvidia.com/settings/api-keys"
MAX_DEEP_READS = 8
MAX_DRUGS = 6
MAX_STAGE_C_DRUGS = 1
PIPELINE_QUEUE = "pipeline"
BTN_FIND = "1. Find clinical trials"
BTN_TARGETS = "2. Look up drug targets"
BTN_SCORE = "3. Score molecules with my NVIDIA key"
BTN_REPORT = "4. Build the report"
RESEARCH_CONDITIONS = (SPECIFIC_DISEASE_EXAMPLE,)
IDLE_STATUS = (
    "Status: idle. One public step runs at a time. "
    "If another visitor is already running a step, your click waits in line "
    "and Gradio shows your place in the queue."
)


DISCLAIMER = (
    "Dr. Good is research software. It is not medical advice, not a diagnosis, "
    "and not a treatment recommendation. Every model score is a hypothesis."
)
NVIDIA_KEY_PATTERN = re.compile(r"nvapi-[A-Za-z0-9_\-]+", re.I)
APP_JS = """
() => {
  const searchSelector = "#condition-picker input[role='listbox']";
  const setSearchHint = (input) => {
    if (input) input.placeholder = "Type a disease name";
  };
  setSearchHint(document.querySelector(searchSelector));
  document.addEventListener("focusin", (event) => {
    if (event.target.matches?.(searchSelector)) setSearchHint(event.target);
  });
  document.addEventListener("input", (event) => {
    const input = event.target;
    if (input.matches?.(searchSelector) && input.value && input.getAttribute("aria-expanded") === "false") {
      input.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true }));
    }
  });
  document.addEventListener("keydown", (event) => {
    const input = event.target;
    if (event.key !== "Enter" || !input.matches?.(searchSelector)) return;
    const typed = input.value.trim().toLowerCase();
    const option = document.querySelector("#condition-picker [role='option'].active");
    // Gradio may still highlight a stale option if Enter arrives before filtering renders.
    if (typed && !option?.getAttribute("aria-label")?.toLowerCase().includes(typed)) {
      event.preventDefault();
      event.stopPropagation();
    }
  }, true);
  const passwordBoxes = () => document.querySelectorAll("input[type='password']");
  const hardenKeyBox = () => {
    passwordBoxes().forEach((el) => {
      el.setAttribute("autocomplete", "new-password");
      el.setAttribute("autocapitalize", "off");
      el.setAttribute("autocorrect", "off");
      el.setAttribute("spellcheck", "false");
    });
  };
  const clearKey = () => {
    passwordBoxes().forEach((el) => {
      el.value = "";
      el.dispatchEvent(new Event("input", { bubbles: true }));
    });
  };
  hardenKeyBox();
  window.addEventListener("pagehide", clearKey);
  window.addEventListener("beforeunload", clearKey);
}
"""


def _scrub(text: str, secret: str = "") -> str:
    cleaned = text or ""
    if secret:
        cleaned = cleaned.replace(secret, "[hidden]")
    return NVIDIA_KEY_PATTERN.sub("[hidden]", cleaned)


def _panel(body: str, secret: str = "") -> str:
    return _scrub(f"{DISCLAIMER}\n\n{body}".strip(), secret)


def _limit_stage_c_drugs(run_dir: Path) -> None:
    path = run_dir / "stage_b" / "targets.json"
    if not path.is_file():
        return
    rows = json.loads(path.read_text(encoding="utf-8"))
    kept = 0
    for row in rows:
        if row.get("eligible_for_stage_c"):
            if kept >= MAX_STAGE_C_DRUGS:
                row["eligible_for_stage_c"] = False
                note = row.get("note") or ""
                extra = "public demo kept one Stage C drug"
                row["note"] = f"{note}; {extra}".strip("; ")
            else:
                kept += 1
    path.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


@spaces.GPU(duration=120)
def _gpu_stage_d(run_dir: str) -> dict:
    return stage_d.run(Path(run_dir))


def _run_stage_d(run_dir: Path) -> dict:
    if not stage_d.assets_ready():
        return stage_d.run(run_dir)
    try:
        return _gpu_stage_d(str(run_dir))
    except Exception as exc:
        out_dir = run_dir / "stage_d"
        out_dir.mkdir(parents=True, exist_ok=True)
        status = {
            "stage": "D",
            "ran": False,
            "reason": f"Stage D did not run on this Space ({exc}). No ADMET numbers were substituted.",
        }
        (out_dir / "status.json").write_text(
            json.dumps(status, indent=2) + "\n", encoding="utf-8"
        )
        (out_dir / "summary.md").write_text(
            "# Stage D\n\nStage D did not run. No ADMET numbers were estimated or substituted.\n",
            encoding="utf-8",
        )
        return status


def _read_text(path: Path) -> str:
    if path.is_file():
        return path.read_text(encoding="utf-8")
    return ""


def _stage_a_markdown(run_dir: Path, manifest: dict) -> str:
    studies = read_json(run_dir / "stage_a" / "studies_with_results.json")
    lines = [
        "## Step 1 — Stage A: clinical trials",
        "",
        "These rows are public ClinicalTrials.gov records. Open a citation to inspect the source study.",
        "",
        f"Unique studies: {manifest.get('unique_studies')}. "
        f"Studies with posted results: {manifest.get('studies_with_posted_results')}. "
        f"Deep-read: {manifest.get('studies_deep_read')}.",
        "",
        "Each study is listed as its own block so the citation, title, and posted outcome stay readable. Open the ClinicalTrials.gov link for the full results table.",
        "",
    ]
    if not studies:
        lines.append("No studies with posted results were deep-read.")
    for study in studies:
        lines.extend([study_card(study), ""])
    lines.append(f"This step is done. Press **{BTN_TARGETS}** for the next step, or **{BTN_REPORT}** to keep only these trials.")
    return "\n".join(lines)


def _working(step: str) -> str:
    return f"Status: working. {step} This page will keep updating while the step runs."


def _iter_progress(
    work: Callable[[Callable[[str], None]], object],
    heartbeat: str = "Still working. This step is still running.",
) -> Iterator[str]:
    updates: queue.Queue[tuple[str, object]] = queue.Queue()

    def progress(message: str) -> None:
        updates.put(("progress", message))

    def worker() -> None:
        try:
            updates.put(("done", work(progress)))
        except Exception as exc:
            updates.put(("error", exc))

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    while True:
        try:
            kind, payload = updates.get(timeout=3)
        except queue.Empty:
            yield heartbeat
            continue
        if kind == "progress":
            yield str(payload)
            continue
        thread.join()
        if kind == "error":
            raise payload  # type: ignore[misc]
        return


def _empty_state() -> dict:
    return {
        "run_dir": "",
        "terms": [],
        "history": [],
        "stage_a": False,
        "stage_b": False,
        "stage_c": False,
        "eligible": False,
        "report": False,
        "stage_c_blocked": False,
        "stage_c_reason": "",
    }


def _next_step(state: dict) -> str:
    if state.get("report"):
        return f"The report and PDF are ready. Press **{BTN_FIND}** to start a new disease."
    if not state.get("stage_a"):
        return f"Next: press **{BTN_FIND}** to review posted trial results."
    if not state.get("stage_b"):
        return (
            f"Trials are ready. Next: press **{BTN_TARGETS}**. "
            f"You can also press **{BTN_REPORT}** to keep only these trials. "
            "Molecule scoring stays off until that lookup finishes."
        )
    gate = _stage_c_gate(state)
    if gate["allowed"] or gate["code"] == "missing_key":
        return (
            f"Targets are ready. Next: paste an NVIDIA key and press **{BTN_SCORE}**, "
            f"or press **{BTN_REPORT}** to run KERMT and finish with no key."
        )
    if not state.get("stage_c"):
        return f"{gate['reason']} Next: press **{BTN_REPORT}** to write the on-screen report and PDF."
    return f"Next: press **{BTN_REPORT}** to write the on-screen report and PDF."


def _stage_c_gate(state: dict, has_key: bool = False) -> dict:
    return stage_c_gate(
        stage_b_done=bool(state.get("stage_b")),
        eligible=bool(state.get("eligible")),
        has_key=has_key,
        stage_c_done=bool(state.get("stage_c")),
        report_done=bool(state.get("report")),
        provider_blocked=bool(state.get("stage_c_blocked")),
        provider_reason=str(state.get("stage_c_reason") or ""),
    )


def _score_note(state: dict) -> str:
    gate = _stage_c_gate(state)
    if gate["code"] == "missing_key":
        return str(gate["reason"])
    if gate["allowed"]:
        return f"Molecule scoring is available for one eligible drug. Paste an NVIDIA key, then press **{BTN_SCORE}**."
    return str(gate["reason"])


def _score_block(targets: list[dict]) -> str:
    eligible = any(row.get("eligible_for_stage_c") for row in targets)
    gate = stage_c_gate(stage_b_done=True, eligible=eligible, has_key=True)
    lines = [
        "## Why molecule scoring is on or off",
        "",
        str(gate["reason"]),
        "",
        "Stage C scores small molecules given as SMILES. Vaccines, antibodies, and other large molecules stay outside that path. A small-molecule drug also needs a PubChem structure, a named ChEMBL protein target, and an experimental RCSB structure. Each line below is taken from those lookups.",
        "",
    ]
    if not targets:
        lines.append("No drug names were kept for lookup.")
        return "\n".join(lines)
    for row in targets:
        drug = row.get("drug") or "unnamed"
        note = row.get("note") or "no lookup note was recorded"
        if row.get("eligible_for_stage_c"):
            lines.append(f"- **{drug}**: scoring is allowed. {note}.")
        else:
            lines.append(f"- **{drug}**: scoring is off. {note}.")
    return "\n".join(lines)


def _buttons(state: dict, busy: bool = False) -> tuple:
    stage_a = bool(state.get("stage_a"))
    stage_b = bool(state.get("stage_b"))
    stage_c = bool(state.get("stage_c"))
    reported = bool(state.get("report"))
    eligible = bool(state.get("eligible"))
    return (
        gr.update(interactive=not busy),
        gr.update(interactive=stage_a and not stage_b and not busy and not reported),
        gr.update(interactive=stage_b and eligible and not stage_c and not busy and not reported),
        gr.update(interactive=stage_a and not reported and not busy),
    )


def _show(body: str, secret: str, state: dict) -> str:
    return _panel(f"{body.strip()}\n\n---\n\n{_next_step(state)}", secret)


def _clear_key_if_present(nvidia_key: str):
    return "" if (nvidia_key or "").strip() else gr.update()


def _history_text(state: dict) -> str:
    return "\n\n".join(state.get("history") or [])


def _run_dir(state: dict) -> Path | None:
    path = Path(state.get("run_dir") or "")
    return path if path.is_dir() else None


def find_trials(disease: str, state: dict) -> Iterator[tuple]:
    session_key = ""
    state = dict(state or _empty_state())
    keep_key = gr.update()
    if disease not in RESEARCH_CONDITIONS:
        yield (
            _panel(f"Select a listed research condition, then press {BTN_FIND}."),
            None,
            _next_step(state),
            state,
            *_buttons(state),
            keep_key,
            IDLE_STATUS,
        )
        return

    terms = [disease]
    slug = slugify(disease)

    try:
        preflight(terms, slug=slug)
        study_count = fetch_trials.count_total(disease)
        if study_count == 0:
            yield (
                _panel(
                    "No ClinicalTrials.gov studies matched that name. "
                    f"Check the spelling of the specific disease name. Example: {SPECIFIC_DISEASE_EXAMPLE}."
                ),
                None,
                _next_step(state),
                state,
                *_buttons(state),
                keep_key,
                IDLE_STATUS,
            )
            return
        broad = broad_disease_reason(disease, study_count)
        if broad:
            raise GuardrailBlocked(broad)
    except GuardrailBlocked as exc:
        yield _panel(str(exc)), None, _next_step(state), state, *_buttons(state), keep_key, IDLE_STATUS
        return

    try:
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
        run_dir = Path(tempfile.mkdtemp(prefix=f"drgood_{slug}_")) / f"{slug}_{stamp}"
        run_dir.mkdir(parents=True, exist_ok=True)
        state = {
            **_empty_state(),
            "run_dir": str(run_dir),
            "terms": terms,
        }
        yield (
            _show(
                "## Step 1 — Stage A: clinical trials\n\n"
                "Searching ClinicalTrials.gov for studies with posted results. "
                "Citations will appear here as soon as this step finishes.",
                session_key,
                state,
            ),
            None,
            "Finding clinical trials. The later buttons stay off until this step finishes.",
            state,
            *_buttons(state, busy=True),
            keep_key,
            _working("Finding clinical trials."),
        )

        stage_a_box: dict = {}

        def run_stage_a(progress: Callable[[str], None]) -> dict:
            manifest_out = stage_a.run(
                run_dir,
                terms,
                slug=slug,
                max_deep_reads=MAX_DEEP_READS,
                agg="results:with",
                listing_fields=fetch_trials.LISTING_FIELDS,
                count_all_unique=True,
                progress=progress,
            )
            stage_a_box["manifest"] = manifest_out
            return manifest_out

        for message in _iter_progress(run_stage_a, "Still working. ClinicalTrials.gov search is still running."):
            yield (
                _show(
                    "## Step 1 — Stage A: clinical trials\n\n"
                    f"{message}\n\n"
                    "The cited studies will appear as soon as the deep-reads finish.",
                    session_key,
                    state,
                ),
                None,
                "Finding clinical trials. The later buttons stay off until this step finishes.",
                state,
                *_buttons(state, busy=True),
                keep_key,
                _working(message),
            )

        history = [_stage_a_markdown(run_dir, stage_a_box.get("manifest") or read_json(run_dir / "manifest.json"))]
        state = {**state, "history": history, "stage_a": True}
        yield (
            _show(_history_text(state), session_key, state),
            None,
            _next_step(state),
            state,
            *_buttons(state),
            keep_key,
            IDLE_STATUS,
        )
    except GuardrailBlocked as exc:
        yield _show(str(exc), session_key, state), None, _next_step(state), state, *_buttons(state), keep_key, IDLE_STATUS
    except Exception as exc:
        partial = _history_text(state)
        stopped = f"{partial}\n\nThis step stopped: {exc}".strip()
        yield _show(stopped, session_key, state), None, _next_step(state), state, *_buttons(state), keep_key, IDLE_STATUS


def look_up_targets(state: dict) -> Iterator[tuple]:
    session_key = ""
    state = dict(state or _empty_state())
    keep_key = gr.update()
    run_dir = _run_dir(state)
    if not state.get("stage_a") or run_dir is None:
        yield (
            _show(f"Press {BTN_FIND} first, then press {BTN_TARGETS}.", session_key, state),
            None,
            _next_step(state),
            state,
            *_buttons(state),
            keep_key,
            IDLE_STATUS,
        )
        return

    history = list(state.get("history") or [])
    try:
        history.append("## Step 2 — Stage B: targets and structures\n\nLooking up PubChem, ChEMBL, and RCSB records.")
        state = {**state, "history": history}
        yield (
            _show(_history_text(state), session_key, state),
            None,
            "Looking up drug targets. The later buttons stay off until this step finishes.",
            state,
            *_buttons(state, busy=True),
            keep_key,
            _working("Looking up drug targets."),
        )

        def run_stage_b(progress: Callable[[str], None]) -> dict:
            return stage_b.run(run_dir, max_drugs=MAX_DRUGS, progress=progress)

        for message in _iter_progress(run_stage_b, "Still working. Target lookup is still running."):
            history[-1] = f"## Step 2 — Stage B: targets and structures\n\n{message}"
            state = {**state, "history": history}
            yield (
                _show(_history_text(state), session_key, state),
                None,
                "Looking up drug targets. The later buttons stay off until this step finishes.",
                state,
                *_buttons(state, busy=True),
                keep_key,
                _working(message),
            )
        _limit_stage_c_drugs(run_dir)
        history[-1] = _read_text(run_dir / "stage_b" / "summary.md") or history[-1]
        targets = read_json(run_dir / "stage_b" / "targets.json") if (run_dir / "stage_b" / "targets.json").is_file() else []
        eligible = any(row.get("eligible_for_stage_c") for row in targets)
        history.append(_score_block(targets))
        state = {**state, "history": history, "stage_b": True, "eligible": eligible}
        yield (
            _show(_history_text(state), session_key, state),
            None,
            _next_step(state),
            state,
            *_buttons(state),
            keep_key,
            IDLE_STATUS,
        )
    except Exception as exc:
        partial = "\n\n".join(history)
        stopped = f"{partial}\n\nThis step stopped: {exc}".strip()
        yield _show(stopped, session_key, state), None, _next_step(state), state, *_buttons(state), keep_key, IDLE_STATUS


def score_molecules(nvidia_key: str, state: dict) -> Iterator[tuple]:
    session_key = (nvidia_key or "").strip()
    state = dict(state or _empty_state())
    run_dir = _run_dir(state)
    gate = _stage_c_gate(state, has_key=bool(session_key))
    if not gate["allowed"]:
        yield (
            _show(str(gate["reason"]), session_key, state),
            None,
            _next_step(state),
            state,
            *_buttons(state),
            _clear_key_if_present(session_key),
            IDLE_STATUS,
        )
        return
    try:
        preflight(state.get("terms") or [])
    except GuardrailBlocked as exc:
        yield (
            _show(str(exc), session_key, state),
            None,
            _next_step(state),
            state,
            *_buttons(state),
            _clear_key_if_present(session_key),
            IDLE_STATUS,
        )
        return
    if run_dir is None:
        yield (
            _show(str(_stage_c_gate(state)["reason"]), session_key, state),
            None,
            _next_step(state),
            state,
            *_buttons(state),
            _clear_key_if_present(session_key),
            IDLE_STATUS,
        )
        return

    history = list(state.get("history") or [])
    cleared_key = ""
    try:
        history.append("## Step 3 — Stage C: NVIDIA molecule scores\n\nScoring the eligible molecule with your NVIDIA key.")
        state = {**state, "history": history}
        yield (
            _show(_history_text(state), session_key, state),
            None,
            "Scoring molecules. This can take several minutes.",
            state,
            *_buttons(state, busy=True),
            cleared_key,
            _working("Scoring molecules."),
        )

        def run_stage_c(progress: Callable[[str], None]) -> dict:
            return stage_c.run(run_dir, api_key=session_key, progress=progress)

        for message in _iter_progress(run_stage_c, "Still working. Molecule scoring is still running."):
            history[-1] = f"## Step 3 — Stage C: NVIDIA molecule scores\n\n{message}"
            state = {**state, "history": history}
            yield (
                _show(_history_text(state), session_key, state),
                None,
                "Scoring molecules. This can take several minutes.",
                state,
                *_buttons(state, busy=True),
                cleared_key,
                _working(message),
            )
        stage_c_status = read_json(run_dir / "stage_c" / "status.json") if (run_dir / "stage_c" / "status.json").is_file() else {}
        history[-1] = _read_text(run_dir / "stage_c" / "summary.md") or (
            f"## Step 3 — Stage C\n\n{stage_c_status.get('reason') or 'Stage C finished.'}"
        )
        state = {
            **state,
            "history": history,
            "stage_c": True,
            "stage_c_blocked": bool(stage_c_status.get("blocked")),
            "stage_c_reason": str(stage_c_status.get("reason") or ""),
        }
        yield (
            _show(_history_text(state), session_key, state),
            None,
            _next_step(state),
            state,
            *_buttons(state),
            cleared_key,
            IDLE_STATUS,
        )
    except Exception as exc:
        partial = "\n\n".join(history)
        stopped = f"{partial}\n\nThis step stopped: {exc}".strip()
        yield _show(stopped, session_key, state), None, _next_step(state), state, *_buttons(state), cleared_key, IDLE_STATUS


def build_report(state: dict) -> Iterator[tuple]:
    session_key = ""
    state = dict(state or _empty_state())
    keep_key = gr.update()
    run_dir = _run_dir(state)
    if not state.get("stage_a") or run_dir is None:
        yield (
            _show(f"Press {BTN_FIND} first, then press {BTN_REPORT}.", session_key, state),
            None,
            _next_step(state),
            state,
            *_buttons(state),
            keep_key,
            IDLE_STATUS,
        )
        return

    try:
        yield (
            _show("## Step 5 — Stage E: report\n\nAssembling the cited report from the steps that ran.", session_key, state),
            None,
            "Building the report.",
            state,
            *_buttons(state, busy=True),
            keep_key,
            _working("Building the report."),
        )
        stage_c_status = run_dir / "stage_c" / "status.json"
        if not stage_c_status.is_file():
            reason = (
                "Molecule scoring needs your NVIDIA key for this step only. "
                "Without a key, Stage C does not run and no scores are invented."
            )
            (run_dir / "stage_c").mkdir(parents=True, exist_ok=True)
            (run_dir / "stage_c" / "status.json").write_text(
                json.dumps({"stage": "C", "ran": False, "reason": reason}, indent=2) + "\n",
                encoding="utf-8",
            )
            (run_dir / "stage_c" / "summary.md").write_text(
                f"# Stage C\n\nStage C did not run. {reason}\n",
                encoding="utf-8",
            )
        built: dict = {}

        def assemble_report(progress: Callable[[str], None]) -> None:
            progress("Building the report.")
            _run_stage_d(run_dir)
            report_path = stage_e.run(run_dir)
            built["report"] = report_path.read_text(encoding="utf-8")
            built["manifest"] = read_json(run_dir / "manifest.json")
            pdf_path = run_dir / "REPORT.pdf"
            built["pdf"] = str(pdf_path) if pdf_path.is_file() else None

        for message in _iter_progress(assemble_report, "Still working. The report is still being built."):
            yield (
                _show("## Step 5 — Stage E: report\n\n" + message, session_key, state),
                None,
                "Building the report.",
                state,
                *_buttons(state, busy=True),
                keep_key,
                _working(message),
            )
        report = built.get("report") or ""
        manifest = built.get("manifest") or {}
        terms = state.get("terms") or manifest.get("search_terms") or []
        header = (
            f"Search terms: {', '.join(terms)}. "
            f"Unique studies: {manifest.get('unique_studies')}. "
            f"Deep-read: {manifest.get('studies_deep_read')} of "
            f"{manifest.get('studies_with_posted_results')} studies with posted results.\n\n"
        )
        state = {**state, "report": True}
        yield (
            _show(header + report, session_key, state),
            built.get("pdf"),
            _next_step(state),
            state,
            *_buttons(state),
            keep_key,
            IDLE_STATUS,
        )
    except Exception as exc:
        partial = _history_text(state)
        stopped = f"{partial}\n\nThe report stopped: {exc}".strip()
        yield _show(stopped, session_key, state), None, _next_step(state), state, *_buttons(state), keep_key, IDLE_STATUS


def run_example() -> Iterator[tuple]:
    disease = SPECIFIC_DISEASE_EXAMPLE
    state = _empty_state()
    yield (
        _show(
            "## Leptomeningeal example\n\n"
            "This example needs no NVIDIA key. It finds the trials, looks up drug targets, "
            "then runs KERMT on this Space's free GPU.",
            "",
            state,
        ),
        None,
        "Running the leptomeningeal example. This needs no NVIDIA key.",
        state,
        *_buttons(state, busy=True),
        gr.update(),
        _working("Running the leptomeningeal example."),
    )
    last = None
    for item in find_trials(disease, state):
        last = item
        yield item
        state = item[3]
    if last is None or not state.get("stage_a"):
        return
    for item in look_up_targets(state):
        yield item
        state = item[3]
    if not state.get("stage_b"):
        return
    yield from build_report(state)


with gr.Blocks(
    title="Dr. Good",
    theme=gr.themes.Soft(),
    css=(
        "#huggingface-space-header { display: none !important; }"
        ".drgood-logo-wrap { display: flex; justify-content: center; margin: 0.25rem 0 0.75rem; }"
        ".drgood-logo-wrap img { width: min(420px, 100%); height: auto; display: block; }"
        ".prose, .md, .markdown { overflow-wrap: anywhere; }"
        ".prose table, .md table, .markdown table { display: block; overflow-x: auto; max-width: 100%; }"
        "#trial-results .registry-list { list-style: none; margin: 0; padding: 0; }"
        "#trial-results .registry-study { border-top: 1px solid var(--border-color-primary); padding-block: 0.6rem; }"
        "#trial-results a { color: var(--link-text-color); text-decoration: underline; }"
        "#trial-results .registry-study h3, #trial-results .registry-study p { margin-block: 0 0.25rem; }"
        "#trial-results .registry-criteria { white-space: pre-wrap; overflow-wrap: anywhere; }"
        "#trial-results summary { cursor: pointer; }"
        "#care-note textarea { font-family: inherit; }"
        "#trial-picks { margin-top: 0.75rem; }"
        "#trial-pager { justify-content: center; align-items: center; gap: 0.35rem; margin: 0.85rem 0 0.25rem; flex-wrap: wrap; }"
        "#trial-pager button { min-width: 2.4rem !important; }"
        "#trial-page-label { text-align: center; margin: 0.15rem 0 0.5rem; }"
        "#zip-filter { align-items: end; gap: 0.5rem; flex-wrap: wrap; }"
    ),
    js=APP_JS,
) as demo:
    gr.HTML(LOGO_HTML)
    with gr.Column() as care:
        selected_condition = gr.State("")
        with gr.Column() as condition_entry:
            gr.Markdown(trial_finder.CONDITION_INTRO)
            disease = gr.Dropdown(
                choices=CONDITION_CHOICES,
                value=None,
                label="Search by disease name",
                filterable=True,
                allow_custom_value=False,
                elem_id="condition-picker",
            )
            use_condition = gr.Button("Search", variant="primary")
            condition_error = gr.Markdown()
        with gr.Column(visible=False) as condition_options:
            condition_heading = gr.HTML()
            change_condition = gr.Button("Choose another condition")
            with gr.Column(visible=False) as deeper_research:
                gr.Markdown("### Deeper research\n\nExplore posted study results and preclinical findings separately from the trial listings.")
                open_research = gr.Button("Open deeper research")
            gr.Markdown(trial_finder.TRIALS_INTRO)
            with gr.Row(elem_id="zip-filter"):
                zip_code = gr.Textbox(
                    label="ZIP code",
                    placeholder="02139",
                    lines=1,
                    elem_id="zip-code",
                )
                zip_radius = gr.Dropdown(
                    choices=list(RADIUS_CHOICES),
                    value=DEFAULT_RADIUS,
                    label="Distance",
                    elem_id="zip-radius",
                )
                apply_zip = gr.Button("Filter by ZIP", variant="primary")
                clear_zip = gr.Button("Clear ZIP")
            zip_error = gr.Markdown()
            zip_filter = gr.State(None)
            with gr.Row():
                change_trial_scope = gr.Button("Show Open Trials", variant="primary")
                retry_trials = gr.Button("Try again", visible=False)
            trial_results = gr.HTML(elem_id="trial-results")
            with gr.Row(visible=False, elem_id="trial-pager") as trial_pager:
                previous_trials = gr.Button("‹", size="sm", interactive=False, min_width=40)
                page_buttons = [
                    gr.Button(str(index), size="sm", visible=False, min_width=40)
                    for index in range(1, trial_finder.PAGE_WINDOW + 1)
                ]
                next_trials = gr.Button("›", size="sm", interactive=False, min_width=40)
            trial_page_label = gr.Markdown(elem_id="trial-page-label", visible=False)
            pager_pages = gr.State([])
            note_help = gr.Markdown(trial_finder.NOTE_HELP, visible=False)
            trial_picks = gr.CheckboxGroup(
                choices=[],
                value=[],
                label="Select recruiting trials to include in the note",
                visible=False,
                elem_id="trial-picks",
            )
            prepare_note = gr.Button("Prepare a note for my care team", visible=False)
            care_note = gr.Textbox(
                label="Note for your care team",
                lines=12,
                interactive=False,
                show_copy_button=True,
                visible=False,
                elem_id="care-note",
            )
            gr.Markdown(trial_finder.CHECKLIST)
            trial_cursor = gr.State((trial_finder.INITIAL_HISTORY, None, False, None, None))
            recruiting_only = gr.State(False)
            trial_catalog = gr.State({})
    with gr.Column(visible=False) as research:
        back_to_care = gr.Button("Back to trial listings")
        gr.Markdown(f"## Deeper research: {SPECIFIC_DISEASE_EXAMPLE}\n\n" + DISCLAIMER)
        gr.Markdown(
            "Use the numbered buttons for preclinical research. "
            "Keep personal medical details out of this Space.\n\n"
            f"- **{BTN_FIND}** reads public studies with posted results.\n"
            f"- **{BTN_TARGETS}** searches PubChem, ChEMBL, and RCSB.\n"
            f"- **{BTN_SCORE}** is optional and can take several minutes. If this button stays off, the note under the buttons says why.\n"
            f"- **{BTN_REPORT}** writes the on-screen report and PDF. It also runs KERMT on this Space's free GPU for looked-up small-molecule SMILES.\n"
            "- **Run the leptomeningeal example** does steps 1, 2, and 4 and needs no NVIDIA key.\n\n"
            "One public research step runs at a time. The status shows whether your step is queued or running.\n\n"
            "Steps 1, 2, and 4 need no key. Step 3 uses **your** NVIDIA key for that step only. "
            f"[Get an NVIDIA API key]({NVIDIA_KEY_URL}). "
            f"The key is hidden while you type and sent only when you press **{BTN_SCORE}**. "
            "Scoring, cancelling, returning to the trial listings, and leaving or reloading the page clear the box."
        )
        nvidia_key = gr.Textbox(
            label="Your NVIDIA API key, this run only",
            placeholder="nvapi-...",
            type="password",
            html_attributes=gr.InputHTMLAttributes(
                autocomplete="new-password",
                spellcheck=False,
                autocorrect="off",
                autocapitalize="off",
            ),
        )
        with gr.Row():
            find_btn = gr.Button(BTN_FIND, variant="primary")
            targets_btn = gr.Button(BTN_TARGETS, interactive=False)
            score_btn = gr.Button(BTN_SCORE, interactive=False)
            report_btn = gr.Button(BTN_REPORT, interactive=False)
        with gr.Row():
            cancel_btn = gr.Button("Cancel")
            example_btn = gr.Button("Run the leptomeningeal example")
        next_step = gr.Markdown(_next_step(_empty_state()))
        work_status = gr.Markdown(IDLE_STATUS)
        score_note = gr.Markdown(_score_note(_empty_state()))
        report = gr.Markdown()
        pdf = gr.File(label="PDF report", interactive=False)
        run_state = gr.State(_empty_state())
    def _cursor_parts(cursor: tuple) -> tuple:
        history, next_token, has_recruiting, recruiting_total, other_total = (
            list(cursor) + [None, None]
        )[:5]
        return history, next_token, has_recruiting, recruiting_total, other_total

    def _pager_updates(current: int, total_pages: int, can_prev: bool, can_next: bool, visible: bool) -> tuple:
        window = trial_finder.page_window(current, total_pages) if visible else []
        buttons = []
        for index in range(trial_finder.PAGE_WINDOW):
            if index < len(window):
                number = window[index]
                buttons.append(
                    gr.update(
                        value=str(number),
                        visible=True,
                        interactive=visible and number != current,
                        variant="primary" if number == current else "secondary",
                    )
                )
            else:
                buttons.append(gr.update(visible=False))
        label = f"Page {current} of {total_pages}" if visible and total_pages else ""
        return (
            gr.update(visible=visible),
            gr.update(interactive=visible and can_prev),
            *buttons,
            gr.update(interactive=visible and can_next),
            gr.update(value=label, visible=visible and bool(label)),
            window,
        )

    def registry_loading() -> tuple:
        off = gr.update(interactive=False)
        hidden = gr.update(visible=False)
        return (
            '<p role="status">Loading ClinicalTrials.gov listings…</p>',
            gr.skip(), gr.skip(), off, hidden, off,
            hidden, off, *(off for _ in range(trial_finder.PAGE_WINDOW)), off,
            hidden, gr.skip(),
            hidden, gr.update(choices=[], value=[], visible=False), hidden,
            gr.update(value="", visible=False), gr.skip(),
        )

    def render_registry(
        condition: str,
        only_recruiting: bool,
        cursor: tuple,
        catalog: dict | None = None,
        selected: list | None = None,
        geo: object = None,
    ) -> tuple:
        history, _next_token, had_recruiting, recruiting_total, other_total = _cursor_parts(cursor)
        page, history, has_recruiting = trial_finder.load_listings(
            condition, only_recruiting, history, has_recruiting=had_recruiting, geo=geo
        )
        seen_tokens = {token for _phase, token in history if token}
        next_token = page.next_token if page.next_token not in seen_tokens else None
        show_note = has_recruiting and not page.failed
        catalog = trial_finder.merge_trial_catalog(catalog, page.recruiting_trials if not page.failed else ())
        selected = trial_finder.selected_trial_ids(selected, catalog)
        choices = trial_finder.note_choices(catalog, page.recruiting_trials if not page.failed else (), selected)
        if not page.failed and type(page.total) is int:
            if only_recruiting or history[-1][0] == "recruiting":
                recruiting_total = page.total
            else:
                other_total = page.total
                if recruiting_total is None:
                    recruiting_total = 0
        if not only_recruiting and other_total is None and not page.failed:
            other_total = trial_finder.count_matches(condition, other_only=True, geo=geo)
        if only_recruiting:
            other_total = 0
        current = len(history)
        total_pages = trial_finder.listing_page_count(recruiting_total, other_total, only_recruiting)
        can_prev = current > 1
        can_next = trial_finder.can_open_next_page(only_recruiting, history, next_token, page.failed)
        if total_pages == 0 and (can_prev or can_next):
            total_pages = current + (1 if can_next else 0)
        show_pager = (not page.failed) and total_pages > 1
        return (
            page.html,
            (history, next_token, has_recruiting, recruiting_total, other_total),
            only_recruiting,
            gr.update(value="Show All Trials" if only_recruiting else "Show Open Trials", interactive=True),
            gr.update(visible=page.failed),
            gr.update(interactive=True),
            *_pager_updates(current, total_pages, can_prev, can_next, show_pager),
            gr.update(visible=show_note),
            gr.update(choices=choices, value=selected, visible=show_note and bool(choices)),
            gr.update(visible=show_note),
            gr.update(value="", visible=False),
            catalog,
        )

    def select_condition(value: str | None) -> Iterator[tuple]:
        if not isinstance(value, str) or value not in CONDITION_NAMES:
            yield (gr.skip(),) * 5 + ("Select a specific disease from the suggestions first.",) + (gr.skip(),) * len(registry_outputs)
            return
        name = CONDITION_LABELS[value]
        yield (
            value,
            gr.update(visible=False),
            gr.update(visible=True),
            f"<h2>{escape(name)}</h2>",
            gr.update(visible=value in RESEARCH_CONDITIONS),
            "",
        ) + registry_loading()
        yield (gr.skip(),) * 6 + render_registry(
            value, False, (trial_finder.INITIAL_HISTORY, None, False, None, None), {}, [], None
        )

    registry_outputs = [
        trial_results, trial_cursor, recruiting_only, change_trial_scope, retry_trials, change_condition,
        trial_pager, previous_trials, *page_buttons, next_trials, trial_page_label, pager_pages,
        note_help, trial_picks, prepare_note, care_note, trial_catalog,
    ]
    registry_queue = {
        "concurrency_id": "registry",
        "concurrency_limit": 1,
        "trigger_mode": "once",
        "show_progress": "hidden",
        "api_name": False,
    }

    def change_registry_page(
        condition: str,
        only_recruiting: bool,
        cursor: tuple,
        catalog: dict,
        selected: list,
        pager_pages: list,
        geo: object = None,
        *,
        action: str,
        slot: int | None = None,
    ) -> Iterator[tuple]:
        if condition not in CONDITION_NAMES:
            return
        history, next_token, has_recruiting, recruiting_total, other_total = _cursor_parts(cursor)
        if action == "toggle_scope":
            history = trial_finder.INITIAL_HISTORY
            only_recruiting = not only_recruiting
            has_recruiting = False
            recruiting_total = None
            other_total = None
        elif action == "next" and trial_finder.can_open_next_page(only_recruiting, history, next_token, False):
            history = trial_finder.advance_history(history, next_token, only_recruiting)
        elif action == "previous" and len(history) > 1:
            history = history[:-1]
        elif action == "page" and isinstance(pager_pages, list) and isinstance(slot, int) and 0 <= slot < len(pager_pages):
            target = pager_pages[slot]
            if isinstance(target, int) and target != len(history):
                history = trial_finder.history_for_page(condition, only_recruiting, history, target, geo=geo)
        yield registry_loading()
        yield render_registry(
            condition,
            only_recruiting,
            (history, next_token, has_recruiting, recruiting_total, other_total),
            catalog,
            selected,
            geo,
        )

    def apply_zip_filter(
        condition: str,
        only_recruiting: bool,
        zip_value: str,
        radius_value: str,
        catalog: dict,
        selected: list,
    ) -> Iterator[tuple]:
        if condition not in CONDITION_NAMES:
            return
        resolved = resolve_zip_area(zip_value, radius_value)
        if isinstance(resolved, str):
            yield (resolved, gr.skip()) + (gr.skip(),) * len(registry_outputs)
            return
        area = (resolved.zip_code, resolved.miles, resolved.lat, resolved.lon)
        yield ("", area) + registry_loading()
        yield ("", area) + render_registry(
            condition,
            only_recruiting,
            (trial_finder.INITIAL_HISTORY, None, False, None, None),
            catalog,
            selected,
            area,
        )

    def clear_zip_filter(
        condition: str,
        only_recruiting: bool,
        catalog: dict,
        selected: list,
    ) -> Iterator[tuple]:
        if condition not in CONDITION_NAMES:
            return
        yield ("", "", None) + registry_loading()
        yield ("", "", None) + render_registry(
            condition,
            only_recruiting,
            (trial_finder.INITIAL_HISTORY, None, False, None, None),
            catalog,
            selected,
            None,
        )

    def show_care_note(catalog: dict, selected: list) -> tuple:
        note = trial_finder.care_team_note(catalog, selected)
        return gr.update(value=note or trial_finder.NOTE_EMPTY, visible=True)

    use_condition.click(
        select_condition,
        inputs=[disease],
        outputs=[selected_condition, condition_entry, condition_options, condition_heading, deeper_research, condition_error, *registry_outputs],
        **registry_queue,
    )
    for event, action in (
        (change_trial_scope.click, "toggle_scope"),
        (previous_trials.click, "previous"),
        (next_trials.click, "next"),
        (retry_trials.click, "retry"),
    ):
        event(
            partial(change_registry_page, action=action),
            inputs=[selected_condition, recruiting_only, trial_cursor, trial_catalog, trial_picks, pager_pages, zip_filter],
            outputs=registry_outputs,
            **registry_queue,
        )
    for slot, button in enumerate(page_buttons):
        button.click(
            partial(change_registry_page, action="page", slot=slot),
            inputs=[selected_condition, recruiting_only, trial_cursor, trial_catalog, trial_picks, pager_pages, zip_filter],
            outputs=registry_outputs,
            **registry_queue,
        )
    apply_zip.click(
        apply_zip_filter,
        inputs=[selected_condition, recruiting_only, zip_code, zip_radius, trial_catalog, trial_picks],
        outputs=[zip_error, zip_filter, *registry_outputs],
        **registry_queue,
    )
    clear_zip.click(
        clear_zip_filter,
        inputs=[selected_condition, recruiting_only, trial_catalog, trial_picks],
        outputs=[zip_error, zip_code, zip_filter, *registry_outputs],
        **registry_queue,
    )
    prepare_note.click(
        show_care_note,
        inputs=[trial_catalog, trial_picks],
        outputs=[care_note],
        queue=False,
        api_name=False,
    )
    open_research.click(
        lambda: (gr.update(visible=False), gr.update(visible=True)),
        outputs=[care, research],
        queue=False,
        api_name=False,
    )
    back_to_care.click(
        lambda: (gr.update(visible=True), gr.update(visible=False), ""),
        outputs=[care, research, nvidia_key],
        queue=False,
        api_name=False,
    )
    change_condition.click(
        lambda: (
            "",
            None,
            gr.update(visible=True),
            gr.update(visible=False),
            "",
            False,
            (trial_finder.INITIAL_HISTORY, None, False, None, None),
            {},
            gr.update(visible=False),
            [],
            gr.update(visible=False),
            gr.update(value="", visible=False),
            gr.update(visible=False),
            gr.update(choices=[], value=[], visible=False),
            gr.update(visible=False),
            gr.update(value="", visible=False),
            "",
            DEFAULT_RADIUS,
            "",
            None,
        ),
        outputs=[
            selected_condition, disease, condition_entry, condition_options, trial_results,
            recruiting_only, trial_cursor, trial_catalog, trial_pager, pager_pages, previous_trials,
            next_trials, trial_page_label, trial_picks, prepare_note, care_note,
            zip_code, zip_radius, zip_error, zip_filter,
        ],
        queue=False,
        api_name=False,
    )
    step_outputs = [report, pdf, next_step, run_state, find_btn, targets_btn, score_btn, report_btn, nvidia_key, work_status]
    pipeline_click = {
        "show_progress": "full",
        "concurrency_limit": 1,
        "concurrency_id": PIPELINE_QUEUE,
        "trigger_mode": "once",
        "api_name": False,
    }
    find_event = find_btn.click(
        find_trials,
        inputs=[selected_condition, run_state],
        outputs=step_outputs,
        **pipeline_click,
    )
    find_event.then(_score_note, inputs=[run_state], outputs=[score_note], queue=False, api_name=False)
    targets_event = targets_btn.click(
        look_up_targets,
        inputs=[run_state],
        outputs=step_outputs,
        **pipeline_click,
    )
    targets_event.then(_score_note, inputs=[run_state], outputs=[score_note], queue=False, api_name=False)
    score_event = score_btn.click(
        score_molecules,
        inputs=[nvidia_key, run_state],
        outputs=step_outputs,
        **pipeline_click,
    )
    score_event.then(_score_note, inputs=[run_state], outputs=[score_note], queue=False, api_name=False)
    report_event = report_btn.click(
        build_report,
        inputs=[run_state],
        outputs=step_outputs,
        **pipeline_click,
    )
    report_event.then(_score_note, inputs=[run_state], outputs=[score_note], queue=False, api_name=False)
    example_event = example_btn.click(
        run_example,
        outputs=step_outputs,
        **pipeline_click,
    )
    example_event.then(_score_note, inputs=[run_state], outputs=[score_note], queue=False, api_name=False)
    cancel_btn.click(
        fn=lambda state: (
            _panel("The step was cancelled. Partial output above may be incomplete."),
            None,
            _next_step(state or _empty_state()),
            state or _empty_state(),
            *_buttons(state or _empty_state()),
            "",
            IDLE_STATUS,
        ),
        inputs=[run_state],
        outputs=step_outputs,
        cancels=[find_event, targets_event, score_event, report_event, example_event],
        queue=False,
        api_name=False,
    ).then(_score_note, inputs=[run_state], outputs=[score_note], queue=False, api_name=False)
    demo.load(lambda: "", outputs=[nvidia_key], queue=False, api_name=False)

if __name__ == "__main__":
    demo.queue(default_concurrency_limit=1, max_size=20, status_update_rate=1).launch(show_api=False)

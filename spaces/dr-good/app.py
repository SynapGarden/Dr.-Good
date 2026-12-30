# Copyright 2026 SynapGarden
# Licensed under the Apache License, Version 2.0.

"""Public Gradio trial finder for Dr. Good."""

from __future__ import annotations

import base64
from collections.abc import Iterator
from functools import partial
from html import escape
from pathlib import Path

import gradio as gr

from drgood.conditions import CONDITION_CHOICES, CONDITION_LABELS, CONDITION_NAMES
from drgood import trial_finder
from drgood.zip_geo import DEFAULT_RADIUS, RADIUS_CHOICES, resolve_zip_area

ROOT = Path(__file__).resolve().parent
LOGO = ROOT / "logo.png"
LOGO_HTML = (
    '<div class="drgood-logo-wrap">'
    f'<img src="data:image/png;base64,{base64.b64encode(LOGO.read_bytes()).decode("ascii")}" alt="Dr. Good">'
    "</div>"
)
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
    if (typed && !option?.getAttribute("aria-label")?.toLowerCase().includes(typed)) {
      event.preventDefault();
      event.stopPropagation();
    }
  }, true);
}
"""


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
            yield (gr.skip(),) * 4 + ("Select a specific disease from the suggestions first.",) + (gr.skip(),) * len(registry_outputs)
            return
        name = CONDITION_LABELS[value]
        yield (
            value,
            gr.update(visible=False),
            gr.update(visible=True),
            f"<h2>{escape(name)}</h2>",
            "",
        ) + registry_loading()
        yield (gr.skip(),) * 5 + render_registry(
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
        outputs=[selected_condition, condition_entry, condition_options, condition_heading, condition_error, *registry_outputs],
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

if __name__ == "__main__":
    demo.queue(default_concurrency_limit=1, max_size=20, status_update_rate=1).launch(show_api=False)

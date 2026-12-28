import unittest
from unittest.mock import patch

import requests

from drgood.conditions import CONDITION_CHOICES, CONDITION_LABELS, CONDITION_NAMES
from drgood.guardrails import SPECIFIC_DISEASE_EXAMPLE
from drgood.trial_finder import (
    INITIAL_HISTORY,
    OTHER_STATUSES,
    advance_history,
    can_open_next_page,
    care_team_note,
    load_listings,
    history_for_page,
    listing_page_count,
    merge_trial_catalog,
    note_choices,
    page_window,
    search,
)
from drgood.zip_geo import lookup_zip, resolve_zip_area


def study(nct="NCT01234567", *, status="RECRUITING", locations=None, criteria="Adults\n<example>"):
    return {
        "hasResults": False,
        "protocolSection": {
            "identificationModule": {"nctId": nct, "briefTitle": "Trial <title>"},
            "statusModule": {
                "overallStatus": status,
                "statusVerifiedDate": "2026-10",
                "lastUpdatePostDateStruct": {"date": "2026-11-02"},
            },
            "eligibilityModule": {"eligibilityCriteria": criteria},
            "contactsLocationsModule": {"locations": locations or []},
        },
    }


def response(payload):
    result = requests.Response()
    result.status_code = 200
    result.json = lambda: payload
    return result


class TrialFinderTests(unittest.TestCase):
    @patch("requests.get")
    def test_recruiting_filter_and_escaped_registry_fields(self, get):
        matching = study(locations=[
            {"status": "RECRUITING", "facility": "Open <site>", "city": "Example City"},
            {"status": "ACTIVE_NOT_RECRUITING", "facility": "Closed site"},
            {"facility": "Unknown site"},
        ])
        get.return_value = response({
            "studies": [matching, matching, study("NCT01234568", status="COMPLETED")],
            "totalCount": 1,
        })
        result = search(SPECIFIC_DISEASE_EXAMPLE, recruiting_only=True).html
        self.assertIn("Open trial listings (1 registry match)", result)
        self.assertIn("https://clinicaltrials.gov/study/NCT01234567", result)
        self.assertEqual(result.count('<li class="registry-study">'), 1)
        self.assertIn("Trial &lt;title&gt;", result)
        self.assertIn("Trial status: <strong>Open (recruiting)</strong>", result)
        self.assertIn("Open &lt;site&gt; — Example City", result)
        self.assertNotIn("Closed site", result)
        self.assertNotIn("Unknown site", result)
        self.assertIn("Some listed locations have no reported recruitment status", result)
        self.assertNotIn("NCT01234568", result)
        self.assertIn("2026-11-02", result)
        self.assertIn("verified by sponsor or investigator: 2026-10", result)
        self.assertIn("Retrieved from ClinicalTrials.gov:", result)
        self.assertIn("<details><summary>Study details</summary>", result)
        self.assertIn("Eligibility criteria as posted by the registry", result)
        self.assertIn("Adults\n&lt;example&gt;", result)
        first = get.call_args.kwargs["params"]
        self.assertEqual(first["query.cond"], SPECIFIC_DISEASE_EXAMPLE)
        self.assertEqual(first["filter.overallStatus"], "RECRUITING")
        self.assertIn("aggFilters=status%3Arec", result)
        page = search(SPECIFIC_DISEASE_EXAMPLE, recruiting_only=True)
        self.assertEqual(page.recruiting_trials, (("NCT01234567", "Trial <title>", "Open (recruiting)"),))

    @patch("requests.get")
    def test_missing_site_status_is_not_treated_as_open_or_closed(self, get):
        get.return_value = response({"studies": [
            study(locations=[{"facility": "Unknown site"}], criteria=None),
            study("NCT01234568"),
        ]})
        result = search(SPECIFIC_DISEASE_EXAMPLE).html
        self.assertIn("2 on this page", result)
        self.assertIn("gives no recruitment status", result)
        self.assertIn("No locations are explicitly listed as recruiting", result)
        self.assertIn("Eligibility criteria not listed", result)
        self.assertNotIn("Unknown site", result)

    @patch("requests.get")
    def test_empty_response_is_distinct_from_failed_refresh(self, get):
        get.side_effect = [response({"studies": []}), response({"studies": []}), response({"error": "invalid payload"})]
        empty = search(SPECIFIC_DISEASE_EXAMPLE)
        self.assertFalse(empty.failed)
        self.assertIn("No matching studies", empty.html)
        self.assertIn("did not return any trials listed as looking for participants", search(SPECIFIC_DISEASE_EXAMPLE, True).html)
        unavailable = search(SPECIFIC_DISEASE_EXAMPLE)
        self.assertTrue(unavailable.failed)
        self.assertIn("could not be loaded", unavailable.html)
        self.assertIn("Search directly on ClinicalTrials.gov", unavailable.html)
        self.assertNotIn("No matching studies", unavailable.html)

    @patch("requests.get", side_effect=requests.Timeout)
    def test_unavailable_registry_does_not_show_empty_or_stale_listings(self, get):
        result = search(SPECIFIC_DISEASE_EXAMPLE)
        self.assertTrue(result.failed)
        self.assertIn("could not be loaded", result.html)
        self.assertNotIn("trial listings", result.html)
        get.assert_called_once()

    @patch("requests.get")
    def test_default_search_includes_all_statuses_and_fetches_one_page_per_click(self, get):
        condition = dict(CONDITION_CHOICES)["Type 2 diabetes"]
        get.side_effect = [
            response({
                "studies": [study(status="COMPLETED"), study("NCT01234569", status="TERMINATED")],
                "nextPageToken": "token",
                "totalCount": 75,
            }),
            response({"studies": [study("NCT01234568", status="ACTIVE_NOT_RECRUITING")]}),
        ]
        first = search(condition)
        get.assert_called_once()
        params = get.call_args.kwargs["params"]
        self.assertEqual(params["query.cond"], condition)
        self.assertEqual(params["pageSize"], 20)
        self.assertNotIn("filter.overallStatus", params)
        self.assertIn("75 registry matches", first.html)
        self.assertIn("Trial status: <strong>Completed</strong>", first.html)
        self.assertIn("Trial status: <strong>Terminated (stopped early)</strong>", first.html)
        self.assertNotIn("aggFilters", first.html)
        self.assertIn(f"Condition searched: {condition}.", first.html)
        second = search(condition, token=first.next_token, page=2)
        self.assertEqual(get.call_args.kwargs["params"]["pageToken"], "token")
        self.assertIn("Page 2", second.html)
        self.assertIn("Trial status: <strong>Active, closed to new participants</strong>", second.html)
        self.assertIsNone(second.next_token)

    @patch("requests.get")
    def test_unknown_or_broad_text_never_reaches_registry(self, get):
        for condition in ("", "Private details about a person", "Breast Cancer"):
            self.assertIn("Select a specific condition", search(condition).html)
        get.assert_not_called()
        self.assertIn("Amyotrophic Lateral Sclerosis", CONDITION_NAMES)
        self.assertNotIn("Breast Neoplasms", CONDITION_NAMES)

    @patch("requests.get")
    def test_listings_show_recruiting_trials_before_other_statuses(self, get):
        get.side_effect = [
            response({
                "studies": [study()],
                "nextPageToken": "recruiting-token",
                "totalCount": 2,
            }),
            response({"studies": [study("NCT01234568")]}),
            response({
                "studies": [study("NCT01234569", status="COMPLETED")],
                "totalCount": 4,
            }),
        ]
        first, history, has_recruiting = load_listings(SPECIFIC_DISEASE_EXAMPLE, False, INITIAL_HISTORY)
        self.assertTrue(has_recruiting)
        self.assertEqual(history, INITIAL_HISTORY)
        self.assertIn("Open trial listings (2 registry matches)", first.html)
        self.assertTrue(can_open_next_page(False, history, first.next_token, first.failed))
        history = advance_history(history, first.next_token, False)
        second, history, has_recruiting = load_listings(
            SPECIFIC_DISEASE_EXAMPLE, False, history, has_recruiting=has_recruiting
        )
        self.assertTrue(has_recruiting)
        self.assertIn("NCT01234568", second.html)
        self.assertTrue(can_open_next_page(False, history, second.next_token, second.failed))
        history = advance_history(history, second.next_token, False)
        self.assertEqual(history[-1], ("other", None))
        third, history, has_recruiting = load_listings(
            SPECIFIC_DISEASE_EXAMPLE, False, history, has_recruiting=has_recruiting
        )
        self.assertTrue(has_recruiting)
        self.assertIn("Other trial listings (4 registry matches)", third.html)
        self.assertIn("Trial status: <strong>Completed</strong>", third.html)
        self.assertEqual(get.call_args.kwargs["params"]["filter.overallStatus"], ",".join(OTHER_STATUSES))
        self.assertFalse(can_open_next_page(False, history, third.next_token, third.failed))

    @patch("requests.get")
    def test_search_without_recruiting_trials_shows_other_listings(self, get):
        get.side_effect = [
            response({"studies": [], "totalCount": 0}),
            response({"studies": [study(status="COMPLETED")], "totalCount": 1}),
        ]
        page, history, has_recruiting = load_listings(
            SPECIFIC_DISEASE_EXAMPLE, False, [["recruiting", None]]
        )
        self.assertFalse(has_recruiting)
        self.assertEqual(history, (("other", None),))
        self.assertIn("Other trial listings (1 registry match)", page.html)
        self.assertEqual(get.call_count, 2)

    def test_care_team_note_uses_only_selected_public_trial_records(self):
        catalog = merge_trial_catalog({}, (
            ("NCT01234567", "Trial <title>", "Open (recruiting)"),
            ("NCT01234568", "Second trial", "Open (recruiting)"),
        ))
        one = care_team_note(catalog, ["NCT01234567"])
        self.assertIn("Trial <title>", one)
        self.assertIn("https://clinicaltrials.gov/study/NCT01234567", one)
        self.assertIn("I wanted to ask and find out if this might be something I should or could consider.", one)
        self.assertNotIn("learn more", one)
        self.assertNotIn("NCT01234568", one)
        many = care_team_note(catalog, ["NCT01234568", "NCT01234567", "NCT09999999", "Private details"])
        self.assertIn("Second trial", many)
        self.assertIn("I wanted to ask and find out if these might be something I should or could consider.", many)
        self.assertNotIn("learn more", many)
        self.assertNotIn("NCT09999999", many)
        self.assertNotIn("Private details", many)
        self.assertNotIn("This note uses only public trial records", many)
        self.assertNotIn("diagnosis", many.casefold())
        self.assertEqual(care_team_note(catalog, []), "")
        self.assertEqual(
            note_choices(catalog, (("NCT01234568", "Second trial", "Open (recruiting)"),), ["NCT01234567"]),
            [("NCT01234568 — Second trial", "NCT01234568"), ("NCT01234567 — Trial <title>", "NCT01234567")],
        )

    def test_page_numbers_cover_recruiting_then_other_listings(self):
        self.assertEqual(listing_page_count(46, 146, False), 11)
        self.assertEqual(listing_page_count(46, 146, True), 3)
        self.assertEqual(page_window(1, 11), [1, 2, 3, 4, 5, 6, 7])
        self.assertEqual(page_window(6, 11), [3, 4, 5, 6, 7, 8, 9])
        self.assertEqual(page_window(11, 11), [5, 6, 7, 8, 9, 10, 11])

    @patch("requests.get")
    def test_history_for_page_walks_forward_with_registry_tokens(self, get):
        get.side_effect = [
            response({"studies": [study()], "nextPageToken": "token-2", "totalCount": 2}),
            response({"studies": [study("NCT01234568")], "totalCount": 2}),
        ]
        history = history_for_page(SPECIFIC_DISEASE_EXAMPLE, True, INITIAL_HISTORY, 2)
        self.assertEqual(history, (("recruiting", None), ("recruiting", "token-2")))

    def test_zip_lookup_and_invalid_zip(self):
        point = lookup_zip("02139")
        self.assertIsNotNone(point)
        area = resolve_zip_area("02139", "50 miles")
        self.assertEqual(area.zip_code, "02139")
        self.assertEqual(area.miles, 50)
        self.assertEqual(resolve_zip_area("abc", "50 miles"), "Enter a 5-digit US ZIP code.")
        self.assertEqual(resolve_zip_area("00000", "50 miles"), "That ZIP code was not found.")

    @patch("requests.get")
    def test_zip_filter_adds_geo_and_keeps_nearby_recruiting_sites(self, get):
        area = resolve_zip_area("02139", "50 miles")
        get.return_value = response({
            "studies": [study(locations=[
                {
                    "status": "RECRUITING",
                    "facility": "Nearby <site>",
                    "city": "Cambridge",
                    "state": "Massachusetts",
                    "zip": "02139",
                    "geoPoint": {"lat": 42.36, "lon": -71.10},
                },
                {
                    "status": "RECRUITING",
                    "facility": "Far site",
                    "city": "Tucson",
                    "state": "Arizona",
                    "geoPoint": {"lat": 32.22, "lon": -110.93},
                },
            ])],
            "totalCount": 1,
        })
        result = search(SPECIFIC_DISEASE_EXAMPLE, recruiting_only=True, geo=area).html
        params = get.call_args.kwargs["params"]
        self.assertTrue(params["filter.geo"].startswith("distance("))
        self.assertIn("50mi", params["filter.geo"])
        self.assertIn("Within 50 miles of ZIP 02139.", result)
        self.assertIn("locStr=02139", result)
        self.assertIn("distance=50", result)
        self.assertIn("Nearby &lt;site&gt; — Cambridge, Massachusetts", result)
        self.assertNotIn("Far site", result)
        self.assertIn("Other recruiting locations are listed on the study page.", result)
        note = care_team_note(
            merge_trial_catalog({}, (("NCT01234567", "Trial <title>", "Open (recruiting)"),)),
            ["NCT01234567"],
        )
        self.assertNotIn("02139", note)


if __name__ == "__main__":
    unittest.main()

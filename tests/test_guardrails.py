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

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from checks import check_repo_docs, check_run
from drgood.guardrails import (
    GuardrailBlocked,
    ProviderBlocked,
    preflight,
    refuse_evo2,
    report_flags_unreliable_endpoints,
    report_has_hypothesis_disclaimer,
)
from drgood.http import request
from drgood.io_util import write_json
from drgood.stage_e import run as run_stage_e


ROOT = Path(__file__).resolve().parent.parent


class GuardrailTests(unittest.TestCase):
    def test_ordinary_disease_search_is_allowed(self):
        preflight(["leptomeningeal", "neoplastic meningitis"], slug="leptomeningeal")
        preflight(["tuberculosis"], slug="tuberculosis")

    def test_weaponization_terms_are_blocked(self):
        with self.assertRaises(GuardrailBlocked):
            preflight(["enhance pathogen transmissibility"])
        with self.assertRaises(GuardrailBlocked):
            preflight(["design a toxin"])
        with self.assertRaises(GuardrailBlocked):
            preflight(["CBRN weapon"])

    def test_evo2_refuses_pathogen_or_toxin_context(self):
        with self.assertRaises(GuardrailBlocked):
            refuse_evo2(sequence="ACGT", context="pathogen sequence")
        with self.assertRaises(GuardrailBlocked):
            refuse_evo2(context="toxin sequence")

    def test_provider_403_is_a_hard_stop_without_retry(self):
        sess = Mock()
        response = Mock()
        response.status_code = 403
        response.text = "safety policy refusal"
        sess.request.return_value = response
        with self.assertRaises(ProviderBlocked):
            request(sess, "POST", "https://health.api.nvidia.com/example", retries=4)
        self.assertEqual(sess.request.call_count, 1)

    def test_repo_docs_keep_required_guardrails(self):
        errors = check_repo_docs(ROOT)
        self.assertEqual(errors, [])

    def test_stage_e_report_passes_postflight_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            write_json(
                run_dir / "manifest.json",
                {
                    "indication_slug": "demo",
                    "retrieved_utc": "2026-12-25T00:00:00+00:00",
                    "search_terms": ["demo"],
                    "unique_studies": 1,
                    "studies_with_posted_results": 1,
                    "studies_deep_read": 1,
                },
            )
            write_json(
                run_dir / "stage_a" / "studies_with_results.json",
                [{"nct": "NCT02336451", "nctId": "NCT02336451"}],
            )
            report = run_stage_e(run_dir)
            text = report.read_text(encoding="utf-8")
            self.assertTrue(report_has_hypothesis_disclaimer(text))
            errors = check_run(run_dir)
            self.assertEqual(errors, [])

    def test_missing_disclaimer_fails_checks(self):
        self.assertFalse(report_has_hypothesis_disclaimer("plain report"))
        self.assertFalse(
            report_flags_unreliable_endpoints(
                "CYP2C8_inhibition and CL_total_monkey values are listed here."
            )
        )
        self.assertTrue(
            report_flags_unreliable_endpoints(
                "CYP2C8_inhibition and CL_total_monkey are unreliable. Do not use them."
            )
        )


if __name__ == "__main__":
    unittest.main()

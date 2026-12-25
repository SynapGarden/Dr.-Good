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

import os
import tempfile
import unittest
from pathlib import Path

from drgood.envutil import load_env, nvidia_api_key
from drgood.io_util import slugify, write_json
from drgood.stage_a import summarize_study
from drgood.stage_b import DOCKABLE_TARGET_TYPES, name_variants, score_molecule, structure_matches_target
from drgood.stage_c import run as run_stage_c
from drgood.stage_d import run as run_stage_d
from drgood.stage_e import run as run_stage_e


SAMPLE_STUDY = {
    "hasResults": True,
    "protocolSection": {
        "identificationModule": {"nctId": "NCT02336451", "briefTitle": "Ceritinib example"},
        "statusModule": {"overallStatus": "COMPLETED"},
        "designModule": {
            "phases": ["PHASE2"],
            "designInfo": {"allocation": "NON_RANDOMIZED", "interventionModel": "PARALLEL"},
            "enrollmentInfo": {"count": 156},
        },
        "armsInterventionsModule": {"interventions": [{"type": "DRUG", "name": "Ceritinib"}]},
    },
    "resultsSection": {
        "outcomeMeasuresModule": {
            "outcomeMeasures": [
                {
                    "type": "PRIMARY",
                    "title": "Overall Response Rate",
                    "unitOfMeasure": "%",
                    "groups": [{"id": "OG000", "title": "Arm 1"}],
                    "classes": [{"categories": [{"measurements": [{"groupId": "OG000", "value": "35.7"}]}]}],
                }
            ]
        },
        "adverseEventsModule": {
            "eventGroups": [
                {
                    "id": "EG000",
                    "title": "Arm 1",
                    "deathsNumAffected": 8,
                    "deathsNumAtRisk": 42,
                    "seriousNumAffected": 28,
                    "seriousNumAtRisk": 42,
                }
            ]
        },
    },
}


class OfflineHarnessTests(unittest.TestCase):
    def test_slugify(self):
        self.assertEqual(slugify("Neoplastic meningitis"), "neoplastic-meningitis")

    def test_name_variants_strip_dosage_words(self):
        variants = name_variants("cytarabine liposome injection")
        self.assertIn("cytarabine", variants)

    def test_chembl_score_prefers_synonym_match(self):
        variants = name_variants("epothilone B")
        unrelated = {"pref_name": None, "molecule_type": "Small molecule", "molecule_synonyms": []}
        matched = {
            "pref_name": "PATUPILONE",
            "molecule_type": "Small molecule",
            "molecule_synonyms": [{"molecule_synonym": "Epothilone b"}],
        }
        self.assertGreater(score_molecule(matched, variants), score_molecule(unrelated, variants))

    def test_protein_family_is_not_dockable(self):
        self.assertIn("SINGLE PROTEIN", DOCKABLE_TARGET_TYPES)
        self.assertNotIn("PROTEIN FAMILY", DOCKABLE_TARGET_TYPES)
        self.assertNotIn("NUCLEIC-ACID", DOCKABLE_TARGET_TYPES)

    def test_structure_match_rejects_unrelated_fab(self):
        self.assertTrue(
            structure_matches_target(
                "Crystal Structure of Anaplastic Lymphoma Kinase Complexed with LDK378",
                "ALK tyrosine kinase receptor",
                "ALK tyrosine kinase receptor",
            )
        )
        self.assertFalse(
            structure_matches_target(
                "Orthorhombic form of IgG1 Fab fragment",
                "Fab fragment",
                "Tubulin",
            )
        )

    def test_summarize_study_uses_posted_values(self):
        summary = summarize_study(SAMPLE_STUDY)
        self.assertEqual(summary["nct"], "NCT02336451")
        self.assertIn("35.7", summary["headline"])
        self.assertIn("deaths 8 of 42", summary["adverseEvents"]["summary"])

    def test_stage_c_skips_without_key(self):
        old_nvidia = os.environ.pop("NVIDIA_API_KEY", None)
        old_ngc = os.environ.pop("NGC_API_KEY", None)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                run_dir = Path(tmp)
                write_json(
                    run_dir / "stage_b" / "targets.json",
                    [{"drug": "ceritinib", "eligible_for_stage_c": True, "smiles": "C", "pdb_path": "x", "sequence": "M"}],
                )
                status = run_stage_c(run_dir)
                self.assertFalse(status["ran"])
                self.assertIn("NVIDIA_API_KEY", status["reason"])
        finally:
            if old_nvidia is not None:
                os.environ["NVIDIA_API_KEY"] = old_nvidia
            if old_ngc is not None:
                os.environ["NGC_API_KEY"] = old_ngc

    def test_stage_e_writes_report_from_partial_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            write_json(
                run_dir / "manifest.json",
                {
                    "indication_slug": "demo",
                    "retrieved_utc": "2026-12-25T00:00:00+00:00",
                    "search_terms": ["demo"],
                    "unique_studies": 2,
                    "studies_with_posted_results": 1,
                    "studies_deep_read": 1,
                },
            )
            write_json(run_dir / "stage_a" / "studies_with_results.json", [summarize_study(SAMPLE_STUDY)])
            write_json(run_dir / "stage_c" / "status.json", {"stage": "C", "ran": False, "reason": "no key"})
            write_json(run_dir / "stage_d" / "status.json", {"stage": "D", "ran": False, "reason": "no GPU"})
            report = run_stage_e(run_dir)
            text = report.read_text(encoding="utf-8")
            self.assertIn("NCT02336451", text)
            self.assertIn("Stage C: did not run", text)
            self.assertIn("Nothing was substituted", text)

    def test_load_env_does_not_override_existing(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / ".env"
            env_path.write_text("NVIDIA_API_KEY=from-file\n", encoding="utf-8")
            os.environ["NVIDIA_API_KEY"] = "from-env"
            load_env(env_path)
            self.assertEqual(nvidia_api_key(), "from-env")
            del os.environ["NVIDIA_API_KEY"]

    def test_stage_d_skips_without_gpu_or_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            status = run_stage_d(run_dir)
            self.assertFalse(status["ran"])
            self.assertIn("No ADMET numbers", (run_dir / "stage_d" / "summary.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

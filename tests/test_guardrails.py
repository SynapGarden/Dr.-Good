# Copyright 2026 SynapGarden
# Licensed under the Apache License, Version 2.0.

import unittest
from pathlib import Path

from checks import check_repo_docs
from drgood.guardrails import GuardrailBlocked, preflight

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

    def test_repo_docs_keep_required_guardrails(self):
        errors = check_repo_docs(ROOT)
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()

"""The website's local examples must agree with the Python classifier."""
import json
import unittest

import lab


class Lab(unittest.TestCase):
    def test_recheck_matches_scenario(self):
        cases = lab.cases()
        self.assertEqual(len(cases), 7)
        self.assertEqual([c["rows"][0]["status"] for c in cases],
                         ["RUNNING", "COMPLETED", "UNKNOWN", "UNKNOWN", "RUNNING", "UNKNOWN", "UNKNOWN"])
        self.assertEqual(cases[1]["rows"][0]["change"], "RUNNING -> COMPLETED")
        self.assertTrue(all(row["action"] == "REVIEW" for row in cases[-1]["rows"]))
        self.assertNotIn("shot", cases[4]["rows"][1]["reason"])
        self.assertIn("failure details", cases[4]["rows"][1]["reason"])

    def test_site_includes_exact_canonical_data(self):
        page = lab.PAGE.read_text(encoding="utf-8")
        self.assertEqual(lab.refresh(page), page)
        data = page.split(lab.OPEN)[1].split(lab.CLOSE)[0]
        self.assertEqual(json.loads(data), lab.cases())
        self.assertNotIn("UNMAPPED_FAULT", data)
        self.assertNotIn("<", data)

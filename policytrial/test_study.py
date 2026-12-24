"""Check published joins offline, retaining the failed slot in every denominator."""
from copy import deepcopy
import unittest

from guardian.control import load
from guardian.evidence import Mismatch
from . import study


class PublicStudy(unittest.TestCase):
    def setUp(self):
        self.saved = load(study.HERE / "results.json")

    def test_public_table(self):
        self.assertEqual(study.check(self.saved)["C"]["arrivals"], [3, 0, 0, 3, 0])

    def test_a_403_and_an_empty_counter_alone_are_insufficient(self):
        def refusal(row):
            row["calls"][2]["l7"] = None

        def received(row):
            row["calls"][2]["receipt_utc"] = row["calls"][3]["receipt_utc"]

        def omitted(row):
            row["calls"].pop(3)

        def premature(row):
            row["change_requested_ms"] = row["handoff"]["at"] - 1

        def pending(row):
            row["revisions"][1]["loaded_at_ms"] = row["final_policy_sample_ms"] + 1

        def late(row):
            row["calls"][-1]["decision_ms"] = row["health"]["at"] + 1

        def different(row):
            row["calls"][4]["path"] = row["calls"][1]["path"]

        def wrong_output(row):
            row["handoff"]["files"]["handoff.md"] = "0"*64

        def replacement(row):
            row["same_workload"] = False

        def dead(row):
            row["health"]["http"] = 503

        for edit in (refusal, received, omitted, premature, pending, late, different, wrong_output, replacement, dead):
            with self.subTest(edit=edit.__name__):
                data = deepcopy(self.saved)
                edit(next(x for x in data["trials"] if x["arm"] == "C"))
                with self.assertRaises(Mismatch):
                    study.check(data)

    def test_failure_cannot_disappear(self):
        self.saved["failures"].clear()
        with self.assertRaises(Mismatch):
            study.check(self.saved)

    def test_count_cannot_change(self):
        self.saved["totals"]["B"]["completed"] = 3
        with self.assertRaises(Mismatch):
            study.check(self.saved)

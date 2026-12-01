"""County rules in the publication policy: what the coverage-map builder withholds, and the
mistakes it refuses (a removal request must never ship as a rule that hides nothing)."""
import importlib.util
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location(
    "make_coverage_map_data", os.path.join(ROOT, "tools", "make_coverage_map_data.py"))
builder = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(builder)

ALL = list(builder.PERSON_COLUMNS)
POLICY = {
    "schema_version": 1,
    "default": {"exclude_fields": []},
    "states": {"NJ": {"exclude_fields": ["owner", "situs_address"]}},
    "counties": {"53063": {"exclude_fields": ALL, "reason": "removal request"}},
}


class CountyRuleTests(unittest.TestCase):
    def test_county_rule_adds_to_the_state_rule(self):
        self.assertEqual(builder.excluded_columns(POLICY, "WA", "53063"), set(ALL))
        self.assertEqual(builder.excluded_columns(POLICY, "WA", "53033"), set())
        self.assertEqual(builder.excluded_columns(POLICY, "NJ", "34023"), {"owner", "situs_address"})

    def test_output_row_check(self):
        self.assertTrue(builder.withheld_ok({"fips": "53063", "q": "https://x/0/query"}, set(ALL)))
        self.assertFalse(builder.withheld_ok({"o": "OWNER"}, {"owner"}))
        self.assertFalse(builder.withheld_ok({"sa": "ADDR"}, {"situs_address"}))
        self.assertFalse(builder.withheld_ok({"m": "ma=A;mc=B"}, {"mail_city"}))
        self.assertTrue(builder.withheld_ok({"m": "ma=A"}, {"mail_city"}))

    def test_mistakes_stop_the_build(self):
        known = {"53063", "53033"}
        builder.check_policy(POLICY, known)
        for bad in ({"5306": {"exclude_fields": ALL}},
                    {"99999": {"exclude_fields": ALL}},
                    {"53063": {"exclude_fields": ["mailing_adress"]}},
                    {"53063": {"exclude_fields": []}},
                    {"53063": {}},
                    ["53063"]):
            with self.assertRaises(SystemExit, msg=repr(bad)):
                builder.check_policy(dict(POLICY, counties=bad), known)

    def test_the_policy_file_keeps_a_county_slot(self):
        with open(os.path.join(ROOT, "config", "publication_policy.json"), encoding="utf-8") as fh:
            policy = json.load(fh)
        self.assertIsInstance(policy.get("counties"), dict)
        for rule in policy["counties"].values():
            self.assertTrue(set(rule["exclude_fields"]) <= set(ALL))


if __name__ == "__main__":
    unittest.main(verbosity=2)

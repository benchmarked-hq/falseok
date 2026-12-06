"""Hostile and broken inputs (tests/data/v6_hostile.json): no undocumented exception, strict JSON, same result twice.

The fixture holds about 300 small cases made by the v6 fuzz harness (mutated pages from tests/pages, hostile pages,
token soup, odd arguments, check_api bodies, site-memory runs). Cases listed in its expected_failures fail that
property today and are skipped for it until the fix lands. The JS tests check the same cases give Python's results.
"""
import base64
import datetime as _dt
import json
import os
import unittest

from falseok import check_page
from falseok import page as P
from falseok.api import check_api
from falseok.memory import SiteMemory, check_pages_with_memory

FIXTURE = os.path.join(os.path.dirname(__file__), "data", "v6_hostile.json")
with open(FIXTURE, encoding="utf-8") as _f:
    DATA = json.load(_f)
XFAIL = {}
for _x in DATA["expected_failures"]:
    XFAIL.setdefault(_x["id"], set()).add(_x["property"])
NOW = _dt.datetime.fromtimestamp(DATA["now"] / 1000, tz=_dt.timezone.utc)


class _FixedNow(_dt.datetime):
    """datetime with now() pinned to the fixture's time, so Retry-After dates give the same seconds every run."""

    @classmethod
    def now(cls, tz=None):
        return NOW if tz is None else NOW.astimezone(tz)


def dec(v):
    """The fixture's tagged JSON back to Python: {"$b": base64} bytes, {"$o": pairs} dict, {"$json": text}, {"$n": nan}."""
    if isinstance(v, list):
        return [dec(x) for x in v]
    if isinstance(v, dict):
        if "$b" in v:
            return base64.b64decode(v["$b"])
        if "$o" in v:
            return {k: dec(x) for k, x in v["$o"]}
        if "$json" in v:
            return json.loads(v["$json"])
        if "$n" in v:
            return float(v["$n"])
        return {k: dec(x) for k, x in v.items()}
    return v


def run(case):
    """One fixture case through the Python package, as JSON-ready data."""
    if case["op"] == "memory":
        ph = case["per_host"]
        mem = SiteMemory() if ph is None else SiteMemory(dec(ph))
        steps = [(dec(s["body"]), dec(s["opts"])) for s in case["steps"]]
        if case["mode"] == "batch":
            res = [r.to_dict() for r in check_pages_with_memory([{"html": b, **kw} for b, kw in steps], memory=mem)]
        else:
            res = [mem.check_page(b, **kw).to_dict() for b, kw in steps]
        return {"results": res, "saved": json.dumps(mem.to_dict(), separators=(",", ":"))}
    fn = check_page if case["op"] == "page" else check_api
    return fn(dec(case["body"]), **dec(case["opts"])).to_dict()


class HostileInputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._real = P.datetime
        P.datetime = _FixedNow

    @classmethod
    def tearDownClass(cls):
        P.datetime = cls._real

    def test_fixture_size(self):
        self.assertGreaterEqual(len(DATA["cases"]), 250)

    def test_properties(self):
        for case in DATA["cases"]:
            skip = XFAIL.get(case["id"], set())
            with self.subTest(case=case["id"]):
                expected = case["expected"]
                raises = isinstance(expected, dict) and "error" in expected
                try:
                    first = run(case)
                except Exception as e:  # P1: only a documented argument error (ValueError from check_page)
                    if "P1" in skip:
                        continue
                    if not (raises and case["op"] == "page" and isinstance(e, ValueError)):
                        raise
                    continue
                if "P2" not in skip:
                    json.dumps(first, allow_nan=False)
                if "P3" not in skip:
                    self.assertEqual(json.dumps(first, sort_keys=True), json.dumps(run(case), sort_keys=True))


if __name__ == "__main__":
    unittest.main()

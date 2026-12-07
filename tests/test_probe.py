"""0.6: the caller-driven "not found" probe in SiteMemory (probe_url, register_probe), checked on the scenarios shared
with the JavaScript package (tests/data/probe_cases.json) and on a few direct cases."""
import json
import os
import tempfile
import unittest
from pathlib import Path

from falseok import SiteMemory, check_pages_with_memory
from falseok.memory import PROBES

CASES = Path(__file__).parent / "data" / "probe_cases.json"


def _brief(r) -> dict:
    """The fields of a result the scenarios compare."""
    return {"verdict": r.verdict, "confidence": r.confidence, "action": r.action, "reason": r.reason,
            "signals": [s.id for s in r.signals]}


def _plain(d: dict) -> dict:
    """to_dict() with the 64-bit hashes as text (JSON numbers past 2**53 do not survive every reader)."""
    def rec(r):
        return {**r, "h": str(r["h"])}
    out = {**d, "hosts": {h: [rec(r) for r in rs] for h, rs in d["hosts"].items()}}
    if "probes" in d:
        out["probes"] = {h: {**e, "f": [rec(r) for r in e["f"]]} for h, e in d["probes"].items()}
    return out


def run_case(case: dict, bodies: dict) -> list:
    """Run one scenario's steps; one output per step (a value, or {"error": exception name})."""
    def body(v):
        return bodies[v[1:]] if isinstance(v, str) and v.startswith("@") else v
    mem = SiteMemory(case.get("per_host", 200))
    outs = []
    for step in case["steps"]:
        op = step["op"]
        try:
            if op == "probe_url":
                out = mem.probe_url(step["url"], seed=step.get("seed"))
            elif op == "register":
                out = mem.register_probe(step["url"], status=step.get("status"), body=body(step.get("body")),
                                         headers=step.get("headers"), final_url=step.get("final_url"),
                                         anchor=step.get("anchor"))
            elif op == "check":
                out = _brief(mem.check_page(body(step["html"]), url=step.get("url"), final_url=step.get("final_url"),
                                            status=step.get("status"), headers=step.get("headers"),
                                            learn=step.get("learn", True)))
            elif op == "batch":
                items = [{**i, "html": body(i["html"])} for i in step["items"]]
                out = [_brief(r) for r in check_pages_with_memory(items, memory=mem)]
            elif op == "dict":
                out = _plain(mem.to_dict())
            elif op == "roundtrip":
                mem = SiteMemory.from_dict(json.loads(json.dumps(mem.to_dict())))
                out = len(mem)
            elif op == "load":
                mem = SiteMemory.from_dict(json.loads(step["text"]))
                out = len(mem)
            else:
                raise AssertionError(op)
        except ValueError as e:
            out = {"error": type(e).__name__}
        outs.append(out)
    return outs


class SharedScenarios(unittest.TestCase):
    def test_scenarios(self):
        data = json.loads(CASES.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(data["cases"]), 30)
        for case in data["cases"]:
            with self.subTest(case=case["name"]):
                self.assertEqual(run_case(case, data["bodies"]), case["expect"])


def _page(title: str, words: int, salt: str) -> str:
    text = " ".join(f"{salt}{i % 97}x{(i * 7) % 13}" for i in range(words))
    return f"<html><head><title>{title}</title></head><body><main><p>{text}</p></main></body></html>"


class DirectTests(unittest.TestCase):
    NF = _page("Shop", 200, "nf")
    REAL = _page("Shop", 200, "real")

    def test_probe_url_shape(self):
        m = SiteMemory()
        u = m.probe_url("https://www.shop.example/blog/post-2024.html?a=1#x", seed=7)
        self.assertTrue(u.startswith("https://www.shop.example/blog/") and u.endswith(".html"))
        self.assertNotIn("?", u)
        self.assertEqual(u, m.probe_url("https://www.shop.example/blog/post-2024.html?a=1#x", seed=7))
        self.assertNotEqual(m.probe_url("https://shop.example/a"), m.probe_url("https://shop.example/a"))
        for bad in (None, "", "nope", "/x", "http://[zz]/"):
            with self.assertRaises(ValueError):
                m.probe_url(bad)

    def test_soft_probe_catches_and_never_learns(self):
        m = SiteMemory()
        probe = m.probe_url("https://shop.example/item/1", seed=1)
        self.assertEqual(m.register_probe(probe, status=200, body=self.NF), {"host": "shop.example", "kind": "soft"})
        r = m.check_page(self.NF, url="https://shop.example/item/2")
        self.assertEqual((r.verdict, r.confidence, r.signals[-1].id), ("soft_404", "high", "probe-not-found"))
        self.assertTrue(m.check_page(self.REAL, url="https://shop.example/item/3").ok)
        self.assertTrue(m.check_page(self.NF, url="https://shop.example/").ok)  # a home page is never caught
        self.assertNotIn(probe.split("example")[1].lower(), [r["k"] for r in m.to_dict()["hosts"]["shop.example"]])

    def test_without_probe_identical(self):
        a, b = SiteMemory(), SiteMemory()
        b.register_probe("https://other.example/zz", status=404)
        for u in ("https://shop.example/", "https://shop.example/a", "https://shop.example/b"):
            self.assertEqual(a.check_page(self.NF, url=u).to_dict(), b.check_page(self.NF, url=u).to_dict())
        self.assertNotIn("probes", a.to_dict())

    def test_bounded_and_saved(self):
        m = SiteMemory()
        for i in range(PROBES + 2):
            m.register_probe(f"https://s.example/p{i}", status=200, body=_page("S", 200, f"v{i}"))
        e = m.to_dict()["probes"]["s.example"]
        self.assertEqual((len(e["f"]), len(e["p"])), (PROBES, PROBES))
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "m.json")
            m.save(path)
            self.assertEqual(SiteMemory.load(path).to_dict(), m.to_dict())

    def test_status_and_bytes_read_as_check_page_reads_them(self):
        """register_probe takes a status as check_page does ("404", 404.0, out of range = none); bytes addresses
        are read as UTF-8 text in probe_url and register_probe."""
        m = SiteMemory()
        self.assertEqual(m.register_probe("https://a.example/zz1", status="404")["kind"], "honest")
        self.assertEqual(m.register_probe("https://a.example/zz2", status=410.0)["kind"], "honest")
        self.assertEqual(m.register_probe("https://a.example/zz3", status=" 200 ", body="<p>x</p>")["kind"], "unknown")
        self.assertEqual(m.register_probe("https://a.example/zz4", status=99999)["kind"], "unknown")
        self.assertEqual(m.probe_url(b"https://a.example/x/y", seed=1), m.probe_url("https://a.example/x/y", seed=1))
        self.assertEqual(m.register_probe(b"https://b.example/zz", status=404), {"host": "b.example", "kind": "honest"})
        self.assertEqual(m.register_probe("https://c.example/zz", final_url=bytearray(b"/gone"))["kind"], "redirect")
        with self.assertRaises(ValueError):
            m.probe_url(b"")

    def test_old_file_loads(self):
        old = {"version": 1, "per_host": 200, "hosts": {"a.example": [{"k": "/x", "r": False, "n": 900, "h": 5, "t": 1}]}}
        self.assertEqual(SiteMemory.from_dict(old).to_dict(), old)
        with self.assertRaises(ValueError):
            SiteMemory.from_dict({**old, "probes": {"a.example": {"honest": "yes"}}})


if __name__ == "__main__":
    unittest.main()

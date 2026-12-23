import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import falseok as f

ROOT = Path(__file__).resolve().parents[1]
URL = "https://shop.example/search"
CASES = json.loads((ROOT / "js/test/fixtures/release.json").read_text())
NAMES = {"allowCategories": "allow_categories", "disableIds": "disable_ids",
         "emptyIsError": "empty_is_error", "expectMore": "expect_more"}


def cases():
    for method, body, options, verdict in CASES:
        yield getattr(f, "check_" + method)(body, **{NAMES.get(k, k): v for k, v in options.items()}), verdict


def history(first):
    m = f.SiteMemory()
    m.check_api(first, url=URL)
    return [m.check_api([], url=URL, request={"q": i}) for i in range(4)]


class Release(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.file = Path(d.name) / "in.json"

    def cli(self, *args):
        return subprocess.run([sys.executable, "-m", "falseok", *args], capture_output=True, text=True)

    def test_cases(self):
        for r, verdict in cases():
            with self.subTest(reason=r.reason):
                self.assertEqual(r.verdict, verdict)
                if verdict == "captcha":
                    self.assertEqual((r.vendor, r.confidence), ("Radware", "high"))
                self.assertNotIn("not JSON", r.reason)
                self.assertIs(r.to_dict()["ok"], r.ok)

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_live_parity(self):
        js = subprocess.check_output(["node", "-e", """
const f = require('./js');
const rows = require('./js/test/fixtures/release.json').map(([method,b,o]) =>
  (method === 'api' ? f.checkApi : f.checkPage)(b,o));
for (const first of [{}, [1]]) {
  const m = new f.SiteMemory(), url = 'https://shop.example/search';
  m.checkApi(first, {url});
  for (let q=0; q<4; q++) rows.push(m.checkApi([], {url,request:{q}}));
}
rows.push(f.checkPage('abc-ABC'+'.'.repeat(150),{expect:{pattern:'(?i)(abc)-\\\\1'}}));
console.log(JSON.stringify(rows));
"""], cwd=ROOT)
        rows = [r for r, _ in cases()] + history({}) + history([1])
        rows.append(f.check_page("abc-ABC"+"."*150, expect={"pattern": r"(?i)(abc)-\1"}))
        self.assertEqual(json.loads(js), [r.to_dict() for r in rows])

    def test_history(self):
        self.assertTrue(history({})[-1].ok)
        self.assertEqual(history([1])[-1].verdict, "empty_shell")

    def test_markers(self):
        for mark in ("awswaf", "aws-waf-token", "_cf_chl", "cf_chl_opt", "bm-verify=", "KPSDK", "cf-turnstile"):
            for value in (mark, "x"+mark+"y"):
                data = json.dumps({"note": value})
                for body in (data, "a"*200+"<script>"+data+"</script>"):
                    with self.subTest(body=body):
                        self.assertTrue(f.check_page(body).ok)

    def test_entity(self):
        self.assertEqual(f.check_page("&#"+"1"*4301+";").verdict, "empty_shell")

    def test_iterator(self):
        body = "<header>"+"a"*350+"</header><main></main>Loading..."+"<script></script>"*10
        self.assertTrue(f.check_page(body, disable_ids=iter(["main-empty","not-rendered"])).ok)

    def test_memory(self):
        for data in ({"name":"mine"}, {"hosts":{}}, {"version":2,"hosts":{},"per_host":1},
                     {"version":1,"hosts":{"x":{}},"per_host":1}):
            self.file.write_text(json.dumps(data))
            with self.subTest(data=data):
                self.assertEqual(self.cli("page", self.file, "--url", URL, "--memory", self.file).returncode, 2)
                self.assertEqual(json.loads(self.file.read_text()), data)

    def test_data(self):
        for key in ("items","rows","results","data","products"):
            self.file.write_text(json.dumps({key: []}))
            with self.subTest(key=key):
                self.assertEqual(f.load_rows(str(self.file)), [])
        self.file.write_text("[]")
        self.assertEqual(f.load_rows(self.file), [])
        self.assertFalse(f.compare([], [{"hotel":"A"}], group="hotel").ok)

    def test_invalid_data(self):
        for body in (b"<html>\nmaintenance\n</html>", b"bad\njson", b"\x1f\x8b\x08"+bytes(7)+b"\xff"*20):
            self.file.write_bytes(body)
            with self.subTest(body=body):
                with self.assertRaises(ValueError):
                    f.load_rows(str(self.file))

    def test_compare(self):
        for prefix, n in (("x"*201,1), ("today",4)):
            rows = lambda p, a: [{"id":i,"desc":None if i<a else p+str(i)} for i in range(20)]
            with self.subTest(n=n):
                self.assertTrue(f.compare(rows(prefix,n), rows("before",1)).ok)

    def test_report(self):
        r = f.check_page("a"*300, url=URL+"?ref=SAMPLE", final_url="/login")
        self.assertNotIn("SAMPLE", f.build_report([r]))
        self.assertIn("ref=", f.build_report([r]))
        self.assertIn("SAMPLE", f.build_report([r], show_query=True))

    def test_run(self):
        s = f.RunStats(min_pages=1)
        s.add(f.check_page("", status=403), URL, kind="detail", request_id="x")
        self.assertEqual(s.tripped(.3), [])
        s.finalize("x", f.check_page("x"*300))
        self.assertEqual((s.pages,s.not_ok,s.recovered), (1,0,1))
        self.assertEqual(s.summary()["kinds"], {"detail":1})
        self.assertIn("detail", f.build_report(s))
        self.assertEqual(f.check_api_response(type("R",(),{"content":b'{"error":"quota"}'})()).verdict,"rate_limited")

    def test_cli(self):
        self.file.write_text("a"*300)
        bad = self.file.with_suffix(".bad")
        bad.write_text("")
        opts = ["--url",URL,"--fail-rate","0.3"]
        self.assertEqual(self.cli("page", *([bad]*50+[self.file]*50), *opts).returncode,1)
        self.assertEqual(self.cli("page", *([bad]*20), str(bad)+"x", *opts).returncode,2)
        r = self.cli("api", bad, self.file, "--header", "cf-mitigated: challenge", "--expect-more", "--json")
        self.assertEqual([x["verdict"] for x in json.loads(r.stdout)["results"]], ["challenge"]*2)

    def test_api_status(self):
        for status in (401, 403, 404, 429, 500):
            for body in ("[]", "", b"\0"*32):
                with self.subTest(status=status, body=body):
                    page, api = f.check_page(body, status=status), f.check_api(body, status=status)
                    self.assertEqual((page.verdict, page.action, page.confidence),
                                     (api.verdict, api.action, api.confidence))

    def test_transport_retry(self):
        self.assertEqual(f.check_api({"retry_after": 15}, status=429).retry_after, 15)
        self.assertEqual(f.check_page("a"*300, now=0, headers={"Retry-After":"Thu, 01 Jan 1970 00:01:00 GMT"}).retry_after,60)

    def test_attempts(self):
        s = f.RunStats(min_pages=1)
        for key in ("a", "b"):
            s.add(f.check_page("", status=403), URL, kind="detail", request_id=key)
        s.add(f.check_page("a"*300), URL, request_id="b")
        s.finalize("b")
        s.finalize("a")
        self.assertEqual(s.summary()["verdicts"], {"ok":1, "http_error":1})
        self.assertEqual(s.tripped(.3), [("shop.example", .5, 2)])
        self.assertEqual((s.pages, s.not_ok, s.recovered), (2,1,1))

    def test_atomic_save(self):
        from unittest.mock import patch
        m = f.SiteMemory()
        m.save(self.file)
        before = self.file.read_bytes()
        with patch("os.replace", side_effect=OSError("interrupted")), self.assertRaises(OSError):
            f.SiteMemory(1).save(self.file)
        self.assertEqual(self.file.read_bytes(), before)
        self.assertEqual(list(self.file.parent.iterdir()), [self.file])

    def test_envelopes(self):
        self.file.write_text('{"items":[]}')
        for command, args in (("data", ["--max-empty-jump", "0.15", "--max-duplicates", "0.05"]),
                              ("api", ["--expect-more", "--expect-pattern","items","--expect-all","items"]),
                              ("page", ["--header","cf-mitigated: challenge"])):
            result = self.cli(command, self.file, "--json", *args)
            self.assertEqual(result.returncode, 1)
            data = json.loads(result.stdout)
            self.assertEqual((data["schema_version"], data["falseok_version"]), (1,f.__version__))
            self.assertEqual((len(data["results"]), data["errors"], data["summary"]["not_ok"]), (1,[],1))

    def test_numeric_options(self):
        page = "z"*110
        self.assertEqual(f.check_page(page, min_text="100").to_dict(), f.check_page(page, min_text=100).to_dict())

    def test_jobs_zero(self):
        self.assertTrue(f.check_pages(["z"*200], jobs=0)[0].ok)

    def test_brake_name(self):
        self.file.write_text("")
        r = self.cli("page", self.file, "--brake-rate", "0.3", "--fail-rate-min", "1")
        self.assertEqual(r.returncode, 3)

    def test_api_query_values(self):
        r = f.check_api({"error":"denied at /foo?auth=foo'SAMPLE&b=SAMPLE2"})
        self.assertNotIn("SAMPLE", f.build_report([r]))

    def test_no_loss_of_request_inputs(self):
        self.assertTrue(f.SiteMemory().check_api([], url=URL, request={"q": b"v"}).ok)

    def test_data_wording(self):
        rows = json.loads((ROOT / "js/test/fixtures/data-wording.json").read_text())
        for body, status, verdict, confidence, action in rows:
            with self.subTest(body=body, status=status):
                r = f.check_page(body, status=status)
                self.assertEqual((r.verdict, r.confidence, r.action, r.content_kind),
                                 (verdict, confidence, action, "data"))

    @unittest.skipIf(sys.platform == "win32", "POSIX permissions")
    def test_memory_permissions(self):
        import stat
        reference = self.file.with_suffix(".reference")
        reference.touch()
        m = f.SiteMemory()
        m.save(self.file)
        with self.subTest(save="new"):
            self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), stat.S_IMODE(reference.stat().st_mode))
        self.file.chmod(0o640)
        m.save(self.file)
        with self.subTest(save="replace"):
            self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), 0o640)

    def test_unknown_request(self):
        s = f.RunStats(min_pages=1)
        s.add(f.check_page("", status=403), URL, request_id="other")
        with self.assertRaisesRegex(ValueError, "^unknown request ID: q7$"):
            s.finalize("q7")
        self.assertEqual((s.summary()["pending"], s.pages, s.tripped(0.1)), (1, 0, []))

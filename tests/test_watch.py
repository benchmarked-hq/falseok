"""`falseok run`: a scraper started as it is, against a site on this machine."""
import gzip
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = json.loads((ROOT / "js/test/fixtures/contract.json").read_text(encoding="utf-8"))
GOOD = ("<html><head><title>Lamp {0}</title></head><body><h1>Lamp {0}</h1>" + "<p>A brass lamp with a linen shade, "
        "made by hand in a small workshop. It takes one bulb.</p>" * 6 + "</body></html>")
BLOCK = ('<html><head><title>Just a moment...</title><script src="/cdn-cgi/challenge-platform/h/b/orchestrate/chl_page/v1">'
         "</script></head><body>Checking your browser before accessing the site.</body></html>").encode()
READ = """
import json, sys, urllib.error, urllib.request
def get(path, read=True, **k):
    try:
        r = urllib.request.urlopen(sys.argv[1] + path, **k)
        return r.read().decode("utf-8", "replace") if read else r.close()
    except urllib.error.HTTPError as e:
        return e.read().decode()
"""


class Site(BaseHTTPRequestHandler):
    seen = {}

    def do_GET(self):
        kind, _, name = self.path.strip("/").partition("/")
        status, body, headers = 200, GOOD.format(name).encode(), {"Content-Type": "text/html"}
        if kind in ("block", "zipped"):
            body = BLOCK
        if kind == "zipped":
            body, headers["Content-Encoding"] = gzip.compress(body), "gzip"
        elif kind == "second":  # the block page first, then the real one
            self.seen[name] = self.seen.get(name, 0) + 1
            body = BLOCK if self.seen[name] == 1 else body
        elif kind == "moved":
            status, body, headers["Location"] = 302, b"", "/good/" + name
        elif kind == "down":
            status, body = 503, b"<h1>503 Service Unavailable</h1>"
        elif kind == "robots.txt":
            body, headers["Content-Type"] = b"User-agent: *\nAllow: /", "text/plain"
        elif kind == "picture":
            body, headers["Content-Type"] = b"\x89PNG", "image/png"
        elif kind == "api":
            body, headers["Content-Type"] = b"{}", "application/json"
        self.send_response(status)
        for k, v in {**headers, "Content-Length": len(body)}.items():
            self.send_header(k, str(v))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.do_GET()

    def log_message(self, *_):
        pass


class Run(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        Site.seen.clear()
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.here = Path(self.dir.name)
        self.env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}

    def command(self, code, *options):
        (self.here / "scraper.py").write_text(READ + textwrap.dedent(code), encoding="utf-8")
        return [sys.executable, "-m", "falseok", "run", *options, sys.executable, "scraper.py", self.base]

    def falseok(self, code, *options):
        r = subprocess.run(self.command(code, *options), cwd=self.here, env=self.env, capture_output=True, text=True,
                           timeout=60)
        return r.returncode, r.stdout, r.stderr

    def test_reads_in_pieces(self):
        """read(0) says nothing about the end, read(amt=N) is how some scrapers read: same bytes, one good page."""
        code, out, err = self.falseok("""
            r = urllib.request.urlopen(sys.argv[1] + "/good/1")
            parts = [r.read(0), r.read(amt=10)]
            while parts[-1] or len(parts) == 1:
                parts.append(r.read(100))
            whole = urllib.request.urlopen(sys.argv[1] + "/good/1").read()
            print(b"".join(parts) == whole, len(whole) > 100)
            """, "-o", "run.json")
        self.assertEqual((code, out), (0, "True True\n"), err)
        report = json.loads((self.here / "run.json").read_text(encoding="utf-8"))
        self.assertEqual([r["verdict"] for r in report["results"]], ["ok", "ok"])

    def test_every_response_is_judged(self):
        code, out, err = self.falseok("""
            for path in ("good/1", "block/1", "zipped/1", "second/1", "second/1", "moved/2", "down/1", "robots.txt",
                         "picture/1"):
                get("/" + path)
            get("/api/1", data=b"q=1")
            get("/good/3", read=False)
            print("saved, 0 errors")
            """, "-o", "run.json")
        self.assertEqual((code, out), (0, "saved, 0 errors\n"), err)
        report = json.loads((self.here / "run.json").read_text(encoding="utf-8"))
        self.assertEqual([r["verdict"] for r in report["results"]],
                         ["ok", "challenge", "challenge", "challenge", "ok", "ok", report["results"][6]["verdict"], "ok", "ok"])
        self.assertEqual(report["results"][5]["url"], self.base + "/moved/2")
        self.assertEqual(report["results"][5]["final_url"], self.base + "/good/2")
        site = report["run"]["sites"]["127.0.0.1"]
        self.assertEqual((site["responses"], site["false"], site["errors"], site["first"]["response"]), (9, 3, 1, 2))
        self.assertEqual(report["run"]["unread"], 1)
        self.assertEqual(list(report["run"]), CONTRACT["run"])
        self.assertIn("9 responses from 1 site, 3 not the page although the status said OK", err)
        self.assertIn("2 addresses never gave the page:", err)  # not the one that came back good
        self.assertNotIn("/second/1", err)

    def test_rows_from_block_pages(self):
        code, _, err = self.falseok("""
            import re
            rows = []
            for path in ("good/1", "block/1", "good/2", "second/1", "second/1", "good/3", "good/4", "good/5", "good/6"):
                page = get("/" + path)
                real = "Lamp" in page
                rows.append({"link": sys.argv[1] + path.join(("/", "/#top")), "title": re.search("<title>(.*?)<", page)[1],
                             "price": 9 if real else None})
            rows.append({"link": None, "title": "Just a  moment...", "price": None})
            json.dump(rows, open("rows.json", "w"))
            """, "--data", "rows.json", "-o", "run.json")
        self.assertEqual(code, 0, err)
        rows = json.loads((self.here / "run.json").read_text(encoding="utf-8"))["rows"]
        self.assertEqual(list(rows[0]), CONTRACT["run_row"])
        # row 4 is the first try at an address that then gave the page: only its title tells
        self.assertEqual([(r["row"], r["by"], r["empty"]) for r in rows],
                         [(2, "address", ["price"]), (4, "title", ["price"]), (10, "title", ["link", "price"])])
        self.assertIn("rows.json: 3 of 10 rows came from a page that was not real", err)

    def test_a_folder_of_rows(self):
        code, _, err = self.falseok("""
            import os
            os.mkdir("rows")
            for n, path in enumerate(("good/1", "block/1")):
                get("/" + path)
                json.dump({"url": sys.argv[1] + "/" + path, "tags": ["a", "b"]}, open("rows/%d.json" % n, "w"))
            json.dump({"count": 2}, open("rows/__metadata__.json", "w"))
            """, "--data", "rows")
        self.assertEqual(code, 0, err)
        self.assertIn("rows: 1 of 2 rows came from a page that was not real", err)

    def test_exit_codes(self):
        self.assertEqual(self.falseok("get('/block/1'); sys.exit(7)")[0], 7)
        blocks = "[get('/block/%d' % n) for n in range(3)]"
        code, _, err = self.falseok(blocks, "--fail-rate", "0.5", "--fail-rate-min", "3")
        self.assertEqual(code, 3)
        self.assertIn("fail rate over 0.5 for 127.0.0.1: 3 of the last 3 pages not ok", err)
        self.assertEqual(self.falseok(blocks, "--allow", "challenge,empty_shell", "--fail-rate", "0.5", "--fail-rate-min", "3")[0], 0)
        (self.here / "old.json").write_text("[]")
        os.utime(self.here / "old.json", (1, 1))
        for name, said in (("old.json", "not written by this run"), ("none.json", "the command did not write it")):
            code, _, err = self.falseok("pass", "--data", name)
            self.assertEqual(code, 2)
            self.assertIn(said, err)
        for args, said in ((["no-such-command"], "cannot start no-such-command"), ([], "needs the command")):
            r = subprocess.run([sys.executable, "-m", "falseok", "run", *args], env=self.env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 2)
            self.assertIn(said, r.stderr)

    def test_the_scraper_never_pays(self):
        """The hook fails (its folder is gone), the machine has a sitecustomize of its own: the scraper sees neither."""
        (self.here / "own").mkdir()
        (self.here / "own/sitecustomize.py").write_text("import builtins; builtins.OWN = 1")
        self.env["PYTHONPATH"] += os.pathsep + str(self.here / "own")
        code, out, err = self.falseok("""
            import os, shutil
            shutil.rmtree(os.environ["FALSEOK_RUN_DIR"])
            os.mkdir(os.environ["FALSEOK_RUN_DIR"], 0o500)
            print(OWN, len(get("/good/1")) > 100, any("hooks" in p for p in sys.path))
            """)
        self.assertEqual((code, out), (0, "1 True False\n"), err)

    @unittest.skipIf(os.name == "nt", "signals")
    def test_a_stopped_run_still_reports(self):
        p = subprocess.Popen(self.command("get('/block/1'); print('ready', flush=True); import time; time.sleep(60)"),
                             cwd=self.here, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(p.stdout.readline(), "ready\n")
        time.sleep(0.3)
        p.send_signal(signal.SIGTERM)
        _, err = p.communicate(timeout=20)
        self.assertEqual(p.returncode, 128 + signal.SIGTERM)
        self.assertIn("1 not the page although the status said OK", err)

    @unittest.skipUnless(shutil.which("node"), "no node here")
    def test_a_node_scraper(self):
        (self.here / "scraper.js").write_text("""
            const http = require("http"), base = process.argv[2];
            const get = (p) => new Promise((ok) => http.get(base + p, (r) => { r.resume(); r.on("end", ok); }));
            (async () => { for (const p of ["/good/1", "/zipped/1", "/moved/2"]) { await get(p); await (await fetch(base + p)).text(); } })();
            """)
        r = subprocess.run([sys.executable, "-m", "falseok", "run", "-o", "run.json", "node", "scraper.js", self.base],
                           cwd=self.here, env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        results = json.loads((self.here / "run.json").read_text(encoding="utf-8"))["results"]
        self.assertEqual([(x["client"], x["verdict"]) for x in results], [
            ("http", "ok"), ("fetch", "ok"), ("http", "challenge"), ("fetch", "challenge"), ("fetch", "ok")])


class Packages(unittest.TestCase):
    def test_same_hooks_in_both(self):
        for name in ("sitecustomize.py", "node.cjs"):
            self.assertEqual((ROOT / "src/falseok/hooks" / name).read_bytes(), (ROOT / "js/lib/hooks" / name).read_bytes())


if __name__ == "__main__":
    unittest.main()

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

from falseok import check_page, check_pages, compare, load_rows

HERE = Path(__file__).parent
PAGES = HERE / "pages"
DATA = HERE / "data"


def verdict(name, **kw):
    return check_page((PAGES / name).read_text(encoding="utf-8"), **kw)


class PageTests(unittest.TestCase):
    # Rebuilt from block pages our scrapers really received with HTTP 200 (identifiers removed).
    expected = {
        "block_datadome.html": ("challenge", "DataDome"),
        "block_cloudflare_moment.html": ("challenge", "Cloudflare"),
        "block_security_check.html": ("challenge", None),
        "block_akamai_refresh.html": ("challenge", "Akamai"),
        "block_pardon.html": ("challenge", None),
        "block_captcha_form.html": ("captcha", None),
        "block_continue_shopping.html": ("soft_block", None),
        "block_access_denied.html": ("soft_block", None),
        "block_search_trouble.html": ("soft_block", None),
        "block_image_grid.html": ("captcha", None),
        "block_geo.html": ("soft_block", None),
        "block_search_trouble_ro.html": ("soft_block", None),
        "soft404_german.html": ("soft_404", None),
        "shell_redirect.html": ("empty_shell", None),
        "shell_js_app.html": ("empty_shell", None),
        "shell_empty.html": ("empty_shell", None),
        "shell_skeleton.html": ("empty_shell", None),  # menu and footer came, <main> holds only placeholder headings
    }

    def test_block_pages(self):
        for name, (want, vendor) in self.expected.items():
            with self.subTest(name):
                r = verdict(name)
                self.assertEqual(r.verdict, want, r.reason)
                self.assertEqual(r.vendor, vendor)

    def test_real_pages_stay_ok(self):
        # Each carries something that once caused a false alarm on a real page:
        # bot-vendor settings, a captcha script, the Cloudflare jsd script, "/sorry/index" in JS,
        # a cookie banner, a "Sign in" link, "not found" and "robot" in the footer.
        for name in ("ok_product.html", "ok_short_contact.html"):
            with self.subTest(name):
                r = verdict(name)
                self.assertTrue(r.ok, f"{r.verdict}: {r.reason}")

    def test_status(self):
        self.assertEqual(verdict("ok_product.html", status=429).verdict, "rate_limited")
        self.assertEqual(verdict("ok_product.html", status=500).verdict, "http_error")
        self.assertTrue(verdict("ok_product.html", status=200).ok)

    def test_login_wall(self):
        html = "<title>Welcome</title><form><input type=email><input type=password></form><p>Members only.</p>"
        self.assertEqual(check_page(html).verdict, "login_wall")
        # A password and its confirmation: a sign-up form the visitor asked for; its captcha box guards the form.
        signup = ("<title>Sign Up | Example</title><form><input type=email><input type=password><input type=password>"
                  "<label>Verify you're a human</label><div class='pt-2 cf-turnstile' data-sitekey='x'></div></form>"
                  "<p>" + "Free and editable, made by people like you. " * 8 + "</p>")
        self.assertTrue(check_page(signup).ok, check_page(signup).reason)
        # One password: a short login page; its captcha box guards the login form (0.8: login_wall, not captcha).
        self.assertEqual(check_page(signup.replace("<input type=password>", "", 1)).verdict, "login_wall")

    def test_empty_main(self):
        menu = "<nav>" + "".join(f'<a href="/c{n}">Category number {n}</a> ' for n in range(12)) + "</nav>"
        foot = "<footer>" + "About us. Careers. Press. Terms of use. Privacy policy. Cookie settings. " * 3 + "</footer>"
        js = "<script src='/app.js'></script>"
        page = lambda main, extra="", scripts=js: f"<html><body>{scripts}{menu}{main}{extra}{foot}</body></html>"
        empty = "<main><h2>Popular homes</h2><div><span></span></div><h2>Popular homes</h2></main>"
        r = check_page(page(empty))
        self.assertEqual((r.verdict, r.signals[0].id), ("empty_shell", "main-empty"), r.reason)
        # A <main> that never closes runs to the end of the page, as in a browser.
        self.assertEqual(check_page(f"<html><body>{js}{menu}{foot}<main><h2>Popular homes</h2>").verdict, "empty_shell")
        self.assertTrue(check_page(page("<main><h2>Popular homes</h2>")).ok)  # ... so here the footer is inside it
        self.assertEqual(check_page(page("<MAIN class='x'></MAIN>")).verdict, "empty_shell")
        stays_ok = {
            "text in main": page("<main>" + "A real paragraph about the thing this page is for. " * 4 + "</main>"),
            "links in main": page('<main><a href="/p/1"><img src="1.jpg" alt=""></a><a href="/p/2"><img src="2.jpg"></a></main>'),
            "no scripts": page(empty, scripts=""),
            "no main": page("<div><h2>Popular homes</h2></div>"),
            "long page": page(empty, extra="<div>" + "Plenty of words outside the main element. " * 80 + "</div>"),
            "second main has the text": page(empty + "<main>" + "The real content sits in a second main element. " * 4 + "</main>"),
            "main only inside a template": page("<template>" + empty + "</template><div>" + "Shown text. " * 20 + "</div>"),
            "content beside main": page(empty, extra="<div>" + "Grey and misty for days, little wind. " * 18 + "</div>"),
            "search box in main": page("<main><h1>Compare prices</h1><form><input type=text name=q></form></main>"),
        }
        for name, html in stays_ok.items():
            with self.subTest(name):
                r = check_page(html)
                self.assertTrue(r.ok, f"{r.verdict}: {r.reason}")
        still_empty = {
            "disabled search box": page("<main><form><input type=search disabled value='Rome'></form></main>"),
            "only a menu in main": page("<main><nav><a href='/a'>Polls</a> <a href='/b'>Results</a></nav><div></div></main>"),
            "header, menus and footer beside main": page(empty, extra="<header>" + "Subscribe now. " * 40 + "</header>"),
        }
        for name, html in still_empty.items():
            with self.subTest(name):
                self.assertEqual(check_page(html).verdict, "empty_shell", check_page(html).reason)
        # A small page whose text is mostly in <main> is judged by its size alone, as before.
        small = "<html><body><script></script><main>" + "x" * 140 + "</main><p>" + "y" * 60 + "</p></body></html>"
        self.assertTrue(check_page(small).ok)
        self.assertTrue(check_page(page(empty), min_text=0).ok)

    def test_round2_false_alarms(self):
        # A vendor's script on a page with real content is not a block; its block wording or a near-empty page is.
        text = "<p>" + "Opening hours, prices and the address of every office in the country. " * 25 + "</p>"
        script = "<script src='/_Incapsula_Resource?SWJIYLWA=abc'></script>"
        self.assertTrue(check_page(f"<title>Offices</title>{script}{text}").ok)
        self.assertEqual(check_page(f"<title>x</title>{script}<iframe src='/_Incapsula_Resource?x=1'></iframe>").verdict, "challenge")
        self.assertEqual(check_page("<p>Request unsuccessful. Incapsula incident ID: 123-456</p>" + text).verdict, "challenge")
        waf = "<script src='https://x.token.awswaf.com/x/challenge.js'></script>"
        self.assertTrue(check_page(waf + "<p>" + "A real article paragraph with its own words. " * 15 + "</p>").ok)
        self.assertEqual(check_page(waf + "<div id=challenge-container></div>").verdict, "challenge")
        # 150-300 characters under many scripts: an app shell only with a sign the content is missing.
        scripts = "<script></script>" * 25
        small = "<p>" + "Complete review text written by a reader. " * 5 + "</p>"
        self.assertTrue(check_page(scripts + small).ok)
        self.assertEqual(check_page(scripts + small + "<div id='root'></div>").verdict, "empty_shell")
        self.assertEqual(check_page(scripts + small + "<p>Loading...</p>").verdict, "empty_shell")
        self.assertEqual(check_page(scripts + small.replace("reader", "{{item.name}}")).verdict, "empty_shell")
        frame = "<nav>" + "".join(f"<a href='/s{n}'>Section {n}</a> " for n in range(20)) + "</nav><footer>About. Terms.</footer>"
        self.assertEqual(check_page(scripts + frame + "<p>Search</p>").verdict, "empty_shell")  # only the frame came
        self.assertTrue(check_page(scripts + "<nav><a href='/a'>Home</a> <a href='/b'>Help</a></nav>" + small).ok)
        self.assertEqual(check_page(scripts + "<p>Menu Help</p>").verdict, "empty_shell")  # under min_text: as before
        # A login box beside the page's own content is not a login wall; a page that is only the form still is.
        form = "<form><input type=text name=u><input type=password name=p><button>Log in</button></form>"
        home = "<p>" + "Today's races, results and the schedule for the week ahead. " * 20 + "</p>"
        self.assertTrue(check_page("<title>Home</title>" + form + home).ok)
        self.assertEqual(check_page("<title>Mail</title><p>Sign in to your mailbox.</p>" + form).verdict, "login_wall")
        self.assertEqual(check_page("<title>Mail</title><form>" + home + "<input type=password></form>").verdict, "login_wall")

    def test_headers(self):
        real = (PAGES / "ok_product.html").read_text(encoding="utf-8")
        marks = {  # rule id: (a blocked response's header, the verdict, the vendor, a value that must not count)
            "cf-mitigated-header": ("cf-mitigated", "challenge", "challenge", "Cloudflare", ""),
            "datadome-blocked-header": ("X-DD-B", "1", "challenge", "DataDome", ""),
            "datadome-server-header": ("Server", "DataDome", "challenge", "DataDome", "nginx"),
            "aws-waf-captcha-header": ("x-amzn-waf-action", "captcha", "captcha", "AWS WAF", "allow"),
            "aws-waf-challenge-header": ("x-amzn-waf-action", "challenge", "challenge", "AWS WAF", "allow"),
            "px-blocked-header": ("X-PX-Blocked", "1", "challenge", "PerimeterX", "0"),
        }
        for rule, (name, value, verdict_, vendor, harmless) in marks.items():
            with self.subTest(rule):
                r = check_page(real, status=200, headers={name: value})  # a long, real-looking page: the header decides
                self.assertEqual((r.verdict, r.vendor, r.signals[0].id), (verdict_, vendor, rule), r.reason)
                self.assertTrue(check_page(real, headers={name: harmless}).ok)
        ordinary = {"Server": "cloudflare", "CF-RAY": "8f2a1b2c3d4e5f6a-OTP", "Set-Cookie": "datadome=abc; Path=/",
                    "x-datadome-cid": "abc", "akamai-grn": "0.1.2.3", "x-amz-cf-id": "xyz", "Content-Type": "text/html"}
        self.assertTrue(check_page(real, headers=ordinary).ok)
        # Every shape an HTTP client hands over, and junk that must not crash.
        raw = "HTTP/1.1 301 Moved\r\nx-px-blocked: 1\r\n\r\nHTTP/2 200\r\nserver: nginx\r\ncf-mitigated: challenge\r\n\r\n"
        for shape in ({"CF-Mitigated": "challenge"}, [("cf-mitigated", "challenge")], [(b"CF-Mitigated", b"challenge")],
                      raw, raw.encode(), {"cf-mitigated": ["challenge"]}.items()):
            with self.subTest(shape=repr(shape)[:40]):
                r = check_page(real, headers=shape)
                self.assertEqual([s.id for s in r.signals], ["cf-mitigated-header"], r.reason)  # not the 301's header
        for junk in (None, {}, [], "", "no colon here", 5, [1, 2], [("a",)], {"cf-mitigated": None}, {None: "x"}, object()):
            with self.subTest(junk=repr(junk)[:30]):
                self.assertTrue(check_page(real, headers=junk).ok)
        from falseok import load_signatures
        import tempfile, os
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "s.json")
            Path(f).write_text(json.dumps([{"pattern": "deny", "category": "soft_block", "in": "header"}]))
            self.assertRaises(ValueError, load_signatures, f)
            Path(f).write_text(json.dumps([{"pattern": "deny", "category": "soft_block", "in": "header", "header": "X-Edge"}]))
            self.assertEqual(check_page(real, headers={"x-edge": "DENY"}, signatures=load_signatures(f)).verdict, "soft_block")

    def test_languages(self):
        # Wording taken from pages that really came back (site names removed). One line per phrase.
        not_found = """de Seite nicht gefunden|fr Page introuvable|fr Nous ne trouvons pas la page demandée|es Página no encontrada
            it Pagina non trovata|it La pagina richiesta non è stata trovata|pt Página não encontrada
            nl De pagina kan helaas niet worden gevonden|pl Strona nie została odnaleziona|pl Nie znaleźliśmy tej strony
            ro Pagina căutată nu există|sv Sidan kunde inte hittas|sv Sidan finns inte|no Siden finnes ikke|no Fant ikke siden
            no Vi kan ikke finne siden du er ute etter|da Siden kunne ikke findes|da Siden blev desværre ikke fundet
            fi Sivua ei löydy|fi Valitettavasti etsimääsi sivua ei löytynyt|cs Stránka nenalezena|sk Stránka sa nenašla
            hu A keresett oldal nem található|el Η σελίδα δεν βρέθηκε|el Η ΣΕΛΙΔΑ ΠΟΥ ΖΗΤΗΣΑΤΕ ΔΕ ΒΡΕΘΗΚΕ|tr Sayfa Bulunamadı
            ru Страница не найдена|uk Сторінка не знайдена|bg Страницата не беше намерена|hr Ups, tražena stranica nije pronađena
            sr Izgleda da se stranica koju tražite ne može pronaći|sl Stran ne obstaja|lv Lapa nav atrasta
            lt Atsiprašome, šio puslapio nepavyko rasti|ja ページが見つかりませんでした|ko 요청하신 페이지를 찾을 수 없습니다
            zh 页面没有找到|zh 您访问的页面找不到了|zh-tw 找不到網頁|th ไม่พบหน้านี้|ar الصفحة غير موجودة|ar الصفحة غير متاحة
            he העמוד שחיפשת לא נמצא|he אופס, הדף שחיפשת אינו קיים במערכת|fa صفحه یافت نشد|id Halaman tidak ditemukan
            ms Maaf, kami tidak menemukan halaman yang anda cari|vi Nội dung không tìm thấy hoặc không tồn tại
            en This page could not be found|de Wir können die gesuchte Seite nicht finden
            es ¡No podemos encontrar la página que estás buscando!|es La página que buscás no está disponible.
            pl Przepraszamy, strona nie została znaleziona|pl Strona nie znaleziona|hu A keresett oldal sajnos nem található.
            lt Šiame puslapyje nėra informacijos, kurios jūs ieškote|en Sorry, we can't find the page you requested."""
        menu = "<nav>" + "Home News Sport Culture Weather Contact " * 30 + "</nav>"  # 1,200 characters of site menu
        for line in not_found.replace("\n", "|").split("|"):
            lang, phrase = line.strip().split(" ", 1)
            for shape in ("<title>{} - Example</title>" + menu, menu + "<h1>{}</h1>", "<body><p>{}</p><a href='/'>Home</a>"):
                with self.subTest(lang=lang, phrase=phrase, shape=shape[:8]):
                    r = check_page(shape.format(phrase))
                    self.assertEqual(r.verdict, "soft_404", f"{r.reason} / {[s.id for s in r.signals]}")
        refused = """soft_block pt Se você estiver com problemas para acessar a Pesquisa, clique aqui
            soft_block nl Als je problemen hebt met de toegang tot Zoeken, kun je hier klikken
            soft_block pl Jeśli masz problemy z dostępem do wyszukiwarki, kliknij tutaj
            soft_block sv Om du har problem med att komma åt Sök kan du klicka här
            soft_block tr Arama'ya erişme konusunda sorun yaşıyorsanız lütfen burayı tıklayın
            soft_block ru Если у вас возникли проблемы с доступом к Поиску, нажмите здесь
            soft_block ja 検索にアクセスできない場合は、ここをクリックしてください
            soft_block ko 검색에 액세스하는 데 문제가 있으면 여기를 클릭하세요
            soft_block zh 如果您无法访问搜索，请点击此处
            soft_block ar في حال مواجهة مشاكل في الوصول إلى البحث، يُرجى النقر هنا
            soft_block cs Pokud máte potíže s přístupem k Vyhledávání, klikněte sem
            soft_block hu Ha problémája van a Keresőhöz való hozzáféréssel, akkor kattintson ide
            soft_block el Αν αντιμετωπίζετε προβλήματα με την πρόσβαση στην Αναζήτηση, κάντε κλικ εδώ
            soft_block da Hvis du har problemer med at tilgå Søgning, kan du klikke her
            soft_block no Hvis du har problemer med å bruke Søk, kan du klikke her
            soft_block fi Jos sinulla on ongelmia Haun käytössä, klikkaa tästä
            soft_block uk Якщо вам не вдається отримати доступ до Пошуку, натисніть тут
            soft_block id Jika Anda mengalami masalah saat mengakses Penelusuran, klik di sini
            soft_block vi Nếu bạn gặp vấn đề khi truy cập vào Tìm kiếm, vui lòng nhấp vào đây
            soft_block th หากพบปัญหาในการเข้าถึง Search โปรดคลิกที่นี่
            soft_block hi अगर आपको Search ऐक्सेस करने में समस्या आ रही है, तो यहां क्लिक करें
            soft_block pt Algo deu errado
            soft_block en Sorry! Something has gone wrong. Please reach out with reference ID 0.1a2b3c4d.1700000000.5e6f7a8b
            soft_block en IP address is blocked. Your access to Example has been temporarily blocked due to possible abuse
            soft_block fr Malheureusement notre site n'est actuellement pas disponible.
            soft_block ja ご使用のブラウザでJavaScriptが無効なため、一部の機能をご利用できません。
            captcha nl We moeten soms verifiëren dat onze bezoekers echte mensen zijn.
            soft_404 en Server Error in '/' Application. The resource cannot be found.
            soft_404 en The page you're trying to reach cannot be found. Please visit our Homepage.
            soft_404 en The requested content does not exist. HttpStatusCode: 404 ErrorCode: WebContentNotFound
            soft_404 ru Оо! Страница не найдена Похоже такой страницы больше нет, либо произошла какая-то ошибка
            captcha cs Opište kód z obrázku: submit ID pro komunikaci s podporou
            captcha sk Opíšte kód z obrázku: submit ID pre komunikáciu s podporou
            challenge es No podemos identificar tu navegador ¿Cómo lo solucionamos?
            challenge en To regain access, please make sure that cookies and JavaScript are enabled before reloading the page.
            soft_block en Example is not available to customers based in this region
            soft_block en Due to GDPR regulations, Example.com is not available to customers located in the European Union.
            consent_wall de Besuchen Sie Example.de wie gewohnt mit Werbung und Tracking, indem Sie der Nutzung aller Cookies zustimmen."""
        filler = "<p>" + "Kontakt Impressum Datenschutz AGB Hilfe. " * 6 + "</p>"  # enough text not to be an empty shell
        for line in refused.split("\n"):
            want, lang, phrase = line.strip().split(" ", 2)
            with self.subTest(lang=lang, phrase=phrase[:30]):
                r = check_page(f"<html><body>{filler}<p>{phrase}</p></body></html>")
                self.assertEqual(r.verdict, want, f"{r.reason} / {[s.id for s in r.signals]}")
        self.assertEqual(check_page("<title>验证中心</title><p>身份核实</p>" + filler).verdict, "captcha")
        self.assertEqual(check_page("<title>Example Media Privacy Gate</title><script></script>").verdict, "consent_wall")
        self.assertEqual(check_page("<title>Client Challenge</title><p>A required part of this site couldn't load.</p>").verdict, "challenge")
        self.assertEqual(check_page("<title>دخــــول | Example</title>" + filler).verdict, "login_wall")
        # Long pages (menus, footer, news) whose title or heading is nothing but the error.
        news = "<div>" + "Ein ganz normaler Absatz mit Inhalt. " * 200 + "</div>"  # 7,400 characters
        for head in ("<title>הודעת שגיאה | Example</title>", "<title>דף לא נמצא</title>",
                     "<title>Example</title><h1>HTTP 404</h1>", "<title>Example</title><h2>Opgevraagde pagina niet gevonden (Code 404)</h2>"):
            with self.subTest(head=head):
                more = news * 2 if "דף" in head else ""  # past the old limit of 20,000
                r = check_page(head + news + more)
                self.assertEqual(r.verdict, "soft_404", r.reason)
        self.assertTrue(check_page("<title>Peugeot 404 - Example</title>" + news).ok)
        # The same words inside a long real page are not a verdict.
        long = "<title>Example</title><main>" + "<p>" + "Ein ganz normaler Absatz mit Inhalt. " * 300 + "</p>"
        for phrase in ("Seite nicht gefunden", "ページが見つかりません", "проблемы с доступом", "Something has gone wrong"):
            self.assertTrue(check_page(long + f"<p>{phrase}</p></main>").ok, phrase)

    def test_charset_from_headers(self):
        ru = "Если у вас возникли проблемы с доступом к Поиску, нажмите здесь или отправьте отзыв."
        page = lambda text: f"<html><head><title>Search</title></head><body><p>{text}</p><p>{'. ' * 60}</p></body></html>"  # noqa: E731
        cases = [(ru, "windows-1251", "cp1251"), ("検索にアクセスできない場合は、ここをクリックしてください。" * 3, "Shift_JIS", "cp932"),
                 ("검색에 액세스하는 데 문제가 있으면 여기를 클릭하세요. " * 3, "EUC-KR", "cp949"), ("如果您无法访问搜索，请点击此处。" * 4, "GB2312", "gbk"),
                 ("หากพบปัญหาในการเข้าถึง Search โปรดคลิกที่นี่ " * 3, "windows-874", "cp874")]
        for text, declared, codec in cases:
            with self.subTest(declared):
                raw = page(text).encode(codec)
                r = check_page(raw, headers={"Content-Type": f"text/html; charset={declared}"})
                self.assertEqual((r.verdict, r.signals[0].id), ("soft_block", "trouble-accessing"), r.reason)
                self.assertNotEqual(check_page(raw).signals[:1] and check_page(raw).signals[0].id, "trouble-accessing")
        from falseok import decode_html
        utf8 = page("Zażółć gęślą jaźń — “quoted”").encode("utf-8")
        self.assertIn("gęślą", decode_html(utf8, "text/html; charset=ISO-8859-1"))  # valid UTF-8 wins over a stale header
        self.assertIn("“quoted”", decode_html(page("“quoted”").encode("cp1252"), "iso-8859-1"))  # read as Windows-1252
        self.assertIn("gęślą", decode_html(b'<meta charset="iso-8859-2">' + "gęślą".encode("iso-8859-2")))
        for junk in ("x-unknown-charset", "text/html", "", None, 5, "charset=", "text/html; charset=\"utf-8\""):
            self.assertIn("gęślą", decode_html(utf8, junk))

    def test_broken_html_does_not_crash(self):
        self.assertEqual(check_page("<html><body><div <<< >>> &&&").verdict, "empty_shell")


class DataTests(unittest.TestCase):
    def setUp(self):
        self.old = load_rows(str(DATA / "jobs_yesterday.json"))
        self.new = load_rows(str(DATA / "jobs_today.jsonl"))

    def test_loaders(self):
        self.assertEqual(len(self.old), 200)
        self.assertEqual(len(self.new), 131)
        self.assertEqual(len(load_rows(str(DATA / "jobs_good.csv"))), 195)

    def test_broken_day(self):
        r = compare(self.new, self.old)
        kinds = {i.kind for i in r.issues}
        self.assertFalse(r.ok)
        self.assertEqual(kinds, {"rows_dropped", "field_emptied", "duplicates", "block_text"})
        emptied = [i for i in r.issues if i.kind == "field_emptied"]
        self.assertEqual([i.field for i in emptied], ["salary"])

    def test_good_day(self):
        # CSV gives strings, JSON gives numbers and booleans: still the same kind of data.
        good = load_rows(str(DATA / "jobs_good.csv"))
        r = compare(good, self.old)
        self.assertTrue(r.ok, r.issues)

    def test_field_gone_and_constant(self):
        old = [{"a": i, "price": i * 2} for i in range(20)]
        new = [{"a": 0} for _ in range(20)]
        kinds = {(i.kind, i.field) for i in compare(new, old).issues}
        self.assertIn(("field_missing", "price"), kinds)
        self.assertIn(("field_constant", "a"), kinds)

    def test_empty_dataset(self):
        self.assertEqual(compare([], self.old).issues[0].kind, "rows_dropped")


class DocsTests(unittest.TestCase):
    def test_signature_docs_up_to_date(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("mk", HERE.parent / "scripts" / "make_signature_docs.py")
        mk = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mk)
        on_disk = (HERE.parent / "docs" / "signatures.md").read_text("utf-8")
        self.assertEqual(on_disk, mk.render(), "run: python scripts/make_signature_docs.py")

    def test_every_rule_documented_fields(self):
        from falseok import load_signatures

        for s in load_signatures():
            with self.subTest(s["id"]):
                self.assertTrue(s["id"] and s["category"] and s["pattern"])


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-m", "falseok", *args], capture_output=True, text=True, encoding="utf-8")

    def test_page_exit_codes(self):
        self.assertEqual(self.run_cli("page", str(PAGES / "ok_product.html")).returncode, 0)
        bad = self.run_cli("page", str(PAGES / "block_datadome.html"), "--json")
        self.assertEqual(bad.returncode, 1)
        self.assertEqual(json.loads(bad.stdout)["results"][0]["verdict"], "challenge")

    def test_page_headers_file(self):
        import tempfile, os
        with tempfile.TemporaryDirectory() as d:
            raw, as_json, bad = (os.path.join(d, n) for n in ("h.txt", "h.json", "bad.json"))
            Path(raw).write_text("HTTP/2 403\r\nserver: cloudflare\r\ncf-mitigated: challenge\r\n\r\n")
            Path(as_json).write_text(json.dumps({"X-DD-B": "1"}))
            Path(bad).write_text("{not json")
            page = str(PAGES / "ok_product.html")
            out = self.run_cli("page", page, "--headers", raw)
            self.assertEqual((out.returncode, out.stdout.split(":")[0]), (1, "challenge [Cloudflare]"), out.stdout)
            self.assertEqual(self.run_cli("page", page, "--headers", as_json).returncode, 1)
            self.assertEqual(self.run_cli("page", page, "--headers", bad).returncode, 2)
            self.assertEqual(self.run_cli("page", page, "--headers", os.path.join(d, "missing")).returncode, 2)

    def test_page_addresses(self):
        page = str(PAGES / "ok_product.html")
        out = self.run_cli("page", page, page, "--url", "https://x.ro/item/123", "--final-url", "/login?next=1")
        self.assertEqual(out.returncode, 1)
        self.assertEqual([line.split(": ")[1] for line in out.stdout.splitlines()], ["login_wall"] * 2)
        self.assertEqual(self.run_cli("page", page, "--url", "https://x.ro/item/123").returncode, 0)

    def test_data_exit_codes(self):
        out = self.run_cli("data", str(DATA / "jobs_today.jsonl"), "--vs", str(DATA / "jobs_yesterday.json"))
        self.assertEqual(out.returncode, 1)
        self.assertIn("salary", out.stdout)
        self.assertEqual(self.run_cli("data", "missing.json").returncode, 2)


class DocumentTests(unittest.TestCase):
    # A PDF or an office file is the file that was asked for, by its magic bytes only.
    def test_pdf_is_ok(self):
        self.assertEqual(check_page(b"%PDF-1.7\r\n%\xcc\xcc\n" + b"\x00\x01\x02" * 100).verdict, "ok")

    def test_office_file_is_ok(self):
        data = b"PK\x03\x04\x14\x00\x06\x00" + b"\x00" * 22 + b"[Content_Types].xml" + b"\x00\x9c" * 100
        self.assertEqual(check_page(data).verdict, "ok")

    def test_plain_zip_stays_not_html(self):
        self.assertEqual(check_page(b"PK\x03\x04" + b"\x00\x01" * 200).verdict, "not_html")

    def test_pdf_on_error_status_is_not_ok(self):
        self.assertNotEqual(check_page(b"%PDF-1.7\n" + b"\x00\x01" * 100, status=500).verdict, "ok")


class VendorIdTests(unittest.TestCase):
    # Reference ids printed by vendor block pages.
    def test_akamai_reference_with_colon(self):
        page = "<html><body><h2>Access Denied</h2><div>Reference: 0.8e3bd417.1796413622.8cb1da7</div></body></html>"
        self.assertEqual(check_page(page).verdict, "challenge")

    def test_f5_support_id(self):
        page = ("<html><body>The requested URL was rejected. Please consult with your administrator.<br>"
                "Your support ID is: 13359978559312119488.</body></html>")
        self.assertEqual(check_page(page).verdict, "challenge")

    def test_short_support_number_is_not_f5(self):
        page = "<html><body><p>%s</p><p>Your support ID is: 1234.</p></body></html>" % ("Help desk notes. " * 20)
        self.assertEqual(check_page(page).verdict, "ok")


class UnframedTests(unittest.TestCase):
    # Header, menus and footer cut out the way a browser nests them.
    def test_unclosed_tag_does_not_stop_the_rest(self):
        from falseok.page import _unframed, _visible
        out = _visible(_unframed("<nav>never closed <p>body</p><footer>foot</footer>"))
        self.assertIn("body", out)
        self.assertNotIn("foot", out)

    def test_nested_menu_is_cut_whole(self):
        from falseok.page import _unframed, _visible
        out = _visible(_unframed("<nav>a <nav>crumb</nav> rest of menu</nav><p>body</p>"))
        self.assertEqual(out, "body")

    def test_article_header_and_footer_are_content(self):
        from falseok.page import _unframed, _visible
        html = "<header>site</header><article><header><h1>Story</h1></header><footer>by Ana</footer></article>"
        out = _visible(_unframed(html))
        self.assertIn("Story", out)
        self.assertIn("by Ana", out)
        self.assertNotIn("site", out)


class HeadingIconTests(unittest.TestCase):
    # A long inline icon inside a heading no longer hides the heading.
    def test_heading_with_long_svg(self):
        from falseok.page import _Page
        svg = "<svg viewBox='0 0 9 9'><path d='%s'/></svg>" % ("M1 1L2 2 " * 120)
        page = _Page("<html><body><h1 class='x' data-a='1>2'>%sPage not found</h1></body></html>" % svg)
        self.assertEqual(page.headings, ["Page not found"])


class DataBodyTests(unittest.TestCase):
    # Short JSON, XML or plain-text answers are data, and deflate is undone.
    def test_short_json_is_ok(self):
        self.assertEqual(check_page('{"id": 1, "name": "x"}').verdict, "ok")

    def test_short_xml_is_ok(self):
        page = '<?xml version="1.0"?><rss><channel><title>t</title></channel></rss>'
        self.assertEqual(check_page(page, headers={"Content-Type": "application/rss+xml"}).verdict, "ok")

    def test_short_plain_text_stays_empty(self):
        self.assertEqual(check_page(b"OK", headers={"Content-Type": "text/plain"}).verdict, "empty_shell")

    def test_json_error_with_error_status_stays_flagged(self):
        page = '{"message":"This service is not available from your current location."}'
        self.assertEqual(check_page(page, status=403).verdict, "http_error")

    def test_short_html_stays_empty(self):
        self.assertEqual(check_page("<html><body><p>hi</p></body></html>").verdict, "empty_shell")

    def test_deflate_is_undone(self):
        import zlib
        page = b"<html><body><h1>Access Denied</h1></body></html>"
        self.assertNotEqual(check_page(zlib.compress(page)).verdict, "not_html")
        raw = zlib.compressobj(wbits=-15)
        body = raw.compress(page) + raw.flush()
        self.assertNotEqual(check_page(body, headers={"Content-Encoding": "deflate"}).verdict, "not_html")


class PageFormTests(unittest.TestCase):
    # A <form> wrapped around the whole page is the page, not a login box beside it.
    def test_page_wrapper_form_is_not_a_login_wall(self):
        page = ("<html><body><form method='post'><header>Bank</header><main><input type='password' name='p'>"
                "<p>%s</p></main><footer>foot</footer></form></body></html>" % ("Notice about the service. " * 40))
        self.assertEqual(check_page(page).verdict, "ok")

    def test_login_box_alone_is_still_a_wall(self):
        page = ("<html><body><p>Sign in</p><form method='post'><input name='u'><input type='password' name='p'>"
                "<button>Go</button></form><p>%s</p></body></html>" % ("Help text. " * 15))
        self.assertEqual(check_page(page).verdict, "login_wall")


class SoftServerErrorTests(unittest.TestCase):
    # A server error page sent with status 200.
    def test_error_500_on_short_page(self):
        page = "<html><body><h1>There was an error</h1><p>%s</p><p>Error 500</p></body></html>" % ("Try again later. " * 15)
        self.assertEqual(check_page(page, status=200).verdict, "soft_block")

    def test_long_page_mentioning_error_500_is_ok(self):
        page = "<html><body><p>%s Error 500 means the server failed.</p></body></html>" % ("A long guide. " * 120)
        self.assertEqual(check_page(page).verdict, "ok")


class LoadingNoteTests(unittest.TestCase):
    # A short page under many scripts that still says it is loading.
    def test_loading_note_under_scripts(self):
        page = ("<html><body>%s<p>%s</p><div>Loading...</div></body></html>"
                % ("<script>var a=1</script>" * 12, "Menu item one two three. " * 15))
        self.assertEqual(check_page(page).verdict, "empty_shell")

    def test_loading_word_in_prose_is_ok(self):
        page = ("<html><body>%s<p>%s The loading dock opens at nine.</p></body></html>"
                % ("<script>var a=1</script>" * 12, "Menu item one two three. " * 15))
        self.assertEqual(check_page(page).verdict, "ok")

    def test_loading_note_with_few_scripts_is_ok(self):
        page = "<html><body><script></script><p>%s</p><div>Loading...</div></body></html>" % ("Words here. " * 30)
        self.assertEqual(check_page(page).verdict, "ok")


class AdblockWallTests(unittest.TestCase):
    # The German wall asking to switch blockers off, in the words of a real saved page.
    def test_german_adblock_wall(self):
        page = ("<html><body><p>Willkommen. Bitte deaktivieren Sie sämtliche Hard- und Software-Komponenten, die in der "
                "Lage sind Teile unserer Website zu blockieren. Z.B. Browser-AddOns wie Adblocker.</p></body></html>")
        self.assertEqual(check_page(page).verdict, "soft_block")


class FrameOnlyTests(unittest.TestCase):
    # Header, menus and footer of a shop with nothing between them, and no <main>: the products never rendered.
    head = ("<header><a href='/'>Estro</a> <button>Menu</button> " + " ".join(
        f"<a href='/c{n}'>Collection {n}</a>" for n in range(12)) + "</header>")
    foot = "<footer>" + " ".join(f"<a href='/i{n}'>Delivery and payment {n}</a>" for n in range(8)) + "</footer>"
    js = "<script src='/app.js'></script>" * 6

    def page(self, middle="<div id='content'></div>", head=None, js=None):
        return f"<html><body>{self.js if js is None else js}{head or self.head}{middle}{self.foot}</body></html>"

    def test_frame_with_nothing_between(self):
        r = check_page(self.page())
        self.assertEqual((r.verdict, r.signals[0].id), ("empty_shell", "frame-only"), r.reason)

    def test_content_between_is_ok(self):
        self.assertTrue(check_page(self.page("<div><p>" + "A real paragraph about our new boots. " * 3 + "</p></div>")).ok)

    def test_few_scripts_is_ok(self):
        self.assertTrue(check_page(self.page(js="<script src='/a.js'></script>")).ok)

    def test_page_told_in_its_header_is_ok(self):
        # A small company site that keeps its whole pitch inside <header> (prose, not menu labels).
        head = ("<header><a href='/'>News</a> <a href='/ads'>Ad products</a><h1>Innovate with us!</h1><p>Product and ads "
                "solutions around the clock. The company's portfolio comprises versatile content and opportunity for users "
                "to be mobile in every single moment of their everyday lives, on every screen they own.</p></header>")
        self.assertTrue(check_page(self.page(head=head)).ok)


class NewWordingTests(unittest.TestCase):
    # Each positive is the wording of a saved page; each negative a real-looking page that must stay ok.
    def test_block_pages(self):
        cases = {
            "challenge": ["<html><body><div id='anubis_challenge'></div><p>Dein Browser wird geprüft!</p>"
                          "<script id=\"anubis_challenge\" type=\"application/json\">{}</script></body></html>",
                          "<p>Security Check Your browser is being verified Consulting the crowd... Powered by CrowdSec</p>",
                          "<p>We are sorry an error has occurred, please try again later. "
                          "[Error 1007 ID: 18.4d173317.1796416051.8cbabeda]</p>",
                          "<p>ページを表示できません。 "
                          "【サポートID】 12776281395191157435</p>"],
            "soft_404": ["<p>Welcome to nginx! If you see this page, the nginx web server is successfully installed and "
                         "working. Further configuration is required.</p>",
                         "<p>Actuellement, ce nom de domaine ne redirige pas vers un site internet.</p>",
                         "<p>The page you're looking for has been removed. Go to the homepage.</p>",
                         "<title>很抱歉，找不到此頁面 - Bank</title><p>x</p>"],
            "soft_block": ["<p>Ваш браузер устарел "
                           "Из-за этого сайт может "
                           "работать медленно.</p>",
                           "<p>Your IP address indicates that you're attempting to access our services from a restricted "
                           "jurisdiction.</p>",
                           "<p>目前因網站系統維護，作業時間較預期長</p>",
                           "<p>Il semble que votre requête ait été identifiée comme provenant d'un robot.</p>"],
            "consent_wall": ["<p>Access by anyone under the age of 18 is strictly prohibited.</p>",
                             "<p>¿Sabes para qué utilizamos las cookies? Recopilamos datos sobre tu navegación.</p>"],
        }
        for verdict, pages in cases.items():
            for html in pages:
                with self.subTest(html[:50]):
                    self.assertEqual(check_page(html).verdict, verdict, check_page(html).reason)

    def test_real_pages_stay_ok(self):
        prose = "<p>" + "A long article about servers, bots and the people who run them. " * 60 + "</p>"
        pages = {
            "anubis named in an article": "<p>Anubis is a proof of work check that many sites now run.</p>" + prose,
            "error id in a long page": prose + "<p>Error code: #18.843bd417.1796416629.2fcb93c2</p>",
            "nginx guide": prose + "<p>the nginx web server is successfully installed and working</p>",
            "age notice on a shop": prose + "<p>Access by anyone under the age of 18 is strictly prohibited.</p>",
            "tooltips script": "<script src='/js/chunk.tooltips.js?ver=3'></script><p>" + "Game studio news. " * 30 + "</p>",
            "sign-in drawer in a long menu": "<p>Log in to continue</p><p>" + "Services and information. " * 70 + "</p>",
        }
        for name, html in pages.items():
            with self.subTest(name):
                r = check_page(html)
                self.assertTrue(r.ok, f"{r.verdict}: {r.reason}")

    def test_kasada_script_still_found(self):
        self.assertEqual(check_page("<script src='/149e/2d20/ips.js?x=1'></script>").verdict, "challenge")

    def test_sign_in_to_continue_on_short_page(self):
        self.assertEqual(check_page("<p>Please log in to continue.</p>").verdict, "login_wall")


class FallbackTextTests(unittest.TestCase):
    # Browsers never show the fallback inside <iframe>, <noembed> or <noframes>: a frameset page holds no content.
    def test_frameset_fallback_is_not_text(self):
        page = ("<html><head><title>Files</title></head><frameset><frame src='/main/index.php'><noframes><p>" +
                "This site uses frames, please use a browser that shows them. " * 5 + "</p></noframes></frameset></html>")
        self.assertEqual(check_page(page).verdict, "empty_shell")

    def test_iframe_beside_real_text_is_ok(self):
        page = "<p>" + "Real words on the page itself. " * 10 + "</p><iframe src='/map'>Your browser has no frames.</iframe>"
        r = check_page(page)
        self.assertTrue(r.ok, r.reason)
        self.assertEqual(r.text_length, check_page(page.replace("Your browser has no frames.", "")).text_length)


class MoreLoadingNoteTests(unittest.TestCase):
    # The loading note in Portuguese, and on a slightly longer page under a pile of scripts.
    def test_portuguese_loading_note(self):
        page = ("<html><body>%s<p>%s</p><div>Carregando...</div></body></html>"
                % ("<script>var a=1</script>" * 24, "Navegação Buscar no site Acessibilidade. " * 15))
        self.assertEqual(check_page(page).verdict, "empty_shell")

    def test_longer_page_with_few_scripts_is_ok(self):
        page = ("<html><body>%s<p>%s</p><div>Loading...</div></body></html>"
                % ("<script>var a=1</script>" * 12, "Menu item one two three. " * 28))
        self.assertTrue(check_page(page).ok)


class RoundTwoTests(unittest.TestCase):
    # Round 2 of the accuracy work: each positive is the shape or wording of a saved page, each negative a real one.
    js = "<script src='/a.js'></script>" * 12
    head = "<header>" + " ".join(f"<a href='/s{n}'>Section number {n}</a>" for n in range(14)) + "</header>"
    foot = "<footer>" + " ".join(f"<a href='/f{n}'>Footer link {n}</a>" for n in range(10)) + "</footer>"

    def test_search_with_no_results_is_ok(self):
        for said in ("Sorry, but nothing matched your search terms.", 'Kein Suchergebnis für "laptop"'):
            with self.subTest(said):
                r = check_page(f"<html><body>{self.js}{self.head}<main><p>{said}</p></main>{self.foot}</body></html>")
                self.assertTrue(r.ok, r.reason)

    def test_empty_main_still_caught(self):
        r = check_page(f"<html><body>{self.js}{self.head}<main><p>Results</p></main>{self.foot}</body></html>")
        self.assertEqual(r.verdict, "empty_shell", r.reason)

    def test_skeleton_joiners_are_not_text(self):
        page = "<html><body>%s<p>TW Home Shop</p>%s</body></html>" % (self.js, "<span>&zwnj;</span> " * 80)
        self.assertEqual(check_page(page).text_length, len("TW Home Shop"))

    def test_joiner_inside_a_word_stays(self):
        r = check_page("<p>" + "صفحه‌ای " * 40 + "</p>")
        self.assertEqual(r.text_length, len(" ".join(["صفحه‌ای"] * 40)))

    def test_skip_link_is_part_of_the_frame(self):
        page = (f"<html><body>{self.js}<a href='#main'>Ir para o conteúdo principal da página</a>{self.head}"
                f"<div id='main'></div>{self.foot}</body></html>")
        r = check_page(page)
        self.assertEqual(r.signals[0].id if r.signals else None, "frame-only", r.reason)

    def test_jump_link_beside_content_is_ok(self):
        page = (f"<html><body>{self.js}<a href='#top'>Back to top</a>{self.head}<div><p>"
                + "Opening hours and prices of the pool. " * 5 + f"</p></div>{self.foot}</body></html>")
        self.assertTrue(check_page(page).ok)

    def test_bundled_app_loading_note(self):
        page = ("<html><body><script type='module' src='/assets/index.js'></script><div id='root'><p>VQuiz quizzes that "
                "qualify visitors and bring leads.</p><p>Carregando a experiência...</p></div><footer>" +
                "Company address, phone and privacy policy. " * 6 + "</footer></body></html>")
        self.assertEqual(check_page(page).verdict, "empty_shell", check_page(page).reason)

    def test_loading_note_without_mount_point_is_ok(self):
        page = ("<html><body><script src='/a.js'></script><p>Carregando a experiência...</p><p>" +
                "Company address, phone and privacy policy. " * 6 + "</p></body></html>")
        self.assertTrue(check_page(page).ok)

    def test_dot_placeholder_rows(self):
        page = "<html><body>%s<p>%s</p>%s</body></html>" % (
            "<script src='/a.js'></script>" * 6, "City guide menu and footer. " * 20, ("<div>" + "." * 77 + "</div>") * 9)
        r = check_page(page)
        self.assertEqual((r.verdict, r.signals[0].id), ("empty_shell", "not-rendered"), r.reason)

    def test_dot_leaders_in_a_table_of_contents_are_ok(self):
        page = "<html><body>%s<p>%s</p>%s</body></html>" % (
            "<script src='/a.js'></script>" * 6, "Annual report contents. " * 20,
            "".join(f"<div>Chapter {n} {'.' * 40} {n * 7}</div>" for n in range(9)))
        self.assertTrue(check_page(page).ok)

    def test_imperva_script_on_a_short_real_page_is_ok(self):
        page = ("<html><body><script src='/_Incapsula_Resource?SWJIYLWA=719d34d31c8e3a6e6fffd425f7e032f3'></script>"
                "<p>Search results: \"laptop\" found 0 items. Showing results for the keyword you typed in. All "
                "Products Sale Campaigns Store services. Copyright (C) "
                "Example Japan Co., Ltd. All rights reserved.</p></body></html>")
        self.assertTrue(check_page(page).ok, check_page(page).reason)

    def test_imperva_check_page(self):
        page = ("<html><head><meta name='robots' content='noindex'></head><body><iframe src='/_Incapsula_Resource?"
                "SWUDNSAI=31&xinfo=1-2-3&incident_id=0-1&edet=12'>Request unsuccessful.</iframe></body></html>")
        r = check_page(page)
        self.assertIn("imperva-challenge-resource", [s.id for s in r.signals])

    def test_cookie_notice_alone_in_portuguese(self):
        page = ("<p>Este serviço usa cookies para melhorar a sua experiência de utilização. Ao prosseguir, concorda "
                "com a nossa Política de cookies. Saiba mais Compreendi</p>")
        self.assertEqual(check_page(page).verdict, "consent_wall")

    def test_cookie_notice_on_a_long_page_is_ok(self):
        page = "<p>Wir verwenden Cookies.</p><p>" + "Ein langer Artikel über Fahrräder und Wege. " * 20 + "</p>"
        self.assertTrue(check_page(page).ok)

    def test_persian_not_found(self):
        page = ("<p>نتايج جستجو laptop صفحه مورد نظر یافت نشد 404 متاسفانه صفحه ای که بدنبال آن بودید پیدا نشد ، "
                "شاید پیوند آن تغییر کرده باشد</p>")
        self.assertEqual(check_page(page).verdict, "soft_404")

    def test_persian_no_results_is_ok(self):
        page = "<p>" + "نتیجه‌ای برای جستجوی شما یافت نشد. لطفا دوباره امتحان کنید. " * 4 + "</p>"
        self.assertTrue(check_page(page).ok)

    def test_jboss_welcome_page(self):
        page = ("<p>Welcome to JBoss EAP 7 Your Red Hat JBoss Enterprise Application Platform is running. "
                "Administration Console | Documentation</p>")
        self.assertEqual(check_page(page).verdict, "soft_404")


class RoundThreeTests(unittest.TestCase):
    # Round 3 of the accuracy work: wording of saved pages, each with a real page the rule must leave alone.
    js = RoundTwoTests.js
    head = RoundTwoTests.head
    foot = RoundTwoTests.foot
    long = "<p>" + "Opening hours, prices and the history of the old town museum. " * 60 + "</p>"

    def test_country_block(self):
        for said in ("ACCESS DENIED Sorry, this service is not intended for use in your country.",
                     "Συγγνώμη, η υπηρεσία δεν είναι διαθέσιμη στη χώρα σας."):
            with self.subTest(said):
                self.assertEqual(check_page(f"<p>{said}</p>").verdict, "soft_block")
        self.assertTrue(check_page("<p>Free delivery is available in your country.</p>" + self.long).ok)

    def test_maintenance_notice(self):
        page = ("<h1>Important Notice</h1><p>Due to an emergency situation, the portal is currently under maintenance. "
                "Our teams are working to restore the services at the earliest.</p>")
        self.assertEqual(check_page(page).signals[0].id, "under-maintenance")
        page = "<p>10月22日以降、当社各サイトの安全を守る予防的な措置として緊急メンテナンスを行うため、関連サイトを順次停止しております。</p>"
        self.assertEqual(check_page(page).verdict, "soft_block")
        page = "<p>News: the old bridge is currently under maintenance until spring.</p>" + self.long
        self.assertTrue(check_page(page).ok)

    def test_old_browser_in_german(self):
        page = ("<p>Dein Browser wird nicht mehr unterstützt. Nutze einen aktuellen Browser, um alle Inhalte in vollem "
                "Umfang nutzen zu können. Zurück zur Startseite</p>")
        self.assertEqual(check_page(page).verdict, "soft_block")
        self.assertTrue(check_page("<p>Welcher Browser wird unterstützt? Alle aktuellen.</p>" + self.long).ok)

    def test_domain_for_sale_in_persian(self):
        page = "<p>MyDomain این دامنه ممکن است برای فروش باشد mydomain.ir پیشنهاد خود را ثبت کنید</p>"
        self.assertEqual(check_page(page).verdict, "soft_404")
        self.assertTrue(check_page("<p>" + "راهنمای خرید دامنه و میزبانی وب برای فروشگاه شما. " * 20 + "</p>").ok)

    def test_turkish_member_login_redirect(self):
        page = (PAGES / "ok_product.html").read_text(encoding="utf-8")
        r = check_page(page, url="https://x.tr/urun/123", final_url="/uyegirisi")
        self.assertEqual(r.verdict, "login_wall")
        self.assertTrue(check_page(page, url="https://x.tr/urun/1", final_url="/uyegirisi-kampanya").ok)

    def test_french_search_with_no_results_is_ok(self):
        page = (f"<html><body>{self.js}{self.head}<main><h1>Résultats de recherche pour : laptop</h1>"
                f"<p>Affichage de 0 résultats pour votre recherche</p></main>{self.foot}</body></html>")
        self.assertTrue(check_page(page).ok, check_page(page).reason)


class RoundFiveTests(unittest.TestCase):
    # Round 5: interstitials and closed sites the earlier rounds let through, each with a real page left alone.
    long = RoundThreeTests.long

    def test_browser_check_interstitial(self):
        for said in ("Checking your browser before accessing the website... Please complete the security check.",
                     "Protecție DDoS Veți fi redirecționat(ă) în 5 secunde... Verificăm browserul dvs. înainte de a accesa",
                     "Sicherheitscheck Einen kleinen Moment ... Dein Browser löst gerade eine kurze automatische Aufgabe"):
            with self.subTest(said):
                r = check_page(f"<p>{said}</p>")
                self.assertEqual(r.verdict, "challenge")
                self.assertNotEqual(r.confidence, "high")
        self.assertTrue(check_page("<p>Checking your browser before accessing a site is common.</p>" + self.long).ok)

    def test_captcha_title(self):
        r = check_page("<title>Captcha Magalu</title><p>Complete o CAPTCHA para confirmar.</p>")
        self.assertEqual(r.verdict, "captcha")
        self.assertTrue(check_page("<title>What a captcha is</title>" + self.long).ok)

    def test_hosting_placeholder(self):
        for page in ("<title>Default page</title><p>You Are All Set to Go! All you have to do now is upload your "
                     "website files and start your journey.</p>",
                     "<title>Apache Tomcat/7.0.82</title><p>If you're seeing this, you've successfully installed "
                     "Tomcat. Congratulations!</p>"):
            with self.subTest(page[:40]):
                self.assertEqual(check_page(page).verdict, "soft_404")
        self.assertTrue(check_page("<p>Once you've successfully installed Tomcat, deploy the app.</p>" + self.long).ok)

    def test_closed_site_title(self):
        for title in ("Site is Under Construction", "서비스 점검", "ただいまメンテナンス中です。 | teket"):
            with self.subTest(title):
                r = check_page(f"<title>{title}</title><p>" + "This site is not available right now. " * 6 + "</p>")
                self.assertEqual(r.verdict, "soft_block")
                self.assertNotEqual(r.confidence, "high")
        self.assertTrue(check_page("<title>서비스 점검 안내 모음</title>" + self.long).ok)


class RoundFourTests(unittest.TestCase):
    # Round 4 of the accuracy work: wording of saved pages, each with a real page the rule must leave alone.
    js = "<script src='/app.js'></script>"
    long = RoundThreeTests.long

    def verdict(self, text, title=""):
        return check_page(f"<html><head><title>{title}</title></head><body><p>{text}</p></body></html>").verdict

    def test_bot_checks(self):
        self.assertEqual(self.verdict("You are about to enter the page www.example.de. For security reasons please "
                                      "complete the captcha to access the page. secured & protected by Link11",
                                      "Link11 - CAPTCHA"), "captcha")
        self.assertEqual(self.verdict("BUNKERWEB · SECURITY CHECK PROOF-OF-WORK COMPUTING PROOF OF WORK Your browser is "
                                      "solving a small puzzle. This website is protected with BunkerWeb"), "challenge")
        self.assertEqual(self.verdict("در حال بررسی خودکار درخواست شما هستیم، لطفاً چند لحظه صبر کنید...",
                                      "بررسی امنیتی"), "challenge")
        self.assertEqual(self.verdict("Pro zobrazení požadované stránky prosím klikněte zde. Toto opatření nám pomáhá "
                                      "chránit web před nadměrným automatizovaným přístupem."), "soft_block")
        self.assertEqual(self.verdict("No ha sido posible acceder a esta página ! La solicitud ha sido bloqueada por "
                                      "los sistemas de seguridad que protegen este servicio."), "soft_block")
        # A security company's own page, and a 404 page that only names the firewall in its footer.
        self.assertTrue(check_page("<p>Contar con los sistemas de seguridad para el resguardo del inmueble.</p>"
                                   + self.long).ok)
        r = check_page("<title>404 | Not Found</title><p>The server cannot find the requested page. "
                       "This website is protected with BunkerWeb</p>", status=404)
        self.assertEqual(r.verdict, "soft_404")

    def test_default_and_placeholder_pages(self):
        for said in ("Welcome to nginx! If you see this page, nginx is successfully installed and working.",
                     "Congratulations, the site is created successfully! This is the default index.html, this page "
                     "is automatically generated by the system",
                     "This website is under construction Come back soon to see what it's like. Build your website.",
                     "O site foi desactivado. The site has been disabled. O Memorial do Arquivo.pt preservou o seu "
                     "conteúdo."):
            with self.subTest(said):
                self.assertEqual(self.verdict(said), "soft_404")
        self.assertTrue(check_page("<p>How to check that nginx is successfully installed and working on "
                                   "Ubuntu.</p>" + self.long).ok)

    def test_server_errors(self):
        self.assertEqual(self.verdict("Fatal error: Uncaught exception 'Zend_Controller_Dispatcher_Exception' with "
                                      "message 'Invalid controller specified' in /usr/share/php/Zend/Standard.php:248"),
                         "soft_block")
        self.assertEqual(self.verdict("HIBA Token\\Token::validateToken(): Argument #2 ($formToken) must be of type "
                                      "string, null given, called in /var/www/Search.php on line 56"), "soft_block")
        self.assertEqual(self.verdict("¯\\_(ツ)_/¯ Что-то пошло не так Вы попали на техническую страницу."),
                         "soft_block")
        # A PHP warning on top of a real page, and a long Russian page with a hidden "something went wrong" toast.
        self.assertTrue(check_page("<p>Warning: session_start(): Cannot start session in /home/x/Client.php on line "
                                   "793</p>" + self.long).ok)
        self.assertTrue(check_page("<p>Упс! Что-то пошло не так! Нам не удалось получить данные.</p>" + self.long).ok)

    def test_not_found_in_serbian_croatian_bulgarian(self):
        self.assertEqual(check_page("<title>404 - Strana nije pronadjena doktor.rs</title>" + self.long).verdict,
                         "soft_404")
        self.assertEqual(self.verdict("Ooops! Stranica koju tražite nije pronađena. Error code: 404 Casino Kontakt"),
                         "soft_404")
        self.assertEqual(self.verdict("404 Страницата не е намерена Ще бъдете пренасочени към стария сайт"), "soft_404")
        self.assertTrue(check_page("<title>Strana 2 - Vesti</title><p>Nova strana je pronađena u arhivi.</p>"
                                   + self.long).ok)

    def test_german_sign_in_title(self):
        page = "<title>Anmelden - Matomo</title><p>Anmelden Benutzername oder E-Mail Passwort Angemeldet bleiben</p>"
        self.assertEqual(check_page(page).verdict, "login_wall")
        self.assertTrue(check_page("<title>Jetzt zum Newsletter anmelden</title>" + self.long).ok)

    def test_captcha_in_a_login_box_beside_content(self):
        box = ("<form><input type='text' name='id'><input type='password' name='pw'>"
               "<div class='g-recaptcha' data-sitekey='x'></div></form>")
        side = "<p>" + "Car sharing stations, prices and how to book a car near you. " * 15 + "</p>"
        self.assertTrue(check_page(side + box).ok, check_page(side + box).reason)
        self.assertEqual(check_page("<p>Please log in.</p>" + box).verdict, "login_wall")  # the box's captcha guards it

    def test_error_page_redirect_with_underscore(self):
        r = check_page("<p>Ошибка в параметрах страницы, или недостаточно прав для открытия страницы.</p>",
                       url="https://x.ru/", final_url="/page_error.asp")
        self.assertIn("redirect-error", [s.id for s in r.signals])
        page = (PAGES / "ok_product.html").read_text(encoding="utf-8")
        self.assertTrue(check_page(page, url="https://x.ru/a", final_url="/page_errors_guide").ok)

    def test_unfilled_templates_on_a_short_page(self):
        page = (f"<html><body>{self.js * 5}<p>{{{{'small_devices_pc_msg' | translate}}}} 1200x800 "
                f"{{{{'browsers_not_supported_1' | translate}}}} WINDOWS: Chrome, Firefox, Edge MAC: Safari "
                f"and a few more words to pass the floor of text</p></body></html>")
        self.assertEqual(check_page(page).signals[-1].id, "not-rendered")
        page = (f"<html><body>{self.js * 5}<p>Price {{{{ price }}}} and {{{{ unit }}}}</p>{self.long}</body></html>")
        self.assertTrue(check_page(page).ok)

    def test_unfilled_templates_counted_without_their_own_length(self):
        # Over 500 characters only thanks to the placeholders: the text they leave is what counts.
        cards = "".join(f"<div class='card'><h3>{{{{ item{i}.title | uppercase }}}}</h3><p>{{{{ item{i}.summary }}}}</p>"
                        f"<span>{{{{ formatDate(item{i}.created) }}}}</span></div>" for i in range(8))
        page = f"<html><body>{self.js * 5}<nav>Home News Contact</nav>{cards}<footer>Copyright</footer></body></html>"
        r = check_page(page)
        self.assertGreater(r.text_length, 500)
        self.assertEqual((r.verdict, r.signals[-1].id), ("empty_shell", "not-rendered"))
        # The same placeholders beside a real page's own text (over 500 characters of it): still a page.
        prose = "<p>" + "Opening hours, prices and directions for the museum and its garden. " * 9 + "</p>"
        self.assertTrue(check_page(page.replace("<footer>", prose + "<footer>")).ok)
        # Without scripts nothing waits to fill them: a page as written.
        self.assertTrue(check_page(page.replace(self.js * 5, "")).ok)


class AddressTests(unittest.TestCase):
    # The address asked for and the one a redirect landed on. A real page, so only the address can raise a signal.
    page = (PAGES / "ok_product.html").read_text(encoding="utf-8")

    def ids(self, url=None, final_url=None, page=None):
        r = check_page(self.page if page is None else page, url=url, final_url=final_url)
        return [s.id for s in r.signals], r.verdict

    def test_no_address_is_unchanged(self):
        for path in sorted(PAGES.glob("*.html")):
            with self.subTest(path.name):
                raw = path.read_bytes()
                self.assertEqual(check_page(raw, url=None, final_url=None).to_dict(), check_page(raw).to_dict())

    def test_redirect_login(self):
        self.assertEqual(self.ids("https://x.ro/item/123", "/login?next=/item/123"), (["redirect-login"], "login_wall"))
        self.assertEqual(self.ids("https://x.ro/a/b", "https://accounts.x.ro/v3/start")[1], "login_wall")
        self.assertEqual(self.ids("https://x.ro/a/b", "/users/sign_in")[1], "login_wall")
        r = check_page(self.page, url="https://x.ro/item/123", final_url="/login?next=1")
        self.assertEqual(r.signals[-1].detail, 'redirect: "/item/123" -> "/login?next=1"')
        self.assertTrue(check_page(self.page, url="https://x.ro/authors/7", final_url="/authors/8").ok)  # not "auth"
        self.assertTrue(check_page(self.page, url="https://x.ro/login", final_url="/signin").ok)  # asked for it

    def test_redirect_consent(self):
        self.assertEqual(self.ids("https://news.x.com/a/1", "https://consent.x.com/v2/collect")[1], "consent_wall")
        self.assertEqual(self.ids("https://x.com/a/1", "/gdpr?return=/a/1")[1], "consent_wall")
        self.assertTrue(check_page(self.page, url="https://x.com/a/1", final_url="/cookies-and-cream/2").ok)
        self.assertTrue(check_page(self.page, url="https://x.com/cookies", final_url="/cmp").ok)

    def test_redirect_error(self):
        self.assertEqual(self.ids("https://x.ro/p/1", "/404.aspx")[1], "soft_404")
        self.assertEqual(self.ids("https://x.ro/p/1", "/errors/notfound")[0], ["redirect-error"])
        self.assertEqual(self.ids("https://x.ro/p/1", "/Shared/Oops?aspxerrorpath=/p/1")[1], "soft_404")
        self.assertTrue(check_page(self.page, url="https://x.ro/p/1", final_url="/errors-and-omissions-blog").ok)
        self.assertTrue(check_page(self.page, url="https://x.ro/error", final_url="/error.html").ok)

    def test_redirect_home(self):
        for final in ("/", "https://www.x.ro/", "/index.php", "/en/", "/de-de", "/pt_BR/", "https://y.com/"):
            with self.subTest(final):
                self.assertEqual(self.ids("https://x.ro/item/123", final), (["redirect-home"], "soft_404"))
        self.assertTrue(check_page(self.page, url="https://x.ro/en/", final_url="/").ok)  # home to home
        self.assertTrue(check_page(self.page, url="https://x.ro/item/1", final_url="/item/2").ok)  # deep to deep
        self.assertTrue(check_page(self.page, url="https://x.ro/item/1", final_url="/about").ok)

    def test_redirect_block(self):
        r = check_page(self.page, url="https://www.google.com/search?q=a", final_url="/sorry/index?continue=x")
        self.assertEqual((r.verdict, r.vendor), ("captcha", None))
        r = check_page(self.page, url="https://x.ro/p/1", final_url="/p/1?__cf_chl_tk=abc")
        self.assertEqual((r.verdict, r.vendor), ("challenge", "Cloudflare"))
        self.assertTrue(check_page(self.page, url="https://x.ro/p/1", final_url="/sorry/index").ok)  # not Google

    def test_search_lost(self):
        self.assertEqual(self.ids("https://x.ro/search?q=shoes", "/search"), (["search-lost"], "empty_shell"))
        self.assertEqual(self.ids("https://x.ro/s?k=tv", "/s?k=+")[1], "empty_shell")
        self.assertTrue(check_page(self.page, url="https://x.ro/search?q=shoes", final_url="/search?q=shoes&p=1").ok)
        self.assertTrue(check_page(self.page, url="https://x.ro/search?q=", final_url="/search").ok)
        self.assertTrue(check_page(self.page, url="https://x.ro/item?q=1", final_url="/item/1").ok)

    def test_search_term_moved_into_path(self):
        for url, final in (("https://jurnalul.ro/dosearch.php?q=laptop", "https://jurnalul.ro/search/laptop.html"),
                           ("https://benchmark.rs?s=laptop", "https://benchmark.rs/search/laptop/all"),
                           ("https://x.ro/s?q=Gaming+Laptop", "/search/gaming-laptop"),
                           ("https://x.ro/s?q=gaming%20laptop", "/search/Gaming%20Laptop")):
            with self.subTest(final):
                self.assertTrue(check_page(self.page, url=url, final_url=final).ok)

    def test_same_address_no_redirect_signal(self):
        for url in ("https://x.ro/item/123", "https://x.ro/login", "https://x.ro/search?q=a"):
            with self.subTest(url):
                self.assertTrue(check_page(self.page, url=url, final_url=url).ok)
        self.assertTrue(check_page(self.page, url="https://x.ro/item/1", final_url="https://www.x.ro/item/1").ok)

    def test_only_one_address_skips_redirect_checks(self):
        self.assertTrue(check_page(self.page, final_url="https://x.ro/login").ok)
        self.assertTrue(check_page(self.page, url="https://x.ro/").ok)


class NextStepTests(unittest.TestCase):
    # action, confidence and retry_after: added on top of the verdict, never changing it.
    page = (PAGES / "ok_product.html").read_text(encoding="utf-8")
    junk = bytes(range(256)) * 8  # binary, not a page

    def step(self, html, **kw):
        r = check_page(html, **kw)
        return r.verdict, r.action, r.confidence

    def test_actions_by_verdict(self):
        self.assertEqual(self.step(self.page), ("ok", "keep", "high"))
        self.assertEqual(verdict("shell_js_app.html").action, "render_js")
        self.assertEqual(self.step(self.page, status=429), ("rate_limited", "backoff", "high"))
        for name in ("block_datadome.html", "block_captcha_form.html", "block_access_denied.html"):
            self.assertEqual(verdict(name).action, "stop", name)
        self.assertEqual(check_page(self.page, url="https://x.ro/item/1", final_url="/login").action, "stop")
        self.assertEqual(check_page(self.page, url="https://x.com/a/1", final_url="/gdpr").action, "stop")
        self.assertEqual(verdict("soft404_german.html").action, "drop")
        search = check_page(self.page, url="https://x.ro/search?q=red+shoes", final_url="/search")
        self.assertEqual((search.verdict, search.action, search.confidence), ("empty_shell", "render_js", "low"))

    def test_http_error_actions(self):
        cases = {404: "drop", 410: "drop", 418: "drop", 401: "stop", 403: "stop", 407: "stop", 451: "stop",
                 408: "retry", 425: "retry", 500: "retry", 503: "retry"}
        for status, action in cases.items():
            with self.subTest(status):
                # A server error over a whole page of text may be a real page with the wrong status: medium.
                sure = "medium" if status >= 500 else "high"
                self.assertEqual(self.step(self.page, status=status), ("http_error", action, sure))
        short = "<html><title>Unavailable</title><body><h1>Service unavailable</h1></body></html>"
        self.assertEqual(check_page(short, status=503).confidence, "high")
        r = check_page(self.page, status=503, headers={"Retry-After": "30"})
        self.assertEqual((r.action, r.retry_after), ("backoff", 30.0))

    def test_not_html_actions(self):
        import gzip
        self.assertEqual(self.step(gzip.compress(self.junk)), ("not_html", "decompress", "high"))
        self.assertEqual(self.step(b"\x28\xb5\x2f\xfd" + self.junk)[1], "decompress")
        self.assertEqual(self.step(b"\x78\x9c" + self.junk)[1], "decompress")
        self.assertEqual(self.step(self.junk, headers={"Content-Encoding": "br"})[1], "decompress")
        self.assertEqual(self.step(self.junk.decode("latin-1"), headers="Content-Encoding: gzip")[1], "decompress")
        self.assertEqual(self.step(self.junk), ("not_html", "drop", "high"))
        self.assertEqual(self.step("\x1f\x8b" + self.junk.decode("latin-1"))[1], "drop")  # text: only the header counts

    def test_confidence_levels(self):
        self.assertEqual(verdict("block_datadome.html").confidence, "high")  # vendor named
        headed = check_page(self.page, headers={"cf-mitigated": "challenge"})
        self.assertEqual((headed.verdict, headed.confidence), ("challenge", "high"))
        # a title rule with no vendor, agreeing with an empty page: two signals, high
        self.assertEqual(verdict("block_security_check.html").confidence, "high")
        self.assertEqual(verdict("block_access_denied.html").confidence, "high")  # never wrong on 147 pages
        self.assertEqual(check_page(self.page, url="https://x.ro/item/1", final_url="/login").confidence, "medium")
        # an invented address sent home is most often the real home page
        self.assertEqual(check_page(self.page, url="https://x.ro/item/1", final_url="/").confidence, "low")
        self.assertEqual(self.step(""), ("empty_shell", "drop", "high"))  # the response is empty (no script: 0.6)
        self.assertEqual(verdict("shell_js_app.html").confidence, "high")  # under SURE_EMPTY_TEXT characters
        self.assertEqual(verdict("shell_skeleton.html").confidence, "low")
        self.assertEqual(verdict("ok_short_contact.html").confidence, "medium")
        self.assertEqual(self.step(b"%PDF-1.7\n" + self.junk), ("ok", "keep", "high"))

    def test_confidence_v4(self):
        # Under DEFAULT_MAX_TEXT an ok page is sure with real paragraphs; a long one with no title is not.
        para = "<p>" + "Real words in a long paragraph about the product and its use. " * 3 + "</p>"
        self.assertEqual(self.step(f"<html><title>Shop</title><body>{para * 6}</body></html>"), ("ok", "keep", "high"))
        self.assertEqual(self.step(f"<html><title>Shop</title><body>{para * 2}</body></html>")[2], "medium")
        untitled = re.sub(r"<title>.*?</title>", "<title></title>", self.page, flags=re.S)
        self.assertEqual(self.step(untitled), ("ok", "keep", "medium"))
        # A vendor's marker alone on a page that shows text: medium; on an empty page: high.
        marker = '<script src="/_Incapsula_Resource?x=1"></script>'
        shown = f"<html><title>News</title><body>{marker}<p>{'A short landing page that shows some text. ' * 2}</p>"
        self.assertEqual(self.step(shown + "</body></html>"), ("challenge", "stop", "medium"))
        self.assertEqual(self.step(f"<html><title>News</title><body>{marker}</body></html>")[2], "high")
        # Next to nothing on the page (under SURE_EMPTY_TEXT characters): sure.
        self.assertEqual(self.step("<html><body><div>Loading</div></body></html>")[2], "high")

    def test_ok_doubt(self):
        # A sure "ok" page drops to medium when it may not be the page asked for.
        sure = lambda html, url: check_page(html, url=url).confidence  # noqa: E731
        self.assertEqual(sure(self.page, "https://shop.ro/item/1"), "high")
        self.assertEqual(sure(self.page, "https://shop.ro/search?q=zzqx"), "medium")  # the term never shown
        self.assertEqual(sure(self.page, "https://shop.ro/search?q=jug"), "high")  # the term among the results
        rooted = self.page.replace("<head>", '<head><link rel="canonical" href="https://shop.ro/">', 1)
        self.assertEqual(sure(rooted, "https://shop.ro/item/1"), "medium")  # a deep address answered by the front page
        self.assertEqual(sure(rooted, "https://shop.ro/"), "high")
        login = self.page.replace("</body>", '<form><input type="password" name="p"></form></body>')
        self.assertEqual(sure(login, "https://shop.ro/account/login"), "medium")
        self.assertEqual(sure(login, "https://shop.ro/item/1"), "high")
        # Heavy markup, many scripts, menus and no paragraph: an app that never rendered behind its menus.
        menu = "".join(f'<li><a href="/c/{i}">Category number {i}</a></li>' for i in range(200))
        script = '<script>var x = "' + "a" * 3000 + '";</script>'
        heavy = f"<html><title>Shop</title><body><ul>{menu}</ul>{script * 40}</body></html>"
        self.assertEqual(sure(heavy, "https://shop.ro/"), "medium")

    def test_dead_address_words(self):
        # A deeper address whose own words show nowhere: a dead address answered by some other page; not sure.
        sure = lambda html, url, final=None: check_page(html, url=url, final_url=final).confidence  # noqa: E731
        self.assertEqual(sure(self.page, "https://shop.ro/products/drip-coffee-maker-cm-100"), "high")
        self.assertEqual(sure(self.page, "https://shop.ro/products/old-garden-hose-123"), "medium")
        self.assertEqual(sure(self.page, "https://shop.ro/products/old-garden-hose-123.html"), "medium")
        self.assertEqual(sure(self.page, "https://shop.ro/products/123"), "high")  # no word to look for
        self.assertEqual(sure(self.page, "https://shop.ro/shop/garden-hose?id=5"), "high")  # a query: not this test
        cyrillic = self.page.replace("a sturdy stainless steel body, a 1.2 litre glass jug and a keep-warm plate",
                                     "прочный корпус из нержавеющей стали, стеклянный кувшин и подогрев")
        self.assertEqual(sure(cyrillic, "https://shop.ro/products/sadovyi-shlang"), "high")  # a transliterated slug
        # Redirected to another path with none of the words (the page itself may mention them): not sure.
        hose = self.page.replace("</body>", "<p>Also see our garden hose.</p></body>")
        self.assertEqual(sure(hose, "https://shop.ro/products/old-garden-hose-123"), "high")
        self.assertEqual(sure(hose, "https://shop.ro/products/old-garden-hose-123", "https://shop.ro/offers/summer"),
                         "medium")
        self.assertEqual(sure(hose, "https://shop.ro/products/old-garden-hose-123", "https://shop.ro/p/garden-hose"),
                         "high")
        # One common word of the address in the text, the rest only in a link (a front page linking to the article):
        # still not sure; the same words in the title are the page itself.
        reel = "https://shop.ro/products/steel-garden-hose-reel"
        front = self.page.replace("</main>", f'<a href="/products/steel-garden-hose-reel">Steel garden hose reel</a></main>')
        self.assertEqual(sure(self.page, reel), "medium")
        self.assertEqual(sure(front, reel), "medium")
        self.assertEqual(sure(front.replace("Drip Coffee Maker CM-100 |", "Steel Garden Hose Reel |"), reel), "high")
        self.assertEqual(sure(hose, "https://shop.ro/products/steel-garden-hose"), "high")  # 3 of 3 in the text
        self.assertEqual(check_page(self.page, url="https://shop.ro/products/old-garden-hose-123").verdict, "ok")

    def test_search_shows_results(self):
        # A search page that echoes its term once and shows no result, no count and no "nothing found": not sure.
        sure = lambda html, url: check_page(html, url=url).confidence  # noqa: E731
        echo = self.page.replace("<body>", '<body><h2>Search results for "kettle"</h2>')
        self.assertEqual(sure(echo, "https://shop.ro/?q=kettle"), "medium")
        self.assertEqual(sure(echo, "https://shop.ro/search?phrase=kettle"), "medium")  # a search path, any key
        found = echo.replace("</body>", '<a href="/p/1">Steel kettle 1.7 l</a></body>')
        self.assertEqual(sure(found, "https://shop.ro/?q=kettle"), "high")  # a result holds the term
        self.assertEqual(sure(echo.replace("Search results", "12 search results"), "https://shop.ro/?q=kettle"), "high")
        self.assertEqual(sure(echo.replace("</h2>", "</h2><p>No results.</p>"), "https://shop.ro/?q=kettle"), "high")
        self.assertEqual(check_page(echo, url="https://shop.ro/?q=kettle").verdict, "ok")

    def test_search_found_nothing(self):
        # A search answered with "not found" wording is the answer, not a missing page: ok, never sure.
        body = ("<p>Search results for kettle</p><p>Sorry, the page cannot be found. Try other words.</p>"
                + "".join(f'<a href="/c/{i}">Category number {i}</a> ' for i in range(12)))
        page = f'<html><title>kettle - Shop</title><body><form><input name="s" value="">{body}</form></body></html>'
        r = check_page(page, status=200, url="https://shop.ro/?s=kettle")
        self.assertEqual((r.verdict, r.confidence), ("ok", "medium"))
        self.assertEqual(r.signals[0].id, "not-found-short")  # still listed
        self.assertEqual(check_page(page, status=200, url="https://shop.ro/kettle").verdict, "soft_404")  # no search
        self.assertEqual(check_page(page, status=200, url="https://shop.ro/?s=teapot").verdict, "soft_404")  # term absent
        self.assertEqual(check_page(page, status=404, url="https://shop.ro/?s=kettle").verdict, "soft_404")  # status says so
        self.assertEqual(check_page(page.replace("<form>", "<form><h1>Error 404</h1>"), status=200,
                                    url="https://shop.ro/?s=kettle").verdict, "soft_404")  # a 404 heading
        # Without an address: only a search box filled with a term the title shows.
        self.assertEqual(check_page(page, status=200).verdict, "soft_404")
        filled = page.replace('value=""', 'value="kettle"')
        self.assertEqual((check_page(filled, status=200).verdict, check_page(filled).confidence), ("ok", "medium"))
        self.assertEqual(check_page(filled.replace("<title>kettle", "<title>Oops"), status=200).verdict, "soft_404")

    def test_short_shell_with_link(self):
        # Too little text alone on a 200 page that still shows an image or a link: empty_shell, but not sure.
        short = '<html><body><img src="/logo.png"><a href="/home">Enter</a></body></html>'
        r = check_page(short, status=200)
        self.assertEqual((r.verdict, r.confidence), ("empty_shell", "low"))
        self.assertEqual(check_page("<html><body><div>Hi</div></body></html>", status=200).confidence, "high")
        self.assertEqual(check_page("<html><body><img src='/x.png'></body></html>", status=200).confidence, "high")  # no text

    def test_heavy_short_shell(self):
        # Under SHELL_TEXT characters of text in SHELL_MARKUP+ of markup, a few scripts and no paragraph: only a doubt,
        # the verdict stays ok and never sure (it flagged real pages on the untouched half).
        from falseok.page import _Page, _ok_doubt
        menu = "".join(f'<a href="/c/{i}">Cat {i}</a> ' for i in range(25))
        script = '<script>var x = "' + "a" * 3000 + '";</script>'
        shell = f"<html><title>Shop</title><body><div>{menu}</div>{script * 25}</body></html>"  # no <nav>: frame-only
        r = check_page(shell)
        self.assertEqual((r.verdict, r.confidence), ("ok", "medium"))
        doubt = lambda html: _ok_doubt(check_page(html), _Page(html), html, None, None)  # noqa: E731
        self.assertTrue(doubt(shell))
        self.assertFalse(doubt(shell.replace(script * 25, script * 3)))  # light markup: no doubt
        para = "<p>" + "A short story about this shop and what it sells, told in one long paragraph. " * 2 + "</p>"
        self.assertFalse(doubt(shell.replace("</div>", "</div>" + para)))  # its content shows

    def test_retry_after(self):
        from email.utils import format_datetime
        from datetime import datetime, timedelta, timezone
        wait = lambda value: check_page(self.page, headers={"Retry-After": value}).retry_after  # noqa: E731
        self.assertEqual(wait("120"), 120.0)
        self.assertEqual(wait("1.5"), 1.5)
        self.assertEqual(wait("Wed, 21 Oct 2015 07:28:00 GMT"), 0.0)
        ahead = wait(format_datetime(datetime.now(timezone.utc) + timedelta(seconds=120), usegmt=True))
        self.assertTrue(100 <= ahead <= 121, ahead)
        for bad in ("soon", "-5", "", "Mon, 99 Foo 20xx"):
            self.assertIsNone(wait(bad), bad)
        self.assertIsNone(check_page(self.page).retry_after)
        self.assertEqual(check_page(self.page, headers={"Retry-After": "7"}).verdict, "ok")  # any verdict

    def test_positional_construction(self):
        from falseok import PageResult
        r = PageResult("ok", "fine", [], None, "a title", 12)
        self.assertEqual((r.title, r.text_length, r.action, r.confidence, r.retry_after), ("a title", 12, "", "", None))
        self.assertEqual(list(r.to_dict())[-7:-4], ["action", "confidence", "retry_after"])

    def test_old_fields_unmoved(self):
        import dataclasses
        old = ["verdict", "reason", "vendor", "title", "text_length", "signals"]
        for path in sorted(PAGES.glob("*.html")):
            for kw in ({}, {"url": "https://x.ro/item/1", "final_url": "/login"}, {"status": 503}):
                with self.subTest(path.name, **kw):
                    r = check_page(path.read_bytes(), **kw)
                    bare = dataclasses.replace(r, action="", confidence="", retry_after=None).to_dict()
                    d = r.to_dict()
                    self.assertEqual(list(d), ["ok"] + old + ["action", "confidence", "retry_after", "content_kind",
                                                     "canonical_url", "meta_refresh", "script_count"])
                    self.assertEqual({k: d[k] for k in old}, {k: bare[k] for k in old})

    def test_cli(self):
        run = CliTests.run_cli
        out = json.loads(run(self, "page", str(PAGES / "block_datadome.html"), "--json").stdout)["results"][0]
        self.assertEqual((out["action"], out["confidence"], out["retry_after"]), ("stop", "high", None))
        line = run(self, "page", str(PAGES / "ok_product.html")).stdout.strip()
        self.assertTrue(line.startswith("ok: ") and line.endswith("-> keep (high confidence)"), line)
        import tempfile, os
        with tempfile.TemporaryDirectory() as d:
            head = os.path.join(d, "h.txt")
            Path(head).write_text("HTTP/1.1 503 Service Unavailable\r\nRetry-After: 30\r\n\r\n")
            res = run(self, "page", str(PAGES / "ok_product.html"), "--status", "503", "--headers", head)
            self.assertEqual(res.returncode, 1)
            # medium: a long page sent with a server error (see test_http_error_actions)
            self.assertTrue(res.stdout.strip().endswith("-> backoff (medium confidence, retry after 30 s)"), res.stdout)


class PageFactTests(unittest.TestCase):
    # content_kind, canonical_url, meta_refresh and script_count: facts about the page, never changing the verdict.
    page = (PAGES / "ok_product.html").read_text(encoding="utf-8")
    junk = bytes(range(256)) * 8

    def test_content_kinds(self):
        import gzip
        self.assertEqual(check_page(self.page).content_kind, "html")
        self.assertEqual(check_page("<html><body><p>hi</p></body></html>").content_kind, "html")
        self.assertEqual(check_page(b"%PDF-1.7\n" + b"\x00\x01" * 100).content_kind, "document")
        self.assertEqual(check_page('{"id": 1, "name": "x"}').content_kind, "data")
        self.assertEqual(check_page(gzip.compress(self.junk)).content_kind, "compressed")
        self.assertEqual(check_page(self.junk, headers={"Content-Encoding": "br"}).content_kind, "compressed")
        self.assertEqual(check_page(self.junk).content_kind, "binary")
        self.assertEqual(check_page(b"").content_kind, "empty")
        self.assertEqual(check_page("  \n ").content_kind, "empty")
        self.assertEqual(check_page('{"message": "blocked"}', status=403).content_kind, "data")  # not let through as data

    def test_canonical(self):
        head = '<html><head>{}</head><body><p>hi</p></body></html>'
        rel = head.format('<link rel="canonical" href="/item/9?a=1&amp;b=2">')
        self.assertEqual(check_page(rel, url="https://x.ro/a", final_url="/item/9").canonical_url,
                         "https://x.ro/item/9?a=1&b=2")
        self.assertEqual(check_page(rel, url="https://x.ro/a").canonical_url, "https://x.ro/item/9?a=1&b=2")
        self.assertEqual(check_page(rel).canonical_url, "/item/9?a=1&b=2")  # no address: as written
        self.assertEqual(check_page(head.format("<link href=' https://a.b/c ' rel=canonical>")).canonical_url, "https://a.b/c")
        self.assertEqual(check_page(head.format('<LINK HREF="https://a.b/u" REL="Canonical">')).canonical_url, "https://a.b/u")
        two = head.format('<link rel="canonical" href="https://a.b/1"><link rel="canonical" href="https://a.b/2">')
        self.assertEqual(check_page(two).canonical_url, "https://a.b/1")
        self.assertIsNone(check_page(head.format('<link rel="stylesheet" href="/s.css">')).canonical_url)
        self.assertIsNone(check_page(head.format('<!-- <link rel="canonical" href="/x"> -->')).canonical_url)
        self.assertIsNone(check_page(self.page).canonical_url)

    def test_meta_refresh(self):
        head = '<html><head>{}</head><body><p>hi</p></body></html>'
        cases = {
            '<meta http-equiv="refresh" content="0;URL=\'/x\'">': "https://x.ro/x",
            '<meta http-equiv="refresh" content="5; url=https://a.b/c">': "https://a.b/c",
            '<META CONTENT="1;url=next.html" HTTP-EQUIV="Refresh">': "https://x.ro/d/next.html",
            "<meta content='0; URL=\"/q?a=1&amp;b=2\"' http-equiv=REFRESH>": "https://x.ro/q?a=1&b=2",
            '<meta http-equiv="refresh" content="30">': None,
            '<meta http-equiv="refresh" content="5; url=">': None,
            '<meta name="description" content="url=/nope">': None,
            "": None,
        }
        for tag, want in cases.items():
            with self.subTest(tag):
                self.assertEqual(check_page(head.format(tag), url="https://x.ro/d/a").meta_refresh, want)
        tag = '<meta http-equiv="refresh" content="0;URL=\'/x\'">'
        self.assertEqual(check_page(head.format(tag)).meta_refresh, "/x")

    def test_script_count(self):
        page = "<html><body><p>hi</p><script>var a = '<script>';</script><SCRIPT src=a.js></SCRIPT></body></html>"
        self.assertEqual(check_page(page).script_count, 2)
        self.assertEqual(check_page(b"%PDF-1.7\n" + b"\x00\x01" * 100).script_count, 0)
        self.assertEqual(check_page(self.junk).script_count, 0)

    def test_script_count_long_page(self):
        # A page read only in part: its scripts after the cut still count, also when _ok_doubt read the rest (0.4.0: 0).
        body = "".join(f"<div><p>Paragraph {i} of a long article about garden chairs.</p></div>" for i in range(5000))
        late = "<script>x()</script>" * 40
        page = f"<html><head><title>Garden chairs</title><script>a()</script></head><body>{body}{late}</body></html>"
        for url in (None, "https://x.ro/item/garden-chairs", "https://x.ro/search?q=zzqx",
                    "https://x.ro/item/blue-velvet-sofa", "https://x.ro/search?q=garden"):
            with self.subTest(url=url):
                self.assertEqual(check_page(page, url=url).script_count, 41)
                self.assertEqual(check_page(page, url=url).to_dict()["script_count"], 41)

    def test_to_dict_and_verdict_unchanged(self):
        import dataclasses
        keys = ["content_kind", "canonical_url", "meta_refresh", "script_count"]
        for path in sorted(PAGES.glob("*.html")):
            with self.subTest(path.name):
                r = check_page(path.read_bytes(), url="https://x.ro/item/1")
                d = r.to_dict()
                self.assertEqual(list(d)[-4:], keys)
                self.assertEqual([d[k] for k in keys], [r.content_kind, r.canonical_url, r.meta_refresh, r.script_count])
                bare = dataclasses.replace(r, content_kind="", canonical_url=None, meta_refresh=None, script_count=0)
                self.assertEqual({k: v for k, v in d.items() if k not in keys},
                                 {k: v for k, v in bare.to_dict().items() if k not in keys})


class PartialReadTests(unittest.TestCase):
    # A long page is read only as far as its verdict needs; whatever is read later must equal reading it all at once.
    para = "<div><p>Paragraph {} of a long article, written out <!-- x --> in full for the reader.</p></div>"

    def pages(self):
        body = "".join(self.para.format(i) for i in range(5000))
        hidden = "".join(self.para.format(i) for i in range(2000))
        late = "<script>var x = '<div>';</script><!-- <script> --><script src=a.js></script>"
        canon = '<link rel="canonical" href="https://x.ro/a">'
        return {
            "scripts after the text": f"<html><head><title>Long</title>{canon}</head><body>{body}{late}</body></html>",
            "title only at the end": f"<html><body>{body}<svg><title>Icon</title></svg>{late}</body></html>",
            "long noscript first": f"<title>N</title><body><noscript>{hidden}</noscript>{body}{late}</body></html>",
            "noscript never closed": f"<html><body>{body[:300000]}<template><p>x</p>{body}{late}",
            "no script at all": f"<title>S</title><body>{body}<noscript><p>enable it</p></noscript></body></html>",
        }

    def test_same_result_as_reading_all(self):
        import pickle
        for name, page in self.pages().items():
            with self.subTest(name):
                whole = check_page(page, min_text=150.0)  # a limit that is not an int: the page is read all at once
                self.assertEqual(check_page(page).to_dict(), whole.to_dict())
                self.assertEqual(pickle.loads(pickle.dumps(check_page(page))), whole)

    def test_reader_stops_early(self):
        from falseok.page import _Page
        page = self.pages()["scripts after the text"]
        reader, whole = _Page(page, 8000), _Page(page)
        self.assertIsNotNone(reader._pos)  # the first pass stopped before the end of the page
        self.assertEqual((reader.title, reader.any_script, reader.scripts), (whole.title, True, 2))
        self.assertEqual((reader.shown, reader.markup, reader.text), (whole.shown, whole.markup, whole.text))


class SpeedRoundSixTests(unittest.TestCase):
    # Comments matched whole in the first pass, the self-closed <svg> pattern, and the shared part of a rule's words.
    def test_comment_ends(self):
        from falseok.page import _Page
        page = "<p>a<!-- x --->b<!-->c-->d<!--- -- !-->e<!--a--!>f<!--never closed <p>g"
        self.assertEqual(_Page(page).text, "abdef")

    def test_svg_closed_by_itself(self):
        from falseok.page import _Page
        # Only a "/" right before the first ">" closes it: "<svg / >" runs on to the next </svg>.
        self.assertEqual(_Page("<svg/>a<svg x='/'>b</svg>c<svg / >d<svg x=1/ >e</svg>f").text, "acf")

    def test_shared_part_of_words(self):
        from falseok.page import _common_part
        self.assertEqual(_common_part([b"_cf_chl", b"cf_chl_opt"]), b"cf_chl")
        self.assertEqual(_common_part([b"awswaf", b"aws-waf-token"]), b"")  # "aws" is too short to be worth a search
        self.assertEqual(check_page('<script>window._cf_chl_opt={}</script><p>x</p>').signals[0].id, "cf-chl-opt")


class AdjustRulesTests(unittest.TestCase):
    # Extra rules, turned-off ids and accepted categories, without replacing the bundled signatures.json.
    coffee = {"id": "my-coffee", "pattern": "Coffee Maker", "category": "soft_block", "in": "title", "max_text": 100000}
    login = {"url": "https://x.ro/item/1", "final_url": "/login"}

    def setUp(self):
        from falseok import load_signatures
        self.load = load_signatures
        self.product = (PAGES / "ok_product.html").read_text(encoding="utf-8")

    def test_extra_rule_catches_page(self):
        self.assertTrue(check_page(self.product).ok)
        sigs = self.load(extra_signatures=[self.coffee])
        self.assertEqual(len(sigs), len(self.load()) + 1)
        r = check_page(self.product, signatures=sigs)
        self.assertEqual((r.verdict, r.signals[0].id), ("soft_block", "my-coffee"))

    def test_extra_with_base_id_replaces_it(self):
        base = self.load()
        sigs = self.load(extra_signatures=[dict(self.coffee, id=base[0]["id"])])
        self.assertEqual(len(sigs), len(base))
        self.assertEqual([s["id"] for s in sigs], [s["id"] for s in base])
        self.assertEqual(sigs[0]["pattern"], "Coffee Maker")
        self.assertEqual(check_page(self.product, signatures=sigs).verdict, "soft_block")

    def test_callers_dict_untouched(self):
        mine = {"pattern": "Coffee Maker", "category": "soft_block", "in": "title", "max_text": 100000}
        before = dict(mine)
        sigs = self.load(extra_signatures=[mine])
        self.assertEqual(mine, before)
        self.assertEqual(sigs[-1]["id"], "extra-1")

    def test_extra_file_and_bad_rule(self):
        import tempfile, os
        bad = [{"pattern": "deny", "category": "soft_block", "in": "header"}]
        with tempfile.TemporaryDirectory() as d:
            good, wrong = os.path.join(d, "x.json"), os.path.join(d, "bad.json")
            Path(good).write_text(json.dumps({"signatures": [self.coffee]}))
            Path(wrong).write_text(json.dumps(bad))
            self.assertEqual(check_page(self.product, signatures=self.load(extra_signatures=good)).verdict, "soft_block")
            with self.assertRaises(ValueError) as from_file:
                self.load(wrong)
            with self.assertRaises(ValueError) as from_extra:
                self.load(extra_signatures=bad)
            self.assertEqual(str(from_extra.exception), str(from_file.exception))
            self.assertRaises(ValueError, self.load, None, wrong)

    def test_disable_signature_id(self):
        sigs = self.load(disable_ids=["datadome"])
        self.assertNotIn("datadome", [s["id"] for s in sigs])
        self.assertEqual(len(sigs), len(self.load()) - 1)
        page = (PAGES / "block_datadome.html").read_text(encoding="utf-8")
        self.assertNotIn("datadome", [s.id for s in check_page(page, signatures=sigs).signals])
        self.assertNotIn("datadome", [s.id for s in check_page(page, disable_ids={"datadome"}).signals])

    def test_disable_built_in_id(self):
        short = "<html><body><p>Thanks, we got your message.</p></body></html>"
        self.assertEqual(check_page(short).verdict, "empty_shell")
        r = check_page(short, disable_ids=["too-little-text"])
        self.assertEqual((r.verdict, r.action, r.signals), ("ok", "keep", []))
        self.assertTrue(check_page(self.product, disable_ids="redirect-login", **self.login).ok)

    def test_allow_category(self):
        self.assertEqual(check_page(self.product, **self.login).verdict, "login_wall")
        self.assertTrue(check_page(self.product, allow_categories=["login_wall"], **self.login).ok)
        page = (PAGES / "block_datadome.html").read_text(encoding="utf-8")
        r = check_page(page, allow_categories=["login_wall"], **self.login)
        self.assertEqual(r.verdict, "challenge")
        self.assertNotIn("login_wall", [s.category for s in r.signals])
        r = check_page(self.product, status=404, allow_categories=["login_wall"], **self.login)
        self.assertEqual((r.verdict, r.reason, r.action), ("http_error", "HTTP status 404", "drop"))

    def test_unknown_category(self):
        with self.assertRaises(ValueError) as e:
            check_page(self.product, allow_categories=["login"])
        self.assertIn("login_wall", str(e.exception))

    def test_none_is_unchanged(self):
        for name in ("ok_product.html", "block_datadome.html", "shell_empty.html"):
            page = (PAGES / name).read_text(encoding="utf-8")
            self.assertEqual(check_page(page, disable_ids=None, allow_categories=None).to_dict(), check_page(page).to_dict())
        self.assertEqual(self.load(extra_signatures=None, disable_ids=None), self.load())

    def test_cli_flags(self):
        import tempfile, os
        run = CliTests.run_cli
        page = str(PAGES / "ok_product.html")
        with tempfile.TemporaryDirectory() as d:
            extra = os.path.join(d, "x.json")
            Path(extra).write_text(json.dumps([self.coffee]))
            out = run(self, "page", page, "--extra-signatures", extra)
            self.assertEqual((out.returncode, out.stdout.split(":")[0]), (1, "soft_block"), out.stdout)
            self.assertEqual(run(self, "page", page, "--extra-signatures", extra, "--disable", "x,my-coffee").returncode, 0)
        login = ("--url", "https://x.ro/item/1", "--final-url", "/login")
        self.assertEqual(run(self, "page", page, *login).returncode, 1)
        self.assertEqual(run(self, "page", page, *login, "--allow", "consent_wall", "--allow", "login_wall").returncode, 0)
        self.assertEqual(run(self, "page", page, *login, "--disable", "redirect-login").returncode, 0)
        bad = run(self, "page", page, "--allow", "login_wall,nope")
        self.assertEqual(bad.returncode, 2)
        self.assertIn("falseok: unknown category 'nope'", bad.stderr)


class DottedCapitalITests(unittest.TestCase):
    def test_turkish_dotted_capital_i_does_not_hide_a_rule(self):
        # "İ".lower() is "i" + U+0307: the quick word check missed "interruption" and the block page passed as empty.
        page = "<html><head><title>x</title></head><body><h1>PARDON OUR İNTERRUPTİON</h1></body></html>"
        self.assertEqual(check_page(page, status=200).verdict, "challenge")


class BrokenCompressionTests(unittest.TestCase):
    def test_broken_gzip_is_a_verdict_not_a_crash(self):
        # A gzip header over damaged bytes used to raise zlib.error out of check_page.
        import gzip
        good = gzip.compress(("<html><body>" + "real text " * 300 + "</body></html>").encode())
        broken = good[:20] + bytes(b ^ 0x5A for b in good[20:60]) + good[60:]
        with self.assertRaises(Exception):
            gzip.decompress(broken)  # the sample really is damaged
        for headers in (None, {"Content-Encoding": "gzip"}):
            r = check_page(broken, status=200, headers=headers)
            self.assertEqual((r.verdict, r.action, r.content_kind), ("not_html", "decompress", "compressed"))


class BatchTests(unittest.TestCase):
    def test_jobs_give_identical_results_in_order(self):
        files = sorted(PAGES.glob("*.html"))
        items = [{"html": f.read_bytes(), "status": 200} for f in files]
        one = [r.to_dict() for r in check_pages(items, jobs=1)]
        self.assertEqual(one, [check_page(**i).to_dict() for i in items])
        self.assertEqual(one, [r.to_dict() for r in check_pages(items, jobs=4)])
        self.assertEqual(one, [r.to_dict() for r in check_pages([i["html"] for i in items], jobs=2, status=200)])

    def test_custom_signatures_and_bad_jobs(self):
        from falseok import load_signatures
        sigs = load_signatures()
        pages = [f.read_bytes() for f in sorted(PAGES.glob("*.html"))[:20]]
        a = [r.to_dict() for r in check_pages(pages, jobs=1, signatures=sigs)]
        self.assertEqual(a, [r.to_dict() for r in check_pages(pages, jobs=3, signatures=sigs)])
        self.assertEqual(check_pages([], jobs=4), [])
        self.assertEqual(a, [r.to_dict() for r in check_pages(pages, jobs=0)])
        with self.assertRaises(ValueError):
            check_pages(pages, jobs=-1)

    def test_cli_jobs_output_identical(self):
        files = [str(f) for f in sorted(PAGES.glob("*.html"))[:30]] + ["/nonexistent/x.html"]
        run = lambda *a: subprocess.run([sys.executable, "-m", "falseok", "page", *files, *a], capture_output=True,
                                        text=True, encoding="utf-8")
        for extra in ((), ("--json",)):
            base, par = run(*extra), run("--jobs", "3", *extra)
            self.assertEqual((base.returncode, base.stdout, base.stderr), (par.returncode, par.stdout, par.stderr))


if __name__ == "__main__":
    unittest.main()

"""0.8 candidate: captcha widgets read in the markup, a widget guarding a fill-in form, new edge/WAF rules, bug fixes."""
import unittest

from falseok import check_page

GATE = ("<title>Verification</title><form action='/verify'><input type=hidden name=t value=1>"
        "<div class='cf-turnstile' data-sitekey='x'></div><button>Continue</button></form>")


class Widgets(unittest.TestCase):
    def test_gate_stays_captcha(self):
        self.assertEqual(check_page(GATE).verdict, "captcha")
        self.assertEqual(check_page("<p>Checking</p><script src='https://js.hcaptcha.com/1/api.js'></script>").verdict,
                         "captcha")

    def test_widget_name_in_style_or_script_is_not_a_widget(self):
        page = "<title>Shop</title><style>.cf-turnstile{margin:0}</style><p>" + "Our shop opens at nine. " * 20 + "</p>"
        self.assertTrue(check_page(page).ok, check_page(page).reason)
        page = ("<title>Contact</title><script>var c={\"vendors\":\"hcaptcha.com/1/api\"}</script><p>"
                + "Write to us any time. " * 20 + "</p>")
        self.assertTrue(check_page(page).ok, check_page(page).reason)

    def test_widget_name_in_words_is_not_a_widget(self):
        self.assertTrue(check_page("<p>" + "How to add cf-turnstile to a form. " * 10 + "</p>").ok)

    def test_longer_class_name_is_another_class(self):
        page = ("<title>Search</title><div class='main-content search search-captcha'>" + "Results here. " * 20
                + "</div><textarea class='g-recaptcha-response'></textarea>")
        self.assertNotEqual(check_page(page).verdict, "captcha")

    def test_widget_in_a_fill_in_form_guards_the_form(self):
        form = ("<title>Newsletter</title><form><input type=email name=mail><div class='g-recaptcha' data-sitekey='x'>"
                "</div><button>Join</button></form><p>" + "News from our village each month. " * 6 + "</p>")
        self.assertTrue(check_page(form).ok, check_page(form).reason)

    def test_captcha_answer_box_is_not_a_fill_in_field(self):
        page = ("<title>Access limited</title><form><img src='/c.png'><input type=text name=captcha_answer>"
                "<textarea name='h-captcha-response' style='display:none'></textarea>"
                "<div class='h-captcha' data-sitekey='x'></div></form>")
        self.assertEqual(check_page(page).verdict, "captcha")

    def test_german_human_check(self):
        page = "<title>Sicherheitsprüfung</title><p>Bitte bestätigen Sie, dass Sie ein Mensch sind.</p>"
        self.assertEqual(check_page(page).verdict, "captcha")

    def test_many_widget_matches_stay_fast(self):
        import time
        page = "<form><input type=hidden>" + "<div class='g-recaptcha'></div>x" * 40_000
        t0 = time.perf_counter()
        check_page(page)
        self.assertLess(time.perf_counter() - t0, 2.0)


class LoginPrecedence(unittest.TestCase):
    def test_login_page_with_captcha_is_login_wall(self):
        page = ("<title>Log in</title><form><input type=text name=u><input type=password name=p>"
                "<div class='h-captcha' data-sitekey='x'></div></form>")
        r = check_page(page)
        self.assertEqual(r.verdict, "login_wall")
        self.assertNotIn("hcaptcha-widget", [s.id for s in r.signals])

    def test_signup_keeps_a_vendor_gate(self):
        # Two password fields drop only the form's own captcha box and label, not a vendor's gate or a header.
        page = ("<title>Sign up</title><form><input type=password><input type=password>"
                "<div class='g-recaptcha' data-sitekey='x'></div></form>")
        r = check_page(page, headers={"x-amzn-waf-action": "captcha"})
        self.assertEqual(r.verdict, "captcha")
        self.assertEqual([s.id for s in r.signals if s.category == "captcha"], ["aws-waf-captcha-header"])


class NewRules(unittest.TestCase):
    def test_cloudflare_error_pages(self):
        r = check_page("<title>example.com | 522: Connection timed out</title><p>Connection timed out</p>"
                       "<p>Error code 522</p><p>Visit cloudflare.com for more information.</p>")
        self.assertEqual((r.verdict, r.vendor), ("soft_block", "Cloudflare"))
        r = check_page("<p>Error 1014 Ray ID: a64eb9a0ca89e44b • 2026-12-04</p><p>CNAME Cross-User Banned</p>")
        self.assertEqual(r.verdict, "soft_block")

    def test_f5_rejected_with_uuid(self):
        r = check_page("<title>Request Rejected</title><p>The requested URL was rejected. Please consult with your "
                       "administrator.</p><p>Your support ID is: 3cc94dd0-0fea-4100-a382-0426bbdaf63c</p>")
        self.assertEqual((r.verdict, r.vendor), ("challenge", "F5"))
        self.assertIn("f5-support-id", [s.id for s in r.signals])

    def test_waf_block_title(self):
        self.assertEqual(check_page("<title>WAF Block Page</title><p>Your request has been interrupted.</p>").verdict,
                         "soft_block")
        self.assertTrue(check_page("<title>Web page blocked? How to fix it</title>" + "<p>Steps. </p>" * 200).ok)

    def test_akamai_reference_needs_its_four_parts(self):
        self.assertEqual(check_page("<p>Access Denied. Reference #18.7677b5c.1796598330.794dd8e</p>").verdict,
                         "challenge")
        page = "<title>Spec</title><p>" + "See Reference #1.2 in the manual for the wiring of the unit. " * 5 + "</p>"
        self.assertTrue(check_page(page).ok, check_page(page).reason)


class Fixes(unittest.TestCase):
    def test_binary_body_keeps_header_and_status(self):
        blob = bytes(range(256)) * 20
        r = check_page(blob, status=403, headers={"cf-mitigated": "challenge"})
        self.assertEqual(r.verdict, "challenge")
        self.assertEqual(check_page(blob, status=403).verdict, "http_error")
        self.assertEqual(check_page(blob, status=200).verdict, "not_html")
        pdf = "%PDF-1.7\n" + "\x00\x01\x02\x03" * 200
        self.assertEqual(check_page(pdf, status=404).verdict, "http_error")

    def test_disabled_main_empty_leaves_room_for_not_rendered(self):
        page = ("<title>Shop</title><header><a href=/>Home</a></header><main><div id=app></div></main>"
                "<p>Loading...</p>" + "<script src=/a.js></script>" * 5)
        ids = [s.id for s in check_page(page, disable_ids=["main-empty", "too-little-text", "frame-only"]).signals]
        self.assertNotIn("main-empty", ids)


if __name__ == "__main__":
    unittest.main()

"""0.8.1: the data check does not read short codes or long free text as block pages."""
import unittest

from falseok.data import check_rows

PHRASE = "Sorry, you have been blocked"


def kinds(rows):
    return {i.kind for i in check_rows(rows).issues}


class BlockTextInData(unittest.TestCase):
    def test_bare_numbers_and_codes_are_not_errors(self):
        rows = [{"id": n, "model": m} for n, m in enumerate(["530", "520", "508", "503", "X5", "HTTP 503 1.0"] * 3)]
        self.assertNotIn("block_text", kinds(rows))

    def test_phrase_deep_in_long_description_is_content(self):
        text = "A small VPN for travellers. " * 20 + PHRASE + " from a site? Use this extension. " * 3
        rows = [{"id": 1, "description": text}, {"id": 2, "description": "Notes"}, {"id": 3, "description": "Todo"}]
        self.assertNotIn("block_text", kinds(rows))

    def test_short_row_and_opening_phrase_still_flagged(self):
        self.assertIn("block_text", kinds([{"id": 1, "title": PHRASE}, {"id": 2, "title": "ok"}]))
        long_block = PHRASE + ". " + "Ray ID details. " * 60
        self.assertIn("block_text", kinds([{"id": 1, "text": long_block}, {"id": 2, "text": "ok"}]))

    def test_stored_markup_page_still_flagged(self):
        page = "<html><body>" + "<p>Loading</p>" * 60 + "<p>" + PHRASE + "</p></body></html>"
        self.assertIn("block_text", kinds([{"id": 1, "html": page}, {"id": 2, "html": "<p>x</p>"}]))


def _reviews(hotels, per=4, value="Grand Hotel"):
    return [{"search": h, "hotel": value if value else f"Hotel {h}", "text": f"review {h} {i}"}
            for h in hotels for i in range(per)]


class Constants(unittest.TestCase):
    def test_value_equal_inside_one_input_is_not_constant(self):
        before = [{"search": h, "hotel": f"Hotel {h}", "text": f"t{h}{i}"} for h in "abc" for i in range(3)]
        now = [{"search": "a", "hotel": "Hotel a", "text": f"t{i}"} for i in range(9)]
        self.assertEqual(kinds_vs(now, before), set())  # auto-detected "search"
        now = [{"q": "a", "hotel": "Hotel a", "text": f"t{i}"} for i in range(9)]
        before = [{"q": h, "hotel": f"Hotel {h}", "text": f"t{h}{i}"} for h in "abc" for i in range(3)]
        self.assertEqual(check_cmp(now, before, group="q"), set())  # asked for by name

    def test_value_equal_across_inputs_is_constant(self):
        before = [{"search": h, "hotel": f"Hotel {h}", "text": f"t{h}{i}"} for h in "abc" for i in range(3)]
        now = [{"search": h, "hotel": "Same", "text": f"t{h}{i}"} for h in "ab" for i in range(3)]
        self.assertIn("field_constant", kinds_vs(now, before))

    def test_no_group_field_keeps_old_behaviour(self):
        before = [{"hotel": f"H{i % 3}", "text": f"t{i}"} for i in range(9)]
        now = [{"hotel": "H1", "text": f"t{i}"} for i in range(6)]
        self.assertIn("field_constant", kinds_vs(now, before))

    def test_unknown_group_field_is_an_error(self):
        with self.assertRaises(ValueError):
            check_cmp([{"a": 1}], [{"a": 1}], group="nope")


def kinds_vs(now, before):
    return check_cmp(now, before)


def check_cmp(now, before, **kw):
    from falseok.data import compare
    return {i.kind for i in compare(now, before, **kw).issues}


class EmptyField(unittest.TestCase):
    ROWS = [{"id": i, "title": f"t{i}", "year": None, "fuel": ""} for i in range(10)]

    def test_without_baseline_it_is_a_note_not_a_break(self):
        r = check_rows(self.ROWS)
        self.assertTrue(r.ok)
        self.assertEqual({n.field for n in r.notes}, {"year", "fuel"})
        self.assertEqual(r.to_dict()["issues"], [])

    def test_with_baseline_where_it_was_filled_it_is_a_break(self):
        from falseok.data import compare
        before = [{"id": i, "title": f"t{i}", "year": 2000 + i, "fuel": "x"} for i in range(10)]
        r = compare(self.ROWS, before)
        self.assertFalse(r.ok)
        self.assertEqual({i.field for i in r.issues if i.kind == "field_emptied"}, {"year", "fuel"})

    def test_cli_prints_a_note_and_exits_zero(self):
        import contextlib, io, json, os, tempfile
        from falseok.cli import main
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "r.json")
            with open(path, "w") as f:
                json.dump(self.ROWS, f)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["data", path])
        self.assertEqual(code, 0)
        self.assertIn("note: field_emptied: year", out.getvalue())
        self.assertTrue(out.getvalue().startswith("ok:"))


if __name__ == "__main__":
    unittest.main()

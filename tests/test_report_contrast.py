"""The report's text colours reach WCAG 4.5:1 in light and dark; colours are parsed from the generated CSS."""
import re
import unittest

from falseok import report


def lum(hex_):
    """WCAG relative luminance of #rrggbb."""
    c = [int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def ratio(a, b):
    """WCAG contrast ratio of two #rrggbb colours."""
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def page_vars():
    """CSS variables of the light and the dark style, read from the generated CSS."""
    css = report._css()
    light = dict(re.findall(r"--(\w+):(#[0-9a-fA-F]{6})", css.split("@media")[0]))
    dark = dict(re.findall(r"--(\w+):(#[0-9a-fA-F]{6})", css.split("@media")[1].split("}")[0]))
    return light, dark


class Contrast(unittest.TestCase):
    def test_page_text_pairs(self):
        for style in page_vars():
            self.assertEqual(set(style), {"fg", "bg", "mu", "hd", "card", "rule", "acc", "trk", "okb"})
            # body, muted, header cells and chips (hd), cards, accent wordmark / link / bad chips and numbers
            for fg, bg in [("fg", "bg"), ("mu", "bg"), ("fg", "hd"), ("mu", "hd"), ("fg", "card"), ("mu", "card"),
                           ("acc", "bg"), ("acc", "card"), ("acc", "hd")]:
                self.assertGreaterEqual(ratio(style[fg], style[bg]), 4.5, (fg, bg, style))

    def test_tile(self):
        css = report._css()
        tile = re.search(r"\.tile\{([^}]*)\}", css).group(1)
        halves = re.findall(r"#[0-9a-fA-F]{6}", re.search(r"linear-gradient\(([^)]*)\)", tile).group(1))
        fg = re.search(r"(?:^|;)color:(#[0-9a-fA-F]{6})", tile).group(1)
        pct = re.search(r"\.tile small\{[^}]*color:(#[0-9a-fA-F]{6})", css).group(1)
        for half in (halves[0], halves[-1]):
            self.assertGreaterEqual(ratio(fg, half), 4.5)
            self.assertGreaterEqual(ratio(pct, half), 4.5)

    def test_every_colour_in_the_page_is_known(self):
        page = report.build_report([{"file": "a.html", "verdict": "captcha"}, {"file": "b.html", "verdict": "ok"}])
        light, dark = page_vars()
        known = set(light.values()) | set(dark.values()) | {"#22262D", "#0E1013", "#1C2026", "#2A2F36", "#FAFAF7",
                                                            "#A3A8B0", "#E8590C"}
        self.assertEqual(set(re.findall(r"#[0-9a-fA-F]{6}\b", page)) - known, set())


if __name__ == "__main__":
    unittest.main()

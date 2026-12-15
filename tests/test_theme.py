import unittest

from recap import theme
from recap.config import LEAGUES_DIR, load_league


class ThemeTests(unittest.TestCase):
    def test_no_colors_means_turf_and_no_change(self):
        colors = theme.resolve(None)
        self.assertEqual(colors, theme.TURF)
        html = '<div style="background:#0F4A2C;color:#ff6a13">x</div>'
        self.assertEqual(theme.recolor(html, colors), html)

    def test_preset_and_override(self):
        colors = theme.resolve({"preset": "midnight", "hot": "#AABBCC"})
        self.assertEqual(colors["night"], theme.PRESETS["midnight"]["night"])
        self.assertEqual(colors["hot"], "#aabbcc")

    def test_swaps_each_color_once(self):
        colors = dict(theme.TURF, turf="#ff6a13", hot="#123456")  # new turf equals old hot
        out = theme.recolor("#0f4a2c #ff6a13", colors)
        self.assertEqual(out, "#ff6a13 #123456")

    def test_highlight_tint_follows_the_accent(self):
        colors = theme.resolve({"preset": "mfl"})
        out = theme.recolor("background:rgba(255,106,19,.16)", colors)
        self.assertEqual(out, "background:rgba(232,57,47,.16)")

    def test_typos_fail_loudly(self):
        with self.assertRaises(ValueError):
            theme.resolve({"preset": "nope"})
        with self.assertRaises(ValueError):
            theme.resolve({"hott": "#ffffff"})
        with self.assertRaises(ValueError):
            theme.resolve({"hot": "orange"})

    def test_league_files_load(self):
        for path in LEAGUES_DIR.glob("*.toml"):
            self.assertIn("hot", load_league(path).colors)

    def test_turf_pictures_unchanged(self):
        from recap import share
        share.set_colors(theme.TURF)
        self.assertEqual((share.NIGHT, share.HOT, share.YARD, share.RULE),
                         ((8, 48, 28), (255, 106, 19), (20, 66, 42), (40, 90, 62)))
        share.set_colors(theme.PRESETS["taproom"])
        self.assertEqual(share.HOT, (245, 166, 35))
        share.set_colors(None)


if __name__ == "__main__":
    unittest.main()

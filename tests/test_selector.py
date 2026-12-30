"""Tests for green_hptlc_selector.py.

Run them from the project folder with

    python -m unittest discover -s tests -v

Only the standard library is needed.
"""

import contextlib
import io
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import green_hptlc_selector as g  # noqa: E402

EXAMPLE = [("toluene", 5), ("etoac", 4), ("formic", 1)]


def run_cli(*args):
    """Run the command line and return what it printed."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        g.main(list(args))
    return out.getvalue()


class Database(unittest.TestCase):
    def test_keys_are_unique(self):
        self.assertEqual(len(g.SOLVENTS), len(g.SOLVENT_LIST))

    def test_scores_are_in_range(self):
        for s in g.SOLVENT_LIST:
            for score in (s.safety, s.health, s.env):
                if score is not None:
                    self.assertTrue(1 <= score <= 10, s.name)

    def test_every_solvent_has_ghs_labelling(self):
        self.assertEqual(set(g.GHS), set(g.SOLVENTS))
        for pictograms, signal in g.GHS.values():
            self.assertIn(signal, ("", "Warning", "Danger"))
            self.assertTrue(0 <= pictograms <= 9)

    def test_side_tables_only_name_known_solvents(self):
        self.assertLessEqual(set(g.ELUENT_STRENGTH), set(g.SOLVENTS))
        self.assertLessEqual(set(g.SWAPS), set(g.SOLVENTS))
        for swaps in g.SWAPS.values():
            for new, _ in swaps:
                self.assertIn(new, g.SOLVENTS)
        for plate in ("np", "rp"):
            for pair, third in g.TERNARY_SETS[plate]:
                for key in (*pair, third):
                    self.assertIsNotNone(g.SOLVENTS[key].polarity, key)

    def test_groups_are_snyder_groups(self):
        for s in g.SOLVENT_LIST:
            if s.group:
                self.assertIn(s.group, g.GROUP_NAMES, s.name)

    def test_a_swap_never_makes_the_ranking_worse(self):
        for old, swaps in g.SWAPS.items():
            for new, _ in swaps:
                self.assertLessEqual(g.RANKS[g.SOLVENTS[new].rank]["order"],
                                     g.RANKS[g.SOLVENTS[old].rank]["order"], f"{old} -> {new}")


class RankingRule(unittest.TestCase):
    def test_rule(self):
        self.assertEqual(g.chem21_default_rank(1, 1, 1), g.REC)
        self.assertEqual(g.chem21_default_rank(4, 4, 1), g.PROB)   # two yellow
        self.assertEqual(g.chem21_default_rank(7, 1, 1), g.PROB)   # one red
        self.assertEqual(g.chem21_default_rank(7, 7, 1), g.HAZ)    # two red
        self.assertEqual(g.chem21_default_rank(8, 1, 1), g.HAZ)    # one score of 8 or more

    def test_adjusted_solvents(self):
        adjusted = {s.key for s in g.SOLVENT_LIST if s.safety is not None and g.default_rank_of(s) != s.rank}
        self.assertEqual(adjusted, {"acetone", "methanol", "anisole", "acn", "dioxane", "tea",
                                    "ether", "chloroform", "benzene", "ccl4"})


class Assessment(unittest.TestCase):
    def test_worked_example(self):
        a = g.assess(EXAMPLE)
        self.assertEqual(a.score, 70)                          # 0.5*50 + 0.4*100 + 0.1*50
        self.assertAlmostEqual(a.polarity, (5 * 2.4 + 4 * 4.4) / 9)
        self.assertAlmostEqual(sum(c.fraction for c in a.components), 1)
        self.assertEqual(a.verdict_label, "Problematic share")

    def test_scale_does_not_matter(self):
        a, b = g.assess(EXAMPLE), g.assess([(k, p * 20) for k, p in EXAMPLE])
        self.assertEqual((a.score, a.verdict_label), (b.score, b.verdict_label))
        self.assertAlmostEqual(a.polarity, b.polarity)

    def test_duplicates_are_merged(self):
        a = g.assess([("etoac", 2), ("etoac", 2), ("heptane", 6)])
        self.assertEqual(len(a.components), 2)

    def test_worst_solvent_decides(self):
        self.assertEqual(g.assess([("etoac", 99), ("benzene", 1)]).verdict_rank, g.HH)
        self.assertEqual(g.assess([("hexane", 7), ("etoac", 3)]).verdict_rank, g.HAZ)
        self.assertEqual(g.assess([("ethanol", 7), ("water", 3)]).verdict_label, "Green")

    def test_empty_and_unknown_input(self):
        self.assertEqual(g.assess([]).total_parts, 0)
        self.assertEqual(g.assess([("water", 0), ("nonsense", 5)]).total_parts, 0)

    def test_immiscible_pair_is_flagged(self):
        flags = " ".join(text for _, text in g.assess([("heptane", 5), ("water", 5)]).flags)
        self.assertIn("do not mix", flags)


class EcoScale(unittest.TestCase):
    def test_point_tables(self):
        self.assertEqual([g.amount_points(x) for x in (0.5, 9.99, 10, 100, 100.1)], [1, 1, 2, 2, 3])
        self.assertEqual([g.waste_amount_points(x) for x in (0, 0.5, 1, 10, 10.1)], [0, 1, 3, 3, 5])
        self.assertEqual(g.hazard_points("water"), 0)
        self.assertEqual(g.hazard_points("dcm"), 1)        # 1 pictogram, Warning
        self.assertEqual(g.hazard_points("methanol"), 6)   # 3 pictograms, Danger

    def test_worked_example(self):
        # toluene 6 + ethyl acetate 4 + formic acid 6 = 16; waste 3 + 3 = 6
        e = g.eco_scale(EXAMPLE, 10)
        self.assertEqual((e.reagent_pp, e.waste_pp, e.total_pp, e.score), (16, 6, 22, 78))
        self.assertEqual(e.label, "Excellent green analysis")

    def test_settings_change_the_score(self):
        base = g.eco_scale(EXAMPLE, 10).score
        self.assertEqual(g.eco_scale(EXAMPLE, 10, waste_treatment="recycling").score, base + 3)
        self.assertEqual(g.eco_scale(EXAMPLE, 10, other_pp=10, energy_pp=1, occupational_pp=3).score, base - 14)

    def test_larger_volume_costs_more(self):
        self.assertLess(g.eco_scale(EXAMPLE, 200).score, g.eco_scale(EXAMPLE, 10).score)

    def test_labels_and_floor(self):
        self.assertEqual(g.eco_scale([("water", 1)], 10, other_pp=30).label, "Acceptable green analysis")
        e = g.eco_scale([("water", 1)], 10, other_pp=500)
        self.assertEqual((e.score, e.label), (0, "Inadequate green analysis"))


class Selectivity(unittest.TestCase):
    def test_profile(self):
        profile = g.selectivity_profile([("heptane", 7), ("etoac", 3)])
        self.assertAlmostEqual(profile[g.INERT], 0.7)
        self.assertAlmostEqual(profile["VI"], 0.3)
        self.assertAlmostEqual(sum(g.selectivity_profile(EXAMPLE).values()), 1)   # modifier left out

    def test_overlap(self):
        same = g.selectivity_overlap([("hexane", 7), ("etoac", 3)], [("heptane", 7), ("acetone", 3)])
        self.assertAlmostEqual(same, 1)
        self.assertAlmostEqual(g.selectivity_overlap([("ethanol", 1)], [("etoac", 1)]), 0)

    def test_unassigned_volume_never_matches(self):
        self.assertAlmostEqual(g.selectivity_overlap([("dmc", 1)], [("dmc", 1)]), 0)

    def test_swap_match(self):
        self.assertEqual(g.swap_match(g.SOLVENTS["hexane"], g.SOLVENTS["heptane"])[0], 100)
        same_group = g.swap_match(g.SOLVENTS["methanol"], g.SOLVENTS["ethanol"])[0]
        other_group = g.swap_match(g.SOLVENTS["chloroform"], g.SOLVENTS["etoac"])[0]
        self.assertGreater(same_group, other_group)
        self.assertIsNone(g.swap_match(g.SOLVENTS["tea"], g.SOLVENTS["ammonia"])[0])
        for old, swaps in g.SWAPS.items():
            for new, _ in swaps:
                for plate in ("np", "rp"):
                    points = g.swap_match(g.SOLVENTS[old], g.SOLVENTS[new], plate)[0]
                    self.assertTrue(points is None or 0 <= points <= 100)


class Suggestions(unittest.TestCase):
    def test_hexane_gets_heptane(self):
        swaps = g.suggest_swaps([("hexane", 7), ("etoac", 3)])
        self.assertEqual(swaps[0]["new"].key, "heptane")
        self.assertGreater(swaps[0]["after"], swaps[0]["before"])

    def test_two_solvent_blend_keeps_polarity(self):
        target, blends, _ = g.suggest_blends([("methanol", 7), ("water", 3)], "rp")
        self.assertAlmostEqual(target, 6.63)
        first = dict(blends[0]["mixture"])
        self.assertAlmostEqual(first["ethanol"], 60.5, delta=0.11)
        self.assertAlmostEqual(first["water"], 39.5, delta=0.11)

    def test_three_solvent_blends_keep_polarity(self):
        for label, plate, mix in g.PRESETS:
            target = g.assess(mix, plate).polarity
            for b in g.suggest_ternary(mix, plate):
                self.assertAlmostEqual(g.assess(b["mixture"], plate).polarity, target, delta=0.02, msg=label)
                self.assertAlmostEqual(sum(p for _, p in b["mixture"]), 100, delta=0.31, msg=label)
                self.assertGreaterEqual(min(p for _, p in b["mixture"]), 1.0, msg=label)

    def test_modifier_share_is_kept(self):
        for b in g.suggest_ternary(EXAMPLE, "np"):
            self.assertAlmostEqual(dict(b["mixture"])["formic"], 10.0)

    def test_blends_use_no_hazardous_solvent(self):
        for label, plate, mix in g.PRESETS:
            for b in g.suggest_blends(mix, plate)[1] + g.suggest_ternary(mix, plate):
                kept = {c.solvent.key for c in g.assess(mix, plate).components if c.solvent.modifier}
                for key, _ in b["mixture"]:
                    if key not in kept:
                        self.assertIn(g.SOLVENTS[key].rank, (g.REC, g.PROB), label)

    def test_all_options_are_complete(self):
        options, target, _ = g.all_options(EXAMPLE, "np")
        self.assertTrue(options)
        self.assertEqual({o["type"] for o in options},
                         {"Swap one solvent", "Same-polarity blend", "Three-solvent blend"})
        for o in options:
            for field in ("proposal", "before", "after", "result", "match", "why", "mixture", "rank"):
                self.assertIn(field, o)

    def test_basic_analyte_gets_no_acid(self):
        for s in g.suggest_starters("np", "pol", "base"):
            self.assertNotIn("acoh", dict(s["mixture"]))


class Reports(unittest.TestCase):
    def setUp(self):
        self.methods = [g.make_method("Old", [("hexane", 7), ("etoac", 3)]),
                        g.make_method("", [("methanol", 7), ("water", 3)], "rp", 20, 50)]

    def test_text_report(self):
        text = g.format_report(EXAMPLE, "np", 10, 200, baseline=([("hexane", 7), ("etoac", 3)], "np"))
        for expected in ("Green score  : 70 / 100", "Eco-Scale = 100 - 22 = 78", "Selectivity  :",
                         "Silica e0    :", "Compared with the baseline", "runs per year"):
            self.assertIn(expected, text)
        self.assertEqual(g.format_report([]), "No mobile phase entered yet.")

    def test_comparison(self):
        text = g.comparison_text(self.methods)
        self.assertIn("Old: n-Hexane", text)
        self.assertIn("Highest green score: no. 2", text)
        self.assertEqual(g.comparison_text([]), "No mobile phases to compare yet.")

    def test_methods_file_round_trip(self):
        self.assertEqual(g.methods_from_json(g.methods_to_json(self.methods)), self.methods)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "methods.json")
            g.save_methods(path, self.methods)
            self.assertEqual(g.load_methods(path), self.methods)

    def test_bad_methods_files_are_refused(self):
        for text in ("not json", "[]", '{"format": "other"}',
                     '{"format": "green-hptlc-methods", "methods": [{"mixture": [{"solvent": "x", "parts": 1}]}]}',
                     '{"format": "green-hptlc-methods", "methods": [{"plate": "zz", "mixture": []}]}'):
            with self.assertRaises(ValueError, msg=text):
                g.methods_from_json(text)

    def test_html_report(self):
        page = g.report_html(self.methods)
        self.assertTrue(page.startswith("<!DOCTYPE html>"))
        for expected in ("<h2>Comparison</h2>", "Analytical Eco-Scale", "Greener options", "n-Hexane"):
            self.assertIn(expected, page)
        self.assertEqual(page.count("<table>"), page.count("</table>"))
        self.assertIn("No mobile phase entered yet", g.report_html([]))

    def test_pdf_is_well_formed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "report.pdf")
            pages = g.text_to_pdf(g.full_text_report(self.methods) + "\n(brackets) and \\ backslash, P\u2032, \u2192", path)
            with open(path, "rb") as f:
                data = f.read()
        self.assertTrue(data.startswith(b"%PDF-1.4"))
        self.assertTrue(data.rstrip().endswith(b"%%EOF"))
        self.assertGreaterEqual(pages, 2)
        self.assertEqual(data.count(b"/Type /Page "), pages)
        # every entry of the cross-reference table points at the object it names
        xref = int(re.search(rb"startxref\n(\d+)", data).group(1))
        self.assertTrue(data[xref:].startswith(b"xref"))
        entries = re.findall(rb"(\d{10}) 00000 n ", data[xref:])
        for number, offset in enumerate(entries, start=1):
            self.assertTrue(data[int(offset):].startswith(f"{number} 0 obj".encode()), number)
        # every stream is as long as it says
        for match in re.finditer(rb"<< /Length (\d+) >>\nstream\n", data):
            end = match.end() + int(match.group(1))
            self.assertEqual(data[end:end + 10], b"\nendstream")

    def test_save_report_picks_the_format(self):
        with tempfile.TemporaryDirectory() as folder:
            starts = {"r.html": b"<!DOCTYPE html>", "r.pdf": b"%PDF-1.4", "r.txt": b"COMPARISON OF MOBILE PHASES"}
            for name, start in starts.items():
                path = os.path.join(folder, name)
                g.save_report(path, self.methods)
                with open(path, "rb") as f:
                    self.assertTrue(f.read().startswith(start), name)


class CommandLine(unittest.TestCase):
    def test_parse_mixture(self):
        self.assertEqual(g.parse_mixture("Toluene:5, ethyl acetate:4, HCOOH:1"),
                         [("toluene", 5.0), ("etoac", 4.0), ("formic", 1.0)])
        with self.assertRaises(ValueError):
            g.parse_mixture("unobtainium:1")

    def test_one_mixture(self):
        out = run_cli("--mix", "toluene:5, ethyl acetate:4, formic acid:1")
        self.assertIn("Green score  : 70 / 100", out)
        self.assertIn("[Three-solvent blend]", out)

    def test_several_mixtures_are_compared(self):
        out = run_cli("--mix", "hexane:7, ethyl acetate:3", "--mix", "heptane:7, ethyl acetate:3")
        self.assertIn("COMPARISON OF MOBILE PHASES", out)

    def test_eco_settings(self):
        out = run_cli("--mix", "ethanol:7, water:3", "--plate", "rp", "--waste", "recycling", "--other-pp", "5")
        self.assertIn("Other reagents (entered)                                  5", out)
        self.assertIn("recycled", out)

    def test_files(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = {k: os.path.join(folder, "out." + k) for k in ("html", "pdf", "json")}
            run_cli("--mix", "methanol:7, water:3", "--plate", "rp",
                    "--html", paths["html"], "--pdf", paths["pdf"], "--save", paths["json"])
            for path in paths.values():
                self.assertGreater(os.path.getsize(path), 100)
            self.assertIn("Methanol : water", run_cli("--load", paths["json"]))

    def test_list_and_selftest(self):
        self.assertEqual(len(run_cli("--list").strip().splitlines()), len(g.SOLVENT_LIST) + 1)
        self.assertIn("All self-tests passed.", run_cli("--selftest"))

    def test_bad_input_exits_with_a_message(self):
        for args in (["--mix", "unobtainium:1"], ["--load", os.path.join("no", "such", "file.json")]):
            with self.assertRaises(SystemExit) as caught:
                run_cli(*args)
            self.assertTrue(str(caught.exception.code))


class Window(unittest.TestCase):
    """Builds the window without showing it. Skipped where no screen exists."""

    def setUp(self):
        if not g.HAVE_TK:
            self.skipTest("this Python has no tkinter")
        try:
            self.root = g.tk.Tk()
        except g.tk.TclError as err:
            self.skipTest(f"no display: {err}")
        self.root.withdraw()
        self.app = g.App(self.root)
        self.root.update()

    def tearDown(self):
        self.root.destroy()

    def test_every_preset_fills_every_tab(self):
        for index in range(len(g.PRESETS)):
            self.app.preset_box.current(index)
            self.app.load_preset()
            self.root.update()
            self.assertTrue(self.app.report.get("1.0", "end").strip())
            self.assertIn("Eco-Scale", self.app.stats.cget("text"))

    def test_apply_option_and_undo(self):
        before = self.app.get_mixture()
        first = self.app.opt_tree.get_children()[0]
        self.app.opt_tree.selection_set(first)
        self.app.apply_option()
        self.assertNotEqual(self.app.get_mixture(), before)
        self.app.undo()
        self.assertEqual(self.app.get_mixture(), before)

    def test_compare_tab(self):
        self.app.add_method()
        self.app.set_mixture([("heptane", 7), ("etoac", 3)])
        self.app.method_name.set("Greener")
        self.app.add_method()
        rows = [self.app.cmp_tree.item(i, "values") for i in self.app.cmp_tree.get_children()]
        self.assertEqual([r[0] for r in rows], ["Method 1", "Greener"])
        self.app.cmp_tree.selection_set("0")
        self.app.load_method()
        self.assertEqual(self.app.get_mixture()[0][0], "toluene")
        self.app.remove_method()
        self.assertEqual(len(self.app.methods), 1)

    def test_odd_input_does_not_crash(self):
        self.app.other_pp.set("abc")
        self.app.volume.set("")
        self.app.set_mixture([("water", 0)])
        self.root.update()
        self.app.add_method()
        self.assertEqual(self.app.methods, [])


if __name__ == "__main__":
    unittest.main()

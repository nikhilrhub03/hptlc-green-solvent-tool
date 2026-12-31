"""Checks that the browser page (index.html) calculates what the Python tool calculates.

The page carries its own copy of the solvent tables and formulas, written in
JavaScript. These tests run that JavaScript with Node.js and compare the
results with green_hptlc_selector.py, so the two cannot drift apart unnoticed.

Run them from the project folder with

    python -m unittest discover -s tests -v

They are skipped when Node.js is not installed.
"""

import base64
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import green_hptlc_selector as g  # noqa: E402

NODE = shutil.which("node")
PAGE = os.path.join(ROOT, "index.html")

# Runs the page's script outside a browser and writes its results as JSON.
HARNESS = r"""
const fs = require("fs");
const [page, casesFile, resultFile] = process.argv.slice(2);
const html = fs.readFileSync(page, "utf8").replace(/\r\n/g, "\n");
const source = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const loaded = {exports: {}};
new Function("module", source)(loaded);
const T = loaded.exports;
const input = JSON.parse(fs.readFileSync(casesFile, "utf8"));

const rows = mixture => mixture.map(([s, p]) => ({s, p}));
const pairs = list => list.map(r => [r.s, r.p]);
const eco = o => ({waste: o.waste_treatment, energy: o.energy_pp, occupational: o.occupational_pp, other: o.other_pp});
const method = m => T.makeMethod(m.name, rows(m.mixture), m.plate, m.volume, m.runs);
const refused = text => { try { T.methodsFromJson(text); return ""; } catch (err) { return err.message; } };
const day = new Date(2026, 0, 2);

const result = {
  version: T.VERSION,
  solvents: T.LIST.map(o => [o.id, o.name, o.ab, o.s, o.h, o.e, o.cls, o.p, o.grp, o.bp, T.plain(o.note), !!o.mod]),
  points: Object.fromEntries(Object.entries(T.CLS).map(([k, v]) => [k, [v.label, v.w, v.order, v.colour]])),
  swaps: Object.fromEntries(Object.entries(T.SWAP).map(([k, list]) => [k, list.map(([to, why]) => [to, T.plain(why)])])),
  pairs: T.PAIRS, ternary: T.TERNARY, ratios: T.TERNARY_RATIOS, strength: T.E0, ghs: T.GHS,
  waste: Object.fromEntries(Object.entries(T.WASTE).map(([k, v]) => [k, [v.pp, v.label]])),
  presets: T.PRESETS.map(p => [p.label, p.plate, p.rows]),
  starters: input.starters.map(([plate, polarity, nature]) => T.startersFor(plate, polarity, nature).map(s => [pairs(s.rows), s.score, s.classic])),
  cases: input.cases.map(c => {
    const mix = rows(c.mixture), a = T.assess(mix, c.plate), e = T.ecoScale(mix, c.volume, eco(c.eco));
    const report = T.fullTextReport([method(c)], eco(c.eco));
    return {
      score: a.score, polarity: a.P, verdict: a.verdict ? a.verdict.label : "", flags: a.flags.map(f => [f.cls, T.plain(f.text)]),
      eco: e.score, penalty: e.total, name: T.mixName(mix),
      options: T.allOptions(mix, c.plate).options.map(o => [o.type, T.plain(o.proposal), o.before, o.after, o.result, o.match, T.plain(o.why), pairs(o.rows), o.rank]),
      report, html: T.reportHtml([method(c)], eco(c.eco), day),
      pdf: Buffer.from(T.textToPdf(report).bytes).toString("base64"),
    };
  }),
  groups: input.groups.map(group => ({
    text: T.fullTextReport(group.methods.map(method), eco(group.eco)),
    html: T.reportHtml(group.methods.map(method), eco(group.eco), day),
    json: T.methodsToJson(group.methods.map(method)),
    reread: T.methodsFromJson(group.python_json).map(m => [m.name, m.plate, m.volume, m.runs, pairs(m.rows)]),
  })),
  refused: input.bad_files.map(refused),
  wrapped: input.wrap.map(([text, width]) => T.wrap(text, width, "  ", "    ")),
  rounded: input.round.map(([x, d]) => T.pyFixed(x, d)),
};
fs.writeFileSync(resultFile, JSON.stringify(result));
"""

# The page writes the prime, the degree sign and the arrow; the Python tool writes plain characters.
PLAIN = [("ε°", "e0"), ("°C", "C"), ("&#x27;", "'"), ("-&gt;", "->")] + list(g.PDF_REPLACEMENTS.items())


def plain(text):
    for old, new in PLAIN:
        text = text.replace(old, new)
    return text


def make_cases():
    """The example mixtures, some awkward ones, and many random ones."""
    def case(mixture, plate="np", volume=10.0, runs=0, eco=None, name=""):
        return {"name": name, "mixture": [[k, p] for k, p in mixture], "plate": plate,
                "volume": volume, "runs": runs, "eco": eco or {}}

    cases = [case(mixture, plate) for _, plate, mixture in g.PRESETS]
    cases += [
        case([("hexane", 1), ("heptane", 1)]),                       # green score ends on an exact half
        case([("etoac", 2), ("etoac", 3), ("heptane", 5)]),          # the same solvent twice
        case([("water", 0), ("ethanol", 1)], "rp"),                  # a solvent with no volume
        case([("formic", 1), ("ammonia", 1)]),                       # modifiers only: no polarity
        case([("dmc", 3), ("methf", 1)]),                            # no Snyder values at all
        case([("heptane", 1), ("etoac", 1), ("anisole", 1)]),        # already a three-solvent blend
        case([("chloroform", 9), ("methanol", 1)], runs=250, volume=20.0),
        case([("ethanol", 1), ("acoh", 1), ("heptane", 1), ("water", 1), ("methanol", 1), ("ether", 1)]),
    ]
    rng = random.Random(2026)
    keys = [s.key for s in g.SOLVENT_LIST]
    parts = [0.5, 1, 1.5, 2, 3, 4, 5, 7, 9, 10, 13.5, 20, 50, 100]
    settings = [{}, {"waste_treatment": "recycling"}, {"waste_treatment": "passivation", "energy_pp": 2},
                {"waste_treatment": "degradation", "energy_pp": 1, "occupational_pp": 3, "other_pp": 4}]
    for _ in range(150):
        mixture = [(k, rng.choice(parts)) for k in rng.sample(keys, rng.randint(1, 5))]
        cases.append(case(mixture, rng.choice(["np", "rp"]), rng.choice([0.5, 1.0, 5.0, 10.0, 20.0, 100.0, 150.0]),
                          rng.choice([0, 0, 250]), rng.choice(settings)))
    return cases


def as_method(case):
    return g.make_method(case["name"], [tuple(x) for x in case["mixture"]], case["plate"], case["volume"], case["runs"])


def mixture_of(case):
    return [tuple(x) for x in case["mixture"]]


BAD_FILES = ["this is not json", "[]", '{"format": "something else"}',
             '{"format": "green-hptlc-methods", "methods": [{"mixture": [{"solvent": "unobtainium", "parts": 1}]}]}',
             '{"format": "green-hptlc-methods", "methods": [{"plate": "paper", "mixture": []}]}',
             '{"format": "green-hptlc-methods", "methods": [{"mixture": [{"solvent": "constructor", "parts": 1}]}]}']
WRAP = [["Non-polar and far safer. Slightly weaker, so add a little more of the polar solvent in a one-for-one swap.", 40],
        ["Two-solvent green blend calculated to match P' 3.3. Selectivity: inert diluent 26%, group VI 74%.", 31],
        ["      indented text keeps   its inner spaces when it is wrapped over several lines", 24],
        ["short", 80], ["", 80]]
ROUND = [[0.125, 2], [0.375, 2], [2.5, 0], [3.5, 0], [0.25, 1], [0.75, 1], [32.5, 0], [1.005, 2], [2.675, 2],
         [0.05, 1], [57.49999, 0], [100.0, 1], [0.0, 2]]


@unittest.skipUnless(NODE, "Node.js is not installed, so the browser page cannot be run")
class BrowserPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = make_cases()
        cls.groups = [{"methods": cls.cases[:5], "eco": {}},
                      {"methods": [dict(cls.cases[1], name="Original"), dict(cls.cases[0], name="Candidate <b> & 'quoted'")],
                       "eco": {"waste_treatment": "recycling", "other_pp": 6}},
                      {"methods": cls.cases[5:13], "eco": {"energy_pp": 1}}]
        for group in cls.groups:
            group["python_json"] = g.methods_to_json([as_method(c) for c in group["methods"]])
        cls.starters = [[plate, polarity, nature] for plate in g.PLATES for polarity in g.POLARITY_CHOICES
                        for nature in g.NATURE_CHOICES]
        with tempfile.TemporaryDirectory() as tmp:
            harness, cases, result = (os.path.join(tmp, n) for n in ("harness.js", "cases.json", "result.json"))
            with open(harness, "w", encoding="utf-8") as f:
                f.write(HARNESS)
            with open(cases, "w", encoding="utf-8") as f:
                json.dump({"cases": cls.cases, "groups": cls.groups, "starters": cls.starters,
                           "bad_files": BAD_FILES, "wrap": WRAP, "round": ROUND}, f)
            done = subprocess.run([NODE, harness, PAGE, cases, result], capture_output=True, text=True, encoding="utf-8")
            if done.returncode != 0:
                raise AssertionError("The page's script failed to run:\n" + done.stderr)
            with open(result, encoding="utf-8") as f:
                cls.page = json.load(f)

    def test_version(self):
        self.assertEqual(self.page["version"], g.__version__)

    def test_solvent_table(self):
        expected = [[s.key, s.name, s.short, s.safety, s.health, s.env, s.rank, s.polarity, s.group, s.bp, s.note, s.modifier]
                    for s in g.SOLVENT_LIST]
        self.assertEqual(self.page["solvents"], expected)

    def test_other_tables(self):
        page = self.page
        self.assertEqual(page["points"], {k: [v["label"], v["points"], v["order"], v["colour"]] for k, v in g.RANKS.items()})
        self.assertEqual(page["swaps"], {k: [list(x) for x in v] for k, v in g.SWAPS.items()})
        self.assertEqual(page["pairs"], {k: [list(x) for x in v] for k, v in g.BLEND_PAIRS.items()})
        self.assertEqual(page["ternary"], {k: [[list(pair), third] for pair, third in v] for k, v in g.TERNARY_SETS.items()})
        self.assertEqual(page["ratios"], [list(x) for x in g.TERNARY_RATIOS])
        self.assertEqual(page["strength"], g.ELUENT_STRENGTH)
        self.assertEqual(page["ghs"], {k: list(v) for k, v in g.GHS.items()})
        self.assertEqual(page["waste"], {k: [v, g.WASTE_LABELS[k]] for k, v in g.WASTE_TREATMENTS.items()})
        self.assertEqual(page["presets"], [[label, plate, [list(x) for x in mixture]] for label, plate, mixture in g.PRESETS])

    def test_starting_mobile_phases(self):
        for choice, got in zip(self.starters, self.page["starters"]):
            expected = [[[list(x) for x in s["mixture"]], s["score"], bool(s["note"])] for s in g.suggest_starters(*choice)]
            self.assertEqual(got, expected, choice)

    def test_assessment(self):
        for case, got in zip(self.cases, self.page["cases"]):
            mixture = mixture_of(case)
            a = g.assess(mixture, case["plate"])
            e = g.eco_scale(mixture, case["volume"], **case["eco"])
            with self.subTest(mixture=mixture):
                self.assertEqual(got["score"], a.score)
                self.assertEqual(got["verdict"], a.verdict_label if a.total_parts else "")
                self.assertEqual(got["flags"], [list(x) for x in a.flags])
                self.assertEqual((got["eco"], got["penalty"]), (e.score, e.total_pp))
                self.assertEqual(got["name"], g.mixture_name(mixture))
                if a.polarity is None:
                    self.assertIsNone(got["polarity"])
                else:
                    self.assertAlmostEqual(got["polarity"], a.polarity, places=12)

    def test_greener_options(self):
        count = 0
        for case, got in zip(self.cases, self.page["cases"]):
            options, _, _ = g.all_options(mixture_of(case), case["plate"])
            expected = [[o["type"], o["proposal"], o["before"], o["after"], o["result"], o["match"], o["why"],
                         [list(x) for x in o["mixture"]], o["rank"]] for o in options]
            self.assertEqual(got["options"], expected, case["mixture"])
            count += len(options)
        self.assertGreater(count, 300)      # the comparison is not empty

    def test_text_report(self):
        for case, got in zip(self.cases, self.page["cases"]):
            self.assertEqual(got["report"], g.full_text_report([as_method(case)], case["eco"]), case["mixture"])

    def test_pdf_report(self):
        for case, got in zip(self.cases[:30], self.page["cases"]):
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "report.pdf")
                g.text_to_pdf(g.full_text_report([as_method(case)], case["eco"]), path)
                with open(path, "rb") as f:
                    self.assertEqual(base64.b64decode(got["pdf"]), f.read(), case["mixture"])

    def assert_same_html(self, got, methods, eco):
        expected = re.sub(r"Written on \d{4}-\d\d-\d\d", "Written on 2026-01-02", g.report_html(methods, eco))
        self.assertEqual(plain(got), plain(expected))

    def test_html_report(self):
        for case, got in zip(self.cases[:40], self.page["cases"]):
            self.assert_same_html(got["html"], [as_method(case)], case["eco"])

    def test_comparison_of_methods(self):
        for group, got in zip(self.groups, self.page["groups"]):
            methods = [as_method(c) for c in group["methods"]]
            self.assertEqual(got["text"], g.full_text_report(methods, group["eco"]))
            self.assert_same_html(got["html"], methods, group["eco"])
        named = self.page["groups"][1]                 # a method name with characters that HTML treats specially
        self.assertIn("Candidate <b> & 'quoted': ", named["text"])
        self.assertNotIn("<b>", named["html"])

    def test_methods_file_goes_both_ways(self):
        for group, got in zip(self.groups, self.page["groups"]):
            methods = [as_method(c) for c in group["methods"]]
            self.assertEqual(g.methods_from_json(got["json"]), methods)             # written by the page, read by Python
            self.assertEqual(got["reread"], [[m["name"], m["plate"], m["volume"], m["runs"], [list(x) for x in m["mixture"]]]
                                             for m in methods])                       # written by Python, read by the page

    def test_bad_methods_files_are_refused(self):
        for text, message in zip(BAD_FILES, self.page["refused"]):
            self.assertTrue(message, text)

    def test_helpers(self):
        import textwrap
        for (text, width), got in zip(WRAP, self.page["wrapped"]):
            self.assertEqual(got, textwrap.wrap(text, width, initial_indent="  ", subsequent_indent="    "))
        for (x, d), got in zip(ROUND, self.page["rounded"]):
            self.assertEqual(got, f"{x:.{d}f}")


class PageFile(unittest.TestCase):
    """Checks of index.html that need no Node.js."""

    def setUp(self):
        with open(PAGE, encoding="utf-8") as f:
            self.html = f.read()

    def test_one_script_and_no_outside_code(self):
        self.assertEqual(self.html.count("<script"), 1)
        self.assertNotIn("<script src", self.html)

    def test_every_element_the_script_looks_up_exists(self):
        ids = set(re.findall(r'\bid="([\w-]+)"', self.html))
        wanted = set(re.findall(r'\$\("([\w-]+)"\)', self.html))
        self.assertTrue(wanted)
        self.assertEqual(wanted - ids, set())


if __name__ == "__main__":
    unittest.main()

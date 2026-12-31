# Green mobile phase selector for HPTLC

[![tests](https://github.com/nikhilrhub03/hptlc-green-solvent-tool/actions/workflows/tests.yml/badge.svg)](https://github.com/nikhilrhub03/hptlc-green-solvent-tool/actions/workflows/tests.yml)

A Python tool that helps choose greener solvents for the mobile phase in
high-performance thin-layer chromatography (HPTLC).

You enter the solvents and ratios of a mobile phase. The tool rates it with the
CHEM21 solvent guide and the Analytical Eco-Scale, estimates its polarity and
selectivity, flags hazardous solvents, and suggests greener solvents and blends
at the same polarity.

**Try it in the browser:** https://nikhilrhub03.github.io/hptlc-green-solvent-tool/
(nothing to install). The browser page and the Python tool below calculate the
same figures and write the same reports; the Python tool adds a desktop window
and a command line.

There is one code file: `green_hptlc_selector.py`. It needs Python 3.9 or newer
and nothing else.

## What it does

| Feature | Where to find it |
| --- | --- |
| CHEM21 ranking, green score and hazard flags for a mobile phase | main panel |
| Analytical Eco-Scale of the mobile phase and its waste | main panel, report |
| Polarity (Snyder P'), selectivity groups and strength on silica | main panel, report |
| Greener one-for-one swaps, each with a match figure | Greener options |
| Two-solvent and three-solvent green blends at the same polarity | Greener options |
| A starting mobile phase when you have no method yet | Start from the analyte |
| Side-by-side comparison of several mobile phases | Compare methods |
| Save mobile phases to a file and open them again | Compare methods |
| Report as PDF, HTML or text | Report and comparison |

## Run it in Visual Studio Code

1. **Install Python.** Download it from https://www.python.org/downloads/ and
   run the installer. On Windows, tick **Add python.exe to PATH** on the first
   screen before clicking Install.
2. **Install Visual Studio Code** from https://code.visualstudio.com/ if you do
   not have it.
3. **Add the Python extension.** Open VS Code, click the Extensions icon in the
   left bar (four squares), search for `Python` (publisher: Microsoft) and
   click Install.
4. **Get the files.** On the GitHub page click **Code > Download ZIP** and
   unzip it. In VS Code choose File > Open Folder and pick that folder.
5. **Open the code.** Click `green_hptlc_selector.py` in the file list on the
   left.
6. **Run it.** Click the triangle (Run Python File) at the top right. The tool
   opens in its own window after a few seconds.

If VS Code asks you to "Select Interpreter", pick the Python version you
installed in step 1.

## Run it in Visual Studio (Windows, the purple one)

1. Open the Visual Studio Installer, click Modify, tick the **Python
   development** workload and install it.
2. In Visual Studio choose File > Open > Folder and pick the folder.
3. Right-click `green_hptlc_selector.py` in Solution Explorer and choose
   **Set as Startup File**.
4. Press **Ctrl+F5** to run.

## Run it without any editor

Open a terminal (Command Prompt on Windows, Terminal on Mac) in the folder:

    python green_hptlc_selector.py

On a Mac, type `python3` in place of `python`.

## Text mode

The same calculations work without the window:

    python green_hptlc_selector.py --mix "toluene:5, ethyl acetate:4, formic acid:1"
    python green_hptlc_selector.py --mix "methanol:7, water:3" --plate rp --runs 200
    python green_hptlc_selector.py --list
    python green_hptlc_selector.py --selftest

Compare several mobile phases by giving `--mix` more than once:

    python green_hptlc_selector.py --mix "hexane:7, ethyl acetate:3" --mix "heptane:7, ethyl acetate:3"

Write the report to a file, and save the mobile phases for later:

    python green_hptlc_selector.py --mix "methanol:7, water:3" --plate rp --pdf report.pdf --html report.html
    python green_hptlc_selector.py --mix "hexane:7, ethyl acetate:3" --save methods.json
    python green_hptlc_selector.py --load methods.json

Eco-Scale settings (all optional):

| Option | Meaning | Default |
| --- | --- | --- |
| `--waste recycling`, `degradation`, `passivation` or `none` | what happens to the waste | `none` |
| `--energy-pp 0`, `1` or `2` | up to 0.1 kWh per sample, up to 1.5, more | `0` |
| `--occupational-pp 0` or `3` | closed process, or vapours reach the air | `0` |
| `--other-pp N` | penalty points of sample preparation, derivatisation and so on | `0` |

`--list` prints every solvent name the tool knows. `--selftest` checks that the
calculations give the expected answers. `--help` lists every option.

## If something goes wrong

| What you see | What to do |
| --- | --- |
| `python is not recognized` | Python is not on the PATH. Reinstall it and tick "Add python.exe to PATH", or type `py` in place of `python`. |
| `No module named tkinter` or "This Python has no tkinter" | On Windows, reinstall Python from python.org with the default options. On Linux, run `sudo apt install python3-tk`. Text mode works meanwhile. |
| The window looks odd or blank on a Mac | The Python that ships with macOS has an old window library. Install Python from python.org and select it in VS Code. |

## Using the window

1. Pick each solvent and type its parts by volume, or load an example.
2. Read the verdict, green score, Eco-Scale and flags on the right.
3. Open **Greener options**, select a row to read the reasoning, and click
   **Apply selected option**.
4. **Start from the analyte** suggests a first mobile phase when you have none.
5. **Polarity map** shows where every solvent sits by polarity and ranking.
6. **Report and comparison**: click **Set current mixture as baseline** on the
   original method, apply a greener option, and the report shows both side by
   side. Set the Eco-Scale waste treatment and extra penalty points here, then
   save the report as PDF, HTML or text.
7. **Compare methods**: click **Add current mixture** for each mobile phase you
   want to keep. The table shows them side by side. Save the list to a file,
   open it again later, or save a comparison report.

## How the code is organised

The file is in six parts, each marked with a banner comment.

| Part | What it holds | Key names |
| --- | --- | --- |
| 1. Solvent database | 31 solvents with CHEM21 scores, polarity, selectivity group, boiling point, silica strength, GHS labelling | `Solvent`, `SOLVENT_LIST`, `SWAPS`, `ELUENT_STRENGTH`, `GHS` |
| 2. CHEM21 ranking rule | Turns the three scores into a ranking | `chem21_default_rank` |
| 3. Assessment engine | Rates one mobile phase | `assess`, `eco_scale`, `selectivity_profile` |
| 4. Suggestion engine | Swaps, blends, starting points | `suggest_swaps`, `swap_match`, `suggest_blends`, `suggest_ternary`, `suggest_starters` |
| 5. Report and command line | Text, HTML and PDF reports, comparison, saved methods, self-test | `format_report`, `comparison_text`, `report_html`, `text_to_pdf`, `save_methods` |
| 6. Desktop window | The interface; it only displays results | `App` |

Other files:

| File | Purpose |
| --- | --- |
| `tests/test_selector.py` | 48 automatic tests of the calculations, reports, command line and window |
| `tests/test_browser_page.py` | 15 tests that run the browser page's code and compare it with the Python tool |
| `.github/workflows/tests.yml` | Runs the tests on GitHub after every push |
| `pyproject.toml` | Lets `pip` install the tool as the command `green-hptlc` |
| `index.html` | The browser version: one self-contained page with its own copy of the tables and formulas |
| `GITHUB-STEPS.md` | How this project was put on GitHub, step by step |

## The calculations

**Volume fraction.** For each solvent, fraction = its parts / total parts.

**CHEM21 ranking rule.** Each solvent has safety (S), health (H) and
environment (E) scores from 1 (best) to 10 (worst). Scores of 1 to 3 are green,
4 to 6 yellow, 7 to 10 red.

- one score of 8 or more, or two red scores: hazardous
- one red score, or two yellow scores: problematic
- anything else: recommended

The guide's authors changed a few rankings after discussion (chloroform became
highly hazardous, for example). The tool uses those final rankings and shows
where they differ from the rule.

**Green score (0 to 100).** Sum over the solvents of fraction x points, where
recommended = 100, problematic = 50, hazardous = 15, highly hazardous = 0.

Worked example, toluene : ethyl acetate : formic acid 5 : 4 : 1:
0.5 x 50 + 0.4 x 100 + 0.1 x 50 = 70.

**Verdict.** The worst solvent present decides, however small its share.

**Polarity.** P' of the mixture = sum of fraction x P' of each base solvent
(Snyder polarity index). Acid and base modifiers are left out.

Same example: (5 x 2.4 + 4 x 4.4) / 9 = 3.3.

**Analytical Eco-Scale (0 to 100).** A published metric (Gałuszka et al.,
2012). It starts at 100 and subtracts penalty points (PP):

- each solvent: amount points x hazard points
  - amount points: under 10 mL = 1, 10 to 100 mL = 2, above 100 mL = 3
  - hazard points: number of GHS hazard pictograms, x 1 for the signal word
    "Warning" and x 2 for "Danger"
- waste: none = 0, under 1 mL = 1, 1 to 10 mL = 3, above 10 mL = 5; plus
  recycling = 0, degradation = 1, passivation = 2, no treatment = 3
- energy, occupational hazard and other reagents, as you enter them

Above 75 is an excellent green analysis, above 50 acceptable, otherwise
inadequate.

Same example, 10 mL: toluene 1 x 6 + ethyl acetate 1 x 4 + formic acid 1 x 6 =
16, waste 3 + 3 = 6, total 22, Eco-Scale = 100 - 22 = 78.

**Selectivity profile.** The share of the base-solvent volume in each Snyder
selectivity group. Alkanes count as an inert diluent. Heptane : ethyl acetate
7 : 3 is 70% inert diluent and 30% group VI.

**Selectivity overlap** of two mixtures = sum over the groups of the smaller of
the two shares. 100% means the same groups in the same proportions.

**Match figure of a swap (0 to 100).** How closely the new solvent behaves like
the one it replaces:

- polarity: full marks at the same P', none at a difference of 2
- selectivity: full marks in the same Snyder group, none in a different one
- strength: full marks at the same silica e0, none at a difference of 0.3

weighted 50 : 30 : 20 on silica and 60 : 40 on RP-18. Hexane to heptane scores
100. Chloroform to ethyl acetate scores 48, because the group changes.

**Same-polarity blend.** For a weak solvent A and a strong solvent B, the
fraction x of B that reaches a target polarity is

    x = (target - P'(A)) / (P'(B) - P'(A))

Example: methanol : water 7 : 3 has P' = 6.63. For ethanol (4.3) and water
(10.2), x = (6.63 - 4.3) / (10.2 - 4.3) = 0.395, so ethanol : water 60.5 : 39.5.

**Three-solvent blend.** Two solvents A and B are held at a fixed ratio (1 : 1,
2 : 1 or 1 : 2) and their joint polarity P'(AB) is the volume-weighted mean.
The share t of the third solvent C is then

    t = (target - P'(AB)) / (P'(C) - P'(AB))

With three solvents the polarity can stay fixed while the A : B ratio changes
the selectivity.

## Check the tool yourself

    python -m unittest discover -s tests -v
    python green_hptlc_selector.py --selftest

GitHub runs the same checks after every push; the badge at the top of this
page shows the result. The tests of the browser page need Node.js
(https://nodejs.org); without it they are skipped.

To install it as a command (optional):

    pip install .
    green-hptlc --mix "toluene:5, ethyl acetate:4, formic acid:1"

## Limits to state when presenting it

- The solvent data were typed in from the published sources and have not been
  checked line by line against them. Check any value before citing it.
- The green score is a screening index defined in this tool, not a published
  metric. Report an established one alongside it.
- The Eco-Scale figure covers the mobile phase and its waste only. For a
  whole-method score, enter the penalty points of sample preparation and
  derivatisation as "other" points.
- The Eco-Scale counts hazard pictograms. It does not tell a suspected
  carcinogen from a flammable liquid, so chloroform : methanol 9 : 1 scores 84
  while the CHEM21 verdict is "highly hazardous". Read the two together.
- GHS labelling follows the EU harmonised classification. A supplier's safety
  data sheet can list more pictograms, which lowers the Eco-Scale.
- Silica e0 values differ a little between published tables, and only 16 of
  the 31 solvents have one here.
- The match and overlap figures are heuristics of this tool. Matching polarity
  matches eluent strength only roughly and does not match selectivity. Every
  suggestion has to be confirmed on a real plate.

## Sources

- D. Prat et al., "CHEM21 selection guide of classical- and less classical-
  solvents", Green Chem., 2016, 18, 288-296. doi:10.1039/C5GC01008J
- L. R. Snyder, "Classification of the solvent properties of common liquids",
  J. Chromatogr. Sci., 1978, 16, 223-234.
- A. Gałuszka, Z. M. Migaszewski, P. Konieczka, J. Namieśnik, "Analytical
  Eco-Scale for assessing the greenness of analytical procedures", TrAC Trends
  Anal. Chem., 2012, 37, 61-72. doi:10.1016/j.trac.2012.03.013
- L. R. Snyder, J. J. Kirkland, J. W. Dolan, "Introduction to Modern Liquid
  Chromatography", 3rd ed., Wiley, 2010 (solvent strength on silica).
- GHS labelling: EU CLP harmonised classification as listed by PubChem,
  https://pubchem.ncbi.nlm.nih.gov, retrieved 2026-12-30.

## Licence

MIT. See `LICENSE`.

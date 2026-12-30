# Green mobile phase selector for HPTLC

A Python tool that helps choose greener solvents for the mobile phase in
high-performance thin-layer chromatography (HPTLC).

You enter the solvents and ratios of a mobile phase. The tool rates it with the
CHEM21 solvent guide, estimates its polarity, flags hazardous solvents, and
suggests greener solvents and blends at the same polarity.

There is one code file: `green_hptlc_selector.py`. It needs Python only.
Nothing else has to be installed.

## Run it in Visual Studio Code

1. **Install Python.** Download it from https://www.python.org/downloads/ and
   run the installer. On Windows, tick **Add python.exe to PATH** on the first
   screen before clicking Install.
2. **Install Visual Studio Code** from https://code.visualstudio.com/ if you do
   not have it.
3. **Add the Python extension.** Open VS Code, click the Extensions icon in the
   left bar (four squares), search for `Python` (publisher: Microsoft) and
   click Install.
4. **Open the folder.** Unzip the files into a folder. In VS Code choose
   File > Open Folder and pick that folder.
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

`--list` prints every solvent name the tool knows. `--selftest` checks that the
calculations give the expected answers.

## If something goes wrong

| What you see | What to do |
| --- | --- |
| `python is not recognized` | Python is not on the PATH. Reinstall it and tick "Add python.exe to PATH", or type `py` in place of `python`. |
| `No module named tkinter` or "This Python has no tkinter" | On Windows, reinstall Python from python.org with the default options. On Linux, run `sudo apt install python3-tk`. Text mode works meanwhile. |
| The window looks odd or blank on a Mac | The Python that ships with macOS has an old window library. Install Python from python.org and select it in VS Code. |

## Using the window

1. Pick each solvent and type its parts by volume, or load an example.
2. Read the verdict, green score and flags on the right.
3. Open **Greener options**, select a row and click **Apply selected option**.
4. **Start from the analyte** suggests a first mobile phase when you have none.
5. **Polarity map** shows where every solvent sits by polarity and ranking.
6. **Report and comparison**: click **Set current mixture as baseline** on the
   original method, apply a greener option, and the report shows both side by
   side. Copy it or save it as a text file.

## How the code is organised

The file is in six parts, each marked with a banner comment.

| Part | What it holds | Key names |
| --- | --- | --- |
| 1. Solvent database | 31 solvents with CHEM21 scores, polarity, boiling point | `Solvent`, `SOLVENT_LIST`, `SWAPS` |
| 2. CHEM21 ranking rule | Turns the three scores into a ranking | `chem21_default_rank` |
| 3. Assessment engine | Rates one mobile phase | `assess` |
| 4. Suggestion engine | Swaps, same-polarity blends, starting points | `suggest_swaps`, `suggest_blends`, `suggest_starters` |
| 5. Report and command line | Text report, text mode, self-test | `format_report`, `self_test` |
| 6. Desktop window | The interface; it only displays results | `App` |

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

**Same-polarity blend.** For a weak solvent A and a strong solvent B, the
fraction x of B that reaches a target polarity is

    x = (target - P'(A)) / (P'(B) - P'(A))

Example: methanol : water 7 : 3 has P' = 6.63. For ethanol (4.3) and water
(10.2), x = (6.63 - 4.3) / (10.2 - 4.3) = 0.395, so ethanol : water 60.5 : 39.5.

## Limits to state when presenting it

- The solvent data were typed in from the published CHEM21 guide and have not
  been checked line by line against the paper. Check any value before citing it.
- The green score is a screening index defined in this tool, not a published
  metric. For a thesis or paper, report an established one (AGREE, GAPI or the
  Analytical Eco-Scale) alongside it.
- Matching polarity matches eluent strength only roughly and does not match
  selectivity. Every suggestion has to be confirmed on a real plate.

## Sources

- D. Prat et al., "CHEM21 selection guide of classical- and less classical-
  solvents", Green Chem., 2016, 18, 288-296. doi:10.1039/C5GC01008J
- L. R. Snyder, "Classification of the solvent properties of common liquids",
  J. Chromatogr. Sci., 1978, 16, 223-234.

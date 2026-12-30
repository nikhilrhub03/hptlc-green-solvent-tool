#!/usr/bin/env python3
"""
Green Mobile Phase Selector for HPTLC
=====================================

A decision-support tool for choosing greener solvents as the mobile phase in
high-performance thin-layer chromatography (HPTLC).

What it does
------------
1. Rates a mobile phase (solvents + volume ratios) for greenness, using the
   CHEM21 solvent selection guide.
2. Estimates the polarity of the mixture with the Snyder polarity index P'.
3. Flags hazardous solvents and practical problems (miscibility, drying).
4. Scores the mobile phase on the Analytical Eco-Scale, a published metric.
5. Describes the selectivity (Snyder groups) and the strength on silica.
6. Suggests greener single-solvent swaps and says how closely each one
   matches the solvent it replaces.
7. Builds greener two-solvent and three-solvent blends at the same polarity.
8. Suggests a starting mobile phase when no method exists yet.
9. Compares several mobile phases side by side, saves and reloads them, and
   writes the report as text, HTML or PDF.

How the program is organised
----------------------------
PART 1  Solvent database        (the data)
PART 2  CHEM21 ranking rule     (scores -> ranking)
PART 3  Assessment engine       (the calculations, incl. the Eco-Scale)
PART 4  Suggestion engine       (swaps, blends, starting points)
PART 5  Report and command line (text, HTML, PDF, saved methods)
PART 6  Desktop window          (tkinter interface)

How to run
----------
    python green_hptlc_selector.py                    open the window
    python green_hptlc_selector.py --mix "toluene:5, ethyl acetate:4, formic acid:1"
    python green_hptlc_selector.py --mix "hexane:7, ethyl acetate:3" --mix "heptane:7, ethyl acetate:3"
    python green_hptlc_selector.py --mix "methanol:7, water:3" --plate rp --pdf report.pdf
    python green_hptlc_selector.py --list             print the solvent table
    python green_hptlc_selector.py --selftest         check the calculations

Only the Python standard library is used. Nothing needs to be installed.

Sources
-------
CHEM21 guide : D. Prat et al., Green Chem., 2016, 18, 288-296.
               doi:10.1039/C5GC01008J
Polarity P'  : L. R. Snyder, J. Chromatogr. Sci., 1978, 16, 223-234.
Eco-Scale    : A. Galuszka et al., TrAC Trends Anal. Chem., 2012, 37, 61-72.
               doi:10.1016/j.trac.2012.03.013
Silica e0    : L. R. Snyder, J. J. Kirkland, J. W. Dolan, Introduction to
               Modern Liquid Chromatography, 3rd ed., Wiley, 2010.
GHS labels   : EU CLP harmonised classification as listed by PubChem
               (retrieved 2026-12-30).

Important limits
----------------
* The solvent data were typed in from the published sources. Check any value
  against the original before citing it.
* The "green score" is a screening index defined in this program. It is not a
  published metric. The Analytical Eco-Scale is published, but the figure
  given here covers the mobile phase and its waste only: add the penalty
  points of sample preparation and derivatisation for a whole-method score.
* The "match" figures are heuristics of this program. Matching P' matches
  eluent strength only roughly. Every suggestion must be confirmed on a real
  plate.
"""

from __future__ import annotations

import argparse
import csv
import datetime
import html
import json
import sys
import textwrap
from dataclasses import dataclass, field

__version__ = "2.0.0"

try:  # the window is optional; the calculations work without it
    import tkinter as tk
    import tkinter.font as tkfont
    from tkinter import filedialog, ttk
    HAVE_TK = True
except Exception:  # pragma: no cover
    HAVE_TK = False


# =============================================================================
# PART 1  SOLVENT DATABASE
# =============================================================================

# CHEM21 ranking classes, from best to worst.
REC, PROB, UNR, HAZ, HH = "rec", "prob", "unr", "haz", "hh"

# For every class: the label shown to the user and the points it earns in the
# green score (see PART 3). "Not ranked" is treated like "problematic".
RANKS = {
    REC:  {"label": "Recommended",      "points": 100, "order": 0, "colour": "#1b7a43"},
    PROB: {"label": "Problematic",      "points": 50,  "order": 1, "colour": "#946200"},
    UNR:  {"label": "Not ranked",       "points": 50,  "order": 2, "colour": "#637269"},
    HAZ:  {"label": "Hazardous",        "points": 15,  "order": 3, "colour": "#bf4410"},
    HH:   {"label": "Highly hazardous", "points": 0,   "order": 4, "colour": "#a1123a"},
}


@dataclass(frozen=True)
class Solvent:
    """One solvent and the properties the tool needs.

    safety, health, env : CHEM21 scores, 1 (best) to 10 (worst); None if unranked
    rank                : final CHEM21 ranking ("after discussion")
    polarity            : Snyder polarity index P' (None if no value exists)
    group               : Snyder selectivity group (I to VIII); same group means
                          similar selectivity
    bp                  : boiling point in degrees Celsius
    modifier            : True for acids/bases added in small amounts to stop
                          tailing; these are left out of the polarity estimate
    """
    key: str
    name: str
    short: str
    safety: int | None
    health: int | None
    env: int | None
    rank: str
    polarity: float | None
    group: str
    bp: int | None
    note: str
    modifier: bool = False


SOLVENT_LIST = [
    # ---- recommended --------------------------------------------------------
    Solvent("water", "Water", "Water", 1, 1, 1, REC, 10.2, "VIII", 100,
            "The greenest solvent there is. On silica it is a very strong eluent, so keep its share small."),
    Solvent("ethanol", "Ethanol", "EtOH", 4, 3, 3, REC, 4.3, "II", 78,
            "Bio-based, and the usual replacement for methanol and acetonitrile."),
    Solvent("ipa", "Isopropanol", "IPA", 4, 3, 3, REC, 3.9, "II", 82,
            "A little weaker than ethanol and more viscous, so development is slower."),
    Solvent("butanol", "n-Butanol", "n-BuOH", 3, 4, 3, REC, 3.9, "II", 118,
            "Base of the classic butanol, acetic acid, water system for very polar analytes. Slow to dry."),
    Solvent("etoac", "Ethyl acetate", "EtOAc", 5, 3, 3, REC, 4.4, "VI", 77,
            "Workhorse mid-polar solvent and the first choice for replacing chlorinated solvents."),
    Solvent("buoac", "n-Butyl acetate", "BuOAc", 4, 2, 3, REC, 4.0, "VI", 126,
            "Less volatile than ethyl acetate, so the chamber composition stays steadier."),
    Solvent("acetone", "Acetone", "Acetone", 5, 3, 5, REC, 5.1, "VI", 56,
            "Recommended after discussion. Absorbs UV below about 330 nm, so dry the plate fully before scanning."),
    Solvent("mek", "Methyl ethyl ketone", "MEK", 5, 3, 3, REC, 4.7, "VI", 80,
            "Behaves like acetone with slightly lower polarity and volatility."),
    Solvent("methanol", "Methanol", "MeOH", 4, 7, 5, REC, 5.1, "II", 65,
            "Recommended after discussion, but its health score is 7: it is toxic. Prefer ethanol when it gives the same separation."),
    Solvent("anisole", "Anisole", "Anisole", 4, 1, 5, REC, 3.8, "VII", 154,
            "Aromatic like toluene with a far better health score. High boiling point, so dry plates for longer."),
    Solvent("dmc", "Dimethyl carbonate", "DMC", 4, 1, 3, REC, None, "", 90,
            "Green ester-type solvent worth screening. No Snyder value, so it is left out of the polarity estimate."),
    # ---- problematic --------------------------------------------------------
    Solvent("heptane", "n-Heptane", "Heptane", 6, 2, 7, PROB, 0.1, "", 98,
            "The practical replacement for n-hexane. CHEM21 ranks no alkane as recommended, so keep its share as low as the separation allows."),
    Solvent("cyclohexane", "Cyclohexane", "CyHex", 6, 3, 7, PROB, 0.2, "", 81,
            "Comparable to heptane in strength and in ranking."),
    Solvent("toluene", "Toluene", "Toluene", 5, 6, 3, PROB, 2.4, "VII", 111,
            "Suspected of harming the unborn child. Very common in HPTLC of plant extracts."),
    Solvent("thf", "Tetrahydrofuran", "THF", 6, 7, 5, PROB, 4.0, "III", 66,
            "Forms peroxides and is a suspected carcinogen."),
    Solvent("methf", "2-Methyltetrahydrofuran", "2-MeTHF", 6, 5, 3, PROB, None, "", 80,
            "Bio-based alternative to THF and diethyl ether. Still forms peroxides."),
    Solvent("cpme", "Cyclopentyl methyl ether", "CPME", 7, 2, 5, PROB, None, "", 106,
            "An ether that forms peroxides only slowly."),
    Solvent("acn", "Acetonitrile", "ACN", 4, 3, 3, PROB, 5.8, "VI", 82,
            "Scores well, but ranked problematic after discussion because its waste is hard to treat."),
    Solvent("acoh", "Acetic acid", "AcOH", 3, 7, 3, PROB, 6.0, "IV", 118,
            "Acid modifier against tailing of acidic analytes. Corrosive; about 1% is usually enough.", True),
    Solvent("formic", "Formic acid", "HCOOH", 3, 7, 3, PROB, None, "", 101,
            "Acid modifier. Corrosive; about 1% is usually enough.", True),
    Solvent("etlac", "Ethyl lactate", "Et lactate", 3, 4, 5, PROB, None, "", 154,
            "Bio-based. Its high boiling point makes plate drying slow."),
    # ---- not ranked by CHEM21 ------------------------------------------------
    Solvent("ammonia", "Ammonia solution 25%", "NH3 aq", None, None, None, UNR, None, "", None,
            "Basic modifier against tailing of basic analytes. CHEM21 does not rank it; scored here as problematic because it is corrosive and toxic to aquatic life.", True),
    # ---- hazardous ----------------------------------------------------------
    Solvent("hexane", "n-Hexane", "Hexane", 8, 7, 7, HAZ, 0.1, "", 69,
            "Neurotoxic. Heptane behaves almost identically on silica."),
    Solvent("dcm", "Dichloromethane", "DCM", 1, 7, 7, HAZ, 3.1, "V", 40,
            "Suspected carcinogen. Boils at 40 C, so the chamber composition drifts."),
    Solvent("mtbe", "Methyl tert-butyl ether", "MTBE", 8, 3, 5, HAZ, 2.5, "I", 55,
            "Highly flammable and persistent in groundwater."),
    Solvent("dioxane", "1,4-Dioxane", "Dioxane", 7, 6, 3, HAZ, 4.8, "VI", 101,
            "Suspected carcinogen that forms peroxides. Hazardous after discussion."),
    Solvent("tea", "Triethylamine", "TEA", 6, 7, 3, HAZ, 1.9, "I", 89,
            "Basic modifier. Corrosive and toxic; ranked hazardous after discussion.", True),
    # ---- highly hazardous ---------------------------------------------------
    Solvent("ether", "Diethyl ether", "Et2O", 10, 3, 7, HH, 2.8, "I", 35,
            "Extremely flammable and forms explosive peroxides."),
    Solvent("chloroform", "Chloroform", "CHCl3", 2, 7, 5, HH, 4.1, "VIII", 61,
            "Suspected carcinogen. Ranked highly hazardous after discussion."),
    Solvent("benzene", "Benzene", "Benzene", 6, 10, 3, HH, 2.7, "VII", 80,
            "Known human carcinogen. It should not be used."),
    Solvent("ccl4", "Carbon tetrachloride", "CCl4", 2, 7, 10, HH, 1.6, "", 77,
            "Ozone-depleting and toxic to the liver. Banned for routine use."),
]

SOLVENTS = {s.key: s for s in SOLVENT_LIST}
NAME_TO_KEY = {s.name: s.key for s in SOLVENT_LIST}

# Greener replacements: hazardous solvent -> [(replacement, reason), ...]
SWAPS = {
    "hexane": [("heptane", "Same strength on silica without the neurotoxicity. Usually a direct one-for-one swap.")],
    "ccl4": [("heptane", "Non-polar and far safer. Slightly weaker, so add a little more of the polar solvent.")],
    "chloroform": [("etoac", "Close in polarity (P' 4.4 against 4.1) but from a different selectivity group, so re-check the band order.")],
    "dcm": [("etoac", "Stronger than dichloromethane (P' 4.4 against 3.1). Dilute it with heptane, or use a matched blend.")],
    "benzene": [("anisole", "Same aromatic selectivity group (VII), with a health score of 1 against 10."),
                ("toluene", "Closest behaviour. Still problematic, but no longer a known carcinogen.")],
    "toluene": [("anisole", "Same aromatic selectivity group (VII), health score 1 against 6. More polar (P' 3.8), so cut the polar partner a little. Dry plates longer.")],
    "ether": [("etoac", "Recommended and non-peroxide-forming. Stronger than ether, so dilute with heptane."),
              ("methf", "Closest ether behaviour with a much better safety score.")],
    "mtbe": [("etoac", "Recommended solvent of moderate polarity. Stronger, so dilute with heptane."),
             ("methf", "Bio-based ether with a lower safety score.")],
    "thf": [("etoac", "Similar polarity (P' 4.4 against 4.0) and no peroxides."),
            ("methf", "Bio-based ether with better health and environment scores.")],
    "dioxane": [("acetone", "Same selectivity group (VI) and similar polarity."),
                ("mek", "Same selectivity group (VI), closest in polarity (P' 4.7 against 4.8).")],
    "methanol": [("ethanol", "Same selectivity group (II), health score 3 against 7. A little weaker on silica, so you may need slightly more."),
                 ("ipa", "Same group, weaker still. Useful when ethanol moves bands too far.")],
    "acn": [("ethanol", "The standard green replacement, in normal and reversed phase."),
            ("acetone", "Same selectivity group (VI). Mind its UV absorbance when scanning.")],
    "tea": [("ammonia", "The usual basic modifier, effective at 0.5 to 1%. Not ranked by CHEM21.")],
}

# Green solvent pairs (weak, strong) used to rebuild a mixture at a target P'.
# Heptane with an alcohol is left out on purpose: on silica, alcohols elute far
# more strongly than their P' suggests, so a P' match would mislead.
BLEND_PAIRS = {
    "np": [("heptane", "etoac"), ("heptane", "acetone"), ("etoac", "acetone"),
           ("ethanol", "water"), ("acetone", "water")],
    "rp": [("ethanol", "water"), ("acetone", "water"), ("ipa", "water")],
}

# Starting mobile phases by plate type and analyte polarity.
STARTERS = {
    "np": {
        "lip": [[("heptane", 80), ("etoac", 20)], [("heptane", 85), ("acetone", 15)]],
        "mid": [[("heptane", 50), ("etoac", 50)], [("etoac", 90), ("ethanol", 10)]],
        "pol": [[("etoac", 70), ("ethanol", 20), ("water", 10)],
                [("butanol", 4), ("acoh", 1), ("water", 1)]],
    },
    "rp": {
        "lip": [[("ethanol", 90), ("water", 10)], [("acetone", 90), ("water", 10)]],
        "mid": [[("ethanol", 70), ("water", 30)], [("acetone", 70), ("water", 30)]],
        "pol": [[("ethanol", 40), ("water", 60)], [("ipa", 30), ("water", 70)]],
    },
}

# Example mobile phases: (label, plate, mixture)
PRESETS = [
    ("Toluene : ethyl acetate : formic acid 5:4:1", "np", [("toluene", 5), ("etoac", 4), ("formic", 1)]),
    ("Chloroform : methanol 9:1", "np", [("chloroform", 9), ("methanol", 1)]),
    ("n-Hexane : ethyl acetate 7:3", "np", [("hexane", 7), ("etoac", 3)]),
    ("Ethyl acetate : methanol : water 100:13.5:10", "np", [("etoac", 100), ("methanol", 13.5), ("water", 10)]),
    ("Methanol : water 7:3 on RP-18", "rp", [("methanol", 7), ("water", 3)]),
]

PLATES = {"np": "silica gel 60 F254 (normal phase)", "rp": "RP-18 F254s (reversed phase)"}
POLARITY_CHOICES = {"lip": "Lipophilic, log P above 3", "mid": "Intermediate, log P 1 to 3", "pol": "Polar, log P below 1"}
NATURE_CHOICES = {"neutral": "Neutral", "acid": "Acidic", "base": "Basic"}
ALKANES = ("heptane", "hexane", "cyclohexane")

# Snyder selectivity groups: solvents in one group interact with analytes in a
# similar way, so swapping inside a group changes the band order least.
GROUP_NAMES = {
    "I": "ethers and amines (proton acceptors)",
    "II": "alcohols (proton donors and acceptors)",
    "III": "tetrahydrofuran, amides, sulfoxides",
    "IV": "acetic acid, glycols",
    "V": "dichloromethane, dichloroethane",
    "VI": "esters, ketones, nitriles, dioxane",
    "VII": "aromatics",
    "VIII": "water, chloroform (strong proton donors)",
}
INERT = "inert"   # alkanes and carbon tetrachloride: diluents with no group

# Solvent strength on bare silica, Snyder's e0 (0 = n-alkane; higher = stronger
# eluent). Only solvents with a commonly tabulated silica value are listed.
# Published tables differ slightly; these follow Snyder, Kirkland and Dolan.
ELUENT_STRENGTH = {
    "heptane": 0.00, "hexane": 0.00, "ccl4": 0.11, "toluene": 0.22, "benzene": 0.25,
    "chloroform": 0.26, "dcm": 0.30, "ether": 0.43, "mtbe": 0.48, "etoac": 0.48,
    "dioxane": 0.51, "acn": 0.52, "thf": 0.53, "acetone": 0.53, "ipa": 0.60,
    "methanol": 0.70,
}

# GHS hazard labelling for the Analytical Eco-Scale:
#     solvent -> (number of hazard pictograms, signal word)
# EU CLP harmonised classification as listed by PubChem, retrieved 2026-12-30.
# Anisole, 2-MeTHF and CPME have no harmonised entry; theirs is the ECHA
# notification summary. Supplier safety data sheets can differ: check yours.
GHS = {
    "water": (0, ""), "ethanol": (1, "Danger"), "ipa": (2, "Danger"), "butanol": (3, "Danger"),
    "etoac": (2, "Danger"), "buoac": (2, "Warning"), "acetone": (2, "Danger"), "mek": (2, "Danger"),
    "methanol": (3, "Danger"), "anisole": (2, "Warning"), "dmc": (1, "Danger"),
    "heptane": (4, "Danger"), "cyclohexane": (4, "Danger"), "toluene": (3, "Danger"),
    "thf": (3, "Danger"), "methf": (3, "Danger"), "cpme": (2, "Danger"), "acn": (2, "Danger"),
    "acoh": (2, "Danger"), "formic": (3, "Danger"), "etlac": (3, "Danger"), "ammonia": (2, "Danger"),
    "hexane": (4, "Danger"), "dcm": (1, "Warning"), "mtbe": (2, "Danger"), "dioxane": (3, "Danger"),
    "tea": (3, "Danger"), "ether": (2, "Danger"), "chloroform": (2, "Danger"),
    "benzene": (3, "Danger"), "ccl4": (2, "Danger"),
}

# Analytical Eco-Scale penalty points for what happens to the waste.
WASTE_TREATMENTS = {"recycling": 0, "degradation": 1, "passivation": 2, "none": 3}
WASTE_LABELS = {"recycling": "Recycled", "degradation": "Degraded", "passivation": "Passivated",
                "none": "No treatment"}

# Green solvent sets for three-solvent blends: (the two solvents kept at a
# fixed ratio, the solvent whose share is solved for). On silica the third is
# the heptane diluent; on RP-18 it is water. The two fixed solvents come from
# different selectivity groups where possible, so a blend can change the band
# order at the same polarity.
TERNARY_SETS = {
    "np": [(("etoac", "anisole"), "heptane"), (("acetone", "anisole"), "heptane"),
           (("etoac", "acetone"), "heptane")],
    "rp": [(("ethanol", "acetone"), "water"), (("ethanol", "ipa"), "water"),
           (("acetone", "ipa"), "water")],
}
TERNARY_RATIOS = ((1, 1), (2, 1), (1, 2))


# =============================================================================
# PART 2  CHEM21 RANKING RULE
# =============================================================================

def chem21_default_rank(safety: int, health: int, env: int) -> str:
    """Turn the three CHEM21 scores into the guide's default ranking.

    CHEM21 colours each score: 1-3 green, 4-6 yellow, 7-10 red. Then:
        one score of 8 or more, or two red scores -> hazardous
        one red score (a 7), or two yellow scores -> problematic
        anything else                             -> recommended

    The guide's authors then adjusted a few solvents "after discussion"
    (for example chloroform was moved to highly hazardous). The database in
    PART 1 stores those final rankings; this function shows where they came
    from and lets the program point out every solvent that was adjusted.
    """
    scores = (safety, health, env)
    red = sum(1 for x in scores if x >= 7)
    yellow = sum(1 for x in scores if 4 <= x <= 6)
    if max(scores) >= 8 or red >= 2:
        return HAZ
    if red == 1 or yellow >= 2:
        return PROB
    return REC


def default_rank_of(solvent: Solvent) -> str:
    """Default ranking of a solvent, or 'not ranked' if it has no scores."""
    if solvent.safety is None:
        return UNR
    return chem21_default_rank(solvent.safety, solvent.health, solvent.env)


# =============================================================================
# PART 3  ASSESSMENT ENGINE
# =============================================================================
# A mixture is a list of (solvent_key, parts_by_volume), e.g.
#     [("toluene", 5), ("etoac", 4), ("formic", 1)]

@dataclass
class Component:
    solvent: Solvent
    parts: float
    fraction: float = 0.0  # share of the total volume, 0 to 1


@dataclass
class Assessment:
    components: list = field(default_factory=list)
    total_parts: float = 0.0
    score: int | None = None                 # green score, 0 to 100
    rank_fractions: dict = field(default_factory=dict)  # share of volume per rank
    safety: float | None = None              # volume-weighted mean scores
    health: float | None = None
    env: float | None = None
    polarity: float | None = None            # mixture P'
    polarity_excluded: list = field(default_factory=list)
    verdict_rank: str = REC
    verdict_label: str = ""
    verdict_text: str = ""
    flags: list = field(default_factory=list)  # (rank used as severity, text)


def fmt(x: float) -> str:
    """Format a number with at most one decimal: 5.0 -> '5', 13.5 -> '13.5'."""
    return f"{x:.1f}".rstrip("0").rstrip(".")


def lower_first(name: str) -> str:
    """'Ethyl acetate' -> 'ethyl acetate'; 'n-Hexane' stays as it is."""
    return name if name.startswith("n-") else name[0].lower() + name[1:]


def mixture_name(mixture) -> str:
    """Conventional name: 'Toluene : ethyl acetate : formic acid (5 : 4 : 1, v/v)'."""
    live = [(SOLVENTS[k], p) for k, p in mixture if k in SOLVENTS and p > 0]
    if not live:
        return ""
    names = " : ".join(s.name if i == 0 else lower_first(s.name) for i, (s, _) in enumerate(live))
    if len(live) == 1:
        return names
    return f"{names} ({' : '.join(fmt(p) for _, p in live)}, v/v)"


def assess(mixture, plate: str = "np") -> Assessment:
    """Rate one mobile phase. This is the core calculation of the tool."""
    # Step 1: merge duplicate solvents and work out volume fractions.
    merged: dict[str, Component] = {}
    for key, parts in mixture:
        if key not in SOLVENTS or parts <= 0:
            continue
        if key in merged:
            merged[key].parts += parts
        else:
            merged[key] = Component(SOLVENTS[key], parts)
    a = Assessment(components=list(merged.values()))
    a.total_parts = sum(c.parts for c in a.components)
    a.rank_fractions = {r: 0.0 for r in RANKS}
    if a.total_parts == 0:
        return a
    for c in a.components:
        c.fraction = c.parts / a.total_parts

    # Step 2: volume-weighted sums.
    #   green score = sum( fraction x points of the solvent's CHEM21 rank )
    #   mean S/H/E  = sum( fraction x score ) over solvents that have scores
    #   P'          = sum( fraction x P' ) over base solvents (no modifiers)
    score = 0.0
    w_she = s_sum = h_sum = e_sum = 0.0
    w_pol = p_sum = 0.0
    for c in a.components:
        s = c.solvent
        a.rank_fractions[s.rank] += c.fraction
        score += c.fraction * RANKS[s.rank]["points"]
        if s.safety is not None:
            w_she += c.fraction
            s_sum += c.fraction * s.safety
            h_sum += c.fraction * s.health
            e_sum += c.fraction * s.env
        if s.polarity is not None and not s.modifier:
            w_pol += c.fraction
            p_sum += c.fraction * s.polarity
        else:
            a.polarity_excluded.append(s.name)
    a.score = round(score)
    if w_she:
        a.safety, a.health, a.env = s_sum / w_she, h_sum / w_she, e_sum / w_she
    if w_pol:
        a.polarity = p_sum / w_pol

    # Step 3: verdict. The worst solvent present decides, however small its share.
    soft = a.rank_fractions[PROB] + a.rank_fractions[UNR]
    if a.rank_fractions[HH] > 0:
        a.verdict_rank, a.verdict_label = HH, "Highly hazardous"
        a.verdict_text = "Contains a highly hazardous solvent. Replace it before anything else."
    elif a.rank_fractions[HAZ] > 0:
        a.verdict_rank, a.verdict_label = HAZ, "Hazardous"
        a.verdict_text = "Contains a hazardous solvent. A greener swap is available."
    elif soft > 0.105:
        a.verdict_rank, a.verdict_label = PROB, "Problematic share"
        a.verdict_text = "No hazardous solvent, but more than a tenth of the volume is ranked problematic."
    elif soft > 0:
        a.verdict_rank, a.verdict_label = REC, "Nearly green"
        a.verdict_text = "Recommended solvents, with a small problematic share from the modifier."
    else:
        a.verdict_rank, a.verdict_label = REC, "Green"
        a.verdict_text = "Every component is a CHEM21 recommended solvent."

    # Step 4: flags, worst solvent first.
    def pct(f):
        return (fmt(f * 100) if f * 100 < 10 else str(round(f * 100))) + "%"

    for c in sorted(a.components, key=lambda c: -RANKS[c.solvent.rank]["order"]):
        s = c.solvent
        if s.rank in (HH, HAZ):
            a.flags.append((s.rank, f"{s.name} is ranked {RANKS[s.rank]['label'].lower()} ({pct(c.fraction)} of the volume). {s.note}"))
        elif s.rank in (PROB, UNR):
            a.flags.append((PROB if c.fraction > 0.105 else UNR, f"{s.name}, {pct(c.fraction)}. {s.note}"))
        elif s.key == "methanol":
            a.flags.append((PROB, f"Methanol, {pct(c.fraction)}. {s.note}"))

    alkanes = [SOLVENTS[k].name for k in ALKANES if k in merged]
    if alkanes and "water" in merged:
        a.flags.append((PROB, f"{' and '.join(alkanes)} and water do not mix. Expect two layers unless a co-solvent such as ethanol or acetone makes up most of the rest."))
    if alkanes and "methanol" in merged:
        a.flags.append((UNR, f"Methanol is only partly miscible with {lower_first(' and '.join(alkanes))}. Check that the mixture is one clear phase."))
    for c in a.components:
        s = c.solvent
        if s.bp is not None and s.bp > 140 and c.fraction > 0.05:
            a.flags.append((UNR, f"{s.name} boils at {s.bp} C. Allow extra drying time before derivatisation or scanning."))
        if s.bp is not None and s.bp < 45 and s.rank not in (HH, HAZ):
            a.flags.append((UNR, f"{s.name} boils at {s.bp} C, so the composition drifts as it evaporates."))
    if plate == "rp" and "water" in merged and merged["water"].fraction > 0.405:
        a.flags.append((UNR, "Above about 40% water, standard RP-18 layers wet poorly. Use water-wettable RP-18 W plates."))
    if len(a.components) > 4:
        a.flags.append((UNR, "More than four components. Simpler mobile phases are easier to reproduce and to recycle."))
    if not a.flags:
        a.flags.append((REC, "No hazard or handling flags for this mixture."))
    return a


# ---- selectivity and strength on silica ---------------------------------------

UNASSIGNED = "no group"


def group_of(solvent: Solvent) -> str:
    """Snyder group of a solvent, 'inert' for alkanes, 'no group' if unknown."""
    if solvent.group:
        return solvent.group
    return INERT if solvent.key in ALKANES or solvent.key == "ccl4" else UNASSIGNED


def selectivity_profile(mixture) -> dict:
    """Share of the base-solvent volume in each Snyder selectivity group.

    Modifiers are left out, as in the polarity estimate. Example:
    heptane : ethyl acetate 7:3 -> {"inert": 0.7, "VI": 0.3}
    """
    base = [c for c in assess(mixture).components if not c.solvent.modifier]
    total = sum(c.parts for c in base)
    profile: dict[str, float] = {}
    for c in base:
        g = group_of(c.solvent)
        profile[g] = profile.get(g, 0.0) + c.parts / total
    return profile


def profile_text(profile: dict) -> str:
    """{'inert': 0.7, 'VI': 0.3} -> 'inert diluent 70%, group VI 30%'."""
    words = {INERT: "inert diluent", UNASSIGNED: "no group assigned"}
    return ", ".join(f"{words.get(g, 'group ' + g)} {round(f * 100)}%"
                     for g, f in sorted(profile.items(), key=lambda item: -item[1]))


def selectivity_overlap(mixture_a, mixture_b) -> float:
    """How much two mixtures share selectivity groups, 0 (nothing) to 1 (same).

    overlap = sum over groups of min(share in A, share in B)
    Volume without an assigned group cannot be compared, so it never counts.
    """
    pa, pb = selectivity_profile(mixture_a), selectivity_profile(mixture_b)
    return sum(min(f, pb.get(g, 0.0)) for g, f in pa.items() if g != UNASSIGNED)


def silica_strengths(a: Assessment):
    """Base solvents of an assessment with their silica e0.

    Returns (list of (solvent, e0) sorted weakest first, names with no value).
    The strongest solvent present largely sets the Rf range on silica, even
    at a small share, which is why it is listed and not averaged.
    """
    known, missing = [], []
    for c in a.components:
        if c.solvent.modifier:
            continue
        if c.solvent.key in ELUENT_STRENGTH:
            known.append((c.solvent, ELUENT_STRENGTH[c.solvent.key]))
        else:
            missing.append(c.solvent.name)
    return sorted(known, key=lambda item: item[1]), missing


# ---- Analytical Eco-Scale ------------------------------------------------------

@dataclass
class EcoScale:
    rows: list = field(default_factory=list)   # (name, mL, amount PP, hazard PP, PP)
    reagent_pp: int = 0        # solvents of the mobile phase
    waste_pp: int = 0          # amount of waste + what happens to it
    energy_pp: int = 0
    occupational_pp: int = 0
    other_pp: int = 0          # entered by the user: sample preparation etc.
    total_pp: int = 0
    score: int = 100           # 100 - total penalty points
    label: str = ""


def amount_points(ml: float) -> int:
    """Eco-Scale amount points of a reagent: under 10 mL 1, 10 to 100 mL 2, above 3."""
    return 1 if ml < 10 else 2 if ml <= 100 else 3


def hazard_points(key: str) -> int:
    """Eco-Scale hazard points: pictograms x 1 ('Warning') or x 2 ('Danger')."""
    pictograms, signal = GHS[key]
    return pictograms * (2 if signal == "Danger" else 1)


def waste_amount_points(ml: float) -> int:
    """Eco-Scale waste points: none 0, under 1 mL 1, 1 to 10 mL 3, above 10 mL 5."""
    return 0 if ml <= 0 else 1 if ml < 1 else 3 if ml <= 10 else 5


def eco_scale(mixture, volume: float = 10.0, waste_treatment: str = "none",
              energy_pp: int = 0, occupational_pp: int = 0, other_pp: int = 0) -> EcoScale:
    """Analytical Eco-Scale of the mobile phase (Galuszka et al., 2012).

    The Eco-Scale starts at 100 and subtracts penalty points (PP):
        reagent PP = amount points x hazard points, for every solvent
        waste PP   = amount points + treatment points
        energy, occupational hazard and other reagents: given by the user
    Above 75 is an excellent green analysis, above 50 acceptable, else
    inadequate.

    volume is the mobile phase prepared for one run, in mL; all of it is
    counted as waste. The defaults describe a closed developing chamber
    (occupational hazard 0), under 0.1 kWh per sample (energy 0) and waste that
    is not treated (3).
    """
    a = assess(mixture)
    e = EcoScale(energy_pp=int(energy_pp), occupational_pp=int(occupational_pp), other_pp=int(other_pp))
    if a.total_parts == 0:
        return e
    for c in a.components:
        ml = c.fraction * volume
        amount, hazard = amount_points(ml), hazard_points(c.solvent.key)
        e.rows.append((c.solvent.name, ml, amount, hazard, amount * hazard))
    e.reagent_pp = sum(row[4] for row in e.rows)
    e.waste_pp = waste_amount_points(volume) + WASTE_TREATMENTS[waste_treatment]
    e.total_pp = e.reagent_pp + e.waste_pp + e.energy_pp + e.occupational_pp + e.other_pp
    e.score = max(0, 100 - e.total_pp)
    e.label = "Excellent green analysis" if e.score > 75 else "Acceptable green analysis" if e.score > 50 else "Inadequate green analysis"
    return e


# =============================================================================
# PART 4  SUGGESTION ENGINE
# =============================================================================

def replace_solvent(mixture, old: str, new: str):
    """Return a copy of the mixture with one solvent replaced, parts unchanged."""
    moved = sum(p for k, p in mixture if k == old)
    out, placed = [], False
    for key, parts in mixture:
        if key == new:                       # replacement already present: merge
            out.append((new, round(parts + moved, 1)))
            placed = True
        elif key != old:
            out.append((key, parts))
        else:
            out.append(None)                 # remember where the old solvent was
    if not placed:
        out[out.index(None)] = (new, round(moved, 1))
    return [x for x in out if x is not None]


def swap_match(old: Solvent, new: Solvent, plate: str = "np"):
    """How closely a replacement behaves like the solvent it replaces.

    Returns (points from 0 to 100, explanation), or (None, explanation) for
    acid and base modifiers, which act through their acidity and not through
    polarity.

    The points are a heuristic of this tool, built from three comparisons:
        polarity     full marks at the same P', none at a difference of 2
        selectivity  full marks in the same Snyder group, none in another
        strength     full marks at the same silica e0, none at a difference
                     of 0.3 (silica plates only)
    weighted 50 : 30 : 20 on silica and 60 : 40 on RP-18. A comparison that
    cannot be made (no value) earns half marks for polarity and strength and
    a third for selectivity.
    """
    if old.modifier or new.modifier:
        return None, "Modifiers act through their acid or base strength, so no match figure is given."
    on_silica = plate == "np"
    w_pol, w_sel, w_str = (50, 30, 20) if on_silica else (60, 40, 0)
    notes = []

    if old.polarity is None or new.polarity is None:
        pol = 0.5
        notes.append("polarity cannot be compared (no P' value)")
    else:
        d = new.polarity - old.polarity
        pol = max(0.0, 1 - abs(d) / 2)
        notes.append(f"P' {new.polarity:.1f} against {old.polarity:.1f}"
                     + ("" if abs(d) < 0.25 else ", more polar" if d > 0 else ", less polar"))

    g_old, g_new = group_of(old), group_of(new)
    if UNASSIGNED in (g_old, g_new):
        sel = 1 / 3
        notes.append("selectivity group not assigned")
    elif g_old == g_new:
        sel = 1.0
        notes.append("both inert diluents" if g_old == INERT else f"same selectivity group ({g_old})")
    else:
        sel = 0.0
        notes.append(f"different selectivity group ({g_new} against {g_old}), so re-check the band order")

    strength = 0.0
    if on_silica:
        e_old, e_new = ELUENT_STRENGTH.get(old.key), ELUENT_STRENGTH.get(new.key)
        if e_old is None or e_new is None:
            strength = 0.5
            notes.append("no silica e0 to compare")
        else:
            d = e_new - e_old
            strength = max(0.0, 1 - abs(d) / 0.3)
            notes.append(f"silica e0 {e_new:.2f} against {e_old:.2f}"
                         + ("" if abs(d) < 0.05 else ": stronger, so start with a smaller share" if d > 0
                            else ": weaker, so start with a larger share"))
    points = round(w_pol * pol + w_sel * sel + w_str * strength)
    return points, "; ".join(notes)


def suggest_swaps(mixture, plate: str = "np"):
    """Greener one-for-one replacements for each solvent in the mixture."""
    before = assess(mixture, plate)
    out = []
    for c in before.components:
        for new_key, why in SWAPS.get(c.solvent.key, []):
            new_mix = replace_solvent(mixture, c.solvent.key, new_key)
            match, match_text = swap_match(c.solvent, SOLVENTS[new_key], plate)
            out.append({"old": c.solvent, "new": SOLVENTS[new_key], "why": why,
                        "before": before.score, "after": assess(new_mix, plate).score,
                        "mixture": new_mix, "match": match, "match_text": match_text})
    return out


def suggest_blends(mixture, plate: str = "np"):
    """Two-solvent green blends with the same polarity P' as the mixture.

    For a weak solvent A and a strong solvent B, the blend's polarity is
        P' = (1 - x) * P'(A) + x * P'(B)
    Solving for the fraction x of B that hits the target:
        x = (target - P'(A)) / (P'(B) - P'(A))
    Any acid or base modifier in the original mixture is kept at its share.

    Returns (target P', list of blends, names of the modifiers kept).
    """
    a = assess(mixture, plate)
    if a.polarity is None:
        return None, [], []
    modifiers = [c for c in a.components if c.solvent.modifier]
    mod_share = sum(c.fraction for c in modifiers)
    current = sorted(c.solvent.key for c in a.components if not c.solvent.modifier)
    blends = []
    for weak, strong in BLEND_PAIRS[plate]:
        p_weak, p_strong = SOLVENTS[weak].polarity, SOLVENTS[strong].polarity
        x = (a.polarity - p_weak) / (p_strong - p_weak)
        if not 0.02 < x < 0.98:              # target lies outside this pair's range
            continue
        if sorted((weak, strong)) == current:  # that is the mixture we already have
            continue
        new_mix = [(weak, round((1 - x) * (1 - mod_share) * 100, 1)),
                   (strong, round(x * (1 - mod_share) * 100, 1))]
        new_mix += [(c.solvent.key, round(c.fraction * 100, 1)) for c in modifiers]
        b = assess(new_mix, plate)
        blends.append({"mixture": new_mix, "score": b.score, "before": a.score,
                       "verdict": b.verdict_label, "rank": b.verdict_rank,
                       "overlap": selectivity_overlap(mixture, new_mix)})
    blends.sort(key=lambda b: (-b["score"], -b["overlap"]))
    return a.polarity, blends[:5], [c.solvent.name for c in modifiers]


def suggest_ternary(mixture, plate: str = "np"):
    """Three-solvent green blends with the same polarity P' as the mixture.

    Two solvents A and B are kept at a fixed ratio (1:1, 2:1 or 1:2). Their
    joint polarity P'(AB) is the volume-weighted mean. The share t of the
    third solvent C then follows from
        target = t * P'(C) + (1 - t) * P'(AB)
        t      = (target - P'(AB)) / (P'(C) - P'(AB))
    For each solvent set, the ratio whose selectivity groups overlap most with
    the original mixture is kept. Modifiers stay at their share.

    A third solvent gives one more thing to adjust: the polarity can stay
    fixed while the A : B ratio changes the selectivity.
    """
    a = assess(mixture, plate)
    if a.polarity is None:
        return []
    modifiers = [c for c in a.components if c.solvent.modifier]
    base_share = 1 - sum(c.fraction for c in modifiers)
    current = {c.solvent.key for c in a.components if not c.solvent.modifier}
    out = []
    for (first, second), third in TERNARY_SETS[plate]:
        if {first, second, third} == current:    # that is the mixture we already have
            continue
        best = None
        for r1, r2 in TERNARY_RATIOS:
            p_pair = (r1 * SOLVENTS[first].polarity + r2 * SOLVENTS[second].polarity) / (r1 + r2)
            t = (a.polarity - p_pair) / (SOLVENTS[third].polarity - p_pair)
            shares = {third: t, first: (1 - t) * r1 / (r1 + r2), second: (1 - t) * r2 / (r1 + r2)}
            if min(shares.values()) < 0.05:      # target out of range, or a trace component
                continue
            order = (third, first, second) if plate == "np" else (first, second, third)
            new_mix = [(k, round(shares[k] * base_share * 100, 1)) for k in order]
            new_mix += [(c.solvent.key, round(c.fraction * 100, 1)) for c in modifiers]
            b = assess(new_mix, plate)
            option = {"mixture": new_mix, "score": b.score, "before": a.score,
                      "verdict": b.verdict_label, "rank": b.verdict_rank,
                      "overlap": selectivity_overlap(mixture, new_mix)}
            if best is None or (option["overlap"], option["score"]) > (best["overlap"], best["score"]):
                best = option
        if best:
            out.append(best)
    out.sort(key=lambda b: (-b["score"], -b["overlap"]))
    return out


def all_options(mixture, plate: str = "np"):
    """Every greener option for a mixture as one list, ready to display.

    Each item has: type, proposal, before, after, result, match, why, mixture,
    rank. Returns (list, target P' or None, names of the modifiers kept).
    """
    options = []
    for s in suggest_swaps(mixture, plate):
        options.append({
            "type": "Swap one solvent", "proposal": f"{s['old'].name}  ->  {s['new'].name}",
            "before": s["before"], "after": s["after"],
            "result": f"{RANKS[s['old'].rank]['label']} to {RANKS[s['new'].rank]['label'].lower()}",
            "match": "-" if s["match"] is None else f"{s['match']} / 100",
            "why": f"{s['why']}  Match: {s['match_text']}.".replace("..", "."),
            "mixture": s["mixture"], "rank": s["new"].rank})
    target, blends, kept = suggest_blends(mixture, plate)
    ternary = suggest_ternary(mixture, plate)
    for kind, items in (("Same-polarity blend", blends), ("Three-solvent blend", ternary)):
        for b in items:
            why = (f"{'Two' if kind.startswith('Same') else 'Three'}-solvent green blend calculated to match "
                   f"P' {target:.1f}. Selectivity: {profile_text(selectivity_profile(b['mixture']))}, which "
                   f"overlaps {round(b['overlap'] * 100)}% with the original. Polarity matches strength only "
                   "roughly, so confirm on a plate.")
            if kind.startswith("Three"):
                why += " Changing the ratio of the two stronger solvents adjusts selectivity at the same polarity."
            options.append({
                "type": kind, "proposal": ratio_text(b["mixture"]), "before": b["before"], "after": b["score"],
                "result": b["verdict"], "match": f"{round(b['overlap'] * 100)}% groups",
                "why": why, "mixture": b["mixture"], "rank": b["rank"]})
    return options, target, kept


def suggest_starters(plate: str, polarity: str, nature: str):
    """Starting mobile phases when no method exists yet.

    plate    : "np" or "rp"
    polarity : "lip", "mid" or "pol"
    nature   : "neutral", "acid" or "base" (adds 1 part of a modifier)
    """
    out = []
    for base in STARTERS[plate][polarity]:
        has_acid = any(k == "acoh" for k, _ in base)
        if has_acid and nature == "base":    # an acidic system does not suit a base
            continue
        mix = list(base)
        if nature == "acid" and not has_acid:
            mix.append(("acoh", 1))
        if nature == "base":
            mix.append(("ammonia", 1))
        out.append({"mixture": mix, "score": assess(mix, plate).score,
                    "note": "classic butanol, acetic acid, water system" if has_acid else ""})
    return out


def tuning_advice(plate: str):
    """What to change after looking at the first plate."""
    np_ = plate == "np"
    return [
        ("Bands stay below Rf 0.2",
         "Raise the share of the more polar solvent in steps of 5 to 10%." if np_
         else "Raise the ethanol or acetone share in steps of 5 to 10%."),
        ("Bands run above Rf 0.8",
         "Raise the share of the non-polar solvent." if np_ else "Raise the water share."),
        ("Bands tail or streak",
         "Add 0.5 to 1% acetic acid for acidic analytes, or ammonia solution for basic ones."),
        ("Bands overlap at a good Rf",
         "Keep the polarity and change the selectivity: use a solvent from a different Snyder group at the same P'."),
    ]


# =============================================================================
# PART 5  REPORT AND COMMAND LINE
# =============================================================================

def ratio_text(mixture) -> str:
    names = " : ".join(SOLVENTS[k].name if i == 0 else lower_first(SOLVENTS[k].name) for i, (k, _) in enumerate(mixture))
    return f"{names}  {' : '.join(fmt(p) for _, p in mixture)}"


def composition_text(a: Assessment) -> str:
    return ", ".join(f"{round(a.rank_fractions[r] * 100)}% {RANKS[r]['label'].lower()}"
                     for r in RANKS if a.rank_fractions[r] > 0)


def eco_scale_lines(e: EcoScale, volume: float, waste_treatment: str = "none") -> list:
    """The Eco-Scale penalty-point table as text lines."""
    out = [f"{'Reagent':<26}{'mL':>8}{'Amount':>9}{'Hazard':>9}{'PP':>7}"]
    for name, ml, amount, hazard, pp in e.rows:
        out.append(f"{name:<26}{ml:>8.2f}{amount:>9}{hazard:>9}{pp:>7}")
    waste = f"Waste: {fmt(volume)} mL, {WASTE_LABELS[waste_treatment].lower()}"
    for label, pp in ((waste, e.waste_pp), ("Energy", e.energy_pp), ("Occupational hazard", e.occupational_pp),
                      ("Other reagents (entered)", e.other_pp), ("Total penalty points", e.total_pp)):
        out.append(f"{label:<52}{pp:>7}")
    out.append(f"Eco-Scale = 100 - {e.total_pp} = {e.score}   {e.label}")
    return out


def format_report(mixture, plate="np", volume=10.0, runs_per_year=0, baseline=None, eco_options=None) -> str:
    """Plain-text report for a lab notebook or thesis appendix.

    eco_options : optional dict of eco_scale() settings, for example
                  {"waste_treatment": "recycling", "other_pp": 4}
    """
    a = assess(mixture, plate)
    if a.total_parts == 0:
        return "No mobile phase entered yet."
    eco_options = eco_options or {}
    e = eco_scale(mixture, volume, **eco_options)
    line = "-" * 72
    out = ["GREEN MOBILE PHASE REPORT (HPTLC)", line,
           f"Mobile phase : {mixture_name(mixture)}",
           f"Plate        : {PLATES[plate]}",
           f"Verdict      : {a.verdict_label}. {a.verdict_text}",
           f"Green score  : {a.score} / 100",
           f"Composition  : {composition_text(a)}"]
    if a.safety is not None:
        out.append(f"CHEM21 means : safety {a.safety:.1f}, health {a.health:.1f}, environment {a.env:.1f}  (1 best, 10 worst)")
    if a.polarity is not None:
        excl = f" (without {lower_first(', '.join(a.polarity_excluded))})" if a.polarity_excluded else ""
        out.append(f"Polarity P'  : {a.polarity:.1f}{excl}")
    profile = selectivity_profile(mixture)
    if profile:
        out.append(f"Selectivity  : {profile_text(profile)}")
    if plate == "np":
        known, missing = silica_strengths(a)
        if known:
            text = ", ".join(f"{lower_first(s.name)} {e0:.2f}" for s, e0 in known)
            none = f"  (no value: {', '.join(lower_first(n) for n in missing)})" if missing else ""
            out.append(f"Silica e0    : {text}{none}")
    out.append(f"Eco-Scale    : {e.score} / 100 for the mobile phase and its waste  ({e.label.lower()})")

    out += ["", f"{'Component':<26}{'CHEM21 ranking':<18}{'S':>3}{'H':>3}{'E':>3}{'P':>6}{'% v/v':>8}{'mL':>8}", line]
    for c in a.components:
        s = c.solvent
        she = [str(x) if x is not None else "-" for x in (s.safety, s.health, s.env)]
        pol = f"{s.polarity:.1f}" if s.polarity is not None else "-"
        out.append(f"{s.name:<26}{RANKS[s.rank]['label']:<18}{she[0]:>3}{she[1]:>3}{she[2]:>3}{pol:>6}"
                   f"{c.fraction * 100:>8.1f}{c.fraction * volume:>8.2f}")
    out.append(f"{'Total':<26}{'':<18}{'':>15}{100:>8.1f}{volume:>8.2f}")

    out += ["", "Flags"]
    out += [f"  [{RANKS[level]['label']}] {text}" if level in (HH, HAZ) else f"  - {text}" for level, text in a.flags]

    out += ["", "Analytical Eco-Scale (mobile phase and its waste)", line]
    out += eco_scale_lines(e, volume, eco_options.get("waste_treatment", "none"))

    if runs_per_year > 0:
        out += ["", f"Solvent use at {runs_per_year} runs per year, {fmt(volume)} mL per run"]
        for r in RANKS:
            if a.rank_fractions[r] > 0:
                litres = a.rank_fractions[r] * volume * runs_per_year / 1000
                out.append(f"  {RANKS[r]['label']:<18}{litres:>8.2f} L")

    if baseline:
        b_mix, b_plate = baseline
        b = assess(b_mix, b_plate)
        if b.total_parts:
            out += ["", "Compared with the baseline", line,
                    f"{'':<16}{'Baseline':>14}{'Current':>14}",
                    f"{'Green score':<16}{b.score:>14}{a.score:>14}",
                    f"{'Eco-Scale':<16}{eco_scale(b_mix, volume, **eco_options).score:>14}{e.score:>14}"]
            for label, x, y in (("Safety", b.safety, a.safety), ("Health", b.health, a.health),
                                ("Environment", b.env, a.env), ("Polarity P'", b.polarity, a.polarity)):
                out.append(f"{label:<16}{(f'{x:.1f}' if x is not None else '-'):>14}{(f'{y:.1f}' if y is not None else '-'):>14}")
            out += [f"Baseline : {mixture_name(b_mix)}  [{b.verdict_label}]",
                    f"Current  : {mixture_name(mixture)}  [{a.verdict_label}]"]

    out += ["", "Method: rankings and S/H/E scores from the CHEM21 guide (Prat et al.,",
            "Green Chem. 2016, 18, 288). Green score = volume-weighted points",
            "(recommended 100, problematic 50, hazardous 15, highly hazardous 0);",
            "a screening index of this tool, not a published metric. P' = volume-",
            "weighted Snyder polarity index of the base solvents. Eco-Scale after",
            "Galuszka et al., TrAC 2012, 37, 61: reagent PP = amount points x hazard",
            "points (GHS pictograms x 1 for Warning, x 2 for Danger). It covers the",
            "mobile phase and its waste only; add sample preparation and",
            "derivatisation for a whole-method score. Confirm on a plate."]
    return "\n".join(out)


# ---- several methods: compare, save, reload -------------------------------------
# A method is a dict: {"name", "plate", "volume", "runs", "mixture"}.

METHODS_FORMAT = "green-hptlc-methods"


def make_method(name, mixture, plate="np", volume=10.0, runs=0) -> dict:
    return {"name": name or mixture_name(mixture), "plate": plate, "volume": float(volume),
            "runs": int(runs), "mixture": [(k, float(p)) for k, p in mixture]}


def comparison_rows(methods, eco_options=None):
    """One row per method: the figures needed to compare them."""
    rows = []
    for m in methods:
        a = assess(m["mixture"], m["plate"])
        e = eco_scale(m["mixture"], m["volume"], **(eco_options or {}))
        rows.append({"name": m["name"], "mixture": mixture_name(m["mixture"]), "plate": m["plate"],
                     "verdict": a.verdict_label, "rank": a.verdict_rank, "score": a.score,
                     "eco": e.score, "polarity": a.polarity,
                     "hazardous": a.rank_fractions[HAZ] + a.rank_fractions[HH],
                     "selectivity": profile_text(selectivity_profile(m["mixture"]))})
    return rows


def comparison_text(methods, eco_options=None) -> str:
    """Side-by-side table of several mobile phases."""
    rows = [r for r in comparison_rows(methods, eco_options) if r["score"] is not None]
    if not rows:
        return "No mobile phases to compare yet."
    line = "-" * 72
    out = ["COMPARISON OF MOBILE PHASES (HPTLC)", line,
           f"{'#':<4}{'Verdict':<20}{'Green score':>12}{'Eco-Scale':>11}{'P':>7}{'Hazardous':>12}", line]
    for i, r in enumerate(rows, start=1):
        pol = f"{r['polarity']:.1f}" if r["polarity"] is not None else "-"
        out.append(f"{i:<4}{r['verdict']:<20}{r['score']:>12}{r['eco']:>11}{pol:>7}{round(r['hazardous'] * 100):>11}%")
    out.append("")
    for i, r in enumerate(rows, start=1):
        label = "" if r["name"] == r["mixture"] else f"{r['name']}: "
        out.append(f"{i}. {label}{r['mixture']}  [{'silica' if r['plate'] == 'np' else 'RP-18'}]")
        out.append(f"   Selectivity: {r['selectivity']}")
    best = max(rows, key=lambda r: (r["score"], r["eco"]))
    out += ["", f"Highest green score: no. {rows.index(best) + 1} ({best['score']} / 100, Eco-Scale {best['eco']}).",
            "Green score and Eco-Scale can disagree: the Eco-Scale counts hazard",
            "pictograms, so it does not tell a suspected carcinogen from a flammable",
            "liquid. Read the verdict and the flags before choosing."]
    return "\n".join(out)


def methods_to_json(methods) -> str:
    data = {"format": METHODS_FORMAT, "version": 1, "methods": [
        {"name": m["name"], "plate": m["plate"], "volume": m["volume"], "runs": m["runs"],
         "mixture": [{"solvent": k, "parts": p} for k, p in m["mixture"]]} for m in methods]}
    return json.dumps(data, indent=2)


def methods_from_json(text: str) -> list:
    """Read methods saved by methods_to_json. Raises ValueError on a bad file."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as err:
        raise ValueError(f"Not a methods file: {err}") from None
    if not isinstance(data, dict) or data.get("format") != METHODS_FORMAT:
        raise ValueError("Not a methods file saved by this tool.")
    methods = []
    for item in data.get("methods", []):
        mixture = []
        for comp in item.get("mixture", []):
            if comp.get("solvent") not in SOLVENTS:
                raise ValueError(f"Unknown solvent '{comp.get('solvent')}' in the methods file.")
            mixture.append((comp["solvent"], float(comp["parts"])))
        plate = item.get("plate", "np")
        if plate not in PLATES:
            raise ValueError(f"Unknown plate '{plate}' in the methods file.")
        methods.append(make_method(item.get("name", ""), mixture, plate,
                                   item.get("volume", 10.0), item.get("runs", 0)))
    return methods


def save_methods(path, methods):
    with open(path, "w", encoding="utf-8") as f:
        f.write(methods_to_json(methods) + "\n")


def load_methods(path) -> list:
    with open(path, encoding="utf-8") as f:
        return methods_from_json(f.read())


# ---- full report as text, HTML and PDF ------------------------------------------

def options_text(mixture, plate="np") -> str:
    """The greener options of one mixture as text."""
    options, target, _ = all_options(mixture, plate)
    if not options:
        return "Greener options\n  None found. Keep any problematic share as low as the separation allows."
    out = ["Greener options" + (f" (blends target P' {target:.1f})" if target is not None else "")]
    for o in options:
        out.append(f"  [{o['type']}] {o['proposal']}")
        out.append(f"      green score {o['before']} -> {o['after']}, {o['result'].lower()}, match {o['match']}")
        out += textwrap.wrap(o["why"], 78, initial_indent="      ", subsequent_indent="      ")
    return "\n".join(out)


def full_text_report(methods, eco_options=None) -> str:
    """Comparison (when there are several methods), then each method in full."""
    parts = [comparison_text(methods, eco_options)] if len(methods) > 1 else []
    for m in methods:
        parts.append(format_report(m["mixture"], m["plate"], m["volume"], m["runs"], eco_options=eco_options))
        parts.append(options_text(m["mixture"], m["plate"]))
    return ("\n\n" + "=" * 72 + "\n\n").join(parts) if len(methods) > 1 else "\n\n".join(parts)


HTML_STYLE = """
body{font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:#14221c;background:#fafbf9;
     max-width:60rem;margin:2rem auto;padding:0 1.25rem;line-height:1.5}
h1{font-size:1.6rem;margin:0 0 .25rem} h2{font-size:1.2rem;margin:2.25rem 0 .5rem;border-top:1px solid #cdd6cf;padding-top:1rem}
h3{font-size:1rem;margin:1.25rem 0 .4rem} p.meta,td.note,.small{color:#55665d;font-size:.9rem}
table{border-collapse:collapse;width:100%;margin:.4rem 0 .8rem;font-size:.93rem}
th,td{text-align:left;padding:.35rem .6rem;border-bottom:1px solid #cdd6cf;vertical-align:top}
th{font-weight:600;background:#edf0ec} td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
.pill{display:inline-block;color:#fff;font-weight:600;padding:.1rem .6rem;border-radius:1rem;font-size:.9rem}
.big{font-size:2.2rem;font-weight:700;line-height:1} .cards{display:flex;gap:2rem;flex-wrap:wrap;margin:.8rem 0}
ul{padding-left:1.2rem;margin:.3rem 0} li{margin:.25rem 0}
@media print{body{background:#fff;margin:0} h2{break-before:auto} table{break-inside:avoid}}
"""


def report_html(methods, eco_options=None) -> str:
    """The full report as one self-contained HTML page (print it to get a PDF)."""
    esc = html.escape
    eco_options = eco_options or {}
    treatment = eco_options.get("waste_treatment", "none")

    def table(headings, rows, numeric=()):
        cells = "".join(f"<th{' class=num' if i in numeric else ''}>{esc(h)}</th>" for i, h in enumerate(headings))
        body = ""
        for row in rows:
            body += "<tr>" + "".join(f"<td{' class=num' if i in numeric else ''}>{c}</td>" for i, c in enumerate(row)) + "</tr>"
        return f"<table><thead><tr>{cells}</tr></thead><tbody>{body}</tbody></table>"

    def pill(rank, label):
        return f'<span class="pill" style="background:{RANKS[rank]["colour"]}">{esc(label)}</span>'

    out = ["<!DOCTYPE html>", '<html lang="en"><head><meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width, initial-scale=1">',
           "<title>Green mobile phase report (HPTLC)</title>", f"<style>{HTML_STYLE}</style></head><body>",
           "<h1>Green mobile phase report (HPTLC)</h1>",
           f'<p class="meta">Written on {datetime.date.today().isoformat()} by the green mobile phase selector, '
           f"version {__version__}.</p>"]

    live = [m for m in methods if assess(m["mixture"], m["plate"]).total_parts]
    if not live:
        out.append("<p>No mobile phase entered yet.</p>")
    if len(live) > 1:
        rows = comparison_rows(live, eco_options)
        out.append("<h2>Comparison</h2>")
        out.append(table(["#", "Mobile phase", "Plate", "Verdict", "Green score", "Eco-Scale", "P′", "Hazardous"],
                         [[i, esc(r["mixture"]), "Silica" if r["plate"] == "np" else "RP-18", pill(r["rank"], r["verdict"]),
                           r["score"], r["eco"], "-" if r["polarity"] is None else f"{r['polarity']:.1f}",
                           f"{round(r['hazardous'] * 100)}%"] for i, r in enumerate(rows, start=1)],
                         numeric=(0, 4, 5, 6, 7)))
        out.append('<p class="small">Green score and Eco-Scale can disagree: the Eco-Scale counts hazard pictograms, '
                   "so it does not tell a suspected carcinogen from a flammable liquid. Read the verdict and the "
                   "flags before choosing.</p>")

    for number, m in enumerate(live, start=1):
        mix, plate, volume = m["mixture"], m["plate"], m["volume"]
        a, e = assess(mix, plate), eco_scale(mix, volume, **eco_options)
        heading = f"{number}. " if len(live) > 1 else ""
        out.append(f"<h2>{heading}{esc(mixture_name(mix))}</h2>")
        out.append(f"<p>{pill(a.verdict_rank, a.verdict_label)} {esc(a.verdict_text)} "
                   f'<span class="small">Plate: {esc(PLATES[plate])}.</span></p>')
        out.append('<div class="cards">'
                   f'<div><div class="big" style="color:{RANKS[a.verdict_rank]["colour"]}">{a.score}</div>'
                   '<div class="small">green score out of 100</div></div>'
                   f'<div><div class="big">{e.score}</div><div class="small">Analytical Eco-Scale, mobile phase '
                   f"and waste<br>{esc(e.label)}</div></div>"
                   + (f'<div><div class="big">{a.polarity:.1f}</div><div class="small">polarity P′</div></div>'
                      if a.polarity is not None else "") + "</div>")
        facts = [f"Composition: {esc(composition_text(a))}."]
        if a.safety is not None:
            facts.append(f"CHEM21 means: safety {a.safety:.1f}, health {a.health:.1f}, environment {a.env:.1f} (1 best, 10 worst).")
        profile = selectivity_profile(mix)
        if profile:
            facts.append(f"Selectivity: {esc(profile_text(profile))}.")
        known, missing = silica_strengths(a)
        if plate == "np" and known:
            facts.append("Strength on silica (e0): " + esc(", ".join(f"{lower_first(s.name)} {e0:.2f}" for s, e0 in known))
                         + (esc(f"; no value for {', '.join(lower_first(n) for n in missing)}") if missing else "") + ".")
        out.append("<ul>" + "".join(f"<li>{f}</li>" for f in facts) + "</ul>")

        out.append("<h3>Components</h3>")
        out.append(table(["Solvent", "CHEM21 ranking", "S", "H", "E", "P′", "Group", "% v/v", "mL"],
                         [[esc(c.solvent.name), pill(c.solvent.rank, RANKS[c.solvent.rank]["label"]),
                           *("-" if x is None else x for x in (c.solvent.safety, c.solvent.health, c.solvent.env)),
                           "-" if c.solvent.polarity is None else f"{c.solvent.polarity:.1f}",
                           esc(group_of(c.solvent)), f"{c.fraction * 100:.1f}", f"{c.fraction * volume:.2f}"]
                          for c in a.components], numeric=(2, 3, 4, 5, 7, 8)))

        out.append("<h3>Flags</h3><ul>" + "".join(
            f"<li>{pill(level, RANKS[level]['label']) + ' ' if level in (HH, HAZ) else ''}{esc(text)}</li>"
            for level, text in a.flags) + "</ul>")

        out.append("<h3>Analytical Eco-Scale (mobile phase and its waste)</h3>")
        eco_rows = [[esc(name), f"{ml:.2f}", amount, hazard, pp] for name, ml, amount, hazard, pp in e.rows]
        eco_rows += [[esc(f"Waste: {fmt(volume)} mL, {WASTE_LABELS[treatment].lower()}"), "", "", "", e.waste_pp],
                     ["Energy", "", "", "", e.energy_pp], ["Occupational hazard", "", "", "", e.occupational_pp],
                     ["Other reagents (entered)", "", "", "", e.other_pp],
                     ["<strong>Total penalty points</strong>", "", "", "", f"<strong>{e.total_pp}</strong>"]]
        out.append(table(["Reagent", "mL", "Amount points", "Hazard points", "Penalty points"], eco_rows, numeric=(1, 2, 3, 4)))
        out.append(f"<p>Eco-Scale = 100 − {e.total_pp} = <strong>{e.score}</strong>. {esc(e.label)}.</p>")

        if m["runs"] > 0:
            out.append(f"<h3>Solvent use at {m['runs']} runs per year, {fmt(volume)} mL per run</h3>")
            out.append(table(["CHEM21 ranking", "Litres per year"],
                             [[RANKS[r]["label"], f"{a.rank_fractions[r] * volume * m['runs'] / 1000:.2f}"]
                              for r in RANKS if a.rank_fractions[r] > 0], numeric=(1,)))

        options, target, _ = all_options(mix, plate)
        out.append("<h3>Greener options</h3>")
        if options:
            out.append(table(["Type", "Proposal", "Green score", "Result", "Match", "Reasoning"],
                             [[esc(o["type"]), esc(o["proposal"]), f"{o['before']} → {o['after']}", esc(o["result"]),
                               esc(o["match"]), f'<span class="small">{esc(o["why"])}</span>'] for o in options]))
        else:
            out.append("<p>None found. Keep any problematic share as low as the separation allows.</p>")

    out.append("<h2>Method and limits</h2>")
    out.append('<p class="small">Rankings and safety, health and environment scores come from the CHEM21 solvent guide '
               "(Prat et al., Green Chem. 2016, 18, 288). The green score is the volume-weighted sum of points "
               "(recommended 100, problematic 50, hazardous 15, highly hazardous 0); it is a screening index of this "
               "tool, not a published metric. P′ is the volume-weighted Snyder polarity index of the base solvents. "
               "The Analytical Eco-Scale follows Gałuszka et al. (TrAC 2012, 37, 61): reagent penalty points are "
               "amount points times hazard points, where hazard points are the number of GHS pictograms, doubled for "
               "the signal word Danger. The figure covers the mobile phase and its waste only; add sample preparation "
               "and derivatisation for a whole-method score. Match figures are heuristics of this tool. Every "
               "suggestion has to be confirmed on a real plate.</p>")
    out.append("</body></html>")
    return "\n".join(out)


PDF_REPLACEMENTS = {"′": "'", "→": "->", "−": "-", "–": "-", "—": "-", "×": "x", "ł": "l", "“": '"', "”": '"', "’": "'"}


def text_to_pdf(text: str, path, title: str = "Green mobile phase report (HPTLC)"):
    """Write plain text as a PDF file (A4, fixed-width type), with no library.

    A PDF is a list of numbered objects followed by a table saying where each
    one starts. This writes the smallest useful set: the catalogue, the page
    list, one font, and for every page the page itself and its text.
    """
    width, height, margin, size, leading = 595, 842, 50, 9, 11.5
    columns = int((width - 2 * margin) / (size * 0.6))        # Courier: every character is 0.6 em wide
    per_page = int((height - 2 * margin) / leading)
    for old, new in PDF_REPLACEMENTS.items():
        text = text.replace(old, new)
    lines = []
    for raw in text.split("\n"):
        indent = " " * (len(raw) - len(raw.lstrip(" ")) + 2)
        lines += textwrap.wrap(raw, columns, subsequent_indent=indent) or [""]
    pages = [lines[i:i + per_page] for i in range(0, len(lines), per_page)] or [[""]]

    def pdf_string(s):
        s = s.encode("latin-1", "replace").decode("latin-1")
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    objects = {1: "<< /Type /Catalog /Pages 2 0 R >>",
               3: "<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>"}
    kids = []
    for n, page in enumerate(pages):
        page_id, content_id = 4 + 2 * n, 5 + 2 * n
        kids.append(f"{page_id} 0 R")
        body = [f"BT /F1 {size} Tf {leading} TL {margin} {height - margin - size} Td"]
        body += [f"({pdf_string(line)}) Tj T*" for line in page]
        body.append(f"ET BT /F1 7 Tf {margin} 28 Td (Page {n + 1} of {len(pages)}) Tj ET")
        stream = "\n".join(body)
        objects[page_id] = (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] "
                            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>")
        objects[content_id] = f"<< /Length {len(stream.encode('latin-1'))} >>\nstream\n{stream}\nendstream"
    objects[2] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(pages)} >>"
    info_id = max(objects) + 1
    objects[info_id] = f"<< /Title ({pdf_string(title)}) /Producer (green_hptlc_selector {__version__}) >>"

    data = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for number in sorted(objects):
        offsets[number] = len(data)
        data += f"{number} 0 obj\n{objects[number]}\nendobj\n".encode("latin-1")
    xref = len(data)
    data += f"xref\n0 {info_id + 1}\n0000000000 65535 f \n".encode("latin-1")
    for number in range(1, info_id + 1):
        data += f"{offsets[number]:010d} 00000 n \n".encode("latin-1")
    data += f"trailer\n<< /Size {info_id + 1} /Root 1 0 R /Info {info_id} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("latin-1")
    with open(path, "wb") as f:
        f.write(data)
    return len(pages)


def save_report(path, methods, eco_options=None):
    """Write the full report; the file ending picks the format (.html, .pdf, else text)."""
    lower = str(path).lower()
    if lower.endswith((".html", ".htm")):
        with open(path, "w", encoding="utf-8") as f:
            f.write(report_html(methods, eco_options))
    elif lower.endswith(".pdf"):
        text_to_pdf(full_text_report(methods, eco_options), path)
    else:
        with open(path, "w", encoding="utf-8") as f:
            f.write(full_text_report(methods, eco_options) + "\n")


def build_aliases():
    """Names a user may type on the command line -> solvent key."""
    al = {}
    for s in SOLVENT_LIST:
        for word in (s.key, s.name, s.short):
            al[word.lower()] = s.key
    al.update({"hexane": "hexane", "heptane": "heptane", "butanol": "butanol", "2-propanol": "ipa",
               "isopropyl alcohol": "ipa", "meoh": "methanol", "ethyl acetate": "etoac",
               "dichloromethane": "dcm", "ammonia": "ammonia", "mecn": "acn", "ether": "ether",
               "butyl acetate": "buoac", "2-methf": "methf"})
    return al


def parse_mixture(text: str):
    """'toluene:5, ethyl acetate:4, formic acid:1' -> [("toluene", 5.0), ...]"""
    aliases = build_aliases()
    mixture = []
    for item in text.split(","):
        if not item.strip():
            continue
        name, _, parts = item.rpartition(":")
        key = aliases.get(name.strip().lower())
        if key is None:
            raise ValueError(f"Unknown solvent '{name.strip()}'. Run with --list to see the names.")
        mixture.append((key, float(parts)))
    return mixture


def solvent_table_rows():
    """Rows for the reference table (used by --list, CSV export and the window)."""
    rows = []
    for s in SOLVENT_LIST:
        default = default_rank_of(s)
        rows.append([s.name, RANKS[s.rank]["label"],
                     RANKS[default]["label"] if default != s.rank else "same",
                     "-" if s.safety is None else s.safety, "-" if s.health is None else s.health,
                     "-" if s.env is None else s.env,
                     "-" if s.polarity is None else f"{s.polarity:.1f}",
                     s.group or "-",
                     f"{ELUENT_STRENGTH[s.key]:.2f}" if s.key in ELUENT_STRENGTH else "-",
                     hazard_points(s.key),
                     "-" if s.bp is None else s.bp, s.note])
    return rows


TABLE_HEADINGS = ["Solvent", "Final ranking", "Default ranking", "S", "H", "E", "P'", "Group", "e0",
                  "Eco PP", "bp C", "Note"]


def print_cli(mixture, plate, volume, runs, eco_options=None):
    print(full_text_report([make_method("", mixture, plate, volume, runs)], eco_options))


def self_test():
    """Checks that the calculations give the expected answers."""
    # 1. The ranking rule reproduces the guide, except the known adjusted solvents.
    adjusted = {s.key for s in SOLVENT_LIST if s.safety is not None and default_rank_of(s) != s.rank}
    assert adjusted == {"acetone", "methanol", "anisole", "acn", "dioxane", "tea",
                        "ether", "chloroform", "benzene", "ccl4"}, adjusted
    # 2. Worked example: toluene : ethyl acetate : formic acid 5:4:1
    a = assess([("toluene", 5), ("etoac", 4), ("formic", 1)])
    assert a.score == 70                       # 0.5*50 + 0.4*100 + 0.1*50
    assert abs(a.polarity - (5 * 2.4 + 4 * 4.4) / 9) < 1e-9
    assert abs(sum(c.fraction for c in a.components) - 1) < 1e-9
    assert a.verdict_label == "Problematic share"
    # 3. Hexane is flagged and heptane is offered.
    assert assess([("hexane", 7), ("etoac", 3)]).verdict_rank == HAZ
    swaps = suggest_swaps([("hexane", 7), ("etoac", 3)])
    assert swaps[0]["new"].key == "heptane" and swaps[0]["after"] > swaps[0]["before"]
    # 4. Methanol : water 7:3 on RP-18 -> ethanol : water at the same P'.
    target, blends, _ = suggest_blends([("methanol", 7), ("water", 3)], "rp")
    assert abs(target - 6.63) < 1e-9
    first = dict(blends[0]["mixture"])
    assert abs(first["ethanol"] - 60.5) < 0.11 and abs(first["water"] - 39.5) < 0.11
    # 5. A basic analyte never gets an acidic starting system.
    assert all("acoh" not in dict(s["mixture"]) for s in suggest_starters("np", "pol", "base"))
    # 6. Text parsing.
    assert parse_mixture("Toluene:5, ethyl acetate:4, HCOOH:1") == [("toluene", 5.0), ("etoac", 4.0), ("formic", 1.0)]
    # 7. Every solvent has GHS labelling, and e0 values are only given for known solvents.
    assert set(GHS) == set(SOLVENTS) and set(ELUENT_STRENGTH) <= set(SOLVENTS)
    # 8. Eco-Scale, worked example: toluene : ethyl acetate : formic acid 5:4:1, 10 mL.
    #    Each solvent is under 10 mL (amount 1). Hazard: toluene 3 pictograms x Danger 2 = 6,
    #    ethyl acetate 2 x 2 = 4, formic acid 3 x 2 = 6. Waste: 10 mL (3) + no treatment (3).
    e = eco_scale([("toluene", 5), ("etoac", 4), ("formic", 1)], 10)
    assert (e.reagent_pp, e.waste_pp, e.total_pp, e.score) == (16, 6, 22, 78), e
    assert eco_scale([("water", 1)], 10, waste_treatment="recycling").score == 97
    # 9. Selectivity: heptane : ethyl acetate 7:3 is 70% inert diluent, 30% group VI.
    profile = selectivity_profile([("heptane", 7), ("etoac", 3)])
    assert abs(profile[INERT] - 0.7) < 1e-9 and abs(profile["VI"] - 0.3) < 1e-9
    assert abs(selectivity_overlap([("hexane", 7), ("etoac", 3)], [("heptane", 7), ("etoac", 3)]) - 1) < 1e-9
    # 10. Hexane -> heptane is a perfect match; a change of group lowers the match.
    assert swap_match(SOLVENTS["hexane"], SOLVENTS["heptane"])[0] == 100
    assert swap_match(SOLVENTS["chloroform"], SOLVENTS["etoac"])[0] < swap_match(SOLVENTS["methanol"], SOLVENTS["ethanol"])[0]
    # 11. Every three-solvent blend keeps the polarity of the original mixture.
    for mix, plate in (([("toluene", 5), ("etoac", 4), ("formic", 1)], "np"), ([("methanol", 7), ("water", 3)], "rp")):
        blends = suggest_ternary(mix, plate)
        assert blends, (mix, plate)
        for b in blends:
            assert abs(assess(b["mixture"], plate).polarity - assess(mix, plate).polarity) < 0.02, b
            assert abs(sum(p for _, p in b["mixture"]) - 100) < 0.31, b
    # 12. Saved methods come back unchanged.
    methods = [make_method("A", [("hexane", 7), ("etoac", 3)]), make_method("B", [("methanol", 7), ("water", 3)], "rp", 20, 50)]
    assert methods_from_json(methods_to_json(methods)) == methods
    print("All self-tests passed.")


# =============================================================================
# PART 6  DESKTOP WINDOW (tkinter)
# =============================================================================

def spread_labels(positions, gap, low, high):
    """Move label positions apart so neighbours keep at least `gap` between them.

    `positions` must be sorted ascending. Overlapping labels are grouped and the
    group is centred on the average of where its labels wanted to be.
    """
    clusters = [{"n": 1, "sum": p, "start": p} for p in positions]
    merged = True
    while merged:
        merged = False
        for i in range(len(clusters) - 1):
            a, b = clusters[i], clusters[i + 1]
            if a["start"] + a["n"] * gap > b["start"]:
                n = a["n"] + b["n"]
                total = a["sum"] + b["sum"] - b["n"] * a["n"] * gap
                clusters[i:i + 2] = [{"n": n, "sum": total, "start": total / n}]
                merged = True
                break
    out = []
    for c in clusters:
        start = max(low, min(high - (c["n"] - 1) * gap, c["start"]))
        out += [start + j * gap for j in range(c["n"])]
    return out


class App:
    """The window. It only collects input and shows results; every number
    comes from the functions in PARTS 3 to 5."""

    MAX_ROWS = 6
    BG, SURFACE, INK, MUTED, LINE, ACCENT = "#edf0ec", "#fafbf9", "#14221c", "#55665d", "#cdd6cf", "#5a37d0"
    PLATE, PLATE_INK, PLATE_MARK = "#c9ecb6", "#10301c", "#4a26c4"

    def __init__(self, root):
        self.root = root
        root.title("Green mobile phase selector for HPTLC")
        root.geometry("1240x900")
        root.minsize(980, 700)
        root.configure(bg=self.BG)

        self.plate = tk.StringVar(value="np")
        self.volume = tk.StringVar(value="10")
        self.runs = tk.StringVar(value="200")
        self.an_polarity = tk.StringVar(value=POLARITY_CHOICES["mid"])
        self.an_nature = tk.StringVar(value=NATURE_CHOICES["neutral"])
        self.rows = []          # one dict of tk variables/widgets per solvent row
        self.undo_stack = []    # earlier (mixture, plate) states
        self.baseline = None    # (mixture, plate) to compare against
        self.option_data = {}   # tree row id -> suggestion
        self.starter_data = {}
        self.methods = []       # saved mobile phases for the comparison tab
        self.method_name = tk.StringVar(value="")
        self.waste = tk.StringVar(value=WASTE_LABELS["none"])   # Eco-Scale settings
        self.other_pp = tk.StringVar(value="0")
        self._busy = False
        self.last = Assessment()

        self._fonts()
        self._style()
        self._layout()
        for var in (self.plate, self.volume, self.runs, self.an_polarity, self.an_nature, self.waste, self.other_pp):
            var.trace_add("write", lambda *_: self.refresh())
        self.set_mixture(PRESETS[0][2], PRESETS[0][1], remember=False)

    # ---- look ---------------------------------------------------------------
    def _fonts(self):
        base = tkfont.nametofont("TkDefaultFont")
        fam, size = base.actual("family"), max(10, base.actual("size"))
        self.f_body = tkfont.Font(family=fam, size=size)
        self.f_small = tkfont.Font(family=fam, size=size - 1)
        self.f_bold = tkfont.Font(family=fam, size=size, weight="bold")
        self.f_h1 = tkfont.Font(family=fam, size=size + 9, weight="bold")
        self.f_h2 = tkfont.Font(family=fam, size=size + 3, weight="bold")
        self.f_score = tkfont.Font(family=fam, size=size + 34, weight="bold")
        self.f_map = tkfont.Font(family=fam, size=max(8, size - 2))
        self.f_mono = tkfont.Font(family=tkfont.nametofont("TkFixedFont").actual("family"), size=size)

    def _style(self):
        st = ttk.Style()
        st.theme_use("clam")
        st.configure(".", background=self.BG, foreground=self.INK, font=self.f_body)
        st.configure("Card.TFrame", background=self.SURFACE)
        st.configure("Card.TLabel", background=self.SURFACE)
        st.configure("Muted.TLabel", foreground=self.MUTED, font=self.f_small)
        st.configure("CardMuted.TLabel", background=self.SURFACE, foreground=self.MUTED, font=self.f_small)
        st.configure("H2.TLabel", font=self.f_h2)
        st.configure("CardH2.TLabel", background=self.SURFACE, font=self.f_h2)
        st.configure("TButton", padding=(10, 4))
        st.configure("Accent.TButton", background=self.ACCENT, foreground="#ffffff", font=self.f_bold)
        st.map("Accent.TButton", background=[("active", "#4a2bb8"), ("disabled", self.LINE)])
        st.configure("Card.TRadiobutton", background=self.SURFACE)
        st.configure("Treeview", rowheight=24, fieldbackground=self.SURFACE, background=self.SURFACE)
        st.configure("Treeview.Heading", font=self.f_bold)
        st.configure("TNotebook", background=self.BG)
        st.configure("TNotebook.Tab", padding=(14, 6))

    # ---- layout -------------------------------------------------------------
    def _layout(self):
        root = self.root
        root.columnconfigure(0, weight=5)
        root.columnconfigure(1, weight=6)
        root.rowconfigure(2, weight=1)

        head = ttk.Frame(root, padding=(18, 14, 18, 6))
        head.grid(row=0, column=0, columnspan=2, sticky="ew")
        ttk.Label(head, text="Green mobile phase selector for HPTLC", font=self.f_h1).pack(anchor="w")
        ttk.Label(head, style="Muted.TLabel",
                  text="Rates a mobile phase with the CHEM21 solvent guide and the Analytical Eco-Scale, and proposes "
                       "greener solvents at the same polarity.").pack(anchor="w")

        self._builder(root)
        self._verdict(root)

        nb = ttk.Notebook(root)
        nb.grid(row=2, column=0, columnspan=2, sticky="nsew", padx=18, pady=(4, 16))
        self._tab_options(nb)
        self._tab_starters(nb)
        self._tab_map(nb)
        self._tab_reference(nb)
        self._tab_report(nb)
        self._tab_compare(nb)

    def _builder(self, root):
        card = ttk.Frame(root, style="Card.TFrame", padding=14)
        card.grid(row=1, column=0, sticky="nsew", padx=(18, 8), pady=8)
        card.columnconfigure(0, weight=1)
        top = ttk.Frame(card, style="Card.TFrame")
        top.grid(row=0, column=0, sticky="ew")
        ttk.Label(top, text="Your mobile phase", style="CardH2.TLabel").pack(side="left")
        self.undo_btn = ttk.Button(top, text="Undo last change", command=self.undo)
        self.undo_btn.pack(side="right")

        ex = ttk.Frame(card, style="Card.TFrame")
        ex.grid(row=1, column=0, sticky="ew", pady=(10, 8))
        ttk.Label(ex, text="Load an example", style="CardMuted.TLabel").pack(side="left")
        self.preset_box = ttk.Combobox(ex, state="readonly", values=[p[0] for p in PRESETS], width=44)
        self.preset_box.pack(side="left", padx=8)
        self.preset_box.bind("<<ComboboxSelected>>", self.load_preset)

        self.rows_frame = ttk.Frame(card, style="Card.TFrame")
        self.rows_frame.grid(row=2, column=0, sticky="ew")

        ctl = ttk.Frame(card, style="Card.TFrame")
        ctl.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        self.add_btn = ttk.Button(ctl, text="Add a solvent", command=self.add_row)
        self.add_btn.pack(side="left")
        ttk.Label(ctl, text="Parts are by volume; any scale works.", style="CardMuted.TLabel").pack(side="left", padx=10)

        opt = ttk.Frame(card, style="Card.TFrame")
        opt.grid(row=4, column=0, sticky="ew", pady=(12, 0))
        ttk.Label(opt, text="Plate", style="CardMuted.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Radiobutton(opt, text="Silica gel 60 (normal phase)", variable=self.plate, value="np",
                        style="Card.TRadiobutton").grid(row=0, column=1, sticky="w", padx=8)
        ttk.Radiobutton(opt, text="RP-18 (reversed phase)", variable=self.plate, value="rp",
                        style="Card.TRadiobutton").grid(row=0, column=2, sticky="w")
        ttk.Label(opt, text="Volume to prepare, mL", style="CardMuted.TLabel").grid(row=1, column=0, sticky="w", pady=(8, 0))
        ttk.Entry(opt, textvariable=self.volume, width=8).grid(row=1, column=1, sticky="w", padx=8, pady=(8, 0))

    def _verdict(self, root):
        box = ttk.Frame(root, padding=(8, 8, 18, 8))
        box.grid(row=1, column=1, sticky="nsew")
        box.columnconfigure(1, weight=1)
        self.verdict_pill = tk.Label(box, text="", font=self.f_bold, fg="#ffffff", padx=10, pady=2)
        self.verdict_pill.grid(row=0, column=0, columnspan=2, sticky="w")
        self.mix_label = ttk.Label(box, text="", style="H2.TLabel", wraplength=560, justify="left")
        self.mix_label.grid(row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.verdict_text = ttk.Label(box, text="", style="Muted.TLabel", wraplength=560, justify="left")
        self.verdict_text.grid(row=2, column=0, columnspan=2, sticky="w")

        self.score_label = tk.Label(box, text="", font=self.f_score, bg=self.BG)
        self.score_label.grid(row=3, column=0, sticky="w", pady=(4, 0))
        side = ttk.Frame(box)
        side.grid(row=3, column=1, sticky="ew", padx=(14, 0))
        ttk.Label(side, text="green score out of 100", style="Muted.TLabel").pack(anchor="w")
        self.bar = tk.Canvas(side, height=16, bg=self.LINE, highlightthickness=0)
        self.bar.pack(fill="x", pady=4)
        self.bar.bind("<Configure>", lambda e: self.draw_bar())
        self.legend = ttk.Label(side, text="", style="Muted.TLabel", wraplength=380, justify="left")
        self.legend.pack(anchor="w")

        self.stats = ttk.Label(box, text="", font=self.f_mono, justify="left")
        self.stats.grid(row=4, column=0, columnspan=2, sticky="w", pady=(8, 4))
        self.flags = tk.Text(box, height=8, wrap="word", bg=self.SURFACE, fg=self.INK, relief="flat",
                             font=self.f_small, padx=8, pady=6, highlightthickness=1, highlightbackground=self.LINE)
        self.flags.grid(row=5, column=0, columnspan=2, sticky="nsew")
        box.rowconfigure(5, weight=1)
        for r in RANKS:
            self.flags.tag_configure(r, foreground=RANKS[r]["colour"], font=self.f_bold)

    def _tree(self, parent, columns, widths, height=6):
        frame = ttk.Frame(parent)
        tree = ttk.Treeview(frame, columns=columns, show="headings", height=height, selectmode="browse")
        for col, w in zip(columns, widths):
            tree.heading(col, text=col)
            tree.column(col, width=w, anchor="w", stretch=(col == columns[-1]))
        bar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=bar.set)
        tree.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        for r in RANKS:
            tree.tag_configure(r, foreground=RANKS[r]["colour"])
        return frame, tree

    def _tab_options(self, nb):
        tab = ttk.Frame(nb, padding=12)
        nb.add(tab, text="Greener options")
        self.blend_note = ttk.Label(tab, text="", style="Muted.TLabel")
        self.blend_note.pack(anchor="w")
        frame, self.opt_tree = self._tree(tab, ["Type", "Proposal", "Score", "Match", "Result"], [150, 430, 100, 110, 200])
        frame.pack(fill="both", expand=True, pady=6)
        self.opt_tree.bind("<<TreeviewSelect>>", self.show_option_reason)
        self.opt_why = ttk.Label(tab, text="", style="Muted.TLabel", wraplength=1100, justify="left")
        self.opt_why.pack(anchor="w")
        ttk.Button(tab, text="Apply selected option", style="Accent.TButton", command=self.apply_option).pack(anchor="w", pady=(6, 0))

    def _tab_starters(self, nb):
        tab = ttk.Frame(nb, padding=12)
        nb.add(tab, text="Start from the analyte")
        row = ttk.Frame(tab)
        row.pack(anchor="w")
        ttk.Label(row, text="Analyte polarity").pack(side="left")
        ttk.Combobox(row, state="readonly", textvariable=self.an_polarity, width=28,
                     values=list(POLARITY_CHOICES.values())).pack(side="left", padx=(6, 18))
        ttk.Label(row, text="Acid or base character").pack(side="left")
        ttk.Combobox(row, state="readonly", textvariable=self.an_nature, width=12,
                     values=list(NATURE_CHOICES.values())).pack(side="left", padx=6)
        frame, self.start_tree = self._tree(tab, ["Starting mobile phase", "Score", "Note"], [460, 80, 330], height=3)
        frame.pack(fill="x", pady=8)
        ttk.Button(tab, text="Load selected", style="Accent.TButton", command=self.apply_starter).pack(anchor="w")
        self.advice = ttk.Label(tab, text="", justify="left", wraplength=1100)
        self.advice.pack(anchor="w", pady=(12, 0))

    def _tab_map(self, nb):
        tab = ttk.Frame(nb, padding=12)
        nb.add(tab, text="Polarity map")
        ttk.Label(tab, style="Muted.TLabel", wraplength=1100, justify="left",
                  text="Laid out like a plate: one track per CHEM21 ranking, height by Snyder polarity index P' "
                       "(0 at the bottom, water at 10.2 at the top). Violet bands are in your mixture; the dashed "
                       "line is the mixture's polarity. Look along the line for a greener neighbour.").pack(anchor="w")
        self.map = tk.Canvas(tab, bg=self.PLATE, highlightthickness=0, height=300)
        self.map.pack(fill="both", expand=True, pady=(8, 0))
        self.map.bind("<Configure>", lambda e: self.draw_map())

    def _tab_reference(self, nb):
        tab = ttk.Frame(nb, padding=12)
        nb.add(tab, text="Solvent reference")
        ttk.Label(tab, style="Muted.TLabel", wraplength=1100, justify="left",
                  text="S, H, E are the CHEM21 safety, health and environment scores (1 best, 10 worst). 'Default "
                       "ranking' is what the scoring rule alone gives, shown where the guide's authors changed it. "
                       "Group is the Snyder selectivity group, e0 the strength on silica, and Eco PP the Analytical "
                       "Eco-Scale hazard points (GHS pictograms, doubled for the signal word Danger).").pack(anchor="w")
        frame, self.ref_tree = self._tree(tab, TABLE_HEADINGS, [180, 125, 115, 34, 34, 34, 44, 52, 44, 58, 48, 360], height=8)
        frame.pack(fill="both", expand=True, pady=6)
        for s, row in zip(SOLVENT_LIST, solvent_table_rows()):
            self.ref_tree.insert("", "end", iid=s.key, values=row, tags=(s.rank,))
        btns = ttk.Frame(tab)
        btns.pack(anchor="w")
        ttk.Button(btns, text="Add selected to mixture", command=self.add_from_reference).pack(side="left")
        ttk.Button(btns, text="Export table as CSV", command=self.export_csv).pack(side="left", padx=8)

    def _tab_report(self, nb):
        tab = ttk.Frame(nb, padding=12)
        nb.add(tab, text="Report and comparison")
        row = ttk.Frame(tab)
        row.pack(anchor="w")
        ttk.Button(row, text="Set current mixture as baseline", command=self.set_baseline).pack(side="left")
        ttk.Button(row, text="Clear baseline", command=self.clear_baseline).pack(side="left", padx=8)
        ttk.Label(row, text="Runs per year").pack(side="left", padx=(16, 4))
        ttk.Entry(row, textvariable=self.runs, width=7).pack(side="left")
        ttk.Button(row, text="Copy report", command=self.copy_report).pack(side="left", padx=(16, 0))
        ttk.Button(row, text="Save report (PDF, HTML or text)", style="Accent.TButton",
                   command=self.save_report).pack(side="left", padx=8)
        eco = ttk.Frame(tab)
        eco.pack(anchor="w", pady=(8, 0))
        ttk.Label(eco, text="Eco-Scale settings:  waste").pack(side="left")
        ttk.Combobox(eco, state="readonly", textvariable=self.waste, width=14,
                     values=list(WASTE_LABELS.values())).pack(side="left", padx=(6, 16))
        ttk.Label(eco, text="Penalty points of everything else (sample preparation, derivatisation)").pack(side="left")
        ttk.Entry(eco, textvariable=self.other_pp, width=5).pack(side="left", padx=6)
        self.report = tk.Text(tab, wrap="none", font=self.f_mono, bg=self.SURFACE, fg=self.INK, relief="flat",
                              padx=10, pady=8, highlightthickness=1, highlightbackground=self.LINE, height=10)
        self.report.pack(fill="both", expand=True, pady=(8, 0))

    def _tab_compare(self, nb):
        tab = ttk.Frame(nb, padding=12)
        nb.add(tab, text="Compare methods")
        ttk.Label(tab, style="Muted.TLabel", wraplength=1100, justify="left",
                  text="Collect mobile phases here to see them side by side. Save the list to a file to carry on "
                       "later, or to share it; the file also opens in text mode with --load.").pack(anchor="w")
        row = ttk.Frame(tab)
        row.pack(anchor="w", pady=(8, 0))
        ttk.Label(row, text="Name (optional)").pack(side="left")
        ttk.Entry(row, textvariable=self.method_name, width=22).pack(side="left", padx=6)
        ttk.Button(row, text="Add current mixture", style="Accent.TButton", command=self.add_method).pack(side="left")
        ttk.Button(row, text="Load selected into builder", command=self.load_method).pack(side="left", padx=8)
        ttk.Button(row, text="Remove selected", command=self.remove_method).pack(side="left")
        frame, self.cmp_tree = self._tree(
            tab, ["Name", "Mobile phase", "Plate", "Verdict", "Green score", "Eco-Scale", "P'", "Hazardous"],
            [140, 350, 66, 140, 90, 80, 46, 86], height=6)
        frame.pack(fill="both", expand=True, pady=8)
        row = ttk.Frame(tab)
        row.pack(anchor="w")
        ttk.Button(row, text="Open a methods file", command=self.open_methods).pack(side="left")
        ttk.Button(row, text="Save methods to a file", command=self.save_methods_file).pack(side="left", padx=8)
        ttk.Button(row, text="Save comparison report (PDF, HTML or text)",
                   command=self.save_comparison).pack(side="left")
        self.cmp_note = ttk.Label(tab, text="", style="Muted.TLabel", wraplength=1100, justify="left")
        self.cmp_note.pack(anchor="w", pady=(8, 0))

    # ---- mixture rows ---------------------------------------------------------
    def get_mixture(self):
        """Read the rows into [(solvent_key, parts), ...]."""
        return [(NAME_TO_KEY[r["name"].get()], self._number(r["parts"].get())) for r in self.rows]

    @staticmethod
    def _number(text, default=0.0):
        try:
            return max(0.0, float(text))
        except ValueError:
            return default

    def set_mixture(self, mixture, plate=None, remember=True):
        """Replace all rows with a new mixture (used by presets, swaps, undo)."""
        if remember:
            self.undo_stack.append((self.get_mixture(), self.plate.get()))
        self._busy = True
        self.rows = [{"name": tk.StringVar(value=SOLVENTS[k].name), "parts": tk.StringVar(value=fmt(p))}
                     for k, p in mixture[:self.MAX_ROWS]]
        if plate:
            self.plate.set(plate)
        self._busy = False
        self._build_rows()
        self.refresh()

    def _build_rows(self):
        for w in self.rows_frame.winfo_children():
            w.destroy()
        for col, text in enumerate(("Solvent", "Parts", "% v/v", "Volume")):
            ttk.Label(self.rows_frame, text=text, style="CardMuted.TLabel").grid(row=0, column=col + 1, sticky="w", padx=4)
        names = [s.name for s in SOLVENT_LIST]
        for i, r in enumerate(self.rows, start=1):
            r["stripe"] = tk.Frame(self.rows_frame, width=5, height=24)
            r["stripe"].grid(row=i, column=0, sticky="ns", pady=2)
            ttk.Combobox(self.rows_frame, state="readonly", values=names, textvariable=r["name"], width=28).grid(row=i, column=1, padx=4, pady=2)
            ttk.Entry(self.rows_frame, textvariable=r["parts"], width=8, justify="right").grid(row=i, column=2, padx=4)
            r["pct"] = ttk.Label(self.rows_frame, text="", style="Card.TLabel", width=7, anchor="e", font=self.f_mono)
            r["pct"].grid(row=i, column=3, padx=4)
            r["ml"] = ttk.Label(self.rows_frame, text="", style="Card.TLabel", width=10, anchor="e", font=self.f_mono)
            r["ml"].grid(row=i, column=4, padx=4)
            ttk.Button(self.rows_frame, text="Remove", width=8, command=lambda i=i - 1: self.remove_row(i)).grid(row=i, column=5, padx=4)
            r["name"].trace_add("write", lambda *_: self.refresh())
            r["parts"].trace_add("write", lambda *_: self.refresh())

    def add_row(self, key=None):
        mix = self.get_mixture()
        if len(mix) >= self.MAX_ROWS:
            return
        used = {k for k, _ in mix}
        if key is None:
            key = next((k for k in ("ethanol", "etoac", "water", "heptane", "acetone", "ipa") if k not in used), "ethanol")
        if key not in used:
            self.set_mixture(mix + [(key, 1)])

    def remove_row(self, index):
        mix = self.get_mixture()
        del mix[index]
        self.set_mixture(mix)

    def undo(self):
        if self.undo_stack:
            mix, plate = self.undo_stack.pop()
            self.set_mixture(mix, plate, remember=False)

    def load_preset(self, _event=None):
        _, plate, mix = PRESETS[self.preset_box.current()]
        self.set_mixture(mix, plate)

    # ---- refresh everything ---------------------------------------------------
    def refresh(self):
        if self._busy:
            return
        mix, plate = self.get_mixture(), self.plate.get()
        volume = self._number(self.volume.get(), 10.0) or 10.0
        a = self.last = assess(mix, plate)
        total = sum(p for _, p in mix)
        for r, (key, parts) in zip(self.rows, mix):
            frac = parts / total if total else 0
            r["stripe"].configure(bg=RANKS[SOLVENTS[key].rank]["colour"])
            r["pct"].configure(text=f"{frac * 100:.0f}%" if total else "")
            r["ml"].configure(text=f"{frac * volume:.2f} mL" if total else "")
        self.add_btn.state(["disabled"] if len(self.rows) >= self.MAX_ROWS else ["!disabled"])
        self.undo_btn.state(["!disabled"] if self.undo_stack else ["disabled"])

        if a.total_parts == 0:
            self.verdict_pill.configure(text=" No volumes yet ", bg=self.MUTED)
            self.mix_label.configure(text="Give at least one solvent a number of parts.")
            self.verdict_text.configure(text="")
            self.score_label.configure(text="-", fg=self.MUTED)
            self.legend.configure(text="")
            self.stats.configure(text="")
        else:
            colour = RANKS[a.verdict_rank]["colour"]
            self.verdict_pill.configure(text=f" {a.verdict_label} ", bg=colour)
            self.mix_label.configure(text=mixture_name(mix))
            self.verdict_text.configure(text=a.verdict_text)
            self.score_label.configure(text=str(a.score), fg=colour)
            self.legend.configure(text=composition_text(a))
            lines = []
            if a.safety is not None:
                lines.append(f"Safety {a.safety:4.1f}    Health {a.health:4.1f}    Environment {a.env:4.1f}    (1 best, 10 worst)")
            if a.polarity is not None:
                excl = f"  without {lower_first(', '.join(a.polarity_excluded))}" if a.polarity_excluded else ""
                lines.append(f"Polarity P' {a.polarity:.1f}{excl}")
            profile = selectivity_profile(mix)
            if profile:
                lines.append(f"Selectivity {profile_text(profile)}")
            e = eco_scale(mix, volume, **self.eco_options())
            lines.append(f"Eco-Scale {e.score} / 100  {e.label.lower()} (mobile phase and waste)")
            self.stats.configure(text="\n".join(lines))
        self.draw_bar()

        self.flags.configure(state="normal")
        self.flags.delete("1.0", "end")
        marks = {HH: "!!  ", HAZ: "!!  ", PROB: "!   ", UNR: "i   ", REC: "ok  "}
        for level, text in a.flags:
            self.flags.insert("end", marks[level], level)
            self.flags.insert("end", text + "\n\n")
        self.flags.configure(state="disabled")

        self.fill_options(mix, plate)
        self.fill_starters(plate)
        self.draw_map()
        self.fill_report(mix, plate, volume)
        self.fill_compare()

    def eco_options(self):
        """The Eco-Scale settings chosen on the report tab."""
        treatment = next(k for k, v in WASTE_LABELS.items() if v == self.waste.get())
        return {"waste_treatment": treatment, "other_pp": int(self._number(self.other_pp.get()))}

    def current_method(self, name=""):
        volume = self._number(self.volume.get(), 10.0) or 10.0
        return make_method(name, [(k, p) for k, p in self.get_mixture() if p > 0], self.plate.get(),
                           volume, int(self._number(self.runs.get())))

    def draw_bar(self):
        """Stacked bar: share of the volume in each CHEM21 ranking."""
        self.bar.delete("all")
        width, x = max(self.bar.winfo_width(), 50), 0.0
        for r in RANKS:
            f = self.last.rank_fractions.get(r, 0) if self.last.total_parts else 0
            if f > 0:
                self.bar.create_rectangle(x, 0, x + f * width, 16, fill=RANKS[r]["colour"], width=0)
                x += f * width

    def fill_options(self, mix, plate):
        self.opt_tree.delete(*self.opt_tree.get_children())
        self.option_data.clear()
        self.opt_why.configure(text="Select a row to see the reasoning.")
        options, target, kept = all_options(mix, plate)
        for o in options:
            iid = self.opt_tree.insert("", "end", tags=(o["rank"],), values=(
                o["type"], o["proposal"], f"{o['before']} -> {o['after']}", o["match"], o["result"]))
            self.option_data[iid] = (o["mixture"], o["why"])
        note = "" if target is None else f"Blends target P' {target:.1f}" + (f"; {lower_first(' and '.join(kept))} kept." if kept else ".")
        if note:
            note += "  Match: for a swap, how closely the new solvent behaves like the old one; for a blend, how much of its selectivity groups it shares with your mixture."
        if not self.option_data:
            note = "No greener swap or blend found for this mixture. Keep any problematic share as low as the separation allows."
        self.blend_note.configure(text=note)

    def show_option_reason(self, _event=None):
        sel = self.opt_tree.selection()
        if sel:
            self.opt_why.configure(text=self.option_data[sel[0]][1])

    def apply_option(self):
        sel = self.opt_tree.selection()
        if sel:
            self.set_mixture(self.option_data[sel[0]][0])

    def fill_starters(self, plate):
        pol = next(k for k, v in POLARITY_CHOICES.items() if v == self.an_polarity.get())
        nat = next(k for k, v in NATURE_CHOICES.items() if v == self.an_nature.get())
        self.start_tree.delete(*self.start_tree.get_children())
        self.starter_data.clear()
        for s in suggest_starters(plate, pol, nat):
            iid = self.start_tree.insert("", "end", values=(ratio_text(s["mixture"]), s["score"], s["note"]))
            self.starter_data[iid] = s["mixture"]
        head = f"Reading the first plate on {PLATES[plate]}:\n"
        self.advice.configure(text=head + "\n".join(f"   {k}:  {v}" for k, v in tuning_advice(plate)))

    def apply_starter(self):
        sel = self.start_tree.selection()
        if sel:
            self.set_mixture(self.starter_data[sel[0]])

    def draw_map(self):
        """Solvents as bands on a plate: track = ranking, height = polarity P'."""
        c = self.map
        c.delete("all")
        W, H = max(c.winfo_width(), 400), max(c.winfo_height(), 200)
        left, right, top, bottom = 34, 18, 30, 12
        track_w = (W - left - right) / 4
        y = lambda p: top + (1 - p / 10.6) * (H - top - bottom)
        in_mix = {comp.solvent.key for comp in self.last.components}
        for t in (0, 2, 4, 6, 8, 10):
            c.create_line(left, y(t), W - right, y(t), fill="#a9d596")
            c.create_text(left - 6, y(t), text=str(t), anchor="e", fill=self.PLATE_INK, font=self.f_map)
        for i, rank in enumerate((REC, PROB, HAZ, HH)):
            x0 = left + i * track_w
            if i:
                c.create_line(x0, top - 22, x0, H - bottom, fill=self.PLATE_INK, dash=(2, 4))
            c.create_text(x0 + 8, top - 14, text=RANKS[rank]["label"], anchor="w", fill=self.PLATE_INK, font=self.f_bold)
            items = sorted((s for s in SOLVENT_LIST if s.rank == rank and s.polarity is not None), key=lambda s: -s.polarity)
            label_y = spread_labels([y(s.polarity) for s in items], 13, top + 2, H - bottom)
            for s, ly in zip(items, label_y):
                by, hot = y(s.polarity), s.key in in_mix
                colour = self.PLATE_MARK if hot else "#3f5c49"
                if abs(ly - by) > 2.5:
                    c.create_line(x0 + 30, by, x0 + 36, ly, fill="#6f9a78")
                c.create_rectangle(x0 + 8, by - (3 if hot else 2), x0 + 30, by + (3 if hot else 2), fill=colour, width=0)
                c.create_text(x0 + 38, ly, text=s.short, anchor="w", fill=colour, font=self.f_bold if hot else self.f_map)
        if self.last.polarity is not None:
            my = y(self.last.polarity)
            c.create_line(left, my, W - right, my, fill=self.PLATE_MARK, dash=(6, 4), width=2)
            c.create_polygon(W - right + 1, my, W - right + 11, my - 6, W - right + 11, my + 6, fill=self.PLATE_MARK)

    # ---- reference, baseline, report -------------------------------------------
    def add_from_reference(self):
        sel = self.ref_tree.selection()
        if sel:
            self.add_row(sel[0])

    def export_csv(self):
        path = filedialog.asksaveasfilename(defaultextension=".csv", initialfile="hptlc_solvent_reference.csv",
                                            filetypes=[("CSV file", "*.csv")])
        if path:
            with open(path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(TABLE_HEADINGS)
                writer.writerows(solvent_table_rows())

    def set_baseline(self):
        self.baseline = (self.get_mixture(), self.plate.get())
        self.refresh()

    def clear_baseline(self):
        self.baseline = None
        self.refresh()

    def fill_report(self, mix, plate, volume):
        text = format_report(mix, plate, volume, int(self._number(self.runs.get())), self.baseline, self.eco_options())
        self.report.configure(state="normal")
        self.report.delete("1.0", "end")
        self.report.insert("1.0", text)
        self.report.configure(state="disabled")

    def copy_report(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.report.get("1.0", "end").strip())

    REPORT_TYPES = [("PDF file", "*.pdf"), ("HTML page", "*.html"), ("Text file", "*.txt")]

    def save_report(self):
        """Save the report of the current mixture; the file ending picks the format."""
        path = filedialog.asksaveasfilename(defaultextension=".pdf", initialfile="green_mobile_phase_report",
                                            filetypes=self.REPORT_TYPES)
        if not path:
            return
        mix, plate = self.get_mixture(), self.plate.get()
        if path.lower().endswith((".html", ".htm")):
            save_report(path, [self.current_method()], self.eco_options())
            return
        text = self.report.get("1.0", "end").strip() + "\n\n" + options_text(mix, plate)
        if path.lower().endswith(".pdf"):
            text_to_pdf(text, path)
        else:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text + "\n")

    # ---- compare methods ------------------------------------------------------
    def fill_compare(self, keep_selection=True):
        selected = self.cmp_tree.selection() if keep_selection else ()
        self.cmp_tree.delete(*self.cmp_tree.get_children())
        rows = comparison_rows(self.methods, self.eco_options())
        for i, r in enumerate(rows):
            self.cmp_tree.insert("", "end", iid=str(i), tags=(r["rank"],), values=(
                r["name"] if r["name"] != r["mixture"] else f"Method {i + 1}", r["mixture"],
                "Silica" if r["plate"] == "np" else "RP-18", r["verdict"], r["score"], r["eco"],
                "-" if r["polarity"] is None else f"{r['polarity']:.1f}", f"{round(r['hazardous'] * 100)}%"))
        if selected and self.cmp_tree.exists(selected[0]):
            self.cmp_tree.selection_set(selected[0])   # rebuilding the rows must not drop the selection
        if len(rows) > 1:
            best = max(range(len(rows)), key=lambda i: (rows[i]["score"], rows[i]["eco"]))
            self.cmp_note.configure(text=f"Highest green score: row {best + 1}. Green score and Eco-Scale can disagree, "
                                         "because the Eco-Scale counts hazard pictograms and does not tell a suspected "
                                         "carcinogen from a flammable liquid. Read the verdict before choosing.")
        else:
            self.cmp_note.configure(text="" if rows else "Nothing here yet. Build a mobile phase above and click Add current mixture.")

    def add_method(self):
        method = self.current_method(self.method_name.get().strip())
        if method["mixture"]:
            self.methods.append(method)
            self.method_name.set("")
            self.fill_compare()

    def remove_method(self):
        sel = self.cmp_tree.selection()
        if sel:
            del self.methods[int(sel[0])]
            self.fill_compare(keep_selection=False)

    def load_method(self):
        sel = self.cmp_tree.selection()
        if sel:
            m = self.methods[int(sel[0])]
            self.volume.set(fmt(m["volume"]))
            self.set_mixture(m["mixture"], m["plate"])

    def open_methods(self):
        path = filedialog.askopenfilename(filetypes=[("Methods file", "*.json"), ("All files", "*.*")])
        if not path:
            return
        try:
            self.methods += load_methods(path)
        except (ValueError, OSError) as err:
            self.cmp_note.configure(text=f"Could not open the file: {err}")
            return
        self.fill_compare()

    def save_methods_file(self):
        if not self.methods:
            return
        path = filedialog.asksaveasfilename(defaultextension=".json", initialfile="hptlc_methods.json",
                                            filetypes=[("Methods file", "*.json")])
        if path:
            save_methods(path, self.methods)

    def save_comparison(self):
        if not self.methods:
            return
        path = filedialog.asksaveasfilename(defaultextension=".pdf", initialfile="mobile_phase_comparison",
                                            filetypes=self.REPORT_TYPES)
        if path:
            save_report(path, self.methods, self.eco_options())


# =============================================================================
# MAIN
# =============================================================================

def main(argv=None):
    parser = argparse.ArgumentParser(description="Green mobile phase selector for HPTLC.")
    parser.add_argument("--mix", action="append", metavar="TEXT",
                        help='mobile phase as text, e.g. "toluene:5, ethyl acetate:4, formic acid:1". '
                             "Give --mix several times to compare mobile phases")
    parser.add_argument("--plate", choices=["np", "rp"], default="np", help="np = silica gel (default), rp = RP-18")
    parser.add_argument("--volume", type=float, default=10.0, help="mL to prepare (default 10)")
    parser.add_argument("--runs", type=int, default=0, help="runs per year, for the annual solvent use")
    parser.add_argument("--load", metavar="FILE", help="read mobile phases from a methods file saved by this tool")
    parser.add_argument("--save", metavar="FILE", help="save the mobile phases as a methods file (JSON)")
    parser.add_argument("--html", metavar="FILE", help="also write the report as an HTML page")
    parser.add_argument("--pdf", metavar="FILE", help="also write the report as a PDF file")
    parser.add_argument("--waste", choices=list(WASTE_TREATMENTS), default="none",
                        help="Eco-Scale: what happens to the waste (default: none = no treatment)")
    parser.add_argument("--energy-pp", type=int, choices=[0, 1, 2], default=0,
                        help="Eco-Scale energy points: 0 = up to 0.1 kWh per sample (default), 1 = up to 1.5, 2 = more")
    parser.add_argument("--occupational-pp", type=int, choices=[0, 3], default=0,
                        help="Eco-Scale occupational hazard: 0 = closed process (default), 3 = vapours reach the air")
    parser.add_argument("--other-pp", type=int, default=0,
                        help="Eco-Scale penalty points of everything else (sample preparation, derivatisation)")
    parser.add_argument("--list", action="store_true", help="print the solvent reference table")
    parser.add_argument("--selftest", action="store_true", help="check the calculations")
    parser.add_argument("--version", action="version", version=f"green_hptlc_selector {__version__}")
    args = parser.parse_args(argv)
    eco_options = {"waste_treatment": args.waste, "energy_pp": args.energy_pp,
                   "occupational_pp": args.occupational_pp, "other_pp": args.other_pp}

    if args.selftest:
        self_test()
    elif args.list:
        print(f"{'Solvent':<26}{'Final ranking':<18}{'Default':<14}{'S':>3}{'H':>3}{'E':>3}{'P':>6}{'Group':>7}{'e0':>6}{'EcoPP':>7}{'bp':>5}")
        for row in solvent_table_rows():
            print(f"{row[0]:<26}{row[1]:<18}{row[2]:<14}{row[3]!s:>3}{row[4]!s:>3}{row[5]!s:>3}{row[6]:>6}{row[7]:>7}"
                  f"{row[8]:>6}{row[9]!s:>7}{row[10]!s:>5}")
    elif args.mix or args.load:
        try:
            methods = load_methods(args.load) if args.load else []
            methods += [make_method("", parse_mixture(text), args.plate, args.volume, args.runs) for text in args.mix or []]
        except (ValueError, OSError) as err:
            sys.exit(str(err))
        print(full_text_report(methods, eco_options))
        for path in (args.html, args.pdf):
            if path:
                save_report(path, methods, eco_options)
                print(f"\nWrote {path}")
        if args.save:
            save_methods(args.save, methods)
            print(f"\nSaved {len(methods)} mobile phase(s) to {args.save}")
    elif HAVE_TK:
        root = tk.Tk()
        App(root)
        root.mainloop()
    else:
        sys.exit('This Python has no tkinter, so the window cannot open.\n'
                 'Use the text mode instead, for example:\n'
                 '  python green_hptlc_selector.py --mix "toluene:5, ethyl acetate:4, formic acid:1"')


if __name__ == "__main__":
    main()

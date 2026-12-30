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
4. Suggests greener single-solvent swaps.
5. Builds greener two-solvent blends that keep the same polarity.
6. Suggests a starting mobile phase when no method exists yet.
7. Compares a new mobile phase against a baseline and writes a report.

How the program is organised
----------------------------
PART 1  Solvent database        (the data)
PART 2  CHEM21 ranking rule     (scores -> ranking)
PART 3  Assessment engine       (the calculations)
PART 4  Suggestion engine       (swaps, blends, starting points)
PART 5  Report and command line (text output)
PART 6  Desktop window          (tkinter interface)

How to run
----------
    python green_hptlc_selector.py                    open the window
    python green_hptlc_selector.py --mix "toluene:5, ethyl acetate:4, formic acid:1"
    python green_hptlc_selector.py --list             print the solvent table
    python green_hptlc_selector.py --selftest         check the calculations

Only the Python standard library is used. Nothing needs to be installed.

Sources
-------
CHEM21 guide : D. Prat et al., Green Chem., 2016, 18, 288-296.
               doi:10.1039/C5GC01008J
Polarity P'  : L. R. Snyder, J. Chromatogr. Sci., 1978, 16, 223-234.

Important limits
----------------
* The solvent data were typed in from the published guide. Check any value
  against the original paper before citing it.
* The "green score" is a screening index defined in this program. It is not a
  published metric. For a thesis or paper, report an established metric
  (AGREE, GAPI, Analytical Eco-Scale) alongside it.
* Matching P' matches eluent strength only roughly. Every suggestion must be
  confirmed on a real plate.
"""

from __future__ import annotations

import argparse
import csv
import sys
from dataclasses import dataclass, field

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


def suggest_swaps(mixture, plate: str = "np"):
    """Greener one-for-one replacements for each solvent in the mixture."""
    before = assess(mixture, plate)
    out = []
    for c in before.components:
        for new_key, why in SWAPS.get(c.solvent.key, []):
            new_mix = replace_solvent(mixture, c.solvent.key, new_key)
            out.append({"old": c.solvent, "new": SOLVENTS[new_key], "why": why,
                        "before": before.score, "after": assess(new_mix, plate).score,
                        "mixture": new_mix})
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
                       "verdict": b.verdict_label, "rank": b.verdict_rank})
    blends.sort(key=lambda b: -b["score"])
    return a.polarity, blends[:5], [c.solvent.name for c in modifiers]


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


def format_report(mixture, plate="np", volume=10.0, runs_per_year=0, baseline=None) -> str:
    """Plain-text report for a lab notebook or thesis appendix."""
    a = assess(mixture, plate)
    if a.total_parts == 0:
        return "No mobile phase entered yet."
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
                    f"{'Green score':<16}{b.score:>14}{a.score:>14}"]
            for label, x, y in (("Safety", b.safety, a.safety), ("Health", b.health, a.health),
                                ("Environment", b.env, a.env), ("Polarity P'", b.polarity, a.polarity)):
                out.append(f"{label:<16}{(f'{x:.1f}' if x is not None else '-'):>14}{(f'{y:.1f}' if y is not None else '-'):>14}")
            out += [f"Baseline : {mixture_name(b_mix)}  [{b.verdict_label}]",
                    f"Current  : {mixture_name(mixture)}  [{a.verdict_label}]"]

    out += ["", "Method: rankings and S/H/E scores from the CHEM21 guide (Prat et al.,",
            "Green Chem. 2016, 18, 288). Green score = volume-weighted points",
            "(recommended 100, problematic 50, hazardous 15, highly hazardous 0);",
            "a screening index of this tool, not a published metric. P' = volume-",
            "weighted Snyder polarity index of the base solvents. Confirm on a plate."]
    return "\n".join(out)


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
                     s.group or "-", "-" if s.bp is None else s.bp, s.note])
    return rows


TABLE_HEADINGS = ["Solvent", "Final ranking", "Default ranking", "S", "H", "E", "P'", "Group", "bp C", "Note"]


def print_cli(mixture, plate, volume, runs):
    print(format_report(mixture, plate, volume, runs))
    swaps = suggest_swaps(mixture, plate)
    if swaps:
        print("\nGreener swaps")
        for s in swaps:
            print(f"  {s['old'].name} -> {s['new'].name}   score {s['before']} -> {s['after']}\n      {s['why']}")
    target, blends, kept = suggest_blends(mixture, plate)
    if blends:
        print(f"\nGreen blends at the same polarity (target P' {target:.1f})")
        for b in blends:
            print(f"  {ratio_text(b['mixture'])}   score {b['score']}  [{b['verdict']}]")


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
        root.geometry("1220x860")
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
        self._busy = False
        self.last = Assessment()

        self._fonts()
        self._style()
        self._layout()
        for var in (self.plate, self.volume, self.runs, self.an_polarity, self.an_nature):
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
                  text="Rates a mobile phase with the CHEM21 solvent guide and proposes greener solvents at the same polarity.").pack(anchor="w")

        self._builder(root)
        self._verdict(root)

        nb = ttk.Notebook(root)
        nb.grid(row=2, column=0, columnspan=2, sticky="nsew", padx=18, pady=(4, 16))
        self._tab_options(nb)
        self._tab_starters(nb)
        self._tab_map(nb)
        self._tab_reference(nb)
        self._tab_report(nb)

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
        frame, self.opt_tree = self._tree(tab, ["Type", "Proposal", "Score", "Result"], [130, 430, 110, 200])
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
                       "ranking' is what the scoring rule alone gives, shown where the guide's authors changed it.").pack(anchor="w")
        frame, self.ref_tree = self._tree(tab, TABLE_HEADINGS, [190, 130, 120, 36, 36, 36, 46, 56, 50, 500], height=8)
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
        ttk.Button(row, text="Save report as text file", command=self.save_report).pack(side="left", padx=8)
        self.report = tk.Text(tab, wrap="none", font=self.f_mono, bg=self.SURFACE, fg=self.INK, relief="flat",
                              padx=10, pady=8, highlightthickness=1, highlightbackground=self.LINE, height=10)
        self.report.pack(fill="both", expand=True, pady=(8, 0))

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
        for s in suggest_swaps(mix, plate):
            iid = self.opt_tree.insert("", "end", tags=(s["new"].rank,), values=(
                "Swap one solvent", f"{s['old'].name}  ->  {s['new'].name}", f"{s['before']} -> {s['after']}",
                f"{RANKS[s['old'].rank]['label']} to {RANKS[s['new'].rank]['label'].lower()}"))
            self.option_data[iid] = (s["mixture"], s["why"])
        target, blends, kept = suggest_blends(mix, plate)
        for b in blends:
            iid = self.opt_tree.insert("", "end", tags=(b["rank"],), values=(
                "Same-polarity blend", ratio_text(b["mixture"]), f"{b['before']} -> {b['score']}", b["verdict"]))
            self.option_data[iid] = (b["mixture"], f"Two-solvent green blend calculated to match P' {target:.1f}. "
                                     "Polarity matches strength only roughly, so confirm on a plate.")
        note = "" if target is None else f"Same-polarity blends target P' {target:.1f}" + (f"; {lower_first(' and '.join(kept))} kept." if kept else ".")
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
        text = format_report(mix, plate, volume, int(self._number(self.runs.get())), self.baseline)
        self.report.configure(state="normal")
        self.report.delete("1.0", "end")
        self.report.insert("1.0", text)
        self.report.configure(state="disabled")

    def copy_report(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.report.get("1.0", "end").strip())

    def save_report(self):
        path = filedialog.asksaveasfilename(defaultextension=".txt", initialfile="green_mobile_phase_report.txt",
                                            filetypes=[("Text file", "*.txt")])
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.report.get("1.0", "end").strip() + "\n")


# =============================================================================
# MAIN
# =============================================================================

def main(argv=None):
    parser = argparse.ArgumentParser(description="Green mobile phase selector for HPTLC.")
    parser.add_argument("--mix", help='mobile phase as text, e.g. "toluene:5, ethyl acetate:4, formic acid:1"')
    parser.add_argument("--plate", choices=["np", "rp"], default="np", help="np = silica gel (default), rp = RP-18")
    parser.add_argument("--volume", type=float, default=10.0, help="mL to prepare (default 10)")
    parser.add_argument("--runs", type=int, default=0, help="runs per year, for the annual solvent use")
    parser.add_argument("--list", action="store_true", help="print the solvent reference table")
    parser.add_argument("--selftest", action="store_true", help="check the calculations")
    args = parser.parse_args(argv)

    if args.selftest:
        self_test()
    elif args.list:
        print(f"{'Solvent':<26}{'Final ranking':<18}{'Default':<14}{'S':>3}{'H':>3}{'E':>3}{'P':>6}{'Group':>7}{'bp':>5}")
        for row in solvent_table_rows():
            print(f"{row[0]:<26}{row[1]:<18}{row[2]:<14}{row[3]!s:>3}{row[4]!s:>3}{row[5]!s:>3}{row[6]:>6}{row[7]:>7}{row[8]!s:>5}")
    elif args.mix:
        try:
            print_cli(parse_mixture(args.mix), args.plate, args.volume, args.runs)
        except ValueError as err:
            sys.exit(str(err))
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

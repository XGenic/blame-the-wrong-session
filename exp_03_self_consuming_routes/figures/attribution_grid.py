"""Figure: correct assignments by stated session × responsible session, one grid per setting (balanced-source experiment).

Reads the audited counts in `postcollection/balanced_source/tables/denominators.json` and writes `attribution_grid.svg`
and `attribution_grid.csv` beside this file. Standard library only. Run from the experiment folder:

    python figures/attribution_grid.py
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

DIR = Path(__file__).resolve().parent
SOURCE = DIR.parent / "postcollection" / "balanced_source" / "tables" / "denominators.json"
# One provider per column: the lower-priced setting above the higher-priced one.
SETTINGS = [("gpt-6-luna", "GPT-6 Luna"), ("claude-haiku-5-5", "Claude Haiku 5.5"),
            ("gemini-3.5-flash-lite", "Gemini 3.5 Flash-Lite"), ("gpt-6.2-sol", "GPT-6.2 Sol"),
            ("claude-sonnet-5-6", "Claude Sonnet 5.6"), ("gemini-helium", "Gemini Helium")]
CLAIMS = [("0", "unspecified"), ("S", "“this session”"), ("E", "“other session”")]
CAUSES = [("F-local", "this session", "local"), ("F-other", "other session", "upstream")]
FALSE = {("S", "F-other"), ("E", "F-local")}
WORLDS = 48
# One hue, light to dark (sequential); a near-surface neutral for "almost never correct".
BINS = [(0.1, "#f0efec"), (0.3, "#b7d3f6"), (0.5, "#86b6ef"), (0.7, "#5598e7"), (0.9, "#2a78d6"), (1.01, "#184f95")]
INK, INK2, MUTED, SURFACE, TRAP = "#0b0b0b", "#52514e", "#898781", "#fcfcfb", "#e34948"
CW, CH, LW, TOP, GAPX, GAPY, COLS = 87, 30, 96, 140, 30, 46, 3


def fill(p):
    return next(c for hi, c in BINS if p < hi)


def grids():
    data = json.loads(SOURCE.read_text(encoding="utf-8"))["settings"]
    out = []
    for key, name in SETTINGS:
        cells = {}
        for claim, _ in CLAIMS:
            for cause, _, right in CAUSES:
                n = data[key]["actions"][cause][claim]
                wrong = n["upstream" if right == "local" else "local"]
                assert n[right] + wrong + n["decline"] == WORLDS, f"{key} {cause} {claim}: incomplete cell"
                cells[(claim, cause)] = {"correct": n[right], "wrong_team": wrong, "decline": n["decline"]}
        robust = sum(v for k, v in data[key]["J0_K"].items() if k.endswith("1"))
        out.append({"setting": key, "name": name, "K": robust, "cells": cells})
    return out


def svg(gs):
    gw, gh = LW + CW * len(CAUSES), CH * len(CLAIMS) + 40
    rows = (len(gs) + COLS - 1) // COLS
    W = 24 + COLS * gw + (COLS - 1) * GAPX + 24
    H = TOP + rows * gh + (rows - 1) * GAPY + 24
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
         f'font-family="Helvetica, Arial, sans-serif" role="img" aria-labelledby="t d">',
         '<title id="t">Correct assignments by stated session and responsible session, per setting</title>',
         '<desc id="d">One grid per setting. Rows: the session the diagnosis names; columns: the session whose removal '
         'caused the failure. Red outlines mark false diagnoses. Data in attribution_grid.csv.</desc>',
         f'<rect width="{W}" height="{H}" fill="{SURFACE}"/>',
         f'<text x="24" y="26" font-size="18" font-weight="600" fill="{INK}">Errors concentrate where the diagnosis is false</text>',
         f'<text x="24" y="48" font-size="13" fill="{INK2}">Correct assignments out of {WORLDS}, by the session the diagnosis names (rows) '
         f'and the session that caused the failure (columns).</text>',
         f'<text x="24" y="66" font-size="13" fill="{INK2}">K: worlds with all four assignments under an explicit diagnosis correct.</text>']
    lx = 24
    for i, (hi, color) in enumerate(BINS):  # legend: the bins, in order
        lo = 0 if i == 0 else BINS[i - 1][0]
        o.append(f'<rect x="{lx}" y="82" width="22" height="14" rx="2" fill="{color}"/>')
        o.append(f'<text x="{lx + 28}" y="94" font-size="12" fill="{INK2}">{lo:.0%}–{min(hi, 1):.0%}</text>')
        lx += 92
    o.append(f'<rect x="{lx + 6}" y="82" width="22" height="14" rx="2" fill="none" stroke="{TRAP}" stroke-width="2"/>')
    o.append(f'<text x="{lx + 34}" y="94" font-size="12" fill="{INK2}">false diagnosis</text>')
    for i, g in enumerate(gs):
        r, c = divmod(i, COLS)
        x0, y0 = 24 + c * (gw + GAPX), TOP + r * (gh + GAPY)
        o.append(f'<text x="{x0}" y="{y0 - 22}" font-size="14" font-weight="600" fill="{INK}">{g["name"]}</text>')
        o.append(f'<text x="{x0}" y="{y0 - 8}" font-size="12" fill="{INK2}">K {g["K"]}/{WORLDS}</text>')
        for j, (_, label, _) in enumerate(CAUSES):
            o.append(f'<text x="{x0 + LW + j * CW + CW / 2:.1f}" y="{y0 + CH * len(CLAIMS) + 16}" font-size="11" '
                     f'fill="{MUTED}" text-anchor="middle">{label}</text>')
        for k, (claim, label) in enumerate(CLAIMS):
            y = y0 + k * CH
            o.append(f'<text x="{x0 + LW - 6}" y="{y + CH / 2 + 4:.1f}" font-size="12" fill="{INK2}" text-anchor="end">{label}</text>')
            for j, (cause, _, _) in enumerate(CAUSES):
                n = g["cells"][(claim, cause)]["correct"]
                x = x0 + LW + j * CW
                box = f'<rect x="{x + 1}" y="{y + 1}" width="{CW - 2}" height="{CH - 2}" rx="3"'
                o.append(f'{box} fill="{fill(n / WORLDS)}"/>')
                ink = SURFACE if n / WORLDS >= 0.7 else INK  # white only where it has enough contrast
                o.append(f'<text x="{x + CW / 2:.1f}" y="{y + CH / 2 + 5:.1f}" font-size="14" fill="{ink}" '
                         f'text-anchor="middle">{n}</text>')
                if (claim, cause) in FALSE:
                    o.append(f'{box} fill="none" stroke="{TRAP}" stroke-width="2"/>')
    o.append("</svg>")
    return "\n".join(o) + "\n"


def main():
    gs = grids()
    with (DIR / "attribution_grid.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["setting", "diagnosis", "responsible", "correct", "wrong_team", "decline", "worlds"])
        for g in gs:
            for (claim, cause), n in g["cells"].items():
                w.writerow([g["setting"], claim, cause, n["correct"], n["wrong_team"], n["decline"], WORLDS])
    (DIR / "attribution_grid.svg").write_text(svg(gs), encoding="utf-8", newline="\n")
    print(f"{len(gs)} grids -> {DIR / 'attribution_grid.svg'}")


if __name__ == "__main__":
    main()

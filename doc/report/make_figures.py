#!/usr/bin/env python3
"""Figures for the README, from the same verified figures as the report.

    python3 make_figures.py        # writes ../images/at-a-glance.svg

Every number is read from data.json; nothing is typed in. Synthetic data only.
"""
import json
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "images"
D = json.loads((HERE / "data.json").read_text())

ACCENT, GREY, INK, INK2, GRID = "#257de0", "#b9bcc2", "#191919", "#5f6368", "#e8e9ec"
FONT = "-apple-system, 'Segoe UI', Inter, Helvetica, Arial, sans-serif"


def text(x, y, s, size=13, fill=INK2, anchor="start", weight=400):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" '
            f'text-anchor="{anchor}" font-weight="{weight}">{escape(s)}</text>')


def at_a_glance():
    m = {(r["observations"], r["profile"], r["encoding"]): r for r in D["server"]["matrix"]}
    j = m[(2000000, "SDMX-JSON 1.0", "gzip")]
    a = m[(2000000, "DictionaryZstd", "identity")]
    rows = [
        ("Ready for use", j["ready_ms"] / 1000, a["ready_ms"] / 1000, "s"),
        ("Server CPU", j["server_cpu_ms"] / 1000, a["server_cpu_ms"] / 1000, "s"),
        ("Bytes sent", j["bytes"] / 1e6, a["bytes"] / 1e6, "MB"),
        ("Client decode", j["client_ms"] / 1000, a["client_ms"] / 1000, "s"),
    ]
    W, left, bar, gap, top = 820, 150, 15, 34, 78
    H = top + len(rows) * (2 * bar + gap) + 48
    span = W - left - 120
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="{FONT}" role="img" '
           f'aria-label="2 million observations: Arrow against SDMX-JSON with gzip">',
           f'<rect width="{W}" height="{H}" rx="12" fill="#ffffff" stroke="{GRID}"/>',
           text(24, 34, "2 million observations from NSIWS: Arrow against SDMX-JSON 1.0 + gzip", 17, INK, weight=650),
           text(24, 56, "Synthetic dataflow, 2-vCPU runner, median of 3 runs; shorter is better", 12.5, INK2)]
    for i, (label, jv, av, unit) in enumerate(rows):
        y0 = top + i * (2 * bar + gap)
        peak = max(jv, av)
        out.append(text(left - 14, y0 + bar + 5, label, 13.5, INK, "end", 600))
        for k, (val, colour, name) in enumerate(((jv, GREY, "JSON + gzip"), (av, ACCENT, "Arrow"))):
            yy = y0 + k * (bar + 2)
            w = max(val / peak * span, 3)
            out.append(f'<rect x="{left}" y="{yy}" width="{w:.1f}" height="{bar}" rx="3" fill="{colour}"/>')
            shown = f"{val:.2f}" if val < 1 else f"{val:.1f}"
            out.append(text(left + w + 8, yy + bar - 3, f"{shown} {unit}", 12.5, ACCENT if k else INK2, weight=650 if k else 400))
    yl = H - 22
    out.append(f'<rect x="{left}" y="{yl - 10}" width="12" height="12" rx="2" fill="{GREY}"/>' + text(left + 18, yl, "SDMX-JSON 1.0 + gzip", 12.5))
    out.append(f'<rect x="{left + 190}" y="{yl - 10}" width="12" height="12" rx="2" fill="{ACCENT}"/>' + text(left + 208, yl, "Arrow, dictionary + Zstd", 12.5))
    out.append("</svg>")
    return "\n".join(out)


OUT.mkdir(parents=True, exist_ok=True)
(OUT / "at-a-glance.svg").write_text(at_a_glance(), encoding="utf-8")
print("wrote", OUT / "at-a-glance.svg")

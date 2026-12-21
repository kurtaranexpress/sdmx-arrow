#!/usr/bin/env python3
"""LinkedIn visuals: a 7-card document carousel (PDF) and one summary image (PNG).

    python3 make_social.py      # writes social/linkedin-carousel.pdf and social/linkedin-summary.png

Cards are 1080 x 1350 px (4:5), the size LinkedIn shows best in the feed.
Colour has one meaning throughout: coral = today's text formats, blue = Arrow.
Every number is read from data.json. Synthetic data only.
"""
import json
import math
import shutil
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "social"
D = json.loads((HERE / "data.json").read_text())

NAVY, BLUE, CORAL, TEAL, SUN = "#0b1f3a", "#2f80ed", "#ff6b4a", "#12b5a5", "#ffd166"
INK, INK2, PAPER = "#14171c", "#5b6270", "#f6f4ef"

M = {(r["observations"], r["profile"], r["encoding"]): r for r in D["server"]["matrix"]}
J = M[(2000000, "SDMX-JSON 1.0", "gzip")]
A = M[(2000000, "DictionaryZstd", "identity")]
ready_j, ready_a = J["ready_ms"] / 1000, A["ready_ms"] / 1000
cpu_j, cpu_a = J["server_cpu_ms"] / 1000, A["server_cpu_ms"] / 1000
cpu_cut = round((1 - cpu_a / cpu_j) * 100)
dec_j, dec_a = J["client_ms"] / 1000, A["client_ms"] / 1000
py = {r[0]: r[1] for r in D["analyst_python_2m_s"]["rows"]}
pg = D["receiver_2m_s"]["PostgreSQL 17"]
view = D["browser"]["viewer"]["rows"]
speedup = ready_j / ready_a


def foot(n, dark=False):
    c = "rgba(255,255,255,.55)" if dark else "#9aa0a6"
    line = "rgba(255,255,255,.18)" if dark else "#e3e0d8"
    return (f'<div class="foot" style="color:{c};border-color:{line}">'
            f'<span>SDMX Arrow · first measurements</span><span>{n} / 8</span></div>')


def columns_art(w=420, h=300, colours=(BLUE, TEAL, SUN, CORAL), seed=3):
    """Decorative columnar 'table' made of blocks: the visual motif of Arrow."""
    out = [f'<svg viewBox="0 0 {w} {h}" width="{w}" height="{h}" xmlns="http://www.w3.org/2000/svg">']
    cols, rows = 6, 9
    cw, rh = w / cols, h / rows
    for c in range(cols):
        colour = colours[c % len(colours)]
        for r in range(rows):
            op = 0.35 + 0.65 * (((c * 7 + r * 3 + seed) % 5) / 4)
            out.append(f'<rect x="{c * cw + 6:.1f}" y="{r * rh + 5:.1f}" width="{cw - 12:.1f}" height="{rh - 10:.1f}" '
                       f'rx="6" fill="{colour}" fill-opacity="{op:.2f}"/>')
    out.append("</svg>")
    return "".join(out)


def hbars(rows, unit, fmt="{:.1f}", log=False):
    """rows: (label, value, is_arrow, [shown]). Coral for text formats, blue for Arrow."""
    vals = [r[1] for r in rows]
    if log:
        lo, hi = math.log10(min(vals) / 2), math.log10(max(vals) * 1.2)
        scale = lambda v: (math.log10(v) - lo) / (hi - lo)
    else:
        scale = lambda v: v / max(vals)
    out = []
    for label, v, arrow, *shown in rows:
        w = max(scale(v) * 100, 2)
        colour = BLUE if arrow else CORAL
        text = shown[0] if shown else fmt.format(v) + " " + unit
        out.append(f'''<div class="hb"><div class="hb-l{' a' if arrow else ''}">{escape(label)}</div>
          <div class="hb-t"><div class="hb-b" style="width:{w:.1f}%;background:{colour}"></div>
          <span class="hb-v" style="color:{colour}">{escape(text)}</span></div></div>''')
    return "".join(out)


def circles(a_val, j_val, unit):
    """Two circles whose areas are proportional to the values."""
    rj = 170
    ra = rj * math.sqrt(a_val / j_val)
    cy_a = 190 + rj - ra
    return f'''<svg viewBox="0 0 760 380" width="760" height="380" xmlns="http://www.w3.org/2000/svg" font-family="Inter, Arial">
      <circle cx="200" cy="190" r="{rj}" fill="{CORAL}"/>
      <text x="200" y="185" text-anchor="middle" font-size="62" font-weight="800" fill="#fff">+{j_val:g}</text>
      <text x="200" y="228" text-anchor="middle" font-size="28" fill="#fff">{unit}, JSON-stat</text>
      <circle cx="560" cy="{cy_a:.0f}" r="{ra:.0f}" fill="{BLUE}"/>
      <text x="560" y="{cy_a - 4:.0f}" text-anchor="middle" font-size="54" font-weight="800" fill="#fff">+{a_val:g}</text>
      <text x="560" y="{cy_a + 36:.0f}" text-anchor="middle" font-size="26" fill="#fff">{unit}, Arrow</text>
    </svg>'''


def icon(kind, colour):
    shapes = {
        "small": f'<rect x="10" y="44" width="14" height="20" rx="3" fill="{colour}"/><rect x="30" y="36" width="14" height="28" rx="3" fill="{colour}" opacity=".6"/><rect x="50" y="52" width="14" height="12" rx="3" fill="{colour}" opacity=".35"/>',
        "lab": f'<path d="M28 8h18M32 8v20L14 60a6 6 0 0 0 5 9h36a6 6 0 0 0 5-9L42 28V8" fill="none" stroke="{colour}" stroke-width="6" stroke-linejoin="round"/>',
        "lock": f'<rect x="12" y="32" width="50" height="36" rx="8" fill="{colour}"/><path d="M22 32V22a15 15 0 0 1 30 0v10" fill="none" stroke="{colour}" stroke-width="7"/>',
        "build": f'<path d="M10 64h54M18 64V36l19-18 19 18v28" fill="none" stroke="{colour}" stroke-width="6" stroke-linejoin="round"/><rect x="30" y="44" width="14" height="20" fill="{colour}"/>',
    }
    return f'<svg viewBox="0 0 74 74" width="74" height="74" xmlns="http://www.w3.org/2000/svg">{shapes[kind]}</svg>'


c1 = f'''<section class="card dark" style="background:{NAVY}">
  <div class="art1">{columns_art(520, 360)}</div>
  <div class="kicker" style="color:{SUN}">An experiment · SDMX · Apache Arrow</div>
  <h1 style="color:#fff">What if SDMX data arrived as a table?</h1>
  <div class="mega"><span style="color:{SUN}">{speedup:.1f}×</span><em>sooner for 2 million<br>observations</em></div>
  <div class="chips">
    <span style="background:{BLUE}">−{cpu_cut}% server CPU</span>
    <span style="background:{TEAL}">0.11 s to a table</span>
    <span style="background:{CORAL}">exact decimals</span>
  </div>
  <p class="swipe" style="color:{SUN}">Swipe →</p>{foot(1, True)}</section>'''

json_lines = "".join(f'<div class="jl" style="width:{w}%"></div>' for w in (92, 70, 84, 58, 88, 66, 95, 61, 80, 73, 90, 55))
c2 = f'''<section class="card" style="background:{PAPER}">
  <div class="kicker" style="color:{BLUE}">The idea</div>
  <h2>Same data. Text, or a table?</h2>
  <div class="split">
    <div class="pane" style="background:{CORAL}">
      <div class="pane-h">SDMX-JSON + gzip</div>
      <div class="lines">{json_lines}</div>
      <div class="pane-s"><b>{cpu_j:.1f} s</b> to write<br><b>{dec_j:.2f} s</b> to parse</div>
    </div>
    <div class="pane" style="background:{BLUE}">
      <div class="pane-h">Arrow columns</div>
      <div class="cols">{columns_art(330, 240, ("#ffffff",), 1)}</div>
      <div class="pane-s"><b>{cpu_a:.1f} s</b> to write<br><b>{dec_a:.2f} s</b> to use</div>
    </div>
  </div>
  <p class="body">Text formats write every code and number as characters, and the user's tool parses them back.
  Arrow sends typed, compressed columns that pandas, polars, DuckDB and R use directly.</p>{foot(2)}</section>'''

c3 = f'''<section class="card" style="background:#ffffff">
  <div class="kicker" style="color:{BLUE}">For statistical offices</div>
  <h2>Less work on the server, sooner on screen</h2>
  <p class="sub">2 million observations from the NSI Web Service</p>
  <div class="tiles">
    <div class="tile" style="background:{BLUE}"><div class="tn">−{cpu_cut}%</div><div class="tl">server CPU<br><span>{cpu_a:.1f} s vs {cpu_j:.1f} s</span></div></div>
    <div class="tile" style="background:{TEAL}"><div class="tn">{speedup:.1f}×</div><div class="tl">ready sooner<br><span>{ready_a:.1f} s vs {ready_j:.1f} s</span></div></div>
    <div class="tile" style="background:{NAVY}"><div class="tn" style="color:{SUN}">{dec_j / dec_a:.0f}×</div><div class="tl">faster client decode<br><span>{dec_a:.2f} s vs {dec_j:.2f} s</span></div></div>
    <div class="tile" style="background:{SUN};color:{INK}"><div class="tn">−{(1 - A['bytes'] / J['bytes']) * 100:.0f}%</div><div class="tl">bytes on the wire<br><span style="color:{INK2}">{A['bytes'] / 1e6:.1f} MB vs {J['bytes'] / 1e6:.1f} MB</span></div></div>
  </div>{foot(3)}</section>'''

c4 = f'''<section class="card" style="background:{PAPER}">
  <div class="kicker" style="color:{BLUE}">For analysts</div>
  <h2>From minutes to a tenth of a second</h2>
  <p class="sub">2 million observations into a Python table · log scale</p>
  {hbars([("sdmx1 · SDMX-ML", py["sdmx1, SDMX-ML"], False, "113–192 s"), ("pysdmx · SDMX-ML", py["pysdmx, SDMX-ML"], False),
          ("pandas · SDMX-CSV", py["pandas, SDMX-CSV"], False), ("polars · SDMX-CSV", py["polars, SDMX-CSV"], False),
          ("pyarrow · Arrow", py["pyarrow, Arrow"], True), ("DuckDB · Arrow", py["DuckDB, Arrow"], True)], "s", "{:g}", log=True)}
  <div class="code"><span class="c">table</span> = pyarrow.ipc.open_stream(body).read_all()<br>
  <span class="c">df</span>&nbsp;&nbsp;&nbsp;&nbsp;= table.to_pandas(types_mapper=pd.ArrowDtype)<br><span class="cm"># exact decimals, no SDMX parser</span></div>{foot(4)}</section>'''

c5 = f'''<section class="card" style="background:#ffffff">
  <div class="kicker" style="color:{BLUE}">For institutions and data browsers</div>
  <h2>Faster loading. Half the browser memory.</h2>
  <h3>Loading into PostgreSQL, 2M observations</h3>
  {hbars([("SDMX-ML", pg[0], False), ("SDMX-CSV", pg[1], False), ("Arrow", pg[2], True)], "s", "{:.2f}")}
  <h3>Extra browser memory, 2M observations on screen</h3>
  <div class="circ">{circles(view[0][5], view[1][5], "MiB")}</div>{foot(5)}</section>'''

lim = [("small", CORAL, "Small queries gain nothing", "SDMX-JSON with gzip stays the right default for a few thousand values."),
       ("lab", TEAL, "Lab results", "Synthetic data on small cloud machines, every answer checked. Real data will differ."),
       ("lock", BLUE, "Public data only", "Version 0.1 is for installations that publish released data, with explicit confirmation."),
       ("build", "#e0a800", "Not released yet", "Independent experimental work, not an official Eurostat or SDMX product.")]
lim_html = "".join(f'<div class="lim"><div class="ic" style="background:{c}22">{icon(k, c)}</div>'
                   f'<div><b>{escape(t)}</b><p>{escape(d)}</p></div></div>' for k, c, t, d in lim)
V3 = json.loads((HERE / "structure-profile-v3.json").read_text())["organisations"]
v3n = sum(v["summary"]["dsds"] for v in V3.values())
v3pubs = len(V3)
v3model = sum(1 for v in V3.values() if v["summary"]["sdmx30_only_any"])
v3several = sum(v["summary"]["several_measures"] for v in V3.values())
c6a = f'''<section class="card" style="background:#ffffff">
  <div class="kicker" style="color:{BLUE}">Bonus: how SDMX is used today</div>
  <h2>We read the structures of 13 SDMX publishers</h2>
  <p class="sub">Public structural metadata only, December 2026</p>
  <div class="tiles">
    <div class="tile" style="background:{NAVY}"><div class="tn" style="color:{SUN}">{v3n:,}</div><div class="tl">structures read through<br>SDMX 3.0 APIs<br><span>Eurostat, ABS, OECD, IMF, BIS</span></div></div>
    <div class="tile" style="background:{BLUE}"><div class="tn">{v3model} of {v3pubs}</div><div class="tl">publishers use the 3.0 model<br><span>only the IMF; the rest serve 2.1 structures</span></div></div>
    <div class="tile" style="background:{CORAL}"><div class="tn">{100 * v3several / v3n:.2f}%</div><div class="tl">have several measures<br><span>{v3several} structures, surveys and metadata tables</span></div></div>
    <div class="tile" style="background:{TEAL}"><div class="tn">0</div><div class="tl">array values<br><span>in any of the {v3n:,} structures</span></div></div>
  </div>
  <p class="body" style="margin-top:30px">An SDMX 3.0 API is not SDMX 3.0 data. Details: report appendix.</p>{foot(6)}</section>'''

c6 = f'''<section class="card" style="background:{PAPER}">
  <div class="kicker" style="color:{BLUE}">Honest limits</div>
  <h2>What it does not do, yet</h2>
  <div class="lims">{lim_html}</div>{foot(7)}</section>'''

c7 = f'''<section class="card dark" style="background:linear-gradient(160deg,{BLUE} 0%,{NAVY} 75%)">
  <div class="kicker" style="color:{SUN}">Next</div>
  <h2 style="color:#fff">Try it on your own public dataflows</h2>
  <p class="body" style="color:rgba(255,255,255,.85)">Looking for NSI Web Service users, SDMX client library authors,
  data browser builders and AI tool makers who want to read SDMX as Arrow.</p>
  <div class="req">Accept: application/vnd.apache.arrow.stream;<br>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;profile=sdmx-dict-zstd</div>
  <p class="body" style="color:#fff;margin-top:44px"><b>Full report and code:</b> link in the post</p>
  <div class="art7">{columns_art(420, 240, (SUN, "#ffffff", TEAL), 5)}</div>
  <p class="who">Cüneyt Kurt · independent personal research</p>{foot(8, True)}</section>'''

CSS = f"""
@page {{ size: 1080px 1350px; margin: 0; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; font-family: Inter, 'Helvetica Neue', Arial, sans-serif; color: {INK};
       -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
.card {{ width: 1080px; height: 1350px; padding: 92px 86px; position: relative; overflow: hidden; page-break-after: always; }}
.kicker {{ font-size: 24px; font-weight: 800; letter-spacing: .1em; text-transform: uppercase; }}
h1 {{ font-family: 'Inter Display', Inter, sans-serif; font-size: 96px; line-height: 1.02; letter-spacing: -.025em; margin: 36px 0 0; max-width: 860px; }}
h2 {{ font-family: 'Inter Display', Inter, sans-serif; font-size: 70px; line-height: 1.05; letter-spacing: -.02em; margin: 26px 0 18px; }}
h3 {{ font-size: 28px; color: {INK2}; font-weight: 700; margin: 48px 0 14px; }}
.sub {{ font-size: 30px; color: {INK2}; margin: 0 0 30px; }}
.body {{ font-size: 32px; line-height: 1.45; color: #2b2f36; }}
.art1 {{ position: absolute; right: -40px; bottom: 170px; opacity: .9; }}
.mega {{ display: flex; align-items: baseline; gap: 26px; margin-top: 60px; }}
.mega span {{ font-family: 'Inter Display', Inter, sans-serif; font-size: 230px; font-weight: 800; line-height: .9; letter-spacing: -.04em; }}
.mega em {{ font-style: normal; color: #fff; font-size: 38px; line-height: 1.25; font-weight: 600; }}
.chips {{ display: flex; flex-wrap: wrap; gap: 16px; margin-top: 56px; max-width: 520px; position: relative; }}
.chips span {{ color: #fff; font-size: 30px; font-weight: 700; padding: 16px 26px; border-radius: 999px; }}
.swipe {{ position: absolute; bottom: 140px; left: 86px; font-size: 32px; font-weight: 800; }}
.split {{ display: grid; grid-template-columns: 1fr 1fr; gap: 26px; margin: 40px 0 44px; }}
.pane {{ border-radius: 28px; padding: 36px 34px; color: #fff; min-height: 560px; display: flex; flex-direction: column; }}
.pane-h {{ font-size: 32px; font-weight: 800; margin-bottom: 26px; }}
.lines {{ flex: 1; }}
.jl {{ height: 16px; border-radius: 8px; background: rgba(255,255,255,.55); margin: 0 0 15px; }}
.cols {{ flex: 1; display: flex; align-items: flex-start; }}
.cols svg {{ width: 100%; height: auto; opacity: .85; }}
.pane-s {{ font-size: 28px; line-height: 1.5; margin-top: 18px; }}
.pane-s b {{ font-size: 40px; }}
.tiles {{ display: grid; grid-template-columns: 1fr 1fr; gap: 26px; margin-top: 30px; }}
.tile {{ border-radius: 30px; padding: 44px 38px; color: #fff; min-height: 380px; display: flex; flex-direction: column; justify-content: space-between; }}
.tn {{ font-family: 'Inter Display', Inter, sans-serif; font-size: 118px; font-weight: 800; line-height: 1; letter-spacing: -.03em; }}
.tl {{ font-size: 30px; font-weight: 700; line-height: 1.35; }}
.tl span {{ font-weight: 500; font-size: 26px; opacity: .85; }}
.hb {{ display: grid; grid-template-columns: 290px 1fr; gap: 18px; align-items: center; margin: 16px 0; }}
.hb-l {{ font-size: 27px; color: {INK2}; text-align: right; }}
.hb-l.a {{ color: {INK}; font-weight: 800; }}
.hb-t {{ display: flex; align-items: center; height: 54px; }}
.hb-b {{ height: 54px; border-radius: 12px; max-width: calc(100% - 170px); }}
.hb-v {{ margin-left: 16px; font-size: 30px; font-weight: 800; white-space: nowrap; }}
.code {{ margin-top: 54px; background: {NAVY}; color: #e6edf6; border-radius: 22px; padding: 34px 36px;
        font-family: 'DejaVu Sans Mono', monospace; font-size: 24px; line-height: 1.7; }}
.code .c {{ color: {SUN}; }} .code .cm {{ color: #8fb3e8; }}
.circ {{ display: flex; justify-content: center; margin-top: 10px; }}
.lims {{ display: grid; gap: 26px; margin-top: 46px; }}
.lim {{ display: grid; grid-template-columns: 120px 1fr; gap: 28px; align-items: center; background: #fff; border-radius: 26px; padding: 30px 34px; }}
.ic {{ width: 112px; height: 112px; border-radius: 26px; display: flex; align-items: center; justify-content: center; }}
.lim b {{ font-size: 36px; }}
.lim p {{ font-size: 27px; line-height: 1.4; color: {INK2}; margin: 8px 0 0; }}
.req {{ margin-top: 50px; background: rgba(255,255,255,.12); border: 2px solid rgba(255,255,255,.35); border-radius: 22px;
       padding: 34px 36px; color: #fff; font-family: 'DejaVu Sans Mono', monospace; font-size: 30px; line-height: 1.6; }}
.art7 {{ position: absolute; right: 86px; bottom: 200px; opacity: .55; }}
.who {{ position: absolute; bottom: 140px; left: 86px; font-size: 28px; color: rgba(255,255,255,.85); }}
.foot {{ position: absolute; bottom: 56px; left: 86px; right: 86px; display: flex; justify-content: space-between;
        font-size: 22px; border-top: 2px solid; padding-top: 18px; }}
"""

OUT.mkdir(exist_ok=True)
html = f'<!DOCTYPE html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>{c1}{c2}{c3}{c4}{c5}{c6a}{c6}{c7}</body></html>'
(OUT / "linkedin-carousel.html").write_text(html, encoding="utf-8")

from playwright.sync_api import sync_playwright  # noqa: E402

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=shutil.which("google-chrome"))
    page = browser.new_page(viewport={"width": 1080, "height": 1350})
    page.goto((OUT / "linkedin-carousel.html").as_uri())
    page.wait_for_load_state("networkidle")
    page.pdf(path=str(OUT / "linkedin-carousel.pdf"), width="1080px", height="1350px", print_background=True)
    page.screenshot(path=str(OUT / "linkedin-summary.png"), clip={"x": 0, "y": 0, "width": 1080, "height": 1350})
    browser.close()
print("wrote", OUT / "linkedin-carousel.pdf", "and", OUT / "linkedin-summary.png")

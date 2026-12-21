#!/usr/bin/env python3
"""Build the SDMX Arrow report (HTML, then PDF through headless Chrome).

Every figure is read from data.json, which lists the CI run behind it, so the
report can be rebuilt on release day with final numbers. Synthetic data only.

  python3 build.py            # writes report.html and report.pdf here
"""
import json
import math
import shutil
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
D = json.loads((HERE / "data.json").read_text())

ACCENT = "#257de0"
GREY = "#b9bcc2"
INK = "#191919"
INK2 = "#5f6368"
GRID = "#e8e9ec"
FONT = "Inter, 'Helvetica Neue', Arial, sans-serif"


def mb(n):
    return n / 1_000_000


def fmt_s(v):
    return f"{v:.2f} s" if v < 1 else (f"{v:.1f} s" if v < 100 else f"{v:.0f} s")


def text(x, y, s, size=12, fill=INK2, anchor="start", weight=400):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" '
            f'text-anchor="{anchor}" font-weight="{weight}">{escape(s)}</text>')


# ---------- charts (static SVG; values from data.json) ----------

def chart_server():
    s = D["server"]
    sizes, j, a = s["sizes"], s["json_gzip_ready_ms"], s["arrow_ready_ms"]
    W, H, left, top, w, h = 680, 290, 46, 20, 470, 220
    x = lambda i: left + i * w / (len(sizes) - 1)
    max_seconds = max(2, 2 * math.ceil(max(j + a) / 2000))
    y = lambda ms: top + h - ms / (max_seconds * 1000) * h
    out = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" font-family="{FONT}">']
    for t in range(0, max_seconds + 1, 2):
        out.append(f'<line x1="{left}" x2="{left + w}" y1="{y(t * 1000):.1f}" y2="{y(t * 1000):.1f}" stroke="{GRID}"/>')
        out.append(text(left - 8, y(t * 1000) + 4, f"{t} s", 11, anchor="end"))
    for i, lab in enumerate(sizes):
        out.append(text(x(i), top + h + 20, lab, 11, anchor="middle"))
    out.append(text(left + w / 2, top + h + 40, "Observations in one response", 11, anchor="middle"))
    for vals, colour, width in ((j, GREY, 2.5), (a, ACCENT, 3)):
        pts = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(vals))
        out.append(f'<polyline points="{pts}" fill="none" stroke="{colour}" stroke-width="{width}" stroke-linejoin="round"/>')
        for i, v in enumerate(vals):
            out.append(f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="4.5" fill="{colour}" stroke="#fff" stroke-width="2"/>')
    end = len(sizes) - 1
    out.append(text(x(end) + 12, y(j[end]) + 4, f"JSON + gzip  {j[end] / 1000:.1f} s", 12, INK2, weight=500))
    out.append(text(x(end) + 12, y(a[end]) + 4, f"Arrow  {a[end] / 1000:.1f} s", 12, ACCENT, weight=600))
    out.append("</svg>")
    return "".join(out)


def chart_bytes():
    rows = D["bytes_2m"]
    W, left, bar, gap = 680, 190, 22, 10
    H = len(rows) * (bar + gap) + 10
    peak = max(b for _, b in rows)
    scale = (W - left - 90) / peak
    out = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" font-family="{FONT}">']
    for i, (name, b) in enumerate(rows):
        yy = i * (bar + gap) + 4
        arrow = name.startswith("Arrow")
        out.append(text(left - 10, yy + bar * 0.7, name, 12, INK if arrow else INK2, "end", 600 if arrow else 400))
        out.append(f'<rect x="{left}" y="{yy}" width="{max(b * scale, 2):.1f}" height="{bar}" rx="3" fill="{ACCENT if arrow else GREY}"/>')
        out.append(text(left + b * scale + 8, yy + bar * 0.7, f"{mb(b):.1f} MB", 12, ACCENT if arrow else INK2, weight=600 if arrow else 400))
    out.append("</svg>")
    return "".join(out)


def chart_analyst():
    rows = D["analyst_python_2m_s"]["rows"]
    W, left, bar, gap = 680, 170, 24, 12
    H = len(rows) * (bar + gap) + 40
    lo, hi = math.log10(0.05), math.log10(200)
    span = W - left - 80
    x = lambda v: left + (math.log10(v) - lo) / (hi - lo) * span
    out = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" font-family="{FONT}">']
    base = len(rows) * (bar + gap)
    for t, lab in ((0.1, "0.1 s"), (1, "1 s"), (10, "10 s"), (100, "100 s")):
        out.append(f'<line x1="{x(t):.1f}" x2="{x(t):.1f}" y1="0" y2="{base:.1f}" stroke="{GRID}"/>')
        out.append(text(x(t), base + 16, lab, 11, anchor="middle"))
    out.append(text(left + span / 2, base + 34, "Seconds until the data is a table (log scale)", 11, anchor="middle"))
    for i, (name, v, arrow, _, *label) in enumerate(rows):
        yy = i * (bar + gap) + 4
        out.append(text(left - 10, yy + bar * 0.68, name, 12, INK if arrow else INK2, "end", 600 if arrow else 400))
        out.append(f'<rect x="{left}" y="{yy}" width="{x(v) - left:.1f}" height="{bar}" rx="3" fill="{ACCENT if arrow else GREY}"/>')
        out.append(text(x(v) + 8, yy + bar * 0.68, label[0] if label else fmt_s(v), 12, ACCENT if arrow else INK2, weight=600 if arrow else 400))
    out.append("</svg>")
    return "".join(out)


def chart_receiver():
    r = D["receiver_2m_s"]
    fmts, dbs = r["formats"], ["PostgreSQL 17", "DuckDB 2.0"]
    W, H, left, top, h = 680, 310, 46, 20, 236
    group_w, bar = 280, 60
    y = lambda v: top + h - v / 12 * h
    shades = {"SDMX-ML": "#9aa0a6", "SDMX-CSV": "#cfd2d6", "Arrow": ACCENT}
    out = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" font-family="{FONT}">']
    for t in range(0, 13, 4):
        out.append(f'<line x1="{left}" x2="{W - 20}" y1="{y(t):.1f}" y2="{y(t):.1f}" stroke="{GRID}"/>')
        out.append(text(left - 8, y(t) + 4, f"{t} s", 11, anchor="end"))
    for g, db in enumerate(dbs):
        gx = left + 40 + g * (group_w + 40)
        for k, f in enumerate(fmts):
            v = r[db][k]
            bx = gx + k * (bar + 16)
            out.append(f'<rect x="{bx}" y="{y(v):.1f}" width="{bar}" height="{top + h - y(v):.1f}" rx="3" fill="{shades[f]}"/>')
            out.append(text(bx + bar / 2, y(v) - 7, f"{v:.2f} s", 12, ACCENT if f == "Arrow" else INK2, "middle", 600 if f == "Arrow" else 400))
            out.append(text(bx + bar / 2, top + h + 16, f, 11, INK if f == "Arrow" else INK2, "middle", 600 if f == "Arrow" else 400))
        out.append(text(gx + (3 * bar + 32) / 2, top + h + 38, db, 13, INK, "middle", 600))
    out.append("</svg>")
    return "".join(out)


def diagram_flow():
    """The 2-million-observation request, step by step, with measured values."""
    s = D["server"]
    m = {(r["observations"], r["profile"], r["encoding"]): r for r in s["matrix"]}
    j = m[(2000000, "SDMX-JSON 1.0", "gzip")]
    a = m[(2000000, "DictionaryZstd", "identity")]
    W, H = 680, 236

    def box(x, y, w, label, value, accent=False):
        fill = "#eef5fd" if accent else "#f3f4f6"
        stroke = ACCENT if accent else "#d5d8dc"
        return (f'<rect x="{x}" y="{y}" width="{w}" height="62" rx="8" fill="{fill}" stroke="{stroke}"/>' +
                text(x + w / 2, y + 24, label, 11.5, INK2, "middle", 500) +
                text(x + w / 2, y + 47, value, 15, ACCENT if accent else INK, "middle", 700))

    def arrow(x1, x2, y):
        return (f'<line x1="{x1}" x2="{x2 - 6}" y1="{y}" y2="{y}" stroke="#9aa0a6" stroke-width="1.6"/>'
                f'<path d="M{x2 - 7},{y - 5} L{x2},{y} L{x2 - 7},{y + 5}" fill="none" stroke="#9aa0a6" stroke-width="1.6"/>')

    out = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" font-family="{FONT}">']
    xs, w = [0, 172, 344, 516], 152
    for row, (title, r, acc, y0) in enumerate((("SDMX-JSON 1.0 with gzip", j, False, 26), ("Arrow, dictionary + Zstd", a, True, 146))):
        out.append(text(0, y0 - 10, title.upper(), 10.5, ACCENT if acc else INK2, weight=700))
        cells = [("Server CPU", f"{r['server_cpu_ms'] / 1000:.1f} s"), ("Bytes sent", f"{mb(r['bytes']):.1f} MB"),
                 ("Client decode", f"{r['client_ms'] / 1000:.2f} s"), ("Ready for use", f"{r['ready_ms'] / 1000:.1f} s")]
        for i, (lab, val) in enumerate(cells):
            out.append(box(xs[i], y0, w, lab, val, acc))
            if i:
                out.append(arrow(xs[i - 1] + w, xs[i], y0 + 31))
    out.append("</svg>")
    return "".join(out)


def chart_wide():
    wd = D["wide_dictionary"]
    rows = [("standard profile: codes above 128 as text", wd["v1_bytes"], False), ("wide profile: Int16 dictionary", wd["v2_bytes"], True)]
    W, left, bar, gap = 680, 250, 22, 10
    H = len(rows) * (bar + gap) + 6
    scale = (W - left - 90) / max(r[1] for r in rows)
    out = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" font-family="{FONT}">']
    for i, (name, b, acc) in enumerate(rows):
        yy = i * (bar + gap) + 3
        out.append(text(left - 10, yy + bar * 0.7, name, 11.5, INK if acc else INK2, "end", 600 if acc else 400))
        out.append(f'<rect x="{left}" y="{yy}" width="{b * scale:.1f}" height="{bar}" rx="3" fill="{ACCENT if acc else GREY}"/>')
        out.append(text(left + b * scale + 8, yy + bar * 0.7, f"{mb(b):.2f} MB", 11.5, ACCENT if acc else INK2, weight=600 if acc else 400))
    out.append("</svg>")
    return "".join(out)


def chart_browser_memory():
    rows = D["browser"]["viewer"]["rows"]
    W, left, bar, gap = 680, 250, 20, 8
    H = len(rows) * (bar + gap) + 30
    scale = (W - left - 90) / max(r[5] for r in rows)
    out = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" font-family="{FONT}">']
    for i, (case, fmt, mbytes, first, slow, mem) in enumerate(rows):
        yy = i * (bar + gap) + 2 + (14 if case.startswith("200k") else 0)
        acc = fmt == "Arrow"
        out.append(text(left - 10, yy + bar * 0.7, f"{case}: {fmt}", 11.5, INK if acc else INK2, "end", 600 if acc else 400))
        out.append(f'<rect x="{left}" y="{yy}" width="{mem * scale:.1f}" height="{bar}" rx="3" fill="{ACCENT if acc else GREY}"/>')
        out.append(text(left + mem * scale + 8, yy + bar * 0.7, f"+{mem} MiB", 11.5, ACCENT if acc else INK2, weight=600 if acc else 400))
    out.append("</svg>")
    return "".join(out)


# ---------- page content ----------

s = D["server"]
M = {(r["observations"], r["profile"], r["encoding"]): r for r in s["matrix"]}
J2 = M[(2000000, "SDMX-JSON 1.0", "gzip")]
A2 = M[(2000000, "DictionaryZstd", "identity")]
cpu_cut = 1 - A2["server_cpu_ms"] / J2["server_cpu_ms"]
ready_j, ready_a = J2["ready_ms"] / 1000, A2["ready_ms"] / 1000
arrow_mb = mb(D["bytes_2m"][-1][1])
gzip_mb = mb(D["bytes_2m"][-2][1])
pg = D["receiver_2m_s"]["PostgreSQL 17"]
dk = D["receiver_2m_s"]["DuckDB 2.0"]
bp = D["bulk_parquet"]


def table(head, rows, highlight=lambda r: False, num_cols=(), cls=""):
    h = "".join(f'<th class="{"num" if i in num_cols else ""}">{escape(c)}</th>' for i, c in enumerate(head))
    body = ""
    for r in rows:
        hl = ' class="hl"' if highlight(r) else ""
        body += f"<tr{hl}>" + "".join(f'<td class="{"num" if i in num_cols else ""}">{escape(str(c))}</td>' for i, c in enumerate(r)) + "</tr>"
    return f'<table class="{cls}"><thead><tr>{h}</tr></thead><tbody>{body}</tbody></table>'


def footer(n):
    return f'<div class="foot"><span>SDMX Arrow · first measurements · v0.1</span><span>{n}</span></div>'


pages = []
P = lambda body: pages.append(f'<section class="page">{body}{footer(len(pages) + 1)}</section>')

pages.append(f"""
<section class="page cover">
  <div class="kicker">Independent experimental work · December 2026 · version 0.1</div>
  <h1>SDMX Arrow</h1>
  <div class="sub">An Apache Arrow output for the NSI Web Service: first measurements</div>
  <p class="lede">Large SDMX responses spend most of their time being written and read as text. An Arrow output
  for the NSI Web Service sends the same observations as typed, compressed columns. In a lab with 2 million
  observations, it made responses ready {ready_j / ready_a:.1f}× sooner and cut server CPU by {cpu_cut * 100:.0f}%; Python and R
  loaded the tables in 0.1 to 0.3 seconds. An appendix profiles the structures of 13 public SDMX publishers.</p>
  <div class="cards four">
    <div class="card"><div class="big">{ready_a:.1f} s</div><div class="was">vs {ready_j:.1f} s with JSON + gzip</div>
      <div class="what">2M observations ready for use</div></div>
    <div class="card"><div class="big">−{cpu_cut * 100:.0f}%</div><div class="was">{A2['server_cpu_ms'] / 1000:.1f} s vs {J2['server_cpu_ms'] / 1000:.1f} s</div>
      <div class="what">server CPU for the same response</div></div>
    <div class="card"><div class="big">0.11 s</div><div class="was">vs 2.6 s pandas CSV, 113 s+ sdmx1 XML</div>
      <div class="what">2M observations as a table in DuckDB</div></div>
    <div class="card"><div class="big">{pg[2]:.2f} s</div><div class="was">vs {pg[1]:.2f} s CSV, {pg[0]:.2f} s SDMX-ML</div>
      <div class="what">2M observations loaded into PostgreSQL</div></div>
  </div>
  <div class="honest"><b>Scope.</b> For small responses SDMX-JSON with gzip remains a sensible default; the performance crossover depends on data and environment. All results come from 2-vCPU cloud runners with a synthetic dataflow, not from production.
  Version 0.1 targets explicitly confirmed, already-public deployments. Never disable existing controls to install it.</div>
  <div class="inside"><div class="kicker">Contents</div>
    <div class="toc">__TOC__
    </div></div>
  <div class="who">Prepared by Cüneyt Kurt · independent personal research, not an official institutional or Eurostat product<br>
  Contact: <a href="https://github.com/kurtaranexpress">github.com/kurtaranexpress</a> · Repository: <a href="https://github.com/kurtaranexpress/sdmx-arrow">sdmx-arrow</a></div>
  {footer(1)}
</section>""")

P(f"""
  <h2>Key findings</h2>
  <ol class="findings">
    <li><b>Large responses are ready {ready_j / ready_a:.1f}× sooner.</b> At 2 million observations: {ready_a:.1f} s with Arrow,
      {ready_j:.1f} s with SDMX-JSON 1.0 and gzip, {M[(2000000, 'SDMX-JSON 1.0', 'identity')]['ready_ms'] / 1000:.1f} s without gzip.
      The strongest measured gain occurs at 2 million observations; intermediate sizes vary between runs.</li>
    <li><b>The server does {cpu_cut * 100:.0f}% less work.</b> {A2['server_cpu_ms'] / 1000:.1f} s of CPU instead of
      {J2['server_cpu_ms'] / 1000:.1f} s for the same 2 million observations, with slightly higher sampled peak resident memory ({A2['rss_mb']} MiB versus {J2['rss_mb']} MiB, about {(A2['rss_mb']/J2['rss_mb']-1)*100:.0f}% higher).</li>
    <li><b>Tiny queries do not benefit.</b> At 4 observations Arrow is slower; at 50,000 observations results vary by run. At 4
      observations the Arrow stream is even larger ({M[(4, 'DictionaryZstd', 'identity')]['bytes']:,} bytes against
      {M[(4, 'SDMX-JSON 1.0', 'gzip')]['bytes']:,} for gzipped JSON) because it carries a schema.</li>
    <li><b>Clients stop parsing.</b> Turning the 2-million response into a table took {A2['client_ms']:.0f} ms from Arrow
      and {J2['client_ms']:,.0f} ms from JSON in the same client.</li>
    <li><b>Analysts get exact values in a tenth of a second.</b> DuckDB 0.11 s, pyarrow 0.16 s, pandas 0.18 s with
      ArrowDtype. CSV readers return floats (sum off by about 2×10⁻⁶); sdmx1 on SDMX-ML takes 113–192 s and 4.5 GB.</li>
    <li><b>R gains as much.</b> 0.26 s with the arrow package against 1.07 s for data.table on SDMX-CSV; rsdmx on
      SDMX-ML did not finish in 15 minutes.</li>
    <li><b>Receiving institutions load faster and with less to declare.</b> PostgreSQL {pg[2]:.2f} s from Arrow,
      {pg[1]:.2f} s from CSV, {pg[0]:.2f} s from SDMX-ML. Without declared types DuckDB read CSV values as floats and
      daily periods as dates; Arrow carries its types.</li>
    <li><b>Size: smaller than any text format, close to compressed CSV.</b> {arrow_mb:.1f} MB against {gzip_mb:.1f} MB
      for gzipped JSON and 175–217 MB for uncompressed SDMX-ML, SDMX-CSV and SDMX-JSON 2.0.</li>
    <li><b>Browser data viewers can skip JSON-stat.</b> In a research data viewer, 2 million observations were on screen in
      {D['browser']['viewer']['rows'][0][3] / 1000:.1f} s from Arrow against {D['browser']['viewer']['rows'][1][3] / 1000:.1f} s from JSON-stat, with
      {D['browser']['viewer']['rows'][0][5]} MiB instead of {D['browser']['viewer']['rows'][1][5]} MiB of extra browser memory; the first rows of a streamed
      response were usable after {D['browser']['stream']['rows'][1][2]} ms.</li>
    <li><b>Large code lists shrink further.</b> The wide-dictionary profiles encode code lists of up to 1,048,576 codes:
      {D['wide_dictionary']['v1_bytes'] / 1e6:.2f} MB → {D['wide_dictionary']['v2_bytes'] / 1e6:.2f} MB with a {D['wide_dictionary']['codes']:,}-code dimension, same rows.</li>
    <li><b>Almost all published structures can be served.</b> An estimated __COVER_ALL__ of __COVER_N__ public dataflows from 10 publishers
      (__COVER_NE__ outside Eurostat); the exceptions are IMF structures with SDMX 3.0-only measures (page 13, appendix).</li>
    <li><b>Standard tools read it unchanged.</b> pyarrow, DuckDB, polars, pandas, R arrow and Arrow JS in the browser,
      in measured consumer scenarios. The release code passed Linux, IIS, Kubernetes, load and public-data guard acceptance.</li>
    <li><b>Today's SDMX clients have gaps of their own.</b> sdmx1 2.28 could not read either SDMX-JSON message from this
      NSIWS build, and pysdmx 1.24 refused its SDMX-JSON 1.0.</li>
  </ol>
  <h3>Where Arrow does not help</h3>
  <p>Small queries, browsers that render a few hundred values, and people reading data by eye: SDMX-JSON and
  SDMX-CSV stay the right formats there. Against gzip-compressed CSV the size difference is small; the gain is the
  work saved at both ends.</p>
""")

P(f"""
  <h2>Where the time goes in a large response</h2>
  <p class="lead">With text formats the cost sits at both ends: the server writes every code and value as
  characters, and the client parses them back. Time to first response byte is similar (about 50 ms); this is not a separate measurement of SQL-query latency.</p>
  <div class="fig">{diagram_flow()}</div>
  <p class="src">One 2-million-observation request, median of 3 runs, NSIWS 10.16 on a 2-vCPU runner.</p>
  <h3>How SDMX maps to Arrow</h3>
  {table(["SDMX", "Arrow column", "Why it is cheaper"], [
      ["Dimension (FREQ, REF_AREA, …)", "dictionary: codes once, then small integers", "a code is written once per stream, not once per observation"],
      ["TIME_PERIOD", "UTF-8 text", "kept as published (daily, monthly, quarterly forms)"],
      ["OBS_VALUE", "decimal128(28,10)", "binary and exact; no number formatting or parsing"],
      ["Series and observation attributes", "dictionary or text, nullable", "a missing attribute is a null, not an empty string"],
      ["Dataflow, DSD, attribute attachment", "schema metadata (URNs)", "structure stays in the structure API; nothing duplicated"]])}
  <p>The dictionary/Zstandard stream uses record batches of up to 32,768 rows, so a client can start on the first batch while
  the rest arrives. A result counts as complete only after the explicit Arrow end-of-stream marker.</p>
  <h3>What a data user writes (no SDMX parser involved)</h3>
  <pre>accept = "application/vnd.apache.arrow.stream;profile=sdmx-dict-zstd"
body   = requests.get(url, headers={{"Accept": accept}}).content
table  = pyarrow.ipc.open_stream(body).read_all()
df     = table.to_pandas(types_mapper=pd.ArrowDtype)   # or polars.from_arrow(table)
res    = duckdb.sql("SELECT REF_AREA, sum(OBS_VALUE) FROM table GROUP BY 1")</pre>
""")

contract = table(["Accept (application/vnd.apache.arrow.stream …)", "OBS_VALUE", "Compression", "Codes"], [
    ["(no profile)", "decimal128(28,10)", "none", "text"],
    [";profile=sdmx-zstd", "decimal128(28,10)", "Zstandard", "text"],
    [";profile=sdmx-dict-zstd", "decimal128(28,10)", "Zstandard", "dictionary"],
    [";profile=sdmx-text", "UTF-8 text", "none", "text"],
    [";profile=sdmx-text-dict-zstd", "UTF-8 text", "Zstandard", "dictionary"],
    [";profile=sdmx-wide-dict-zstd", "decimal128(28,10)", "Zstandard", "wide dictionary"],
    [";profile=sdmx-text-wide-dict-zstd", "UTF-8 text", "Zstandard", "wide dictionary"]])
P(f"""
  <h2>The extension</h2>
  <p class="lead">A plug-in for NSIWS 10.16 (.NET 10). It answers one more media type through the host's own writer
  callbacks and data-retrieval path, so it reuses host queries, mapping and data retrieval. Protected-data authorization equivalence is not qualified.
  It is not a separate query engine and not a conversion from JSON. Standard SDMX formats remain available.</p>
  {contract}
  <div class="two">
    <div><h4>Built to fail closed</h4><ul class="tight">
      <li>A value that does not fit decimal128(28,10) stops the stream with an error; it is never rounded.
        Text profiles keep the published lexical value instead.</li>
      <li>An unknown code is refused for a dictionary field; plain UTF-8 fields do not independently validate codes.</li>
      <li>A shape outside version 0.1 (several measures or array values, measure dimension, history or
        as-of queries) gets no Arrow format rather than an incomplete one.</li>
      <li>An interrupted response has no end-of-stream marker, so a client cannot mistake it for a complete one.</li></ul></div>
    <div><h4>Version 0.1 scope</h4><ul class="tight">
      <li>SDMX 2.1 and 3.0 REST APIs; one OBS_VALUE; time series and DSDs without TIME_PERIOD; dataset, group, series
        and observation attributes; 2–128 dimensions, up to 128 attributes.</li>
      <li>Disabled by default. Requires explicit public-only confirmation and both rule authorization and policy module explicitly disabled. No override. Every Arrow profile returned 406 in three closed guard modes; stock JSON/CSV/XML unchanged.</li>
      <li>Dictionaries carry the whole code list: 1–128 codes (Int8) in the standard profiles, up to 1,048,576 (Int16/Int32) in the wide profiles.</li>
      <li>Installed side by side in its own assembly-load context, without changing stock files; rollback is tested.</li></ul></div>
  </div>
  <h3>Installing it</h3>
  <ol class="tight">
    <li>Stop the stock service and create a separate copy with the supplied installer; it verifies the exact stock
      binaries and refuses anything else.</li>
    <li>On an installation that serves only published data, set <code>arrowExtension:publicDataOnly=true</code>
      with rule authorization and the policy module explicitly disabled.</li>
    <li>Start the copy and check the start-up line <code>ARROW_EXTENSION access_policy=offered</code>; then request a
      known query with the Arrow Accept header and check the end-of-stream marker.</li>
    <li>Rollback: switch back to the untouched stock service. The database and its configuration are never changed.</li>
  </ol>
""")

srows = []
for r in s["matrix"]:
    name = {"Decimal": "Arrow, decimal", "DictionaryZstd": "Arrow, dict + Zstd"}.get(r["profile"], r["profile"] + (" + gzip" if r["encoding"] == "gzip" else ""))
    srows.append([f"{r['observations']:,}", name, f"{r['bytes'] / 1e6:,.2f} MB" if r['bytes'] > 99999 else f"{r['bytes']:,} B",
                  f"{r['server_cpu_ms'] / 1000:.2f} s", f"{r['client_ms']:,.0f} ms" if r['client_ms'] >= 1 else "<1 ms", f"{r['ready_ms'] / 1000:.2f} s"])
P(f"""
  <h2>Server results: {ready_j / ready_a:.1f}× sooner and {cpu_cut * 100:.0f}% less CPU at 2 million observations</h2>
  <div class="fig small">{chart_server()}</div>
  <p class="src">Buffered client-ready time (verification outside timing). Median of 3 runs per point.</p>
  {table(["Observations", "Format", "Bytes", "Server CPU", "Client decode", "Ready"], srows,
         highlight=lambda r: r[1] == "Arrow, dict + Zstd", num_cols=(0, 2, 3, 4, 5), cls="dense")}
  <p class="src">Release matrix: 5 sizes × 4 formats × 3 runs = 60 responses, 39.6 million observations, each verified against
  the fixture. The uncompressed decimal profile sends substantially more bytes.</p>
""")

P(f"""
  <h2>Analysts in Python: a table in a tenth of a second</h2>
  <p class="lead">The same 2 million observations, loaded the way an analyst would, answering one question each time
  (count and sum of observations with REF_AREA=A0 and OBS_STATUS=A). Each path runs in a fresh process with
  libraries already loaded and the file on disk; every answer is checked.</p>
  <div class="fig">{chart_analyst()}</div>
  {table(["Library", "Input", "2M: time", "2M: peak memory", "Values"],
         [[r[1], r[2], r[3], r[4], r[5]] for r in D["analyst_table"] if r[0] == "Python"],
         highlight=lambda r: r[1] == "Arrow", num_cols=(2, 3), cls="dense")}
  <div class="two">
    <div><h4>Exact values</h4><p>Text readers return floats, so the 2-million sum drifts by about 2×10⁻⁶. Arrow's
      decimal128 stays exact in DuckDB, pyarrow, polars and pandas.</p></div>
    <div><h4>One pandas argument matters</h4><p>The default <code>to_pandas()</code> turns decimals into Python objects
      (0.81 s). With <code>types_mapper=pd.ArrowDtype</code> the data stay in Arrow memory: 0.18 s and 43% less memory.</p></div>
  </div>
""")

P(f"""
  <h2>R, and the state of today's SDMX clients</h2>
  {table(["Library", "Input", "250k: time", "2M: time", "2M: peak memory"], [
      ["arrow + dplyr", "Arrow", "0.16 s", "0.26 s", "343 MB"],
      ["data.table::fread", "SDMX-CSV", "0.10 s", "1.07 s", "481 MB"],
      ["readr::read_csv", "SDMX-CSV", "0.43 s", "2.9 s", "725 MB"],
      ["rsdmx", "SDMX-ML", "100 s", "> 900 s, stopped", "—"]],
      highlight=lambda r: r[1] == "Arrow", num_cols=(2, 3, 4))}
  <p>R has no decimal type, so every R path sums doubles. At 250,000 observations the fastest CSV reader is quicker than
  Arrow (0.10 s against 0.16 s); at 2 million Arrow is four times faster and uses less memory.</p>
  <h3>Compatibility findings with SDMX client libraries</h3>
  <ul>
    <li><b>sdmx1 2.28</b> read SDMX-ML but not this NSIWS build's SDMX-JSON: version 1.0 failed looking for a top-level
      <code>structure</code> (NSIWS nests it under <code>data</code>); version 2.0 failed on <code>structures</code> being a list.</li>
    <li><b>pysdmx 1.24</b> read SDMX-ML (11.6 s) and SDMX-CSV (4.5 s) and refused this SDMX-JSON 1.0 as an unsupported flavour.</li>
    <li>sdmx1 builds the full SDMX information model rather than only a table, so its time is not a like-for-like
      comparison; it is shown because many Python users run it. Its time varied between 113 and 192 s across three runs.</li>
  </ul>
  <p class="note">These are findings about one pairing of versions, to be shared with the maintainers. Reading Arrow
  directly in SDMX client libraries would combine their structure handling with Arrow's speed.</p>
  <h3>What the R user writes</h3>
  <pre>accept &lt;- "application/vnd.apache.arrow.stream;profile=sdmx-dict-zstd"
resp   &lt;- httr2::req_perform(httr2::req_headers(httr2::request(url), Accept = accept))
table  &lt;- arrow::read_ipc_stream(httr2::resp_body_raw(resp), as_data_frame = FALSE)
df     &lt;- dplyr::collect(table)   # coded columns as factors, OBS_VALUE as double</pre>
  <h3>What an SDMX client library could add</h3>
  <p>sdmx1, pysdmx or rsdmx could request Arrow for the data and keep doing what they do best: structures, labels and
  codelists from the structure API. The data part would then cost what the Arrow paths above cost, instead of a full
  XML or JSON parse.</p>
""")

P(f"""
  <h2>Loading into databases: faster than CSV, much faster than SDMX-ML</h2>
  <p class="lead">A receiving institution loads the response into its own database. Each path starts from the file and
  ends when the rows are committed; the database is then queried for count, exact sum, nulls, series attributes and
  period range. All 36 runs matched.</p>
  <div class="fig">{chart_receiver()}</div>
  {table(["Receiver", "Format", "250k", "2M", "2M client memory"],
         [[db, f, f"{D['receiver_250k_s'][db][k]:.2f} s", f"{D['receiver_2m_s'][db][k]:.2f} s", f"{D['receiver_memory_2m_mb'][db][k]:,} MB"]
          for db in ("PostgreSQL 17", "DuckDB 2.0") for k, f in enumerate(D["receiver_2m_s"]["formats"])],
         highlight=lambda r: r[1] == "Arrow", num_cols=(2, 3, 4), cls="dense")}
  <div class="two">
    <div><h4>Types travel with the data</h4><p>Without declared types DuckDB read OBS_VALUE as a float (the 250,000 sum
      drifted by 0.0007), UNIT_MULT as an integer and TIME_PERIOD as a date, which works only for daily data. The CSV
      load was exact only because the type was declared by hand.</p></div>
    <div><h4>Less receiver code</h4><p>SDMX-ML needs a parser; through Python it took 1.2 GB of client memory for DuckDB.
      Arrow loads with one ADBC call into PostgreSQL (binary COPY) or one SQL statement in DuckDB.</p></div>
  </div>
""")

P(f"""
  <h2>Browser data viewers: an alternative to JSON-stat</h2>
  <p class="lead">Many data browsers convert SDMX into JSON-stat on the server before the page can draw a table. A research
  data viewer built for this work reads Arrow directly in a Web Worker, keeps the data resident and answers every
  filter, pivot and page change without a second request.</p>
  <h3>Streaming: the first rows arrive early</h3>
  <p>Because Arrow arrives in self-contained batches, a client can work while the response is still downloading.
  In a browser Web Worker reading 2 million observations, the first 100 rows were ready after
  {D['browser']['stream']['rows'][1][2]} ms from Arrow; SDMX-JSON had to be received and parsed whole first
  ({D['browser']['stream']['rows'][0][2]} ms).</p>
  {table(["Browser worker, 2M observations", "Bytes", "First rows", "Complete", "Memory increase"],
         [[r[0], f"{r[1]:.1f} MB", f"{r[2]:,} ms", f"{r[3]:,} ms", f"{r[4]} MiB"] for r in D["browser"]["stream"]["rows"]],
         highlight=lambda r: r[0].startswith("Arrow"), num_cols=(1, 2, 3, 4))}
  <p class="src">{escape(D['browser']['stream']['run'])}. {escape(D['browser']['stream']['note'])}.</p>
  <h3>A resident viewer: Arrow against JSON-stat</h3>
  {table(["Case", "Format", "Bytes", "On screen, local", "On screen, 10 Mbit/s", "Browser memory"],
         [[r[0], r[1], f"{r[2]:.2f} MB", f"{r[3] / 1000:.2f} s", f"{r[4] / 1000:.2f} s", f"+{r[5]} MiB"] for r in D["browser"]["viewer"]["rows"]],
         highlight=lambda r: r[1] == "Arrow", num_cols=(2, 3, 4, 5), cls="dense")}
  <p class="src">Browser memory: extra memory from load to first view (whole-browser PSS). {escape(D['browser']['viewer']['run'])}.
  {escape(D['browser']['viewer']['note'])}. Every displayed cell is checked against an independent oracle.</p>
  <div class="two">
    <div><h4>What it shows</h4><p>Decoding Arrow was faster than parsing JSON-stat, and the browser needed roughly half the
      memory. With sparse data Arrow was also the smallest payload. Once loaded, filters and pivots answered in about
      50 ms for every format.</p></div>
    <div><h4>Where it does not help</h4><p>On a slow link the dense case is bound by bytes: the dictionary stream was 12.2 MB
      against 10.9 MB of gzipped JSON-stat, so JSON-stat was ready first (10.3 s against 10.9 s). The viewer is a research
      prototype on static fixtures, not a product.</p></div>
  </div>
""")

P(f"""
  <h2>Compatibility and robustness</h2>
  {table(["Area", "Tested", "Result"], [
      ["Python readers", "pyarrow 25, DuckDB 2.0, polars 2.2, pandas 3.0", "all profiles read; decimals exact"],
      ["R", "arrow package", "all profiles read; values as doubles"],
      ["Browser", "Arrow JS 21.2; a React data viewer decoding in the page", "all profiles read; the viewer's worker paths take Int8 dictionaries and refuse wider ones explicitly"],
      ["Linux host", "stock NSIWS 10.16 + SQL Server in a disposable lab", "all profiles served; standard formats unchanged"],
      ["Windows host", "Windows Server 2025, IIS in-process, SQL Server 2022 LocalDB", "the five standard profiles served; stock host restarts cleanly"],
      ["Kubernetes", "kind cluster, non-root images", "Arrow served; stock rollback; incremental 50k/2 batches"],
      ["SDMX 3.0 REST API", "same flows through /rest/v2/data", "byte-identical streams to the 2.1 API"],
      ["Public-data guard", "rule authorization, policy module, unconfirmed scope", "Arrow withheld (406); standard formats unchanged"],
      ["Failure cases", "late decimal failure, abandoned stream, unknown code, batch boundaries", "error or incomplete stream, never a wrong complete one"]])}
  <h3>Wide dictionaries for large code lists</h3>
  <p>Code lists above 128 codes (regions, industries, products) are common in published data (appendix). The standard
  dictionary profiles send them as text; the wide profiles <code>sdmx-wide-dict-zstd</code> and <code>sdmx-text-wide-dict-zstd</code>
  encode them with Int16 or Int32 indices, marked in the schema metadata. With a {D['wide_dictionary']['codes']:,}-code dimension the
  size almost halves; on the live service a {D['wide_dictionary']['live_codes']}-code area column took
  {D['wide_dictionary']['live_v1_bytes'] / 1e6:.2f} MB → {D['wide_dictionary']['live_wide_bytes'] / 1e6:.2f} MB, with identical rows on both REST APIs.</p>
  <div class="fig">{chart_wide()}</div>
""")

P(f"""
  <h2>Where Arrow can help</h2>
  <p class="lead">The measurements point to six places where typed, columnar SDMX data changes the work, and two
  that are worth exploring next.</p>
  {table(["Area", "Today", "With Arrow", "Evidence"], [
      ["API dissemination of large queries", "server writes every value as text", f"{cpu_cut * 100:.0f}% less server CPU at 2M; ready {ready_j / ready_a:.1f}× sooner", "measured, page 5"],
      ["Analysts in Python and R", "parse XML/CSV, values become floats", "a table in 0.1–0.3 s, exact decimals in Python", "measured, pages 6–7"],
      ["Data browsers and dashboards", "server-side JSON-stat conversion", "read in the page, first rows early, about half the memory", "prototype, pages 3 and 9"],
      ["Exchange between institutions", "receiver declares types by hand", "types travel; faster load into PostgreSQL and DuckDB", "measured, page 8"],
      ["Bulk download files", "download the whole compressed file", "same layout as Parquet: read one area or series in place", "experiment, page 12"],
      ["SDMX client libraries", "full parse of the data message", "request Arrow for data, keep structure handling", "proposal, page 7"],
      ["AI assistants and agents", "an agent must fetch, parse and type SDMX before it can answer", "load the response straight into a DuckDB or pandas tool with types; small, exact, self-describing", "idea, not measured"],
      ["Internal pipelines", "CSV hand-offs between processing steps", "one columnar format from the API to the warehouse", "idea, not measured"]],
      cls="dense")}
  <h3>Why the format fits these cases</h3>
  <ul>
    <li><b>Self-describing:</b> column names are SDMX component IDs, and the dataflow, DSD and attribute attachment travel
      in the schema metadata, so a table can be traced back to its structure.</li>
    <li><b>Exact:</b> decimal values are not rounded on the way; a value that does not fit is refused, not altered.</li>
    <li><b>Shared:</b> the same bytes are read by Python, R, JavaScript, Java, Rust and SQL engines without an SDMX-specific
      parser.</li>
    <li><b>Safe to stream:</b> batches can be used as they arrive, and the explicit end-of-stream marker tells a complete
      response from an interrupted one.</li>
  </ul>
  <p class="note">For AI assistants the point is practical: a tool that loads an SDMX query into DuckDB or pandas can do so
  in one call, with correct types, instead of asking a language model to read XML or JSON. This has not been measured here;
  it is a direction for joint work with teams building SDMX tools for AI agents.</p>
""")

P(f"""
  <h2>Beyond the API: bulk files</h2>
  <p class="lead">The same column layout works on disk as Parquet. Many offices publish whole dataflows as compressed
  files; a Parquet file can instead be queried in place, fetching only the parts a filter needs.</p>
  {table(["Question", "Compressed SDMX-CSV", "Sorted Parquet, read in place"], [
      ["One reference area (10%)", f"{bp['one_area']['csv_gz'][0]:.1f} MB, {bp['one_area']['csv_gz'][1]:.2f} s", f"{bp['one_area']['parquet'][0]:.1f} MB, {bp['one_area']['parquet'][1]:.2f} s"],
      ["One series (200 observations)", f"{bp['one_series']['csv_gz'][0]:.1f} MB, {bp['one_series']['csv_gz'][1]:.2f} s", f"{bp['one_series']['parquet'][0]:.1f} MB, {bp['one_series']['parquet'][1]:.2f} s"],
      ["One period across all series", f"{bp['cross_section']['csv_gz'][0]:.1f} MB, {bp['cross_section']['csv_gz'][1]:.2f} s", f"{bp['cross_section']['parquet'][0]:.1f} MB, {bp['cross_section']['parquet'][1]:.2f} s"]],
      num_cols=(1, 2))}
  <p class="src">polars reading over HTTP range requests; {escape(bp['link'])}; 2 million observations. The layout decides the result:
  unsorted Parquet with default settings was larger than the compressed CSV (24.9 MB) and slower. This is future work, not part of the extension.</p>
  <h3>Next steps</h3>
  <ol>
    <li>Release version 0.1 for public-data installations of the NSI Web Service.</li>
    <li>Propose to the NSIWS maintainers that plug-in formats can declare SDMX 3.0, so several measures and array values can be served too.</li>
    <li>Invite statistical offices to run it on their own public dataflows and share sizes and times: real data and
      real networks are what these lab results cannot show.</li>
    <li>Work with sdmx1, pysdmx and R maintainers on the JSON findings and on reading Arrow directly.</li>
    <li>Publish a one-page guide for analysts: one request header, one line in pandas, polars, DuckDB or R.</li>
  </ol>
  <h3>How to request it</h3>
  <pre>GET /rest/data/&lt;flow&gt;/&lt;key&gt;
Accept: application/vnd.apache.arrow.stream;profile=sdmx-dict-zstd

table = pyarrow.ipc.open_stream(response.content).read_all()      # Python
df &lt;- arrow::read_ipc_stream(httr2::resp_body_raw(resp))          # R</pre>
""")


# ---------- public structures: data ----------
coverage = json.loads((HERE / "structure-profiles-summary.json").read_text())
V3 = json.loads((HERE / "structure-profile-v3.json").read_text())
ORGS = {k: v for k, v in coverage["organisations"].items()
        if (v["stats"].get("DSD resolved") or [None])[0] and v["stats"]["DSD resolved"][0] >= 20}
LIGHT = "#a9cdf5"


def pct(n, d):
    return 100 * n / d if n is not None and d else None


def refused_share_v3(org):
    """Share of a publisher's DSDs the gate refuses for SDMX 3.0-only measures, from the 3.0 scan."""
    v = V3["organisations"].get(org, {}).get("summary")
    if not v or not v["dsds"]:
        return 0.0
    return (v["several_measures"] + v["measure_not_obs_value"]) / v["dsds"]


def served(org):
    total, _, structural = ORGS[org]["stats"]["DSD resolved"]
    return total, round(structural * (1 - refused_share_v3(org)))


def chart_coverage():
    rows = sorted(ORGS, key=lambda o: -ORGS[o]["stats"]["DSD resolved"][0])
    W, left, barw, rowh, top = 680, 110, 400, 27, 26
    H = top + rowh * len(rows) + 16
    out = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" font-family="{FONT}">']
    for t in (0, 25, 50, 75, 100):
        x = left + barw * t / 100
        out.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{top - 6}" y2="{top + rowh * len(rows)}" stroke="{GRID}"/>')
        out.append(text(x, top - 10, f"{t}%", 10, anchor="middle"))
    for i, org in enumerate(rows):
        total, ok = served(org)
        y = top + i * rowh
        out.append(text(left - 8, y + 15, org, 11.5, INK, anchor="end", weight=500))
        out.append(f'<rect x="{left}" y="{y + 4}" width="{barw}" height="15" rx="2" fill="#f1f2f4"/>')
        out.append(f'<rect x="{left}" y="{y + 4}" width="{barw * ok / total:.1f}" height="15" rx="2" fill="{ACCENT}"/>')
        out.append(text(left + barw + 10, y + 15, f"{100 * ok / total:.0f}% of {total:,} dataflows", 10.5))
    out.append("</svg>")
    return "".join(out)


v3_imf_msd = V3["organisations"]["IMF"]["summary"]["msd_link"]
tot = sum(ORGS[o]["stats"]["DSD resolved"][0] for o in ORGS)
ok_all = sum(served(o)[1] for o in ORGS)
eu_total = ORGS["Eurostat"]["stats"]["DSD resolved"][0]
ok_ne = ok_all - served("Eurostat")[1]

P(f"""
  <div class="tag">Coverage</div>
  <h2>What SDMX Arrow covers in published data</h2>
  <p class="lead">We read the public structural metadata of {len(ORGS)} large SDMX publishers and checked every resolvable dataflow
  against SDMX Arrow's structural rules. An estimated {100 * ok_all / tot:.1f}% of {tot:,} dataflows can be served as Arrow
  ({100 * ok_ne / (tot - eu_total):.1f}% outside Eurostat).</p>
  <div class="fig">{chart_coverage()}</div>
  <h3>What is not covered, and why</h3>
  <ul class="tight">
    <li><b>SDMX 3.0 several measures and measures not named OBS_VALUE</b>, today only at the IMF ({100 * refused_share_v3("IMF"):.0f}% of its DSDs).
      The NSI Web Service hands plug-in formats a single value per observation, so these are refused rather than served incomplete;
      a small change to the host would lift this (technical documentation, section 1.1).</li>
    <li><b>Array values</b> (SDMX 3.0) are refused for the same reason; none were found in the structures we read.</li>
    <li>Access-controlled, embargoed or preview data are out of scope: version 0.1 runs only on installations that publish public data.</li>
    <li><b>Not yet tested:</b> {v3_imf_msd} IMF structures link to a metadata structure (SDMX 3.0). They are counted as served; whether
      reference metadata attached to their data reaches a plug-in format has not been checked.</li>
  </ul>
  <p class="src">Structural estimate per dataflow, publishers with at least 20 resolved DSDs; IMF reduced by its share of DSDs with
  SDMX 3.0-only measures. It is not live acceptance per publisher. Detail and method: appendix.</p>
""")

P(f"""
  <h2>Method and test inventory</h2>
  <p>All measurements ran on GitHub-hosted runners (2 vCPU, 7.7 GB): stock NSIWS 10.16 built from source, SQL Server in a
  disposable container, and a fictional dataflow of 10,000 series (9 dimensions, 3 attributes) over up to 200 days.
  Server responses are checked against the fictional fixture. Client/database tests report their own exactness and tolerance checks.</p>
  {table(["Test area", "What is checked", "Scale"], [
      ["Encoder and adapter", "round trips, batch boundaries, aborts, late decimal failure, unknown codes, byte parity between adapter and core, scope guard", "source CI on every change"],
      ["Server release matrix", "bytes, server CPU, first byte, client decode, memory; every response verified", "60 responses, 39.6M observations"],
      ["Hosts", "install, standard format parity, rollback; all profiles on Linux, five standard profiles on IIS, streamed batch on Kubernetes", "Release code: Linux, IIS, Kubernetes, guard A/B"],
      ["Python clients", "13 paths: sdmx1, pysdmx, pandas, polars, pyarrow, DuckDB; exactness", "250k and 2M, 2–3 runs"],
      ["R clients", "rsdmx, readr, data.table, arrow", "250k and 2M, 2–3 runs"],
      ["Database loading", "PostgreSQL and DuckDB from SDMX-ML, CSV, Arrow; in-database fingerprint", "36 runs"],
      ["Wide dictionaries", "Int8/16/32 widths; same rows as the standard profiles on both APIs; live and lab sizes", "2 fixtures, 2 APIs, 2 profile pairs"],
      ["Bulk Parquet", "4 questions × 4 readers × 4 file layouts, loopback and emulated link", "3 runs each"],
      ["Browser", "streamed preview, resident viewer against JSON-stat, every displayed cell against an oracle", "6 samples per format; 45 viewer trials"]])}
  <h3>Limits</h3>
  <ul class="tight">
    <li>Synthetic, regular data may compress better than real statistics; real dataflows will differ. Server and wide-dictionary results use the release code; client and database tests read streams of the same profile from earlier builds.</li>
    <li>Server, client and database share one small machine; wire sizes are measured, real network times are not.</li>
    <li>Two or three runs per point on shared runners; long CPU-bound paths varied by up to 40%.</li>
    <li>Client and database tests read a stream of the same profile from a research prototype, verified row by row and within
      64 bytes of the extension's 2-million stream; server results use the extension itself.</li>
  </ul>
  <h3>Reproducibility</h3>
  <p class="src">Server: {escape(s['run'])}. Python and R: {escape(D['analyst_python_2m_s']['run'])}. Databases:
  {escape(D['receiver_2m_s']['run'])}. Wide dictionaries: {escape(D['wide_dictionary']['run'])}. Bulk files: {escape(bp['run'])}. Browser: {escape(D['browser']['stream']['run'])}; {escape(D['browser']['viewer']['run'])}.
  The data are fictional; no institutional data, credentials or internal addresses are used. Raw synthetic results: <code>doc/release/arrow-v0.1/evidence</code> in the repository.</p>
""")



# ---------- appendix: SDMX structures in practice ----------
V3O = V3["organisations"]
v3_dsds = sum(v["summary"]["dsds"] for v in V3O.values() if "summary" in v)
v3_only = {o: v["summary"] for o, v in V3O.items() if "summary" in v}
several = sum(v["several_measures"] for v in v3_only.values())
arrays = sum(v["arrays"] for v in v3_only.values())
using3 = [o for o, v in v3_only.items() if v["sdmx30_only_any"]]

P(f"""
  <div class="tag">Appendix</div>
  <h2>SDMX structures in practice, December 2026</h2>
  <p class="lead">To test SDMX Arrow against real structures we read the public structural metadata of 13 SDMX publishers.
  The result is a snapshot of how SDMX is used today that is hard to obtain otherwise, so we publish it as a separate appendix.</p>
  <div class="cards">
    <div class="card"><div class="big">{tot:,}</div><div class="was">resolvable dataflows</div><div class="what">profiled through the SDMX 2.1 APIs</div></div>
    <div class="card"><div class="big">{v3_dsds:,}</div><div class="was">data structure definitions</div><div class="what">read through SDMX 3.0 structure APIs</div></div>
    <div class="card"><div class="big">{len(using3)}</div><div class="was">of {len(v3_only)} publishers with a 3.0 API</div><div class="what">use SDMX 3.0-only features</div></div>
  </div>
  <h3>Inside</h3>
  <ol class="tight">
    <li>SDMX 3.0 in practice: who offers it, who authors in it, which new features are used.</li>
    <li>Structure features by publisher: measures, time, attribute levels, large code lists.</li>
    <li>Notable findings and structure sizes.</li>
    <li>How the scans were done and what they cannot tell.</li>
  </ol>
  <p class="note">Only public structural metadata was read: dataflows, data structure definitions and code lists. No observations,
  credentials or private endpoints. Counts are a snapshot of 20–21 December 2026.</p>
""")


def chart_v3():
    rows = sorted(v3_only, key=lambda o: -v3_only[o]["dsds"])
    W, left, barw, rowh, top = 680, 96, 230, 30, 40
    H = top + rowh * len(rows) + 6
    out = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" font-family="{FONT}">']
    out.append(text(left, 16, "3.0-style versions (X.Y.Z)", 11, INK, weight=600))
    out.append(text(left + barw + 70, 16, "DSDs using SDMX 3.0-only features", 11, INK, weight=600))
    for i, org in enumerate(rows):
        v = v3_only[org]; n = v["dsds"]; y = top + i * rowh
        out.append(text(left - 8, y + 14, org, 11.5, INK, anchor="end", weight=500))
        for k, (val, x0) in enumerate(((v["semver"], left), (v["sdmx30_only_any"], left + barw + 70))):
            w = barw * val / n
            out.append(f'<rect x="{x0}" y="{y + 3}" width="{barw}" height="15" rx="2" fill="#f1f2f4"/>')
            if w: out.append(f'<rect x="{x0}" y="{y + 3}" width="{w:.1f}" height="15" rx="2" fill="{ACCENT if k == 0 else "#e8743b"}"/>')
            out.append(text(x0 + barw + 6, y + 14, f"{100 * val / n:.0f}%", 10.5))
        out.append(text(left - 8, y + 26, f"{n:,} DSDs", 9, anchor="end"))
    out.append("</svg>")
    return "".join(out)


imf = v3_only["IMF"]
P(f"""
  <div class="tag">Appendix · SDMX 3.0</div>
  <h2>SDMX 3.0 in practice</h2>
  <p class="lead">Five of the ten publishers we probed answer SDMX 3.0 structure queries. Offering the API and using the 3.0 information model
  are different things: most structures are still SDMX 2.1 structures served through a 3.0 API.</p>
  <div class="fig">{chart_v3()}</div>
  <p class="src">No SDMX 3.0 structure API: {escape(", ".join(f"{k} ({v})" for k, v in V3["no_v3"].items()))}; the Pacific Community's endpoint answered with no content.</p>
  {table(["Publisher", "DSDs", "3.0-style version", "Several measures", "Measure not OBS_VALUE", "Linked metadata structure", "Array values"],
         [[o, f"{v['dsds']:,}", f"{v['semver']:,}", f"{v['several_measures']:,}", f"{v['measure_not_obs_value']:,}", f"{v['msd_link']:,}", f"{v['arrays']:,}"]
          for o, v in sorted(v3_only.items(), key=lambda kv: -kv[1]['dsds'])], num_cols=(1, 2, 3, 4, 5, 6), cls="dense")}
  <ul class="tight">
    <li><b>Only the IMF uses the new information model</b>: {imf['sdmx30_only_any']} of {imf['dsds']} DSDs, mostly through a link to a metadata structure
      ({imf['msd_link']}); {imf['several_measures']} have several measures (up to 8) and {imf['measure_not_obs_value']} name their single measure differently.</li>
    <li><b>ABS authors in 3.0 style</b>: {100 * v3_only['ABS']['semver'] / v3_only['ABS']['dsds']:.0f}% of its DSDs carry semantic versions, but none uses a 3.0-only feature.</li>
    <li><b>Eurostat serves all {v3_only['Eurostat']['dsds']:,} DSDs through SDMX 3.0</b>, but every one is a 2.1-style structure.</li>
    <li><b>Several measures are rare</b>: {several} of {v3_dsds:,} DSDs ({100 * several / v3_dsds:.2f}%), in surveys and metadata tables rather than time series. <b>Array values: {arrays}.</b></li>
  </ul>
""")


cl_share = {}
for o, d in ORGS.items():
    tot_o = d["stats"]["DSD resolved"][0]
    wide = (d["stats"].get("At least one confirmed >128-code list") or [None])[0]
    unknown = sum((d["stats"].get(k) or [0])[0] or 0 for k in ("Explicit codelist reference unresolved", "No explicit codelist reference found"))
    cl_share[o] = None if (wide is not None and wide < tot_o / 100 and unknown > tot_o / 2) else pct(wide, tot_o)
size_rows = []
for o, v in sorted(v3_only.items(), key=lambda kv: -kv[1]["dsds"]):
    size_rows.append([o, f"{v['dsds']:,}", f"{v['dimensions_median_max'][0]} / {v['dimensions_median_max'][1]}",
                      f"{v['attributes_median_max'][0]} / {v['attributes_median_max'][1]}", f"{v['no_time']:,}", f"{v['groups']:,}", f"{v['dataset_attributes']:,}"])
wide_hi = sorted((o for o, x in cl_share.items() if x is not None and x >= 80), key=lambda o: -ORGS[o]["stats"]["DSD resolved"][0])
P(f"""
  <div class="tag">Appendix · findings</div>
  <h2>Notable findings</h2>
  <ol class="findings">
    <li><b>An SDMX 3.0 API is not SDMX 3.0 data.</b> Eurostat answers 3.0 structure queries for all {v3_only['Eurostat']['dsds']:,} of its DSDs, and every one is an SDMX 2.1-style structure.</li>
    <li><b>One publisher uses the 3.0 information model.</b> {imf['sdmx30_only_any']} of {imf['dsds']} IMF DSDs use a 3.0-only feature, most often a link to a metadata structure; no other publisher uses any.</li>
    <li><b>Authoring moves before the model.</b> {100 * v3_only['ABS']['semver'] / v3_only['ABS']['dsds']:.0f}% of ABS and {100 * imf['semver'] / imf['dsds']:.0f}% of IMF DSDs carry three-part semantic versions; ABS uses no 3.0-only feature.</li>
    <li><b>Several measures are an exception, not a trend.</b> {several} of {v3_dsds:,} DSDs ({100 * several / v3_dsds:.2f}%), all at the IMF, in data-quality surveys and metadata tables rather than time series.</li>
    <li><b>Array values do not appear</b> in any of the {v3_dsds:,} DSDs.</li>
    <li><b>Large code lists are the norm.</b> At {", ".join(wide_hi[:-1])} and {wide_hi[-1]} at least 80% of dataflows reference a code list of more than 128 codes.</li>
    <li><b>Attribute placement follows house styles.</b> Eurostat attaches attributes to observations only; the IMF declares groups in {100 * imf['groups'] / imf['dsds']:.0f}% of its DSDs; ABS uses dataset-level attributes in a third of its structures.</li>
    <li><b>Structures without a time dimension exist but are rare</b>: {v3_only['OECD']['no_time']} at the OECD and {imf['no_time']} at the IMF.</li>
  </ol>
  <h3>Structure sizes (SDMX 3.0 view, per DSD)</h3>
  {table(["Publisher", "DSDs", "Dimensions (median / max)", "Attributes (median / max)", "No time dimension", "Groups", "Dataset attributes"],
         size_rows, num_cols=(1, 2, 3, 4, 5, 6), cls="dense")}
  <p class="src">SDMX 3.0 structure scan, run {V3["scan_run"]}; counts per DSD, all versions the publisher marks as latest.</p>
""")

TOPICS = [
    ("Measures", [("Single OBS_VALUE", "one|OBS_VALUE"), ("Measure dimension (2.1)", "measure|dimension")]),
    ("Time", [("No TIME_PERIOD", "no|TIME_PERIOD")]),
    ("Attributes", [("Dataset attributes", "dataset|"), ("Groups declared", "groups|declared"), ("Group attributes", "group|"),
                    ("Series attributes", "series|"), ("Observation attributes", "observ-|ation")]),
    ("Codelists", [("At least one confirmed >128-code list", "list over|128 codes")]),
]


def chart_features():
    rows = sorted(ORGS.items(), key=lambda kv: -kv[1]["stats"]["DSD resolved"][0])
    cols = [(topic, key, label) for topic, items in TOPICS for key, label in items]
    left, top, cw, rh = 96, 62, 56, 24
    W = left + cw * len(cols) + 8
    H = top + rh * len(rows) + 8
    out = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" font-family="{FONT}">']
    x = left
    for topic, items in TOPICS:
        out.append(text(x + 2, 14, topic, 11, INK, weight=600))
        out.append(f'<line x1="{x + 2}" x2="{x + cw * len(items) - 4}" y1="20" y2="20" stroke="{INK2}" stroke-width="1"/>')
        for _, label in items:
            for k, part in enumerate(label.split("|")):
                out.append(text(x + cw / 2, 34 + 11 * k, part, 8.4, anchor="middle"))
            x += cw
    for i, (org, d) in enumerate(rows):
        y = top + i * rh
        total = d["stats"]["DSD resolved"][0]
        out.append(text(left - 8, y + 15, org, 11, INK, anchor="end", weight=500))
        for j, (_, key, _) in enumerate(cols):
            v = pct((d["stats"].get(key) or [None])[0], total)
            cx = left + j * cw
            unknown = sum((d["stats"].get(k) or [0])[0] or 0 for k in ("Explicit codelist reference unresolved", "No explicit codelist reference found"))
            if key.startswith("At least one confirmed") and v is not None and v < 1 and unknown > total / 2:
                v = None  # code lists not resolvable: unknown, not absent
            if v is None:
                fill, label, colour = "#f6f6f7", "?", INK2
            else:
                a = 0.08 + 0.92 * v / 100 if v > 0 else 0
                fill = f"rgba(37,125,224,{a:.2f})" if v > 0 else "#fafafa"
                label, colour = (f"{v:.0f}%" if v >= 1 or v == 0 else "<1%"), ("#fff" if v > 55 else INK)
            out.append(f'<rect x="{cx + 2}" y="{y + 2}" width="{cw - 4}" height="{rh - 4}" rx="2" fill="{fill}"/>')
            out.append(text(cx + cw / 2, y + 16, label, 9.5, colour, anchor="middle", weight=500))
    out.append("</svg>")
    return "".join(out)


P(f"""
  <div class="tag">Appendix · structure features</div>
  <h2>Structure features by publisher</h2>
  <p class="lead">Share of each publisher's dataflows that use a feature. Darker means more common. "?" means the scan could not tell.</p>
  <div class="fig">{chart_features()}</div>
  <div class="two">
    <div><h4>Measures and time</h4><p>In their SDMX 2.1 form all resolved dataflows have one <code>OBS_VALUE</code> and no measure dimension; SDMX 3.0 measures are on the previous page. DSDs without <code>TIME_PERIOD</code> occur at the OECD and IMF.</p></div>
    <div><h4>Attributes</h4><p>Attribute placement differs sharply: Eurostat attaches almost everything to observations, the IMF and BIS use groups and dataset-level attributes, ABS uses dataset-level attributes for a third of its flows. SDMX Arrow serves all four levels.</p></div>
  </div>
  <div class="two">
    <div><h4>Codelists over 128 codes</h4><p>Large code lists (areas, indicators, classifications) are common. The 128-code profiles send those columns as text; the wide-dictionary profiles encode them, for example 2.08 MB → 1.43 MB on a 140-code area column.</p></div>
    <div><h4>Reading the counts</h4><p>Counts are lower bounds: unresolved DSDs and inaccessible code lists are unknown, not absent. A publisher's 3.0 endpoint alone is not a 3.0-only feature.</p></div>
  </div>
""")

notes = []
for org, d in coverage["organisations"].items():
    r = d["stats"].get("DSD resolved") or [None]
    pub = (d["stats"].get("Published (catalogues seen)") or [None])[0]
    fails = "; ".join(d["failures"]) if d["failures"] else ""
    if org == "ISTAT":
        status = "5,099 flows listed; DSD scan timed out (rate limit), not classified"
    elif org == "StatCan":
        status = "no standard catalogue; 2 documented DSDs checked, not counted"
    elif r[0] and r[0] < 20:
        status = f"{r[0]} dataflow(s) resolved, too few to chart"
    else:
        status = f"{r[0]:,} of {pub:,} listed flows resolved" if pub else f"{r[0]:,} resolved"
    notes.append([org, d["scope"], status, (fails[:90] + "…") if len(fails) > 90 else fails])
P(f"""
  <div class="tag">Appendix · method</div>
  <h2>How the scan was done, and what it does not know</h2>
  <ul class="tight">
    <li>Public structural metadata only (dataflows, DSDs, code lists); no observations, credentials or private endpoints.</li>
    <li>Counted per dataflow; latest advertised versions; DSD references matched exactly.</li>
    <li>Classification by a Python model of the gate; 30 sampled Eurostat DSDs were also run through the actual C# gate with zero disagreements.</li>
    <li>SDMX 3.0: every DSD read through each publisher's 3.0 structure API (Eurostat one by one, others in bulk); semantic version and 3.0-only features recorded per DSD (scan run {V3["scan_run"]}).</li>
    <li>Unknown is reported as unknown: failed endpoints and unresolved references are never counted as supported.</li>
  </ul>
  {table(["Publisher", "Scope", "Result", "Endpoint failures"], notes, cls="dense")}
  <p class="src">Lab scan run {coverage["scan_run"]}, C# spot-check run {coverage["gate_run"]};
  per-publisher detail: <code>doc/report/structure-profiles-summary.json</code>.</p>
""")

CSS = f"""
@page {{ size: A4; margin: 0; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; font-family: {FONT}; color: {INK}; font-size: 10pt; line-height: 1.48;
       -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
.page {{ width: 210mm; height: 297mm; padding: 20mm 20mm 18mm; position: relative; page-break-after: always; overflow: hidden; }}
h1 {{ font-family: 'Inter Display', {FONT}; font-size: 34pt; line-height: 1.08; letter-spacing: -0.02em; margin: 6mm 0 6mm; font-weight: 700; }}
h2 {{ font-family: 'Inter Display', {FONT}; font-size: 19pt; line-height: 1.2; letter-spacing: -0.01em; margin: 0 0 4mm; font-weight: 700; }}
h3 {{ font-size: 12pt; margin: 7mm 0 2mm; }}
h4 {{ font-size: 10.5pt; margin: 0 0 1.5mm; color: {INK}; }}
p {{ margin: 0 0 3mm; }}
.kicker {{ font-size: 9pt; letter-spacing: .08em; text-transform: uppercase; color: {INK2}; }}
.cover {{ background: linear-gradient(180deg, #f4f8fe 0, #fff 120mm); }}
.cover .lede {{ font-size: 12pt; line-height: 1.5; color: #2b2f33; max-width: 155mm; }}
.cards {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 5mm; margin: 12mm 0 10mm; }}
.card {{ background: #fff; border: 1px solid #dfe3e8; border-top: 4px solid {ACCENT}; border-radius: 3mm; padding: 6mm 5mm; }}
.card .big {{ font-family: 'Inter Display', {FONT}; font-size: 30pt; font-weight: 700; color: {ACCENT}; line-height: 1; }}
.card .was {{ font-size: 9.5pt; color: {INK2}; margin: 2mm 0 3mm; }}
.card .what {{ font-size: 10.5pt; font-weight: 500; }}
.honest {{ background: #f6f7f8; border-radius: 3mm; padding: 5mm 6mm; font-size: 10pt; color: #2b2f33; }}
.who {{ margin-top: 6mm; font-size: 9pt; color: {INK2}; line-height: 1.6; }} .who a {{ color: {INK2}; }}
.inside {{ margin-top: 6mm; }} .toc {{ display: grid; grid-template-columns: 1fr 1fr; gap: .6mm 8mm; margin-top: 2mm; font-size: 8.8pt; }}
.toc b {{ color: {ACCENT}; display: inline-block; width: 6mm; }}
.ph {{ background: #fff4c2; padding: 0 1.5mm; border-radius: 1mm; color: #5c4b00; }}
.lead {{ font-size: 11.5pt; color: #2b2f33; }}
.tag {{ display: inline-block; font-size: 8.5pt; font-weight: 700; letter-spacing: .08em; text-transform: uppercase;
       color: {ACCENT}; margin-bottom: 3mm; }}
.fig {{ margin: 4mm 0 2mm; }}
.fig svg {{ width: 100%; height: auto; display: block; }}
.src {{ font-size: 8.5pt; color: {INK2}; }}
.note {{ font-size: 10pt; color: #2b2f33; border-left: 3px solid {GRID}; padding-left: 4mm; }}
.three {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 6mm; }}
.two {{ display: grid; grid-template-columns: 1fr 1fr; gap: 8mm; margin: 5mm 0; }}
.three p, .two p {{ font-size: 10pt; color: #2b2f33; }}
ul, ol {{ margin: 0 0 3mm; padding-left: 5mm; }} li {{ margin-bottom: 1.5mm; }}
.page p, .page li {{ text-align: justify; }}
.card *, .three p, .two p, .src, .who, .kicker, .toc, .ph, .foot, td p, ul.tight li {{ text-align: left; }}
ul.tight li, ol.tight li {{ margin-bottom: 1mm; font-size: 9.5pt; }}
pre {{ background: #f3f4f6; border-radius: 2mm; padding: 4mm 5mm; font-family: 'DejaVu Sans Mono', monospace; font-size: 8.8pt; line-height: 1.55; white-space: pre-wrap; }}
code {{ font-family: 'DejaVu Sans Mono', monospace; font-size: 8.6pt; background: #f3f4f6; padding: 0 1mm; border-radius: 1mm; }}
.cta {{ margin-top: 6mm; background: #eef5fd; border-radius: 3mm; padding: 5mm 6mm; }}
table {{ width: 100%; border-collapse: collapse; font-size: 9pt; margin: 3mm 0 4mm; }}
th {{ text-align: left; font-weight: 600; color: {INK2}; border-bottom: 1.5px solid #cfd3d8; padding: 1.6mm 2mm; }}
td {{ border-bottom: 1px solid #eceef1; padding: 1.5mm 2mm; }}
td.num, th.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
tr.hl td {{ background: #f2f7fd; }}
.tech p {{ font-size: 9.8pt; }}
.sub {{ font-size: 15pt; color: {INK2}; margin: -3mm 0 7mm; font-weight: 500; }}
.cards.four {{ grid-template-columns: repeat(4, 1fr); gap: 4mm; margin: 7mm 0 6mm; }}
.cards.four .card {{ padding: 5mm 4mm; }} .cards.four .big {{ font-size: 23pt; }} .cards.four .what {{ font-size: 9.5pt; }} .cards.four .was {{ font-size: 8.5pt; }}
ol.findings {{ padding-left: 5mm; }} ol.findings li {{ margin-bottom: 2.6mm; font-size: 10pt; }}
table.dense {{ font-size: 8.4pt; }} table.profile {{ font-size: 8.2pt; margin: 2mm 0 2mm; }} table.profile td, table.profile th {{ padding: .72mm 1.6mm; }} table.dense td, table.dense th {{ padding: 1.05mm 2mm; }}
.fig.small svg {{ max-height: 70mm; }}
.ph.block {{ display: block; padding: 3mm 4mm; margin-top: 4mm; font-size: 9pt; }}
.foot {{ position: absolute; bottom: 10mm; left: 20mm; right: 20mm; display: flex; justify-content: space-between;
        font-size: 8pt; color: #9aa0a6; border-top: 1px solid {GRID}; padding-top: 2.5mm; }}
"""

import re as _re
_titles = []
for _n, _pg in enumerate(pages[1:], start=2):
    _m = _re.search(r"<h2>(.*?)</h2>", _pg, _re.S)
    if _m:
        _t = _re.sub(r"<[^>]+>", "", _m.group(1)).split(":")[0].strip()
        _titles.append(f"<span><b>{_n}</b> {_t}</span>")
pages[0] = pages[0].replace("__TOC__", "".join(_titles))
pages[:] = [pg.replace("__COVER_ALL__", f"{100 * ok_all / tot:.1f}%").replace("__COVER_N__", f"{tot:,}")
            .replace("__COVER_NE__", f"{100 * ok_ne / (tot - eu_total):.1f}%") for pg in pages]

html = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<title>SDMX Arrow: first measurements</title><style>{CSS}</style></head>
<body>{''.join(pages)}</body></html>"""

(HERE / "report.html").write_text(html, encoding="utf-8")

from playwright.sync_api import sync_playwright  # noqa: E402

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=shutil.which("google-chrome"))
    page = browser.new_page()
    page.goto((HERE / "report.html").as_uri())
    page.wait_for_load_state("networkidle")
    page.pdf(path=str(HERE / "report.pdf"), format="A4", print_background=True, prefer_css_page_size=True)
    browser.close()
print("wrote report.html, report.pdf")



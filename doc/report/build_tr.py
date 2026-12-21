"""Turkish edition of the report: translate the rendered English HTML block by block.

Run build.py first. tr.json maps each English text block (whitespace-normalised)
to Turkish; numbers, charts and layout come from the English build unchanged.
Blocks without an entry stay as they are (names, codes, figures). The script
lists any remaining English prose so a change in build.py cannot go unnoticed.
"""
import json, re, shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
tr = json.loads((HERE / "tr.json").read_text(encoding="utf-8"))
html = (HERE / "report.html").read_text(encoding="utf-8")
norm = lambda x: " ".join(x.split())
BLOCK = re.compile(r'<(p|li|h1|h2|h3|h4|td|th|span|div|text|pre)(\s[^>]*)?>((?:(?!<(?:p|li|h1|h2|h3|h4|td|th|div|ul|ol|table|tr|section|svg|text|pre)[\s>]).)*?)</\1>', re.S)
used = set()


def sub(m):
    key = norm(m.group(3))
    if key in tr:
        used.add(key)
        return f"<{m.group(1)}{m.group(2) or ''}>{tr[key]}</{m.group(1)}>"
    return m.group(0)


out = BLOCK.sub(sub, html)
# Contents: translate each title by the translation of its page heading.
for en, tr_text in tr.items():
    head = en.split(":")[0].strip()
    if f"</b> {head}</span>" in out:
        out = out.replace(f"</b> {head}</span>", f"</b> {tr_text.split(':')[0].strip()}</span>")
out = out.replace("SDMX Arrow · first measurements · v0.1", "SDMX Arrow · ilk ölçümler · v0.1")
out = out.replace('<html lang="en">', '<html lang="tr">').replace("<title>SDMX Arrow: first measurements</title>", "<title>SDMX Arrow: ilk ölçümler</title>")
(HERE / "report.tr.html").write_text(out, encoding="utf-8")

unused = [k for k in tr if k not in used]
body = out[out.index("<body>"):]
left = [norm(t) for t in re.findall(r">([^<>]+)<", body)]
english = sorted({t for t in left if re.search(r"\b(the|and|with|from|for|not|are|is|of|to)\b", t)})
print(f"translated blocks: {len(used)}, unused entries: {len(unused)}, English left: {len(english)}")
for t in english[:40]:
    print("  EN:", t[:120])

from playwright.sync_api import sync_playwright  # noqa: E402
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=shutil.which("google-chrome"))
    page = browser.new_page()
    page.goto((HERE / "report.tr.html").as_uri())
    page.wait_for_timeout(500)
    page.pdf(path=str(HERE / "report.tr.pdf"), format="A4", print_background=True, prefer_css_page_size=True)
    browser.close()
print("wrote report.tr.html, report.tr.pdf")

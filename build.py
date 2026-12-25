"""Build the website from the files in content/ into _site/.

    uv run build.py             build into _site/
    uv run build.py --serve     build, then preview at http://localhost:8000
    uv run build.py --pdf       also print the two CVs to static/cv/*.pdf (needs Edge or Chrome)
    uv run build.py --check     build, then run the quality gate (exit 1 on any failure)
    uv run build.py --drafts    include notes marked `status: draft` (local preview only)

Everything the site says lives in content/. Templates are in templates/, styles and
scripts in static/. The output folder _site/ is disposable: it is rebuilt every time.
"""
from __future__ import annotations

import argparse
import datetime as dt
import functools
import hashlib
import html
import http.server
import json
import math
import re
import shutil
import socketserver
import subprocess
import sys
import threading
from html.parser import HTMLParser
from pathlib import Path

import markdown
import yaml
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

ROOT = Path(__file__).resolve().parent
CONTENT = ROOT / "content"
TEMPLATES = ROOT / "templates"
STATIC = ROOT / "static"
OUT = ROOT / "_site"
ASSETS = "/assets"  # static/ is published here

# ---------------------------------------------------------------------------
# India Albers Equal Area Conic, ellipsoidal (Snyder 1987, eqs. 3-12, 14-1 to 14-4).
# The same CRS as the thesis: +proj=aea +lat_1=12.5 +lat_2=32.5 +lat_0=22 +lon_0=80 +datum=WGS84
# Used to place the opening map's inset dots and the project maps on the outlines made by tools/make_india.py.
# ---------------------------------------------------------------------------
_A = 6378137.0
_F = 1 / 298.257223563
_E2 = _F * (2 - _F)
_E = math.sqrt(_E2)


def _q(phi: float) -> float:
    s = math.sin(phi)
    return (1 - _E2) * (s / (1 - _E2 * s * s) - (1 / (2 * _E)) * math.log((1 - _E * s) / (1 + _E * s)))


def _m(phi: float) -> float:
    s = math.sin(phi)
    return math.cos(phi) / math.sqrt(1 - _E2 * s * s)


_P1, _P2, _P0, _L0 = map(math.radians, (12.5, 32.5, 22.0, 80.0))
_N = (_m(_P1) ** 2 - _m(_P2) ** 2) / (_q(_P2) - _q(_P1))
_C = _m(_P1) ** 2 + _N * _q(_P1)
_RHO0 = _A * math.sqrt(_C - _N * _q(_P0)) / _N


def albers(lat: float, lon: float) -> tuple[float, float]:
    """Projected metres in the India Albers CRS."""
    rho = _A * math.sqrt(_C - _N * _q(math.radians(lat))) / _N
    theta = _N * (math.radians(lon) - _L0)
    return rho * math.sin(theta), _RHO0 - rho * math.cos(theta)


# ---------------------------------------------------------------------------
# Content
# ---------------------------------------------------------------------------
FRONT = re.compile(r"^---\r?\n(.*?)\r?\n---\r?\n(.*)$", re.S)
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


# Typographic apostrophes in plain-text content (India’s, residents’). Markdown bodies get them
# from smarty, which also leaves code alone, so bodies are not touched here.
APOS = re.compile(r"(?<=[A-Za-z0-9])'(?=[A-Za-z])|(?<=s)'(?=[\s,.;:!?)]|$)")


def curly(v):
    if isinstance(v, str):
        return APOS.sub("’", v)
    if isinstance(v, list):
        return [curly(x) for x in v]
    if isinstance(v, dict):
        return {k: curly(x) for k, x in v.items()}
    return v


def load_yaml(name: str):
    return curly(yaml.safe_load((CONTENT / name).read_text(encoding="utf-8")))


def load_md_dir(folder: Path) -> list[dict]:
    items = []
    for p in sorted(folder.glob("*.md")):
        m = FRONT.match(p.read_text(encoding="utf-8"))
        if not m:
            sys.exit(f"{p}: missing front matter (--- ... ---)")
        meta = curly(yaml.safe_load(m.group(1)) or {})
        meta["slug"] = p.stem
        meta["body"] = m.group(2)
        items.append(meta)
    return items


def md(text: str | None) -> Markup:
    if not text:
        return Markup("")
    return Markup(markdown.markdown(str(text), extensions=["extra", "smarty", "sane_lists"],
                                    output_format="html"))


def md_inline(text: str | None) -> Markup:
    out = str(md(text)).strip()
    if out.startswith("<p>") and out.endswith("</p>") and out.count("<p>") == 1:
        out = out[3:-4]
    return Markup(out)


def month(v) -> str:
    v = str(v)
    if v == "present":
        return "present"
    if re.fullmatch(r"\d{4}-\d{2}", v):
        y, mth = v.split("-")
        return f"{MONTHS[int(mth) - 1]} {y}"
    return v


def span(start, end) -> str:
    return f"{month(start)} – {month(end)}"


def years(start, end) -> str:
    y1, y2 = str(start)[:4], "now" if str(end) == "present" else str(end)[:4]
    return y1 if y1 == y2 else f"{y1}–{y2}"


def obfuscate(email: str) -> str:
    return "".join(f"&#{ord(c)};" for c in email)


def coords_label(lat: float, lon: float) -> str:
    def dm(v, pos, neg):
        h = pos if v >= 0 else neg
        v = abs(v)
        d = int(v)
        mnt = round((v - d) * 60)
        if mnt == 60:
            d, mnt = d + 1, 0
        return f"{d}°{mnt:02d}′{h}"
    return f"{dm(lat, 'N', 'S')} {dm(lon, 'E', 'W')}"


class Site:
    def __init__(self, drafts: bool):
        self.site = load_yaml("site.yml")
        self.cv = load_yaml("cv.yml")
        self.pubs = load_yaml("publications.yml")
        self.research = load_yaml("research.yml")
        self.india = json.loads((STATIC / "maps" / "india.json").read_text(encoding="utf-8"))
        self.hero = json.loads((STATIC / "maps" / "hero" / "hero.json").read_text(encoding="utf-8"))
        self.projects = sorted(load_md_dir(CONTENT / "projects"), key=lambda p: str(p["sort"]), reverse=True)
        notes = load_md_dir(CONTENT / "notes")
        self.notes = sorted([n for n in notes if drafts or n.get("status") == "published"],
                            key=lambda n: str(n["date"]), reverse=True)
        self.by_slug = {p["slug"]: p for p in self.projects}
        self.validate()

    def validate(self) -> None:
        threads = self.site["threads"]
        for p in self.projects:
            for key in ("title", "short", "thread", "years", "role", "question", "output"):
                if not p.get(key):
                    sys.exit(f"project {p['slug']}: missing '{key}'")
            if p["thread"] not in threads:
                sys.exit(f"project {p['slug']}: unknown thread {p['thread']}")
            for st in p.get("states") or []:
                if st not in self.india["states"]:
                    sys.exit(f"project {p['slug']}: unknown state {st}")
            if p.get("image"):
                if not (STATIC / p["image"]).exists():
                    sys.exit(f"project {p['slug']}: image {p['image']} not found under static/")
                for key in ("image_alt", "image_credit"):
                    if not p.get(key):
                        sys.exit(f"project {p['slug']}: an image needs '{key}'")
            elif p.get("cover"):
                if not (p["cover"].get("title") and p["cover"].get("detail")):
                    sys.exit(f"project {p['slug']}: a cover needs 'title' and 'detail'")
            elif not p.get("place"):
                sys.exit(f"project {p['slug']}: needs an image, a cover or a place for its map")
        for slug in self.site["featured"]:
            if slug not in self.by_slug:
                sys.exit(f"featured project {slug} does not exist")
        keys = [t["key"] for t in self.site["contact"]["topics"]]
        if len(keys) != len(set(keys)) or not all(re.fullmatch(r"[a-z]+", k) for k in keys):
            sys.exit("contact topics: keys must be unique lower-case words (they are used in ?topic= links)")
        ids = {e["id"] for e in self.cv["positions"] + self.cv["education"]}
        for row in self.site["snapshot"]:
            if row["id"] not in ids:
                sys.exit(f"snapshot: no position or degree '{row['id']}' in cv.yml")

    def site_pubs(self) -> list[dict]:
        """Publication groups as the Publications page shows them (items marked `site: false` stay CV-only)."""
        out = []
        for g in self.pubs["groups"]:
            items = [i for i in g["items"] if i.get("site", True)]
            if g.get("site", True) and items:
                out.append({**g, "label": g.get("site_label", g["label"]), "items": items})
        return out

    def snapshot(self) -> dict[str, list[dict]]:
        """The short background list on the home page. Labels come from site.yml, dates from cv.yml."""
        pos = {e["id"]: e for e in self.cv["positions"]}
        edu = {e["id"]: e for e in self.cv["education"]}
        out = {"work": [], "education": []}
        for row in self.site["snapshot"]:
            src = pos.get(row["id"]) or edu[row["id"]]
            out["work" if row["id"] in pos else "education"].append(
                {"when": years(src["start"], src["end"]), "role": row["role"],
                 "org": row.get("org", src["org"])})
        return out

    # -- geometry helpers ---------------------------------------------------
    def xy(self, lat: float, lon: float) -> tuple[float, float]:
        x, y = albers(lat, lon)
        ox, oy = self.india["proj"]["origin_m"]
        return round((x - ox) / 1000, 1), round((oy - y) / 1000, 1)

    def thumb(self, p, lazy: bool = True) -> Markup:
        """A project's picture, 16:10: a map image from a public product, a journal-cover tile for
        a paper, or else a map of India with the project's states and place. Pictures on the first
        screen are loaded at once (lazy=False); those further down only when scrolled to."""
        if p.get("image"):
            return Markup(f'<span class="thumb"><img src="{ASSETS}/{p["image"]}" width="800" height="500" '
                          f'alt="{html.escape(p["image_alt"])}" loading="{"lazy" if lazy else "eager"}" decoding="async"></span>')
        if p.get("cover"):
            c = p["cover"]
            return Markup(f'<span class="thumb thumb--cover" aria-hidden="true"><span class="thumb__cover">'
                          f'<span class="thumb__journal">{html.escape(c["title"])}</span>'
                          f'<span class="thumb__detail">{html.escape(c["detail"])}</span></span></span>')
        place, states = p.get("place"), p.get("states") or []
        vx, vy, vw, vh = self.india["viewbox"]
        h = vh * 1.14
        w = h * 1.6
        x0, y0 = vx - (w - vw) / 2, vy - (h - vh) / 2
        if states:
            label = "Map of India highlighting " + ", ".join(states)
        elif place == "india":
            label = "Map of India"
        else:
            label = f"Map of India marking {place.get('label', '')}"
        parts = [f'<span class="thumb thumb--map"><svg viewBox="{x0:.0f} {y0:.0f} {w:.0f} {h:.0f}" role="img" '
                 f'aria-label="{html.escape(label)}"><use href="#india-lo" class="thumb__land"/>']
        if place == "india":
            parts.append('<use href="#india-lo" class="thumb__all"/>')
        for st in states:
            parts.append(f'<path class="thumb__state" d="{self.india["states_lo"][st]}"/>')
        if isinstance(place, dict):
            x, y = self.xy(place["lat"], place["lon"])
            if not states:
                parts.append(f'<circle class="thumb__halo" cx="{x}" cy="{y}" r="120"/>')
            parts.append(f'<circle class="thumb__dot" cx="{x}" cy="{y}" r="48"/>')
        parts.append("</svg></span>")
        return Markup("".join(parts))


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------
def asset_url(rel: str) -> str:
    p = STATIC / rel
    h = hashlib.md5(p.read_bytes()).hexdigest()[:8] if p.exists() else "missing"
    return f"{ASSETS}/{rel}?v={h}"


def build(drafts: bool = False) -> Site:
    S = Site(drafts)
    built = dt.date.today()
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    shutil.copytree(STATIC, OUT / ASSETS.strip("/"))
    shutil.copy2(STATIC / "img" / "favicon.ico", OUT / "favicon.ico")  # browsers and crawlers ask the root

    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(["html"]),
                      trim_blocks=True, lstrip_blocks=True)
    env.filters.update(md=md, md_inline=md_inline, month=month)
    nav = list(S.site["nav"])
    if S.notes:
        nav.insert(-1, {"label": "Notes", "href": "/notes/"})
    lat, lon = S.site["coords"]["lat"], S.site["coords"]["lon"]

    jsonld = {
        "@context": "https://schema.org", "@type": "Person", "name": S.site["name"],
        "url": S.site["url"], "image": S.site["url"] + "/assets/img/portrait-400.jpg", "jobTitle": "Doctoral researcher; geospatial data scientist",
        "affiliation": {"@type": "CollegeOrUniversity", "name": "Jawaharlal Nehru University"},
        "alumniOf": [{"@type": "CollegeOrUniversity", "name": "Nalanda University"},
                     {"@type": "CollegeOrUniversity", "name": "University of Delhi"}],
        "sameAs": [l["url"] for l in S.site["links"]],
        "knowsAbout": ["Remote sensing", "Google Earth Engine", "GIS", "Urban expansion",
                       "Urban greenspace", "Census of India", "Survey analytics", "Public policy"],
    }

    common = dict(
        site=S.site, cv=S.cv, pubs=S.pubs, research=S.research,
        projects=S.projects, by_slug=S.by_slug, notes=S.notes, nav=nav, india=S.india,
        threads=S.site["threads"], thumb=S.thumb, xy=S.xy, span=span, month=month, asset=asset_url,
        email_html=Markup(obfuscate(S.site["email"])),
        mailto=Markup(obfuscate("mailto:" + S.site["email"])),
        home_coords=coords_label(lat, lon), coords_label=coords_label,
        built=built, built_label=built.strftime("%d %B %Y").lstrip("0"),
        jsonld=Markup(json.dumps(jsonld, ensure_ascii=False)),
    )

    pages: list[str] = []

    def render(path: str, template: str, title: str, description: str | None = None, **ctx):
        t = env.get_template(template)
        page = t.render(**common, path=path, page_title=title,
                        description=description or S.site["description"].strip(), **ctx)
        dest = OUT / path.strip("/") / "index.html" if path.endswith("/") else OUT / path.strip("/")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(page, encoding="utf-8")
        if path.endswith("/"):
            pages.append(path)

    # hero cities with their place on the inset map
    hero_cities = []
    for key in S.site["hero"]["order"]:
        c = S.hero["cities"][key]
        x, y = S.xy(c["lat"], c["lon"])
        hero_cities.append({"key": key, "label": c["label"], "x": x, "y": y,
                            "src": f"{ASSETS}/maps/hero/{key}.png",
                            "still": f"{ASSETS}/maps/hero/{key}_2021.webp"})

    featured = [S.by_slug[s] for s in S.site["featured"]]
    render("/", "home.html", S.site["name"], featured=featured, hero_cities=hero_cities,
           snapshot=S.snapshot())
    render("/research/", "research.html", "Research",
           "Ashish Suman's PhD research: urban expansion and greenspace for every urban place in India, 2001–2021.")
    render("/projects/", "projects.html", "Projects",
           "Selected projects by Ashish Suman: national-scale satellite analysis, survey analytics and policy research.")
    for i, p in enumerate(S.projects):
        prev_p = S.projects[i - 1] if i > 0 else None
        next_p = S.projects[i + 1] if i + 1 < len(S.projects) else None
        render(f"/projects/{p['slug']}/", "project.html", p["title"], p["short"], p=p,
               prev_p=prev_p, next_p=next_p)
    render("/publications/", "publications.html", "Publications",
           "Publications by Ashish Suman: journal articles, book chapters and reports.", groups=S.site_pubs())
    render("/contact/", "contact.html", "Get in touch",
           "Contact Ashish Suman about research collaboration, positions, projects with organisations, or talks and training.")
    render("/cv/", "cv_index.html", "CV", "Academic CV and professional résumé of Ashish Suman.")
    render("/cv/academic/", "cv.html", "Academic CV", audience="academic")
    render("/cv/professional/", "cv.html", "Professional résumé", audience="professional")
    if S.notes:
        render("/notes/", "notes.html", "Notes", "Technical notes on mapping India from satellite and census data.")
        for n in S.notes:
            render(f"/notes/{n['slug']}/", "note.html", n["title"], n.get("summary"), n=n)
    render("/404.html", "404.html", "Page not found")

    # sitemap, robots, no-jekyll marker
    urls = "".join(f"<url><loc>{S.site['url']}{p}</loc><lastmod>{built.isoformat()}</lastmod></url>"
                   for p in pages)
    (OUT / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>',
        encoding="utf-8")
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {S.site['url']}/sitemap.xml\n", encoding="utf-8")
    (OUT / ".nojekyll").write_text("", encoding="utf-8")
    print(f"built {len(pages)} pages into {OUT}")
    return S


# ---------------------------------------------------------------------------
# Preview server and CV PDFs
# ---------------------------------------------------------------------------
class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve(port: int, quiet: bool = False):
    handler = functools.partial(_Quiet if quiet else http.server.SimpleHTTPRequestHandler, directory=str(OUT))
    socketserver.TCPServer.allow_reuse_address = True
    return socketserver.ThreadingTCPServer(("127.0.0.1", port), handler)


def find_browser() -> str | None:
    for c in [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
              r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
              r"C:\Program Files\Google\Chrome\Application\chrome.exe"]:
        if Path(c).exists():
            return c
    for name in ("google-chrome", "chromium", "chromium-browser", "msedge"):
        if shutil.which(name):
            return shutil.which(name)
    return None


# Everything the printed CVs are made from: content, their template and macros, the stylesheet, and
# this file (which shapes the content, e.g. typographic apostrophes).
CV_SOURCES = ["content/site.yml", "content/cv.yml", "content/publications.yml", "templates/cv.html",
              "templates/_pubs.html", "static/css/atlas.css", "build.py"]


def cv_source_hash() -> str:
    h = hashlib.sha256()
    for rel in CV_SOURCES:
        h.update((ROOT / rel).read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def make_pdfs() -> None:
    browser = find_browser()
    if not browser:
        sys.exit("No Edge or Chrome found: cannot print the CVs to PDF.")
    httpd = serve(8765, quiet=True)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    dest = STATIC / "cv"
    dest.mkdir(exist_ok=True)
    try:
        for audience, name in (("academic", "Ashish_Suman_CV_Academic.pdf"),
                               ("professional", "Ashish_Suman_Resume.pdf")):
            out = dest / name
            subprocess.run([browser, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                            "--run-all-compositor-stages-before-draw", "--virtual-time-budget=4000",
                            f"--print-to-pdf={out}", f"http://127.0.0.1:8765/cv/{audience}/"],
                           check=True, capture_output=True, timeout=120)
            print(f"printed {out.name} ({out.stat().st_size // 1024} KB)")
    finally:
        httpd.shutdown()
    (dest / "source.sha256").write_text(cv_source_hash() + "\n", encoding="utf-8")
    shutil.copytree(dest, OUT / "assets" / "cv", dirs_exist_ok=True)


# ---------------------------------------------------------------------------
# Quality gate
# ---------------------------------------------------------------------------
class _Scan(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.imgs_no_alt, self.h1, self.title, self.desc = [], 0, 0, False, False
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("a", "link") and a.get("href"):
            self.links.append(a["href"])
        if tag in ("img", "script", "source") and a.get("src"):
            self.links.append(a["src"])
        if tag == "img" and "alt" not in a:
            self.imgs_no_alt += 1
        if tag == "h1":
            self.h1 += 1
        if tag == "title":
            self.title = True
        if tag == "meta" and a.get("name") == "description" and a.get("content"):
            self.desc = True


FORBIDDEN = [
    (re.compile(r"9650140459|\+91[\s-]*96501"), "phone number"),
    (re.compile(r"\baccelerat|\bdecelerat|\bslowed\b", re.I), "trend wording the thesis rules forbid"),
    (re.compile(r"\bTODO\b|lorem ipsum", re.I), "placeholder text"),
    (re.compile(r"\bthe first (study|national|to)\b", re.I), "unhedged novelty claim"),
    # Pre-publication guard (supervisor review, 29 November 2026): the thesis's design recipe stays
    # off the site until its paper is published. Remove a term from this list only after acceptance.
    (re.compile(r"\binfill\b|edge expansion|edge-expansion|outlying growth|town fragments?|"
                r"fringe outside any town|core town|Version [MS]\b|LCRPGR|morphological agglomeration|"
                r"delineated from built form|drawn from (the )?built form", re.I),
     "unpublished thesis design term"),
]
CREDIT = "Boundaries derived from Survey of India 2011 village-level boundaries."
BUDGET_HOME_KB = 1500


def check() -> int:
    fails, notes = [], []
    pages = sorted(OUT.rglob("*.html"))
    topics = {t["key"] for t in load_yaml("site.yml")["contact"]["topics"]}
    for page in pages:
        rel = "/" + page.relative_to(OUT).as_posix()
        text = page.read_text(encoding="utf-8")
        sc = _Scan()
        sc.feed(text)
        if sc.h1 != 1:
            fails.append(f"{rel}: {sc.h1} <h1> elements (want 1)")
        if not sc.title or not sc.desc:
            fails.append(f"{rel}: missing <title> or meta description")
        if sc.imgs_no_alt:
            fails.append(f"{rel}: {sc.imgs_no_alt} image(s) without alt text")
        if 'href="#india-lo"' in text and CREDIT not in text:
            fails.append(f"{rel}: map without the boundary credit line")
        visible = re.sub(r"<script.*?</script>|<style.*?</style>", "", text, flags=re.S)
        for rx, what in FORBIDDEN:
            if rx.search(visible):
                fails.append(f"{rel}: {what}: '{rx.search(visible).group(0)}'")
        for link in sc.links:
            if link.startswith(("http://", "https://", "mailto:", "#", "data:")) or link.startswith("&#"):
                continue
            t = re.search(r"[?&]topic=([^&#]*)", link)
            if link.startswith("/contact/") and t and t.group(1) not in topics:
                fails.append(f"{rel}: contact link with unknown topic '{t.group(1)}'")
            target = link.split("#")[0].split("?")[0]
            if not target:
                continue
            path = OUT / target.lstrip("/")
            if target.endswith("/"):
                path = path / "index.html"
            if not path.exists():
                fails.append(f"{rel}: broken link {link}")

    # home page weight: HTML + CSS + JS + preloaded font + first map tile and its still
    home = (OUT / "index.html").read_text(encoding="utf-8")
    weight = (OUT / "index.html").stat().st_size
    for ref in set(re.findall(r'(?:href|src)="(/assets/[^"?]+\.(?:css|js|woff2|webp))', home)):
        weight += (OUT / ref.lstrip("/")).stat().st_size
    weight += (OUT / "assets/maps/hero/delhi.png").stat().st_size
    notes.append(f"home page first load (uncompressed, before gzip): {weight / 1024:.0f} KB")
    if weight / 1024 > BUDGET_HOME_KB:
        fails.append(f"home page weight {weight / 1024:.0f} KB exceeds {BUDGET_HOME_KB} KB")

    # CV PDFs present and made from the current sources
    stamp = STATIC / "cv" / "source.sha256"
    if not stamp.exists():
        fails.append("CV PDFs not generated: run `uv run build.py --pdf`")
    elif stamp.read_text().strip() != cv_source_hash():
        fails.append("CV PDFs are older than their sources: run `uv run build.py --pdf`")

    print(f"quality gate: {len(pages)} pages checked")
    for n in notes:
        print("  note:", n)
    for f in fails:
        print("  FAIL:", f)
    print("  PASSED" if not fails else f"  FAILED ({len(fails)})")
    return 1 if fails else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--serve", action="store_true")
    ap.add_argument("--pdf", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--drafts", action="store_true")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    build(drafts=a.drafts)
    if a.pdf:
        make_pdfs()
    rc = check() if a.check else 0
    if a.serve:
        httpd = serve(a.port)
        print(f"preview: http://localhost:{a.port}/  (Ctrl+C to stop)")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
    return rc


if __name__ == "__main__":
    sys.exit(main())

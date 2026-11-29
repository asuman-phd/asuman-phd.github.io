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
# Used to place pins and locator dots on the outlines made by tools/make_india.py.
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


def load_yaml(name: str):
    return yaml.safe_load((CONTENT / name).read_text(encoding="utf-8"))


def load_md_dir(folder: Path) -> list[dict]:
    items = []
    for p in sorted(folder.glob("*.md")):
        m = FRONT.match(p.read_text(encoding="utf-8"))
        if not m:
            sys.exit(f"{p}: missing front matter (--- ... ---)")
        meta = yaml.safe_load(m.group(1)) or {}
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
        self.work = load_yaml("work.yml")
        self.approach = load_yaml("approach.yml")
        self.india = json.loads((STATIC / "maps" / "india.json").read_text(encoding="utf-8"))
        self.hero = json.loads((STATIC / "maps" / "hero" / "hero.json").read_text(encoding="utf-8"))
        self.projects = sorted(load_md_dir(CONTENT / "projects"), key=lambda p: str(p["sort"]), reverse=True)
        notes = load_md_dir(CONTENT / "notes")
        self.notes = sorted([n for n in notes if drafts or n.get("status") == "published"],
                            key=lambda n: str(n["date"]), reverse=True)
        self.by_slug = {p["slug"]: p for p in self.projects}
        self.validate()

    def validate(self) -> None:
        skills, threads = self.site["skills"], self.site["threads"]
        for p in self.projects:
            for key in ("title", "short", "thread", "years", "skills", "role", "question", "output"):
                if not p.get(key):
                    sys.exit(f"project {p['slug']}: missing '{key}'")
            if p["thread"] not in threads:
                sys.exit(f"project {p['slug']}: unknown thread {p['thread']}")
            for s in p["skills"]:
                if s not in skills:
                    sys.exit(f"project {p['slug']}: unknown skill {s}")
            for st in p.get("states") or []:
                if st not in self.india["states"]:
                    sys.exit(f"project {p['slug']}: unknown state {st}")
        for slug in self.site["featured"]:
            if slug not in self.by_slug:
                sys.exit(f"featured project {slug} does not exist")
        for step in self.site["journey"]["steps"]:
            for st in step["states"]:
                if st != "*" and st not in self.india["states"]:
                    sys.exit(f"journey step {step['where']}: unknown state {st}")
        for group in self.pubs["groups"]:
            for item in group["items"]:
                if item.get("project") and item["project"] not in self.by_slug:
                    sys.exit(f"publication '{item['title'][:40]}': unknown project {item['project']}")
        for cap in self.work["capabilities"]:
            for slug in cap.get("evidence", []):
                if slug not in self.by_slug:
                    sys.exit(f"capability {cap['title']}: unknown project {slug}")

    # -- geometry helpers ---------------------------------------------------
    def xy(self, lat: float, lon: float) -> tuple[float, float]:
        x, y = albers(lat, lon)
        ox, oy = self.india["proj"]["origin_m"]
        return round((x - ox) / 1000, 1), round((oy - y) / 1000, 1)

    def locator(self, item, size: str = "sm") -> Markup:
        """Small India map with the item's place: a dot, highlighted states, or all of India."""
        place = item.get("place")
        if place is None:
            return Markup("")
        vb = " ".join(f"{v:g}" for v in self.india["viewbox"])
        parts = [f'<svg class="locator locator--{size}" viewBox="{vb}" role="img" '
                 f'aria-label="Locator map: {html.escape(self.place_label(place))}">'
                 f'<use href="#india-lo" class="locator__land"/>']
        if place == "india":
            parts.append('<use href="#india-lo" class="locator__all"/>')
        for st in item.get("states") or []:
            parts.append(f'<path class="locator__state" d="{self.india["states_lo"][st]}"/>')
        if isinstance(place, dict):
            x, y = self.xy(place["lat"], place["lon"])
            parts.append(f'<circle class="locator__halo" cx="{x}" cy="{y}" r="150"/>'
                         f'<circle class="locator__dot" cx="{x}" cy="{y}" r="70"/>')
        parts.append("</svg>")
        return Markup("".join(parts))

    @staticmethod
    def place_label(place) -> str:
        if place == "india":
            return "all of India"
        if isinstance(place, dict):
            return place.get("label", "")
        return ""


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
        nav.insert(-1, {"num": "", "label": "Notes", "href": "/notes/"})
    for i, item in enumerate(nav, 1):
        item["num"] = f"{i:02d}"
    lat, lon = S.site["coords"]["lat"], S.site["coords"]["lon"]
    skill_counts = {k: sum(k in p["skills"] for p in S.projects) for k in S.site["skills"]}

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
        site=S.site, cv=S.cv, pubs=S.pubs, research=S.research, work=S.work, approach=S.approach,
        projects=S.projects, by_slug=S.by_slug, notes=S.notes, nav=nav, india=S.india,
        skills=S.site["skills"], threads=S.site["threads"], skill_counts=skill_counts,
        locator=S.locator, xy=S.xy, span=span, month=month, asset=asset_url,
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

    pins = {k: {**v, "xy": S.xy(v["lat"], v["lon"])} for k, v in S.site["journey"]["pins"].items()}
    visited = sorted({s for step in S.site["journey"]["steps"] for s in step["states"] if s != "*"})

    featured = [S.by_slug[s] for s in S.site["featured"]]
    render("/", "home.html", S.site["name"], featured=featured, hero_cities=hero_cities,
           pins=pins, visited=visited)
    render("/research/", "research.html", "Research",
           "Ashish Suman's research: urban expansion and greenspace for every urban place in India, 2001–2021.")
    render("/work/", "work.html", "Work with me",
           "What Ashish Suman offers organisations: national-scale geospatial analysis, survey and programme analytics, policy research and training.")
    render("/projects/", "projects.html", "Projects", "Projects by Ashish Suman, each with its question, data, method, tools and role.")
    for i, p in enumerate(S.projects):
        prev_p = S.projects[i - 1] if i > 0 else None
        next_p = S.projects[i + 1] if i + 1 < len(S.projects) else None
        render(f"/projects/{p['slug']}/", "project.html", p["title"], p["short"], p=p,
               prev_p=prev_p, next_p=next_p)
    render("/publications/", "publications.html", "Publications",
           "Publications by Ashish Suman: journal articles, book chapters, reports and presentations.")
    render("/teaching/", "teaching.html", "Teaching", "Courses taught, dissertations supervised and training by Ashish Suman.")
    render("/approach/", "approach.html", "How I work",
           "How Ashish Suman builds auditable analyses: raw data never edited, gates, a claims register and full regeneration.")
    render("/cv/", "cv_index.html", "CV", "Academic CV and professional résumé of Ashish Suman.")
    render("/cv/academic/", "cv.html", "Academic CV", audience="academic")
    render("/cv/professional/", "cv.html", "Professional résumé", audience="professional")
    if S.notes:
        render("/notes/", "notes.html", "Field notes", "Methods notes on remote sensing, GIS and reproducible analysis for India.")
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


CV_SOURCES = ["content/site.yml", "content/cv.yml", "content/publications.yml",
              "templates/cv.html", "static/css/atlas.css"]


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
        if ("locator" in text or "journey" in text) and CREDIT not in text:
            fails.append(f"{rel}: map without the boundary credit line")
        visible = re.sub(r"<script.*?</script>|<style.*?</style>", "", text, flags=re.S)
        for rx, what in FORBIDDEN:
            if rx.search(visible):
                fails.append(f"{rel}: {what}: '{rx.search(visible).group(0)}'")
        for link in sc.links:
            if link.startswith(("http://", "https://", "mailto:", "#", "data:")) or link.startswith("&#"):
                continue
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

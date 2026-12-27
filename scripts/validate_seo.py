#!/usr/bin/env python3
"""SEO/AEO/GEO validator for the Di Dee Designers static site (stdlib only).

Usage: python scripts/validate_seo.py [repo_root]
Prints PASS/FAIL per check and exits 1 if any critical check fails.
"""
import json
import re
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
SITE = "https://dideedesigners.in"
PRICES = {"Pressed pleats": 300, "Semi fluffy": 350, "Hanger folding": 500}
DRAPING_MIN, DRAPING_MAX = 500, 1000
STALE_PREPLEAT_PRICES = ("₹250", "₹400", '"price": "250"', '"price": "400"', 'data-to="250"', 'data-to="400"')
# Claims the owner has not verified; must never appear in schema or visible text of indexable pages.
FORBIDDEN_TEXT = [r"\bAggregateRating\b", r"\bstar rating", r"★", r"\bcustomer reviews?\b", r"\bcertified\b", r"\baward[- ]winning\b",
                  r"\bopen (daily|24)", r"\bsince (19|20)\d\d\b", r"\bfounded in\b", r"\byears of experience\b",
                  r"\bwe sell sarees\b",
                  # unverified service promises / quality claims (owner review before re-adding)
                  r"\bdoorstep\b", r"\bexpress\b", r"\bbulk\b", r"\bsilk\b", r"\bbridal\b",
                  r"\bappointments?\b", r"\bpersonal care\b", r"\bgentle\b", r"\beven pleats\b"]
FORBIDDEN_SCHEMA_KEYS = {"aggregateRating", "review", "openingHours", "foundingDate", "speakable"}
FORBIDDEN_SCHEMA_TYPES = {"HowTo", "HowToStep", "AggregateRating", "Review", "SpeakableSpecification"}
VERIFIED_GEO = {"latitude": 11.1277041, "longitude": 77.3304087}
VERIFIED_ADDRESS = {
    "streetAddress": "39/41, Asher Mill Labour Colony, Gandhi Nagar Post, Padmavathi Puram",
    "addressLocality": "Tiruppur",
    "addressRegion": "Tamil Nadu",
    "postalCode": "641603",
    "addressCountry": "IN",
}
VERIFIED_ADDRESS_DISPLAY = "39/41, Asher Mill Labour Colony, Gandhi Nagar Post, Padmavathi Puram, Tiruppur, Tamil Nadu 641603"
VERIFIED_HOURS_DISPLAY = "9:00 AM – 9:00 PM, Monday–Sunday"
VERIFIED_AREAS = ["Tiruppur", "Avinashi", "Erode"]
VERIFIED_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

results = []  # (ok, critical, message)


def check(ok, msg, critical=True):
    results.append((bool(ok), critical, msg))


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ""; self.meta = {}; self.canonical = None; self.h1 = []; self.ld = []; self.links = []
        self.imgs = []; self.text = []; self.faq = []; self._cur = None; self._buf = []; self._skip = 0

    def handle_starttag(self, tag, a):
        a = dict(a)
        if tag == "meta":
            k = a.get("name") or a.get("property")
            if k:
                self.meta[k.lower()] = a.get("content", "")
        elif tag == "link" and a.get("rel") == "canonical":
            self.canonical = a.get("href")
        elif tag == "a" and a.get("href") is not None:
            self.links.append(a["href"])
        elif tag == "img" and a.get("src"):
            self.imgs.append(a["src"])
        elif tag == "script" and a.get("type") == "application/ld+json":
            self._cur = "ld"; self._buf = []; self._skip += 1
        elif tag in ("script", "style"):
            self._skip += 1
        elif tag in ("title", "h1", "summary"):
            self._cur = tag; self._buf = []
        elif tag == "details":
            self.faq.append([None, None])
        elif tag == "p" and self.faq and self.faq[-1][0] and self.faq[-1][1] is None:
            self._cur = "faq_p"; self._buf = []

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            if self._cur == "ld":
                self.ld.append("".join(self._buf)); self._cur = None
            self._skip -= 1
        elif tag in ("title", "h1", "summary") and self._cur == tag:
            t = " ".join("".join(self._buf).split())
            if tag == "title": self.title = t
            elif tag == "h1": self.h1.append(t)
            else: self.faq[-1][0] = t
            self._cur = None
        elif tag == "p" and self._cur == "faq_p":
            self.faq[-1][1] = " ".join("".join(self._buf).split()); self._cur = None

    def handle_data(self, d):
        if self._cur:
            self._buf.append(d)
        if not self._skip:
            self.text.append(d)


def route(path: Path):
    rel = path.relative_to(ROOT).as_posix()
    if rel == "index.html": return "/"
    if rel.endswith("/index.html"): return "/" + rel[:-10]
    if rel.endswith(".html"): return "/" + rel[:-5]
    return None


def resolve(href):
    """Map an internal href to an existing file, or None."""
    p = urlparse(href)
    if p.scheme in ("mailto", "tel", "javascript", "data") or (p.netloc and p.netloc != "dideedesigners.in"):
        return True
    path = p.path
    if not path:  # pure fragment
        return True
    t = (ROOT / path.lstrip("/")) if path.startswith("/") else (ROOT / path)
    return t.is_file() or (t.is_dir() and (t / "index.html").is_file()) or t.with_suffix(".html").is_file()


pages = {}
for f in sorted(ROOT.rglob("*.html")):
    if ".git" in f.parts or "scripts" in f.parts:
        continue
    p = Page(); p.feed(f.read_text(encoding="utf-8")); p.path = f; p.route = route(f)
    p.noindex = "noindex" in p.meta.get("robots", "").lower()
    pages[f] = p
indexable = {f: p for f, p in pages.items() if not p.noindex and f.name != "404.html"}

# --- titles / descriptions / h1 / canonical
for kind, get in (("title", lambda p: p.title), ("meta description", lambda p: p.meta.get("description", ""))):
    seen = {}
    for f, p in indexable.items():
        v = get(p)
        check(v, f"{kind} present: {p.route}")
        if v in seen: check(False, f"{kind} duplicated: {p.route} == {seen[v]}")
        seen[v] = p.route
    check(len(seen) == len(indexable), f"unique {kind}s across {len(indexable)} indexable pages")
for f, p in indexable.items():
    check(len(p.h1) == 1, f"exactly one H1 on {p.route} (found {len(p.h1)})")
    want = SITE + p.route
    check(p.canonical == want, f"canonical on {p.route} is {want} (found {p.canonical})")
    check(p.meta.get("og:url") == want, f"og:url matches canonical on {p.route}", False)
    for k in ("og:title", "og:description", "og:image", "twitter:title", "twitter:description", "twitter:image"):
        check(p.meta.get(k), f"{k} present on {p.route}", False)
    check(len(p.title) <= 70, f"title length <= 70 on {p.route} ({len(p.title)})", False)
    check(len(p.meta.get("description", "")) <= 170, f"description length <= 170 on {p.route}", False)
for f, p in pages.items():
    if p.noindex:
        check("noindex" in p.meta["robots"], f"{p.route} keeps noindex", False)

# --- JSON-LD
for f, p in indexable.items():
    r = p.route
    check(len(p.ld) == 1, f"one JSON-LD block on {r} (found {len(p.ld)})")
    if not p.ld: continue
    try:
        data = json.loads(p.ld[0])
    except ValueError as e:
        check(False, f"JSON-LD parses on {r}: {e}"); continue
    check(True, f"JSON-LD parses on {r}")
    nodes = data.get("@graph", [data])
    defined, refs, types = set(), [], set()

    def walk(o, top=False):
        if isinstance(o, dict):
            keys = set(o) - {"@context"}
            if "@id" in o and keys == {"@id"}:
                refs.append(o["@id"])
            elif "@id" in o:
                defined.add(o["@id"])
            t = o.get("@type")
            for x in ([t] if isinstance(t, str) else t or []): types.add(x)
            for k, v in o.items():
                if k in FORBIDDEN_SCHEMA_KEYS: check(False, f"forbidden schema key '{k}' on {r}")
                if k in VERIFIED_GEO:
                    check(v == VERIFIED_GEO[k], f"verified {k} on {r} (found {v})")
                walk(v)
        elif isinstance(o, list):
            for v in o: walk(v)
    walk(nodes)
    check(not [x for x in refs if x not in defined], f"all @id references resolve on {r}" +
          (f" (missing: {[x for x in refs if x not in defined]})" if [x for x in refs if x not in defined] else ""))
    check(not (types & FORBIDDEN_SCHEMA_TYPES), f"no forbidden schema types on {r}: {sorted(types & FORBIDDEN_SCHEMA_TYPES)}")
    check(SITE + "/#organization" in defined, f"LocalBusiness @id defined on {r}")
    lb = next((n for n in nodes if isinstance(n, dict) and n.get("@type") == "LocalBusiness"), None)
    check(lb is not None, f"LocalBusiness node present on {r}")
    if lb:
        addr = lb.get("address") or {}
        for key, want in VERIFIED_ADDRESS.items():
            check(addr.get(key) == want, f"verified PostalAddress.{key} on {r} (found {addr.get(key)})")
        hours = lb.get("openingHoursSpecification") or {}
        check(hours.get("@type") == "OpeningHoursSpecification", f"openingHoursSpecification present on {r}")
        check(hours.get("opens") == "09:00" and hours.get("closes") == "21:00", f"verified hours 09:00-21:00 on {r}")
        days = hours.get("dayOfWeek") or []
        check(days == VERIFIED_DAYS, f"verified Monday-Sunday hours on {r}")
        areas = [a.get("name") for a in (lb.get("areaServed") or []) if isinstance(a, dict)]
        check(areas == VERIFIED_AREAS, f"verified LocalBusiness areaServed on {r} (found {areas})")
    check({"LocalBusiness", "WebSite", "WebPage"} <= (types | ({"WebPage"} if "FAQPage" in types else set())), f"LocalBusiness/WebSite/WebPage present on {r}")
    check("Organization" not in types, f"main entity is LocalBusiness rather than Organization on {r}")
    if r != "/": check("BreadcrumbList" in types, f"BreadcrumbList on {r}")
    check(("FAQPage" in types) == (r == "/faq"), f"FAQPage only on /faq (page {r})")
    vis = " ".join(p.text)
    # offers must match visible prices
    for m in re.finditer(r'"name": "([^"]+?)(?:, per saree)?",\s*"price": "(\d+)"', json.dumps(data, indent=2, ensure_ascii=False)):
        name, price = m.group(1), int(m.group(2))
        check(PRICES.get(name) == price, f"offer '{name}' = ₹{price} matches verified price on {r}")
        check(f"₹{price}" in vis, f"₹{price} for '{name}' visible on {r}")
    if r in ("/", "/saree-draping/"):
        draping = next((n for n in nodes if isinstance(n, dict) and n.get("@id") == SITE + "/saree-draping/#service"), None)
        offers = (draping or {}).get("offers") or {}
        spec = offers.get("priceSpecification") or {}
        check(spec.get("minPrice") == DRAPING_MIN and spec.get("maxPrice") == DRAPING_MAX and spec.get("priceCurrency") == "INR",
              f"draping priceSpecification minPrice {DRAPING_MIN} maxPrice {DRAPING_MAX} INR on {r}")
        check(offers.get("priceCurrency") == "INR", f"draping Offer priceCurrency INR on {r}")
    if r == "/faq":  # FAQ schema must equal visible FAQ
        qa = [(n["name"], n["acceptedAnswer"]["text"]) for x in nodes if x.get("@type") == "FAQPage" for n in x["mainEntity"]]
        check(qa == [tuple(x) for x in p.faq], f"FAQ schema exactly matches {len(p.faq)} visible Q&As")
        faq_text = " ".join(a for _, a in qa)
        check("₹300" in faq_text and "₹350" in faq_text and "₹500" in faq_text, "FAQ schema has verified pre-pleating prices")
        check("₹500" in faq_text and "₹1,000" in faq_text, "FAQ schema has verified draping price range")
        check("Class fees are not listed" in faq_text, "FAQ schema keeps draping class fees as WhatsApp enquiry")
    schema_text = p.ld[0]
    for pat in FORBIDDEN_TEXT:
        check(not re.search(pat, schema_text, re.I), f"no forbidden claim /{pat}/ in schema on {r}")

# --- visible-text claims + price consistency
for f, p in indexable.items():
    vis = " ".join(p.text)
    for pat in FORBIDDEN_TEXT:
        check(not re.search(pat, vis, re.I), f"no forbidden claim /{pat}/ in visible text of {p.route}")
    if p.route == "/saree-draping-classes/":
        check("₹" not in vis, f"{p.route} lists no invented price")
    if p.route == "/saree-draping/":
        check("₹500" in vis and "₹1,000" in vis, "draping page shows ₹500 – ₹1,000")
        check("not listed on this website" not in vis.lower(), "draping page no longer says the draping price is unlisted")
    if p.route == "/saree-pre-pleating/":
        check(all(f"₹{v}" in vis for v in PRICES.values()), "pre-pleating page shows ₹300/₹350/₹500")
        check("₹250" not in vis and "₹400" not in vis, "pre-pleating page has no stale ₹250/₹400 prices")
    raw = p.path.read_text(encoding="utf-8")
    check(not any(s in raw for s in STALE_PREPLEAT_PRICES), f"no stale pre-pleating prices in {p.route}")
home = next((p for p in indexable.values() if p.route == "/"), None)
if home:
    hv = " ".join(home.text)
    check(all(f"₹{v}" in hv for v in PRICES.values()), "homepage shows ₹300/₹350/₹500")
    check("₹500" in hv and "₹1,000" in hv, "homepage shows draping ₹500 – ₹1,000")
    check("₹250" not in hv and "₹400" not in hv, "homepage has no stale ₹250/₹400 prices")
    check("pre-pleating" in home.h1[0].lower() and "draping" in home.h1[0].lower(), "homepage H1 names both services")

# --- pickup & delivery policy (owner-approved sentence; nothing broader or more specific may appear)
POLICY = ("For saree pre-pleating orders, pickup and delivery are free for orders of more than 5 sarees from one customer. "
          "For 5 sarees or fewer, pickup and delivery are chargeable and the charge depends on your location.")
FREE_RE = r"free[^.]{0,60}(pick-?up|deliver)|(pick-?up|deliver)[^.]{0,60}free"
_PD = r"(?:pick-?up|deliver\w*)"
_CUR = r"(?:₹|\brs\b\.?|\binr\b|\brupees?\b)"  # symbol or word, so "100 rupees" / "INR 100" are caught too
CHARGE_RE = (rf"{_CUR}\s?\d[\d,]*[^.]{{0,40}}{_PD}|{_PD}[^.]{{0,40}}{_CUR}\s?\d"
             rf"|\d[\d,]*\s?{_CUR}[^.]{{0,40}}{_PD}|{_PD}[^.]{{0,40}}\d[\d,]*\s?{_CUR}")
_SPEED = r"(?:same[- ]?day|next[- ]?day|overnight|instant(?:ly)?|immediate(?:ly)?|express|quick(?:ly)?|fast)"
TIME_RE = (rf"{_PD}[^.]{{0,60}}\b(?:within|in|under)\s+\d+\s*(?:hours?|days?|mins?|minutes?)"   # "delivery within 2 days"
           rf"|\d+[- ]?(?:hours?|days?|mins?|minutes?)\b[^.]{{0,20}}{_PD}"                       # "2-day delivery"
           rf"|\b{_SPEED}\b[^.]{{0,25}}{_PD}|{_PD}[^.]{{0,25}}\b{_SPEED}\b")                       # "same-day delivery"
GUARANTEE_RE = rf"guarantee\w*[^.]{{0,40}}{_PD}|{_PD}[^.]{{0,40}}guarantee\w*"
POLICY_RULES = (("free pickup/delivery claim outside the approved sentence", FREE_RE),
                ("fixed pickup/delivery charge", CHARGE_RE),
                ("pickup/delivery time promise", TIME_RE),
                ("pickup/delivery guarantee", GUARANTEE_RE))
POLICY_PAGES = ("/saree-pre-pleating/", "/faq")  # the only indexable pages where the policy sentence may appear


def _squash(t):
    return " ".join(t.split())


def _json_strings(o, out):
    if isinstance(o, str):
        out.append(o)
    elif isinstance(o, dict):
        for v in o.values():
            _json_strings(v, out)
    elif isinstance(o, list):
        for v in o:
            _json_strings(v, out)


def _jsonld_text(blocks):
    out = []
    for b in blocks:
        try:
            _json_strings(json.loads(b), out)
        except ValueError:
            pass  # invalid JSON-LD is reported by the JSON-LD checks above
    return _squash(" . ".join(out))  # ' . ' stops regexes matching across separate strings


def _policy_checks(label, text):
    rest = text.replace(POLICY, "")
    for what, rx in POLICY_RULES:
        check(not re.search(rx, rest, re.I), f"no {what} {label}")


for f, p in indexable.items():
    vis = _squash(" ".join(p.text))
    if p.route in POLICY_PAGES:
        check(POLICY in vis, f"approved pickup/delivery policy sentence is visible on {p.route}")
    else:  # pre-pleating-only policy must not leak onto the homepage or the draping page
        check(POLICY not in vis and POLICY not in _jsonld_text(p.ld),
              f"approved pickup/delivery policy sentence is not present on {p.route}")
    _policy_checks(f"on {p.route}", vis)
    _policy_checks(f"in JSON-LD on {p.route}", _jsonld_text(p.ld))
    if p.route == "/faq":
        check(any(POLICY == a for _, a in p.faq), "policy sentence is an exact visible FAQ answer")
        faq_ld = _jsonld_text(p.ld)
        check(POLICY in faq_ld, "approved pickup/delivery policy sentence is in the FAQPage JSON-LD")
for name in ("terms.html", "llms.txt"):
    t = (ROOT / name).read_text(encoding="utf-8")
    if name == "terms.html":
        t = " ".join(pages[ROOT / name].text)
    t = _squash(t)
    check(POLICY in t, f"approved pickup/delivery policy sentence is present in {name}")
    _policy_checks(f"in {name}", t)

# --- draping classes: genuine offering, but fees/duration/schedule/batch/qualifications are NOT verified
CLASS_PAGE = "/saree-draping-classes/"
_CW = r"(?:class(?:es)?|course|training|workshop)"
_UNIT = r"(?:minutes?|mins?|hours?|days?|weeks?|months?|sessions?|students?|seats?|participants?|people|persons?)"
CLASS_RULES = (
    ("class fee or price", rf"{_CW}[^.]{{0,60}}{_CUR}\s?\d|{_CUR}\s?\d[\d,]*[^.]{{0,60}}{_CW}|{_CW}\s+(?:fees?|cost|price)\b[^.]{{0,20}}\d"
                           rf"|\bfree\b[^.]{{0,30}}\b{_CW}|\b{_CW}[^.]{{0,30}}\bfree\b|\bdiscount\w*[^.]{{0,30}}\b{_CW}"),
    ("class duration, schedule or batch claim", rf"{_CW}[^.]{{0,60}}\b\d+\s*(?:-|to )?\s*{_UNIT}\b|\b\d+[- ]?{_UNIT}\b[^.]{{0,20}}{_CW}"
                                                 rf"|\bbatch(?:es)?\b|{_CW}[^.]{{0,60}}\b(?:weekends?|weekdays?|mornings?|evenings?|daily|weekly|monthly)\b"
                                                 rf"|\b(?:weekends?|weekdays?|mornings?|evenings?|daily|weekly|monthly)\b[^.]{{0,30}}{_CW}"),
    ("class certificate or qualification claim", r"\b(?:certificates?|certification|diploma|qualified|accredited|licensed|placement|job guarantee)\b"),
)


def _class_checks(label, text):
    for what, rx in CLASS_RULES:
        check(not re.search(rx, text, re.I), f"no {what} {label}")


for f, p in indexable.items():
    _class_checks(f"on {p.route}", _squash(" ".join(p.text)))
    _class_checks(f"in JSON-LD on {p.route}", _jsonld_text(p.ld))
_class_checks("in llms.txt", _squash((ROOT / "llms.txt").read_text(encoding="utf-8")))
_cp = next((p for p in indexable.values() if p.route == CLASS_PAGE), None)
check(_cp is not None, f"{CLASS_PAGE} exists and is indexable")
if _cp:
    _cv = _squash(" ".join(_cp.text)).lower()
    check("draping classes" in _cp.h1[0].lower(), "classes page H1 names saree draping classes")
    check("whatsapp" in _cv and "+91 90030 37820" in _cv, "classes page points to WhatsApp +91 90030 37820")
    check("confirmed" in _cv and "fees" in _cv, "classes page says fees/details are confirmed on WhatsApp")
    check('"offers"' not in _cp.ld[0] and '"price"' not in _cp.ld[0], "classes page schema has no offer or price")
for _p in indexable.values():  # internal linking between the services and the classes page
    if _p.route in ("/saree-draping/", "/faq", CLASS_PAGE, "/saree-pre-pleating/"):
        check(CLASS_PAGE in _p.links, f"{_p.route} links to {CLASS_PAGE}")
if _cp:
    check("/saree-draping/" in _cp.links, "classes page links back to /saree-draping/")

# --- links / images
for f, p in pages.items():
    bad = [h for h in p.links if not resolve(h)]
    check(not bad, f"internal links resolve in {p.route or f.name}" + (f" (broken: {bad})" if bad else ""))
    base = f.parent
    badi = []
    for s in p.imgs:
        if s.startswith("data:") or s.startswith("http"): continue
        t = ROOT / s.lstrip("/") if s.startswith("/") else base / s
        if not t.is_file(): badi.append(s)
    check(not badi, f"image paths resolve in {p.route or f.name}" + (f" (missing: {badi})" if badi else ""))
# --- sitemap
sm = ROOT / "sitemap.xml"
try:
    tree = ET.parse(sm); check(True, "sitemap.xml is well-formed XML")
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9", "i": "http://www.google.com/schemas/sitemap-image/1.1"}
    locs = [u.findtext("s:loc", namespaces=ns) for u in tree.getroot().findall("s:url", ns)]
    want = sorted(SITE + p.route for p in indexable.values())
    check(sorted(locs) == want, f"sitemap URLs == indexable canonicals (sitemap: {sorted(locs)})")
    check(len(set(locs)) == len(locs), "sitemap has no duplicate URLs")
    for u in tree.getroot().findall("s:url", ns):
        lm = u.findtext("s:lastmod", namespaces=ns)
        check(lm and re.fullmatch(r"\d{4}-\d{2}-\d{2}", lm), f"valid lastmod for {u.findtext('s:loc', namespaces=ns)}")
        for il in u.findall("i:image/i:loc", ns):
            check((ROOT / il.text.replace(SITE + "/", "")).is_file(), f"sitemap image exists: {il.text}")
except (ET.ParseError, OSError) as e:
    check(False, f"sitemap.xml valid: {e}")

# --- robots.txt
rb = (ROOT / "robots.txt").read_text(encoding="utf-8")
check(f"Sitemap: {SITE}/sitemap.xml" in rb, "robots.txt declares the sitemap")
check(not re.search(r"^\s*Disallow:\s*/\s*$", rb, re.M), "robots.txt does not block the whole site")

# --- analytics (owner-approved GA4)
GA_ID = "G-8MNK3JDWDN"
GA_SRC = f"https://www.googletagmanager.com/gtag/js?id={GA_ID}"
analytics_js = (ROOT / "analytics.js").read_text(encoding="utf-8") if (ROOT / "analytics.js").is_file() else ""
for f in sorted(ROOT.rglob("*.html")):
    if ".git" in f.parts or "scripts" in f.parts:
        continue
    html = f.read_text(encoding="utf-8")
    rel = f.relative_to(ROOT).as_posix()
    check(GA_ID in html or GA_ID in analytics_js, f"GA4 measurement ID {GA_ID} present on {rel}")
    check(f'<script async src="{GA_SRC}"></script>' not in html, f"GA4 gtag.js is not injected during initial HTML parse on {rel}")
    check('src="/analytics.js?v=20261227b"' in html, f"WhatsApp click tracking script present on {rel}")
    check('href="/site.css?v=20261227b"' in html, f"versioned stylesheet present on {rel}")
check((ROOT / "analytics.js").is_file(), "analytics.js exists")
check(GA_SRC in analytics_js, "analytics.js injects the approved gtag.js URL")
check("requestIdleCallback" in analytics_js and "load" in analytics_js, "analytics.js defers gtag.js until load/idle")
check('gtag("config"' in analytics_js or "gtag('config'" in analytics_js, f"analytics.js configures GA4 {GA_ID}")
check("whatsapp_click" in analytics_js, "analytics.js records whatsapp_click events")
privacy = (ROOT / "privacy.html").read_text(encoding="utf-8")
check("Google Analytics 4" in privacy and GA_ID in privacy, "privacy.html discloses Google Analytics 4 and the measurement ID")
check("no tracking code" not in privacy.lower() and "no analytics" not in privacy.lower(),
      "privacy.html does not claim the site has no tracking")
check("no contact forms" in privacy.lower() and "no accounts" in privacy.lower(),
      "privacy.html still states there are no forms or accounts")

# --- llms.txt
ll = (ROOT / "llms.txt").read_text(encoding="utf-8")
for u in ("/", "/saree-pre-pleating/", "/saree-draping/", CLASS_PAGE, "/faq"):
    check(SITE + u in ll, f"llms.txt links {SITE}{u}", False)
check(all(f"₹{v}" in ll for v in PRICES.values()), "llms.txt has the three verified pre-pleating prices")
check("₹500" in ll and "₹1,000" in ll, "llms.txt has the verified draping price range ₹500 – ₹1,000")
check("₹250" not in ll and "₹400" not in ll, "llms.txt has no stale ₹250/₹400 prices")
check("class" in ll.lower() and "WhatsApp" in ll, "llms.txt keeps draping class fees as a WhatsApp enquiry")
terms_html = (ROOT / "terms.html").read_text(encoding="utf-8")
check("₹300" in terms_html and "₹350" in terms_html and "₹500" in terms_html and "₹1,000" in terms_html,
      "terms.html lists the verified prices")
check("₹250" not in terms_html and "₹400" not in terms_html, "terms.html has no stale ₹250/₹400 prices")
check(VERIFIED_ADDRESS_DISPLAY in ll, "llms.txt has the verified street address")
check(VERIFIED_HOURS_DISPLAY in ll, "llms.txt has the verified opening hours")

# --- verified address and hours on every HTML page footer
for f in sorted(ROOT.rglob("*.html")):
    if ".git" in f.parts or "scripts" in f.parts:
        continue
    html = f.read_text(encoding="utf-8")
    rel = f.relative_to(ROOT).as_posix()
    check(VERIFIED_ADDRESS_DISPLAY in html, f"verified street address visible on {rel}")
    check(VERIFIED_HOURS_DISPLAY in html, f"verified hours visible on {rel}")
    check("Tiruppur, Avinashi and Erode" in html, f"confirmed service areas visible on {rel}")

fails = [r for r in results if not r[0]]
for ok, crit, msg in results:
    print(("PASS " if ok else ("FAIL " if crit else "WARN ")) + msg)
crit_fail = [r for r in fails if r[1]]
print(f"\n{len(results) - len(fails)} passed, {len(crit_fail)} critical failures, {len(fails) - len(crit_fail)} warnings")
sys.exit(1 if crit_fail else 0)

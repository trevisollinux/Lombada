"""
Book catalog extraction for Brazilian publisher websites.

Adapted from Lombada's scripts/scrape_editoras.py. No hard-coded HTML
selectors: it uses the data layer the sites already expose, in order of
robustness:
  1) Shopify  -> {base}/products.json
  2) VTEX     -> {base}/api/catalog_system/pub/products/search
  3) Sitemap + JSON-LD / Open Graph on book pages

Respects robots.txt, waits between requests and identifies itself in the
User-Agent. Collects factual metadata only (title, author, ISBN, publisher,
year) plus the cover URL (the image itself is not downloaded).

Standard library only.
"""
from __future__ import annotations

import json
import re
import time
import urllib.request
import urllib.robotparser
import xml.etree.ElementTree as ET
from typing import Callable

UA = "BrazilianBookCatalogBot/1.0 (+https://apify.com; book metadata catalog)"
TIMEOUT = 25


class Scraper:
    def __init__(self, interval: float = 1.0, log: Callable[[str], None] = print):
        self.interval = max(0.0, float(interval))
        self.log = log

    # ─── utils ────────────────────────────────────────────
    def fetch(self, url: str, accept: str | None = None):
        headers = {"User-Agent": UA}
        if accept:
            headers["Accept"] = accept
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, r.read()

    def sleep(self):
        if self.interval:
            time.sleep(self.interval)

    @staticmethod
    def robots_allows(base: str, path: str = "/") -> bool:
        try:
            rp = urllib.robotparser.RobotFileParser()
            rp.set_url(base + "/robots.txt")
            rp.read()
            return rp.can_fetch(UA, base + path)
        except Exception:
            return True

    # ─── extraction: JSON-LD / Open Graph ────────────────
    _LD_RE = re.compile(
        rb'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.I | re.S
    )

    def _ld_objs(self, html: bytes):
        objs = []
        for block in self._LD_RE.findall(html or b""):
            try:
                data = json.loads(block.decode("utf-8", "ignore").strip())
            except Exception:
                continue
            if isinstance(data, list):
                objs.extend(d for d in data if isinstance(d, dict))
            elif isinstance(data, dict):
                objs.append(data)
                if isinstance(data.get("@graph"), list):
                    objs.extend(d for d in data["@graph"] if isinstance(d, dict))
        return objs

    @staticmethod
    def _type(o) -> str:
        t = o.get("@type") or ""
        return " ".join(t) if isinstance(t, list) else str(t)

    @staticmethod
    def _ld_author(o) -> str:
        a = o.get("author") or o.get("brand")
        if isinstance(a, dict):
            return a.get("name", "")
        if isinstance(a, list) and a:
            return (a[0].get("name") if isinstance(a[0], dict) else str(a[0])) or ""
        return str(a or "")

    def extract_page(self, url: str):
        _, html = self.fetch(url, accept="text/html")
        for o in self._ld_objs(html):
            if re.search(r"\b(Book|Product)\b", self._type(o)):
                isbn = o.get("isbn") or o.get("gtin13") or o.get("gtin") or ""
                img = o.get("image")
                if isinstance(img, list):
                    img = img[0] if img else ""
                if isinstance(img, dict):
                    img = img.get("url", "")
                pub = o.get("publisher")
                pub = pub.get("name") if isinstance(pub, dict) else (pub or "")
                r = record(o.get("name"), self._ld_author(o), isbn, pub, o.get("datePublished"), img, url)
                if r["title"]:
                    return r

        def og(prop):
            m = re.search(
                rb'<meta[^>]+property=["\']og:' + prop.encode() + rb'["\'][^>]+content=["\'](.*?)["\']',
                html or b"",
                re.I,
            )
            return m.group(1).decode("utf-8", "ignore") if m else ""

        title = og("title")
        if title:
            return record(title, "", "", "", "", og("image"), url)
        return None

    # ─── platforms ───────────────────────────────────────
    def via_shopify(self, base: str, limit: int):
        out = []
        page = 1
        while len(out) < limit and page <= 200:
            _, body = self.fetch(f"{base}/products.json?limit=250&page={page}", accept="application/json")
            prods = json.loads(body).get("products", [])
            if not prods:
                break
            for p in prods:
                isbn = ""
                for v in p.get("variants") or [{}]:
                    isbn = norm_isbn(v.get("barcode"))
                    if isbn:
                        break
                imgs = p.get("images") or []
                cover = (imgs[0].get("src") if imgs else "") or ""
                out.append(
                    record(p.get("title"), p.get("vendor"), isbn, p.get("vendor"),
                           p.get("published_at"), cover, f"{base}/products/{p.get('handle', '')}")
                )
                if len(out) >= limit:
                    return out
            page += 1
            self.sleep()
        return out

    @staticmethod
    def _vtex_author(p) -> str:
        for k, v in p.items():
            if "autor" in k.lower() and isinstance(v, list) and v:
                return str(v[0])
        return p.get("brand") or ""

    def via_vtex(self, base: str, limit: int):
        out = []
        step = 50
        # VTEX public search caps _from at 2500
        for start in range(0, 2500, step):
            url = f"{base}/api/catalog_system/pub/products/search?_from={start}&_to={start + step - 1}"
            _, body = self.fetch(url, accept="application/json")
            prods = json.loads(body)
            if not isinstance(prods, list) or not prods:
                break
            for p in prods:
                isbn, cover = "", ""
                for it in p.get("items") or [{}]:
                    isbn = isbn or norm_isbn(it.get("ean"))
                    imgs = it.get("images") or []
                    cover = cover or (imgs[0].get("imageUrl") if imgs else "")
                link = p.get("link") or (base + ("/" + p["linkText"] if p.get("linkText") else ""))
                out.append(
                    record(p.get("productName"), self._vtex_author(p), isbn, p.get("brand"),
                           p.get("releaseDate"), cover, link)
                )
                if len(out) >= limit:
                    return out
            self.sleep()
        return out

    def _sitemap_urls(self, base: str, limit: int):
        targets = []
        queue = [f"{base}/sitemap.xml"]
        seen = set()
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        while queue and len(targets) < limit * 4:
            sm = queue.pop(0)
            if sm in seen:
                continue
            seen.add(sm)
            try:
                _, body = self.fetch(sm, accept="application/xml")
                root = ET.fromstring(body)
            except Exception:
                continue
            children = [e.text for e in root.findall(".//s:sitemap/s:loc", ns) if e.text]
            if children:
                queue.extend(children[:20])
                continue
            for u in (e.text for e in root.findall(".//s:url/s:loc", ns) if e.text):
                if re.search(r"/(livro|livros|produto|produtos|product|products|book|books|p)/", u):
                    targets.append(u)
            self.sleep()
        return targets[: limit * 2]

    def via_sitemap(self, base: str, limit: int):
        out = []
        for u in self._sitemap_urls(base, limit):
            try:
                r = self.extract_page(u)
            except Exception:
                r = None
            if r and r["title"]:
                out.append(r)
            self.sleep()
            if len(out) >= limit:
                break
        return out

    def collect(self, base: str, limit: int):
        """Returns (method, records). Tries each platform in order of robustness."""
        base = base.rstrip("/")
        if not self.robots_allows(base, "/"):
            return "robots_blocked", []
        for name, fn in (("shopify", self.via_shopify), ("vtex", self.via_vtex), ("sitemap", self.via_sitemap)):
            try:
                res = fn(base, limit)
            except Exception as e:  # noqa: BLE001
                self.log(f"  [{name}] {base}: {repr(e)[:120]}")
                continue
            valid = [r for r in res if r["title"]]
            if valid:
                return name, valid
        return "none", []


# ─── normalisation ───────────────────────────────────────
def norm_isbn(v) -> str:
    c = re.sub(r"[^0-9Xx]", "", str(v or "")).upper()
    if len(c) == 13 and c.isdigit():
        return c
    if len(c) == 10 and re.fullmatch(r"[0-9]{9}[0-9X]", c):
        return c
    return ""


def year_of(v):
    m = re.search(r"\b(\d{4})\b", str(v or ""))
    return int(m.group(1)) if m else None


def record(title, author, isbn, publisher, year, cover, url):
    return {
        "title": (title or "").strip(),
        "author": (author or "").strip(),
        "isbn": norm_isbn(isbn),
        "publisher": (publisher or "").strip(),
        "year": year_of(year),
        "language": "Portuguese",
        "coverUrl": (cover or "").strip(),
        "url": url,
    }

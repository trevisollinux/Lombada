from __future__ import annotations

import asyncio
import contextlib
import csv
import io
import sys
import unicodedata
from pathlib import Path
from urllib.parse import urlparse

from apify import Actor

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "lombada"))

import publisher_catalog_policies as policies  # noqa: E402
import sync_publishers as sp  # noqa: E402

PUBLISHERS_CSV = HERE / "publishers.csv"
GROUP_CATEGORY = {"universitaria": "academico_universitario"}


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return s.lower().replace("_", " ").strip()


def all_publishers() -> list[dict]:
    """Curated sources (with site-specific settings) + the enabled publisher catalog."""
    pubs: list[dict] = []
    seen: set[str] = set()
    for src in sp.SOURCES:
        pub = dict(src)
        pub["category"] = GROUP_CATEGORY.get(src.get("group") or "", "trade_interesse_geral")
        pubs.append(pub)
        seen.add(src["slug"].lower())
    with PUBLISHERS_CSV.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if row["slug"].lower() in seen:
                continue
            seen.add(row["slug"].lower())
            pubs.append(policies.apply_source_overrides({
                "slug": row["slug"],
                "name": row["name"],
                "base_url": row["base_url"].rstrip("/"),
                "platform": "auto",
                "group": "catalogo",
                "category": row["category"],
            }))
    return pubs


def select(pubs: list[dict], names: list[str], categories: list[str]) -> list[dict]:
    if categories:
        cats = set(categories)
        pubs = [p for p in pubs if p["category"] in cats]
    if names:
        wanted = [_fold(n) for n in names if n and n.strip()]
        pubs = [p for p in pubs if any(w in _fold(p["name"]) or w in _fold(p["slug"]) for w in wanted)]
    return pubs


def to_item(normalized: dict, pub: dict, platform: str) -> dict:
    return {
        "title": normalized.get("title") or "",
        "author": normalized.get("author") or "",
        "isbn": normalized.get("isbn") or "",
        "publisher": normalized.get("publisher") or pub["name"],
        "year": normalized.get("publication_year"),
        "language": "Portuguese",
        "coverUrl": normalized.get("thumbnail") or "",
        "url": normalized.get("permalink") or "",
        "sourcePublisher": pub["name"],
        "sourcePublisherSlug": pub["slug"],
        "category": pub["category"],
        "platform": platform,
    }


def collect(pub: dict, limit: int, sleep: float) -> tuple[str, list, str]:
    """Runs the Lombada collector for one publisher; returns (method, records, log)."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        records = sp.collect_publisher(pub, limit, sleep, set(), None)
    log = buf.getvalue()
    method = "none"
    for line in log.splitlines():
        if "método=" in line:
            method = line.split("método=")[1].split()[0]
    return method, records, log


async def main() -> None:
    async with Actor:
        inp = await Actor.get_input() or {}
        names = inp.get("publishers") or []
        categories = inp.get("categories") or []
        custom = [u.get("url") if isinstance(u, dict) else u for u in (inp.get("customSites") or [])]
        custom = [u.strip() for u in custom if u and u.strip()]
        limit = max(1, int(inp.get("maxBooksPerPublisher") or 100))
        sleep = float(inp.get("requestIntervalSecs") if inp.get("requestIntervalSecs") is not None else 1.0)
        dedupe = inp.get("dedupeByIsbn", True)
        debug = bool(inp.get("debugLog"))

        policies.install(sp)

        targets: list[dict] = []
        if not custom or names or categories:
            targets = select(all_publishers(), names, categories)
        for u in custom:
            host = urlparse(u if "://" in u else "https://" + u).netloc
            if not host:
                continue
            targets.append({"slug": host, "name": host, "base_url": f"https://{host}",
                            "platform": "auto", "category": "custom"})

        if not targets:
            Actor.log.warning("No publishers matched the input. Nothing to do.")
            return

        Actor.log.info(f"Scraping {len(targets)} publisher site(s), up to {limit} books each.")
        seen: set[str] = set()
        total = 0
        summary = []

        for i, pub in enumerate(targets, 1):
            Actor.log.info(f"[{i}/{len(targets)}] {pub['name']} ({pub['base_url']})")
            try:
                method, records, log = await asyncio.to_thread(collect, pub, limit, sleep)
            except Exception as e:  # noqa: BLE001
                Actor.log.warning(f"  failed: {e!r}")
                method, records, log = "error", [], ""
            if debug and log:
                Actor.log.info(log[-3000:])

            items = []
            for normalized, _raw in records[:limit]:
                item = to_item(normalized, pub, method)
                if not item["title"]:
                    continue
                key = item["isbn"] or (item["title"].lower() + "|" + pub["slug"])
                if dedupe and key in seen:
                    continue
                seen.add(key)
                items.append(item)

            if items:
                await Actor.push_data(items)
            total += len(items)
            summary.append({"publisher": pub["name"], "method": method, "books": len(items)})
            Actor.log.info(f"  method={method} books={len(items)}")

        await Actor.set_value("SUMMARY", {"totalBooks": total, "publishers": summary})
        Actor.log.info(f"Done. {total} books saved to the dataset.")

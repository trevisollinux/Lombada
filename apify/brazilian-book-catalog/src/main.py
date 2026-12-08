from __future__ import annotations

import asyncio
import csv
import unicodedata
from pathlib import Path
from urllib.parse import urlparse

from apify import Actor

from .scraper import Scraper

PUBLISHERS_CSV = Path(__file__).with_name("publishers.csv")


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return s.lower().replace("_", " ").strip()


def load_publishers() -> list[dict]:
    with PUBLISHERS_CSV.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def select_publishers(all_pubs: list[dict], names: list[str], categories: list[str]) -> list[dict]:
    pubs = all_pubs
    if categories:
        cats = set(categories)
        pubs = [p for p in pubs if p["category"] in cats]
    if names:
        wanted = [_fold(n) for n in names if n and n.strip()]
        pubs = [p for p in pubs if any(w in _fold(p["name"]) or w in _fold(p["slug"]) for w in wanted)]
    return pubs


async def main() -> None:
    async with Actor:
        inp = await Actor.get_input() or {}
        names = inp.get("publishers") or []
        categories = inp.get("categories") or []
        custom = [u.get("url") if isinstance(u, dict) else u for u in (inp.get("customSites") or [])]
        custom = [u.strip() for u in custom if u and u.strip()]
        limit = int(inp.get("maxBooksPerPublisher") or 100)
        interval = float(inp.get("requestIntervalSecs") if inp.get("requestIntervalSecs") is not None else 1.0)
        dedupe = inp.get("dedupeByIsbn", True)

        targets = []
        if not custom or names or categories:
            targets = select_publishers(load_publishers(), names, categories)
        for u in custom:
            host = urlparse(u if "://" in u else "https://" + u).netloc
            base = f"https://{host}" if host else u
            targets.append({"slug": host, "name": host, "category": "custom", "base_url": base})

        if not targets:
            Actor.log.warning("No publishers matched the input. Nothing to do.")
            return

        Actor.log.info(f"Scraping {len(targets)} publisher site(s), up to {limit} books each.")
        scraper = Scraper(interval=interval, log=Actor.log.debug)
        seen: set[str] = set()
        total = 0
        summary = []

        for i, pub in enumerate(targets, 1):
            Actor.log.info(f"[{i}/{len(targets)}] {pub['name']} ({pub['base_url']})")
            try:
                method, records = await asyncio.to_thread(scraper.collect, pub["base_url"], limit)
            except Exception as e:  # noqa: BLE001
                Actor.log.warning(f"  failed: {e!r}")
                method, records = "error", []

            items = []
            for r in records:
                key = r["isbn"] or (r["title"].lower() + "|" + pub["slug"])
                if dedupe and key in seen:
                    continue
                seen.add(key)
                r["publisher"] = r["publisher"] or pub["name"]
                r.update(
                    sourcePublisher=pub["name"],
                    sourcePublisherSlug=pub["slug"],
                    category=pub["category"],
                    platform=method,
                )
                items.append(r)

            if items:
                await Actor.push_data(items)
            total += len(items)
            summary.append({"publisher": pub["name"], "method": method, "books": len(items)})
            Actor.log.info(f"  method={method} books={len(items)}")

        await Actor.set_value("SUMMARY", {"totalBooks": total, "publishers": summary})
        Actor.log.info(f"Done. {total} books saved to the dataset.")

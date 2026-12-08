# Brazilian Book Catalog Scraper

Get clean, structured book metadata straight from the **official websites of 100+ Brazilian publishers**: title, author, ISBN, publisher, publication year, cover image URL and product page.

Use it to build or enrich a book database, monitor publishers' catalogs, feed a bookstore or reading app, or do market research on the Brazilian book market.

## What you get

| Field | Description |
|---|---|
| `title` | book title |
| `author` | author name, when the site provides it |
| `isbn` | ISBN-13 or ISBN-10, digits only |
| `publisher` | publisher name |
| `year` | publication year |
| `coverUrl` | link to the cover image |
| `url` | the book's page on the publisher's site |
| `sourcePublisher` / `sourcePublisherSlug` | which built-in publisher the record came from |
| `category` | publisher segment (trade, independent, comics, children, educational, academic, technical) |
| `platform` | how the data was obtained (`shopify`, `vtex` or `sitemap`) |

Export as JSON, CSV, Excel or via the Apify API.

## Built-in publishers

115 publishers across seven segments, including Companhia das Letras, Intrínseca, Todavia, Sextante, Editora 34, Autêntica, Ubu, Nova Fronteira, Planeta, LeYa, Rocco, Record, DarkSide, Boitempo, Carambaia, Antofágica, L&PM, Panini, Pipoca & Nanquim, JBC, NewPOP, Devir, Ática, Scipione, Moderna, FTD, Melhoramentos, Manole, Juspodivm, Saraiva, Edusp, Unesp, Editora Unicamp, Editora UFMG, Editora UnB, Editora Fiocruz and many independent presses.

Pick them by name (`publishers`), by segment (`categories`), or leave both empty to scrape them all.

You can also add **any other bookstore or publisher site** in `customSites`. It works best with Shopify and VTEX stores, or sites that publish a sitemap and JSON-LD product data.

## How it works

The scraper doesn't depend on fragile HTML selectors. For each site it tries the data layer the store already exposes, in order of reliability:

1. **Shopify** product feed
2. **VTEX** public catalog search
3. **Sitemap + JSON-LD / Open Graph** on each book page
4. **Site crawl** from the home page as a last resort, plus site-specific collectors for publishers that need them

It respects `robots.txt`, waits between requests (configurable) and only collects factual metadata. Cover images are linked, not downloaded.

## Input example

```json
{
  "publishers": ["Intrínseca", "Ubu"],
  "maxBooksPerPublisher": 200
}
```

```json
{
  "categories": ["quadrinhos_cultura_pop"],
  "maxBooksPerPublisher": 500
}
```

## Notes

- Publisher websites change. Some sites may return fewer fields (for example no ISBN) or temporarily no results. A per-publisher summary of each run is saved in the key-value store under `SUMMARY`.
- Runs take roughly 1–2 seconds per book per publisher, because the scraper waits between requests to be polite to the sites. Scraping every publisher with a high limit can take hours; raise the run timeout accordingly.
- ISBNs are normalised to ISBN-13/ISBN-10 digits. Duplicates within a run are removed by default.
- Missing a publisher you need? Open an issue on the Actor page and it can be added.

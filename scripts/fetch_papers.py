import json
import os
import time
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from scholarly import scholarly, ProxyGenerator


def setup_proxy():
    # Google Scholar blocks GitHub-hosted runner IPs, so route through a proxy.
    key = os.environ.get("SCRAPERAPI_KEY")
    pg = ProxyGenerator()
    ok = pg.ScraperAPI(key) if key else pg.FreeProxies()
    if ok:
        scholarly.use_proxy(pg, pg)  # also route citations? pages via ScraperAPI, not FreeProxies
    else:
        print("Warning: proxy setup failed, trying direct connection")


FALLBACK_AUTHORS = "Gorka Abad et al."


def arxiv_authors(title):
    """Author list from arXiv on an exact title match; None if not found."""
    q = urllib.parse.quote(f'ti:"{title.replace(":", " ")}"')
    try:
        xml = urllib.request.urlopen(f"http://export.arxiv.org/api/query?max_results=5&search_query={q}", timeout=30).read()
        entries = ET.fromstring(xml).findall("a:entry", ns := {"a": "http://www.w3.org/2005/Atom"})
    except (OSError, ET.ParseError):
        return None
    norm = lambda t: " ".join(t.lower().split())
    for entry in entries:
        if norm(entry.findtext("a:title", "", ns)) == norm(title):
            return " and ".join(n.text for n in entry.findall("a:author/a:name", ns))
    return None


def fetch_papers(author_id, known_authors):
    print(f"Fetching papers for author ID: {author_id}")
    search_query = scholarly.search_author_id(author_id)
    author = scholarly.fill(search_query)

    papers_data = []
    # Sort by year (descending) is automatic usually, but let's grab top 20 for now or all?
    # Managing all might be slow/blocked. Let's get top 50 recent/cited.
    # The 'publications' list in 'author' object is filled.

    print(f"Found {len(author['publications'])} publications.")

    for pub in author["publications"]:
        # Get basic info first
        bib = pub.get("bib", {})
        title = bib.get("title", "Unknown")
        year = bib.get("pub_year", "Unknown")
        citation_count = pub.get("num_citations", 0)
        authors = known_authors.get(title, FALLBACK_AUTHORS)

        try:
            # Fill the publication to get complete details including authors
            print(f"Fetching details for: {title}")
            pub = scholarly.fill(pub)
            bib = pub.get("bib", {})
            authors = bib.get("author", authors)
            time.sleep(1)  # Be polite to Google Scholar
        except Exception as e:
            print(f"Could not fill details for paper: {e}")

        if authors == FALLBACK_AUTHORS:
            authors = arxiv_authors(title) or authors

        # Create a simplified object
        paper = {
            "title": title,
            "year": year,
            "citation_count": citation_count,
            "link": f"https://scholar.google.com/citations?view_op=view_citation&hl=en&user={author_id}&citation_for_view={pub['author_pub_id']}",
            "authors": authors,
        }
        papers_data.append(paper)

    # Sort by year desc, then citations desc
    papers_data.sort(
        key=lambda x: (int(x["year"]) if str(x["year"]).isdigit() else 0, x["citation_count"]),
        reverse=True,
    )

    return papers_data


def main():
    AUTHOR_ID = "KasGG7wAAAAJ"
    OUTPUT_FILE = "src/data/papers.json"

    # Keep last known author lists when Scholar blocks the per-paper fill.
    try:
        with open(OUTPUT_FILE) as f:
            known_authors = {p["title"]: p["authors"] for p in json.load(f)}
    except (OSError, ValueError):
        known_authors = {}

    setup_proxy()
    try:
        papers = fetch_papers(AUTHOR_ID, known_authors)

        os.makedirs(os.path.dirname(OUTPUT_FILE), exist_ok=True)

        with open(OUTPUT_FILE, "w") as f:
            json.dump(papers, f, indent=2)

        print(f"Successfully saved {len(papers)} papers to {OUTPUT_FILE}")

    except Exception as e:
        print(f"Error fetching papers: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
# Fibreculture Journal archive - created by Mathew Wall-Smith. Apache-2.0; see NOTICE.
"""Fetch the journal's reach beyond itself from OpenAlex into `data/reach.json`.

Governed by docs/architecture.md ("Discover").

Google Scholar has no API and forbids scraping. OpenAlex is the open index
built from the same kinds of sources (Crossref, publishers, repositories),
free to query. Its counts run BELOW Scholar's, and the page says "OpenAlex".

Like recover.py, this reaches the network, so it is never part of a build: run
it deliberately, commit what it writes, and the build stays offline. It sends
only the journal's ISSN and the papers' DOIs, all public.

Matching, strict on purpose (a wrong match is worse than none):
  1. the paper's DOI, if it has one;
  2. else the one work in the FCJ's own OpenAlex source whose folded title
     equals the paper's (an "FCJ-123 " prefix ignored); two such works: none.

Writes, per matched paper: openalex id, cited_by_count, counts_by_year; and for
the journal: the fields of the works that cite it (OpenAlex topics).

    python3 build/reach.py
"""
from __future__ import annotations

import json
import os
import re
import time
import unicodedata
import urllib.parse
import urllib.request

import extract

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAPERS = os.path.join(ROOT, "content", "papers")
OUT = os.path.join(ROOT, "data", "reach.json")
API = "https://api.openalex.org"
ISSN = "1449-1443"
AGENT = "fcjarchive-reach/1.0 (static journal archive)"
FIELDS = "id,doi,title,cited_by_count,counts_by_year"


def get(path: str, **params) -> dict:
    url = f"{API}{path}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=60) as fh:
        data = json.load(fh)
    time.sleep(0.15)                                   # well inside OpenAlex's polite rate
    return data


def fold(title: str) -> str:
    t = re.sub(r"^\s*FCJ[- ]?\w+\s+", "", title or "")
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def source_works() -> list[dict]:
    out, cursor = [], "*"
    while cursor:
        page = get("/works", filter=f"primary_location.source.issn:{ISSN}", cursor=cursor,
                   select=FIELDS, **{"per-page": 200})
        out += page["results"]
        cursor = page["meta"].get("next_cursor")
    return out


def surname(name: str) -> str:
    return fold(name).split()[-1] if fold(name) else ""


def author_ids(found: dict, papers: dict) -> dict[str, str]:
    """Our author name -> OpenAlex author id, EXACTLY: only from the OpenAlex
    record of a paper we matched, and only where the surname agrees within
    that one paper. Never by searching names: that is how two people called
    Jon Marshall become one."""
    out: dict[str, str] = {}
    ids = {v["openalex"].rsplit("/", 1)[-1]: slug for slug, v in found.items()}
    keys = list(ids)
    for i in range(0, len(keys), 50):
        page = get("/works", filter="ids.openalex:" + "|".join(keys[i:i + 50]), select="id,authorships",
                   **{"per-page": 50})
        for w in page["results"]:
            slug = ids.get(w["id"].rsplit("/", 1)[-1])
            ours = extract_authors(papers.get(slug, {}))
            for a in w.get("authorships", []):
                if not a.get("author", {}).get("id"):      # anonymous authorship: nothing to follow
                    continue
                theirs = surname(a["author"].get("display_name", ""))
                hits = [n for n in ours if surname(n) == theirs]
                if theirs and len(hits) == 1:
                    out.setdefault(hits[0], a["author"]["id"])
    return out


def extract_authors(meta: dict) -> list[str]:
    a = meta.get("authors") or []
    return a if isinstance(a, list) else [a]


def after(author_id: str) -> dict:
    """What an author did, from OpenAlex: places, ideas, works."""
    key = author_id.rsplit("/", 1)[-1]
    a = get(f"/authors/{key}", select="id,display_name,ids,works_count,cited_by_count,affiliations,topics")
    places = [{"name": x["institution"]["display_name"], "from": min(x["years"]), "to": max(x["years"])}
              for x in a.get("affiliations", []) if x.get("years")]
    places.sort(key=lambda p: (p["from"], p["to"]))
    pick = "id,doi,title,publication_year,type,cited_by_count,primary_location"
    cited = get("/works", filter=f"author.id:{key}", sort="cited_by_count:desc", select=pick, **{"per-page": 5})
    recent = get("/works", filter=f"author.id:{key}", sort="publication_date:desc", select=pick, **{"per-page": 4})

    def work(w):
        loc = (w.get("primary_location") or {})
        return {"title": w.get("title") or "", "year": w.get("publication_year"), "type": w.get("type") or "",
                "url": w.get("doi") or loc.get("landing_page_url") or w["id"],
                "venue": ((loc.get("source") or {}).get("display_name") or ""), "cited_by": w.get("cited_by_count", 0)}
    seen, works = set(), []
    for w in cited["results"] + recent["results"]:
        if w["id"] not in seen:
            seen.add(w["id"])
            works.append(work(w))
    return {"openalex": a["id"], "orcid": (a.get("ids") or {}).get("orcid"),
            "works_count": a.get("works_count", 0), "cited_by": a.get("cited_by_count", 0),
            "places": places[:8], "ideas": [t["display_name"] for t in a.get("topics", [])[:6]],
            "works": works}


def main() -> None:
    papers = {}
    for name in sorted(os.listdir(PAPERS)):
        if name.endswith(".md"):
            with open(os.path.join(PAPERS, name), encoding="utf-8") as fh:
                papers[name[:-3]] = extract.parse_front_matter(fh.read())[0]
    by_title: dict[str, list[dict]] = {}
    for w in source_works():
        by_title.setdefault(fold(w["title"]), []).append(w)
    found = {}
    for slug, meta in papers.items():
        w = None
        if meta.get("doi"):
            try:
                w = get(f"/works/doi:{meta['doi']}", select=FIELDS)
            except Exception:
                w = None
        if w is None:
            same = by_title.get(fold(str(meta.get("title", ""))), [])
            w = same[0] if len(same) == 1 else None
        if w:
            found[slug] = {"openalex": w["id"], "cited_by": w.get("cited_by_count", 0),
                           "by_year": {str(c["year"]): c["cited_by_count"] for c in w.get("counts_by_year", [])}}
    ids = [v["openalex"].rsplit("/", 1)[-1] for v in found.values()]
    fields: dict[str, int] = {}
    for i in range(0, len(ids), 50):                      # OR-filter: 50 ids a call
        g = get("/works", filter="cites:" + "|".join(ids[i:i + 50]), group_by="primary_topic.field.id")
        for row in g.get("group_by", []):
            name = row.get("key_display_name") or "unknown"
            fields[name] = fields.get(name, 0) + row["count"]
    people = {}
    for name, aid in sorted(author_ids(found, papers).items()):
        try:
            people[name] = after(aid)
        except Exception as e:                      # one failure must not lose the rest
            print(f"  {name}: {e}")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump({"source": "OpenAlex", "fetched": time.strftime("%Y-%m-%d"), "papers": found, "authors": people,
                   "citing_fields": dict(sorted(fields.items(), key=lambda kv: -kv[1]))},
                  fh, ensure_ascii=False, indent=1)
    print(f"{OUT}: {len(found)} of {len(papers)} papers matched; "
          f"{sum(v['cited_by'] for v in found.values())} citations; {len(fields)} citing fields; "
          f"{len(people)} authors followed")


if __name__ == "__main__":
    main()

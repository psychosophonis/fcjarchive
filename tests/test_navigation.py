# Fibreculture Journal archive - created by Mathew Wall-Smith. Apache-2.0; see NOTICE.
"""Navigation apparatus and discovery metadata (docs/architecture.md: Invariant 8
"Voice and apparatus", "Navigation apparatus", "Discovery metadata", "Search").

Unit tests of the pieces, then checks over the built site/ (skipped if absent).
"""
import glob
import json
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "build"))
import generate as G  # noqa: E402

SITE = os.path.join(ROOT, "site")


def doc(fcj_id, title, body, authors=("A. Writer",)):
    return G.Doc({"fcj_id": fcj_id, "title": title, "authors": list(authors)}, body, "")


class Pieces(unittest.TestCase):
    def test_aliases_join_one_author_and_leave_others_apart(self):
        self.assertEqual(G.author_slug("Rowen Wilken"), G.author_slug("Rowan Wilken"))
        self.assertEqual(G.author_slug("Jon Marshall"), "jonathan-marshall")
        # a misspelling folds into the form the author's own papers use, never the reverse
        self.assertEqual(G.author_name("Svetlana Matviyenko"), "Svitlana Matviyenko")
        self.assertEqual(G.author_name("Rowen Wilken"), "Rowan Wilken")
        self.assertNotEqual(G.author_slug("Glen Fuller"), G.author_slug("Gillian Fuller"))
        self.assertTrue(all(reason for _, reason in G.AUTHOR_ALIASES.values()))   # every alias says why

    def test_cited_by_number_and_full_title_never_self_never_short_title(self):
        papers = {
            "fcj-001": doc("FCJ-001", "Creative Labour and the Role of Intellectual Property", "Remix is good."),
            "fcj-002": doc("FCJ-002", "Remix", "As FCJ-001 argues; see also FCJ 002."),
            "fcj-003": doc("FCJ-003", "Third", "Following 'Creative Labour and the Role of Intellectual Property'."),
        }
        got = G.cited_by(papers)
        self.assertEqual(got["fcj-001"], ["fcj-002", "fcj-003"])   # by number, by title
        self.assertNotIn("fcj-002", got)   # its own number, and a 5-letter title in fcj-001's text

    def test_after_the_journal_needs_a_record_and_names_its_source(self):
        self.assertEqual(G.after_journal(None), "")
        rec = {"openalex": "https://openalex.org/A1", "orcid": "https://orcid.org/0000", "works_count": 3,
               "cited_by": 10, "places": [{"name": "Aarhus University", "from": 2019, "to": 2026}],
               "ideas": ["Media archaeology"], "works": [{"title": "A Geology of Media", "year": 2015,
               "type": "book", "venue": "Minnesota", "url": "https://doi.org/x"}]}
        html = G.after_journal(rec)
        for needle in ("After the journal", "OpenAlex", "ORCID", "A Geology of Media", "2019–2026"):
            self.assertIn(needle, html)

    def test_missing_related_file_means_no_related_papers(self):
        self.assertEqual(G.load_related("/nonexistent/related.tsv"), {})

    def test_opening_paragraph_skips_headings_and_strips_markup(self):
        body = "## Intro\n\n![fig](x.png)\n\nThe *network* is [here](http://x) and this sentence is long enough to count.\n"
        self.assertEqual(G.opening_paragraph(body),
                         "The network is here and this sentence is long enough to count.")

    def test_discovery_metadata_is_valid_json_ld_and_open_graph(self):
        meta = {"title": "A </script> title", "authors": ["Jon Marshall"], "issue": "3",
                "published": "2004-07-01", "doi": "10.1/x"}
        head = G.discovery_meta(meta, url_path="/papers/x/", description="About it")
        data = json.loads(re.search(r'ld\+json">(.*?)</script>', head, re.S).group(1))
        self.assertEqual(data["@type"], "ScholarlyArticle")
        self.assertEqual(data["isPartOf"]["isPartOf"]["issn"], "1449-1443")
        self.assertTrue(data["author"][0]["url"].endswith("/authors/jonathan-marshall/"))
        self.assertIn('property="og:title"', head)
        self.assertEqual(head.count("</script>"), 1)          # the title could not close it early


@unittest.skipUnless(os.path.isdir(os.path.join(SITE, "papers")), "site/ not built")
class BuiltSite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.papers = {}
        for p in glob.glob(os.path.join(SITE, "papers", "*", "index.html")):
            with open(p, encoding="utf-8") as fh:
                cls.papers[p] = fh.read()
        cls.issues = {}
        for p in glob.glob(os.path.join(SITE, "issues", "*", "index.html")):
            with open(p, encoding="utf-8") as fh:
                cls.issues[p] = fh.read()

    def test_every_byline_name_links_to_an_existing_author_page(self):
        missing = []
        for p, t in self.papers.items():
            byline = re.search(r'<p class="byline"[^>]*>(.*?)</p>', t, re.S).group(1)
            for href in re.findall(r'href="(/authors/[^"]+)"', byline):
                if not os.path.isfile(os.path.join(SITE, href.strip("/"), "index.html")):
                    missing.append(href)
            self.assertNotRegex(re.sub(r"<a [^>]*>[^<]*</a>|<br>.*|<[^>]+>", "", byline).replace(",", "").replace(" and ", ""), r"\w",
                                f"unlinked name in {p}")
        self.assertEqual(missing, [])

    def test_every_paper_has_json_ld_open_graph_and_a_description(self):
        bad = []
        for p, t in self.papers.items():
            m = re.search(r'<script type="application/ld\+json">(.*?)</script>', t, re.S)
            data = json.loads(m.group(1)) if m else {}
            if not (data.get("headline") and data.get("author") and 'property="og:title"' in t
                    and '<meta name="description"' in t):
                bad.append(os.path.basename(os.path.dirname(p)))
        self.assertEqual(bad, [])

    def test_voice_vs_apparatus_nothing_outside_the_article_but_labelled_navigation(self):
        for p, t in self.papers.items():
            main = re.search(r'<main[^>]*>(.*)</main>', t, re.S).group(1)
            rest = re.sub(r"<article>.*?</article>", "", main, flags=re.S)
            rest = re.sub(r'<nav class="apparatus".*?</nav>', "", rest, flags=re.S)
            self.assertEqual(rest.strip(), "", p)
            for nav in re.findall(r'<nav class="apparatus".*?</nav>', t, re.S):
                inner = re.sub(r"<h2[^>]*>.*?</h2>", "", nav, flags=re.S)
                self.assertRegex(inner, r'^<nav[^>]*><ul>(<li>.*?</li>)+</ul></nav>$')

    def test_cited_by_measured_count(self):
        links = sum(len(re.findall(r"<li>", n)) for t in self.papers.values()
                    for n in re.findall(r'<nav class="apparatus" aria-label="Cited by.*?</nav>', t, re.S))
        self.assertGreaterEqual(links, 45)       # measured 53 by a looser rule, 2026-11-30

    def test_the_lists_are_linked_from_the_frame_never_from_a_paper_or_issue(self):
        named = [p for p, t in {**self.papers, **self.issues}.items()
                 if re.search(r"/history/lists|Fibreculture lists|List archive",
                              re.search(r"<main[^>]*>(.*)</main>", t, re.S).group(1))]
        self.assertEqual(named, [])
        t = next(iter(self.papers.values()))
        header = re.search(r'<header class="site".*?</header>', t, re.S).group(0)
        self.assertIn('href="/history/lists/">List archive</a>', header)
        for label in ("Discover", "Authors", "Search"):
            self.assertIn(f">{label}</a>", re.search(r'<nav class="pages".*?</nav>', header, re.S).group(0))

    def test_related_papers_come_only_from_the_data_file(self):
        related = G.load_related()
        if not related:
            self.skipTest("data/related-papers.tsv not built (build/related.py)")
        blocks = sum(1 for t in self.papers.values() if 'aria-label="Related in The Fibreculture Journal"' in t)
        self.assertEqual(blocks, len([a for a in related if os.path.isdir(os.path.join(SITE, "papers", a))]))

    def test_issue_editors_are_authors_and_their_credits_link(self):
        for p, t in self.issues.items():
            m = re.search(r'<p class="editors">(.*?)</p>', t, re.S)
            if not m:
                continue
            names = re.findall(r'<a class="who" href="(/authors/[^"]+)">', m.group(1))
            self.assertTrue(names, p)
            for href in names:
                self.assertTrue(os.path.isfile(os.path.join(SITE, href.strip("/"), "index.html")), href)
        with open(os.path.join(SITE, "authors", "andrew-murphie", "index.html"), encoding="utf-8") as fh:
            self.assertIn("Issues edited", fh.read())

    def test_discover_page_has_its_four_parts(self):
        with open(os.path.join(SITE, "discover", "index.html"), encoding="utf-8") as fh:
            t = fh.read()
        for anchor in ("reach", "library", "words"):
            self.assertIn(f'id="{anchor}"', t)
        self.assertIn("OpenAlex", t)                              # the source is named
        self.assertGreaterEqual(t.count("<details>"), 30)          # the library's names
        self.assertNotIn("Ubiquity Editorial", re.search(r'<table class="words">.*?</table>', t, re.S).group(0))
        self.assertTrue(os.path.isfile(os.path.join(SITE, "discover", "images", "index.html")))

    def test_words_ignore_urls_and_undated_papers(self):
        papers = {"a": G.Doc({"published": "2004-01-01"}, "See [here](https://youtube.com/x).", ""),
                  "b": G.Doc({}, "YouTube everywhere", ""),
                  "c": G.Doc({"published": "2006-05-01"}, "On YouTube.\n\n## References\n\nYouTube, Inc.", "")}
        t = G.term_use(papers, [["YouTube"]])[0]
        self.assertEqual((t["first"], t["papers"]), ("c", 1))

    def test_library_reads_surname_given_at_the_start_of_an_entry(self):
        doc = G.Doc({}, "Text.\n\n## References\n\n- Deleuze, Gilles. *Foucault*.\n- de Certeau, Michel. Practice.\n"
                        "- AAP. 'Download overload'.\n", "")
        lib = G.library({"x": doc})
        self.assertEqual(sorted(lib), ["Deleuze, G", "de Certeau, M"])

    def test_search_page_works_without_javascript_and_offers_lists_unticked(self):
        with open(os.path.join(SITE, "search", "index.html"), encoding="utf-8") as fh:
            t = fh.read()
        self.assertIn("<noscript>", t)
        self.assertRegex(t, r'<p id="lists-option" hidden>')
        self.assertNotIn("checked", re.search(r'<input type="checkbox"[^>]*>', t).group(0))
        # Pagefind derives result URLs from the index folder unless told: /search/papers/... would 404.
        self.assertIn('baseUrl: "/"', t)

    def test_search_groups_papers_before_issues_and_weights_titles_and_bylines(self):
        paper = next(iter(self.papers.values()))
        self.assertIn('<span data-pagefind-filter="type" hidden>Paper</span>', paper)
        self.assertRegex(paper, r'<h1 data-pagefind-weight="10">')
        self.assertRegex(paper, r'<p class="byline" data-pagefind-weight="10"')
        self.assertIn('<span data-pagefind-filter="type" hidden>Issue</span>', next(iter(self.issues.values())))
        with open(os.path.join(SITE, "search", "index.html"), encoding="utf-8") as fh:
            t = fh.read()
        order = [t.index(label) for label in ('"Papers"', '"Issues and editorials"', '"From the Fibreculture lists"')]
        self.assertEqual(order, sorted(order))

    def test_search_index_holds_every_paper_and_issue(self):
        entry = os.path.join(SITE, "search", "pagefind", "pagefind-entry.json")
        if not os.path.isfile(entry):
            self.skipTest("search index not built (build/search.py)")
        with open(entry, encoding="utf-8") as fh:
            pages = sum(v["page_count"] for v in json.load(fh)["languages"].values())
        self.assertEqual(pages, len(glob.glob(os.path.join(SITE, "papers", "*", "index.html")))
                         + len(glob.glob(os.path.join(SITE, "issues", "*", "index.html"))))

    def test_header_and_footer_are_left_out_of_the_search_index(self):
        t = next(iter(self.papers.values()))
        self.assertIn('<header class="site" data-pagefind-ignore="all">', t)
        self.assertIn('<footer class="site" data-pagefind-ignore="all">', t)

    def test_map_links_join_real_papers(self):
        with open(os.path.join(SITE, "discover", "map", "data.json"), encoding="utf-8") as fh:
            m = json.load(fh)
        n = len(m["papers"])
        self.assertTrue(all(0 <= a < n and 0 <= b < n and a != b and k in "cr" for a, b, k, _ in m["links"]))
        # every connection says why it exists: a citing sentence, or the shared words
        self.assertTrue(all(why for _, _, _, why in m["links"]))
        prose = sum(1 for _, _, k, why in m["links"] if k == "c" and not why.startswith("In the references"))
        self.assertGreaterEqual(prose, 45)                     # measured 50 of 58, 2026-11-30
        self.assertTrue(all(os.path.isfile(os.path.join(SITE, p["url"].strip("/"), "index.html")) for p in m["papers"]))

    def test_remix_sentences_are_verbatim_and_attributed(self):
        with open(os.path.join(SITE, "discover", "remix", "data.json"), encoding="utf-8") as fh:
            r = json.load(fh)
        import random
        papers = G.load("papers")
        for q in random.Random(1).sample(r["quotes"], 40):
            slug = q["url"].strip("/").split("/")[-1]
            text = " ".join(re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", papers[slug].body).split())
            words = q["q"].split()
            self.assertIn(" ".join(words[2:8]), text, q["q"][:60])           # verbatim, from that paper
            self.assertTrue(12 <= len(words) <= 40)
        self.assertTrue(all(os.path.isfile(os.path.join(SITE, i["src"].lstrip("/"))) for i in r["images"]))

    def test_p5_is_vendored_pinned_and_only_on_its_pages(self):
        self.assertTrue(os.path.isfile(os.path.join(ROOT, "assets", "vendor", "p5-2.4.0.min.js")))
        with_p5 = [p for p in glob.glob(os.path.join(SITE, "**", "index.html"), recursive=True)
                   if "p5-2.4.0.min.js" in open(p, encoding="utf-8").read()]
        self.assertEqual(sorted(os.path.relpath(p, SITE) for p in with_p5),
                         ["discover/map/index.html", "discover/remix/index.html"])

if __name__ == "__main__":
    unittest.main()

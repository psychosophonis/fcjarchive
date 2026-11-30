#!/usr/bin/env python3
# Fibreculture Journal archive - created by Mathew Wall-Smith. Apache-2.0; see NOTICE.
"""Render `site/` from `content/`.

Governed by docs/architecture.md ("Output layout").

This stage reads ONLY `content/` and `assets/`. It never touches the mirror.
That boundary is the separation of form from content: the text people download
from the repository is the exact text the site renders, so the two cannot
disagree, and restyling the journal cannot damage a single word of it.

It is also why design iteration is cheap. `extract.py` takes seconds and runs
once; this runs in about a second over 268 pages, so the loop is edit
`assets/style.css`, re-run, reload.
"""
from __future__ import annotations

import html as htmllib
import json
import os
import re
import shutil
import unicodedata
from dataclasses import dataclass, field

import extract
import markdown

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONTENT = os.path.join(ROOT, "content")
ASSETS = os.path.join(ROOT, "assets")
SITE = os.path.join(ROOT, "site")

def _issue_sort(number: str) -> tuple[int, int]:
    """Numeric order, with `mesh` last. Mesh is a standing section, not an
    issue number, so it cannot sort among them."""
    return (1, 0) if not number.isdigit() else (0, int(number))


def issue_order(issues) -> list[str]:
    """The issue order, derived from `content/` alone.

    This used to import `inventory.ISSUE_HOSTS`, which made the render stage
    depend on a tool that exists to read the mirror. Each tool has to stand on
    its own, so the order comes from the files actually present.
    """
    return sorted(issues, key=_issue_sort)

# The host the archive will be served from. It appears in citation metadata and
# in the sitemap, both of which require absolute URLs, so it cannot be inferred
# from the output. Change it here if the archive moves.
CANONICAL_HOST = "fibreculturejournal.org"

# Where the Markdown archive lives, for the link in the footer. While empty the
# footer omits the link rather than publishing a dead one, and the build says so
# on every run. Set once the public repository existed, 2026-11-27.
ARCHIVE_REPO = "https://github.com/psychosophonis/fcjarchive"
# Where the preserved pre-2008 network site is served (build/serve.py, from the
# fibreculture-history repository). Linked from the home page and the footer —
# the archive's own frame — so it can be found without knowing the address.
HISTORY_PATH = "/history/fibreculture.org/"
# The network's mailing-list archive, from the same repository: linked in the
# header row only (the frame, Invariant 8), never from a paper or an issue.
LISTS_PATH = "/history/lists/"


@dataclass
class Report:
    pages: int = 0
    media: int = 0
    media_bytes: int = 0
    linked: int = 0
    hardlinked: int = 0
    missing_media: list[str] = field(default_factory=list)
    pruned: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------
# loading content


@dataclass
class Doc:
    meta: dict
    body: str
    path: str


def load(kind: str) -> dict[str, Doc]:
    out: dict[str, Doc] = {}
    directory = os.path.join(CONTENT, kind)
    if not os.path.isdir(directory):
        return out
    for name in sorted(os.listdir(directory)):
        if not name.endswith(".md"):
            continue
        path = os.path.join(directory, name)
        with open(path, encoding="utf-8") as fh:
            meta, body = extract.parse_front_matter(fh.read())
        out[name[:-3]] = Doc(meta, body, path)
    return out


# `content/` stores links RELATIVE to the file that uses them, so the Markdown
# works in a GitHub file view, in an editor, and in a bare clone. The website
# needs root-relative URLs with the output's own path shapes, and the renderer
# is the only thing that knows those — so the translation lives here.
REL_MEDIA = re.compile(r"\]\((?:\.\./)+(media/[^)]*)\)")
REL_ISSUE = re.compile(r"\]\((?:\.\./)*issues/([^)/]+?)\.md(#[^)]*)?\)")
# The `papers/` segment is REQUIRED, not optional: without it this also
# matched `19.md` and sent an issue link to `/papers/19/`.
REL_PAPER = re.compile(r"\]\((?:\.\./)*papers/([^)/#]+?)\.md(#[^)]*)?\)")
# Institutional pages publish at the site root, `/about/` not `/pages/about/`,
# so this rule drops the directory rather than keeping it. The `pages/` segment
# is still required on the content side, for the same reason as `papers/`.
REL_PAGE = re.compile(r"\]\((?:\.\./)*pages/([^)/#]+?)\.md(#[^)]*)?\)")
# The same two conventions, but inside RAW HTML. This dialect passes some HTML
# through untouched — tables, and a few early papers' `<img>` tags — so a
# content-relative `src="../media/…"` can reach the renderer in an attribute
# rather than a Markdown link target. Relative to the Markdown file it is
# correct; served from `/papers/<slug>/` it resolves one directory too high.
REL_ATTR = re.compile(r'\b(src|href)="(?:\.\./)+(media/[^"]*)"')
# `../README.md` is the archive's front door in a file view, and the journal's
# home page on the site.
REL_HOME = re.compile(r"\]\((?:\.\./)+README\.md\)")


def site_links(body: str) -> str:
    """Relative file links -> site URLs. The inverse of what extract writes."""
    body = REL_HOME.sub("](/)", body)
    body = REL_MEDIA.sub(lambda m: f"](/{m.group(1)})", body)
    body = REL_ATTR.sub(lambda m: f'{m.group(1)}="/{m.group(2)}"', body)
    body = REL_ISSUE.sub(lambda m: f"](/issues/{m.group(1)}/{m.group(2) or ''})", body)
    body = REL_PAGE.sub(lambda m: f"](/{m.group(1)}/{m.group(2) or ''})", body)
    return REL_PAPER.sub(lambda m: f"](/papers/{m.group(1)}/{m.group(2) or ''})", body)


def as_list(value) -> list[str]:
    if not value:
        return []
    return value if isinstance(value, list) else [value]


# --------------------------------------------------------------------------
# templates


def journal_years(journal: dict) -> str:
    """"from 2003 to 2019", from journal.md. The pages said "since 2003"
    for a journal that ceased in 2019."""
    founded, ceased = journal.get("founded"), journal.get("ceased")
    if founded and ceased:
        return f"from {founded} to {ceased}"
    return f"since {founded}" if founded else ""


def issue_label(number: str) -> str:
    return "Mesh" if number == "mesh" else f"Issue {number}"


# `The Fibreculture Journal`, `… : 29`, `… : Mesh` — a root title that names the
# site and nothing else. Mesh is a standing section rather than a themed issue,
# so it genuinely has no theme and showing the site's name back at the reader
# would be worse than showing none.
SITE_NAME = re.compile(
    r"(?i)^\s*(the\s+)?fibreculture\s+journal\s*:?\s*(\d+|mesh)?\s*$")
NUMBER_PREFIX = re.compile(
    r"(?i)^\s*(the\s+)?(fibreculture\s+journal|fcj)?\s*:?\s*"
    r"(issue)?\s*\d{1,2}\s*[-–—:|]*\s*")


def clean_theme(number: str, meta: dict, papers: dict) -> str:
    """The issue's theme, without the number the page template already prints.

    The mirror writes it three ways — `Issue 08 – Gaming Networks`,
    `Issue 21: Exploring affect…`, `FCJ 28: Creative Robotics` — so the number
    is stripped however it is spelled rather than assuming one separator.

    Two issues have no theme in their root `<title>` at all: issue 29's reads
    `The Fibreculture Journal : 29`, and mesh's is the site name. For those the
    theme is in the issue's own intro paper — FCJ-212 is titled `Issue 29 :
    Computing The City` — so that is used instead of printing the site's name
    back at the reader.
    """
    theme = str(meta.get("theme", "")).strip()
    if not theme or SITE_NAME.match(theme):
        for ident in as_list(meta.get("papers")):
            entry = papers.get(ident)
            title = str(entry[1].meta.get("title", "")) if entry else ""
            if re.match(rf"(?i)^\s*(issue)?\s*{re.escape(number)}\b", title):
                theme = title
                break
    cleaned = NUMBER_PREFIX.sub("", theme).strip(" :–—-")
    return cleaned or ""


def issue_nav(current: str | None, issues: dict[str, Doc],
              themes: dict[str, str]) -> str:
    """The issue index, on every page.

    A reader of a journal archive navigates by issue, so the index is
    permanent rather than something you go back to the front page for. `mesh`
    is shown by name because it has no number.
    """
    links = []
    for number in issue_order(issues):
        label = "mesh" if number == "mesh" else number
        current_attr = ' aria-current="page"' if number == current else ""
        theme = themes.get(number, "")
        # The theme travels INSIDE the link as a span, not in a `title`
        # attribute. A title tooltip is slow, unstyleable, and invisible to a
        # keyboard or a touch screen; a span can be shown on hover AND on
        # focus, and read out by a screen reader as part of the link.
        links.append(
            f'<a href="/issues/{number}/"{current_attr}>'
            f'<span class="n">{_text(label)}</span>'
            f'<span class="t">{_text(issue_label(number))}'
            f'{" — " + _text(theme) if theme else ""}</span>'
            f"</a>")
    return ('<nav class="issues" aria-label="Issues">'
            '<span class="label">Issues</span>' + "".join(links) + "</nav>")


def load_journal(content_dir: str) -> dict:
    """Journal-level metadata from `content/journal.md`.

    Read rather than hardcoded, because a journal's ISSN, licence, publisher
    and preservation statement are the things another journal must change to
    adopt this — and several of them were sitting in Python string literals.
    """
    path = os.path.join(content_dir, "journal.md")
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        meta, _ = extract.parse_front_matter(fh.read())
    return meta


def page_nav(pages: dict[str, Doc], current: str | None) -> str:
    """Links to the journal's institutional pages.

    A journal's standing rests on being able to show who edits it, how it
    reviews, and who preserves it, so these sit in the masthead rather than
    being buried in the footer.
    """
    if not pages:
        return ""
    ordered = sorted(pages.items(),
                     key=lambda kv: (int(kv[1].meta.get("nav_order") or 99), kv[0]))
    links = []
    for slug, doc in ordered:
        current_attr = ' aria-current="page"' if slug == current else ""
        links.append(f'<a href="/{slug}/"{current_attr}>'
                     f'{_text(str(doc.meta.get("title", slug)))}</a>')
    # Apparatus in the frame (Invariant 8): finding things, then the network's
    # list archive. Mat, 2026-11-30: in this row, after the institutional pages.
    for href, label, key in (("/discover/", "Discover", "discover"), ("/authors/", "Authors", "authors"),
                             ("/search/", "Search", "search")):
        current_attr = ' aria-current="page"' if key == current else ""
        cls = "find start" if key == "discover" else "find"
        links.append(f'<a class="{cls}" href="{href}"{current_attr}>{label}</a>')
    links.append(f'<a class="history" href="{LISTS_PATH}">List archive</a>')
    return f'<nav class="pages" aria-label="About the journal">{"".join(links)}</nav>'


def indicators(journal: dict) -> str:
    """Preservation and publisher indicators.

    The LOCKSS sentence is reproduced VERBATIM and as text. A LOCKSS crawler
    looks for that exact wording; in the mirror it survived only as the
    `title` attribute of a GIF, where it does nothing at all.
    """
    bits = []
    lockss = str(journal.get("lockss_statement", "")).strip()
    if lockss:
        bits.append(f'<p class="lockss">{_text(lockss)}</p>')
    publisher = str(journal.get("publisher", "")).strip()
    if publisher:
        url = str(journal.get("publisher_url", "")).strip()
        name = (f'<a href="{_attr(url)}">{_text(publisher)}</a>' if url
                else _text(publisher))
        bits.append(f'<p class="publisher">Published by {name}.</p>')
    issn = str(journal.get("issn", "")).strip()
    licence = str(journal.get("licence", "")).strip()
    licence_url = str(journal.get("licence_url", "")).strip()
    tail = []
    if issn:
        tail.append(f"ISSN {_text(issn)}")
    if licence:
        tail.append(f'<a href="{_attr(licence_url)}">{_text(licence)}</a>'
                    if licence_url else _text(licence))
    if tail:
        bits.append(f'<p class="imprint">{" · ".join(tail)}</p>')
    return "".join(bits)


def shell(title: str, body: str, *, current_issue: str | None, issues: dict[str, Doc],
          main_class: str = "", description: str = "", skip: tuple[str, str] | None = None,
          head: str = "", canonical: str = "",
          themes: dict[str, str] | None = None,
          pages: dict[str, Doc] | None = None,
          journal: dict | None = None,
          current_page: str | None = None) -> str:
    skip_link = (f'<a class="skip" href="#{skip[0]}">{_text(skip[1])}</a>'
                 if skip else '<a class="skip" href="#main">Skip to content</a>')
    desc = (f'<meta name="description" content="{_attr(description[:300])}">'
            if description else "")
    if canonical:
        desc += f'\n<link rel="canonical" href="https://{CANONICAL_HOST}{canonical}">'
    if head:
        desc += "\n" + head
    repo_link = (f' <a href="{_attr(ARCHIVE_REPO)}">Get it from GitHub</a>.'
                 if ARCHIVE_REPO else "")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_text(title)} — The Fibreculture Journal</title>
{desc}
<link rel="stylesheet" href="/assets/style.css">
<link rel="preload" href="/assets/fonts/ibm-plex-sans-latin-400-normal.woff2" as="font" type="font/woff2" crossorigin>
</head>
<body>
{skip_link}
<header class="site" data-pagefind-ignore="all">
  <div class="masthead">
    <a class="wordmark" href="/">The Fibreculture Journal</a>
    <span class="issn">ISSN 1449-1443</span>
  </div>
  {issue_nav(current_issue, issues, themes or {})}
  {page_nav(pages or {}, current_page)}
</header>
<main id="main" class="{main_class}" data-pagefind-body>
{body}
</main>
<footer class="site" data-pagefind-ignore="all">
  <div class="inner">
  {indicators(journal or {})}
  <p>A static archive of the original WordPress powered <em>The Fibreculture
  Journal</em>, a peer-reviewed open-access journal of digital media, networks
  and culture published {_text(journal_years(journal or {}))}. Articles remain the copyright of their
  authors under Creative Commons BY-NC-ND. That site ran well for over a decade
  but exposed issues of archiving, resilience and sustainability. This system
  was designed to answer that and to provide a secure archive. It is
  increasingly being developed as a more resilient journal system.</p>
  <p>The text of this archive is also published as plain Markdown, one file per
  article, so it can be downloaded, quoted and reused without this
  website.{repo_link}</p>
  <p>The Fibreculture network’s own site, where the journal began in 2003, is
  preserved as it was: <a href="{HISTORY_PATH}">fibreculture.org</a>.</p>
  </div>
</footer>
</body>
</html>
"""


def citation_meta(meta: dict, *, url_path: str) -> str:
    """Google Scholar and Dublin Core metadata for an article page.

    The mirror emitted these tags on 218 of 237 papers and the first version of
    this generator dropped them, which would have made the archive LESS
    indexable than the site it replaces — quietly removing the journal from
    Google Scholar, and from anything harvesting through CORE or BASE.

    Scholar's inclusion rules accept HTML as full text provided the citation
    tags are present and the article text is on the page, so this matters more
    for discoverability than whether a PDF exists. `citation_pdf_url` is
    emitted only where a PDF actually exists; pointing it at a missing file is
    worse than omitting it.
    """
    tags: list[str] = []

    def add(name: str, value: object) -> None:
        if value not in (None, "", []):
            tags.append(f'<meta name="{_attr(name)}" content="{_attr(value)}">')

    add("citation_title", meta.get("title"))
    for author in as_list(meta.get("authors")):
        add("citation_author", author)
        if meta.get("affiliation"):
            add("citation_author_institution", meta["affiliation"])
    add("citation_journal_title", meta.get("journal", "The Fibreculture Journal"))
    add("citation_issn", meta.get("issn", "1449-1443"))
    issue = str(meta.get("issue", ""))
    if issue and issue != "mesh":
        add("citation_issue", issue)
    published = str(meta.get("published", ""))
    if published:
        add("citation_publication_date", published.replace("-", "/"))
        add("citation_date", published)
    add("citation_doi", meta.get("doi"))
    add("citation_abstract_html_url", f"https://{CANONICAL_HOST}{url_path}")
    add("citation_fulltext_html_url", f"https://{CANONICAL_HOST}{url_path}")
    pdf = meta.get("pdf") or meta.get("pdf_generated")   # the original, else the offprint
    if pdf:
        add("citation_pdf_url", f"https://{CANONICAL_HOST}/{pdf}")
    add("citation_language", "en")

    add("DC.title", meta.get("title"))
    for author in as_list(meta.get("authors")):
        add("DC.creator", author)
    add("DC.publisher", "The Fibreculture Journal")
    add("DC.date", published)
    add("DC.type", "Text.Serial.Journal")
    add("DC.identifier", f"https://{CANONICAL_HOST}{url_path}")
    add("DC.rights", meta.get("licence", "CC BY-NC-ND"))
    if meta.get("abstract"):
        add("DC.description", str(meta["abstract"])[:900])
    return "\n".join(tags)


def byline(meta: dict) -> str:
    names = as_list(meta.get("authors"))
    if not names:
        return ""
    if len(names) == 1:
        who = f'<span class="author">{_text(names[0])}</span>'
    else:
        spans = [f'<span class="author">{_text(n)}</span>' for n in names]
        who = ", ".join(spans[:-1]) + " and " + spans[-1]
    affiliation = meta.get("affiliation", "")
    tail = f"<br>{_text(affiliation)}" if affiliation else ""
    return f'<p class="byline">{who}{tail}</p>'


def editor_byline(meta: dict) -> str:
    """"Edited by …" at the top of an issue, where a reader looks for it.

    The journal credited its editors through WordPress metadata inserts, which
    the crawl flattened into prose at odd places in the page — a `######`
    heading in one issue, a sentence before the editorial in another, a bio
    paragraph near the bottom in a third. `extract.py` recovers them; this puts
    them where they belong.

    Each entry is `Name` or `Name, Institution`, so the institution sets in the
    muted colour and the name does not.
    """
    editors = as_list(meta.get("editors"))
    if not editors:
        return ""
    parts = []
    for entry in editors:
        name, _, institution = str(entry).partition(", ")
        # Linked to the editor's author page (apparatus): the credit's text is unchanged.
        parts.append(f'<a class="who" href="/authors/{author_slug(name)}/">{_text(name)}</a>'
                     + (f' <span class="where">{_text(institution)}</span>'
                        if institution else ""))
    joined = ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1]
    return f'<p class="editors"><span class="lbl">Edited by</span> {joined}</p>'


def article_meta(meta: dict) -> str:
    """The citation line: id, issue, date, DOI. Mono, because it is apparatus."""
    bits = []
    if meta.get("fcj_id"):
        bits.append(f'<span>{_text(meta["fcj_id"])}</span>')
    if meta.get("issue"):
        bits.append(f'<span><a href="/issues/{_attr(str(meta["issue"]))}/">'
                    f'{_text(issue_label(str(meta["issue"])))}</a></span>')
    if meta.get("published"):
        bits.append(f'<span>{_text(str(meta["published"]))}</span>')
    if meta.get("doi"):
        doi = str(meta["doi"])
        bits.append(f'<span><a href="https://doi.org/{_attr(doi)}">doi:{_text(doi)}</a></span>')
    return f'<p class="artmeta">{"".join(bits)}</p>' if bits else ""


def downloads(meta: dict, *, issue: bool = False) -> str:
    """Download links as plain text.

    No icons and no buttons. The mirror used a GIF of a PDF icon followed by
    the words "Issue:pdf", which is what a link label looks like after its
    target has gone — and the first version of this put the links in bordered
    boxes, which read as interface rather than as part of the page.
    """
    links = []
    if issue:
        for key, label in (("full_issue_pdf", "Whole issue (PDF)"),
                           ("full_issue_epub", "Whole issue (ePub)")):
            if meta.get(key):
                links.append(f'<a href="/{_attr(str(meta[key]))}">{label}</a>')
    else:
        for key, label in (("pdf", "PDF"), ("epub", "ePub"),
                           ("pdf_generated", "PDF (archival offprint)")):
            if meta.get(key):
                links.append(f'<a href="/{_attr(str(meta[key]))}">{label}</a>')
    if not links:
        return ""
    return ('<p class="downloads"><span class="lbl">Download</span> '
            + " · ".join(links) + "</p>")


# ---- issue banners, display OFF by default
#
# This flag controls PRESENTATION only. The banner itself, and its aspect
# ratio, are extracted into `content/` by `extract.py`, which is the only stage
# allowed to read the mirror. An earlier version of this function went looking
# in `fcj-static` from here, which broke the boundary the whole design rests on
# — see "The repository is the integration point" in docs/architecture.md.
#
# 13 of the 31 issues have their own artwork; the other 18 shared a generic
# strip, which is not extracted, so they show nothing.
BANNERS = os.environ.get("FCJ_BANNERS", "1").lower() in ("1", "true", "yes")


def banner_html(meta: dict) -> str:
    if not BANNERS or not meta.get("banner"):
        return ""
    ratio = str(meta.get("banner_ratio") or "9.6")
    return (f'<img class="banner" src="/{_attr(str(meta["banner"]))}" alt="" '
            f'aria-hidden="true" loading="lazy" style="aspect-ratio: {_attr(ratio)}">\n')


# --------------------------------------------------------------------------
# write


# --------------------------------------------------------------------------
# navigation apparatus and discovery metadata (architecture.md, Invariant 8
# "Voice and apparatus", "Navigation apparatus", "Discovery metadata")

# One author spelt two ways in the published metadata. The metadata stays as
# published; only the author pages join them. Each entry carries its reason,
# like extract.CORRECTIONS: the list is the record.
AUTHOR_ALIASES = {
    "Jon Marshall": ("Jonathan Marshall",
                     "FCJ-003 and FCJ-016, both University of Technology, Sydney"),
    "Rowen Wilken": ("Rowan Wilken",
                     "misspelt in FCJMesh-003; Rowan Wilken in FCJ-036 and FCJ-146, Melbourne"),
    "Jeremy Morris": ("Jeremy Wade Morris",
                      "FCJ-087 (McGill, doctoral) and FCJ-181 (Wisconsin-Madison): one scholar"),
    "Su Ballard": ("Susan Ballard", "issue editor credited under both forms of her name"),
    "Svetlana Matviyenko": ("Svitlana Matviyenko",
                            "misspelt once, in issue 25's editor list beside the right form; "
                            "Svitlana in her own FCJ-179 and FCJ-184 and every citation"),
}
# A citation by number names an FCJ paper as FCJ-050, FCJ 050 or FCJ050.
FCJ_NUMBER = re.compile(r"\bFCJ[- ]?(\d{3})\b")
TITLE_MIN = 25          # shorter titles ("Remix", "Introduction") match by accident


def author_name(name: str) -> str:
    return AUTHOR_ALIASES.get(name, (name,))[0]


def author_slug(name: str) -> str:
    s = unicodedata.normalize("NFKD", author_name(name)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def linked_byline(meta: dict) -> str:
    """byline() with each name linked to its author page. Same text."""
    names = as_list(meta.get("authors"))
    if not names:
        return ""
    spans = [f'<a class="author" href="/authors/{author_slug(n)}/">{_text(n)}</a>' for n in names]
    who = spans[0] if len(spans) == 1 else ", ".join(spans[:-1]) + " and " + spans[-1]
    affiliation = meta.get("affiliation", "")
    tail = f"<br>{_text(affiliation)}" if affiliation else ""
    # Weighted for search (Mat: a search for an author finds their papers
    # first, above the many thanks in issue editorials).
    return f'<p class="byline" data-pagefind-weight="10" data-pagefind-meta="authors">{who}{tail}</p>'


def cited_by(papers: dict[str, Doc]) -> dict[str, list[str]]:
    """paper slug -> slugs of the FCJ papers whose text cites it, by FCJ
    number or by quoting its full title. A paper never cites itself."""
    by_number = {}
    for slug, doc in papers.items():
        m = re.fullmatch(r"FCJ-(\d{3})", str(doc.meta.get("fcj_id", "")))
        if m:
            by_number[m.group(1)] = slug
    titles = {slug: str(d.meta.get("title", "")).lower() for slug, d in papers.items()
              if len(str(d.meta.get("title", ""))) > TITLE_MIN}
    out: dict[str, set[str]] = {}
    for citing, doc in papers.items():
        body = doc.body
        low = body.lower()
        targets = {by_number[n] for n in FCJ_NUMBER.findall(body) if n in by_number}
        targets |= {slug for slug, t in titles.items() if t in low}
        for target in targets - {citing}:
            out.setdefault(target, set()).add(citing)
    return {k: sorted(v) for k, v in out.items()}


def opening_paragraph(body: str, limit: int = 300) -> str:
    """The first paragraph of prose, as plain text: the description of a paper
    with no abstract."""
    for para in re.split(r"\n\s*\n", body):
        p = para.strip()
        if not p or p.startswith(("#", "!", "|", "<", ">", "-", "*", "[")):
            continue
        text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", p)
        text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
        text = re.sub(r"[*_`]|\{[^}]*\}|\^\[?\d+\]?", "", text)
        text = re.sub(r"\s+", " ", text).strip()
        if len(text) > 60:
            return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"
    return ""


def _json_script(data: dict) -> str:
    # "</" inside a <script> would end it early; JSON allows "<\/".
    return ('<script type="application/ld+json">'
            + json.dumps(data, ensure_ascii=False).replace("</", "<\\/") + "</script>")


def discovery_meta(meta: dict, *, url_path: str, description: str) -> str:
    """schema.org ScholarlyArticle (JSON-LD) and Open Graph, for general search
    engines and link previews; Scholar reads citation_meta."""
    url = f"https://{CANONICAL_HOST}{url_path}"
    title = str(meta.get("title", ""))
    article = {
        "@context": "https://schema.org", "@type": "ScholarlyArticle",
        "headline": title[:110], "name": title, "url": url,
        "author": [{"@type": "Person", "name": n,
                    "url": f"https://{CANONICAL_HOST}/authors/{author_slug(n)}/"}
                   for n in as_list(meta.get("authors"))],
        "publisher": {"@type": "Organization", "name": "The Fibreculture Journal"},
        "license": str(meta.get("licence", "CC BY-NC-ND")),
        "inLanguage": "en",
    }
    periodical = {"@type": "Periodical", "name": "The Fibreculture Journal",
                  "issn": str(meta.get("issn", "1449-1443"))}
    issue = str(meta.get("issue", ""))
    article["isPartOf"] = ({"@type": "PublicationIssue", "issueNumber": issue, "isPartOf": periodical}
                           if issue and issue != "mesh" else periodical)
    if meta.get("published"):
        article["datePublished"] = str(meta["published"])
    if meta.get("doi"):
        article["sameAs"] = f"https://doi.org/{meta['doi']}"
    if description:
        article["description"] = description
    og = [("og:type", "article"), ("og:title", title), ("og:url", url),
          ("og:site_name", "The Fibreculture Journal"), ("og:description", description)]
    tags = [f'<meta property="{k}" content="{_attr(v)}">' for k, v in og if v]
    return "\n".join([_json_script(article)] + tags)


RELATED = os.path.join(ROOT, "data", "related-papers.tsv")


def load_related(path: str = RELATED) -> dict[str, list[str]]:
    """paper slug -> related slugs, from build/related.py's file. Missing file:
    no related papers, and nothing else changes."""
    out: dict[str, list[str]] = {}
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                if line.strip() and not line.startswith("#"):
                    a, b = line.rstrip("\n").split("\t")[:2]
                    out.setdefault(a, []).append(b)
    return out


def load_because(path: str = RELATED) -> dict[tuple[str, str], str]:
    """(paper, related paper) -> the words they share most distinctively."""
    out: dict[tuple[str, str], str] = {}
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                parts = line.rstrip("\n").split("\t")
                if line.strip() and not line.startswith("#") and len(parts) > 3:
                    out[(parts[0], parts[1])] = parts[3]
    return out


def citing_sentence(citing: Doc, cited: Doc, limit: int = 320) -> str:
    """Where one FCJ paper cites another: the sentence in its PROSE that names
    the cited author with the year ("as Barnet (2003) argues"), else one that
    quotes the title; failing both, the reference-list entry, marked as such.
    The reason the map's citation line exists."""
    def clean(t):
        return " ".join(re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", re.sub(r"[*_]", "", t)).split())

    def sentence_at(text, at):
        start = max(text.rfind(". ", 0, at) + 2, 0)
        if at - start > limit // 2:
            start = at - limit // 2
            start = text.find(" ", start) + 1 or start      # begin on a whole word
        end = text.find(". ", at)
        end = len(text) if end < 0 else end + 1
        return text[start:min(end, start + limit)].strip() + ("…" if end > start + limit else "")

    prose = clean(body_text(citing.body))
    authors = as_list(cited.meta.get("authors"))
    surname = authors[0].split()[-1] if authors else ""
    year = str(cited.meta.get("published", ""))[:4]
    title = str(cited.meta.get("title", ""))
    if surname and year:
        hit = re.search(rf"\b{re.escape(surname)}\b[^.]{{0,60}}\b{year}\b", prose)
        if hit:
            return sentence_at(prose, hit.start())
    if len(title) > TITLE_MIN and title.lower() in prose.lower():
        return sentence_at(prose, prose.lower().index(title.lower()))
    full = clean(citing.body)
    m = re.fullmatch(r"FCJ-(\d{3})", str(cited.meta.get("fcj_id", "")))
    at = full.lower().find(title.lower()) if len(title) > TITLE_MIN else -1
    if at < 0 and m:
        hit = re.search(rf"\bFCJ[- ]?{m.group(1)}\b", full)
        at = hit.start() if hit else -1
    return ("In the references: " + sentence_at(full, at)) if at >= 0 else ""


def paper_item(slug: str, papers: dict[str, Doc]) -> str:
    m = papers[slug].meta
    return (f'<li><a href="/papers/{_attr(slug)}/">{_text(str(m.get("title", slug)))}</a>'
            f'<span class="authors">{_text(", ".join(as_list(m.get("authors"))))}</span>'
            f'<span class="id">{_text(str(m.get("fcj_id", "")))}</span></li>')


# ---- Discover (architecture.md "Discover")

REACH = os.path.join(ROOT, "data", "reach.json")
TERMS = os.path.join(ROOT, "data", "terms.txt")
REFERENCES = re.compile(r"^#+\s*(references|bibliography)\s*$", re.I | re.M)
# "Deleuze, Gilles." / "Hardt, Michael and Negri, Antonio" / "de Certeau, Michel":
# a surname (up to three words, lower-case particles allowed), a comma, a given name.
REF_NAME = re.compile(r"((?:(?:de|van|von|der|la|le|du|di) )*[A-Z][\w'’\-]+(?: [A-Z][\w'’\-]+){0,1}), "
                      r"([A-Z][\w\-]+)")
YEARS = range(2003, 2020)


def body_text(body: str) -> str:
    """A paper's main text: everything before its reference list."""
    m = REFERENCES.search(body)
    return body[:m.start()] if m else body


def library(papers: dict[str, Doc]) -> dict[str, dict]:
    """Who the journal read: the first-named author of every reference-list
    entry, keyed by surname + initial, with the papers that cite them."""
    out: dict[str, dict] = {}
    for slug, doc in papers.items():
        m = REFERENCES.search(doc.body)
        if not m:
            continue
        section = re.split(r"^#+\s", doc.body[m.end():], flags=re.M)[0]
        for line in section.split("\n"):
            entry = line.strip().lstrip("-* ").strip()
            n = REF_NAME.match(entry)
            if not n:
                continue
            key = f"{n.group(1)}, {n.group(2)[0]}"
            rec = out.setdefault(key, {"names": {}, "papers": set()})
            full = f"{n.group(2)} {n.group(1)}"
            rec["names"][full] = rec["names"].get(full, 0) + 1
            rec["papers"].add(slug)
    return out


def load_terms(path: str = TERMS) -> list[list[str]]:
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as fh:
        return [[v.strip() for v in line.split("|") if v.strip()]
                for line in fh if line.strip() and not line.startswith("#")]


def term_use(papers: dict[str, Doc], terms: list[list[str]]) -> list[dict]:
    """For each term: the share of each year's papers using it, and its first paper."""
    per_year: dict[str, int] = {}
    texts = {}
    for slug, doc in papers.items():
        year = str(doc.meta.get("published", ""))[:4]
        if not year:
            continue                      # undated: cannot say when a word arrived
        per_year[year] = per_year.get(year, 0) + 1
        # Prose only: a link's URL (youtube.com/…) is not a use of the word.
        prose = re.sub(r"\]\([^)]*\)|https?://\S+|www\.\S+", " ", body_text(doc.body))
        texts[slug] = (year, str(doc.meta.get("published", "")), prose)
    out = []
    for variants in terms:
        rx = re.compile(r"(?<![\w-])(?:" + "|".join(re.escape(v) for v in variants) + r")(?![\w-])", re.I)
        users = [(pub, slug, year) for slug, (year, pub, text) in texts.items() if rx.search(text)]
        if not users:
            continue
        counts: dict[str, int] = {}
        for _pub, _slug, year in users:
            counts[year] = counts.get(year, 0) + 1
        first = min(users)
        out.append({"term": variants[0], "papers": len(users), "first": first[1],
                    "share": {y: counts.get(str(y), 0) / per_year[str(y)] for y in YEARS if per_year.get(str(y))}})
    return sorted(out, key=lambda t: (texts[t["first"]][1], t["term"].lower()))


def spark(values: dict[int, float], years: range = YEARS, unit: str = "share") -> str:
    """A year-by-year bar strip: bar height relative to the peak year. `unit`
    "share" labels bars as a share of that year's papers, else as counts."""
    peak = max(values.values() or [1]) or 1
    label = (lambda v: f"{v:.0%} of papers") if unit == "share" else (lambda v: f"{v:g} citations")
    bars = "".join(f'<rect x="{(y - years[0]) * 6}" y="{20 - values.get(y, 0) / peak * 20:.1f}" width="5" '
                   f'height="{values.get(y, 0) / peak * 20:.1f}"><title>{y}: {label(values.get(y, 0))}</title></rect>'
                   for y in years)
    return (f'<svg class="spark" viewBox="0 0 {len(years) * 6} 20" role="img" '
            f'aria-label="{"use" if unit == "share" else "citations"} by year, {years[0]}–{years[-1]}">{bars}</svg>')


def figures(papers: dict[str, Doc], content_dir: str, min_bytes: int = 6000) -> list[tuple[str, str]]:
    """(paper slug, site path) for every figure a paper shows, skipping icons
    and spacers (files under min_bytes)."""
    out = []
    for slug, doc in papers.items():
        for src in re.findall(r"!\[[^\]]*\]\((/media/[^)\s]+\.(?:png|jpe?g|gif))\)", site_links(doc.body), re.I):
            local = os.path.join(content_dir, src.lstrip("/"))
            if os.path.isfile(local) and os.path.getsize(local) >= min_bytes:
                out.append((slug, src))
    return out


def after_journal(rec: dict | None, local: dict[str, str] | None = None) -> str:
    """'After the journal' on an author page (Mat, 2026-11-30): what the author
    did beyond the FCJ, from OpenAlex, matched exactly through their FCJ paper.
    Apparatus: links and labels only, and the source named."""
    if not rec:
        return ""
    def work(w):
        what = " · ".join(str(x) for x in (w.get("year"), w.get("type", "").replace("-", " "), w.get("venue")) if x)
        url = w["url"]
        # An author's own FCJ paper, which OpenAlex may know by its old issue
        # host (three.fibreculturejournal.org/...): link this archive's copy.
        if re.search(r"fibreculture(journal)?\.org", url):
            slug = (local or {}).get(re.sub(r"[^a-z0-9]+", " ", w["title"].lower()).strip())
            url = f"/papers/{slug}/" if slug else ""
        if not url:
            return f'<li>{_text(w["title"])}<span class="authors">{_text(what)}</span></li>'
        return (f'<li><a href="{_attr(url)}">{_text(w["title"])}</a>'
                f'<span class="authors">{_text(what)}</span></li>')
    places = "".join(f'<li>{_text(p["name"])} <span class="count">{p["from"]}'
                     + (f'–{p["to"]}' if p["to"] != p["from"] else "") + "</span></li>" for p in rec.get("places", []))
    ideas = ", ".join(_text(i) for i in rec.get("ideas", []))
    links = [f'<a href="{_attr(rec["openalex"])}">OpenAlex</a>']
    if rec.get("orcid"):
        links.insert(0, f'<a href="{_attr(rec["orcid"])}">ORCID</a>')
    return ('<nav class="apparatus after" aria-label="After the journal" data-pagefind-ignore="all">'
            '<h2 class="sectionhead">After the journal</h2>'
            f'<p class="note">{rec.get("works_count", 0)} works, cited {rec.get("cited_by", 0):,} times · '
            f'{" · ".join(links)} · from OpenAlex; places and ideas are its estimates</p>'
            f'<h3>Books and papers</h3><ul>{"".join(work(w) for w in rec.get("works", []))}</ul>'
            + (f'<h3>Places</h3><ul class="places">{places}</ul>' if places else "")
            + (f'<h3>Ideas</h3><p>{ideas}</p>' if ideas else "") + "</nav>")


def map_data(papers: dict[str, Doc], issues: dict[str, Doc], citers: dict[str, list[str]],
             related: dict[str, list[str]], themes: dict[str, str] | None = None,
             because: dict[tuple[str, str], str] | None = None) -> dict:
    """The map's data (assets/map.js draws it): issues in date order with
    their words, papers with theirs, and the links between papers: citations
    ("c") and related pairs ("r")."""
    words = {s: len(body_text(d.body).split()) for s, d in papers.items()}
    first: dict[str, str] = {}
    for s, d in papers.items():
        iss, pub = str(d.meta.get("issue", "")), str(d.meta.get("published", ""))
        if iss and pub and (iss not in first or pub < first[iss]):
            first[iss] = pub
    order = sorted((n for n in issues if n in first), key=lambda n: first[n])
    slugs = sorted((s for s in papers if str(papers[s].meta.get("issue", "")) in first),
                   key=lambda s: (order.index(str(papers[s].meta.get("issue"))), str(papers[s].meta.get("published", ""))))
    index = {s: i for i, s in enumerate(slugs)}
    links, seen = [], set()
    for cited, cs in citers.items():
        for c in cs:
            if cited in index and c in index:
                seen.add(frozenset((cited, c)))
                links.append([index[c], index[cited], "c", citing_sentence(papers[c], papers[cited])])
    for a, bs in related.items():
        for b in bs:
            if a in index and b in index and frozenset((a, b)) not in seen:
                seen.add(frozenset((a, b)))
                why = (because or {}).get((a, b)) or (because or {}).get((b, a)) or ""
                links.append([index[a], index[b], "r", why])
    return {
        "issues": [{"n": n, "label": issue_label(n).replace("Issue ", ""), "year": first[n][:4],
                    "theme": (themes or {}).get(n, ""), "url": f"/issues/{n}/",
                    "words": sum(words[s] for s in slugs if str(papers[s].meta.get("issue")) == n)} for n in order],
        "papers": [{"title": str(papers[s].meta.get("title", s)), "issue": str(papers[s].meta.get("issue")),
                    "label": issue_label(str(papers[s].meta.get("issue"))),
                    "authors": ", ".join(as_list(papers[s].meta.get("authors"))),
                    "year": str(papers[s].meta.get("published", ""))[:4], "words": words[s],
                    "opening": (str(papers[s].meta.get("abstract", "")) or opening_paragraph(papers[s].body))[:280],
                    "url": f"/papers/{s}/"} for s in slugs],
        "links": links,
    }


QUOTE_WORDS = (12, 40)


def quotes(papers: dict[str, Doc], per_paper: int = 6) -> list[dict]:
    """Sentences for the remix: whole sentences of 12-40 words from a paper's
    prose (not its notes, references, headings or quotations of others),
    spread through the text, each with its paper. Verbatim and attributed."""
    out = []
    for slug, doc in papers.items():
        prose = re.sub(r"\[(\d+)\]|\^\[?\d+\]?|\{[^}]*\}", "", body_text(doc.body))
        prose = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", prose)
        paras = [p for p in re.split(r"\n\s*\n", prose)
                 if p.strip() and not p.lstrip().startswith(("#", ">", "|", "!", "-", "*", "<"))]
        candidates = []
        for p in paras:
            for sent in re.split(r"(?<=[.!?])\s+(?=[A-Z‘“'\"])", " ".join(p.split())):
                n = len(sent.split())
                if (QUOTE_WORDS[0] <= n <= QUOTE_WORDS[1] and sent[0].isupper() and sent[-1] in ".!?"
                        and not re.search(r"https?://|www\.|\(\w+,? \d{4}|\bet al\b|[*_`]|\d{4}[a-z]?\)", sent)):
                    candidates.append(sent)
        if not candidates:
            continue
        step = max(1, len(candidates) // per_paper)
        for sent in candidates[::step][:per_paper]:
            out.append({"q": sent, "title": str(doc.meta.get("title", slug)),
                        "authors": ", ".join(as_list(doc.meta.get("authors"))), "url": f"/papers/{slug}/"})
    return out


def apparatus(label: str, items: list[str]) -> str:
    """Generated navigation on a journal page: outside the article text,
    labelled, never prose (Invariant 8). Left out of the search index."""
    if not items:
        return ""
    return (f'<nav class="apparatus" aria-label="{_attr(label)}" data-pagefind-ignore="all">'
            f'<h2 class="sectionhead">{_text(label)}</h2><ul>' + "".join(items) + "</ul></nav>")


def write_site(out_dir: str = SITE, content_dir: str = CONTENT) -> Report:
    report = Report()
    papers = load("papers")
    issues = load("issues")

    by_id = {d.meta.get("fcj_id"): (slug, d) for slug, d in papers.items()}
    themes = {n: clean_theme(n, d.meta, by_id) for n, d in issues.items()}
    pages = load("pages")
    journal = load_journal(content_dir)
    common = {"issues": issues, "themes": themes, "pages": pages, "journal": journal}

    def put(rel: str, text: str) -> None:
        path = os.path.join(out_dir, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        report.pages += 1

    os.makedirs(out_dir, exist_ok=True)
    _copy_tree(os.path.join(ASSETS), os.path.join(out_dir, "assets"), report)

    # ---- papers
    citers = cited_by(papers)
    related = load_related()
    reach_by_paper = {}
    if os.path.isfile(REACH):
        with open(REACH, encoding="utf-8") as fh:
            reach_by_paper = json.load(fh).get("papers", {})
    for slug, doc in papers.items():
        meta = doc.meta
        # Offprints are discovered BY PATH, not by importing `pdfs.py` or by
        # having it write into another tool's files. `content/offprints/<slug>.pdf`
        # is the contract between the two, so either can be run, re-run or
        # deleted without the other knowing.
        if os.path.isfile(os.path.join(content_dir, "offprints", slug + ".pdf")):
            meta = dict(meta, pdf_generated=f"offprints/{slug}.pdf")
        issue = str(meta.get("issue", ""))
        abstract = meta.get("abstract", "")
        abstract_html = ""
        if abstract:
            abstract_html = ('<div class="abstract"><span class="lbl">Abstract</span>'
                             f'<p>{markdown._inline_html(str(abstract), False)}</p></div>')
        body = markdown.render(site_links(doc.body))
        cites = [paper_item(c, papers) for c in citers.get(slug, [])]
        near = [paper_item(r, papers) for r in related.get(slug, []) if r in papers]
        r = reach_by_paper.get(slug)
        elsewhere = ([f'<li><a href="{_attr(r["openalex"])}">{r["cited_by"]} citing works</a>'
                      '<span class="id">OpenAlex</span></li>'] if r and r.get("cited_by") else [])
        article = (
            f'<article>\n<h1 data-pagefind-weight="10">{_text(str(meta.get("title", slug)))}</h1>\n'
            '<span data-pagefind-filter="type" hidden>Paper</span>\n'
            f"{linked_byline(meta)}\n{article_meta(meta)}\n{abstract_html}\n"
            f"{downloads(meta)}\n"
            f'<div class="body">\n{body}\n</div>\n</article>\n'
            + apparatus("Cited elsewhere", elsewhere)
            + apparatus("Cited by in The Fibreculture Journal", cites)
            + apparatus("Related in The Fibreculture Journal", near))
        url_path = f"/papers/{slug}/"
        description = str(abstract or "") or opening_paragraph(doc.body)
        put(f"papers/{slug}/index.html",
            shell(str(meta.get("title", slug)), article,
                  current_issue=issue, main_class="article", **common,
                  description=description,
                  head=citation_meta(meta, url_path=url_path) + "\n"
                       + discovery_meta(meta, url_path=url_path, description=description[:300]),
                  canonical=url_path))

    # ---- issues
    for number, doc in issues.items():
        meta = doc.meta
        theme = themes.get(number, "")
        items = []
        for ident in as_list(meta.get("papers")):
            entry = by_id.get(ident)
            if entry is None:
                continue
            pslug, pdoc = entry
            names = as_list(pdoc.meta.get("authors"))
            who = (f'<span class="authors">{_text(", ".join(names))}</span>'
                   if names else "")
            items.append(
                f'<li><span class="id">{_text(ident)}</span>'
                f'<a href="/papers/{_attr(pslug)}/">'
                f'{_text(str(pdoc.meta.get("title", pslug)))}</a>{who}</li>')
        # Contents BEFORE the editorial. The issue page is still the editorial
        # — that is the design rule this archive makes uniform — but a reader
        # arriving at an issue is almost always looking for an article, and
        # making them scroll several thousand words of editorial to find the
        # list was the wrong way round.
        # The editorial is listed FIRST in the contents, linking down to it.
        # It stays below the list (above), so a reader looking for an article
        # finds the list at once — but a reader scanning the contents also sees
        # there IS an editorial, credited to the editors who wrote it.
        if doc.body.strip():
            eds = ", ".join(str(e).split(",")[0].strip() for e in as_list(meta.get("editors")))
            items.insert(0,
                '<li class="editorial-entry"><span class="id">Editorial</span>'
                f'<a href="#editorial">{_text(theme or issue_label(number))}</a>'
                + (f'<span class="authors">{_text(eds)}</span>' if eds else "") + "</li>")
        contents = ""
        n_articles = sum(1 for i in items if 'class="editorial-entry"' not in i)
        if items:
            contents = ('<h2 class="sectionhead" id="contents">'
                        f"Editorial and {n_articles} articles</h2>\n"
                        if 'class="editorial-entry"' in items[0] else
                        '<h2 class="sectionhead" id="contents">'
                        f"{n_articles} articles</h2>\n") + (
                        '<ol class="contents">\n' + "\n".join(items) + "\n</ol>")
        editorial = (
            '<h2 class="sectionhead" id="editorial">Editorial</h2>\n'
            f'<div class="body editorial">\n{markdown.render(site_links(doc.body))}\n</div>')
        body = (f"{banner_html(meta)}"
                f"<h1>{_text(issue_label(number))}</h1>\n"
                # Several issues have no theme at all in their root title.
                # Printing the issue number twice, or the site's own name, is
                # worse than printing nothing.
                + (f'<p class="lede">{_text(theme)}</p>\n' if theme else "")
                + editor_byline(meta)
                + (f'<p class="artmeta"><span>doi:{_text(str(meta["doi"]))}</span></p>\n'
                   if meta.get("doi") else "")
                + f"{downloads(meta, issue=True)}\n"
                f"{contents}\n{editorial}"
                '<span data-pagefind-filter="type" hidden>Issue</span>')
        put(f"issues/{number}/index.html",
            shell(f"{issue_label(number)}" + (f" — {theme}" if theme else ""), body,
                  current_issue=number, main_class="wide", **common,
                  description=theme,
                  skip=("editorial", "Skip to editorial") if items else None))

    # ---- front page
    rows = []
    for number in issue_order(issues):
        meta = issues[number].meta
        count = len(as_list(meta.get("papers")))
        rows.append(
            f'<li><a href="/issues/{number}/">'
            f'<span class="n">{_text(issue_label(number))}</span>'
            f'<span class="theme">{_text(themes.get(number, ""))}</span>'
            f'<span class="count">{count} articles</span></a></li>')
    # Why the archive exists, on its own front page — the archive's frame, not
    # a journal page (Invariant 8). The statement is hand-maintained in
    # journal.md, so it changes without touching code.
    note = str(journal.get("archive_note", "")).strip()
    repo = (f' The site and the archive are a <a href="{_attr(ARCHIVE_REPO)}">public '
            "repository on GitHub</a>, from which both can be branched and reinstalled."
            if ARCHIVE_REPO else "")
    front = (
        "<h1>The Fibreculture Journal</h1>\n"
        '<p class="lede">A peer-reviewed open-access journal of digital media, '
        f"networks and culture, published {_text(journal_years(journal))}.</p>\n"
        '<p class="archive-note">'
        + (f"{_text(note)} " if note else "")
        + f"It holds the complete record: <strong>{len(papers)} articles</strong> across "
        f"<strong>{len(issues)} issues</strong>, with the full text also as plain "
        f"Markdown.{repo} The Fibreculture network’s own site, where the journal "
        f'began, is preserved as it was: <a href="{HISTORY_PATH}">fibreculture.org</a>.</p>\n'
        '<ul class="issuelist">\n' + "\n".join(rows) + "\n</ul>")
    put("index.html", shell("Archive", front, current_issue=None, main_class="wide", **common,
                            description="Complete archive of The Fibreculture Journal, "
                                        "a peer-reviewed journal of digital media, "
                                        "networks and culture."))

    # ---- institutional pages
    #
    # The About page carries a contact for whoever maintains the archive —
    # Invariant 8(b), the only text of the archive's own allowed on a journal
    # page besides an offprint's colophon. A reader who finds a broken link or
    # a mis-scanned figure needs somewhere to report it, and the journal ceased
    # publishing in 2019, so `contact` can no longer answer for the files.
    #
    # Read from `journal.md`, which is hand-maintained, rather than written
    # into `content/pages/about.md`, which `extract.py` regenerates. The
    # invariant holds this to a contact line: it must not grow into an
    # explanation of what the archive is.
    archive_contact = str(journal.get("archive_contact", "")).strip()
    for slug, doc in pages.items():
        meta = doc.meta
        contact = ""
        if slug == "about" and archive_contact:
            contact = (f'\n<p class="archive-contact">This archive is '
                       f'maintained by <a href="mailto:{_attr(archive_contact)}">'
                       f"{_text(archive_contact)}</a>.</p>")
        body = (f'<article>\n<h1>{_text(str(meta.get("title", slug)))}</h1>\n'
                f'<div class="body">\n{markdown.render(site_links(doc.body))}\n'
                f"{contact}\n</div>\n</article>")
        put(f"{slug}/index.html",
            shell(str(meta.get("title", slug)), body, current_issue=None,
                  main_class="", current_page=slug, canonical=f"/{slug}/",
                  **common))

    # ---- authors (apparatus: generated from the papers' `authors` and the
    # issues' `editors`: Mat, 2026-11-30, editors are authors of the journal too)
    by_author: dict[str, list[str]] = {}
    edited: dict[str, list[str]] = {}
    shown: dict[str, str] = {}
    for slug, doc in papers.items():
        for name in as_list(doc.meta.get("authors")):
            key = author_slug(name)
            by_author.setdefault(key, []).append(slug)
            shown.setdefault(key, author_name(name))
    for number in issue_order(issues):
        for entry in as_list(issues[number].meta.get("editors")):
            name = str(entry).partition(", ")[0]
            key = author_slug(name)
            by_author.setdefault(key, [])
            edited.setdefault(key, []).append(number)
            shown.setdefault(key, author_name(name))
    order = lambda s: str(papers[s].meta.get("published", ""))  # noqa: E731
    local_titles = {re.sub(r"[^a-z0-9]+", " ", re.sub(r"^\s*FCJ[- ]?\w+\s+", "", str(d.meta.get("title", ""))).lower()).strip(): s
                    for s, d in papers.items()}
    followed = {}                                   # author slug -> OpenAlex record (reach.py)
    if os.path.isfile(REACH):
        with open(REACH, encoding="utf-8") as fh:
            for name, rec in json.load(fh).get("authors", {}).items():
                followed.setdefault(author_slug(name), rec)

    def credits(key: str) -> str:
        n, e = len(by_author[key]), len(edited.get(key, []))
        bits = ([f"{n} article{'s' if n != 1 else ''}"] if n else []) + \
               ([f"edited {e} issue{'s' if e != 1 else ''}"] if e else [])
        return "; ".join(bits)

    for key, slugs in by_author.items():
        slugs.sort(key=order)
        rows = []
        for s in slugs:
            m = papers[s].meta
            iss = str(m.get("issue", ""))
            rows.append(
                f'<li><span class="id">{_text(str(m.get("fcj_id", "")))}</span>'
                f'<a href="/papers/{_attr(s)}/">{_text(str(m.get("title", s)))}</a>'
                f'<span class="authors">'
                + (f'<a href="/issues/{_attr(iss)}/">{_text(issue_label(iss))}</a>' if iss else "")
                + f' · {_text(str(m.get("published", ""))[:4])}</span></li>')
        ed_rows = [f'<li><span class="id">{_text(issue_label(n))}</span>'
                   f'<a href="/issues/{_attr(n)}/">{_text(themes.get(n, "") or issue_label(n))}</a></li>'
                   for n in edited.get(key, [])]
        person = {"@context": "https://schema.org", "@type": "Person", "name": shown[key],
                  "url": f"https://{CANONICAL_HOST}/authors/{key}/"}
        body = (f'<h1>{_text(shown[key])}</h1>\n<p class="lede">{_text(credits(key))} in The Fibreculture Journal</p>\n'
                + after_journal(followed.get(key), local_titles)
                + (f'<h2 class="sectionhead">Articles</h2>\n<ol class="contents">\n' + "\n".join(rows) + "\n</ol>\n"
                   if rows else "")
                + (f'<h2 class="sectionhead">Issues edited</h2>\n<ol class="contents">\n' + "\n".join(ed_rows) + "\n</ol>"
                   if ed_rows else ""))
        put(f"authors/{key}/index.html",
            shell(shown[key], body,
                  current_issue=None, main_class="wide", **common, canonical=f"/authors/{key}/", current_page="authors",
                  description=f"{shown[key]} in The Fibreculture Journal: {credits(key)}.",
                  head=_json_script(person)))
    surname = lambda k: (shown[k].split()[-1].lower(), shown[k].lower())  # noqa: E731
    letters: dict[str, list[str]] = {}
    for key in sorted(by_author, key=surname):
        first = unicodedata.normalize("NFKD", shown[key].split()[-1][:1]).upper()[:1]
        letters.setdefault(first if first.isalpha() else "#", []).append(key)
    az = " ".join(f'<a href="#az-{k}">{k}</a>' for k in letters)
    lists = "".join(
        f'<h2 class="sectionhead" id="az-{k}">{k}</h2>\n<ul class="authorlist">' + "".join(
            f'<li><a href="/authors/{key}/">{_text(shown[key])}</a>'
            f'<span class="count">{len(by_author[key]) or ""}{" · " if by_author[key] and key in edited else ""}'
            f'{"ed. " + str(len(edited[key])) if key in edited else ""}</span></li>' for key in keys) + "</ul>\n"
        for k, keys in letters.items())
    put("authors/index.html",
        shell("Authors", f"<h1>Authors</h1>\n<p class=\"lede\">{len(by_author)} authors and issue editors, "
              "by surname. The number is articles; “ed.” is issues edited.</p>\n"
              f'<p class="az">{az}</p>\n{lists}',
              current_issue=None, main_class="wide", **common, canonical="/authors/", current_page="authors",
              description="Every author and issue editor of The Fibreculture Journal."))

    # ---- discover (architecture.md "Discover"): reach, library, words, images
    reach = {}
    if os.path.isfile(REACH):
        with open(REACH, encoding="utf-8") as fh:
            reach = json.load(fh)
    rp = reach.get("papers", {})
    def title_of(s):
        return _text(str(papers[s].meta.get("title", s)))
    def year_of(s):
        return str(papers[s].meta.get("published", ""))[:4]
    most = sorted((s for s in rp if s in papers), key=lambda s: -rp[s]["cited_by"])[:20]
    reach_rows = "".join(
        f'<li><a href="/papers/{_attr(s)}/">{title_of(s)}</a>'
        f'<span class="authors">{_text(", ".join(as_list(papers[s].meta.get("authors"))))} · {year_of(s)}</span>'
        f'<span class="count">{rp[s]["cited_by"]}</span>'
        + spark({int(y): v for y, v in rp[s]["by_year"].items() if y.isdigit()}, range(2012, 2026), unit="count")
        + "</li>" for s in most)
    # still read: most citations in the last three full years, against the paper's age
    recent = sorted((s for s in rp if s in papers),
                    key=lambda s: -sum(v for y, v in rp[s]["by_year"].items() if y in ("2022", "2023", "2024")))[:10]
    recent_rows = "".join(
        f'<li><a href="/papers/{_attr(s)}/">{title_of(s)}</a><span class="authors">{year_of(s)} · '
        f'{sum(v for y, v in rp[s]["by_year"].items() if y in ("2022", "2023", "2024"))} citations 2022–24</span></li>'
        for s in recent)
    fields = list(reach.get("citing_fields", {}).items())[:8]
    field_total = sum(v for _, v in reach.get("citing_fields", {}).items()) or 1
    field_rows = "".join(f'<li><span class="bar" style="width:{v / field_total * 100:.1f}%"></span>'
                         f'{_text(k)} <span class="count">{v}</span></li>' for k, v in fields)
    lib = library(papers)
    readers = sorted(lib, key=lambda k: -len(lib[k]["papers"]))[:40]
    def lib_name(k):
        return max(lib[k]["names"].items(), key=lambda kv: kv[1])[0]
    lib_rows = "".join(
        f'<li><details><summary>{_text(lib_name(k))} <span class="count">{len(lib[k]["papers"])}</span></summary>'
        '<ul>' + "".join(f'<li><a href="/papers/{_attr(s)}/">{title_of(s)}</a> <span class="count">{year_of(s)}</span></li>'
                         for s in sorted(lib[k]["papers"], key=year_of)) + "</ul></details></li>"
        for k in readers)
    periods = (("2003–2008", "2003", "2008"), ("2009–2013", "2009", "2013"), ("2014–2019", "2014", "2019"))
    period_cols = "".join(
        f'<div><h3>{lo_hi}</h3><ol>' + "".join(
            f'<li>{_text(lib_name(k))} <span class="count">{n}</span></li>' for n, k in sorted(
                ((sum(1 for s in lib[k]["papers"] if lo <= year_of(s) <= hi), k) for k in lib), reverse=True)[:10])
        + "</ol></div>" for lo_hi, lo, hi in periods)
    words = term_use(papers, load_terms())
    word_rows = "".join(
        f'<tr><th>{_text(t["term"])}</th><td>{spark(t["share"])}</td>'
        f'<td><a href="/papers/{_attr(t["first"])}/">{title_of(t["first"])}</a> '
        f'<span class="count">{year_of(t["first"])} · {t["papers"]} papers</span></td></tr>' for t in words)
    figs = figures(papers, content_dir)
    put("discover/index.html",
        shell("Discover", "<h1>Discover</h1>\n"
              '<p class="az"><a href="#reach">Reach</a> <a href="#library">The journal’s library</a> '
              '<a href="#words">Words arriving</a> <a href="/discover/images/">Images</a> '
              '<a href="/discover/map/">Map</a> <a href="/discover/remix/">Remix</a></p>\n'
              '<h2 class="sectionhead" id="reach">Reach beyond the journal</h2>\n'
              f'<p class="note">Citations of FCJ papers by other works, from OpenAlex ({_text(reach.get("fetched", ""))}; '
              f'{len(rp)} of {len(papers)} papers matched). OpenAlex counts run below Google Scholar’s.</p>\n'
              f'<ol class="contents discover reach">{reach_rows}</ol>\n'
              f'<h3>Still being read</h3><ol class="contents discover">{recent_rows}</ol>\n'
              f'<h3>Who cites the journal</h3><ul class="fields">{field_rows}</ul>\n'
              '<h2 class="sectionhead" id="library">The journal’s library</h2>\n'
              '<p class="note">Whom the journal’s authors cited: the first-named author of every entry in every '
              'reference list, by the number of FCJ papers citing them. Open a name for the papers.</p>\n'
              f'<ol class="library">{lib_rows}</ol>\n'
              f'<div class="periods">{period_cols}</div>\n'
              '<h2 class="sectionhead" id="words">Words arriving</h2>\n'
              '<p class="note">When ideas entered the journal: each bar is a year, its height the share of that '
              'year’s papers using the term; then the first paper to use it.</p>\n'
              f'<table class="words">{word_rows}</table>\n'
              f'<h2 class="sectionhead"><a href="/discover/images/">Images from the journal</a></h2>\n'
              f'<p class="note">{len(figs)} figures from {len({s for s, _ in figs})} papers.</p>',
              current_issue=None, main_class="wide", **common, canonical="/discover/",
              current_page="discover",
              description="Ways into The Fibreculture Journal: its reach, its library, the words it brought "
                          "in, and its images."))
    wall = "".join(f'<a href="/papers/{_attr(s)}/" title="{_attr(str(papers[s].meta.get("title", s)))}">'
                   f'<img src="{_attr(src)}" alt="" loading="lazy" decoding="async"></a>' for s, src in figs)
    put("discover/images/index.html",
        shell("Images from the journal", f'<p class="crumbs"><a href="/discover/">Discover</a></p>'
              f"<h1>Images from the journal</h1>\n<p class=\"note\">{len(figs)} figures. Each opens its paper.</p>\n"
              f'<div class="wall">{wall}</div>',
              current_issue=None, main_class="wide", **common, canonical="/discover/images/",
              current_page="discover", description="The figures of The Fibreculture Journal."))

    # ---- the map and the remix (p5 pages: architecture.md "Discover")
    def asset(name):
        # A changed sketch must never run from a browser's cache: the URL
        # carries a fingerprint of the file's contents.
        import hashlib
        with open(os.path.join(ASSETS, name), "rb") as fh:
            return f"/assets/{name}?v={hashlib.sha256(fh.read()).hexdigest()[:10]}"
    p5 = '<script src="/assets/vendor/p5-2.4.0.min.js"></script>'
    os.makedirs(os.path.join(out_dir, "discover", "map"), exist_ok=True)
    with open(os.path.join(out_dir, "discover", "map", "data.json"), "w", encoding="utf-8") as fh:
        json.dump(map_data(papers, issues, citers, related, themes, load_because()), fh,
                  ensure_ascii=False, separators=(",", ":"))
    put("discover/map/index.html",
        shell("Map of the journal", '<p class="crumbs"><a href="/discover/">Discover</a></p>'
              "<h1>Map of the journal</h1>\n"
              '<p class="note">Every issue round the ring, in order; its papers round it, sized by their length. '
              'Solid lines are citations between papers, faint ones papers that share a vocabulary. Select a paper '
              'to see why it connects, and follow the connections; <strong>Drift</strong> follows them for you. Click an empty space to let go.</p>\n'
              '<div id="map-wrap" class="map-wrap">'
              '<div class="map-bar"><input id="map-find" type="search" placeholder="Find a paper or author" '
              'aria-label="Find a paper or author"> '
              '<label><input type="checkbox" id="show-c" checked> citations</label> '
              '<label><input type="checkbox" id="show-r" checked> related</label> '
              '<button type="button" id="drift">Drift</button> <button type="button" id="full">Full screen</button> '
              '<button type="button" id="whole" hidden>Whole map</button></div>'
              '<div id="map" class="sketch"></div>'
              '<aside id="map-panel" aria-live="polite"><p class="note">Click a paper or an issue. '
              'Its connections, and why each exists, appear here.</p></aside></div>'
              '<noscript><p>The map needs JavaScript. Browse the <a href="/">issues</a> or the '
              '<a href="/discover/images/">images</a>.</p></noscript>'
              f'{p5}<script src="{asset("map.js")}"></script>',
              current_issue=None, main_class="wide", **common, canonical="/discover/map/",
              current_page="discover", description="A map of The Fibreculture Journal: issues, papers and their connections."))
    os.makedirs(os.path.join(out_dir, "discover", "remix"), exist_ok=True)
    with open(os.path.join(out_dir, "discover", "remix", "data.json"), "w", encoding="utf-8") as fh:
        json.dump({"quotes": quotes(papers),
                   "images": [{"src": src, "title": str(papers[s].meta.get("title", s)),
                               "authors": ", ".join(as_list(papers[s].meta.get("authors"))),
                               "url": f"/papers/{s}/"} for s, src in figures(papers, content_dir)]},
                  fh, ensure_ascii=False, separators=(",", ":"))
    put("discover/remix/index.html",
        shell("Remix", '<p class="crumbs"><a href="/discover/">Discover</a></p>'
              "<h1>Remix</h1>\n"
              '<p class="note">The journal\u2019s images and sentences, cut together. Click to hold a frame '
              'and see where everything on it comes from; click a source to read it.</p>\n'
              '<p class="controls"><button type="button" id="full">Full screen</button></p>'
              '<div id="remix" class="sketch"></div>'
              '<noscript><p>The remix needs JavaScript. See the <a href="/discover/images/">images</a>.</p></noscript>'
              f'{p5}<script src="{asset("remix.js")}"></script>',
              current_issue=None, main_class="wide", **common, canonical="/discover/remix/",
              current_page="discover", description="The Fibreculture Journal remixed: its images and sentences."))

    # ---- search (the one page that runs JavaScript; architecture.md "Search")
    # The lists box is shown only if the lists' index answers: the journal must
    # build, serve and search without them, and the box starts unticked.
    search_body = """<h1>Search</h1>
<form id="search-form" role="search" onsubmit="return false"><label for="q" class="visually-hidden">Search the journal</label>
<input id="q" type="search" placeholder="Search the journal" autocomplete="off" autofocus></form>
<p id="lists-option" hidden><label><input type="checkbox" id="with-lists"> Also search the Fibreculture lists</label></p>
<div id="results" aria-live="polite"></div>
<noscript><p>Search needs JavaScript. Browse the <a href="/">issues</a> or the <a href="/authors/">authors</a>.</p></noscript>
<script type="module">
// Results in three groups (Mat, 2026-11-30): papers first, then issues and their
// editorials (where the many thanks to editors and managers are), then, only if
// the box is ticked, the lists. Pagefind's own UI cannot group, so this uses its
// search API. baseUrl "/": the index lives at /search/pagefind/ but its pages are
// site-root paths; the lists' index, at /history/lists/pagefind/, needs no setting.
const LISTS = "/history/lists/pagefind/";
const PAGE = 10;
const groups = [
  {key: "papers", label: "Papers", filters: {type: "Paper"}},
  {key: "issues", label: "Issues and editorials", filters: {type: "Issue"}},
  {key: "lists", label: "From the Fibreculture lists", lists: true},
];
let pf, withLists = false, timer, run = 0;
const $ = (id) => document.getElementById(id);
const esc = (t) => String(t || "").replace(/[&<>"]/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));

async function load() {
  if (pf) { await pf.destroy(); }
  pf = await import("/search/pagefind/pagefind.js");
  await pf.options({baseUrl: "/", excerptLength: 24});
  if (withLists) { await pf.mergeIndex(LISTS); }
}

async function section(g, found, shown) {
  const items = await Promise.all(found.slice(0, shown).map((r) => r.data()));
  return `<section class="group"><h2 class="sectionhead">${g.label} <span class="count">${found.length}</span></h2>`
    + `<ol class="results">` + items.map((d) => `<li><a href="${esc(d.url)}">${esc(d.meta.title)}</a>`
      + (d.meta.authors ? `<span class="authors">${esc(d.meta.authors)}</span>` : "")
      + `<p>${d.excerpt}</p></li>`).join("") + `</ol>`
    + (found.length > shown ? `<button type="button" data-more="${g.key}">More ${g.label.toLowerCase()}</button>` : "")
    + `</section>`;
}

const shown = {};
async function search() {
  const q = $("q").value.trim(), mine = ++run;
  if (!q) { $("results").innerHTML = ""; return; }
  const parts = [];
  for (const g of groups) {
    if (g.lists && !withLists) { continue; }
    const r = await pf.search(q, g.filters ? {filters: g.filters} : {});
    const found = g.lists ? r.results.filter((x) => x.url.startsWith("/history/lists/")) : r.results;
    if (found.length) { parts.push(await section(g, found, shown[g.key] || PAGE)); }
  }
  if (mine !== run) { return; }
  $("results").innerHTML = parts.join("") || `<p>No results for “${esc(q)}”.</p>`;
}

$("q").addEventListener("input", () => { for (const k in shown) delete shown[k]; clearTimeout(timer); timer = setTimeout(search, 250); });
$("results").addEventListener("click", (e) => {
  const k = e.target.dataset && e.target.dataset.more;
  if (k) { shown[k] = (shown[k] || PAGE) + PAGE; search(); }
});
await load();
const q0 = new URLSearchParams(location.search).get("q");
if (q0) { $("q").value = q0; search(); }
fetch(LISTS + "pagefind-entry.json", {method: "HEAD"}).then((r) => {
  if (!r.ok) { return; }
  $("lists-option").hidden = false;
  $("with-lists").addEventListener("change", async (e) => { withLists = e.target.checked; await load(); search(); });
}).catch(() => {});
</script>"""
    put("search/index.html",
        shell("Search", search_body, current_issue=None, main_class="wide", **common,
              canonical="/search/", current_page="search",
              head=""))

    # ---- sitemap, for harvesters that do not read OAI-PMH
    # A static archive cannot serve OAI-PMH, which takes query parameters, so a
    # sitemap is the one machine-readable index of the whole corpus it can
    # offer. Cheap, and it is what Scholar and CORE follow.
    urls = ["/"] + [f"/{slug}/" for slug in pages] + \
           [f"/issues/{n}/" for n in issue_order(issues)] + \
           [f"/papers/{slug}/" for slug in papers] + \
           ["/authors/", "/discover/", "/discover/images/", "/discover/map/", "/discover/remix/"] + [f"/authors/{key}/" for key in sorted(by_author)] + ["/search/"]
    sitemap = ['<?xml version="1.0" encoding="UTF-8"?>',
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for url in urls:
        sitemap.append(f"<url><loc>https://{CANONICAL_HOST}{url}</loc></url>")
    sitemap.append("</urlset>")
    put("sitemap.xml", "\n".join(sitemap) + "\n")
    put("robots.txt", f"User-agent: *\nAllow: /\n"
                      f"Sitemap: https://{CANONICAL_HOST}/sitemap.xml\n")

    # The redirect map ships WITH the site, because whatever serves the site is
    # what has to answer the old URLs. It is built at extract time (it depends
    # on the mirror and the crawl index), so this stage only carries it across.
    for name in ("redirects.json", "redirects.map"):
        source = os.path.join(content_dir, name)
        if os.path.isfile(source):
            shutil.copy2(source, os.path.join(out_dir, name))
            report.pages += 0

    # Stale output is worse than missing output: it still serves. When
    # `paper_dir` changed and FCJ-002 moved from `fcj-002-fcj002/` to
    # `fcj-002/`, the old directory stayed behind and the site published the
    # same article at two URLs — which is the duplication this whole archive
    # exists to clean up. Scoped to `papers/` and `issues/`, whose entire
    # contents this function writes.
    for sub, keep in (("papers", set(papers)), ("issues", set(issues)), ("authors", set(by_author))):
        directory = os.path.join(out_dir, sub)
        if not os.path.isdir(directory):
            continue
        for name in sorted(os.listdir(directory)):
            if name not in keep and os.path.isdir(os.path.join(directory, name)):
                shutil.rmtree(os.path.join(directory, name))
                report.pruned.append(f"{sub}/{name}")

    # Institutional pages publish at the SITE ROOT, so a page withdrawn from
    # `content/pages/` leaves a live directory at a top-level URL that nothing
    # links any more — still indexed, still citable, no longer the archive's.
    #
    # Pruning the root needs an explicit keep list rather than a pattern,
    # because the root also holds `papers/`, `issues/`, `media/`, `offprints/`
    # and `assets/`, and deleting any of those would destroy the site. A
    # directory is removed only if it holds exactly one file, `index.html`:
    # that is the shape this function creates for a page and nothing else.
    protected = {"papers", "issues", "media", "offprints", "assets", "authors", "search", "discover"}
    for name in sorted(os.listdir(out_dir)):
        directory = os.path.join(out_dir, name)
        if (not os.path.isdir(directory) or name in protected
                or name in pages or name.startswith(".")):
            continue
        if os.listdir(directory) == ["index.html"]:
            shutil.rmtree(directory)
            report.pruned.append(f"{name}/")

    _link_media(content_dir, out_dir, report)
    return report


def _copy_tree(src: str, dst: str, report: Report) -> None:
    for dirpath, _dirs, files in os.walk(src):
        for name in files:
            s = os.path.join(dirpath, name)
            d = os.path.join(dst, os.path.relpath(s, src))
            os.makedirs(os.path.dirname(d), exist_ok=True)
            if not os.path.exists(d) or os.path.getmtime(s) > os.path.getmtime(d):
                shutil.copy2(s, d)


def _link_media(content_dir: str, out_dir: str, report: Report) -> None:
    """Hardlink `content/media` into `site/media` rather than copying it.

    The media is 270 MB. Copying it would mean 540 MB on disk for one archive,
    and every rebuild would rewrite it. A hardlink costs nothing, still reads
    as an ordinary file to a web server or an upload, and keeps the two trees
    byte-identical by construction. Falls back to copying where hardlinks are
    unavailable (a different filesystem, or Windows without privileges).
    """
    for sub in ("media", "offprints"):
        _link_tree(os.path.join(content_dir, sub), os.path.join(out_dir, sub), report)


def _link_tree(src_root: str, dst_root: str, report: Report) -> None:
    expected: set[str] = set()
    for dirpath, _dirs, files in os.walk(src_root):
        for name in files:
            s = os.path.join(dirpath, name)
            d = os.path.join(dst_root, os.path.relpath(s, src_root))
            expected.add(d)
            report.media += 1
            report.media_bytes += os.path.getsize(s)
            if os.path.exists(d):
                if os.path.samefile(s, d) or os.path.getsize(s) == os.path.getsize(d):
                    continue
                os.remove(d)
            os.makedirs(os.path.dirname(d), exist_ok=True)
            try:
                os.link(s, d)
                report.hardlinked += 1
            except OSError:
                shutil.copy2(s, d)
    _prune_tree(dst_root, expected, report)


def _prune_tree(dst_root: str, expected: set[str], report: Report) -> None:
    """Remove files in the output tree that `content/` no longer has.

    This function used to only ever ADD. A file dropped from `content/media`
    therefore stayed in `site/media` for good — which is how 52 of the old
    theme's icons survived being excluded from the archive and stayed in the
    tree that actually gets deployed.

    Two refusals, because this deletes from a 270 MB tree:

    - an EMPTY expected set means the source tree is missing or failed to
      build, so there is nothing to compare against and nothing is removed;
    - a deletion of more than half the output means the source is truncated
      rather than the output stale, and the sane reading is that the input is
      wrong. Say so and delete nothing.

    Both prefer leaving a stale file to destroying a good one, because
    `content/` can be rebuilt from the mirror and a half-deleted `site/` under
    a live server cannot be reasoned about.
    """
    if not expected or not os.path.isdir(dst_root):
        return
    stale = []
    for dirpath, _dirs, files in os.walk(dst_root):
        for name in files:
            path = os.path.join(dirpath, name)
            if path not in expected:
                stale.append(path)
    if not stale:
        return
    if len(stale) > len(expected):
        report.notes.append(
            f"{os.path.basename(dst_root)}/: refusing to prune "
            f"{len(stale)} files against only {len(expected)} in content/ — "
            f"the input looks truncated, not the output stale")
        return
    for path in stale:
        os.remove(path)
        report.pruned.append(os.path.relpath(path, os.path.dirname(dst_root)))
    for dirpath, _dirs, _files in os.walk(dst_root, topdown=False):
        if dirpath != dst_root and not os.listdir(dirpath):
            os.rmdir(dirpath)


def _text(s: str) -> str:
    return htmllib.escape(str(s), quote=False)


def _attr(s: str) -> str:
    return htmllib.escape(str(s), quote=True)


def _main() -> None:
    if not os.path.isdir(CONTENT):
        raise SystemExit("content/ does not exist — run build/extract.py first")
    rep = write_site()
    print(f"site/: {rep.pages} pages, {rep.media} media files "
          f"({rep.media_bytes / 1024 / 1024:.0f} MB, {rep.hardlinked} hardlinked)")
    if rep.pruned:
        shown = ", ".join(rep.pruned[:4])
        more = f" and {len(rep.pruned) - 4} more" if len(rep.pruned) > 4 else ""
        print(f"  pruned {len(rep.pruned)} stale file(s): {shown}{more}")
    for note in rep.notes:
        print(f"  NOTE: {note}")
    if not ARCHIVE_REPO:
        print("  NOTE: ARCHIVE_REPO is unset in build/generate.py, so the "
              "footer omits the link to the Markdown archive.")
    print(f"rendered from {CONTENT}")


if __name__ == "__main__":
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    _main()

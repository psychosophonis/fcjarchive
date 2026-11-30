# Implementation status

A human-maintained scratchpad. The real source of truth is the test suite;
this file is just a quick map of where things stand.

```
python3 -m unittest discover -s tests -p 'test_*.py'
```

Build and view:

```
python3 build/extract.py       # mirror + recovered/ -> content/  (~5s, run once)
python3 build/redirects.py     # crawl + mirror -> redirect map  (~30s, run once)
python3 build/audit_spam.py    # mirror -> data/spam-domains.txt  (~3s, run once)
python3 build/audit_content.py # content/ -> a report of furniture residue
python3 build/pdfs.py          # content/ -> content/offprints/  (needs an engine)
python3 build/generate.py      # content/ -> site/               (~1s, every edit)
python3 -m http.server -d site 8000
```

`build/recover.py` is run deliberately and separately: it is the only tool
that touches the network, and the only writer of `recovered/`. Every other
step works offline.

## State at last session close — 30 November 2026

Verify passes: **313 tests, OK**, `check-docs.sh` clean. Everything is
**committed, pushed and deployed**: `main` = `origin/main` = the live server, in
this repo and in `fibreculture-history`. Live at https://fibreculturejournal.org,
the list archive at /history/lists/.

Since 16 November the archive became a usable journal site (Mat: "no longer
strictly an archive: functionality, readability and SEO first"). Each feature
is specified in `architecture.md`; this is only the map:

- Navigation: authors index (editors included; `AUTHOR_ALIASES` in
  generate.py), cited-by trails, related papers (`build/related.py` writes
  `data/related-papers.tsv`), JSON-LD/OpenGraph metadata, "after the journal"
  links.
- Search: Pagefind 1.6.0, pinned (`build/search.py`); journal results grouped
  on top; the list archive's own index merges in, off by default.
- Discover (`/discover/`): reach from OpenAlex (`build/reach.py` writes
  `data/reach.json`; network, run deliberately), the journal's library, words
  arriving (`data/terms.txt`, hand-maintained), images.
- Map (`/discover/map/`, `assets/map.js`) and Remix (`/discover/remix/`,
  `assets/remix.js`): p5.js 2.4.0 vendored, instance mode. Both full-screen
  their own frame. Map: touch-only zoom on phones; click empty map to let go.
  Remix: endless; held quotes timed for reading and sized to fit with credit;
  `#quote=N` links a sentence.
- Home: the acknowledgement of Dr Andrew Murphie in `content/journal.md`
  (`archive_note`), worded by Mat over several rounds. Change only on his word.

Preview locally (journal and list archive together, as the server serves them):

```
python3 build/generate.py && python3 build/preview.py    # http://127.0.0.1:8766/
```

Deploy (only when Mat asks): commit, push, then on the server
`git -C /srv/fcjarchive pull --ff-only && bash /srv/fcjarchive/deploy/setup-server.sh live`
(ssh as `ubuntu`, key `~/Cert/LightsailDefaultKey-ap-southeast-2_2.pem`).
`setup-server.sh` pulls both repos, builds the site and the journal search index,
and reloads Caddy. The lists search index is committed in
`fibreculture-history`, because the 412 MB server runs out of memory building it.
Check afterwards that the live `?v=` script hashes match `site/`.

**Waiting on Mat** (editorial, not technical; no code should move until he answers):

1. ~~The five author aliases~~ — **confirmed 2026-12-01 (Mat): one person
   each.** Where a variant is not an abbreviation, one form is a mistake, so
   the alias folds into the correct one: Matviyenko was reversed to Svitlana
   (her author page moved from `/authors/svetlana-matviyenko/`).
2. `data/terms.txt`: the words tracked on the Discover page.
3. The remix crops and juxtaposes figures under CC BY-NC-ND: is that a
   derivative, and does it need a note or the authors' leave?
4. In `fibreculture-history`: the reader pairings and rejoinders in
   `tools/lists/reader.tsv`, and the 46 proposed matches in
   `tools/lists/people.tsv` (see that repo's IMPLEMENTATION.md).
5. From 16 November, not revisited since: items 2 (the 13 old-domain `.html`
   citations) and 9 (offprint provenance text) below.

To test on a real phone: the map's tap-to-zoom, pinch and "let go", and the
remix in full screen.

## Working

- `build/resolve.py` — URL path on an archived host to a file in the mirror.
- `build/inventory.py` — the manifest, plus `data/known-absent.txt`.
- `build/markdown.py` — HTML to the Markdown dialect and back.
- `build/extract.py` — writes `content/`.
- `build/redirects.py` — every crawled URL that served an article maps.
- `build/audit_spam.py` — discovers 78 injected domains by evidence.
- `build/audit_content.py` — reports platform residue in `content/`; never
  rewrites. It exists because five defects in one session were found by Mat
  reading pages, which does not scale to 274 of them.
- `build/recover.py` — the only tool that touches the network, and the only
  writer of `recovered/`. Refuses non-media content types and truncated
  snapshots, and writes the manifest after every fetch, so an interrupted run
  keeps its provenance.
- `build/pdfs.py` — offprints; converts correctly, cannot render without an engine.
- `build/generate.py` — renders `site/` from `content/` alone.
- `build/related.py` — related papers (TF-IDF, z-scored) to `data/related-papers.tsv`.
- `build/reach.py` — citations from OpenAlex to `data/reach.json` (network; run deliberately).
- `build/search.py` — the pinned Pagefind index, after generate.py.
- `build/serve.py` — the Caddyfile; `build/preview.py` — the local preview.
- `assets/map.js`, `assets/remix.js` — the p5 sketches on the Discover pages.
- `assets/style.css`, `assets/offprint.typ` — the design, hand-edited.

**All seven spec invariants are now satisfied** except the part of 4 that
concerns mesh (permitted `absent`), and invariant 1 is enforced over both
`content/` and `site/`.

## Known incomplete, in priority order

1. **Two off-domain files cannot be recovered.** This was 68 figures in 9 early
   papers, pointing at `journal.fibreculture.org`, the journal's pre-2008
   domain, which the crawl never entered and which now returns 503. They were
   never deliberately dropped: the WordPress migration imported some images per
   page and left others as hand-written absolute URLs to the old host, which
   worked until that host died. `recover.py` has been run and 83 of the 85
   referenced files are in `recovered/`. What the Internet Archive does not
   hold:

   - `issue10/roundtable/roundtable.mov` — no snapshot.
   - `issue7/issue7_BtMW_FC_visualization.pdf` — the snapshot is **truncated at
     source**, 130,710 of 2,280,778 bytes. Refused rather than written out: 6%
     of a PDF is not the PDF, and a file that claims to be a document and will
     not open is worse than the gap it fills. The report says so in those
     terms, because a bare "failed" invites a pointless retry.
2. **13 old-domain URLs are citations, not assets.** `issue1/issue1_barnet.html`
   and the like are references to the journal's own pre-2008 articles, which
   are IN this archive. 11 of 13 map by issue plus surname; `stockwellmuir`
   (two authors) and `kucklich` (an umlaut) do not. ~~Not fixed, because it is
   an editorial decision~~ — **decided 2026-11-27 (Mat: fix all internal
   links)**. Each now points at the archive's copy; only the href changes, the
   author's text stays as printed. The surname match now handles both, and
   particles (`depeuter_dyerwitheford`).
3. **Nothing serves the redirect map.** `redirects.json` exists and every target
   is verified to exist, but a JSON file is not a redirect. It needs a
   CloudFront Function with a KeyValueStore (1,766 rules is past the inline
   limit), or a Caddy/nginx map. A deployment decision, not code.
4. ~~**`ARCHIVE_REPO` is unset**~~ — resolved 2026-11-27: set to
   https://github.com/psychosophonis/fcjarchive, so every page footer links
   back to the Markdown archive.
5. **198 domains on 61 apex-only pages are untestable** by the twin-diff, since
   those pages have no clean copy. None are published; see fcj-problems.md P3.
6. ~~**Transitive supplementary material.**~~ — resolved 2026-11-27: a dynmed
   work is adopted whole when any of its pages is linked, so FCJ-062's
   interactive piece arrives complete.
7. ~~**FCJ-203 and FCJ-212 have no recorded authors**~~ — resolved
   2026-11-27. They are peer-reviewed issue editorials; their posts carry
   `issueeditor` rather than `dccreator`, and that list includes the managing
   editors, who are not authors. Declared in `extract.EDITORIAL_AUTHORS` from
   Mat's account; both now have offprints.
8. **Banners are on by default.** Only 13 of 31 issues have their own; the
   rest share one generic strip, which is not an identity and is not
   extracted. Still undecided whether the 13 should show at all.
9. **The offprint provenance text is unresolved — waiting on Mat.** He asked
   that nothing be added to the journal, and the colophon page, masthead notes
   and corrections record were all removed accordingly. The provenance block in
   the 126 generated offprints was kept and flagged instead of removed, on the
   grounds that it is what stops a generated PDF passing as the publisher's
   version of record. Three parts, to be decided separately: the journal's own
   data line, the warning that the pagination is not the publisher's, and the
   archive's narration of itself. The build date is **already gone** — it baked
   into every file, so a no-op rebuild rewrote all 126, and that was a defect
   regardless of the decision.

## Direction — archiving, not journal management

Mat's aim is a persistent, robust archiving and publishing system; on his view
it supersedes OJS for that purpose, because peer review workflow "is largely
window dressing and most of that happens in the background as journal
management".

That reorders priorities, and it is worth writing down because it decides what
NOT to build. The product is durability, portability and citability: flat
Markdown in git, citation metadata, redirect coverage, offprints, byte-level
fidelity. Submission portals, reviewer assignment and role management are out of
scope — they happen out of band.

And the shape matters as much as the scope. Those capabilities **hang off the
git structure as separate tools** — a suite, not one architecture. See
"The repository is the integration point, not an application" in
`architecture.md`, which is normative.

The current build already has this shape, which is the point: `extract`,
`redirects`, `audit_spam`, `pdfs` and `generate` are five independent programs
communicating through files. Deleting `pdfs.py` costs the offprints and nothing
else. Anything added later takes the same form.

What would move this from archive to publishing system, as separate tools:

| tool | what it would do | already possible because |
|---|---|---|
| issue assembly | take papers in the same front-matter format and write `issues/<n>.md` | the format is specified and `generate.py` reads it blindly |
| DOI registration | read front matter, deposit to Crossref, write the DOI back | `doi` is already a front-matter key, and derived files never get one |
| submission | open a pull request adding a `papers/*.md` | git is the transport; nothing else needs to know |

None is blocked by the current design. None should start before the archive is
live — the remaining gap there is deployment, not code.

## Notes — the things that are easy to get wrong

- **Inputs are read-only.** `fcj-static/`, `fcj-crawl/`, `fcj-kit/`. Invariant 6.
- **`generate.py` must never read the mirror.** That boundary is what stops the
  published text and the published site disagreeing.
- **Identity is the FCJ number from the `<title>` citation, not the slug**, and
  only the `<title>` is searched: a bibliography cites other papers by number.
- **Redirects key on identity, not on the resolved file.** The mirror holds a
  paper at up to three paths and publishes one; a file-keyed map missed 247
  article URLs, including all 214 rules in `fcj-redirects.conf`.
- **Attribution never comes from a slug.** `nineteen…/issue-1-ubiquity` is issue
  19's editorial under a slug reading as issue 1.
- **Paragraph numbers cannot be derived from position**, and come in two markup
  variants. `proofs/markdown-fidelity.py` records the failed first claim.
- **Div balance cannot bound a content region**, and nor can `<table.*?</table>`
  bound a table: FCJ-101 nests a table in a table. Both need balanced scans.
- **Paragraphs are often unclosed**, so terminate on the next block element.
- **`wp-content` is not furniture** — it holds `dynmed`, `pdfs`, `ePubs` too.
- **Images come from the content region; PDFs and ePubs do not.**
- **Every image needs its own block**, or its caption survives only as `alt`.
- **A block can mix list items and plain lines** — keeping only the `- ` lines
  dropped 141 words of references in nine papers.
- **A spam blocklist needs a guard that reads TEXT, not just links.** `chcf.org`
  was flagged because the author cited it as plain text. A false positive makes
  the archive forbid a real source.
- **Pandoc re-reading its own grid tables is quadratic.** Convert a table to
  typst once and splice it as a raw block; the alternative hung a test run.
- **Pink is interaction, mono is apparatus.** The two rules the design rests on.
- **The seven 503 holds should become 301s** on the live site, and the redirect
  map already resolves them. fcj-problems.md P1.
- Measured findings and open questions live in `fcj-problems.md`, not here.

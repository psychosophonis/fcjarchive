#!/usr/bin/env python3
# Fibreculture Journal archive - created by Mathew Wall-Smith. Apache-2.0; see NOTICE.
"""PROVE: does shared vocabulary find a paper's related FCJ papers?

IDEA AT RISK. TF-IDF cosine between papers (z-scored per candidate, the method
that survived for papers -> list conversations in
fibreculture-history/proofs/related-by-topic.py) ranks the FCJ papers a paper
actually cites near the top of its "related" list.

GROUND TRUTH: generate.cited_by, 58 citing -> cited pairs, each checked by FCJ
number or full title. Independent of the method, except that a cited title can
appear in the citing paper's text: so the probe REMOVES every FCJ title and
FCJ-number from all texts before scoring.

KILL: recall@5 over the citation pairs < 0.30 (random: 5/236 = 0.02), or the
hand sample (6 random papers x top 3) mostly unrelated.

Run:  python3 proofs/related-papers.py

RESULT (2026-11-30): SURVIVED. recall@5 = 0.55 (cosine), 0.50 (z-score),
against a kill line of 0.30 and chance at 0.02. Hand sample strong where the
score is high ("A Playful Multitude?" -> "Games of Multitude", "Precarious
Playbour"), weak below z ~ 2.5. Built with z >= 3.0: 183 of 237 papers get
related papers; the rest show none rather than weak ones. Not validated as
precision: citation is one kind of relatedness, and the hand sample is small.
"""
import collections, math, os, random, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "build"))
import generate as G  # noqa: E402

STOP = set("""a about above after again against all am an and any are as at be because been before being below
between both but by can could did do does doing down during each few for from further had has have having he her
here hers him his how i if in into is it its itself just me more most my no nor not now of off on once only or
other our out over own same she should so some such than that the their them then there these they this those
through to too under until up very was we were what when where which while who whom why will with would you your
also one two may might must new like http https www com org net au edu html fibreculture journal fcj""".split())

papers = G.load("papers")
cites = G.cited_by(papers)
truth = [(citing, cited) for cited, cs in cites.items() for citing in cs]
titles = [str(d.meta.get("title", "")).lower() for d in papers.values()]
text = {}
for s, d in papers.items():
    t = d.body.lower()
    for ti in titles:
        if len(ti) > 10:
            t = t.replace(ti, " ")
    text[s] = re.sub(r"\bfcj[- ]?\d{3}\b", " ", t)
words = {s: [w for w in re.findall(r"[a-z][a-z'-]{2,}", t) if w not in STOP] for s, t in text.items()}
df = collections.Counter(w for ws in words.values() for w in set(ws))
N = len(words)


def vec(ws):
    tf = collections.Counter(ws)
    v = {w: (1 + math.log(c)) * math.log(N / df[w]) for w, c in tf.items() if df[w] > 1}
    n = math.sqrt(sum(x * x for x in v.values())) or 1
    return {w: x / n for w, x in v.items()}


V = {s: vec(ws) for s, ws in words.items()}
S = {a: {b: sum(x * V[b].get(w, 0) for w, x in V[a].items()) for b in papers if b != a} for a in papers}
for z_score in (False, True):
    if z_score:
        mean = {b: sum(S[a][b] for a in papers if a != b) / (N - 1) for b in papers}
        sd = {b: math.sqrt(sum((S[a][b] - mean[b]) ** 2 for a in papers if a != b) / (N - 1)) or 1 for b in papers}
        score = lambda a, b: (S[a][b] - mean[b]) / sd[b]  # noqa: E731
    else:
        score = lambda a, b: S[a][b]  # noqa: E731
    ranked = {a: sorted(S[a], key=lambda b: -score(a, b)) for a in papers}
    hits = sum(1 for a, b in truth if b in ranked[a][:5])
    print(f"{'z-score' if z_score else 'cosine '}: recall@5 = {hits}/{len(truth)} = {hits / len(truth):.2f}"
          f"  (kill < 0.30; random 0.02)")

random.seed(2)
print("\nHand sample (z-score), 6 random papers, top 3:")
for a in random.sample(sorted(papers), 6):
    print(f"\n{papers[a].meta.get('title')}")
    for b in ranked[a][:3]:
        print(f"    {score(a, b):4.1f}  {papers[b].meta.get('title')}")

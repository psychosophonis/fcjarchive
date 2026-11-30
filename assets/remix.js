// Fibreculture Journal archive - created by Mathew Wall-Smith. Apache-2.0; see NOTICE.
//
// The remix (architecture.md, "Discover"): the journal as an upbeat collage.
// Mat, 2026-11-30, over several rounds: "quotes and images juxtaposed and
// selectable, full screen"; "less floaty, more cut"; "not Ken Burns … more
// layers"; "fast sequence of grab texts leading to longer hold with larger
// quotes"; "some drifting is fine throughout … vary it up rhythmically".
//
// Panels of the journal's figures, hard-edged, in blend modes; most drift
// slowly, more so during a hold. The show is a chain of SECTIONS, each with its
// own rhythm, so it never settles into one pulse:
//
//   build      quick grabs (one to three words) and panel swaps, in one of
//              four patterns: straight, accelerating, stutter, syncopated
//   hold       one whole sentence set large, held for its reading time,
//              while the panels behind it keep being cut and replaced
//   flash      a shorter hold: a shorter sentence, mid-size
//   breakdown  quiet: one big drifting image and a ticker
//
// Everything is the journal's own: figures unaltered (cropped, scaled, never
// stretched), sentences verbatim. A click holds the frame and lists every
// source on it; click one to read it.
//
// Full screen takes the sketch's own container, never the page; where the
// browser cannot (iPhone Safari), the sketch fills the window.
// Instance mode, like map.js: p5's global names stay p5's.

new p5((p) => {
  const holder = document.getElementById("remix");
  const BEAT = 60000 / 128;
  const PINK = [255, 46, 147];
  let data = null, pool = [], panels = [], texts = [], held = false, sources = [];
  let ground = [0, 0, 0], flash = 0, beat = 0;
  let section = null, nextTick = 0, quote = null, quoteStart = 0;

  const isFull = () => document.fullscreenElement === holder || holder.classList.contains("sketch-fill");
  const dims = () => isFull() ? [window.innerWidth, window.innerHeight]
                              : [holder.clientWidth, Math.round(Math.min(holder.clientWidth * 9 / 16, window.innerHeight * 0.9))];
  // (capped at the window's height: a phone on its side is wider than tall, and
  // a 16:9 frame there ran past the bottom of the screen, credit and all)
  const pick = (a) => a[Math.floor(Math.random() * a.length)];
  const rnd = (a, b) => a + Math.random() * (b - a);

  p.setup = async () => {
    const [w, h] = dims();
    p.createCanvas(w, h).parent(holder);
    p.pixelDensity(1);
    p.frameRate(30);
    p.background(0);                         // black at once, never a white gap while loading
    data = await (await fetch("/discover/remix/data.json")).json();
    await load(3);                           // start on three images; the rest load behind the show
    load(30);
    for (let i = 0; i < 5; i++) { panels.push(panel()); }
    texts = [fragment(), fragment()];
    held = location.hash === "#hold";        // a held frame can be linked (and tested)
    document.getElementById("full").addEventListener("click", toggleFull);
    document.addEventListener("fullscreenchange", resize);
    // #quote=N opens on a hold of sentence N: a quote can be linked, and the
    // longest one checked for fit.
    const asked = location.hash.match(/^#quote=(\d+)$/);
    if (asked && data.quotes[+asked[1]]) { quote = data.quotes[+asked[1]]; begin("hold"); } else { begin("build"); }
  };
  function resize() {
    const [w, h] = dims();
    p.resizeCanvas(w, h);
    panels = panels.map(() => panel());      // re-lay the collage for the new size
  }
  p.windowResized = resize;
  function toggleFull() {
    if (holder.requestFullscreen && document.fullscreenEnabled) {
      document.fullscreenElement ? document.exitFullscreen() : holder.requestFullscreen();
      return;
    }
    holder.classList.toggle("sketch-fill");
    document.getElementById("full").textContent = isFull() ? "Close" : "Full screen";
    const [w, h] = dims(); p.resizeCanvas(w, h);
  }

  // The images on hand: about thirty of the journal's figures at a time. Each
  // new section retires the six oldest and loads new ones not already here,
  // so over a few minutes the show passes through all of them. (It used to
  // fill once and keep the same thirty for good: Mat, "the remix seems to
  // return to the same texts", since held quotes follow the images.)
  let loading = false;
  async function load(n) {
    if (loading) { return; }                 // one loader at a time, or two race past n
    loading = true;
    while (pool.length < n) {
      const have = new Set(pool.map((x) => x.src));
      const fresh = data.images.filter((x) => !have.has(x.src));
      const src = pick(fresh.length ? fresh : data.images);
      try { pool.push({...src, im: await p.loadImage(src.src)}); } catch (e) { /* skip a bad file */ }
    }
    loading = false;
  }

  // Held quotes come off a deck: none is shown twice until four in five of
  // those eligible have been, then the deck is reshuffled.
  const shown = new Set();
  function freshQuote(list) {
    let left = list.filter((q) => !shown.has(q));
    if (left.length < list.length * 0.2) { list.forEach((q) => shown.delete(q)); left = list; }
    const q = pick(left);
    shown.add(q);
    return q;
  }

  // A panel: a rectangle of the screen showing a crop of one figure. Most
  // drift; `big` panels (holds, breakdowns) are larger and drift a little more.
  function panel(big = false) {
    const W = p.width, H = p.height, src = pick(pool);
    const w = W * (big ? rnd(0.5, 0.95) : rnd(0.22, 0.7)), h = H * (big ? rnd(0.55, 1) : rnd(0.25, 0.8));
    const im = src.im, s = Math.max(w / im.width, h / im.height);
    const sw = w / s, sh = h / s;
    const drift = Math.random() < 0.7 ? (big ? 0.5 : 0.25) : 0;
    return {...src, x: rnd(-0.05, 0.95) * W - w / 2, y: rnd(-0.05, 0.95) * H - h / 2, w, h,
            sx: rnd(0, im.width - sw), sy: rnd(0, im.height - sh), sw, sh,
            vx: rnd(-1, 1) * drift, vy: rnd(-1, 1) * drift,
            blend: pick([p.BLEND, p.BLEND, p.SCREEN, p.MULTIPLY, p.DIFFERENCE, p.LIGHTEST]),
            mono: Math.random() < 0.25};
  }

  // A fragment: a few words cut from a sentence, in one of four kinds.
  function fragment(kind = pick(["block", "block", "giant", "side", "ticker"])) {
    const W = p.width, H = p.height, q = pick(data.quotes), words = q.q.split(/\s+/);
    const n = Math.min(words.length, 1 + Math.floor(Math.random() * 3));      // grabs: one to three words
    const at = Math.floor(Math.random() * Math.max(1, words.length - n));
    const size = {block: rnd(0.035, 0.07), giant: rnd(0.11, 0.2), side: rnd(0.04, 0.07), ticker: 0.035}[kind] * W;
    const text = kind === "ticker" ? q.q.toUpperCase() + "   •   " : words.slice(at, at + n).join(" ").toUpperCase();
    return {...q, kind, text, size, x: rnd(0.02, 0.6) * W,
            y: kind === "ticker" ? pick([0.06, 0.88]) * H : rnd(0.08, 0.8) * H,
            pink: Math.random() < 0.35, speed: rnd(3, 7) * (Math.random() < 0.5 ? 1 : -1)};
  }

  // ---- the sections and their rhythms
  const PATTERNS = {
    straight: (k) => BEAT / 2,
    accelerating: (k) => Math.max(BEAT / 4, BEAT * Math.pow(0.86, k)),
    stutter: (k) => (k % 5 === 4 ? BEAT * 1.5 : BEAT / 4),
    syncopated: (k) => (k % 2 ? BEAT * 0.25 : BEAT * 0.75),
  };

  function begin(kind) {
    const now = p.millis();
    if (pool.length >= 24) { pool.splice(0, 6); load(30); }   // rotate the images
    if (kind === "build") {
      const pattern = pick(Object.keys(PATTERNS));
      section = {kind, pattern, k: 0, end: now + (5 + Math.floor(Math.random() * 12)) * BEAT};
      flash = 2;
      if (Math.random() < 0.5) { ground = pick([[0, 0, 0], [0, 0, 0], PINK, [245, 245, 240]]); }
      if (!texts.length) { texts = [fragment(), fragment()]; }
    } else if (kind === "hold" || kind === "flash") {
      // Half the time the sentence comes from a paper whose image is on screen.
      // A flash takes one of the shorter sentences, so it can still be read.
      const long = kind === "hold";
      const fits = long ? data.quotes : data.quotes.filter((q) => q.q.split(/\s+/).length <= 20);
      const near = fits.filter((q) => !shown.has(q) && panels.some((pn) => pn.url === q.url));
      if (!(section === null && quote)) {      // the first section may be a linked quote (#quote=N)
        quote = near.length && Math.random() < 0.5 ? freshQuote(near) : freshQuote(fits.length ? fits : data.quotes);
      }
      quoteStart = now;
      // Reading time, not a beat count: about 150 words a minute plus time to
      // sit with it. 12 words stay ~8 s, 40 words ~19 s. Mat: "the main or full
      // quotes need to give us enough time to read and sit in them".
      const words = quote.q.split(/\s+/).length;
      section = {kind, end: now + (long ? 3000 + words * 400 : 1500 + words * 300)};
      panels = Array.from({length: long ? 3 : 2}, () => panel(true));
      texts = [];
    } else {                                   // breakdown: one big drifting image and a ticker
      section = {kind, end: now + rnd(2500, 4500)};
      panels = [panel(true)];
      texts = [fragment("ticker")];
    }
    nextTick = now;
  }

  function after(kind) {
    if (kind !== "build") { return "build"; }
    const r = Math.random();
    return r < 0.55 ? "hold" : r < 0.82 ? "flash" : "breakdown";
  }

  function onTick() {
    beat++;
    if (section.kind === "build") {
      const swaps = 1 + (Math.random() < 0.5 ? 1 : 0);
      for (let i = 0; i < swaps; i++) { panels[Math.floor(Math.random() * panels.length)] = panel(); }
      if (panels.length < 7 && Math.random() < 0.4) { panels.push(panel()); }
      if (texts.length < 6) { texts.push(fragment()); } else { texts[Math.floor(Math.random() * texts.length)] = fragment(); }
      if (Math.random() < 0.1) { flash = 1; }
      nextTick += PATTERNS[section.pattern](section.k++);
    } else {
      // The quote stays put; behind it the backgrounds keep changing ("backgrounds
      // can change while they do"): every four beats one panel is cut for a new one.
      if (section.kind !== "breakdown" && beat % 4 === 0) {
        panels[Math.floor(Math.random() * panels.length)] = panel(true);
        if (Math.random() < 0.15) { ground = pick([[0, 0, 0], [0, 0, 0], PINK, [245, 245, 240]]); }
      }
      nextTick += BEAT;                       // holds and breakdowns breathe on the beat
    }
    load(30);
  }

  // ---- drawing
  function drawPanels() {
    for (const pn of panels) {
      if (!held) { pn.x += pn.vx; pn.y += pn.vy; }
      p.blendMode(pn.blend);
      if (pn.mono) { p.tint(PINK[0], PINK[1], PINK[2]); }
      p.image(pn.im, pn.x, pn.y, pn.w, pn.h, pn.sx, pn.sy, pn.sw, pn.sh);
      p.noTint();
    }
    p.blendMode(p.BLEND);
  }

  // Lines a text breaks into in a box of width w, wrapping at spaces as p5
  // does, with the current font and size.
  function lineCount(text, w) {
    let lines = 1, line = "";
    for (const word of text.split(/\s+/)) {
      const next = line ? line + " " + word : word;
      if (line && p.textWidth(next) > w) { lines++; line = word; } else { line = next; }
    }
    return lines;
  }

  // The size at which the whole sentence AND its credit fit inside the frame
  // (Mat: "make sure long quotes fit on the page with credit"). Starts from
  // the width-based size and steps down until both blocks fit within 90% of
  // the height. Worked out once per quote and frame size, not every frame.
  let fit = null;
  function fitQuote(large, W, H, boxW) {
    const key = quote.q + "|" + W + "|" + H + "|" + large;
    if (fit && fit.key === key) { return fit; }
    const credit = `${quote.authors} — ${quote.title}`.toUpperCase();
    let size = large ? Math.max(22, Math.min(W / 18, 72)) : Math.max(18, Math.min(W / 28, 44));
    for (;;) {
      const small = Math.max(W < 500 ? 9 : 13, size * 0.3);   // the credit: small, but readable
      p.textFont("IBM Plex Sans"); p.textStyle(p.BOLD); p.textSize(size);
      const lines = lineCount("“" + quote.q + "”", boxW);
      p.textFont("IBM Plex Mono"); p.textStyle(p.NORMAL); p.textSize(small);
      const creditLines = lineCount(credit, boxW);
      const height = lines * size * 1.12 + 22 + creditLines * small * 1.25 + 12;
      if (height <= H * 0.9 || size <= 9) { fit = {key, size, small, lines, credit, height}; return fit; }
      size *= 0.92;
    }
  }

  function drawQuote(large) {
    // One whole sentence, its words arriving over the first second.
    const W = p.width, H = p.height, words = quote.q.split(/\s+/);
    const shown = held ? words.length : Math.min(words.length, Math.ceil((p.millis() - quoteStart) / 1000 * words.length) + 1);
    const text = words.slice(0, shown).join(" ");
    const boxW = W * (large ? 0.78 : 0.6);
    const {size, small, lines, credit, height} = fitQuote(large, W, H, boxW);
    // The flash box sits right of centre but never past the right edge.
    const x = large ? W * 0.07 : Math.min(W * 0.32, W - boxW - 36 - W * 0.03);
    const y = Math.max(H * 0.05 + 18, (H - height) / 2 + 18);
    p.noStroke(); p.fill(0, 200); p.rect(x, y - 18, boxW + 36, height + 18);
    p.textFont("IBM Plex Sans"); p.textStyle(p.BOLD); p.textSize(size); p.textLeading(size * 1.12);
    p.textAlign(p.LEFT, p.TOP);
    p.fill(255); p.text("“" + text + (shown === words.length ? "”" : ""), x + 18, y, boxW);
    p.textFont("IBM Plex Mono"); p.textStyle(p.NORMAL); p.textSize(small); p.textLeading(small * 1.25);
    p.fill(PINK); p.text(credit, x + 18, y + lines * size * 1.12 + 22, boxW);
  }

  function drawTexts() {
    p.textFont("IBM Plex Mono"); p.textStyle(p.BOLD); p.textAlign(p.LEFT, p.TOP);
    for (const t of texts) {
      p.textSize(t.size);
      const tw = p.textWidth(t.text);
      p.push();
      if (t.kind === "ticker") {
        if (!held) { t.x -= t.speed; }
        const x0 = ((t.x % tw) + tw) % tw - tw;
        p.noStroke(); p.fill(t.pink ? PINK : [0]); p.rect(0, t.y - 4, p.width, t.size * 1.25);
        p.fill(t.pink ? 0 : 255);
        for (let x = x0; x < p.width; x += tw) { p.text(t.text, x, t.y); }
      } else if (t.kind === "giant") {
        p.noFill(); p.stroke(t.pink ? PINK : [255]); p.strokeWeight(Math.max(1.5, t.size / 40));
        p.text(t.text, t.x - (held ? 0 : (beat % 2) * 6), t.y, p.width * 0.95 - t.x);
      } else if (t.kind === "side") {
        p.translate(t.x, t.y); p.rotate(-Math.PI / 2);
        p.noStroke(); p.fill(t.pink ? PINK : [255]); p.rect(-6, -4, tw + 12, t.size * 1.2);
        p.fill(0); p.text(t.text, 0, 0);
      } else {
        const w = Math.min(tw, p.width * 0.6), lines = Math.ceil(tw / w);
        p.noStroke(); p.fill(t.pink ? PINK : [0]); p.rect(t.x - 8, t.y - 6, w + 16, lines * t.size * 1.15 + 12);
        p.fill(t.pink ? 0 : 255); p.text(t.text, t.x, t.y, w);
      }
      p.pop();
    }
  }

  function showSources() {
    // Every panel and fragment on screen, once each: one line per source.
    sources = [];
    const seen = new Set(), items = [];
    const said = quote && (section.kind === "hold" || section.kind === "flash")
      ? [{label: "TEXT", ...quote}] : texts.map((t) => ({label: "TEXT", ...t}));
    for (const s of [...said, ...panels.map((x) => ({label: "IMAGE", ...x}))]) {
      if (!seen.has(s.label + s.url)) { seen.add(s.label + s.url); items.push(s); }
    }
    p.textFont("IBM Plex Sans"); p.textSize(14); p.textAlign(p.LEFT, p.CENTER);
    const maxW = p.width - 40, tail = "  →", cut = "…  →";
    let y = 16;
    for (const s of items.slice(0, Math.floor((p.height - 32) / 36))) {
      p.textStyle(p.BOLD); const lw = p.textWidth(s.label) + 12; p.textStyle(p.NORMAL);
      // Shorten the TEXT, then add the ending once. (An earlier version cut four
      // characters and added four back, looped for ever on a long title, and
      // froze the page: "clicking on the remix seems to kill it".)
      let base = `${s.title} — ${s.authors}`, line = base + tail;
      while (base.length > 4 && lw + p.textWidth(line) + 24 > maxW) { base = base.slice(0, -2); line = base + cut; }
      const w = lw + p.textWidth(line) + 24;
      p.noStroke(); p.fill(255); p.rect(16, y, w, 30);
      p.fill(PINK); p.textStyle(p.BOLD); p.text(s.label, 28, y + 15);
      p.fill(0); p.textStyle(p.NORMAL); p.text(line, 28 + lw, y + 15);
      sources.push({x: 16, y, w, h: 30, url: s.url});
      y += 36;
    }
  }

  p.draw = () => {
    if (!section) { p.background(0); return; }
    const now = p.millis();
    if (!held) {
      if (now >= section.end) { begin(after(section.kind)); }
      while (nextTick <= now) { onTick(); }
    }
    p.background(...ground);
    drawPanels();
    if (section.kind === "hold") { drawQuote(true); }
    else if (section.kind === "flash") { drawQuote(false); }
    else { drawTexts(); }
    if (flash > 0 && !held) { p.noStroke(); p.fill(flash % 2 ? 255 : PINK); p.rect(0, 0, p.width, p.height); flash--; }
    if (held) { showSources(); }
  };

  p.mousePressed = () => {
    if (!section || p.mouseX < 0 || p.mouseY < 0 || p.mouseX > p.width || p.mouseY > p.height) { return; }
    if (held) {
      const hit = sources.find((s) => p.mouseX >= s.x && p.mouseX <= s.x + s.w && p.mouseY >= s.y && p.mouseY <= s.y + s.h);
      if (hit) { window.location.href = hit.url; return; }
    }
    held = !held;
    if (!held) {                                // resume where the clock now is: no burst of missed ticks
      const pause = p.millis() - heldAt;
      section.end += pause; nextTick += pause; quoteStart += pause;
    } else { heldAt = p.millis(); }
  };
  let heldAt = 0;

  p.keyPressed = () => { if (p.key === "f") { toggleFull(); } };
}, document.getElementById("remix"));

// Fibreculture Journal archive - created by Mathew Wall-Smith. Apache-2.0; see NOTICE.
//
// The remix (architecture.md, "Discover"): the journal as an upbeat collage.
// Mat, 2026-11-30, three rounds: "quotes and images juxtaposed and selectable,
// full screen"; "less floaty, more cut"; "no options … not Ken Burns … more
// layers and juxtapositions … upbeat".
//
// No panning or zooming. Up to seven of the journal's figures sit as hard-edged
// panels in blend modes; on every beat (128 bpm, fixed) one or two are swapped,
// so the collage never stops changing and never cuts to black. Fragments of
// sentences from several papers at once: solid blocks, outlined giants, type
// turned on its side, and ticker lines running across. Every eighth beat a
// drop: a flash and half the panels replaced.
//
// Everything is the journal's own: figures unaltered (cropped to a panel, not
// stretched), sentences verbatim. A click holds the frame and lists the source
// of every panel and fragment on screen; click one to read it.
//
// Full screen takes the sketch's own container, never the page.
// Instance mode, like map.js: p5's global names stay p5's.

new p5((p) => {
  const holder = document.getElementById("remix");
  const BEAT = 60000 / 128;
  const PINK = [255, 46, 147];
  let data = null, pool = [], panels = [], texts = [], beat = 0, last = 0, held = false, sources = [];
  let ground = [0, 0, 0], flash = 0;
  // The rhythm (Mat: "fast sequence of grab texts leading to longer hold with
  // larger quotes"): a BUILD of quick grabs, then a HOLD on one whole sentence.
  let phase = "build", phaseEnd = 0, tick = BEAT / 2, focusQuote = null, holdStart = 0;

  // Full screen where the browser allows it; else (iPhone Safari) fill the window.
  const isFull = () => document.fullscreenElement === holder || holder.classList.contains("sketch-fill");
  const dims = () => isFull() ? [window.innerWidth, window.innerHeight]
                              : [holder.clientWidth, Math.round(holder.clientWidth * 9 / 16)];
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
    for (let i = 0; i < 3; i++) { texts.push(fragment()); }
    held = location.hash === "#hold";        // a held frame can be linked (and tested)
    document.getElementById("full").addEventListener("click", toggleFull);
    document.addEventListener("fullscreenchange", resize);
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

  async function load(n) {
    while (pool.length < n) {
      const src = pick(data.images);
      try { pool.push({...src, im: await p.loadImage(src.src)}); } catch (e) { /* skip a bad file */ }
    }
  }

  // A panel: a rectangle of the screen showing a crop of one figure.
  function panel() {
    const W = p.width, H = p.height, src = pick(pool);
    const w = W * rnd(0.22, 0.7), h = H * rnd(0.25, 0.8);
    const im = src.im, s = Math.max(w / im.width, h / im.height);
    const sw = w / s, sh = h / s;
    return {...src, x: rnd(-0.05, 0.95) * W - w / 2, y: rnd(-0.05, 0.95) * H - h / 2, w, h,
            sx: rnd(0, im.width - sw), sy: rnd(0, im.height - sh), sw, sh,
            blend: pick([p.BLEND, p.BLEND, p.SCREEN, p.MULTIPLY, p.DIFFERENCE, p.LIGHTEST]),
            mono: Math.random() < 0.25};
  }

  // A fragment: a few words cut from a sentence, in one of four kinds.
  function fragment() {
    const W = p.width, H = p.height, q = pick(data.quotes), words = q.q.split(/\s+/);
    const n = Math.min(words.length, 1 + Math.floor(Math.random() * 3));      // grabs: one to three words
    const at = Math.floor(Math.random() * Math.max(1, words.length - n));
    const kind = pick(["block", "block", "giant", "side", "ticker"]);
    const size = {block: rnd(0.035, 0.07), giant: rnd(0.11, 0.2), side: rnd(0.04, 0.07), ticker: 0.035}[kind] * W;
    const text = kind === "ticker" ? q.q.toUpperCase() + "   •   " : words.slice(at, at + n).join(" ").toUpperCase();
    return {...q, kind, text, size, x: rnd(0.02, 0.6) * W,
            y: kind === "ticker" ? pick([0.06, 0.88]) * H : rnd(0.08, 0.8) * H,
            pink: Math.random() < 0.35, speed: rnd(3, 7) * (Math.random() < 0.5 ? 1 : -1)};
  }

  function startBuild() {
    phase = "build";
    const beats = 6 + Math.floor(Math.random() * 15);
    tick = BEAT / (Math.random() < 0.35 ? 4 : 2);              // half or quarter beats: the speed varies
    phaseEnd = p.millis() + beats * BEAT;
    flash = 2;
    if (Math.random() < 0.5) { ground = pick([[0, 0, 0], [0, 0, 0], PINK, [245, 245, 240]]); }
  }

  function startHold() {
    phase = "hold";
    // Half the time the sentence comes from a paper whose image is on screen.
    const near = data.quotes.filter((q) => panels.some((pn) => pn.url === q.url));
    focusQuote = near.length && Math.random() < 0.5 ? pick(near) : pick(data.quotes);
    const words = focusQuote.q.split(/\s+/).length;
    holdStart = p.millis();
    phaseEnd = holdStart + Math.min(9000, Math.max(3500, words * 330));
    panels = [panel(), panel(), panel()].map((pn) => ({...pn, w: pn.w * 1.3, h: pn.h * 1.3}));
    texts = [];
  }

  function onTick() {
    beat++;
    if (phase === "build") {
      const swaps = 1 + (Math.random() < 0.5 ? 1 : 0);
      for (let i = 0; i < swaps; i++) { panels[Math.floor(Math.random() * panels.length)] = panel(); }
      if (panels.length < 7 && Math.random() < 0.4) { panels.push(panel()); }
      if (texts.length < 6) { texts.push(fragment()); } else { texts[Math.floor(Math.random() * texts.length)] = fragment(); }
      if (Math.random() < 0.12) { flash = 1; }
      if (p.millis() >= phaseEnd) { startHold(); }
    } else if (p.millis() >= phaseEnd) {
      startBuild();
      texts = [fragment(), fragment()];
    }
    if (pool.length > 40) { pool.splice(0, 8); }
    load(30);
  }

  function drawHold() {
    // One whole sentence, large, its words arriving over the first second.
    const W = p.width, H = p.height, words = focusQuote.q.split(/\s+/);
    const shown = held ? words.length : Math.min(words.length, Math.ceil((p.millis() - holdStart) / 1000 * words.length) + 1);
    const text = words.slice(0, shown).join(" ");
    const size = Math.max(22, Math.min(W / 18, 72)), boxW = W * 0.78;
    p.textFont("IBM Plex Sans"); p.textStyle(p.BOLD); p.textSize(size); p.textLeading(size * 1.12);
    p.textAlign(p.LEFT, p.TOP);
    const lines = Math.ceil(p.textWidth(focusQuote.q) / boxW) + 1;
    const y = Math.max(H * 0.08, (H - lines * size * 1.12) / 2);
    p.noStroke(); p.fill(0, 200); p.rect(W * 0.07, y - 18, boxW + 36, lines * size * 1.12 + 30);
    p.fill(255); p.text("\u201C" + text + (shown === words.length ? "\u201D" : ""), W * 0.07 + 18, y, boxW);
    p.textFont("IBM Plex Mono"); p.textStyle(p.NORMAL); p.textSize(Math.max(12, size * 0.28));
    p.fill(PINK); p.text(`${focusQuote.authors} \u2014 ${focusQuote.title}`.toUpperCase(), W * 0.07 + 18,
                         y + lines * size * 1.12 + 22, boxW);
  }

  function drawPanels() {
    for (const pn of panels) {
      p.blendMode(pn.blend);
      if (pn.mono) { p.tint(PINK[0], PINK[1], PINK[2]); }
      p.image(pn.im, pn.x, pn.y, pn.w, pn.h, pn.sx, pn.sy, pn.sw, pn.sh);
      p.noTint();
    }
    p.blendMode(p.BLEND);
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
    const said = phase === "hold" && focusQuote ? [{label: "TEXT", ...focusQuote}] : texts.map((t) => ({label: "TEXT", ...t}));
    for (const s of [...said, ...panels.map((x) => ({label: "IMAGE", ...x}))]) {
      if (!seen.has(s.label + s.url)) { seen.add(s.label + s.url); items.push(s); }
    }
    p.textFont("IBM Plex Sans"); p.textSize(14); p.textAlign(p.LEFT, p.CENTER);
    const maxW = p.width - 40;
    let y = 16;
    for (const s of items.slice(0, Math.floor((p.height - 32) / 36))) {
      p.textStyle(p.BOLD); const lw = p.textWidth(s.label) + 12; p.textStyle(p.NORMAL);
      let line = `${s.title} — ${s.authors}  →`;
      while (line.length > 8 && lw + p.textWidth(line) + 24 > maxW) { line = line.slice(0, -4) + "…  →"; }
      const w = lw + p.textWidth(line) + 24;
      p.noStroke(); p.fill(255); p.rect(16, y, w, 30);
      p.fill(PINK); p.textStyle(p.BOLD); p.text(s.label, 28, y + 15);
      p.fill(0); p.textStyle(p.NORMAL); p.text(line, 28 + lw, y + 15);
      sources.push({x: 16, y, w, h: 30, url: s.url});
      y += 36;
    }
  }

  p.draw = () => {
    if (!panels.length) { p.background(0); return; }
    if (!phaseEnd) { startBuild(); }
    const period = phase === "build" ? tick : BEAT;
    if (!held && p.millis() - last >= period) { last = p.millis(); onTick(); }
    p.background(...ground);
    drawPanels();
    if (phase === "hold") { drawHold(); } else { drawTexts(); }
    if (flash > 0 && !held) { p.noStroke(); p.fill(flash % 2 ? 255 : PINK); p.rect(0, 0, p.width, p.height); flash--; }
    if (held) { showSources(); }
  };

  p.mousePressed = () => {
    if (!panels.length || p.mouseX < 0 || p.mouseY < 0 || p.mouseX > p.width || p.mouseY > p.height) { return; }
    if (held) {
      const hit = sources.find((s) => p.mouseX >= s.x && p.mouseX <= s.x + s.w && p.mouseY >= s.y && p.mouseY <= s.y + s.h);
      if (hit) { window.location.href = hit.url; return; }
    }
    held = !held;
  };

  p.keyPressed = () => { if (p.key === "f") { toggleFull(); } };
}, document.getElementById("remix"));

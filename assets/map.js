// Fibreculture Journal archive - created by Mathew Wall-Smith. Apache-2.0; see NOTICE.
//
// The map of the journal (architecture.md, "Discover").
//
// After a Processing sketch Mat made years ago, now lost: every issue a
// circle sized by its words, its papers round it sized by theirs, and the
// connections between papers drawn across the middle, translucent fills in
// Processing's manner. Then (Mat, 2026-11-30) "how can we make it navigable
// and the connections it makes explorable?":
//
//   select   click a paper or an issue: the panel beside the map explains it;
//            click empty map to let go of the selection and the trail
//   reasons  each connection says why it exists: a citation shows the sentence
//            in which one paper cites the other; a related pair, the words
//            the two share most distinctively (build/related.py)
//   follow   click a connection in the panel and the map glides to it; the
//            trail of where you have been lets you step back
//   find     type a title or name: matching papers light up; Enter goes there
//   filter   citations, related pairs, or both
//   drift    the selection follows the connections by itself
//
// Instance mode: p5 2.x defines `step` and `curve` globally, and the first
// version of this file died on that clash.

new p5((p) => {
  const wrap = document.getElementById("map-wrap");
  const holder = document.getElementById("map");
  const panel = document.getElementById("map-panel");
  const bar = wrap.querySelector(".map-bar");
  let data = null, nodes = [], issues = [], links = [];
  let selected = null, hovered = null, trail = [], matches = null;
  let show = {c: true, r: true}, drift = false, driftClock = 0;
  // The whole journal in view. On touch screens only (Mat: "autozoom on the
  // section touched and then zoom in/out … only on mobile") the view can zoom:
  // `goal` is where it is gliding to.
  let view = {s: 1, x: 0, y: 0}, goal = null;
  let ink, paper, hot, grey;

  const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim() || "#888";
  const esc = (t) => String(t || "").replace(/[&<>"]/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
  // Full screen where the browser allows it; else (iPhone Safari allows it only
  // for video) the map fills the window, with a close button.
  const isFull = () => document.fullscreenElement === wrap || wrap.classList.contains("sketch-fill");
  function toggleFull() {
    if (wrap.requestFullscreen && document.fullscreenEnabled) {
      document.fullscreenElement ? document.exitFullscreen() : wrap.requestFullscreen();
    } else {
      wrap.classList.toggle("sketch-fill");
      document.getElementById("full").textContent = isFull() ? "Close" : "Full screen";
      resize();
    }
  }
  const dims = () => {
    const w = holder.clientWidth;
    return [w, isFull() ? window.innerHeight - bar.offsetHeight : Math.min(window.innerHeight * 0.8, w)];
  };
  // A new colour every time, from a CSS string: in p5 2.x color(c) can return
  // the SAME object, so setAlpha on it faded the shared ink for every later
  // draw (the issue numbers went pale). Base colours stay plain strings.
  const coarse = window.matchMedia("(pointer: coarse)").matches;   // touch screens
  const alpha = (c, a) => { const k = p.color(c); k.setAlpha(a); return k; };
  // Colour by issue, for JUXTAPOSITION (Mat, 2026-11-30: "I prefer
  // juxtaposition … the years don't say much"): six hues cycled round the ring
  // in an order that passed the colour-blind checks, so every issue differs
  // from both neighbours. Colour names nothing here (the ring's numbers do);
  // it only separates neighbours. 31 issues: the last would repeat the first,
  // which it meets at the top, so it takes the palette's red, also checked
  // (validate_palette, 2026-11-30, light and dark).
  const LIGHT = ["#2a78d6", "#eda100", "#1baf7a", "#eb6834", "#6250d6", "#008300"], LIGHT_RED = "#e34948";
  const DARK = ["#3987e5", "#c98500", "#199e70", "#d95926", "#9085e9", "#0ca30c"], DARK_RED = "#e66767";
  let hues = LIGHT, red = LIGHT_RED;
  const hueOf = (k, n) => (k === n - 1 && k % hues.length === 0 && n > 1) ? red : hues[k % hues.length];

  p.setup = async () => {
    const [w, h] = dims();
    p.createCanvas(w, h).parent(holder);
    p.textFont("IBM Plex Sans");
    ink = css("--ink"); paper = css("--paper"); hot = css("--hot"); grey = css("--grey-3");
    const dark = p.lightness(p.color(paper)) < 50;                    // the dark-mode steps on a dark page
    hues = dark ? DARK : LIGHT; red = dark ? DARK_RED : LIGHT_RED;
    data = await (await fetch("/discover/map/data.json")).json();
    layout();
    wire();
  };

  function resize() { const [w, h] = dims(); p.resizeCanvas(w, h); if (data) { layout(); } }
  p.windowResized = resize;

  function layout() {
    const maxIssue = Math.max(...data.issues.map((i) => i.words));
    // Room for the biggest issue disc and its number outside the ring: on a
    // phone 34% of the width put the outer numbers off the canvas.
    const cx = p.width / 2, cy = p.height / 2;
    const ring = Math.min(Math.min(p.width, p.height) * 0.34, Math.min(p.width, p.height) / 2 - 36 - 46);
    const maxPaper = Math.max(...data.papers.map((x) => x.words));
    issues = data.issues.map((iss, k) => {
      const a = -Math.PI / 2 + (2 * Math.PI * k) / data.issues.length;
      const labelAt = ring + 6 + 30 * Math.sqrt(iss.words / maxIssue) + 30;
      return {...iss, kind: "issue", hue: hueOf(k, data.issues.length), a,
              lx: cx + labelAt * Math.cos(a), ly: cy + labelAt * Math.sin(a), x: cx + ring * Math.cos(a), y: cy + ring * Math.sin(a),
              r: 6 + 30 * Math.sqrt(iss.words / maxIssue), papers: []};
    });
    // On a small screen the ring is small: shrink the circles with it, or the
    // papers pile on each other (Mat: "too condensed" on a phone).
    const small = Math.max(0.55, Math.min(1, ring / 230));
    const byIssue = new Map(issues.map((i) => [i.n, i]));
    const counts = new Map(), seen = new Map();
    data.papers.forEach((x) => counts.set(x.issue, (counts.get(x.issue) || 0) + 1));
    nodes = data.papers.map((x, i) => {
      const iss = byIssue.get(x.issue) || issues[0];
      const k = seen.get(x.issue) || 0; seen.set(x.issue, k + 1);
      const a = iss.a + Math.PI + (2 * Math.PI * (k + 0.5)) / (counts.get(x.issue) || 1);
      const orbit = iss.r + 10 + (k % 2) * 9;
      const n = {...x, kind: "paper", i, iss, hue: iss.hue, x: iss.x + orbit * Math.cos(a), y: iss.y + orbit * Math.sin(a),
                 r: (2.5 + 9 * Math.sqrt(x.words / maxPaper)) * small};
      iss.papers.push(n);
      return n;
    });
    // [a, b, kind, why]: for a citation, a cites b
    links = data.links.map(([a, b, kind, why]) => ({a: nodes[a], b: nodes[b], kind, why}));
    // A resize rebuilds every circle: everything that points at one must point
    // at its new self, or the old trail is drawn at the old size for ever
    // (Mat: "on resize the links get stuck at the original size").
    const renew = (t) => (t.kind === "paper" ? nodes[t.i] : issues.find((s) => s.n === t.n));
    if (selected) { selected = renew(selected); }
    trail = trail.map(renew).filter(Boolean);
    hovered = null;
    view = {s: 1, x: 0, y: 0}; goal = null;    // the old zoom no longer fits the new map
  }

  const visible = (l) => show[l.kind];
  const linksOf = (n) => links.filter((l) => visible(l) && (l.a === n || l.b === n));
  const other = (l, n) => (l.a === n ? l.b : l.a);

  // ---- the view: world <-> screen
  const toWorld = (sx, sy) => [(sx - view.x) / view.s, (sy - view.y) / view.s];


  function chord(a, b, weight, col) {
    p.stroke(col); p.strokeWeight(weight / view.s); p.noFill();
    const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
    const cx = p.lerp(mx, p.width / 2, 0.45), cy = p.lerp(my, p.height / 2, 0.45);
    p.bezier(a.x, a.y, cx, cy, cx, cy, b.x, b.y);
  }

  p.draw = () => {
    p.background(paper);
    if (!data) { return; }
    if (drift && p.millis() - driftClock > 3200) { driftStep(); }
    if (goal) {
      for (const k of ["s", "x", "y"]) { view[k] = p.lerp(view[k], goal[k], 0.2); }
      if (Math.abs(view.s - goal.s) < 0.003 && Math.abs(view.x - goal.x) < 0.5 && Math.abs(view.y - goal.y) < 0.5) {
        view = {...goal}; goal = null;
      }
    }
    if (coarse) {                               // gestures belong to the map only while zoomed
      const zoomed = view.s > 1.02 || (goal && goal.s > 1.02);
      // On the canvas itself, where the finger lands: set only on its container,
      // the browser still took a pinch as page zoom (pointercancel; tested).
      holder.style.touchAction = holder.querySelector("canvas").style.touchAction = zoomed ? "none" : "pan-y";
      document.getElementById("whole").hidden = !zoomed;
      holder.dataset.zoom = view.s.toFixed(2);  // the current zoom, readable from outside (tests)
    }
    p.push();
    p.translate(view.x, view.y); p.scale(view.s);
    const focus = hovered || selected;
    const near = new Set();
    if (focus && focus.kind === "paper") { linksOf(focus).forEach((l) => near.add(other(l, focus))); }
    if (focus && focus.kind === "issue") { focus.papers.forEach((n) => near.add(n)); }
    for (const l of links) {
      if (!visible(l)) { continue; }
      const lit = focus && focus.kind === "paper" && (l.a === focus || l.b === focus);
      chord(l.a, l.b, lit ? 1.8 : (l.kind === "c" ? 0.9 : 0.5),
            alpha(lit ? hot : ink, lit ? 220 : (l.kind === "c" ? 80 : 26) * (focus ? 0.35 : 1)));
    }
    for (let i = 1; i < trail.length; i++) {
      if (trail[i].kind === "paper" && trail[i - 1].kind === "paper") {
        chord(trail[i - 1], trail[i], 2.6, alpha(hot, 70 + (185 * i) / trail.length));
      }
    }
    p.noStroke();
    for (const iss of issues) {
      p.fill(alpha(iss.hue, iss === focus ? 90 : 40));
      p.circle(iss.x, iss.y, iss.r * 2);
    }
    for (const n of nodes) {
      const lit = n === focus || near.has(n);
      const found = matches && matches.has(n);
      p.noStroke();
      p.fill(alpha(n.hue, lit || found ? 235 : (focus || matches ? 40 : 150)));
      p.circle(n.x, n.y, n.r * 2);
      if (lit || found) { p.noFill(); p.stroke(ink); p.strokeWeight(1.2); p.circle(n.x, n.y, n.r * 2 + 2); }
      if (n === selected) { p.noFill(); p.stroke(hot); p.strokeWeight(2); p.circle(n.x, n.y, n.r * 2 + 9); }
    }
    p.noStroke();
    // Issue numbers round the outside: also the way to select an issue (Mat:
    // "so you aren't reliant on finding a space where the issue is selectable").
    p.textAlign(p.CENTER, p.CENTER);
    for (const iss of issues) {
      const on = iss === focus || iss === hovered;
      if (on) { p.noStroke(); p.fill(alpha(iss.hue, 60)); p.circle(iss.lx, iss.ly, 22); }
      p.fill(on ? ink : grey); p.textStyle(on ? p.BOLD : p.NORMAL); p.textSize((on ? 12 : 10) / Math.sqrt(view.s));
      p.text(iss.label, iss.lx, iss.ly);
    }
    p.textStyle(p.NORMAL);
    p.pop();
    if (hovered && hovered !== selected) { tip(hovered); }
  };

  function tip(n) {
    const top = n.kind === "paper" ? n.title : `Issue ${n.label}${n.theme ? ": " + n.theme : ""}`;
    const sub = n.kind === "paper" ? `${n.authors} · ${n.year}` : `${n.papers.length} papers · ${n.year}`;
    p.textAlign(p.LEFT, p.TOP); p.textSize(13);
    const w = Math.min(p.width - 24, Math.max(p.textWidth(top), p.textWidth(sub)) + 22);
    p.noStroke(); p.fill(alpha(paper, 235)); p.rect(12, 12, w, 46, 2);
    p.fill(ink); p.textStyle(p.BOLD); p.text(top, 22, 18, w - 20, 20);
    p.textStyle(p.NORMAL); p.fill(grey); p.textSize(11); p.text(sub, 22, 38, w - 20, 16);
  }

  function itemAt(sx, sy) {
    const [x, y] = toWorld(sx, sy);
    // An issue's number first (a generous 14px target): papers never steal it.
    const label = issues.find((iss) => Math.hypot(x - iss.lx, y - iss.ly) < 14);
    if (label) { return label; }
    let best = null, bestD = (coarse ? 18 : 10) / view.s;      // a fingertip needs a bigger target
    for (const n of nodes) {
      const d = Math.hypot(x - n.x, y - n.y) - n.r;
      if (d < bestD) { best = n; bestD = d; }
    }
    if (best) { return best; }
    return issues.find((iss) => Math.hypot(x - iss.x, y - iss.y) < iss.r) || null;
  }

  // ---- selecting, and the panel
  // Zoom so that world point (wx, wy) sits at screen point (sx, sy); keep the
  // ring from sliding off the canvas.
  function zoomTo(s, wx, wy, sx = p.width / 2, sy = p.height / 2) {
    s = Math.min(6, Math.max(1, s));
    let x = sx - wx * s, y = sy - wy * s;
    x = Math.min(0, Math.max(p.width - p.width * s, x));
    y = Math.min(0, Math.max(p.height - p.height * s, y));
    return {s, x, y};
  }

  function select(item, from) {
    selected = item;
    if (coarse && item && view.s > 1.02) { goal = zoomTo(view.s, item.x, item.y); }   // recentre when zoomed
    if (item && from !== "trail") {
      if (trail[trail.length - 1] !== item) { trail.push(item); }
      if (trail.length > 15) { trail.shift(); }
    }
    render();
  }

  function paperRef(n, extra = "") {
    return `<button type="button" class="go" data-paper="${n.i}"><span class="t">${esc(n.title)}</span>`
      + `<span class="by">${esc(n.authors)} · ${esc(n.year)}</span></button>${extra}`;
  }

  function render() {
    const path = trail.length > 1 ? `<p class="trail">${trail.map((t, k) =>
      `<button type="button" class="crumb" data-trail="${k}">${esc(t.kind === "paper" ? t.title : "Issue " + t.label)}</button>`)
      .join(" → ")}</p>` : "";
    if (!selected) { panel.innerHTML = path + '<p class="note">Click a paper or an issue.</p>'; return; }
    if (selected.kind === "issue") {
      const s = selected;
      panel.innerHTML = path + `<p class="kind">Issue ${esc(s.label)} · ${esc(s.year)}</p><h2>${esc(s.theme || "Issue " + s.label)}</h2>`
        + `<p><a href="${esc(s.url)}">Read the issue →</a></p><h3>${s.papers.length} papers</h3><ol>`
        + s.papers.map((n) => `<li>${paperRef(n)}</li>`).join("") + "</ol>";
      return;
    }
    const n = selected;
    const ls = linksOf(n);
    const cites = ls.filter((l) => l.kind === "c" && l.a === n);
    const citedBy = ls.filter((l) => l.kind === "c" && l.b === n);
    const rel = ls.filter((l) => l.kind === "r");
    const group = (title, list, why) => list.length ? `<h3>${title} <span class="count">${list.length}</span></h3><ul>`
      + list.map((l) => `<li>${paperRef(other(l, n), why(l))}</li>`).join("") + "</ul>" : "";
    panel.innerHTML = path
      + `<p class="kind">Issue ${esc(n.iss.label)} · ${esc(n.year)}</p><h2>${esc(n.title)}</h2>`
      + `<p class="by">${esc(n.authors)}</p>`
      + (n.opening ? `<p class="opening">${esc(n.opening)}${n.opening.length >= 280 ? "…" : ""}</p>` : "")
      + `<p><a href="${esc(n.url)}">Read the paper →</a></p>`
      + group("Cites", cites, (l) => l.why ? `<blockquote>${esc(l.why)}</blockquote>` : "")
      + group("Cited by", citedBy, (l) => l.why ? `<blockquote>${esc(l.why)}</blockquote>` : "")
      + group("Related", rel, (l) => l.why ? `<p class="why">shared: ${esc(l.why)}</p>` : "")
      + (ls.length ? "" : '<p class="note">No connections shown with the current filters.</p>');
  }

  function wire() {
    panel.addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (!b) { return; }
      if (b.dataset.paper !== undefined) { select(nodes[+b.dataset.paper]); }
      if (b.dataset.trail !== undefined) {
        const k = +b.dataset.trail;
        trail = trail.slice(0, k + 1);
        select(trail[k], "trail");
      }
    });
    const find = document.getElementById("map-find");
    find.addEventListener("input", () => {
      const q = find.value.trim().toLowerCase();
      matches = q.length < 2 ? null : new Set(nodes.filter((n) => (n.title + " " + n.authors).toLowerCase().includes(q)));
    });
    find.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && matches && matches.size) { select([...matches][0]); }
    });
    for (const k of ["c", "r"]) {
      document.getElementById(`show-${k}`).addEventListener("change", (e) => { show[k] = e.target.checked; render(); });
    }
    document.getElementById("drift").addEventListener("click", (e) => {
      drift = !drift; driftClock = p.millis();
      e.target.textContent = drift ? "Stop drifting" : "Drift";
      if (drift && (!selected || selected.kind !== "paper")) {
        const connected = nodes.filter((n) => linksOf(n).length);
        select(connected[Math.floor(Math.random() * connected.length)]);
      }
    });
    document.getElementById("full").addEventListener("click", toggleFull);
    document.addEventListener("fullscreenchange", () => { resize(); view = {s: 1, x: 0, y: 0}; goal = null; });
    render();
    // #p=<paper slug> or #i=<issue> opens the map there: a view that can be shared.
    const deep = location.hash.match(/^#p=(.+)$/), deepIssue = location.hash.match(/^#i=(.+)$/);
    const start = (deep && nodes.find((n) => n.url.includes(decodeURIComponent(deep[1]))))
               || (deepIssue && issues.find((i) => i.n === decodeURIComponent(deepIssue[1])));
    if (start) { select(start); }
  }

  function driftStep() {
    driftClock = p.millis();
    if (!selected || selected.kind !== "paper") { return; }
    const options = linksOf(selected).map((l) => other(l, selected));
    const fresh = options.filter((n) => !trail.includes(n));
    const pool = fresh.length ? fresh : options;
    if (pool.length) { select(pool[Math.floor(Math.random() * pool.length)]); }
  }

  // ---- mouse: hover, and click to select. No zoom or pan (Mat, 2026-11-30:
  // "not sure zooming is necessary"): the whole journal stays in view.
  const inside = () => p.mouseX >= 0 && p.mouseY >= 0 && p.mouseX <= p.width && p.mouseY <= p.height;
  p.mouseMoved = () => {
    if (!data || coarse || !inside()) { hovered = null; return; }   // a tap is not a hover
    hovered = itemAt(p.mouseX, p.mouseY);
    p.cursor(hovered ? p.HAND : p.ARROW);
  };
  // Select what is at a screen point; on a phone, bring the panel up beneath
  // the map (which sticks to the top of the screen), so both stay in view.
  function chooseAt(sx, sy) {
    const it = itemAt(sx, sy);
    // Empty map: let go of everything, the selection and the trail of pink
    // links, which otherwise stayed for good (Mat: "some connections stick").
    if (!it) { trail = []; select(null); return; }
    select(it);
    const mapBox = holder.getBoundingClientRect(), panelBox = panel.getBoundingClientRect();
    if (panelBox.top >= mapBox.bottom - 1 && getComputedStyle(holder).position === "sticky") {
      if (mapBox.top > 0) { window.scrollBy({top: mapBox.top, behavior: "smooth"}); }
      panel.scrollTop = 0;
    }
  }

  // Leaving the map ends the hover: mouseMoved stops firing once the pointer
  // is off the canvas, and the last hovered paper's links stayed lit.
  holder.addEventListener("mouseleave", () => { hovered = null; });

  p.mousePressed = () => {
    if (!data || !inside() || coarse) { return; }      // touch screens: the pointer handlers below
    chooseAt(p.mouseX, p.mouseY);
  };

  // ---- touch: tap to zoom in on the whole map, then tap to select; pinch to
  // zoom; one finger pans while zoomed.
  if (coarse) {
    // Touch events, not pointer events: with pointer events the browser took a
    // two-finger pinch as page zoom and cancelled the map's pointers (tested).
    // Here the map prevents the page's own gesture while it is zoomed, or
    // whenever two fingers are on it.
    let gesture = null;
    const local = (t) => { const r = holder.querySelector("canvas").getBoundingClientRect(); return [t.clientX - r.left, t.clientY - r.top]; };
    const zoomed = () => view.s > 1.02;
    holder.addEventListener("touchstart", (e) => {
      if (!data) { return; }
      const pts = [...e.touches].map(local);
      if (pts.length === 1) {
        gesture = {kind: "tap", x: pts[0][0], y: pts[0][1], vx: view.x, vy: view.y, at: Date.now()};
      } else if (pts.length === 2) {
        e.preventDefault();
        const [a, b] = pts, mid = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
        gesture = {kind: "pinch", d: Math.hypot(a[0] - b[0], a[1] - b[1]) || 1, s: view.s, world: toWorld(...mid)};
      }
      goal = null;
    }, {passive: false});
    holder.addEventListener("touchmove", (e) => {
      if (!gesture) { return; }
      const pts = [...e.touches].map(local);
      if (gesture.kind === "pinch" && pts.length === 2) {
        e.preventDefault();
        const [a, b] = pts, mid = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
        view = zoomTo(gesture.s * Math.hypot(a[0] - b[0], a[1] - b[1]) / gesture.d, gesture.world[0], gesture.world[1], mid[0], mid[1]);
      } else if (pts.length === 1 && zoomed()) {
        e.preventDefault();
        const dx = pts[0][0] - gesture.x, dy = pts[0][1] - gesture.y;
        if (gesture.kind === "pan" || Math.hypot(dx, dy) > 8) {
          gesture.kind = "pan";
          view = zoomTo(view.s, (p.width / 2 - gesture.vx - dx) / view.s, (p.height / 2 - gesture.vy - dy) / view.s);
        }
      } else if (pts.length === 1 && Math.hypot(pts[0][0] - gesture.x, pts[0][1] - gesture.y) > 8) {
        gesture.kind = "scroll";                // the whole map: a drag scrolls the page
      }
    }, {passive: false});
    holder.addEventListener("touchend", (e) => {
      if (gesture && gesture.kind === "tap" && e.touches.length === 0 && Date.now() - gesture.at < 500) {
        e.preventDefault();                     // no synthetic click after the tap
        if (view.s < 1.3) {                     // first tap on the whole map: zoom there
          const [wx, wy] = toWorld(gesture.x, gesture.y);
          goal = zoomTo(2.6, wx, wy, gesture.x, gesture.y);
        } else {
          chooseAt(gesture.x, gesture.y);
        }
      }
      if (e.touches.length === 0) { gesture = null; }
    }, {passive: false});
    document.getElementById("whole").addEventListener("click", () => { goal = {s: 1, x: 0, y: 0}; });
  }
}, document.getElementById("map"));

// Village page. Talks to the backend only through the JSON API in docs/api.md:
//   GET /api/me, /api/map, /api/people, /api/logs     POST /api/messages, /api/player/move
//   PATCH /api/map/objects/<id>, POST /api/god (changes to your own world only)
//
// The town is one square of an endless land (#town, town coordinates start at its top-left
// corner). #map covers as much of the land as the town has grown over, and more when it grows.
// You walk with WASD / the arrow keys. Walking into a door takes you inside: the room opens
// in a window (#room) where you walk around too, and you leave through its door.
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  const viewport = $("viewport"), map = $("map"), status = $("map-status");
  // Walking speed matches the leg animation: one step (.25 s) covers about 22 px, so feet don't slide.
  const SPRITE_W = 48, SPRITE_H = 72, WALK_SPEED = 90; // px per second on the map

  // Requests go one at a time (except the ones that wait for the AI, see below). The guest save lives in the session cookie and every reply
  // carries the whole cookie: a slow poll that started before "walk to the farm" must not
  // come back after it and put the old cookie (still at home) back.
  let apiQueue = Promise.resolve();
  // An answer from the AI takes seconds. Nothing waits behind it (or you would stand at a door
  // until somebody has finished their hello): a saved game lets the server sort out what happens
  // meanwhile. A guest's save is in the cookie, so a guest's requests all keep to the line.
  const SLOW = /\/api\/(greet|chatter|messages|god|funeral|ai\/check)$/;
  function api(method, url, body) {
    const run = apiQueue.then(() => apiCall(method, url, body));
    if (me && !me.guest && SLOW.test(url)) return run.then((r) => apiQueue.then(() => r));   // not before what is on its way
    apiQueue = run.catch(() => {});
    return run;
  }
  // your own AI key (the 🤖 button): kept in this browser only, sent with your own requests
  const AI_KEY = "ai-town-ai-key", AI_PROV = "ai-town-ai-provider";
  function aiHeaders() {
    const key = localStorage.getItem(AI_KEY);
    return key ? { "X-AI-Key": key, "X-AI-Provider": localStorage.getItem(AI_PROV) || "gemini" } : {};
  }
  async function apiCall(method, url, body) {
    // an answer that never comes must not hold up everything queued behind it
    const slow = SLOW.test(url), stop = new AbortController(), limit = setTimeout(() => stop.abort(), slow ? 120000 : 30000);
    const wait = slow ? 0 : setTimeout(() => link.state === "ok" && showLink("wait"), 4000);
    let res;
    try {
      res = await fetch(url, {
        method,
        headers: { ...(body ? { "Content-Type": "application/json" } : {}), ...aiHeaders() },
        body: body ? JSON.stringify(body) : undefined,
        credentials: "same-origin",
        signal: stop.signal,
      });
    } catch (e) {
      if (!link.leaving) linkLost();
      throw e;
    } finally { clearTimeout(limit); clearTimeout(wait); }
    showLink("ok");
    let data = null;
    try { data = await res.json(); } catch (_) { /* 304 or empty */ }
    return { status: res.status, ok: res.ok, data };
  }

  // ---- the connection: while the game does not answer, a line at the top says so until it does
  // (a click that does nothing and says nothing looks like a broken table)
  const link = { state: "ok", el: null, leaving: false };
  const LINK_TEXT = { wait: "⏳ Waiting for the game to answer…", lost: "📡 The game is not answering. Trying to reach it again…" };
  addEventListener("pagehide", () => { link.leaving = true; });
  addEventListener("pageshow", () => { link.leaving = false; });
  function showLink(state) {
    if (state === link.state) return;
    const was = link.state;
    link.state = state;
    if (!link.el) {
      link.el = Object.assign(document.createElement("div"), { className: "link-note" });
      link.el.setAttribute("role", "status");
      document.body.appendChild(link.el);
    }
    link.el.hidden = state === "ok";
    link.el.textContent = LINK_TEXT[state] || "";
    if (state === "ok" && was === "lost") toast("Connected again.", "success");
  }
  async function linkLost() {
    if (link.state === "lost") return;
    showLink("lost");
    while (link.state === "lost") {
      await new Promise((r) => setTimeout(r, 2000));
      const ok = await fetch("/api/ping", { cache: "no-store", signal: AbortSignal.timeout(5000) }).then((r) => r.ok).catch(() => false);
      if (ok) showLink("ok");
    }
  }
  // true = no use asking now: the line at the top gives a little shake instead of nothing happening
  function offline() {
    if (link.state === "ok") return false;
    link.el.classList.remove("nudge"); void link.el.offsetWidth; link.el.classList.add("nudge");
    return true;
  }
  // ---- pictures that did not arrive. The browser never asks again for one by itself, and a person
  // whose walking picture is missing is only a name tag with nobody over it. So it is asked for again.
  const againURL = (url, n) => url.replace(/[?&]again=\d+/, "") + (url.replace(/[?&]again=\d+/, "").includes("?") ? "&" : "?") + "again=" + n;
  const againIn = (n) => Math.min(8000, 1000 * 1.6 ** n);
  const WALKS = {};            // walk picture -> the address it did arrive from
  function watchWalk(walk) {
    if (WALKS[walk]) return WALKS[walk];
    WALKS[walk] = walk;
    const ask = (n) => {
      const url = n ? againURL(walk, n) : walk, img = new Image();
      img.onerror = () => n < 60 && setTimeout(() => ask(n + 1), againIn(n));
      img.onload = () => {
        if (!n) return;
        WALKS[walk] = url;
        document.querySelectorAll(".frames").forEach((f) => {
          if (f.dataset.walk !== walk) return;
          f.style.backgroundImage = `url('${url}')`;
          const el = f.closest(".npc");
          if (el?.style.getPropertyValue("--walk-img")) el.style.setProperty("--walk-img", f.style.backgroundImage);
          if (el) addPuppet(el, walk);
        });
      };
      img.src = url;
    };
    ask(0);
    return walk;
  }
  document.addEventListener("error", (e) => {          // rooms, houses, furniture: the <img> ones
    const img = e.target;
    if (!(img instanceof HTMLImageElement) || !/^https?:/.test(img.src)) return;
    const bad = img.src, n = +(/[?&]again=(\d+)/.exec(bad)?.[1] || 0) + 1;
    if (n <= 20) setTimeout(() => { if (img.isConnected && img.src === bad) img.src = againURL(bad, n); }, againIn(n - 1));
  }, true);

  function toast(text, kind = "info", ms = 3500) {
    const a = document.createElement("div");
    a.className = `alert alert-${kind} py-2 px-3 mb-2 shadow-sm`;
    a.textContent = text;
    $("toast-zone").appendChild(a);
    setTimeout(() => a.remove(), ms);
  }

  // ================================================================ state
  let me = null, mapData = null;
  let town = null, W = 0, H = 0;     // #town and its size: the middle square of the world
  const locById = {};
  // whose room a building has: a new building drawn like another one has that one's seats and spots
  const rk = (id) => locById[id]?.room || id;
  const people = {};          // id -> {id, name, el, x, y, target, path, ...}
  let selectedLoc = null;

  // ================================================================ profile (top-right)
  async function refreshMe() {
    const r = await api("GET", "/api/me");
    if (r.ok) { me = r.data; renderMe(); }
  }
  function renderMe() {
    if (!me) return;
    window.dispatchEvent(new Event("ai-town-me"));     // the 🤖 button shows whose AI talks
    if (me.guest) {
      const badge = $("guest-badge");
      if (badge) { badge.hidden = false; $("guest-left").textContent = me.guest_messages_left; }
    }
  }

  // ================================================================ needs
  // API needs: hunger 0 = full; energy / health / fun 100 = good. Bars all show "more is better".
  const needRows = (n) => [["🍽️", "Food", 100 - n.hunger], ["⚡", "Energy", n.energy],
    ["❤️", "Health", n.health], ["😊", "Fun", n.fun], ["🧼", "Hygiene", n.hygiene], ["💬", "Company", n.social]];
  const level = (v) => (v < 25 ? "low" : v < 50 ? "mid" : "");
  function needBars(n) {
    if (!n) return "";
    return `<div class="mini-needs">${needRows(n).map(([i, l, v]) =>
      `<div title="${l} ${v}/100"><span>${i}</span><i><b class="${level(v)}" style="width:${v}%"></b></i></div>`).join("")}</div>` +
      (n.sick ? '<span class="badge text-bg-danger mt-1">🤒 sick</span>' : "");
  }
  function renderNeeds(n) {
    if (!n) return;
    const box = $("my-needs");
    needRows(n).forEach(([, label, v], i) => {
      const row = box.children[i], bar = row.querySelector("b");
      bar.style.width = v + "%"; bar.className = level(v);
      row.title = `${label} ${v}/100`;
    });
    const alert = $("need-alert");
    const msg = n.sick ? "🤒 You feel sick. See the doctor at the Clinic."
      : n.hunger >= 70 ? "🍽️ You're hungry. Try \"I'm hungry\"."
      : n.energy <= 15 ? "😴 You're exhausted. Go home and sleep."
      : n.hygiene <= 15 ? "🧼 You smell. Take a bath at home." : n.social <= 12 ? "💬 You feel lonely. Go and talk to someone." : "";
    if (msg && msg !== alert.textContent) toast(msg, "warning");   // new trouble: say it out loud once
    alert.hidden = !msg; alert.textContent = msg;
    $("hud-dot").hidden = !msg;                // folded panel: a red dot says "look at me"
  }
  const NEED_NAME = { hunger: "Hunger", energy: "Energy", health: "Health", fun: "Fun", hygiene: "Hygiene", social: "Company" };
  function fx(f) {
    const parts = Object.keys(NEED_NAME).filter((k) => k in f.effects)
      .map((k) => `${NEED_NAME[k]} ${f.effects[k] > 0 ? "+" : "−"}${Math.abs(f.effects[k])}`);
    if (f.cures) parts.push("cures sickness");
    if (f.price) parts.unshift(`🪙 ${f.price}`);
    if (f.wage) parts.unshift(`earns 🪙 ${f.wage}`);
    if (f.kind === "sleep") return `${f.price ? `🪙 ${f.price} · ` : ""}until you are rested · Energy up, Health up`;
    if (f.minutes) parts.push(f.minutes >= 60 ? `takes ${+(f.minutes / 60).toFixed(1)} h` : `takes ${f.minutes} min`);
    return parts.join(" · ");
  }

  // ================================================================ hover card
  // Names are hidden on the map; pointing at something shows what it is and what it is for.
  const hoverCard = $("hover-card");
  function attachHover(el, html) {
    el.addEventListener("pointerenter", (e) => { if (drag) return; hoverCard.innerHTML = html(); hoverCard.hidden = false; moveHover(e); });
    el.addEventListener("pointermove", moveHover);
    el.addEventListener("pointerleave", () => { hoverCard.hidden = true; });
  }
  function moveHover(e) {
    if (hoverCard.hidden) return;
    const g = $("game").getBoundingClientRect();
    let x = e.clientX - g.left + 18, y = e.clientY - g.top + 18;
    if (x + hoverCard.offsetWidth > g.width - 8) x = e.clientX - g.left - hoverCard.offsetWidth - 14;
    if (y + hoverCard.offsetHeight > g.height - 8) y = e.clientY - g.top - hoverCard.offsetHeight - 14;
    hoverCard.style.left = Math.max(8, x) + "px"; hoverCard.style.top = Math.max(8, y) + "px";
  }
  const MY_HOME = "player_home";
  // ---- opening hours (the server decides, app/life.py HOURS; here only to show it)
  const inHours = (span, m) => {
    if (!span) return true;
    const [a, b] = span.map((t) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3)));
    return a < b ? m >= a && m < b : m >= a || m < b;
  };
  const isOpen = (loc) => inHours(loc.hours, clockMin) || (!!festival?.on && festival.venue === loc.id);
  const hoursText = (span) => `${span[0]}–${span[1] === "00:00" ? "24:00" : span[1]}`;
  const hoursLine = (loc) => (!loc.hours ? "" : isOpen(loc) ? `Open ${hoursText(loc.hours)}`
    : `<b class="text-danger">Closed</b> (open ${hoursText(loc.hours)})`);
  // ---- locked houses and closed shops, as the server sees them for someone outside (/api/people "shut")
  let shut = {};
  // busy with something you chose yourself: what your character does on their own never holds you up
  const tied = () => !!me.busy && !me.busy.auto;
  const hushed = () => tied() && !me.busy.with;        // doing something with a friend: you can talk to them
  function showLocks() {
    for (const el of town.querySelectorAll(".location")) {
      const why = shut[el.dataset.id] || "";
      el.querySelector(".lock").hidden = !why;
      el.querySelector(".lock").title = why;
    }
  }
  // the owners go to bed, the shop closes: you are shown out (once you are done with what you do)
  function shownOut() {
    const loc = room.loc, why = loc && shut[loc.id];
    if (!why || me.busy || loc.indoor === false) return;
    toast(/asleep/.test(why) ? "It is bedtime here: you are shown out and the door is locked behind you."
      : `${loc.name} closes for today: everybody out.`, "warning");
    closeRoom(true);
  }
  // what a place offers you: nobody visits themselves
  const offers = (loc) => (loc.functions || []).filter((f) => !(f.id === "visit" && loc.id === MY_HOME));
  const canNow = (loc, f) => (!f.owner_only || loc.id === MY_HOME) && isOpen(loc) && inHours(f.hours, clockMin);

  function whoIsHere(loc) {
    const list = loc.indoor !== false ? insideOf(loc.id)
      : Object.values(people).filter((o) => o.location_id === loc.id && !o.path.length);
    return list.map((o) => o.name);
  }
  function locationHover(loc) {
    const here = whoIsHere(loc), word = loc.indoor !== false ? "Inside" : "Here now";
    const fns = offers(loc).map((f) => `<li><span class="fn-icon">${f.icon}</span><span><b>${esc(f.label)}</b>` +
      `${f.owner_only ? (loc.id === MY_HOME ? " <em>your home</em>" : " <em>residents only</em>") : ""}` +
      `${f.hours ? ` <em>${hoursText(f.hours)}</em>` : ""}<small>${esc(fx(f))}</small></span></li>`).join("");
    return `<div class="hc-title">${esc(loc.name)}</div><div class="hc-desc">${esc(loc.description)}</div>
      <ul class="fn-list">${fns}</ul>
      <div class="hc-foot">${hoursLine(loc) ? hoursLine(loc) + " · " : ""}${roomLine(loc, here)}${here.length ? ` · ${word}: ` + esc(here.join(", ")) : ""} · click for actions</div>`;
  }
  // "3 / 6 people" or "Full (6 / 6)": a full place lets nobody else in
  function roomLine(loc, here) {
    if (!loc.capacity) return here.length ? "" : "Nobody here right now";
    return here.length >= loc.capacity ? `<b class="text-danger">Full</b> (${here.length} / ${loc.capacity})`
      : `${here.length} / ${loc.capacity} people`;
  }
  function personHover(o) {
    return `<div class="hc-title">${esc(o.name)}${o.occupation ? ` <small>${esc(o.occupation)}</small>` : ""}</div>
      ${o.activity ? `<div class="hc-desc">${esc(o.activity)} · ${esc(locName(o.location_id))}</div>` : ""}
      ${needBars(o.isPlayer ? me.needs : o.needs)}`;
  }

  // ================================================================ zoom & pan
  // The open land is the town, plus what god mode has added around it (new roads and the buildings
  // beside them): that is how far you can look around and zoom out. See smallest() below.
  const view = { s: 1, tx: 0, ty: 0, min: 0.3, max: 2.5 };
  let open = { x0: 0, y0: 0, x1: 0, y1: 0 };            // town coordinates
  function openLand() {
    const o = { x0: 0, y0: 0, x1: W, y1: H }, PAD = 260;
    const take = (x, y) => { o.x0 = Math.min(o.x0, x - PAD); o.x1 = Math.max(o.x1, x + PAD);
      o.y0 = Math.min(o.y0, y - PAD); o.y1 = Math.max(o.y1, y + PAD); };
    for (const r of mapData.roads || []) if (r.added) for (const [x, y] of r.path || []) take(x, y);
    for (const l of mapData.locations) if (l.added) { take(l.x, l.y); take(l.x + l.width, l.y + l.height); }
    open = o;
  }
  // #map covers this part of the land, in whole squares, with room around the town for a road or two;
  // OX, OY: where the town's corner lies on it
  let land = { x0: 0, y0: 0, x1: 0, y1: 0 }, OX = 0, OY = 0;
  function layLand() {
    const out = (v, size) => Math.ceil(v / size) * size;
    // a window has another shape than the town: with all of the town in it you see this much more beside it
    const ow = open.x1 - open.x0, oh = open.y1 - open.y0, vw = viewport.clientWidth || 1, vh = viewport.clientHeight || 1;
    const mx = Math.max(0, (oh * Math.max(vw / vh, 2.4) - ow) / 2), my = Math.max(0, (ow * Math.max(vh / vw, 1) - oh) / 2);
    const x0 = -out(Math.max(W, mx - open.x0), W), y0 = -out(Math.max(H, my - open.y0), H);
    const x1 = out(Math.max(2 * W, open.x1 + mx), W), y1 = out(Math.max(2 * H, open.y1 + my), H);
    view.tx += (OX + x0) * view.s; view.ty += (OY + y0) * view.s;      // the view stays where it is
    land = { x0, y0, x1, y1 }; OX = -x0; OY = -y0;
    Object.assign(map.style, { width: x1 - x0 + "px", height: y1 - y0 + "px" });
    Object.assign(town.style, { left: OX + "px", top: OY + "px" });
    // the picture of the land around the town, and past it a square that repeats, from the same corner
    const bg = [[mapData.outskirts_url, 3 * W, 3 * H, "no-repeat"], [mapData.wilds_url, 3072, 2048, "repeat"]].filter(([url]) => url);
    const at = `${OX - W}px ${OY - H}px`;
    // under them the same grass as in the town's own picture, laid from the same corner: no edge to be seen
    bg.push(["/static/assets/map/grass.webp", 256, 256, "repeat", `${OX}px ${OY}px`]);
    map.style.background = [...bg.map(([url, w, h, rep, from]) => `url("${url}") ${from || at} / ${w}px ${h}px ${rep}`), "#7d7a12"].join(", ")
      .replace(/, (#\w+)$/, bg.length ? " $1" : "$1");
  }
  const coverLand = (svg) => {                         // an svg over all of it, in town coordinates
    const w = land.x1 - land.x0, h = land.y1 - land.y0;
    svg.setAttribute("viewBox", `${land.x0} ${land.y0} ${w} ${h}`);
    Object.assign(svg.style, { left: land.x0 + "px", top: land.y0 + "px", width: w + "px", height: h + "px" });
  };
  const DEPTH = 1000000;                               // depths count from here: far north is still above the ground
  const inOpenLand = (x, y) => x >= open.x0 && x <= open.x1 && y >= open.y0 && y <= open.y1;

  const grown = () => open.x0 < 0 || open.y0 < 0 || open.x1 > W || open.y1 > H;
  // How far you can zoom out: as far as at the start, however big the town has grown (drag or walk
  // to see the rest; with all of a big town in the window nobody could see anything)
  const smallest = () => coverScale();
  // the light of the street lamps: over the dark of the night (#daylight lies on the whole map), moving with it
  const lampLight = Object.assign(document.createElement("div"), { className: "lamp-light" });
  $("daylight").after(lampLight);
  function applyView() {
    const vw = viewport.clientWidth, vh = viewport.clientHeight;
    view.min = smallest();
    if (view.s < view.min) view.s = view.min;
    // the window stays inside the open land. Town x shows at screen (x + OX) * s + t. Land smaller than the window (never, at the smallest zoom) is centered.
    const clamp = (t, a, b, off, size) => {
      const hi = -(a + off) * view.s, lo = size - (b + off) * view.s;
      return lo > hi ? (lo + hi) / 2 : Math.min(hi, Math.max(lo, t));
    };
    view.tx = clamp(view.tx, open.x0, open.x1, OX, vw);
    view.ty = clamp(view.ty, open.y0, open.y1, OY, vh);
    map.style.transform = `translate(${view.tx}px, ${view.ty}px) scale(${view.s})`;
    lampLight.style.transform = map.style.transform;
  }
  function coverScale() {         // the old town fills the whole window
    return Math.max(viewport.clientWidth / W, viewport.clientHeight / H);
  }
  function zoomAt(factor, cx, cy) {
    const s = Math.min(view.max, Math.max(view.min, view.s * factor));
    // keep the map point under (cx, cy) fixed while zooming
    view.tx = cx - (cx - view.tx) * (s / view.s);
    view.ty = cy - (cy - view.ty) * (s / view.s);
    view.s = s;
    applyView();
  }
  function fit() {                // back to the middle of town, zoomed out as far as it goes
    centerOn(W / 2, H / 2, coverScale());
  }
  function centerOn(x, y, s = Math.max(view.s, 1)) {     // x, y in town coordinates
    view.s = s;
    view.tx = viewport.clientWidth / 2 - (x + OX) * s;
    view.ty = viewport.clientHeight / 2 - (y + OY) * s;
    applyView();
  }
  // the camera follows you when you walk near the edge of the window
  function follow(x, y) {
    const sx = (x + OX) * view.s + view.tx, sy = (y + OY) * view.s + view.ty;
    const mx = Math.min(220, viewport.clientWidth / 4), my = Math.min(180, viewport.clientHeight / 4);
    if (sx < mx) view.tx += mx - sx; else if (sx > viewport.clientWidth - mx) view.tx -= sx - (viewport.clientWidth - mx);
    if (sy < my) view.ty += my - sy; else if (sy > viewport.clientHeight - my) view.ty -= sy - (viewport.clientHeight - my);
    applyView();
  }

  viewport.addEventListener("wheel", (e) => {
    e.preventDefault();
    const r = viewport.getBoundingClientRect();
    zoomAt(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX - r.left, e.clientY - r.top);
  }, { passive: false });

  let drag = null, dragged = false;
  viewport.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    drag = { x: e.clientX, y: e.clientY, tx: view.tx, ty: view.ty, id: e.pointerId };
    dragged = false;
  });
  window.addEventListener("pointermove", (e) => {
    if (!drag) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (!dragged && Math.hypot(dx, dy) < 5) return;   // small moves are clicks
    if (!dragged) { dragged = true; hoverCard.hidden = true; viewport.setPointerCapture(drag.id); viewport.classList.add("dragging"); }
    view.tx = drag.tx + dx; view.ty = drag.ty + dy;
    applyView();
  });
  window.addEventListener("pointerup", () => {
    if (drag && dragged) viewport.classList.remove("dragging");
    drag = null;
  });
  // swallow the click that ends a drag, so dragging over a house doesn't open it
  viewport.addEventListener("click", (e) => { if (dragged) { e.stopPropagation(); e.preventDefault(); dragged = false; } }, true);

  $("zoom-in").onclick = () => zoomAt(1.25, viewport.clientWidth / 2, viewport.clientHeight / 2);
  $("zoom-out").onclick = () => zoomAt(1 / 1.25, viewport.clientWidth / 2, viewport.clientHeight / 2);
  $("zoom-fit").onclick = fit;
  $("zoom-me").onclick = () => { const p = people.__player; if (p) centerOn(p.x, p.y - SPRITE_H / 2, 1.2); };
  window.addEventListener("resize", () => mapData && applyView());

  // ================================================================ top-left panel (folded by default)
  function setHud(open) {
    $("hud-panel").hidden = !open; $("hud-open").hidden = open;
    $("hud-open").setAttribute("aria-expanded", String(open));
    localStorage.setItem("hudOpen", open ? "1" : "0");
    placeHud();
  }
  // the panel opens just under the time bar, which wraps onto 2-3 rows on a tablet or a phone
  function placeHud() {
    const bar = document.querySelector(".time-bar");
    if (bar && !$("hud-panel").hidden) $("hud-panel").style.top = Math.max(64, bar.offsetTop + bar.offsetHeight + 8) + "px";
  }
  if (window.ResizeObserver && document.querySelector(".time-bar")) new ResizeObserver(placeHud).observe(document.querySelector(".time-bar"));
  $("hud-open").onclick = () => setHud(true);
  $("hud-close").onclick = () => setHud(false);
  setHud(localStorage.getItem("hudOpen") === "1");

  // ================================================================ layers
  for (const [box, cls] of [["layer-buildings", "hide-buildings"], ["layer-labels", "hide-labels"], ["layer-people", "hide-people"]]) {
    const el = $(box);
    const saved = localStorage.getItem("layer2:" + box);
    if (saved !== null) el.checked = saved === "1";
    const apply = () => { map.classList.toggle(cls, !el.checked); localStorage.setItem("layer2:" + box, el.checked ? "1" : "0"); };
    el.addEventListener("change", apply);
    apply();
  }

  // ================================================================ buildings
  function depthLine(loc) {
    const d = mapData.nav?.doors?.[loc.id];
    const y = d ? nodeXY(d).y : loc.y + loc.height;
    return Math.round(Math.min(y + 1, loc.y + loc.height));
  }
  function drawBuildings() {
    town.querySelectorAll(".location").forEach((el) => el.remove());
    for (const k of Object.keys(locById)) delete locById[k];   // god mode can take places away
    for (const loc of mapData.locations) {
      locById[loc.id] = loc;
      if (!loc.visible && me.guest) continue;            // you see your own hidden houses (faded) to show them again
      const el = document.createElement("button");
      el.type = "button";
      el.className = "map-item location" + (loc.visible ? "" : " is-hidden") + (loc.ruined ? " ruined" : "");
      el.dataset.id = loc.id;
      Object.assign(el.style, { left: loc.x + "px", top: loc.y + "px", width: loc.width + "px", height: loc.height + "px",
        // depth: lower on screen = in front (people use the same rule). A building's depth line is
        // its door, not the bottom of its picture: a porch or a front yard is drawn below the door,
        // and someone standing out there is in front of the house. Open-air places are ground:
        // people walking around inside a farm or park are drawn over them.
        zIndex: DEPTH + Math.round(loc.indoor === false ? loc.y : depthLine(loc)) });
      el.innerHTML = `<img src="${esc(loc.image_url)}" alt="" draggable="false"><span class="label">${esc(loc.ruined ? "Ruins of " + loc.name : loc.name)}</span><span class="occ" hidden></span><span class="lock" hidden>🔒</span>`;
      // a new house built in god mode reuses a town picture: a hue shift tells them apart
      if (loc.tint && !loc.ruined) el.querySelector("img").style.filter = `hue-rotate(${loc.tint}deg)`;
      el.addEventListener("click", () => showLocation(loc));
      attachHover(el, () => locationHover(loc));
      town.appendChild(el);
    }
  }

  // ================================================================ districts & empty lots
  // Locked districts are where the town will grow; lots are plots kept free for new buildings.
  function drawDistrictsAndLots() {
    // districts kept for future growth are just woods on the map: no sign, nothing to click
    town.querySelectorAll(".lot").forEach((el) => el.remove());
    for (const lot of mapData.lots || []) {
      const el = document.createElement("button");
      el.type = "button";
      el.className = "map-item lot";
      el.title = "Empty lot";
      Object.assign(el.style, { left: lot.x + "px", top: lot.y + "px", width: lot.width + "px", height: lot.height + "px" });
      el.addEventListener("click", () => showLot(lot));
      attachHover(el, () => `<div class="hc-title">Empty lot</div><div class="hc-desc">Kept free for a new building. ${lot.width} × ${lot.height}</div>`);
      town.appendChild(el);
    }
  }

  // ================================================================ people & walking
  // Walk graph from /api/map: nodes {id: [x, y]}, edges [[a, b]], doors {location_id: node}.
  // Roads, door paths and new buildings all live in that data, so nothing here is layout-specific.
  let navAdj = {}, navNodes = {};
  function buildNav() {
    navNodes = mapData.nav.nodes; navAdj = {};
    for (const [a, b] of mapData.nav.edges) {
      (navAdj[a] ||= []).push(b);
      (navAdj[b] ||= []).push(a);
    }
  }
  const nodeXY = (id) => ({ x: navNodes[id][0], y: navNodes[id][1] });
  function nearestNode(x, y) {
    let best = null, bd = Infinity;
    for (const [id, [nx, ny]] of Object.entries(navNodes)) {
      const d = (nx - x) ** 2 + (ny - y) ** 2;
      if (d < bd) { bd = d; best = id; }
    }
    return best;
  }
  function shortestPath(start, goal) {          // Dijkstra; the graph has a few hundred nodes
    const dist = { [start]: 0 }, prev = {}, open = new Set([start]), done = new Set();
    while (open.size) {
      let u = null;
      for (const n of open) if (u === null || dist[n] < dist[u]) u = n;
      open.delete(u);
      if (u === goal) break;
      done.add(u);
      const [ux, uy] = navNodes[u];
      for (const v of navAdj[u] || []) {
        if (done.has(v)) continue;
        const nd = dist[u] + Math.hypot(navNodes[v][0] - ux, navNodes[v][1] - uy);
        if (nd < (dist[v] ?? Infinity)) { dist[v] = nd; prev[v] = u; open.add(v); }
      }
    }
    if (!(goal in dist)) return null;
    const path = [goal];
    while (path[0] !== start) path.unshift(prev[path[0]]);
    return path;
  }
  // From where the person is now to a standing spot in front of a location's door.
  function route(o, locId, spot) {
    const goal = mapData.nav.doors[locId];
    const start = o.node && !o.path.length ? o.node : nearestNode(o.x, o.y);
    const ids = goal && start ? shortestPath(start, goal) : null;
    o.node = goal;
    if (!ids) return [spot];
    return [...ids.map(nodeXY), spot];
  }

  function ensurePerson(p, isPlayer) {
    let o = people[p.id];
    if (!o) {
      const el = document.createElement("button");
      el.type = "button";
      el.dataset.person = p.id;
      el.className = "map-item npc" + (isPlayer ? " player" : "");
      el.innerHTML = `<span class="status"></span>${spriteHTML(p.avatar_url, p.walk_url)}<span class="gest-fx"></span><span class="fest-hold"></span><span class="label"></span>`;
      el.classList.toggle("has-walk", !!p.walk_url);
      if (p.walk_url) addPuppet(el, p.walk_url);         // for waves, hugs and the like
      el.addEventListener("click", () => (isPlayer ? showPlayer() : showNpc(p.id)));
      attachHover(el, () => personHover(people[p.id]));
      town.appendChild(el);
      o = people[p.id] = { id: p.id, el, x: null, y: null, path: [], node: null, walk: p.walk_url,
        frames: el.querySelector(".frames") };
      pose(o, 0, 0, 0);                                  // standing, until they set off
    }
    o.name = isPlayer ? `${p.display_name} (you)` : p.name;
    o.el.querySelector(".label").textContent = o.name;
    Object.assign(o, { location_id: p.location_id, activity: p.activity, mood: p.mood, isPlayer,
      occupation: p.occupation, needs: p.needs, avatar: p.avatar_url, anim: p.anim || "idle", workplace: p.workplace });
    o.child = !!p.child;
    o.el.classList.toggle("child", o.child);
    o.el.querySelector(".status").textContent = (p.birthday ? "🎂" : "") + (p.love ? "❤️" : "") + (p.needs?.icons || []).join("");
    // what they are doing -> CSS animation hook (.npc[data-anim="bake"] ...); unknown names look idle
    o.el.dataset.anim = p.anim || "idle";
    // out in the fields the farmer works where you can see it on the map: sowing seed by hand
    if (o.el.dataset.anim === "idle" && !isPlayer && p.workplace === p.location_id && locById[p.location_id]?.type === "farm" &&
      /field|crop|plant|seed|sow|harvest|animal|feed|farm|water/i.test(p.activity || "")) o.el.dataset.anim = "sow";
    const fh = o.el.querySelector(".fest-hold");
    fh.textContent = p.anim === "festival" ? festHold(o) : "";
    fh.toggleAttribute("data-glow", fh.textContent === "🏮");
    // temperament: how they walk (speed, bounce, lean, step) and what they do with their hands
    o.temper = p.temper; o.gestures = p.gestures || []; o.follow = p.with_you === "follow"; o.lead = p.with_you === "lead"; o.voice = p.voice;
    o.gait = p.gait || { speed: 1, bounce: 1, lean: 0, stride: 1 };
    o.el.style.setProperty("--bounce", o.gait.bounce);
    o.el.style.setProperty("--lean", o.gait.lean + "deg");
    if (room.people[p.id]) gaitVars(room.people[p.id].el, o.gait);
    return o;
  }

  function gaitVars(el, g) {
    if (!g) return;
    el.style.setProperty("--bounce", g.bounce);
    el.style.setProperty("--lean", g.lean + "deg");
  }

  // Standing spots inside open-air places, as fractions of the picture (feet position).
  // A location may bring its own "spots"; these defaults match the current pictures.
  const OPEN_AIR_SPOTS = {
    farm: [[.47, .56], [.56, .62], [.40, .50], [.62, .52], [.52, .68], [.35, .62], [.66, .66], [.45, .74]],
    default: [[.50, .62], [.38, .56], [.62, .56], [.44, .74], [.56, .74], [.30, .68], [.70, .68], [.50, .46]],
  };
  function openAirSpot(loc, i) {
    // the square: its paving is a big circle (mapData.plaza) with the fountain in the middle.
    // People spread all over it, each at their own spot (sunflower pattern: no two close)
    const pl = mapData.plaza;
    if (loc.type === "plaza" && pl) {
      const a = i * 2.39996, f = 0.42 + 0.46 * (((i * 0.618034) % 1));
      return { x: pl.cx + Math.cos(a) * pl.r * f, y: pl.cy + Math.sin(a) * pl.r * f * 0.9 };
    }
    const spots = loc.spots || OPEN_AIR_SPOTS[loc.type] || OPEN_AIR_SPOTS.default;
    const [fx, fy] = spots[i % spots.length], ring = Math.floor(i / spots.length);
    // a little jitter of their own, so a crowd doesn't stand in a perfect grid
    const j = [...String(i)].reduce((h, c) => h * 31 + c.charCodeAt(0), 7);
    return onGround(loc, { x: loc.x + fx * loc.width + ring * 18 + (j % 9) - 4, y: loc.y + fy * loc.height + ring * 10 + (j % 5) - 2 });
  }

  // Everyone at the same place: indoors they go in, outdoors they stand around inside.
  function layout() {
    const groups = {};
    for (const o of Object.values(people)) (groups[o.location_id] ||= []).push(o);
    for (const [locId, list] of Object.entries(groups)) {
      const loc = locById[locId];
      if (!loc) continue;
      list.sort((a, b) => (a.isPlayer ? -1 : b.isPlayer ? 1 : a.id.localeCompare(b.id)));
      const door = nodeXY(mapData.nav.doors[locId]);
      list.forEach((o, i) => {
        const indoor = goesIn(o, loc);
        if (o.isPlayer && o.free && o.goal === locId) return;   // you walk with the keys
        if (o.follow && followingOutside()) return;              // walking along behind you
        // indoors everyone walks to the door and goes in; outdoors (farm, park, square...) they
        // walk in through the gate and spread out inside the place, each on their own spot
        const dest = indoor ? { x: door.x, y: door.y + 4 } : openAirSpot(loc, i);
        if (o.x === null) {
          o.x = dest.x; o.y = dest.y; o.node = mapData.nav.doors[locId]; o.goal = locId; place(o);
          setInside(o, indoor); return;
        }
        const last = o.path.length ? o.path[o.path.length - 1] : { x: o.x, y: o.y };
        if (Math.hypot(last.x - dest.x, last.y - dest.y) < 2) return;
        if (o.goal === locId && o.path.length) { o.path[o.path.length - 1] = dest; return; }   // same place, new spot
        o.goal = locId;
        o.path = Math.hypot(o.x - dest.x, o.y - dest.y) < 60 ? [dest] : route(o, locId, dest);
        setInside(o, false);                       // step out of the door, then walk
      });
    }
  }

  // ---- inside buildings: hidden from the street, listed on the building instead
  // Someone whose home is open-air (the farmer) sleeps in its house, not standing in the field.
  const goesIn = (o, loc) => !!loc && (loc.indoor !== false || (!o.isPlayer && o.anim === "sleep"));
  function setInside(o, inside) {
    if (!!o.inside === inside) return;
    o.inside = inside;
    o.el.classList.toggle("inside", inside);
    updateOccupancy();
  }
  const insideOf = (locId) => Object.values(people).filter((o) => o.inside && o.location_id === locId);
  function updateOccupancy() {
    for (const el of town.querySelectorAll(".location")) {
      const loc = locById[el.dataset.id];
      // you still belong to the place you last went into after you step out of its door (until you
      // go in somewhere else): out on the street you are not counted inside it
      const list = Object.values(people).filter((o) => o.location_id === loc.id && !o.path.length &&
        !(o.isPlayer && loc.indoor !== false && !o.inside));
      const occ = el.querySelector(".occ");
      const full = loc.capacity && list.length >= loc.capacity;
      occ.hidden = !list.length;
      occ.textContent = `👥 ${list.length}/${loc.capacity || "?"}`;
      occ.classList.toggle("full", !!full);
      occ.title = full ? "Full: nobody else can come in right now" : `Room for ${loc.capacity} people`;
      el.classList.toggle("has-me", insideOf(loc.id).some((o) => o.isPlayer));
    }
  }

  function place(o) {
    o.el.style.left = o.x - SPRITE_W / 2 + "px";
    o.el.style.top = o.y - SPRITE_H + "px";
    o.el.style.zIndex = DEPTH + Math.round(o.y);          // lower on screen = in front
  }

  // The sprites are drawn looking a little to the left: mirror them when walking right.
  // Look ~60 px ahead along the path (not just the next tiny bend of a curved road), so a walk
  // that goes right overall faces right. Only an almost straight up/down walk keeps the old facing.
  function face(o) {
    let px = o.x, py = o.y, left = 60, ax = 0, ay = 0;
    for (const t of o.path) {
      const d = Math.hypot(t.x - px, t.y - py);
      if (d >= left) { ax += (t.x - px) * left / d; ay += (t.y - py) * left / d; break; }
      ax += t.x - px; ay += t.y - py; left -= d; px = t.x; py = t.y;
    }
    if (Math.abs(ax) > 6 && Math.abs(ax) > Math.abs(ay) * 0.12) o.el.classList.toggle("face-right", ax > 0);
  }

  // ---- walk sheets: rows = facing down, left, right, up; columns = 4 steps of the walk
  // The frame moves on with the distance walked, so the feet keep pace with the ground.
  function spriteHTML(avatar, walk) {
    if (walk) return `<span class="sprite"><span class="rig"><span class="frames" data-walk="${esc(walk)}" style="background-image:url('${esc(watchWalk(walk))}')"></span></span></span>`;
    const part = (cls) => `<img class="part ${cls}" src="${esc(avatar)}" alt="" draggable="false">`;
    return `<span class="sprite"><span class="rig">${part("leg-l")}${part("leg-r")}${part("body")}</span></span>`;
  }
  const ROW = { down: 0, left: 1, right: 2, up: 3 };
  // Standing still: every frame of a walk sheet is a step (one foot in the air), so someone who
  // stops shows their standing strip instead (npcs/stand/, one frame per direction, made from the
  // sheet by scripts/make_stand_frames.py). Until it is loaded, or without one: the first step.
  const STAND = {};
  function standImg(walk) {
    if (!walk) return null;
    if (walk in STAND) return STAND[walk];
    STAND[walk] = null;
    const url = walk.replace("/walk/", "/stand/"), img = new Image();
    img.onload = () => {
      STAND[walk] = url;
      for (const o of [...Object.values(people), ...Object.values(room.people)]) {
        if (o.walk === walk && !o.stride) { o.poseKey = null; pose(o, 0, 0, 0); }
      }
    };
    img.src = url;
    return null;
  }
  // dx, dy: which way they moved (or want to face); moved: how far, in screen pixels at full size
  function pose(o, dx, dy, moved, strideLen = 13) {
    if (!o.frames) return;
    if (Math.abs(dx) + Math.abs(dy) > 1e-6) o.dir = Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? "right" : "left") : (dy > 0 ? "down" : "up");
    const dir = o.dir || "down";
    let col = 0;
    if (moved > 0) { o.stride = (o.stride || 0) + moved; col = Math.floor(o.stride / strideLen) % 4; } else o.stride = 0;
    const still = moved > 0 ? null : standImg(o.walk);
    const key = dir + (still ? "s" : col);
    if (o.poseKey === key) return;
    if (o.el && o.el.dataset.way !== dir) o.el.dataset.way = dir;      // which hand side a carried thing is on
    o.poseKey = key;
    const at = `${col * 100 / 3}% ${ROW[dir] * 100 / 3}%`;
    if (still) o.frames.style.setProperty("--stand", `url('${still}')`);
    o.frames.classList.toggle("still", !!still);
    o.frames.style.backgroundPosition = still ? `${ROW[dir] * 100 / 3}% 0%` : at;
    o.el?.style.setProperty("--bgpos", at);               // the walk frame, for sitting side-on
  }

  let lastFrame = performance.now();
  function tick(now) {
    const dt = Math.min(0.1, (now - lastFrame) / 1000);
    // walking on the map goes by the time that really passed: a page left in the background (no
    // frames there) or a slow one does not leave everyone hours behind the clock, walking to work
    // at noon. They catch up along their own way in one step.
    const walkDt = Math.min(600, Math.max(0, (now - lastFrame) / 1000));
    lastFrame = now;
    if (people.__player?.x != null) noteTrail(people.__player);   // the way you went, for those walking with you
    for (const o of Object.values(people)) {
      if (o.chatUntil > now) {                       // stopped on the street for a chat with you
        if (o.el.classList.contains("walking")) {
          const you = people.__player, fx = you.x - o.x, fy = you.y - o.y;   // turn to face you
          o.el.classList.remove("walking");
          if (!o.walk) o.el.classList.toggle("face-right", fx > 0);
          pose(o, fx, fy, 0);
        }
        continue;
      }
      const trailing = o.follow && followingOutside() && steerFollower(o);
      if (!o.path.length) {
        if (o.el.classList.contains("walking") && !(o.isPlayer && o.free)) { o.el.classList.remove("walking"); pose(o, 0, 0, 0); }
        continue;
      }
      // 20x time = people walk 20x faster; paused = stand still. Someone walking with you keeps up with you.
      let budget = trailing ? PLAYER_SPEED * (trailing > 90 ? 1.35 : 1) * dt : WALK_SPEED * clockSpeed * (o.lead ? 1.1 : o.gait?.speed || 1) * walkDt;
      if (o.isPlayer && o.guide) {                   // someone shows you the way: they go first, you a few steps behind
        const g = people[o.guide];
        if (!g?.lead || !g.path.length) o.guide = null;
        else if (Math.hypot(g.x - o.x, g.y - o.y) < 46 && wayLeft(g) > wayLeft(o) - 46) continue;
      }
      if (!o.walk) face(o);
      const ox = o.x, oy = o.y;
      while (budget > 0 && o.path.length) {
        const t = o.path[0], dx = t.x - o.x, dy = t.y - o.y, d = Math.hypot(dx, dy);
        if (d <= budget) { o.x = t.x; o.y = t.y; o.path.shift(); budget -= d; }
        else { o.x += (dx / d) * budget; o.y += (dy / d) * budget; budget = 0; }
      }
      if (!o.path.length && goesIn(o, locById[o.goal]) && o.goal === o.location_id) {
        setInside(o, true);
        if (o.isPlayer) { o.free = true; openRoom(locById[o.goal]); }   // walked in: the room opens
      }
      o.el.classList.add("walking");
      pose(o, o.x - ox, o.y - oy, Math.hypot(o.x - ox, o.y - oy), 13 * (o.gait?.stride || 1));
      place(o);
    }
    steerPlayer(dt);
    roomTick(dt, Math.min(0.5, walkDt));
    if (selectedNpc) updateTalk();   // the button lights up the moment you arrive
    requestAnimationFrame(tick);
  }

  function wayLeft(o) {
    let d = 0, a = o;
    for (const b of o.path) { d += Math.hypot(b.x - a.x, b.y - a.y); a = b; }
    return d;
  }
  // ---- walking with you: they keep a few steps behind you on the street, along the way you went
  const trail = [];                                  // where you walked, newest last, every ~6 px
  function noteTrail(o) {
    const last = trail[trail.length - 1];
    if (!last || Math.hypot(o.x - last.x, o.y - last.y) > 6) trail.push({ x: o.x, y: o.y });
    if (trail.length > 80) trail.shift();
  }
  // out on the street (no room open, not in a building): followers trail you on the map
  function followingOutside() {
    const you = people.__player;
    return !!you && you.x !== null && !you.inside && !room.loc;
  }
  // returns how far they are from you (0 = no need to move)
  function steerFollower(o) {
    const you = people.__player;
    if (o.x === null) { o.x = you.x; o.y = you.y; }
    if (o.inside) setInside(o, false);             // you came out of a building: so do they
    const rank = Object.values(people).filter((p) => p.follow).sort((a, b) => a.id.localeCompare(b.id)).indexOf(o);
    const back = 4 * (rank + 1);                   // ~24 px behind you per person in the line
    let t = trail.length > back ? trail[trail.length - 1 - back] : null;
    if (!t || Math.hypot(t.x - you.x, t.y - you.y) > 40 * (rank + 1)) t = { x: you.x - 22 * (rank + 1), y: you.y + 4 };
    const far = Math.hypot(you.x - o.x, you.y - o.y);
    if (Math.hypot(t.x - o.x, t.y - o.y) < 6 || far < 20) { o.path = []; return 0; }
    o.path = [t]; o.goal = you.location_id;
    o.chatUntil = 0;
    return far;
  }

  // long enough to read it: a "Hm." is gone in 4 seconds, a long story stays up to 18
  const readTime = (text) => {
    const cjk = (text.match(/[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]/g) || []).length;
    return Math.min(18000, Math.max(4000, 2500 + cjk * 170 + (text.length - cjk) * 55));
  };

  function say(id, text) {
    const o = people[id];
    if (!o) return;
    const r = room.people[id];
    if (cards.atTable(id)) cards.say(id, text);          // you sit at cards with them: over their seat
    if (r) {
      r.said?.remove();
      // on a layer of its own above everyone: whoever stands in front must not cover the words
      const top = r.said = document.createElement("div");
      top.className = "room-person bubble-top";
      top.style.left = r.el.style.left; top.style.top = r.el.style.top;
      stage.appendChild(top);
      const rb = document.createElement("span");
      rb.className = text.length > 140 ? "bubble long" : "bubble"; rb.textContent = text;
      top.appendChild(rb);
      // the room cuts off what sticks out: near the top it goes under them, at a side it moves in
      rb.style.animation = "none";                   // measure it at full size, not mid-pop
      const s = roomView.getBoundingClientRect(), half = rb.getBoundingClientRect().width / 2;
      // over or under them, straight or to one side: wherever it covers the fewest other faces
      const faces = Object.values(room.people).filter((p) => p !== r && !p.leaving).map((p) => {
        const e = p.el.getBoundingClientRect();
        return { left: e.left + e.width * .15, right: e.right - e.width * .15, top: e.top, bottom: e.top + e.height * .5 };
      });
      let best = null;
      for (const below of [false, true]) for (const side of [0, -1, 1]) {
        rb.classList.toggle("below", below);
        rb.style.setProperty("--dx", `${side * Math.max(0, half - 20)}px`);
        const b = rb.getBoundingClientRect();
        const fit = b.left < s.left ? s.left - b.left + 4 : b.right > s.right ? s.right - b.right - 4 : 0;
        const dx = side * Math.max(0, half - 20) + fit, l = b.left + fit, w = b.right + fit;
        let cost = (below ? 300 : 0) + (side ? 100 : 0) + (b.top < s.top || b.bottom > s.bottom ? 1e6 : 0);
        for (const f of faces) cost += Math.max(0, Math.min(w, f.right) - Math.max(l, f.left)) * Math.max(0, Math.min(b.bottom, f.bottom) - Math.max(b.top, f.top));
        if (!best || cost < best.cost) best = { cost, below, dx };
      }
      rb.classList.toggle("below", best.below);
      rb.style.setProperty("--dx", `${best.dx}px`);
      // an older bubble under the new one is gone (the log keeps what it said)
      const nb = rb.getBoundingClientRect();
      stage.querySelectorAll(".bubble").forEach((o) => {
        if (o === rb) return;
        const ob = o.getBoundingClientRect();
        if (ob.left < nb.right && nb.left < ob.right && ob.top < nb.bottom && nb.top < ob.bottom) (o.closest(".bubble-top") || o).remove();
      });
      rb.style.animation = "";
      clearTimeout(r.bubbleTimer);
      r.bubbleTimer = setTimeout(() => top.remove(), readTime(text));
      return;                                // said in the room: not again on the street behind it
    }
    if (room.loc && o.location_id === room.loc.id) return;   // in your room but not drawn yet: the log has it
    o.el.querySelector(".bubble")?.remove();
    const b = document.createElement("span");
    b.className = text.length > 140 ? "bubble long" : "bubble";
    b.textContent = text;
    o.el.appendChild(b);
    o.el.classList.add("speaking");
    clearTimeout(o.bubbleTimer);
    o.bubbleTimer = setTimeout(() => { b.remove(); o.el.classList.remove("speaking"); }, readTime(text));
  }

  // ================================================================ walking with the keys
  // WASD or the arrow keys. You walk on the roads only (the square, bridges, the little paths
  // to every door, and inside open-air places such as the farm or the park): the grass is not
  // for walking. Touch a building's door to go in.
  const PLAYER_SPEED = 170;                          // px per second, real time: you are in control
  const keys = new Set();
  const KEY_DIR = { KeyW: [0, -1], ArrowUp: [0, -1], KeyS: [0, 1], ArrowDown: [0, 1],
    KeyA: [-1, 0], ArrowLeft: [-1, 0], KeyD: [1, 0], ArrowRight: [1, 0] };
  const typing = (e) => e.target.closest?.("input, textarea, select, [contenteditable]") || document.querySelector(".modal.show");
  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && e.target.id === "chat-input") { e.target.blur(); return; }   // back to walking
    if (cards.isOpen() || !KEY_DIR[e.code] || typing(e) || e.ctrlKey || e.metaKey || e.altKey) return;
    e.preventDefault();
    keys.add(e.code);
  });
  window.addEventListener("keyup", (e) => keys.delete(e.code));
  window.addEventListener("blur", () => keys.clear());
  function keyDir() {
    let dx = 0, dy = 0;
    for (const k of keys) { dx += KEY_DIR[k][0]; dy += KEY_DIR[k][1]; }
    dx = Math.sign(dx); dy = Math.sign(dy);
    const n = Math.hypot(dx, dy) || 1;
    return { dx: dx / n, dy: dy / n, any: !!(dx || dy) };
  }
  let busyHintAt = 0, pushing = 0;
  function busyHint() {
    if (performance.now() - busyHintAt < 4000) return;
    busyHintAt = performance.now();
    toast(`You're busy until ${me.busy.until}. ${me.busy.function === "pass_out" ? "Speed up time to come round sooner." : "Hold a direction key to stop and get up."}`, "warning");
  }
  // you walk while busy: a tap says what you are doing, holding the key means you want to go (you
  // get up and keep the part you did)
  function pushOff(any) {
    if (!any || !me.busy) { pushing = 0; return; }
    if (!tied()) return takeOver();
    const now = performance.now();
    pushing ||= now;
    if (now - pushing > 600 && me.busy.function !== "pass_out") { pushing = 0; takeOver(); } else busyHint();
  }

  // ---- where you can walk: roads (their real curves), the plaza, door paths, open-air places
  let walkways = [], footpaths = [];
  function buildBlockers() {
    walkways = (mapData.roads || []).filter((r) => r.path?.length > 1).map((r) => {
      const xs = r.path.map((q) => q[0]), ys = r.path.map((q) => q[1]), half = (r.width || 40) / 2 + 2;
      return { half, pts: r.path, x1: Math.min(...xs) - half, x2: Math.max(...xs) + half, y1: Math.min(...ys) - half, y2: Math.max(...ys) + half };
    });
    footpaths = mapData.nav.footpaths || [];
  }
  function segDist(x, y, [ax, ay], [bx, by]) {
    const dx = bx - ax, dy = by - ay, L = dx * dx + dy * dy || 1;
    const t = Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / L));
    return Math.hypot(x - ax - t * dx, y - ay - t * dy);
  }
  const doorOf = (loc) => nodeXY(mapData.nav.doors[loc.id]);
  // a spot `dist` px out of a building's door, on its footpath (so you can walk on from there)
  function outside(loc, dist) {
    const d = doorOf(loc);
    const fp = footpaths.find(([a]) => Math.hypot(a[0] - d.x, a[1] - d.y) < 1);
    if (!fp) return { x: d.x, y: d.y + dist };
    const [bx, by] = fp[1], len = Math.hypot(bx - d.x, by - d.y) || 1, k = Math.min(dist, len) / len;
    return { x: d.x + (bx - d.x) * k, y: d.y + (by - d.y) * k };
  }
  // An open-air place on the map is its own ground only: the picture's solid part, not the empty
  // corners round it (the marsh you could walk off into) and not water (the pool). A grid is made
  // once from the picture; until it is in, a box inside the picture stands in for it.
  // A picture whose pixels are read must come from our own address: the browser refuses to read one from
  // Cloud Storage. The same files are served under /static/assets.
  const ownCopy = (url) => url.replace(/^https:\/\/storage\.googleapis\.com\/[^/]+\//, "/static/assets/");
  const GROUND_W = 48, grounds = {};
  function groundOf(loc) {
    const url = loc.image_url;
    if (!url) return null;
    if (grounds[url] === undefined) {
      grounds[url] = null;
      const img = new Image();
      img.onload = () => {
        const w = GROUND_W, h = Math.max(8, Math.round(GROUND_W * img.height / img.width));
        const c = document.createElement("canvas"); c.width = w; c.height = h;
        const g = c.getContext("2d"); g.drawImage(img, 0, 0, w, h);
        const px = g.getImageData(0, 0, w, h).data, on = new Uint8Array(w * h);
        for (let i = 0; i < on.length; i++) {
          const r = px[i * 4], gr = px[i * 4 + 1], b = px[i * 4 + 2], a = px[i * 4 + 3];
          on[i] = a > 200 && !(b > r + 30 && gr > r + 15 && b > 100) ? 1 : 0;
        }
        // the cut-away soil along the bottom edges of the picture is not ground: what has no
        // ground a little above it is that side of the block
        const top = new Uint8Array(w * h);
        for (let i = 0; i < on.length; i++) top[i] = on[i] && (i < w * 3 || on[i - w * 3]) ? 1 : 0;
        grounds[url] = { w, h, on: top };
      };
      img.src = ownCopy(url);
    }
    return grounds[url];
  }
  function inArea(loc, x, y) {
    const g = groundOf(loc);
    if (!g) return x > loc.x + loc.width * 0.08 && x < loc.x + loc.width * 0.92 &&
      y > loc.y + loc.height * 0.3 && y < loc.y + loc.height * 0.98;
    const d = doorOf(loc);                            // where its path comes in is always the way in
    if (Math.hypot(x - d.x, y - d.y) < 18) return true;
    const cx = Math.floor((x - loc.x) / loc.width * g.w), cy = Math.floor((y - loc.y) / loc.height * g.h);
    return cx >= 0 && cy >= 0 && cx < g.w && cy < g.h && g.on[cy * g.w + cx] === 1;
  }
  // the nearest bit of an open-air place's own ground to a point (someone's standing spot)
  function onGround(loc, p) {
    const g = groundOf(loc);
    if (!g || inArea(loc, p.x, p.y)) return p;
    let best = null;
    for (let y = 0; y < g.h; y++) for (let x = 0; x < g.w; x++) {
      if (!g.on[y * g.w + x]) continue;
      const q = { x: loc.x + (x + 0.5) / g.w * loc.width, y: loc.y + (y + 0.5) / g.h * loc.height }, d = Math.hypot(q.x - p.x, q.y - p.y);
      if (!best || d < best.d) best = { q, d };
    }
    return best ? best.q : p;
  }
  function onWalkway(x, y) {
    const pl = mapData.plaza;
    if (pl && Math.hypot(x - pl.cx, y - pl.cy) < pl.r) return true;
    for (const w of walkways) {
      if (x < w.x1 || x > w.x2 || y < w.y1 || y > w.y2) continue;
      for (let i = 1; i < w.pts.length; i++) if (segDist(x, y, w.pts[i - 1], w.pts[i]) < w.half) return true;
    }
    for (const fp of footpaths) for (let i = 1; i < fp.length; i++) if (segDist(x, y, fp[i - 1], fp[i]) < 13) return true;
    for (const l of mapData.locations) if (l.indoor === false && l.visible && inArea(l, x, y)) return true;
    return false;
  }
  function blocked(x, y) {
    if (!inOpenLand(x, y)) return true;                // land god mode has not opened yet
    return !onWalkway(x, y);
  }

  let entering = false;
  function steerPlayer(dt) {
    const o = people.__player;
    if (!o || o.x === null || room.loc || entering) return;
    const k = keyDir();
    if (!k.any) {
      pushing = 0;
      if (o.free && !o.path.length && o.el.classList.contains("walking")) { o.el.classList.remove("walking"); pose(o, 0, 0, 0); }
      return;
    }
    if (me.busy) return pushOff(true);
    if (me.game_over) return;
    if (o.path.length) { o.path = []; o.goal = o.location_id; }   // the keys take over from a walk
    if (o.inside) setInside(o, false);
    o.free = true;
    const step = PLAYER_SPEED * dt, ox = o.x, oy = o.y;
    const stuck = blocked(o.x, o.y);                 // somehow off the road: any step gets you back
    const nx = o.x + k.dx * step, ny = o.y + k.dy * step;
    if (stuck || !blocked(nx, o.y)) o.x = nx;
    if (stuck || !blocked(o.x, ny)) o.y = ny;
    if (!stuck && Math.hypot(o.x - ox, o.y - oy) < step * 0.5) {
      // hardly moved: the path bends away from your keys (a slanted door path, a curve), so slide along it
      const len = Math.hypot(k.dx, k.dy) || 1, base = Math.atan2(k.dy / len, k.dx / len);
      for (const turn of [0.45, -0.45, 0.9, -0.9, 1.35, -1.35]) {
        const ax = Math.cos(base + turn) * step, ay = Math.sin(base + turn) * step;
        if (!blocked(ox + ax, oy + ay)) { o.x = ox + ax; o.y = oy + ay; break; }
      }
    }
    if (!o.walk && Math.abs(k.dx) > 0.1) o.el.classList.toggle("face-right", k.dx > 0);
    o.el.classList.add("walking");
    pose(o, k.dx, k.dy, Math.hypot(o.x - ox, o.y - oy) || 0.0001);
    place(o);
    follow(o.x, o.y - SPRITE_H / 2);

    // touching a building's door: go in
    for (const loc of mapData.locations) {
      if (loc.indoor === false || !loc.visible) continue;
      const d = doorOf(loc);
      const out = outside(loc, 1);                // which way the door path leads out
      const towards = (out.x - d.x) * k.dx + (out.y - d.y) * k.dy <= 0;   // not walking out along it
      if (Math.hypot(o.x - d.x, o.y - d.y) < 14 && towards) return enter(loc);
    }
    // stepping into an open-air place: you are there now
    const open = mapData.locations.find((l) => l.indoor === false && l.visible && inArea(l, o.x, o.y));
    // (also when you come back to the one you just left: its close-up opens again once you have
    // stepped off its ground, though as far as the server knows you never went anywhere else)
    if (!open) o.steppedOut = null;
    if (open && open.id !== o.steppedOut && (open.id !== o.location_id || open.interior_url)) return enter(open);
    // still with the people of the place you were at?
    const at = locById[o.location_id];
    o.away = !(at && (at.indoor === false ? inArea(at, o.x, o.y) : Math.hypot(o.x - doorOf(at).x, o.y - doorOf(at).y) < 50));
  }

  // tell the server where you went in (it says no when the place is full)
  async function enter(loc) {
    const o = people.__player;
    if (shut[loc.id] && !loc.ruined && !Object.values(people).some((p) => p.follow)) {   // also the place you just left
      toast("🔒 " + shut[loc.id], "warning");
      Object.assign(o, outside(loc, 26)); place(o);
      return;
    }
    if (loc.ruined) {                                  // collapsed in god mode: nothing to go into
      toast(`${loc.name} is only ruins now`, "warning");
      Object.assign(o, outside(loc, 26)); place(o);
      return;
    }
    entering = true;
    o.el.classList.remove("walking");
    pose(o, 0, 0, 0);
    try {
      if (loc.id !== o.location_id) {
        const r = await api("POST", "/api/player/move", { location_id: loc.id });
        if (!r.ok) {
          toast(r.data?.error?.message || `You can't go into ${loc.name} right now`, "warning");
          if (loc.indoor !== false) { Object.assign(o, outside(loc, 26)); place(o); }    // step back from the door
          return;
        }
        addLocalLog("action", `You go into ${loc.name}.`);
      }
      o.location_id = loc.id; o.goal = loc.id; o.free = true; o.away = false;
      o.node = mapData.nav.doors[loc.id];
      if (loc.indoor !== false) { setInside(o, true); openRoom(loc); }
      else if (loc.interior_url) openRoom(loc, sideOf(loc, o.x, o.y));   // the square up close, from the side you came
      updateOccupancy();
      if (Object.values(people).some((p) => p.follow)) refreshPeople();   // whoever walks with you comes in too
    } finally {
      entering = false;
      keys.clear();
    }
  }

  // ================================================================ inside a building
  // The room opens in a window over the map. You walk in it with the same keys, on the floor
  // only: furniture and walls are in the way (each room has a small floor grid, white = floor,
  // from scripts/make_interiors_ai.py). Walk down into the door to go back out. The people in
  // the building are in the room doing what they do: working at the back, eating, sleeping,
  // or wandering about, and they walk around the furniture too.
  const roomBox = $("room"), stage = $("room-stage"), roomView = $("room-view");
  // ---- the card table (cards.js): click on it, walk over, sit down
  const cards = !$("card-table") ? { isOpen: () => false, atTable: () => false, close() {} } : window.CardTable({ api, toast, esc, people, box: $("card-table"), coins: () => me?.money ?? 0,
    others: () => Object.keys(room.people).filter((id) => id !== "__player" && room.people[id].mode !== "sleep"),
    onSeats: gatherRound, onClose: leaveTable,
    onChange: (d) => { showBelongings(d); if (d.clock) setClock(d.clock); if (d.needs) { me.needs = d.needs; renderNeeds(d.needs); } } });
  // who sits where round the green table: you at the front of the left bench, the dealer at its head
  // (ROOM_SPOTS.<place>.cards.chairs), the others on what is left
  let cardChairs = {};
  const COME = ["Deal me in!", "Room for one more?", "Cards? I'm in.", "Mind if I join you?", "One round. Just one.", "Shove over a bit."];
  async function gatherRound(ids, dealer) {
    const at = room.loc && ROOM_SPOTS[rk(room.loc.id)]?.cards?.chairs, was = cardChairs;
    cardChairs = {};
    stage.classList.add("at-cards");
    if (!at) return;
    const place = (s) => (s.face ? seatPlace({ box: [0, 0, 1, 1], ...s }) : { ...nearestFloor(s), up: s.up });
    if (dealer) cardChairs[dealer] = place(at.dealer);
    const free = at.mates.map((s, i) => i).filter((i) => !ids.some((id) => was[id]?.n === i));
    for (const id of ids) { const n = was[id]?.n ?? free.shift(); if (n != null) cardChairs[id] = { ...place(at.mates[n]), n }; }
    syncRoom();
    const coming = ids.concat(dealer || []).filter((id) => !was[id] && room.people[id]?.path.length);
    coming.filter((id) => id !== dealer).slice(0, 2).forEach((id, i) => setTimeout(() => cards.isOpen() && room.people[id] && say(id, COME[(hash(id) + clockDay) % COME.length]), 300 + i * 1100));
    const until = performance.now() + 9000, loc = room.loc;
    while (room.loc === loc && performance.now() < until && coming.some((id) => room.people[id]?.path.length)) await new Promise((r) => setTimeout(r, 100));
    await new Promise((r) => setTimeout(r, 900));        // everybody sits: a look at the table before you play
  }
  function leaveTable() {
    cardChairs = {};
    stage.classList.remove("at-cards");
    const you = room.people.__player;
    if (!you || !room.loc) return;
    sitOn(you.el, null);
    const out = room.grid && wayOut(you);
    if (out) you.path = [out];
    syncRoom();
  }
  function drawCardSpot() {
    stage.querySelectorAll(".card-spot, .card-tag").forEach((e) => e.remove());
    if (room.loc?.type !== "tavern" || !cards.open) return;
    const [x1, y1, x2, y2] = ROOM_SPOTS[rk(room.loc.id)]?.cards?.box || [0.44, 0.60, 0.51, 0.70];
    const spot = Object.assign(document.createElement("button"), { type: "button", className: "card-spot", title: "Sit down and play blackjack" });
    spot.innerHTML = '<i class="pc back"></i><i class="pc back"></i><i class="pc back"></i>';
    spot.style.cssText = `left:${x1 * 100}%;top:${y1 * 100}%;width:${(x2 - x1) * 100}%;height:${(y2 - y1) * 100}%`;
    const tag = Object.assign(document.createElement("button"), { type: "button", className: "card-tag", textContent: "🃏 Blackjack" });
    tag.style.cssText = `left:${(x1 + x2) * 50}%;top:${y2 * 100 + 1.5}%`;
    for (const b of [spot, tag]) b.addEventListener("click", goToCards);
    stage.append(spot, tag);
  }
  async function goToCards() {
    const loc = room.loc, you = room.people.__player;
    if (!you || cards.isOpen() || you.toCards) return;
    if (tied()) return busyHint();
    if (offline()) return;
    you.toCards = true;
    const mine = ROOM_SPOTS[rk(loc.id)]?.cards?.chairs?.you, seat = mine && seatPlace({ box: [0, 0, 1, 1], ...mine });
    you.path = seat ? pathToSeat(you, seat) : roomPath(you, nearestFloor({ fx: 0.475, fy: 0.72 }));
    if (seat) sitOn(you.el, seat);
    const until = performance.now() + 5000;
    while (you.path.length && room.loc === loc && performance.now() < until) await new Promise((r) => setTimeout(r, 80));
    you.toCards = false;
    if (room.loc === loc && room.people.__player === you && !tied() && !keyDir().any) cards.open();
    else if (room.people.__player === you && !me.busy) sitOn(you.el, null);
  }
  const room = { loc: null, people: {}, grid: null, spawn: { fx: 0.5, fy: 0.85 } };
  // ---- swings, hoops, chess boards... in the open-air places (facilities.js)
  const facilities = window.Facilities({ room, stage, hash, personH: () => personH(), pace: () => clockSpeed || 0, seatPlace: (s) => seatPlace({ box: [0, 0, 0, 0], ...s }),
    sitOn: (el, seat) => sitOn(el, seat), pose: (...a) => pose(...a), roomPlace: (r) => roomPlace(r) });
  const facPath = (r, s) => [...roomPath(r, nearestFloor(s.from || s)), ...(s.from && !s.loop ? [facilities.place(s)] : [])];
  const FLOOR = { x1: 0.12, x2: 0.88, y1: 0.4, y2: 0.88 };      // used only when a room has no grid
  const SPEED = 0.3;                            // fraction of the room width per second
  const WORK_ANIM = { gym: "lift", music_hall: "sway", workshop: "hammer", school: "write", library: "read",
    cinema: "sit", chapel: "sit", salon: "snip", clinic: "work" };

  // ---- what people hold in a room, in their hands.
  // Every walk sheet is made from one template (data/templates/walk_template.png, scripts/add_npc.py),
  // so on every person the hands hang at the same spot of the front-facing frame. The CSS draws
  // hands right over them (.held .hand) and puts the thing between them, so a new NPC needs nothing
  // extra: the skin colour of the drawn hands is read from their own sheet (skinOf).
  // kinds: book (reading, pages turn), pad (notepad + pencil), item (held in both hands),
  //        tool (one-handed: hammer, scissors), bells (dumbbells), food (lifted to the mouth)
  const HELD_ITEM = { bakery: "🥖", cafe: "☕", town_hall: "📜", store: "📦", flower: "💐", tavern: "🍺",
    clinic: "📋", post: "✉️", library: "📚", cinema: "🍿", museum: "📜", hotel: "🗝️", music_hall: "🎵", salon: "🧴", gym: "📋", chapel: "🕯️", apartment: "☕", farm: "🥕" };
  const HELD_TOOL = { hammer: "🔨", snip: "✂️", dig: "⛏️" };
  const FOOD = { bakery: "🥐", cafe: "🥪", tavern: "🍲", farm: "🍎", park: "🥪", square: "🥪", tea_house: "🍵", ice_cream: "🍦" };
  // what their plan says they eat ("Eating a sandwich on a bench") wins over what the place serves
  const FOOD_WORDS = [[/sandwich/i, "🥪"], [/coffee|latte|tea\b/i, "☕"], [/bread|bun|roll\b/i, "🍞"], [/soup|stew/i, "🍲"],
    [/pie\b/i, "🥧"], [/cake|pastr|croissant/i, "🥐"], [/ice cream/i, "🍦"], [/apple/i, "🍎"], [/pizza/i, "🍕"], [/noodle/i, "🍜"]];
  const MEAL_WORDS = [[/breakfast/i, "🍞"], [/lunch/i, "🥪"], [/dinner/i, "🥄"], [/snack/i, "🍪"]];     // (at home)
  function heldFor(o, loc, mode) {
    if (weds(o, loc)) return { kind: "item", thing: "💐" };
    if (o.anim === "festival") { const t = festHold(o); return t ? { kind: "item", thing: t } : null; }
    if (mode === "eat") return { kind: "food", thing: FOOD_WORDS.find(([re]) => re.test(o.activity || ""))?.[1] ||
      (loc.id !== o.home && FOOD[loc.type]) || FOOD[loc.id] || MEAL_WORDS.find(([re]) => re.test(o.activity || ""))?.[1] || "🍎" };
    if (mode !== "work") return null;
    const wk = workKind(o, loc);
    if (wk === "read") return { kind: "book" };
    if (wk === "write") return { kind: "pad" };
    if (wk === "lift") return { kind: "bells" };
    if (HELD_TOOL[wk]) return { kind: "tool", thing: HELD_TOOL[wk] };
    if (wk === "sway" || wk === "wash" || loc.type === "pool") return null;       // (the lifeguard sits on the high chair and watches)
    if (loc.type === "farm" && /feed/i.test(o.activity || "")) return { kind: "item", thing: "🌾" };
    const thing = HELD_ITEM[loc.type];
    return thing ? { kind: "item", thing } : null;
  }
  // you, while you use a place (busy): the same hands and things as everyone else
  const PLAYER_ACTION = {
    buy_bread: { mode: "eat", held: { kind: "food", thing: "🍞" } }, cafe_meal: { mode: "eat", held: { kind: "food", thing: "🥪" } },
    hot_dinner: { mode: "eat", held: { kind: "food", thing: "🍲" } }, buy_snack: { mode: "eat", held: { kind: "food", thing: "🥨" } },
    fresh_food: { mode: "eat", held: { kind: "food", thing: "🥕" } }, inn_breakfast: { mode: "eat", held: { kind: "food", thing: "🥞" } },
    fair_stalls: { mode: "eat", held: { kind: "food", thing: "🍡" } },
    cook: { mode: "work", work: "work", held: { kind: "item", thing: "🍳" } },
    shift: { mode: "work", work: "work", held: { kind: "item", thing: "📦" } },
    shower: { mode: "work", work: "wash" },
    eat_item: { mode: "eat", item: true }, enjoy_item: { mode: "work", work: "read", item: true },
    pass_out: { mode: "sleep" },                                     // where you dropped, not in a bed
    sleep: { mode: "sleep" }, inn_room: { mode: "sleep" },
    read: { mode: "work", work: "read", held: { kind: "book" } },
    take_class: { mode: "work", work: "write", held: { kind: "pad" } }, festival_signup: { mode: "work", work: "write", held: { kind: "pad" } },
    workout: { mode: "work", work: "lift", held: { kind: "bells" } },
    repairs: { mode: "work", work: "hammer", held: { kind: "tool", thing: "🔨" } },
    buy_flowers: { mode: "work", work: "work", held: { kind: "item", thing: "💐" } },
    send_letter: { mode: "work", work: "work", held: { kind: "item", thing: "✉️" } },
    movie: { mode: "work", work: "sit", held: { kind: "item", thing: "🍿" } },
    pray: { mode: "work", work: "sit", held: { kind: "item", thing: "🕯️" } },
    haircut: { mode: "work", work: "sit" }, see_doctor: { mode: "work", work: "sit" },
    concert: { mode: "rest" }, exhibits: { mode: "home" }, visit: { mode: "home" },
    swim: { mode: "swim" },                                          // into the water (the pool's picture)
    fountain: { mode: "work", work: "sit" }, stroll: { mode: "wander" }, fire_tour: { mode: "wander" },
    farm_work: { mode: "work", work: "dig", held: { kind: "tool", thing: "⛏️" } },
    mill_work: { mode: "work", work: "work", held: { kind: "item", thing: "🌾" } },
    tend_plants: { mode: "work", work: "snip", held: { kind: "tool", thing: "✂️" } },
    go_fishing: { mode: "work", work: "work", held: { kind: "item", thing: "🎣" } },
    browse_books: { mode: "work", work: "read", held: { kind: "book" } },
    buy_toy: { mode: "work", work: "work", held: { kind: "item", thing: "🧸" } },
    pay_respects: { mode: "work", work: "work", held: { kind: "item", thing: "💐" } },
    hot_bath: { mode: "swim" },
    tea_and_cake: { mode: "eat", held: { kind: "food", thing: "🍵" } }, ice_cream: { mode: "eat", held: { kind: "food", thing: "🍦" } },
    grilled_fish: { mode: "eat", held: { kind: "food", thing: "🐟" } },
    picnic: { mode: "eat", held: { kind: "food", thing: "🥪" } },
    // (at the park's own things, facilities.js; this is what you do where there are none)
    swing: { mode: "wander" }, slide: { mode: "wander" }, hoops: { mode: "wander" }, park_chess: { mode: "work", work: "sit" }, feed_ducks: { mode: "home" },
    carousel: { mode: "wander" }, ferris_wheel: { mode: "wander" }, archery: { mode: "wander" }, ring_toss: { mode: "wander" }, campfire: { mode: "eat", held: { kind: "food", thing: "🍢" } },
    pick_apples: { mode: "wander" }, hay_maze: { mode: "wander" }, tyre_swing: { mode: "wander" }, volleyball: { mode: "wander" }, hot_tub: { mode: "work", work: "sit" }, water_slide: { mode: "wander" },
    busk: { mode: "work", work: "sing", held: { kind: "food", thing: "🎤" } }, sunbathe: { mode: "rest" },
  };
  // where in a room picture a function is done, when it needs one piece of furniture
  // (fractions of the room picture; the feet go there). Rooms not listed use the general spots.
  // "sleep" is the pillow of the room's bed: whoever sleeps there (you or the owner) lies in it,
  // head on the pillow. "lie" is which way the bed runs: -90 = pillow on the left, body towards
  // the right; 90 = the other way round; 0 = pillow at the top, seen from the foot end. "fold" is
  // where the bed's own turned-down blanket starts (x, or y when lie is 0): it covers them from there.
  // Big places are bigger than the window: the picture is this many times as wide as what you see, people
  // keep their size, and the view follows you (moveView). A funeral or a fair has the whole town in it.
  const BIG = 3.85;
  const ZOOM = { cemetery: BIG, plaza: BIG, fair: BIG, park: BIG, farm: BIG, pool: BIG, music_hall: 1.35, chapel: 1.35, town_hall: 1.3 };
  const zoom = () => ZOOM[room.loc?.type] || 1;
  const personH = () => 0.16 / zoom();               // a person's height / the room picture's (sizeRoom --ph)
  // the view moves, or whoever speaks does: their words stay inside it while they do
  setInterval(() => {
    if (!room.loc) return;
    const s = roomView.getBoundingClientRect();
    for (const r of Object.values(room.people)) {
      const rb = r.said?.isConnected && r.said.firstElementChild;
      if (!rb) continue;
      const b = rb.getBoundingClientRect();
      const fit = b.left < s.left ? s.left - b.left + 4 : b.right > s.right ? s.right - b.right - 4 : 0;
      if (Math.abs(fit) > 1) rb.style.setProperty("--dx", (parseFloat(rb.style.getPropertyValue("--dx")) || 0) + fit + "px");
    }
  }, 250);
  // Your own funeral: you are not there to be followed, so the view goes up to your grave and the people
  // round it by itself; the walking keys look round.
  function spirit(dt) {
    const k = keyDir(), g = graveAt(), aspect = (stage.clientWidth || 1) / Math.max(1, stage.clientHeight);
    const e = room.eye ||= { ...room.spawn, held: false };
    if (k.any) {
      e.held = true;
      e.fx = Math.min(1, Math.max(0, e.fx + k.dx * 0.5 / zoom() * dt));
      e.fy = Math.min(1, Math.max(0, e.fy + k.dy * 0.5 / zoom() * aspect * dt));
    } else if (!e.held) {
      const f = Math.min(1, dt * 1.4);
      e.fx += (g.fx - e.fx) * f; e.fy += (g.fy + 0.24 / zoom() - e.fy) * f;      // the stone above, everybody in front of it
    }
    return e;
  }
  function moveView(you) {
    const vw = roomView.clientWidth, vh = roomView.clientHeight, sw = stage.clientWidth, sh = stage.clientHeight;
    // you are in the middle: under the open sky always (the belt of woods round a place is as wide as half the
    // window, scripts/make_open_scenes.py), in a hall the view stops at its walls
    // (whole pixels, like your own place in roomPlace: half a pixel more or less and you tremble as you walk)
    const at = (mid, size, all) => Math.round(Math.min(0, Math.max(size - all, Math.round(size / 2) - mid)));
    const t = zoom() === 1 ? "" : `translate(${at(Math.round(you.fx * sw), vw, sw)}px, ${at(Math.round(you.fy * sh) - Math.round(personH() * sh / 2), vh, sh)}px)`;
    if (stage.style.transform !== t) stage.style.transform = t;
  }
  const ROOM_SPOTS = {
    player_home: { sleep: { fx: 0.266, fy: 0.29, lie: 0, fold: 0.335, wed: [0.245, 0.299] }, cook: { fx: 0.70, fy: 0.46 } },   // the bed, the stove
    alice_home: { sleep: { fx: 0.14, fy: 0.64, lie: -90, fold: 0.163 } },
    bob_home: { sleep: { fx: 0.216, fy: 0.388, lie: -90, fold: 0.255 } },
    carol_home: { sleep: { fx: 0.125, fy: 0.335, lie: -90, fold: 0.148 } },
    grace_home: { sleep: { fx: 0.21, fy: 0.315, lie: -90, fold: 0.238 } },
    eve_home: { sleep: { fx: 0.911, fy: 0.626, lie: 90, fold: 0.878 } },
    frank_home: { sleep: { fx: 0.092, fy: 0.42, lie: -90, fold: 0.115 } },
    // the houses god mode builds; "second": the other pillow of a double bed
    house_v1: { sleep: { fx: 0.22, fy: 0.305, lie: 0, fold: 0.34, second: { fx: 0.287 } } },
    house_v2: { sleep: { fx: 0.125, fy: 0.52, lie: -90, fold: 0.148, second: { fy: 0.455 } } },
    house_v3: { sleep: { fx: 0.13, fy: 0.37, lie: -90, fold: 0.158 } },
    house_v4: { sleep: { fx: 0.177, fy: 0.262, lie: 0, fold: 0.29, second: { fx: 0.243 } } },
    house_v5: { sleep: { fx: 0.585, fy: 0.25, lie: 0, fold: 0.275 } },
    clinic: { sleep: { fx: 0.885, fy: 0.73, lie: 90, fold: 0.862 } },       // the patients' bed: whoever is ill lies there
    // the open-air scenes: beside the market stalls, the fair's stalls and carts ("stalls": whoever sells stands there)
    square: { gather: { fx: 0.5, fy: 0.62 }, stalls: [[0.308, 0.46], [0.6915, 0.46], [0.308, 0.562], [0.6915, 0.562], [0.374, 0.46], [0.627, 0.46], [0.374, 0.562], [0.627, 0.562]].map(([fx, fy]) => ({ fx, fy })) },
    festival_ground: { gather: { fx: 0.5, fy: 0.5 }, stalls: [[0.256, 0.512], [0.276, 0.512], [0.368, 0.512], [0.765, 0.665], [0.785, 0.765]].map(([fx, fy]) => ({ fx, fy })) },
    // "posts": where the people who work here stand (rooms without them: the back of the room).
    // The music hall's stage is not floor (the walk grid stops at its edge): they walk to the
    // front of it, then step up to the piano, the mic or the drums.
    music_hall: { front: { fx: 0.5, fy: 0.47 },
      posts: [[0.37, 0.37], [0.535, 0.385], [0.625, 0.375], [0.45, 0.385]].map(([fx, fy]) => ({ fx, fy })) },
    // Behind a counter (posts with "in"): the floor there is not on the walk grid, so they go round
    // the counter's open end ("front") and step in, and back out the same way. "counter": the
    // furniture between them and you, [x1, x2, top] (top = the back edge of what stands there, in
    // the picture): whoever is behind it is hidden below that line, as a table hides a sitter. The
    // post's fy is a little below that line: the counter hides their legs (a quarter to a third of
    // them; the puppets' heads are big, more would leave a head on the counter). "served": where
    // customers stand, in front of it.
    cafe: { front: { fx: 0.585, fy: 0.37 }, counter: [[0.16, 0.44, 0.335], [0.44, 0.565, 0.28]], served: 0.455,
      posts: [{ fx: 0.365, fy: 0.38, in: true }] },            // at the espresso machine, clear of the till
    // "cards": the table with the green cloth, [x1, y1, x2, y2]; "chairs": the places round it (at + face = on a bench, fx + fy = standing)
    tavern: { front: { fx: 0.70, fy: 0.38 }, counter: [[0.32, 0.68, 0.285]], served: 0.43,
      posts: [{ fx: 0.50, fy: 0.325, in: true }, { fx: 0.36, fy: 0.37 }],   // behind the bar; its far end
      cards: { box: [0.806, 0.70, 0.869, 0.848], chairs: { you: { at: [0.77, 0.83], face: "right" }, dealer: { fx: 0.8375, fy: 0.665 },
        mates: [{ at: [0.892, 0.83], face: "left" }, { at: [0.77, 0.73], face: "right" }, { at: [0.892, 0.73], face: "left" }, { fx: 0.8375, fy: 0.9, up: true }] } } },
    // the floor behind the bakery's counter shows in the picture (and is on the walk grid): Alice
    // stands there in front of the oven, nothing hides her; customers stay on their side
    tea_house: { front: { fx: 0.57, fy: 0.42 }, counter: [[0.145, 0.525, 0.283]], served: 0.45,
      posts: [{ fx: 0.335, fy: 0.325, in: true }] },          // between the jars and the kettle
    // the glass cases and the counter reach from wall to wall: in by the end of the stools
    ice_cream: { front: { fx: 0.41, fy: 0.49 }, counter: [[0.18, 0.40, 0.37]], served: 0.57,
      posts: [{ fx: 0.30, fy: 0.42, in: true }] },
    toy_shop: { front: { fx: 0.73, fy: 0.43 }, counter: [[0.72, 0.92, 0.468]], served: 0.66,
      posts: [{ fx: 0.75, fy: 0.51, in: true }] },            // beside the till
    bathhouse: { bath: [0.225, 0.165, 0.775, 0.275], front: { fx: 0.60, fy: 0.76 }, counter: [[0.605, 0.745, 0.797]], served: 0.70,
      posts: [{ fx: 0.66, fy: 0.84, in: true }] },            // at the desk by the towels
    bookshop: { posts: [{ fx: 0.15, fy: 0.56 }] },             // on the rug behind the desk
    flower_shop: { posts: [{ fx: 0.74, fy: 0.45 }] },          // at the table where the bouquets are tied
    bakery: { served: 0.53, posts: [{ fx: 0.58, fy: 0.315 }], shift: { fx: 0.46, fy: 0.315 } },
    post_office: { front: { fx: 0.62, fy: 0.40 }, counter: [[0.0, 0.53, 0.355], [0.53, 0.59, 0.26]], served: 0.57,
      posts: [{ fx: 0.33, fy: 0.41, in: true }] },            // at the pigeonholes, between the parcels
    // by the mayor's desk, not by the bookcases in the corner
    // "stairs": the bedrooms are up there. Whoever goes to bed (or to wash) walks up and is gone
    apartment: { stairs: { fx: 0.815, fy: 0.455 } },
    hotel: { stairs: { fx: 0.845, fy: 0.50 }, front: { fx: 0.47, fy: 0.36 }, counter: [[0.49, 0.665, 0.222]], served: 0.40,
      posts: [{ fx: 0.60, fy: 0.275, in: true }] },            // behind the front desk
    general_store: { posts: [{ fx: 0.375, fy: 0.475 }], shift: { fx: 0.62, fy: 0.475 } },   // between the counter and the shelves
    salon: { posts: [[0.44, 0.475], [0.565, 0.475]].map(([fx, fy]) => ({ fx, fy })) },    // beside the two chairs
    cinema: { posts: [{ fx: 0.315, fy: 0.80 }] },           // by the popcorn stand
    chapel: { posts: [{ fx: 0.50, fy: 0.475 }] },            // in front of the altar, facing the pews
    museum: { posts: [{ fx: 0.50, fy: 0.52 }] },             // between the glass cases
    // "stations": what people work out on, each at its own thing in the picture ("off": that spot is
    // on the equipment, not on the floor). "belt": the treadmill's belt, corners in the picture
    gym: { posts: [{ fx: 0.61, fy: 0.64 }], stations: [
      { kind: "run", fx: 0.2125, fy: 0.378, off: true, belt: [[234, 266], [300, 266], [290, 345], [212, 345]] },
      { kind: "run", fx: 0.307, fy: 0.378, off: true, belt: [[346, 266], [408, 266], [404, 345], [330, 345]] },
      { kind: "run", fx: 0.403, fy: 0.378, off: true, belt: [[456, 266], [512, 266], [521, 345], [447, 345]] },
      { kind: "box", fx: 0.252, fy: 0.625, off: true },
      { kind: "squat", fx: 0.548, fy: 0.465 }, { kind: "press", fx: 0.715, fy: 0.465 },
      { kind: "curl", fx: 0.76, fy: 0.64 }, { kind: "raise", fx: 0.72, fy: 0.84 },
      { kind: "stretch", fx: 0.185, fy: 0.87 }, { kind: "jacks", fx: 0.355, fy: 0.80 },
      { kind: "drink", fx: 0.865, fy: 0.90 }] },
    farm: { posts: [[0.2112, 0.27], [0.268, 0.33], [0.3252, 0.27]].map(([fx, fy]) => ({ fx, fy })) },   // on the paths by the beds
    town_hall: { posts: [[0.62, 0.34], [0.385, 0.34]].map(([fx, fy]) => ({ fx, fy })) },
    // at the workbench in the middle and the small one at the back (not in the lumber)
    workshop: { repairs: { fx: 0.36, fy: 0.47 }, posts: [[0.36, 0.47], [0.574, 0.37]].map(([fx, fy]) => ({ fx, fy })) },
  };
  // ---- a festival, close up: everyone has something to do ("kind": the motion, style.css "festival
  // motions"; "mirror": turned to the right instead of the left; "off": not on the floor, e.g. a stage;
  // "ring": one of those dancing round in a circle). People take the first free place in this order and
  // go on to another after a while; whoever finds none strolls about, as before.
  const at = (kind, list, more = {}) => list.map(([fx, fy, mirror]) => ({ kind, fx, fy, mirror: !!mirror, ...more }));
  const ring = (n, fx, fy, rx, ry) => Array.from({ length: n }, (_, i) => ({ kind: "ring", ring: { i, n, fx, fy, rx, ry }, fx: fx + rx * Math.cos(i / n * 6.283), fy: fy + ry * Math.sin(i / n * 6.283) }));
  const tug = (fx, fy) => at("tug", [[fx - .012, fy, 1], [fx + .012, fy], [fx - .024, fy, 1], [fx + .024, fy], [fx - .036, fy, 1], [fx + .036, fy]], { rope: true });
  const FEST_PLAN = {
    market: {
      plaza: [...at("hawk", [[.308, .46], [.6915, .46], [.308, .562], [.6915, .562], [.374, .46], [.627, .46], [.374, .562], [.627, .562]], { seller: true }),
        ...at("haggle", [[.332, .478], [.668, .478, 1], [.332, .58], [.668, .58, 1]]),
        ...at("juggle", [[.45, .605]]), ...at("clap", [[.427, .60, 1], [.473, .612]], { side: true }),
        ...at("fiddle", [[.55, .60]]), ...at("jig", [[.53, .625], [.562, .63]]),
        ...at("toss", [[.447, .52, 1], [.553, .52]]), ...at("snack", [[.42, .43], [.58, .43], [.40, .35], [.60, .39], [.46, .655]])],
    },
    lantern: {
      plaza: [...at("release", [[.42, .42], [.58, .42], [.41, .58], [.59, .58], [.46, .62], [.54, .62]]),
        ...at("wish", [[.446, .50, 1], [.554, .50], [.452, .54, 1], [.548, .54]]), ...at("fiddle", [[.40, .35]]), ...at("toss", [[.455, .425, 1], [.545, .425]])],
    },
    harvest: {
      fair: [...at("guitar", [[.470, .312], [.527, .312]], { off: true }), ...at("sing", [[.4975, .322]], { off: true }),
        ...tug(.286, .615).slice(0, 4), ...ring(4, .50, .50, .034, .034),
        ...at("roast", [[.2535, .742, 1], [.300, .742]]), ...at("pie", [[.665, .715], [.665, .775], [.76, .735]]), ...tug(.286, .615).slice(4), ...ring(3, .50, .50, .034, .034),
        ...at("cheer", [[.44, .425], [.56, .425]]), ...at("jig", [[.47, .435], [.53, .435]]), ...at("juggle", [[.36, .56]]), ...at("roast", [[.2766, .760]], { front: true }),
        ...at("snack", [[.765, .665], [.785, .765], [.33, .53]]), ...at("clap", [[.445, .535, 1], [.555, .535]], { side: true })],
    },
    music: {
      music_hall: [...at("sing", [[.50, .405]], { off: true }), ...at("guitar", [[.43, .395]], { off: true }),
        ...at("jig", [[.475, .605], [.53, .605]]), ...ring(8, .50, .61, .115, .085),
        ...at("clap", [[.30, .82], [.70, .82], [.225, .80], [.775, .80]]), ...at("twist", [[.375, .82], [.625, .82]])],
      plaza: [...at("fiddle", [[.690, .7125]], { off: true }), ...at("guitar", [[.728, .7125]], { off: true }), ...at("sing", [[.709, .7235]], { off: true }), ...ring(8, .50, .665, .036, .030), ...at("jig", [[.492, .667], [.508, .667]]),
        ...at("twist", [[.42, .62], [.44, .67], [.56, .62], [.45, .72]]), ...at("clap", [[.56, .66], [.555, .70], [.61, .60], [.65, .62]])],
    },
  };
  // held somewhere else (god mode can hold any festival anywhere): these, wherever there is floor
  const FEST_KINDS = { market: ["hawk", "snack", "juggle", "clap", "jig", "fiddle"], lantern: ["release", "wish", "release", "fiddle"],
    harvest: ["jig", "snack", "clap", "pie", "cheer", "guitar", "juggle", "twist"], music: ["jig", "twist", "clap", "guitar", "cheer", "sing"] };
  const FEST_SPELL = 50;                             // game minutes at one thing
  function festPlan() {
    const own = FEST_PLAN[festival.id]?.[room.loc.type];
    if (own) return own;
    const kinds = FEST_KINDS[festival.id];
    if (!kinds || !room.grid) return null;
    const key = festival.id + room.loc.id;
    if (room.plan?.key !== key) {
      const cells = roomyCells().map(([x, y]) => cellCentre(x, y)), spots = [];
      for (let i = 0; i < cells.length && spots.length < 24; i++) {
        const c = cells[(i * 37 + 11) % cells.length];
        if (!crowded(c, spots.map((q) => ({ ...q, sits: false })), 0.11 / zoom()) && Math.hypot(c.fx - room.spawn.fx, c.fy - room.spawn.fy) > 0.1 / zoom()) spots.push(c);
      }
      room.plan = { key, list: spots.map((c, i) => ({ kind: kinds[i % kinds.length], ...c })) };
    }
    return room.plan.list;
  }
  function festStation(r, o) {
    if (!festival?.on || festival.id === "funeral" || festival.id === "wedding" || room.loc.id !== festival.venue) return null;
    const all = festPlan();
    if (!all) return null;
    const h = hash(r.id + ":fest"), spell = festival.id + clockDay + ":" + Math.floor((clockMin + h % FEST_SPELL) / FEST_SPELL);
    if (r.spell === spell && (r.station || r.strolls)) return r.station;
    const used = Object.values(room.people).filter((p) => p !== r && !p.leaving).map((p) => p.station);
    const sells = o && STALL.some(([k]) => (o.occupation || "").toLowerCase().includes(k));
    const was = r.station?.kind;
    const free = all.filter((s) => !used.includes(s) && s.kind !== was && (!s.seller || sells) && !(s.rope && o?.child));      // (the rope is at a grown-up's height)
    r.spell = spell; r.strolls = !free.length;
    return (r.station = free[0] || null);
  }
  const festHeld = (s, o) => HOLD[s.kind] === "own" ? { kind: "food", thing: festHold(o) || "🧺" } : HOLD[s.kind] || null;
  const HOLD = { hawk: "own", haggle: { kind: "food", thing: "🧺" }, snack: { kind: "food", thing: "🍡" }, pie: { kind: "both", thing: "🥧" }, roast: { kind: "skewer" }, tug: { kind: "fists" },
    guitar: { kind: "both", thing: "🎸" }, fiddle: { kind: "lefty", thing: "🎻" }, sing: { kind: "food", thing: "🎤" }, juggle: { kind: "juggle" }, toss: { kind: "coin" }, release: { kind: "floatlamp" } };
  // dancing in a ring: round and round, and the other way after a while
  function ringStep(r, dt, aspect, strideLen) {
    const { fx, fy, rx, ry } = r.station.ring, pace = Math.min(3, clockSpeed || 0);
    if (!pace) return;
    // evenly round it, however many there are
    const all = Object.values(room.people).filter((p) => p.station?.ring && !p.path?.length && !p.leaving), i = all.indexOf(r), n = Math.max(3, all.length);
    room.turn = (room.turn || 0) + dt / n * pace ** 0.5 * (Math.floor(performance.now() / 14000) % 2 ? -1 : 1);     // (n of them add up to one turn's step)
    const a = room.turn * 0.95 + i / n * 6.283, to = { fx: fx + rx * Math.cos(a), fy: fy + ry * Math.sin(a) };
    const dx = to.fx - r.fx, dy = (to.fy - r.fy) / aspect, d = Math.hypot(dx, dy), k = Math.min(1, 0.22 * dt * pace ** 0.5 / (d || 1));
    r.fx += dx * k; r.fy += dy * k * aspect;
    r.el.classList.add("walking", "ringing");
    pose(r, dx * k, dy * k, Math.hypot(dx, dy) * k * (stage.clientWidth || 1), strideLen * 0.8);
    roomPlace(r);
  }
  // ---- the gym: everyone on something else, and on to the next thing after a while (GYM_SPELL game
  // minutes). In a contest they all do the same kind of thing: a race on the treadmills or weights.
  const GYM_SPELL = 40;
  const GYM_HOLD = { squat: { kind: "bar" }, press: { kind: "bar" }, curl: { kind: "bells" }, raise: { kind: "bells" },
    box: { kind: "gloves" }, drink: { kind: "food", thing: "🥤" } };
  function gymStation(r, contest) {
    const all = ROOM_SPOTS[rk(room.loc.id)]?.stations;
    if (!all) return null;
    const h = hash(r.id + ":gym"), spell = clockDay + ":" + (contest ? "contest" : Math.floor((clockMin + h % GYM_SPELL) / GYM_SPELL));
    const sip = !contest && (clockMin + h % GYM_SPELL) % GYM_SPELL < 10;      // a drink of water is a short break
    if (r.station && r.spell === spell && (r.station.kind !== "drink" || sip)) return r.station;
    const used = Object.values(room.people).filter((p) => p !== r && !p.leaving).map((p) => p.station);
    const free = all.filter((s) => !used.includes(s) && s !== r.station && (s.kind !== "drink" || sip));
    const kinds = clockDay % 2 ? ["run"] : ["squat", "press", "curl", "raise"];
    const first = contest ? free.filter((s) => kinds.includes(s.kind)) : [];
    const list = first.length ? first : contest ? free.filter((s) => s.kind !== "drink") : free;
    r.spell = spell;
    return (r.station = list.length ? list[hash(r.id + spell) % list.length] : r.station || null);
  }
  // a child at play: juggling, skipping, jumping about, now here, now there (PLAY_SPELL game minutes)
  const PLAY = ["jacks", "juggle", "jig", "jacks", "cheer"], PLAY_SPELL = 12;
  function playStation(r) {
    const spell = "play" + clockDay + ":" + Math.floor((clockMin + hash(r.id) % PLAY_SPELL) / PLAY_SPELL);
    if (r.station && r.spell === spell) return r.station;
    r.spell = spell;
    const friend = Object.values(room.people).find((p) => p !== r && !p.leaving && people[p.id]?.child && p.station);   // near the other children
    let at = randomFloor();
    for (let i = 0; friend && i < 12 && Math.hypot(at.fx - friend.station.fx, at.fy - friend.station.fy) > 0.22; i++) at = randomFloor();
    return (r.station = { kind: PLAY[hash(r.id + spell) % PLAY.length], fx: at.fx, fy: at.fy });
  }
  const stationPath = (r, s) => (s.off ? [...roomPath(r, nearestFloor(s)), s] : roomPath(r, nearestFloor(s)));
  // tug of war: the rope runs through the hands of whoever pulls, both teams and the rope in one step
  function drawRope() {
    const pull = Object.values(room.people).filter((p) => p.station?.rope && !p.path?.length && p.el.dataset.act === "tug");
    let rope = stage.querySelector(".tug-rope");
    const teams = new Set(pull.map((p) => !!p.station.mirror));
    if (teams.size < 2) { rope?.remove(); for (const p of pull) p.el.dataset.idle = "1"; return; }
    if (!rope) { rope = Object.assign(document.createElement("span"), { className: "tug-rope", innerHTML: "<i></i>" }); stage.appendChild(rope); room.tug = 0; }
    const xs = pull.map((p) => p.fx), a = Math.min(...xs) - .014, b = Math.max(...xs) + .014, fy = pull[0].fy;
    Object.assign(rope.style, { left: a * 100 + "%", width: (b - a) * 100 + "%", top: (fy - personH() * .41) * 100 + "%", zIndex: 9 + Math.round(fy * 1000) });
    for (const p of pull) p.el.dataset.idle = "";
    if (room.tug === pull.length) return;
    room.tug = pull.length;
    for (const e of [rope, ...pull.flatMap((p) => [p.el.querySelector(".puppet"), p.el.querySelector(".sprite")])]) for (const an of e?.getAnimations() || []) an.startTime = 0;
  }
  // the things that move with them: a belt under each runner, the bag when somebody hits it
  function drawGym() {
    drawRope();
    const all = ROOM_SPOTS[rk(room.loc?.id)]?.stations || [];
    const on = new Set(Object.values(room.people).filter((p) => p.station && !p.path.length && p.el.dataset.work === p.station.kind).map((p) => p.station));
    for (const s of all) {
      if (s.kind !== "run" && s.kind !== "box") continue;
      const was = stage.querySelector(`.gym-move[data-n="${all.indexOf(s)}"]`);
      if (!on.has(s)) { was?.remove(); continue; }
      if (was) continue;
      const el = document.createElement("span");
      el.className = "gym-move " + (s.kind === "run" ? "gym-belt" : "gym-bag");
      el.dataset.n = all.indexOf(s);
      if (s.belt) el.style.clipPath = `polygon(${s.belt.map(([x, y]) => `${x / 12}% ${y / 8.96}%`).join(",")})`;
      else el.innerHTML = "<i></i><b></b>";
      stage.appendChild(el);
      // the bag jumps when the glove lands: both motions counted from the same moment
      if (s.kind === "box") for (const a of [...stage.querySelectorAll('.room-person[data-act="box"] .puppet'), el.lastChild].flatMap((e) => e.getAnimations())) a.startTime = 0;
    }
  }
  // a free post for a worker (two people never share one)
  function stageSpot(id, locId) {
    const st = ROOM_SPOTS[rk(locId)]?.posts;
    if (!st) return null;
    const used = Object.values(room.people).filter((p) => p.id !== id).map((p) => p.stage);
    if (room.loc.type === "music_hall" && /piano/i.test(people[id]?.activity || "") && !used.includes(0)) return 0;   // the first post is the piano's
    for (const inside of [true, false]) {          // behind the counter first: that is where the work is
      for (let i = 0, h = hash(id); i < st.length; i++) {
        const k = (h + i) % st.length;
        if (!!st[k].in === inside && !used.includes(k)) return k;
      }
    }
    return null;
  }
  // behind a counter: out round its end ("front") before going anywhere else, never through it.
  // r.path already ends where they are going.
  function outFromBehind(r) {
    if (!r.post || r.postOut) return;
    const f = nearestFloor(ROOM_SPOTS[rk(room.loc.id)].front);
    const to = r.path?.length ? r.path[r.path.length - 1] : f;
    r.path = [f, ...roomPath(f, to)];
    r.postOut = true; r.postFront = f;
  }
  // whoever is behind a counter (at their post, or stepping in or out) is hidden below its top
  // edge where it stands in front of them, like the table in front of a sitter
  function behindClip(r) {
    const at = ROOM_SPOTS[rk(room.loc?.id)];
    if (r.postOut && r.path[0] !== r.postFront) { r.post = null; r.postOut = false; }   // round the end: out
    let line = null;
    if (r.post && at?.counter) {
      const stepping = r.postOut || (r.path.length === 1 && r.path[0] === r.post);
      const atPost = !r.path.length && Math.hypot(r.fx - r.post.fx, r.fy - r.post.fy) < 0.06;   // not once they stand elsewhere
      if (atPost || stepping) {
        for (const [x1, x2, top] of at.counter) {
          if (r.fx > x1 - 0.02 && r.fx < x2 + 0.02 && (line == null || top < line)) line = top;
        }
      }
    }
    r.el.dataset.behind = line == null ? "" : "1";
    r.el.style.setProperty("--bclip", line == null ? 0 : Math.max(0, (r.fy - line) / personH()));
  }
  // ---- seats: one standard for every room. scripts/find_seats.py writes interiors/seats.json,
  // one record per seat: box (where it is in the room picture, fractions), face (where someone
  // sitting there looks: viewer = towards you, away = their back to you, left, right) and table (a
  // table or desk right in front of them). seatPlace() turns a record into where the person is
  // put (fx, fy = their feet) and how much of them the furniture in front hides (clip, a fraction
  // of their height, cut off at the bottom so the real furniture in the picture shows there):
  //   viewer: they sit facing you (the puppet's sitting pose: thighs towards you, body lowered),
  //     feet at the seat's front edge, over the backrest behind them. A table in front hides them
  //     from the table's edge down.
  //   left / right: seen from the side (the side frame), cut off at the seat: their legs are
  //     under the table or tucked in, and the chair's own seat and legs show below them.
  //   away: their back to you (the back frame). The backrest is between you and them: they sit
  //     with their mid-back at its top edge, and the backrest itself (its own box, "back", cut
  //     from the room picture, like a bed's blanket) is laid over them, so the real chair hides
  //     them exactly where it is, and nothing shows below it.
  // Seats set by hand in ROOM_SPOTS (cinema rows, pews, the square's benches) win.
  let ROOM_SEATS = {};
  fetch("/static/assets/interiors/seats.json").then((r) => (r.ok ? r.json() : {})).then((d) => { ROOM_SEATS = d || {}; }).catch(() => {});
  const TABLE_CLIP = 0.22;                            // a table in front hides a sitter's shins and feet (of their standing height)
  const MID_BACK = 0.55;                              // shoulders and head show above a backrest
  const SEAT_Y = 0.82;                                // in npcs/sit/: what rests on the seat, of the height (scripts/make_sit_frames.py)
  const SHIN_X = 0.065;                               // side-on: from their middle to the back of the shin, of the height
  const SIT_LEGS = 0.17;                              // hips to feet of someone sitting facing you (thighs folded)
  const HIP_Y = 0.75;                                 // where the hips are, of a person's height (rigs say exactly)
  // "at" = [x, y], measured by hand: the very point of the seat their hips rest on (a long bench, a log,
  // a stool: the 60%-down-the-box rule is a chair's). "floor" = a cushion on the floor: legs folded.
  function seatPlace(s) {
    if (!s.box) {                                      // set by hand (for people 0.16 high: smaller ones in a big place move with it)
      const clip = s.clip ?? 0.5, part = s.face === "viewer" ? SIT_LEGS : clip;
      return { fx: s.fx, fy: s.fy - (0.16 - personH()) * part, face: s.face || "away", clip };
    }
    const [x1, y1, x2, y2] = s.box, fx = (x1 + x2) / 2;
    // a stool or a bench without a backrest: you see all of their back, down to the seat they sit on
    if (s.face === "away" && !s.back) return { fx, fy: y1 + (y2 - y1) * (s.top ?? 0.3) + personH() * (1 - SEAT_Y), face: "away", clip: 0, bare: true };
    if (s.face === "away") {
      const back = s.back;
      const bx = (back[0] + back[2]) / 2, fy = back[1] + personH() * (1 - MID_BACK);
      return { fx: bx, fy, face: "away", back, clip: Math.max(0, (fy - back[3]) / personH()) };
    }
    // stretched out on a lounger or a towel: "lie" = how far they are turned (0: head at the top), "at" = their middle
    if (s.lie != null) return { fx: s.at[0], fy: s.at[1] + personH() / 2, face: "lie", lie: s.lie, clip: 0 };
    if (s.at && s.face === "viewer") return { fx: s.at[0], fy: s.at[1] + personH() * SIT_LEGS, face: s.face, clip: 0 };
    // "edge" = [x, y], measured by hand: side-on on a bench or a sofa, the edge their legs hang over, and
    // how far down the picture they sit. The shins come right in front of it, not on top of the plank.
    if (s.edge) {
      const dir = s.face === "right" ? 1 : -1, across = personH() * ((stage.clientHeight / stage.clientWidth) || 0.747);
      return { fx: s.edge[0] - dir * SHIN_X * across, fy: s.edge[1] + personH() * (1 - SEAT_Y), face: s.face, clip: 0, fwd: null, edge: dir };
    }
    if (s.at) return { fx: s.at[0], fy: s.at[1] + personH() * (1 - SEAT_Y), face: s.face, clip: 0, fwd: null, floor: !!s.floor, tucked: !!s.tucked };
    if (s.face === "left" || s.face === "right") {
      // side-on on a chair drawn up to a table: in the middle of the seat, the thighs towards the table and
      // the shins under it, out of sight (tucked). A chair with nothing close in front has an "edge" (above).
      const dir = s.face === "right" ? 1 : -1, seatLine = y1 + (y2 - y1) * 0.6;
      return { fx, fy: seatLine + personH() * (1 - SEAT_Y), face: s.face, clip: 0, fwd: null, edge: dir, tucked: !!s.table };
    }
    if (s.table) return { fx, fy: y2 + personH() * TABLE_CLIP, face: s.face, clip: TABLE_CLIP };
    // facing you, nothing in front: hips on the seat (60% down a chair's box, below its backrest),
    // shins hanging in front of it. Feet at the floor line was a person standing before the chair.
    return { fx, fy: Math.min(y2 - 0.01, y1 + (y2 - y1) * 0.6 + personH() * SIT_LEGS), face: s.face, clip: 0 };
  }
  // the chair behind the desk is the doctor's, the librarian's, the mayor's: [box centre x, box top]
  const STAFF_SEAT = { clinic: [0.699, 0.258], library: [0.249, 0.294], post_office: [0.849, 0.311], town_hall: [0.499, 0.191],
    music_hall: [0.354, 0.298], pool: [0.4995, 0.3195] };                     // the piano bench is the pianist's
  const seatsOf = (locId) => (ROOM_SPOTS[rk(locId)]?.seats || ROOM_SEATS[rk(locId)] || []).map((s) => {
    const p = seatPlace(s), d = STAFF_SEAT[rk(locId)];
    p.apart = p.face === "lie" || s.face === "viewer" && !s.table;       // an armchair, a stool by the wall: no table in front
    if (d && s.box && Math.abs((s.box[0] + s.box[2]) / 2 - d[0]) < 0.03 && Math.abs(s.box[1] - d[1]) < 0.03) p.staff = true;
    return p;
  });
  // the seats someone may take: a staff chair only for whoever works here
  const seatsFor = (id) => seatsOf(room.loc?.id).filter((s) => !s.staff || (people[id]?.workplace && people[id].workplace === room.loc.id));
  // sit down on a seat (or stand up again: seat = null): the same for you and everyone else
  // the sitting pictures (npcs/sit/: left | right | from behind | the lap of the puppet, scripts/make_sit_frames.py)
  const SITS = {};
  function drawSitting(el, seat) {
    const walk = el.querySelector(".frames")?.style.backgroundImage.match(/url\(["']?([^"')]+\/walk\/[^"')]+)/)?.[1];
    const col = seat && (seat.face === "left" ? 0 : seat.face === "right" ? 1 : seat.bare ? 2 : null);
    el.classList.toggle("has-sit", false);
    el.classList.remove("has-eat");
    if (!walk || col == null || col === false) return;
    const url = walk.replace("/walk/", "/sit/"), show = () => {
      if (el._seat !== seat) return;                   // up again meanwhile
      el.style.setProperty("--sit", `url('${url}')`);
      el.style.setProperty("--sitpos", `${col * 100 / 3}% 0%`);
      el.classList.add("has-sit");
    };
    // (the same without the hand in front: at a table that arm moves, see eatArm)
    if (seat.face === "left" || seat.face === "right") {
      const eats = walk.replace("/walk/", "/eat/"), pic = SITS[eats] ||= new Image(), ready = () => {
        if (el._seat !== seat) return;
        el.style.setProperty("--eat", `url('${eats}')`);
        el.classList.add("has-eat");
      };
      if (pic.done) ready(); else pic.addEventListener("load", () => { pic.done = true; ready(); });
      if (!pic.src) pic.src = eats;
    }
    if (SITS[url]?.done) return show();
    const img = SITS[url] ||= new Image();
    img.addEventListener("load", () => { img.done = true; show(); });
    if (!img.src) img.src = url;
  }
  // A child on the same seat: the hips stay where a grown-up's are, so the feet are higher up (they
  // dangle) and a table in front hides less of them. Said as fractions of a grown-up's height.
  const CHILD = 0.74;
  const childLift = (seat) => (1 - CHILD) * (seat.lie != null ? 0.5 : seat.back ? 1 - MID_BACK : seat.face === "viewer" ? SIT_LEGS : 1 - SEAT_Y);
  function sitOn(el, seat) {
    const small = el.classList.contains("child") && !!seat, lift = small ? childLift(seat) : 0;
    el.style.setProperty("--lift", lift);
    el.style.setProperty("--fore", small && seat.edge ? seat.edge * (seat.tucked ? 0.15 : SHIN_X) * (1 - CHILD) : 0);      // short legs: nearer the edge
    el.dataset.seat = seat ? "1" : "";
    el.dataset.face = seat?.face || "";
    el.toggleAttribute("data-floor", !!seat?.floor);
    el.toggleAttribute("data-tucked", !!seat?.tucked);
    el.style.setProperty("--turn", (seat?.lie || 0) + "deg");
    el.dataset.lying = seat?.lie == null ? "" : seat.lie ? "along" : "down";      // across the picture, or feet towards you
    el.style.setProperty("--clip", small ? Math.max(0, ((seat.clip || 0) - lift) / CHILD) : seat?.clip || 0);
    // side-on: the walk frame cut into body, thigh and shin (style.css "sitting side-on")
    const rig = el.querySelector(".rig"), frames = el.querySelector(".frames");
    if (seat && SIDE[seat.face] && frames && !rig.querySelector(".seg")) {
      rig.insertAdjacentHTML("beforeend", `<span class="seg thigh"></span><span class="seg shin"></span>`);
    }
    if (frames) el.style.setProperty("--walk-img", frames.style.backgroundImage);
    // a table in front: cut off what reaches under it (px from their middle to the chair's front edge)
    el.style.setProperty("--fwd", seat?.fwd != null ? seat.fwd * (stage.clientWidth || 1) + "px" : "999px");
    // their back to you: the backrest, cut from the room picture, goes over them (px, in their own box)
    el._seat = seat;
    drawSitting(el, seat);
    el.classList.toggle("behind-back", !!seat?.back);
    if (seat?.back) {
      const sw = stage.clientWidth || 1, sh = stage.clientHeight || 1, full = sh * personH(), ph = full * (small ? CHILD : 1), w = ph * 2 / 3;
      const [bx1, by1, bx2, by2] = seat.back, left = seat.fx * sw - w / 2, top = seat.fy * sh - lift * full - ph;
      el.style.setProperty("--bl", bx1 * sw - left + "px");
      el.style.setProperty("--bt", by1 * sh - top + "px");
      el.style.setProperty("--bw", (bx2 - bx1) * sw + "px");
      el.style.setProperty("--bh", (by2 - by1) * sh + "px");
      el.style.setProperty("--bx", -bx1 * sw + "px");
      el.style.setProperty("--by", -by1 * sh + "px");
    }
  }
  const atCards = (s) => {                             // a place at the card table (the tavern)
    const b = room.loc?.type === "tavern" && ROOM_SPOTS[rk(room.loc.id)]?.cards?.box;
    return b && s.fx > b[0] - 0.09 && s.fx < b[2] + 0.09 && s.fy > b[1] - 0.05 && s.fy < b[3] + 0.05;
  };
  // a free seat (nobody in it or on the way to it), or null when the room has no seats
  function seatFor(id, eating = false) {
    const seats = seatsFor(id);
    if (!seats.length) return null;
    const taken = Object.values(room.people).filter((p) => p.id !== id)
      .map((p) => (p.path.length ? p.path[p.path.length - 1] : { fx: p.fx, fy: p.fy }));
    const near = 0.03 / zoom(), free = seats.filter((s) => !taken.some((t) => Math.abs(t.fx - s.fx) < near && Math.abs(t.fy - s.fy) < near));
    // at the salon: the chair by the mirror the hairdresser stands at, the bench when it is taken
    const cutter = room.loc?.type === "salon" && Object.values(room.people).find((p) => p.stage != null);
    if (cutter) {
      const at = ROOM_SPOTS[rk(room.loc.id)].posts[cutter.stage], d = (s) => Math.hypot(s.fx - at.fx, s.fy - at.fy);
      return free.sort((a, b) => d(a) - d(b))[0] || null;
    }
    // with room to spare, not right behind or before somebody: one of the two faces would be hidden
    const roomy = free.filter((s) => !taken.some((t) => Math.abs(t.fx - s.fx) < 0.06 / zoom() && Math.abs(t.fy - s.fy) < 0.12 / zoom()));
    // a meal is eaten at a table or the bar, when there is a place left (not on the stool in the corner)
    // (not where the cards lie: dinner is at the other tables, unless they are all taken)
    const table = eating ? [roomy, free].map((l) => l.filter((s) => !s.apart && !atCards(s))).find((l) => l.length) : null;
    const cloth = (id === "__player" ? me.busy?.function === "picnic" : /picnic/i.test(people[id]?.activity || "")) ? free.filter((s) => s.floor) : [];   // on the rug
    const sun = (id === "__player" ? me.busy?.function === "sunbathe" : /sunbath/i.test(people[id]?.activity || "")) ? free.filter((s) => s.lie != null) : [];
    const pick = cloth.length ? cloth : sun.length ? sun : table || (roomy.length ? roomy : free);
    if (id === "__player" && zoom() > 2 && pick.length) {        // in a big place you take the nearest
      const y = room.people.__player;
      return pick.sort((a, b) => Math.hypot(a.fx - y.fx, a.fy - y.fy) - Math.hypot(b.fx - y.fx, b.fy - y.fy))[0];
    }
    return pick.length ? pick[hash(id) % pick.length] : null;
  }
  // eating with a friend: a table with a free seat on both sides, face to face
  function tableForTwo() {
    const taken = Object.values(room.people).filter((p) => p.id !== "__player" && p.id !== me.busy?.with)
      .map((p) => (p.path.length ? p.path[p.path.length - 1] : { fx: p.fx, fy: p.fy }));
    const free = seatsFor("__player").filter((s) => SIDE[s.face] && !atCards(s) && !taken.some((t) => Math.abs(t.fx - s.fx) < 0.03 && Math.abs(t.fy - s.fy) < 0.03));
    return free.find((s) => free.some((t) => t.face !== s.face && Math.abs(t.fy - s.fy) < 0.03 &&
      (t.fx - s.fx) * SIDE[s.face] > 0.04 && (t.fx - s.fx) * SIDE[s.face] < 0.25)) || null;
  }
  // the free seat closest to someone already sitting (beside them at the bar, at their table)
  function seatNear(id, by) {
    const at = by.path.length ? by.path[by.path.length - 1] : { fx: by.fx, fy: by.fy };
    const taken = Object.values(room.people).filter((p) => p.id !== id)
      .map((p) => (p.path.length ? p.path[p.path.length - 1] : { fx: p.fx, fy: p.fy }));
    const near = 0.03 / zoom(), free = seatsFor(id).filter((s) => !taken.some((t) => Math.abs(t.fx - s.fx) < near && Math.abs(t.fy - s.fy) < near));
    const d = (s) => Math.hypot(s.fx - at.fx, (s.fy - at.fy) * 1.5);
    const best = free.sort((a, b) => d(a) - d(b))[0];
    return best && d(best) < 0.3 ? best : null;
  }
  // seats are furniture (not floor): walk to the nearest floor beside it, then shuffle in
  function pathToSeat(from, seat) {
    const g = room.grid;
    if (!g) return [seat];
    let best = null;
    for (const [x, y] of freeCells()) {
      const c = cellCentre(x, y), d = Math.hypot(c.fx - seat.fx, (c.fy - seat.fy) * 0.75);
      if (!best || d < best.d) best = { c, d };
    }
    return best ? [...roomPath(from, best.c), seat] : [seat];
  }
  function syncPlayerAction() {
    const you = room.people.__player;
    if (!you) return;
    const b = me.busy;
    let act = b && room.loc && b.location_id === room.loc.id ? PLAYER_ACTION[b.function] : null;
    if (act?.item) act = { ...act, held: b.item?.includes("book") || b.item?.includes("novel") ? { kind: "book" } : { kind: act.mode === "eat" ? "food" : "item", thing: b.icon } };
    const key = act ? b.function + (b.item || "") : "";
    if (you.el.dataset.action === key) return;
    you.station = null;
    const fac = act ? facilities.forFunction(you, b.function) : null;
    if (fac) { act = { mode: "work", work: fac.kind, held: fac.held || null }; you.station = fac; }
    const gym = act?.work === "lift" ? gymStation(you) : null;
    if (gym) act = { ...act, work: gym.kind, held: GYM_HOLD[gym.kind] || null };
    you.el.dataset.action = key;
    you.el.dataset.mode = act ? act.mode : "";
    you.el.dataset.work = act?.work || "";
    const held = you.el.querySelector(".held");
    held.className = "held" + (act?.held ? " " + act.held.kind : "");
    held.innerHTML = heldHTML(act?.held);
    setProp(you.el, act?.mode === "sleep" ? "💤" : act?.work === "sway" ? "🎵" : act?.work === "wash" ? "🫧" : "");
    const eatSide = (seat) => { if (act?.mode === "eat" && seat && SIDE[seat.face]) setProp(you.el, act.held?.thing || "🍽️"); };
    you.path = [];
    you.pillow = null;
    you.el.classList.toggle("away", act?.mode === "sleep" && b.function !== "pass_out" && sleepsAway(room.loc));
    drawAway();
    if (act?.mode === "swim") { sitOn(you.el, null); you.path = roomPath(you, waterSpot("__player")); }
    else if (gym) { sitOn(you.el, null); you.path = stationPath(you, gym); }
    else if (fac) { sitOn(you.el, null); you.path = facPath(you, fac); }
    else if (act && room.grid) {
      // go where it is done: a table to eat or read at, the back of the room for the rest
      const spotMode = act.mode === "eat" || act.work === "read" || act.work === "sit" ? "eat" : act.mode === "home" ? "home" : act.mode;
      const seat = (b.with && act.mode === "eat" && tableForTwo()) || (act.work === "sit" || act.mode === "eat" || act.work === "read" ? seatFor("__player", act.mode === "eat") : null);
      // done over a counter (a letter at the post office): in front of it, across from the post
      const at = ROOM_SPOTS[rk(room.loc.id)], post = b.function !== "shift" && at?.served && act.mode === "work" && act.work === "work" && at.posts?.find((p) => p.in);
      const bed = act.mode === "sleep" && b.function !== "pass_out" ? freeBed(you) : null;
      if (bed) you.pillow = bed.pillow;
      // a shift: next to whoever works here, at the counter's open end (never in front of them)
      const shift = b.function === "shift" && (at?.shift || at?.front) ? nearestFloor(at.shift || at.front) : null;
      const fixed = bed || shift || (act.mode === "sleep" ? null : at?.[b.function]) || seat || (post ? nearestFloor({ fx: post.fx, fy: at.served }) : null);
      you.el.dataset.bed = fixed && act.mode === "sleep" ? "1" : "";     // in the bed: under the covers
      you.el.dataset.lie = act.mode === "sleep" ? fixed?.lie ?? -90 : -90;
      you.el.style.setProperty("--fold", (act.mode === "sleep" && fixed?.fold) || 0);
      sitOn(you.el, seat);
      eatSide(seat);                                   // side-on at a table: the food in front of you (as everyone)
      // a quick one (buying a loaf, a snack) is done where you stand: walking to a table would take
      // up all of it at normal speed (one game minute is about a second)
      const quick = b.function === "pass_out" || (!fixed && (b.minutes_left ?? b.minutes ?? 99) < 15);
      if (seat) you.path = pathToSeat(you, seat);
      else if (!quick && (fixed || spotMode !== "home")) you.path = roomPath(you, fixed || roomSpot("__player", spotMode));
    } else {                                           // done: up from the chair, onto the floor beside it
      sitOn(you.el, null);
      const out = room.grid && wayOut(you);
      if (out) you.path = [out];
    }
    setAct(you.el, act?.mode || "", act?.work || "", act?.held || null);
    if (act && !you.path.length) { you.el.classList.remove("walking"); settle(you); }   // face the room (or the table) while you do it
  }
  // ---- cut-out puppets (scripts/make_rigs.py, style.css "cut-out puppets"): while someone does
  // something facing you, their walk frame is swapped for their puppet: the same character cut
  // into parts with joints (head, torso, upper arms, forearms, hands, thighs, shins). The motions
  // are the same for everyone (CSS keyframes); what they hold sits in a hand and moves with it.
  const rigs = {};
  function rigBase(walk) {
    return walk ? ownCopy(walk).split("?")[0].replace("/walk/", "/rig/").replace(/\.png$/, "") : null;
  }
  function loadRig(walk) {
    const base = rigBase(walk);
    if (!base) return Promise.resolve(null);
    // the parts picture is fetched once and kept (a blob: URL), and decoded before anyone gets a
    // puppet: the walk frame is hidden the moment a puppet shows, so a picture still on its way
    // (or fetched again for every new puppet) left only the name tag standing there
    return rigs[base] ||= fetch(base + ".json").then((r) => (r.ok ? r.json() : null))
      .then((d) => d && fetch(base + ".png").then((r) => (r.ok ? r.blob() : null)).then(async (b) => {
        if (!b) return null;
        const url = URL.createObjectURL(b), img = new Image();
        img.src = url;
        await img.decode();
        return { ...d, url, img, sad: base.replace("/rig/", "/sad/") + ".png", sit: base.replace("/rig/", "/sit/") + ".png", side: base.replace("/rig/", "/side/") + ".png" };   // (scripts/make_sad_faces.py)
      })).catch(() => { delete rigs[base]; return null; });      // (did not arrive: the next one who needs it asks again)
  }
  // side-on at a table: the arm away from us comes up from behind the body and takes the food to the
  // mouth (the near one rests in the lap, in the picture); style.css "side-eat"
  function eatArm(rig, s, strip) {
    const [W, H] = rig.cell, j = rig.joints, a = j[s], ww = rig.walk_cell?.[0] || 96;
    const at = (p) => `${(p[0] / W) * 100}% ${(p[1] / H) * 100}%`;
    const part = (name, p, cls, inner) => `<i class="pp ${cls}" style="background-position-x:${(rig.layers.indexOf(name) / (rig.layers.length - 1)) * 100}%;transform-origin:${at(p)}">${inner}</i>`;
    const palm = [(a.wrist[0] + a.tip[0] * 2) / 3, (a.wrist[1] + a.tip[1] * 2) / 3];
    return `<span class="eatarm ea${s}" style="${strip.replace(/"/g, "'")};--rest:${a.rest}deg;left:${((rig.offset_x + j.cx - a.shoulder[0] + (s === "r" ? 4 : -4)) / ww) * 100}%;width:${(W / ww) * 100}%;top:${(SEAT_Y - Math.min(0.78, Math.max(0.70, j.hip[1] / H)) - 11 / 144) * 100}%">${
      part(`arm_${s}_upper`, a.shoulder, "eu", part(`arm_${s}_lower`, a.elbow, "el", part(`hand_${s}`, a.wrist, "eh",
        `<span class="grip" style="left:${(palm[0] / W) * 100}%;top:${(palm[1] / H) * 100}%"><b class="bite"></b></span>`)))}</span>`;
  }
  function setProp(el, t) {
    const p = el.querySelector(".prop");               // (people on the town map have none)
    if (p) p.textContent = t;
    for (const b of el.querySelectorAll(".bite")) b.textContent = t;
  }
  function puppetHTML(rig) {
    const [W, H] = rig.cell, j = rig.joints, n = rig.layers.length;
    const pct = (p) => `${(p[0] / W) * 100}% ${(p[1] / H) * 100}%`;
    const layer = (name, origin, cls = "", inner = "") => `<i class="pp p-${name} ${cls}" style="background-position-x:${
      (rig.layers.indexOf(name) / (n - 1)) * 100}%${origin ? ";transform-origin:" + pct(origin) : ""}">${inner}</i>`;
    const palm = (s) => { const a = j[s]; return [(a.wrist[0] + a.tip[0] * 2) / 3, (a.wrist[1] + a.tip[1] * 2) / 3]; };
    const grip = (s) => { const p = palm(s); return `<span class="grip g${s}" style="left:${(p[0] / W) * 100}%;top:${(p[1] / H) * 100}%"></span>`; };
    const arm = (s) => layer(`arm_${s}_upper`, j[s].shoulder, `a-${s}u`,
      layer(`arm_${s}_lower`, j[s].elbow, `a-${s}l`, layer(`hand_${s}`, j[s].wrist, `a-${s}h`, grip(s))));
    const chest = [j.cx, j.neck[1] + (j.hip[1] - j.neck[1]) * 0.45];
    return layer("legs_lower") + layer("legs_upper") +
      `<span class="ub"><span class="barbell"></span>${layer("torso")}<b class="lap" style="left:${(-rig.offset_x / W) * 100}%;width:${((rig.walk_cell?.[0] || 96) / W) * 100}%;background-image:url('${rig.sit}')"></b>${layer("head", j.neck, "a-hd", `<b class="sideface" style="left:${(-rig.offset_x / W) * 100}%;width:${((rig.walk_cell?.[0] || 96) / W) * 100}%;background-image:url('${rig.side}')"></b><b class="sadface" style="background-image:url('${rig.sad}')"></b><b class="shuteyes" style="left:${(-rig.offset_x / W) * 100}%;width:${((rig.walk_cell?.[0] || 96) / W) * 100}%;clip-path:inset(0 0 ${100 - ((j.neck[1] + 1) / H) * 100}% 0)"></b>`)}` +
      `<span class="grip gc" style="left:${(chest[0] / W) * 100}%;top:${(chest[1] / H) * 100}%"></span>${arm("l")}${arm("r")}</span><b class="towel" style="left:${(j.cx / W) * 100}%;top:${((j.hip[1] - 7) / H) * 100}%"></b><b class="backview" style="left:${(-rig.offset_x / W) * 100}%;width:${((rig.walk_cell?.[0] || 96) / W) * 100}%"></b>`;
  }
  // asleep: on their back, eyes closed (npcs/sleep/, scripts/make_sleep_faces.py). Nobody sleeps in a hat:
  // whoever wears one has the bare head of someone with hair like theirs in that picture (the same list there)
  const BARE_HEAD = { alice: "wendy", dave: "toby", greta: "vera", gus: "henry", jack: "jonah", rhonda: "inez" };
  function sleepHead(el, walk) {
    const who = /\/walk\/(\w+)\.png/.exec(walk || "")?.[1];
    if (!who) return;
    const url = walk.replace("/walk/", "/sleep/"), as = BARE_HEAD[who], img = new Image();
    img.onload = () => Promise.all([loadRig(walk), as && loadRig(walk.replace(`/walk/${who}.png`, `/walk/${as}.png`))]).then(([rig, other]) => {
      if (!rig) return;
      const top = other ? other.joints.top + rig.joints.neck[1] - other.joints.neck[1] : rig.joints.top;
      el.style.setProperty("--sleep-img", `url('${url}')`);
      el.style.setProperty("--sht", top / rig.cell[1]);
      el.style.setProperty("--snk", (rig.joints.neck[1] + 2) / rig.cell[1]);
      el.classList.add("bare-head");
    });
    img.src = url;                                   // (no picture of them asleep: the back of their head, as before)
  }
  function addPuppet(el, walk) {
    loadRig(walk).then((rig) => {
      if (!rig || el.querySelector(".puppet")) return;
      const p = document.createElement("span");
      p.className = "puppet";
      const [W, H] = rig.cell, [ww] = rig.walk_cell || [96, 144], j = rig.joints;
      el.style.setProperty("--ht", j.top / H);                      // the head, for lying in bed
      el.style.setProperty("--nk", (j.neck[1] + 2) / H);
      el.style.setProperty("--hip-y", j.hip[1] / H);                // hips and knees, for sitting side-on
      el.style.setProperty("--knee-y", j.knee[1] / H);
      p.style.setProperty("--strip", `url('${rig.url}')`);
      p.style.setProperty("--sheet", `url('${walk}')`);
      p.style.left = `${(rig.offset_x / ww) * 100}%`;            // the rig's middle over the walk frame's
      p.style.width = `${(W / ww) * 100}%`;
      p.style.setProperty("--rest-l", j.l.rest + "deg");
      p.style.setProperty("--rest-r", j.r.rest + "deg");
      p.style.setProperty("--knee", `50% ${(j.knee[1] / H) * 100}%`);
      p.style.setProperty("--sit-drop", `${((j.knee[1] - j.hip[1]) * 0.7 / H) * 100}%`);
      p.innerHTML = puppetHTML(rig);
      const eats = el.querySelector(".rig");
      eats.insertAdjacentHTML("afterbegin", ["l", "r"].map((s) => eatArm(rig, s, `--strip:url('${rig.url}')`)).join(""));
      setProp(el, el.querySelector(".prop")?.textContent || "");
      eats.appendChild(p);
      el.classList.add("has-puppet");
      if (el._held) puppetHold(el, el._held);
    });
  }
  // the puppet's motion for what someone is doing; "" = no puppet (walking, sleeping, wandering)
  const FEST_ACTS = new Set(["hawk", "haggle", "juggle", "clap", "cheer", "twist", "jig", "fiddle", "guitar", "sing", "toss", "snack", "release", "wish", "tug", "roast", "pie", "kneel"]);
  function puppetAct(mode, work, seat, face) {
    if (work === "chess" || work === "seesaw") return "";      // (side-on on the stool)
    if (facilities.KINDS.has(work) && !(seat && face !== "viewer")) return work;
    if (seat && face === "lie") return "sun";
    if (seat && face !== "viewer") return "";             // their back or side to you: the walk frame, no puppet
    if (seat) return mode === "eat" ? "eat" : work === "read" ? "read" : work === "write" ? "write" : "sit";
    if (mode === "eat") return "eat";
    if (work === "drink") return "eat";
    if (["box", "squat", "press", "curl", "raise", "stretch", "jacks"].includes(work) || FEST_ACTS.has(work)) return work;   // at the gym, at a festival
    if (mode !== "work" || work === "sit" || work === "run" || work === "ring") return "";      // (running: the walk frames) no seat left: they stand, never sit on air
    return { read: "read", write: "write", lift: "lift", hammer: "hammer", snip: "snip", sway: "sway", dig: "dig", wash: "wash" }[work] || "hold";
  }
  // what they hold goes into a hand (or between both hands, at the chest)
  function puppetHold(el, h) {
    el._held = h;
    const p = el.querySelector(".puppet");
    if (!p) return;
    for (const g of p.querySelectorAll(".grip")) g.innerHTML = "";
    p.classList.toggle("held-c", false);
    if (!h) return;
    const put = (cls, html) => { const g = p.querySelector(".grip." + cls); if (g) g.innerHTML = html; };
    const t = `<span>${esc(h.thing || "")}</span>`;
    if (h.kind === "food" || h.kind === "tool") put("gr", t);
    else if (h.kind === "book") put("gc", "<span>📖</span>");
    else if (h.kind === "pad") { put("gl", "<span>🗒️</span>"); put("gr", "<span>✏️</span>"); }
    else if (h.kind === "both") { put("gc", t); p.classList.add("held-c"); }
    else if (h.kind === "lefty") put("gl", t);
    else if (h.kind === "skewer") put("gl", '<svg class="skewer" viewBox="0 0 48 48"><path d="M27 23L4 33" stroke="#2f1a10" stroke-width="3.4"/><path d="M27 23L4 33" stroke="#c08a52" stroke-width="1.6"/><g transform="translate(6 32) rotate(-23)"><rect x="-6" y="-4" width="7" height="8" rx="2.4" fill="#fff6e6" stroke="#6b4630" stroke-width="1.4"/><rect x="2" y="-4" width="7" height="8" rx="2.4" fill="#f3c98f" stroke="#6b4630" stroke-width="1.4"/></g></svg><span class="fist"></span>');
    else if (h.kind === "juggle") put("gc", '<span class="balls"><i></i><i></i><i></i></span>');
    else if (h.kind === "coin") put("gc", '<span class="coin">🪙</span>');
    else if (h.kind === "floatlamp") put("gc", '<span class="floatlamp">🏮</span>');
    else if (h.kind === "fists") { put("gl", '<span class="fist"></span>'); put("gr", '<span class="fist"></span>'); }
    else if (h.kind === "bar") return;                     // (the barbell is a part of its own, behind the head)
    else if (h.kind === "gloves") { put("gl", '<span class="glove"></span>'); put("gr", '<span class="glove"></span>'); }
    else if (h.kind === "bells") { put("gl", '<span class="dumbbell"></span>'); put("gr", '<span class="dumbbell"></span>'); }
    else { put("gc", t); p.classList.add("held-c"); }
  }
  function setAct(el, mode, work, held) {
    el.dataset.act = puppetAct(mode, work, el.dataset.seat === "1", el.dataset.face);
    puppetHold(el, held);
  }
  const HANDS = `<i class="hand l"></i><i class="hand r"></i>`;
  function heldHTML(h) {
    if (!h || ["bar", "fists", "gloves", "both", "lefty", "skewer", "juggle", "coin", "floatlamp"].includes(h.kind)) return "";
    const t = esc(h.thing || "");
    switch (h.kind) {
      case "book": return `<span class="cover"><span class="pg l"></span><span class="pg r"></span><span class="pg turn"></span></span>${HANDS}`;
      case "pad": return `<span class="paper"></span><i class="hand l"></i><span class="grip r"><span class="pen"></span><i class="hand"></i></span>`;
      case "bells": return `<span class="grip l"><span class="bell"></span><i class="hand"></i></span><span class="grip r"><span class="bell"></span><i class="hand"></i></span>`;
      case "tool": return `<span class="grip r"><span class="thing">${t}</span><i class="hand"></i></span>`;
      default: return `<span class="thing">${t}</span>${HANDS}`;     // item, food
    }
  }
  // the skin colour of a person: the commonest skin-like colour of the face in their front frame
  const skins = {};
  function skinOf(url) {
    if (!url) return Promise.resolve(null);
    return skins[url] ||= new Promise((resolve) => {
      const img = new Image();
      img.onload = () => {
        const fw = img.width / 4, fh = img.height / 4, sx = fw / 96, sy = fh / 144;   // template frame: 96 x 144
        const c = document.createElement("canvas");
        c.width = fw; c.height = fh;
        const g = c.getContext("2d");
        g.drawImage(img, 0, 0, fw, fh, 0, 0, fw, fh);
        const d = g.getImageData(Math.round(34 * sx), Math.round(36 * sy), Math.round(28 * sx), Math.round(26 * sy)).data;
        const seen = {};
        let best = null, most = 0;
        for (let i = 0; i < d.length; i += 4) {
          const [r, gr, b, a] = [d[i], d[i + 1], d[i + 2], d[i + 3]];
          if (a < 200 || !(r > gr && gr > b) || r - b < 30 || r < 140 || gr < 90) continue;
          const key = `${(r / 12) | 0},${(gr / 12) | 0},${(b / 12) | 0}`;
          const n = (seen[key] = (seen[key] || 0) + 1);
          if (n > most) { most = n; best = [r, gr, b]; }
        }
        resolve(best ? `rgb(${best.join(",")})` : null);
      };
      img.onerror = () => resolve(null);
      img.src = ownCopy(url);
    });
  }

  // ---- floor grids
  const grids = {};
  function loadGrid(url) {
    if (!url) return Promise.resolve(null);
    grids[url] ||= new Promise((resolve) => {
      const img = new Image();
      img.onload = () => {
        const c = document.createElement("canvas");
        c.width = img.width; c.height = img.height;
        const g = c.getContext("2d");
        g.drawImage(img, 0, 0);
        const px = g.getImageData(0, 0, c.width, c.height).data, free = new Uint8Array(c.width * c.height);
        for (let i = 0; i < free.length; i++) free[i] = px[i * 4] > 127 ? 1 : 0;
        resolve({ w: c.width, h: c.height, free });
      };
      img.onerror = () => resolve(null);
      img.src = ownCopy(url);
    });
    return grids[url];
  }
  // ---- water to swim in (the pool): found by its colour in the scene picture itself, so it needs no
  // file of its own. The water joins the walk grid (people walk to its edge and swim on), and
  // grid.water marks it: whoever's feet are on it is drawn swimming (style.css .swimming).
  const WATER_TYPES = new Set(["pool"]);
  const waters = {};
  function loadWater(url, grid) {
    if (!grid || !url) return Promise.resolve(grid);
    waters[url] ||= new Promise((resolve) => {
      const img = new Image();
      img.onload = () => {
        const { w, h } = grid, c = document.createElement("canvas"), big = document.createElement("canvas");
        big.width = w * 4; big.height = h * 4;            // in two steps: an average, not one stray pixel
        big.getContext("2d").drawImage(img, 0, 0, big.width, big.height);
        c.width = w; c.height = h;
        const g = c.getContext("2d");
        g.imageSmoothingQuality = "high";
        g.drawImage(big, 0, 0, w, h);
        const px = g.getImageData(0, 0, w, h).data, wet = new Uint8Array(w * h);
        for (let i = 0; i < wet.length; i++) {
          const r = px[i * 4], gr = px[i * 4 + 1], b = px[i * 4 + 2];
          wet[i] = b > r + 30 && gr > r + 15 && b > 100 ? 1 : 0;
        }
        // only the big body of water (not a blue parasol or a towel)
        const seen = new Uint8Array(w * h);
        let best = [];
        for (let i = 0; i < wet.length; i++) {
          if (!wet[i] || seen[i]) continue;
          const part = [i], stack = [i]; seen[i] = 1;
          while (stack.length) {
            const k = stack.pop(), x = k % w, y = (k - x) / w;
            for (const [nx, ny] of [[x + 1, y], [x - 1, y], [x, y + 1], [x, y - 1]]) {
              const n = ny * w + nx;
              if (nx >= 0 && ny >= 0 && nx < w && ny < h && wet[n] && !seen[n]) { seen[n] = 1; part.push(n); stack.push(n); }
            }
          }
          if (part.length > best.length) best = part;
        }
        if (best.length < 20) return resolve(grid);
        const water = new Uint8Array(w * h), free = grid.free.slice();
        for (const i of best) { water[i] = 1; free[i] = 1; }
        resolve({ w, h, free, water });
      };
      img.onerror = () => resolve(grid);
      img.src = ownCopy(url);
    });
    return waters[url];
  }
  // the bathhouse: brown water in a wooden tub, so its place is written down ("bath": [x1, y1, x2, y2]);
  // the steps in front of it join the floor
  function addBath(grid, box) {
    if (!grid || !box) return grid;
    const { w, h } = grid, free = grid.free.slice(), water = new Uint8Array(w * h), mid = Math.floor(w / 2);
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      const fx = (x + .5) / w, fy = (y + .5) / h, i = y * w + x;
      if (fx > box[0] && fx < box[2] && fy > box[1] && fy < box[3]) free[i] = water[i] = 1;
    }
    for (let y = Math.floor(box[3] * h) - 1; y < h && !grid.free[y * w + mid]; y++) for (let x = mid - 2; x <= mid + 2; x++) free[y * w + x] = 1;
    return { w, h, free, water };
  }
  function inWater(fx, fy) {
    const g = room.grid;
    if (!g?.water) return false;
    const x = Math.floor(fx * g.w), y = Math.floor(fy * g.h);
    return x >= 0 && y >= 0 && x < g.w && y < g.h && g.water[y * g.w + x] === 1;
  }
  // somewhere in the water with water all round (not against the edge), away from other swimmers
  function waterSpot(id) {
    const g = room.grid;
    if (!g?.water) return randomFloor();
    const wet = (x, y) => x >= 0 && y >= 0 && x < g.w && y < g.h && g.water[y * g.w + x] === 1;
    const cells = [];
    for (let y = 0; y < g.h; y++) for (let x = 0; x < g.w; x++) if (wet(x, y) && wet(x - 2, y) && wet(x + 2, y) && wet(x, y - 1) && wet(x, y + 1)) cells.push([x, y]);
    if (!cells.length) return randomFloor();
    const taken = Object.values(room.people).filter((p) => p.id !== id)
      .map((p) => (p.path.length ? p.path[p.path.length - 1] : { fx: p.fx, fy: p.fy }));
    for (let i = 0; i < 12; i++) {
      const c = cells[Math.floor(Math.random() * cells.length)], s = cellCentre(c[0], c[1]);
      if (!taken.some((t) => Math.abs(t.fx - s.fx) < 0.06 / zoom() && Math.abs(t.fy - s.fy) < 0.08 / zoom())) return s;
    }
    const c = cells[Math.floor(Math.random() * cells.length)];
    return cellCentre(c[0], c[1]);
  }
  function cellFree(cx, cy) {
    const g = room.grid;
    return !!g && cx >= 0 && cy >= 0 && cx < g.w && cy < g.h && g.free[cy * g.w + cx] === 1;
  }
  function floorAt(fx, fy) {
    const g = room.grid;
    if (!g) return fx >= FLOOR.x1 && fx <= FLOOR.x2 && fy >= FLOOR.y1 && fy <= FLOOR.y2;
    return cellFree(Math.floor(fx * g.w), Math.floor(fy * g.h));
  }
  // a person's feet: a little to the left and right must be floor too
  const feetFit = (fx, fy, w = room.loc?.indoor === false ? 0.005 : 0.012) => floorAt(fx, fy) && floorAt(fx - w, fy) && floorAt(fx + w, fy);
  const cellCentre = (cx, cy) => ({ fx: (cx + 0.5) / room.grid.w, fy: (cy + 0.5) / room.grid.h });
  function freeCells() {
    const g = room.grid, out = [];
    if (!g) return out;
    for (let y = 0; y < g.h; y++) for (let x = 0; x < g.w; x++) if (g.free[y * g.w + x]) out.push([x, y]);
    return out;
  }
  // the floor just inside the door: the lowest floor near the bottom middle
  function findSpawn() {
    const g = room.grid;
    if (!g) return { fx: 0.5, fy: FLOOR.y2 - 0.02 };
    // the doors are in the middle of the bottom wall: the lowest floor straight above it
    let best = null;
    for (const [x, y] of freeCells()) {
      const score = y * 4 - Math.abs(x + 0.5 - g.w / 2);
      if (Math.abs(x + 0.5 - g.w / 2) <= 2 && (!best || score > best.score)) best = { x, y, score };
    }
    if (!best) { const c = freeCells(); if (!c.length) return { fx: 0.5, fy: 0.8 }; best = { x: c[c.length - 1][0], y: c[c.length - 1][1] }; }
    return cellCentre(best.x, Math.max(0, best.y - 1));
  }
  // an open-air place: its path runs on down through the wood, and you leave at the end of it. You come
  // in further up, inside the gate (scripts/walk_fixes.json "_way_out")
  function findOut() {
    const g = room.grid;
    if (!g || room.loc?.indoor !== false) return null;
    const low = freeCells().filter(([x]) => Math.abs(x + 0.5 - g.w / 2) < g.w * 0.05);
    const y = Math.max(...low.map((c) => c[1])), row = low.filter((c) => c[1] === y).map((c) => c[0]);
    return row.length && (y + 1) / g.h > 0.92 ? cellCentre(row[row.length >> 1], y - 1) : null;
  }
  // shortest way over the floor (breadth-first on the grid), as points to walk through
  function roomPath(from, to) {
    const g = room.grid;
    if (!g) return [to];
    const sx = Math.floor(from.fx * g.w), sy = Math.floor(from.fy * g.h);
    const tx = Math.floor(to.fx * g.w), ty = Math.floor(to.fy * g.h);
    const prev = new Int32Array(g.w * g.h).fill(-2), q = [sy * g.w + sx];
    prev[q[0]] = -1;
    for (let i = 0; i < q.length; i++) {
      const c = q[i];
      if (c === ty * g.w + tx) break;
      const x = c % g.w, y = (c - x) / g.w;
      for (const [nx, ny] of [[x + 1, y], [x - 1, y], [x, y + 1], [x, y - 1]]) {
        const n = ny * g.w + nx;
        if (nx >= 0 && ny >= 0 && nx < g.w && ny < g.h && prev[n] === -2 && (g.free[n] || n === ty * g.w + tx)) { prev[n] = c; q.push(n); }
      }
    }
    if (prev[ty * g.w + tx] === -2) return [to];
    const cells = [];
    for (let c = ty * g.w + tx; c !== -1; c = prev[c]) cells.unshift(c);
    // keep only the corners, so they walk in straight lines and turn where the floor turns
    const pts = [];
    for (let i = 1; i < cells.length; i++) {
      const c = cells[i], p = cells[i - 1], n = cells[i + 1];
      if (n === undefined || n - c !== c - p) pts.push(cellCentre(c % g.w, Math.floor(c / g.w)));
    }
    pts[pts.length - 1] = to;
    return room.loc?.indoor === false ? straighten(from, pts) : pts;
  }
  // over a lawn people walk straight across, not in steps along the grid: leave out every corner that can be skipped
  function straighten(from, pts) {
    const g = room.grid, out = [];
    const clear = (a, b) => {
      const n = Math.ceil(Math.max(Math.abs(b.fx - a.fx) * g.w, Math.abs(b.fy - a.fy) * g.h) * 3);
      for (let i = 1; i < n; i++) if (!feetFit(a.fx + (b.fx - a.fx) * i / n, a.fy + (b.fy - a.fy) * i / n)) return false;
      return true;
    };
    let at = from;
    for (let i = 0; i < pts.length; i++) {
      while (i + 1 < pts.length && clear(at, pts[i + 1])) i++;
      out.push(at = pts[i]);
    }
    return out;
  }
  // an open-air place: a patch of floor you cannot get to (inside a pen, between two trees) is not floor
  function dropPockets() {
    const g = room.grid;
    if (!g || room.loc.indoor !== false) return;
    const seen = new Set(), q = [Math.floor(room.spawn.fy * g.h) * g.w + Math.floor(room.spawn.fx * g.w)];
    for (const c of q) {
      const x = c % g.w, y = (c - x) / g.w;
      if (seen.has(c) || !cellFree(x, y)) continue;
      seen.add(c);
      if (x) q.push(c - 1);
      if (x < g.w - 1) q.push(c + 1);
      q.push(c - g.w, c + g.w);
    }
    if (seen.size > 50) for (let c = 0; c < g.free.length; c++) if (!seen.has(c)) g.free[c] = 0;
  }

  function hash(s) { let h = 7; for (const c of s) h = (h * 31 + c.charCodeAt(0)) >>> 0; return h; }
  // what someone is doing in here decides how they move
  // what their hands do: reading / writing from the activity, else the kind of place
  // things anyone does, not only the staff: what their schedule says (a new NPC needs nothing more)
  const ACTIVITY_ANIM = [[/\b(work(ing|s)? ?out|exercis\w*|lifting|weights)\b/i, "lift"],
    [/\b(movie|film)s?\b/i, "sit"], [/\b(pray\w*|mass|worship)\b/i, "sit"],
    [/\b(concert|music|danc\w*|singing)\b/i, "sway"]];
  const activityAnim = (act) => ACTIVITY_ANIM.find(([re]) => re.test(act || ""))?.[1];
  // the wedding: the couple stand before the altar, side by side, the pastor between and behind them
  const ALTAR = { partner: { fx: 0.60, fy: 0.51 }, you: { fx: 0.40, fy: 0.51 } };
  const weds = (o, loc) => o.anim === "festival" && festival?.id === "wedding" && festival.partner === o.id && loc.type === "chapel";
  function toTheAltar() {                            // you too, unless you walk about or do something
    const you = room.people.__player;
    if (!you || !festival?.on || festival.id !== "wedding" || room.loc?.id !== festival.venue || room.loc.type !== "chapel" ||
      room.vows === festival.partner || me.busy || you.path?.length || keyDir().any) return;
    if (!room.people[festival.partner]) return;
    room.vows = festival.partner;                      // once: after that you go where you like
    you.path = roomPath(you, nearestFloor(ALTAR.you));
  }
  function workKind(o, loc) {
    const act = o.activity || "";
    if (weds(o, loc)) return "vows";
    if (o.anim === "festival" && festival?.id === "music") return "sway";
    if (/\b(reading|reads?)\b/i.test(act)) return "read";
    if (/\b(writing|writes?)\b/i.test(act)) return "write";
    if (/\b(sort|shelv|stack|carry)/i.test(act)) return "work";       // books in their arms, not open
    if (/\b(shower|bath)\b/i.test(act)) return loc?.type === "bathhouse" ? "" : "wash";
    if (o.workplace === loc.id) {                    // the staff serve and show; the audience sits
      if (["cinema", "chapel", "pool", "gym"].includes(loc.type)) return "work";
      if (loc.type === "farm") return /feed/i.test(act) ? "work" : "dig";
      // the hairdresser cuts while someone sits in a chair, else tidies the bottles
      if (loc.type === "salon" && room.loc?.id === loc.id)
        return Object.values(people).some((p) => p.id !== o.id && !p.path.length && (p.isPlayer ? me.busy?.function === "haircut" : p.location_id === loc.id)) ? "snip" : "work";
    }
    return activityAnim(act) || WORK_ANIM[loc.type] || "work";
  }
  function roomMode(o, loc) {
    if (weds(o, loc)) return "work";
    if (o.anim === "sleep" || o.anim === "eat" || o.anim === "sick") return o.anim;
    if (o.anim === "festival" && festival?.id === "funeral" && loc.indoor === false) return "mourn";
    if (/\b(shower|bath)\b/i.test(o.activity || "")) return loc.type === "bathhouse" && room.grid?.water ? "swim" : "work";
    if (loc.indoor === false) {
      if (o.anim !== "festival" && o.workplace === loc.id && /field|animal|watch|work/i.test(o.activity || "")) return "work";   // the farmer, the lifeguard
      // a festival: stall keepers stand at their stalls, people stroll with lanterns, eat at the fair, dance
      if (o.anim === "festival" && festival) {
        const f = hash(o.id + ":fest") % 10, seats = seatsOf(loc.id).length;
        if (festival.id === "lantern") return f < 4 ? "home" : f < 7 ? "chat" : seats ? "rest" : "home";   // stroll, chat, sit with a lantern
        return { market: f < 6 ? "work" : "wander", harvest: f < 6 ? "eat" : "chat", music: f < 8 ? "work" : "chat" }[festival.id] || "wander";
      }
      // at the pool: most are in the water (a new draw every half hour), the rest on the loungers
      if (WATER_TYPES.has(loc.type) && room.grid?.water && !facilities.wants(o) && !/lunch|dinner|breakfast|eating|snack|reading/i.test(o.activity || "") &&
        (/\bswim/i.test(o.activity || "") || hash(o.id + ":swim:" + clockDay + ":" + Math.floor(clockMin / 30)) % 10 < 7)) return "swim";
      // what their plan says comes first: eating or reading sits them on a bench
      const seats = seatsOf(loc.id).length;
      if (seats && /lunch|dinner|breakfast|eating|a bite|sandwich|picnic|snack/i.test(o.activity || "")) return "eat";
      if (seats && /\b(reading|reads?)\b/i.test(o.activity || "")) return "work";
      // an ordinary day: some stroll, some stand and chat in twos, some sit on a bench, some just linger
      const k = hash(o.id + ":" + clockDay) % 10;
      return k < 3 ? "wander" : k < 6 ? "chat" : k < 8 && seats ? "rest" : "home";
    }
    // a cinema, the chapel: whatever brought them, visitors sit in the rows (and face the front)
    if ((WORK_ANIM[loc.type] === "sit" || WORK_ANIM[loc.id] === "sit") && o.workplace !== loc.id && seatsOf(loc.id).length) return "work";
    // a concert: the audience sits on the chairs either side of the stage
    if (loc.type === "music_hall" && o.workplace !== loc.id && seatsOf(loc.id).length) return "rest";
    // at the salon you sit in a chair (for a cut, or waiting for one)
    if ((loc.type === "salon" || loc.id === "salon") && o.workplace !== loc.id && seatsOf(loc.id).length) return "rest";
    // waiting (to see the doctor, for a friend) where there are chairs: sat on one
    if (/\bwait(s|ing)?\b/i.test(o.activity || "") && o.workplace !== loc.id && seatsOf(loc.id).length) return "rest";
    if (/full|wait|browsing|visit|spending time|shopping|stopping by|errand|delivering/i.test(o.activity || "")) return "wander";
    if (/lunch|dinner|breakfast|eating|a bite|having coffee|having a drink|snack/i.test(o.activity || "")) return "eat";
    if (/\b(reading|reads?|writing|writes?)\b/i.test(o.activity || "")) return "work";   // book / pen in hand, anywhere
    // out to talk ("Chatting on at the tavern"): with someone here (syncRoom), not at their own work
    if (o.workplace !== loc.id && /\b(chat|chats|chatting|talking|gossip(ing)?|catching up|socializing|hanging out)\b/i.test(o.activity || "")) return "chat";
    if (activityAnim(o.activity)) return "work";                     // working out, a movie, a concert: anyone
    if (o.workplace && o.workplace === loc.id) return "work";        // only the people who work here do its work
    // at home: about half the time sat on the sofa or a chair, pottering about the rest (a new
    // draw every hour and a half)
    if ((loc.type === "house" || loc.type === "apartment") && seatsOf(loc.id).length &&
      hash(o.id + ":sofa:" + clockDay + ":" + Math.floor(clockMin / 90)) % 2) return "rest";
    return loc.type === "house" || loc.type === "apartment" || loc.id === o.workplace ? "home" : "wander";
  }
  // workers stand at the back of the room (by the counter, the oven, the shelves); others anywhere
  function roomSpot(id, mode) {
    const cells = roomyCells(), h = hash(id);
    if (!cells.length) return { fx: 0.25 + (h % 6) * 0.1, fy: mode === "work" ? 0.45 : 0.65 };
    const top = cells[0][1];
    // where everyone else stands or is heading: two people never share a spot
    const taken = takenSpots(id);
    const pick = (list) => {
      for (let i = 0; i < list.length; i++) {
        const c = list[(h + i) % list.length], s = cellCentre(c[0], c[1]);
        if (!crowded(s, taken)) return s;
      }
      // full: the emptiest place there is
      return emptiest(list, taken);
    };
    if (mode === "work" || mode === "sleep") return pick(cells.filter(([, y]) => y <= top + 3));
    if (mode === "eat") {
      // eating: at a table, i.e. a floor cell right next to furniture, away from the door
      const sp = room.spawn;
      // furniture = something standing in the room, with floor again behind it (not a wall)
      const thing = (x, y, dx, dy) => {
        if (cellFree(x + dx, y + dy)) return false;
        for (let k = 2; k <= 8; k++) if (cellFree(x + dx * k, y + dy * k)) return true;
        return false;
      };
      const atTable = cells.filter(([x, y]) => y > top + 3 &&
        (thing(x, y, 0, -1) || thing(x, y, -1, 0) || thing(x, y, 1, 0)) &&
        Math.hypot(cellCentre(x, y).fx - sp.fx, cellCentre(x, y).fy - sp.fy) > 0.2);
      if (atTable.length) return pick(atTable);
    }
    const mid = cells.filter(([, y]) => y > top + 3);
    return pick(mid.length ? mid : cells);
  }
  // rooms whose back wall is shelves, books or pictures to look at
  const BROWSE = new Set(["general_store", "library", "museum", "flower_shop", "bookshop"]);
  // a spot on the floor right in front of the back wall, away from where anyone else is going
  function shelfFloor(r) {
    const cells = roomyCells();
    if (!cells.length) return randomFloor();
    const top = cells[0][1], row = cells.filter(([, y]) => y <= top + 2);
    const taken = takenSpots(r.id);
    for (let i = 0; i < 12; i++) {
      const c = row[Math.floor(Math.random() * row.length)], s = cellCentre(c[0], c[1]);
      if (!crowded(s, taken)) return s;
    }
    return randomFloor();
  }
  // where someone can stop and stand: floor two cells either side too, so the body (wider than
  // the feet) does not end up drawn half over a display case or a counter beside it
  // where everybody (but this one) is, or is on the way to
  function takenSpots(id) {
    return Object.entries(room.people).filter(([k]) => k !== id).map(([k, p]) => {
      const end = p.path.length ? p.path[p.path.length - 1] : p;
      return { id: k, fx: end.fx, fy: end.fy, sits: p.el.dataset.seat === "1" };
    });
  }
  // too close to somebody: one would hide the other (further down the picture is in front, and in
  // front of someone sitting takes more room, as they are lower)
  const crowded = (s, taken, dx = 0.08) => {
    dx /= zoom();
    const dy = tall();
    return taken.some((t) => Math.abs(t.fx - s.fx) < dx && s.fy - t.fy > -dy && s.fy - t.fy < (t.sits ? dy + 0.03 / zoom() : dy));
  };
  // how much of the room's height a person takes up: nearer than that in front of someone hides them
  const tall = () => {
    const p = Object.values(room.people)[0]?.el;
    return Math.min(0.2 / zoom(), Math.max(0.12 / zoom(), p && stage.offsetHeight ? p.offsetHeight / stage.offsetHeight : 0.15 / zoom()));
  };
  const roomAround = (s, taken) => Math.min(1, ...taken.map((t) => Math.hypot((t.fx - s.fx) * zoom() / 0.08, (t.fy - s.fy) / tall())));
  const emptiest = (cells, taken) => cells.map(([x, y]) => cellCentre(x, y))
    .map((s) => [s, roomAround(s, taken)]).reduce((a, b) => (b[1] > a[1] ? b : a))[0];
  // the nearest floor to a point that is not on top of anybody (next to whom you talk to, in a queue)
  function clearFloor(p, id) {
    const taken = takenSpots(id);
    let best = null;
    for (const [x, y] of freeCells()) {
      const c = cellCentre(x, y), d = Math.hypot(c.fx - p.fx, c.fy - p.fy);
      if ((!best || d < best.d) && !crowded(c, taken, 0.066)) best = { c, d };
    }
    if (best && best.d < 0.2) return best.c;
    const near = freeCells().filter(([x, y]) => { const c = cellCentre(x, y); return Math.hypot(c.fx - p.fx, c.fy - p.fy) < 0.1; });
    return near.length ? emptiest(near, taken) : nearestFloor(p);
  }
  function roomyCells() {
    const all = freeCells(), roomy = all.filter(([x, y]) => [-2, -1, 1, 2].every((d) => cellFree(x + d, y)));
    return roomy.length ? roomy : all;
  }
  function randomFloor() {
    const cells = roomyCells();
    if (!cells.length) return { fx: FLOOR.x1 + Math.random() * (FLOOR.x2 - FLOOR.x1), fy: 0.5 + Math.random() * (FLOOR.y2 - 0.5) };
    // not right in front of (or on top of) somebody: they would hide each other
    const taken = takenSpots();
    for (let i = 0; i < 24; i++) {
      const c = cells[Math.floor(Math.random() * cells.length)], s = cellCentre(c[0], c[1]);
      if (!crowded(s, taken)) return s;
    }
    return emptiest(cells, taken);
  }

  const facing = (r) => (r.el.dataset.seat === "1" && r.el.dataset.face === "away" ? -1 : 1);   // down = towards you; back to you: up
  // how someone settles where they do something: a side-on seat its own way, else facing the room
  const settle = (r) => (r.el.dataset.seat === "1" && r.el.dataset.face === "lie" ? pose(r, 0, 1, 0) : r.el.dataset.seat === "1" && SIDE[r.el.dataset.face] ? pose(r, SIDE[r.el.dataset.face], 0, 0) : pose(r, 0, facing(r), 0));
  const SIDE = { left: -1, right: 1 };
  function roomSprite(id, name, avatar, walk, isPlayer) {
    const el = document.createElement("button");
    el.type = "button";
    el.className = "map-item npc room-person" + (isPlayer ? " player" : "") + (walk ? " has-walk" : "");
    el.classList.toggle("child", !isPlayer && !!people[id]?.child);
    el.innerHTML = `<span class="prop"></span><span class="bedroll"></span>${spriteHTML(avatar, walk)}<span class="cover"></span><span class="gest-fx"></span><span class="label">${esc(name)}</span>`;
    if (!isPlayer) gaitVars(el, people[id]?.gait);
    el.querySelector(".rig").insertAdjacentHTML("beforeend", `<span class="held"></span>`);   // moves with the body
    skinOf(walk).then((c) => c && el.style.setProperty("--skin", c));
    el.dataset.act = "";
    addPuppet(el, walk);
    sleepHead(el, walk);
    if (!isPlayer) {
      el.addEventListener("click", () => showNpc(id));
      attachHover(el, () => personHover(people[id]));
    } else el.addEventListener("click", showPlayer);
    stage.appendChild(el);
    return el;
  }
  function roomPerson(id, name, avatar, walk, isPlayer, at) {
    const el = roomSprite(id, name, avatar, walk, isPlayer);
    const r = { id, el, walk, frames: el.querySelector(".frames"), fx: at.fx, fy: at.fy, path: [], next: 0, player: isPlayer };
    pose(r, 0, -1, 0);
    roomPlace(r);
    return r;
  }
  function roomPlace(r) {
    const sw = r.player && stage.clientWidth || 0, sh = stage.clientHeight || 1;      // you: on a whole pixel, as the view is
    r.el.style.left = (sw ? Math.round(r.fx * sw) / sw : r.fx) * 100 + "%";
    r.el.style.top = (sw ? Math.round(r.fy * sh) / sh : r.fy) * 100 + "%";
    if (r.said) { r.said.style.left = r.el.style.left; r.said.style.top = r.el.style.top; }
    r.el.style.setProperty("--fx", r.fx);
    r.el.style.setProperty("--fy", r.fy);
    r.el.style.zIndex = 10 + Math.round(r.fy * 1000);
    if (r.player) fadeTrees(r);
    const wet = inWater(r.fx, r.fy) && !r.ride?.down || !!r.ride?.wet;
    if (wet !== r.el.classList.contains("swimming")) {
      r.el.classList.toggle("swimming", wet);
      if (wet && !room.settle) splash(r);             // in off the side: a splash (not when you walk in to find them swimming)
    }
  }
  function splash(r) {
    const s = document.createElement("span");
    s.className = "splash";
    s.style.left = r.fx * 100 + "%"; s.style.top = r.fy * 100 + "%";
    s.style.zIndex = 11 + Math.round(r.fy * 1000);
    stage.appendChild(s);
    setTimeout(() => s.remove(), 900);
  }
  function sizeRoom() {
    if (!room.loc) return;
    stage.style.setProperty("--zoom", zoom());
    if (room.people.__player) moveView(me.game_over && room.eye || room.people.__player);
    stage.style.setProperty("--ph", Math.round(stage.clientHeight * personH()) + "px");   // a person is this tall
    stage.style.setProperty("--phf", stage.style.getPropertyValue("--ph"));               // (a grown-up: children are CHILD of it, style.css)
    stage.style.setProperty("--sw", stage.clientWidth + "px");     // the room picture's size, for the
    stage.style.setProperty("--sh", stage.clientHeight + "px");    // bed covers cut out of it
    // whoever sits: what hides them (a table's edge, a backrest) is measured in pixels
    stage.querySelectorAll('.room-person[data-seat="1"]').forEach((el) => el._seat && sitOn(el, el._seat));
  }
  window.addEventListener("resize", sizeRoom);

  // the square is open on all four sides: you walk in (and out) wherever a road meets it
  const PLAZA_SIDES = { west: { fx: 0.17, fy: 0.498 }, east: { fx: 0.83, fy: 0.498 }, north: { fx: 0.5, fy: 0.18 } };
  // the far ends of the other paths out of a place (walk_fixes.json "_way_out"): walk off there and you have left
  const SIDE_OUTS = { plaza: { west: 0.06, east: 0.94, north: 0.07 }, park: { north: 0.07, east: 0.89 } };
  function sideOf(loc, x, y) {
    const pl = mapData.plaza, cx = pl ? pl.cx : loc.x + loc.width / 2, cy = pl ? pl.cy : loc.y + loc.height / 2;
    const dx = x - cx, dy = y - cy;
    return Math.abs(dx) > Math.abs(dy) ? (dx < 0 ? "west" : "east") : (dy < 0 ? "north" : "south");
  }
  async function openRoom(loc, side = null) {
    if (!loc || (loc.indoor === false && !loc.interior_url)) return;   // open-air: only with a close-up scene
    if (room.loc?.id === loc.id) return;
    if (room.loc) closeRoom(false);
    if (!loc.interior_url) return;                    // no picture of the inside: you are just in there
    room.loc = loc;
    room.grid = null; room.eye = null;
    $("room-img").src = loc.interior_url;
    stage.style.setProperty("--room", `url('${loc.interior_url}')`);
    $("room-name").textContent = loc.name;
    if ($("room-hint")) $("room-hint").textContent = me.game_over ? "Your funeral · WASD or arrow keys to look around · Leave when you are ready" : "WASD or arrow keys to walk · " +
      (loc.type === "plaza" ? "walk out on any side to leave" : "walk out through the door at the bottom to leave");
    roomBox.hidden = false;
    hoverCard.hidden = true;
    setHud(false);                                   // the town panel would cover the room's title and buttons
    for (const o of Object.values(people)) {         // what they said on the street would show through the room
      if (o.location_id === loc.id && o.el) { o.el.querySelector(".bubble")?.remove(); o.el.classList.remove("speaking"); }
    }
    if (selectedLoc) { infoCard.hidden = true; selectedLoc = null; }   // the room has its own buttons; a person's card stays
    sizeRoom();
    keys.clear();
    let grid = await loadGrid(loc.floor_url);
    if (WATER_TYPES.has(loc.type)) grid = await loadWater(loc.interior_url, grid);
    if (loc.type === "bathhouse") grid = addBath(grid, ROOM_SPOTS.bathhouse.bath);
    if (room.loc !== loc) return;                    // left again while the grid was loading
    room.grid = grid;
    room.out = findOut();
    room.spawn = room.out ? nearestFloor({ fx: 0.5, fy: 0.8 }) : findSpawn();
    room.out ||= room.spawn;
    dropPockets();
    const p = people.__player;
    const start = loc.type === "plaza" && PLAZA_SIDES[side] ? nearestFloor(PLAZA_SIDES[side]) : room.spawn;
    room.people.__player = roomPerson("__player", p.name, p.avatar, p.walk, true, start);
    syncPlayerAction();
    drawRoomButtons();
    drawStones();
    drawFronts();
    drawCardSpot();
    room.settle = true; syncRoom(); room.settle = false; logBody.scrollTop = logBody.scrollHeight;
    showFestival(festival);
  }
  // leave = true: you walked out of the door (you stand in front of it on the street)
  function closeRoom(leave = true, side = null) {
    if (!room.loc) return;
    const loc = room.loc;
    cards.close();
    facilities.clear();
    for (const r of Object.values(room.people)) { r.el.remove(); r.said?.remove(); }
    room.people = {}; room.loc = null; room.grid = null; room.moreFns = false;
    drawStones(); drawFronts();
    roomBox.hidden = true;
    keys.clear();
    if (!leave) return;
    const o = people.__player;
    o.steppedOut = loc.id;                           // still on its ground, perhaps: do not walk straight back in
    const pl = mapData.plaza;
    if (side && side !== "south" && loc.type === "plaza" && pl) {   // out on the road on that side
      const [ux, uy] = { west: [-1, 0], east: [1, 0], north: [0, -1] }[side];
      Object.assign(o, { x: pl.cx + ux * (pl.r + 14), y: pl.cy + uy * (pl.r + 14) });
    } else Object.assign(o, outside(loc, 20));
    o.path = []; o.free = true; o.away = false;
    setInside(o, false);
    const d = side && side !== "south" && pl ? { x: pl.cx, y: pl.cy } : doorOf(loc), fx = o.x - d.x, fy = o.y - d.y;    // face the way out
    o.el.classList.toggle("face-right", !o.walk && fx > Math.abs(fy));
    pose(o, fx, fy, 0);
    place(o);
    follow(o.x, o.y - SPRITE_H / 2);
    addLocalLog("action", `You step out of ${loc.name}.`);
  }
  // busy here (a movie, a night's sleep): you stay until it is done, as with the keys
  $("room-leave").onclick = () => me.game_over ? (me.at_grave = false, closeRoom(false), showGameOver(me.game_over)) : (tied() && me.busy.location_id === room.loc?.id ? busyHint() : closeRoom(true));

  // the building's buttons (Eat a meal, Sleep...) above the room: the first few, the rest behind a little triangle
  const FNS_SHOWN = 2, MORE_FNS = '<button type="button" class="btn btn-sm btn-warning fns-more" title="More to do here" aria-label="More to do here">⋯ <i>▾</i></button>';
  document.addEventListener("pointerdown", (e) => {        // a click anywhere else shuts it again
    if (room.moreFns && !e.target.closest(".fns-list, .fns-more")) { room.moreFns = false; drawRoomButtons(); }
  });
  function drawRoomButtons() {
    const loc = room.loc;
    if (!loc) return;
    if (me.game_over) { $("room-fns").innerHTML = ""; facilities.drawSpots([], () => {}); return; }      // (the dead only watch)
    $("room-fns").innerHTML = offers(loc).map((f) => {
      const ok = !f.owner_only || loc.id === MY_HOME, now = canNow(loc, f);
      return ok ? `<button type="button" class="btn btn-sm btn-warning room-fn" data-fn="${esc(f.id)}" ${tied() || !now ? "disabled" : ""}
        title="${esc(now ? fx(f) : isOpen(loc) ? `Only ${hoursText(f.hours)}` : `Closed now (open ${hoursText(loc.hours)})`)}">${f.icon} ${esc(f.label)}${f.price ? ` <small>🪙${f.price}</small>` : f.wage ? ` <small>+🪙${f.wage}</small>` : ""}</button>` : "";
    }).filter(Boolean).map((b, i, all) => (all.length > FNS_SHOWN + 1 && i === FNS_SHOWN ? MORE_FNS + b : b)).join("") + (loc.stock?.length ? '<button type="button" class="btn btn-sm btn-light room-shop" id="room-shop" title="Buy things to take along">🛒 Shop</button>' : "");
    const first = $("room-fns").querySelector(".fns-more");      // what comes after the first few goes into a list that opens and shuts
    if (first) {
      const list = document.createElement("span");
      list.className = "fns-list"; list.hidden = !room.moreFns;
      while (first.nextElementSibling?.classList.contains("room-fn")) list.appendChild(first.nextElementSibling);
      first.after(list);
      first.classList.toggle("open", !!room.moreFns);
      first.setAttribute("aria-expanded", String(!!room.moreFns));
      first.addEventListener("click", () => { room.moreFns = !room.moreFns; drawRoomButtons(); });
    }
    const rites = !festival?.on || festival.venue !== loc.id ? [] : festival.id === "funeral" ? [["flower", "🌹 Lay a flower"], ["candle", "🕯️ Light a candle"], ["bow", "🙇 Bow"]]
      : festPlan() ? [["join", "🎉 Join in"]] : [];
    $("room-fns").insertAdjacentHTML("beforeend", rites.map(([id, label]) => `<button type="button" class="btn btn-sm btn-light" data-rite="${id}">${label}</button>`).join(""));
    $("room-fns").querySelectorAll("[data-rite]").forEach((b) => b.addEventListener("click", () => youRite(b.dataset.rite)));
    $("room-shop")?.addEventListener("click", () => showLocation(loc));
    $("room-fns").querySelectorAll(".room-fn").forEach((b) => b.addEventListener("click", () => { room.moreFns = false; useFunction(loc.id, b.dataset.fn); drawRoomButtons(); }));
    facilities.drawSpots(offers(loc), (fn) => (tied() ? busyHint() : useFunction(loc.id, fn)));
  }

  // the room's bed, or the free side of a double one; null = no bed, or it is taken
  function freeBed(r) {
    let spot = ROOM_SPOTS[rk(room.loc.id)]?.sleep;
    if (!spot) return null;
    // "wed": once you are married you two share your bed, side by side
    if (spot.wed && me.partner?.stage === "married") spot = { ...spot, fx: spot.wed[0], second: { fx: spot.wed[1] } };
    const taken = Object.values(room.people).filter((p) => p !== r && p.pillow != null).map((p) => p.pillow);
    const i = [spot, spot.second && { ...spot, ...spot.second }].findIndex((b, k) => b && !taken.includes(k));
    return i < 0 ? null : { ...spot, ...(i ? spot.second : {}), pillow: i };
  }
  // No bed in the picture and nobody's house (the inn's lobby, a shop with rooms above, the farm):
  // whoever sleeps there is upstairs or indoors, out of sight, not on the shop floor
  const sleepsAway = (loc) => loc.type !== "house" && !ROOM_SPOTS[rk(loc.id)]?.sleep;
  function drawAway() {
    const washing = Object.values(room.people).filter((r) => r.el.dataset.up === "work").map((r) => people[r.id]?.name);
    const names = Object.values(room.people).filter((r) => r.el.classList.contains("away") && r.el.dataset.up !== "work")
      .map((r) => (r.player ? "You" : people[r.id]?.name || "Someone"));
    const are = names.length > 1 || names[0] === "You" ? " are" : " is";
    const text = (names.length ? "💤 " + names.join(", ") + are + (room.loc.indoor === false ? " asleep indoors" : room.loc.type === "house" ? " asleep in the next room" : " asleep upstairs") : "") + (washing.length ? `${names.length ? " · " : ""}🛁 ${washing.join(", ")} in the bath` : "");
    if ($("room-away").textContent !== text) $("room-away").textContent = text;
    $("room-away").hidden = !text;
  }

  // who is in the room: people come in through the door and leave through it
  function syncRoom() {
    const loc = room.loc;
    if (!loc || !room.people.__player) return;
    // in a room: whoever has arrived; in an open-air scene also whoever is still crossing the place
    // to their own spot in it (they come in from the way in, at the bottom)
    const here = Object.values(people).filter((o) => !o.isPlayer && o.location_id === loc.id &&
      (!o.path.length || (loc.indoor === false && o.goal === loc.id)))
      // staff first (customers go to them), those come to talk last (they sit down by whoever sits)
      .sort((a, b) => (b.workplace === loc.id) - (a.workplace === loc.id) ||
        (roomMode(a, loc) === "chat") - (roomMode(b, loc) === "chat"));
    for (const o of here) {
      let mode = roomMode(o, loc);
      // a customer: some go up to whoever works here (the counter, a stall) and chat with them; one
      // who came to buy or send something always does
      const errand = /\b(buy|buying|order|ordering|pick(ing)? up|send|sending|post(ing)?|mail(ing)?|letters?|parcels?|stamps?)\b/i.test(o.activity || "");
      if (mode === "wander" && o.workplace !== loc.id && (errand || hash(o.id + ":shop:" + clockDay + ":" + Math.floor(clockMin / 60)) % 5 < 2) &&
        here.some((w) => w.id !== o.id && (w.workplace === loc.id || (w.anim === "festival" && festival?.id === "market"))))
        mode = "shop";
      // the plan names someone who is here ("Chatting with Ivy", "Visiting Bob"): go to them. To
      // whoever works here at their counter, to anyone else to stand and talk.
      const named = ["wander", "home", "chat"].includes(mode) && o.workplace !== loc.id &&
        here.find((w) => w.id !== o.id && new RegExp("\\b" + w.name + "\\b", "i").test(o.activity || ""));
      const dines = mode === "eat" && here.find((w) => w.id !== o.id && new RegExp("with " + w.name + "\\b", "i").test(o.activity || ""));
      if (named) mode = named.workplace === loc.id ? "shop" : "chat";
      const chair = cardChairs[o.id];                 // at the card table with you
      if (chair) mode = "rest";
      let r = room.people[o.id];
      if (!r) r = room.people[o.id] = roomPerson(o.id, o.name, o.avatar, o.walk, false, room.spawn);
      r.want = named ? named.id : null;
      // came in before whoever they are here for: go over once that person is in the room too
      if ((mode === "shop" || mode === "chat") && r.key === mode + "|" && !r.buddy &&
        r.want && room.people[r.want]) r.key = "";
      r.leaving = false;
      // someone you came with does what you do, next to you
      const mate = me.busy?.with === o.id && PLAYER_ACTION[me.busy.function];
      if (mate) mode = mate.mode === "home" ? "wander" : mate.mode;
      let wk = mate?.work || workKind(o, loc);
      const fest = o.anim === "festival" && !chair && !mate && o.workplace !== loc.id ? festStation(r, o) : null;
      const kid = !fest && !mate && o.child && o.anim === "idle" && (/\bplaying\b/i.test(o.activity || "") || loc.type === "pool");
      let fac = null;
      if (!facilities.has() || chair) fac = null;
      else if (mate) {                               // with you: the next swing, the other side of the board
        fac = r.facFn === me.busy.function && r.station ? r.station : facilities.forFunction(r, me.busy.function, room.people.__player);
        r.facFn = me.busy.function;
      } else if (!fest && o.anim !== "festival" && o.workplace !== loc.id && (kid || ["wander", "home", "rest", "chat"].includes(mode) && !named) && !(kid && mode === "swim" && hash(o.id + clockDay + ":" + Math.floor(clockMin / 30)) % 2)) fac = facilities.take(r, o, clockDay, clockMin, kid);
      if (!mate) r.facFn = "";
      const plays = kid && !facilities.has() ? playStation(r) : null;
      if (plays || fac) mode = "work";
      const gym = fest || plays || fac || (mode === "work" && wk === "lift" ? gymStation(r, /contest/i.test(o.activity || "")) : null);
      if (fest) mode = "work";
      if (gym) wk = gym.kind; else r.station = null;
      const key = mode + "|" + (mode === "work" ? wk : "") + (gym ? gym.fx + "," + gym.fy : "") + (mate ? "|you" : "") + (chair ? "|cards" + (chair.n ?? "") : "");
      if (r.key !== key) {                           // a new activity: go to its spot
        r.mode = mode; r.key = key;
        // in bed: asleep, or ill (at home, or on the clinic's bed), unless someone already lies there
        const bedSpot = ROOM_SPOTS[rk(loc.id)]?.sleep;
        const own = o.child && loc.type === "house";     // children have a bed of their own, in the next room
        const bed = !own && (mode === "sleep" || (mode === "sick" && bedSpot)) ? freeBed(r) : null;
        r.pillow = bed ? bed.pillow : null;
        const up = (mode === "sleep" || wk === "wash" && mode === "work") && (sleepsAway(loc) || own && mode === "sleep"), stairs = ROOM_SPOTS[rk(loc.id)]?.stairs;
        r.el.classList.toggle("away", up);           // (still seen while they walk there)
        r.el.dataset.up = up ? mode : "";
        // sitting through a film or a service, or a visitor reading: in a seat / at a table, as you do
        const spot = mode === "work" && (wk === "sit" || (wk === "read" && o.workplace !== loc.id)) ? "eat" : mode;
        // sit down: through a film or a service, to rest, to eat, a visitor to read
        const sits = (mode === "work" && wk === "sit") || mode === "rest" || mode === "eat" ||
          (mode === "work" && wk === "read" && o.workplace !== loc.id) ||
          (mode === "sick" && !bed && loc.type !== "house");   // ill and the bed taken: a chair to wait on
        // at work where their place is the chair behind a desk (the doctor, the librarian, the mayor)
        // (the pianist too: on the piano bench, unless somebody already plays)
        const piano = loc.type === "music_hall" && /piano|concert/i.test(o.activity || "") && !Object.values(room.people).some((p) => p !== r && p.atPiano);
        const desk = mode === "work" && o.workplace === loc.id && (piano || !ROOM_SPOTS[rk(loc.id)]?.posts) && seatsOf(loc.id).find((s) => s.staff);
        r.atPiano = !!(piano && desk);
        let seat = chair ? (chair.face ? chair : null) : desk || (sits ? (mate && room.people.__player && seatNear(o.id, room.people.__player)) ||
          (dines && room.people[dines.id]?.mode === "eat" && seatNear(o.id, room.people[dines.id])) || seatFor(o.id, mode === "eat") : null);   // eating with someone: beside them
        const buddy = mode === "chat" ? chatBuddy(r) : mode === "shop" ? shopFront(r) :
          mode === "work" && loc.indoor === false && festival?.id === "market" ? stallFor(o.id) : null;
        // come to talk and nobody stands free to talk with: sit down by someone sitting (the next
        // stool at the bar, the same table) and talk there
        if (mode === "chat" && !buddy && loc.indoor !== false) {
          const sitter = Object.values(room.people).find((p) => p !== r && !p.player && !p.leaving && p.el.dataset.seat === "1");
          seat = sitter ? seatNear(o.id, sitter) : null;
          if (seat) { mode = "rest"; r.mode = "rest"; }
        }
        r.toTable = !!chair;
        r.path = chair && !seat ? roomPath(r, chair) : mode === "mourn" ? roomPath(r, mournSpot(r.id)) : mode === "swim" ? roomPath(r, waterSpot(r.id)) : mode === "wander" || mode === "home" ? [] : seat ? pathToSeat(r, seat) :
          buddy ? roomPath(r, buddy) : null;
        if (up && stairs) r.path = roomPath(r, stairs);
        if (gym) r.path = fac ? facPath(r, fac) : stationPath(r, gym);
        if (wk === "vows") r.path = roomPath(r, nearestFloor(ALTAR.partner));
        r.stage = mode === "work" && wk !== "wash" && !gym && o.workplace === loc.id && !r.path ? stageSpot(o.id, loc.id) : null;
        if (r.stage != null) {
          const at = ROOM_SPOTS[rk(loc.id)], post = at.posts[r.stage];
          const behind = r.post && !r.postOut;              // already behind the counter
          if (behind && post.in) r.path = r.post === post ? [] : [post];   // along behind it
          else if (behind) { r.path = [post]; outFromBehind(r); }          // out round its end to a post outside
          else r.path = at.front ? [...roomPath(r, nearestFloor(at.front)), post] : roomPath(r, post);
          if (post.in) { r.post = post; r.postOut = false; }
        }
        else if (!r.path) r.path = roomPath(r, bed || roomSpot(o.id, spot));
        if (r.stage == null) outFromBehind(r);       // done behind the counter: out round its end
        if (room.settle) {                           // you just walked in: who was here already is in place
          let end = r.path.length ? r.path[r.path.length - 1] : randomFloor();
          for (let i = 0; i < 8 && !r.path.length && Math.hypot(end.fx - room.spawn.fx, end.fy - room.spawn.fy) < 0.2; i++) {
            end = randomFloor();                     // not by the door, where you come in
          }
          r.fx = end.fx; r.fy = end.fy; r.path = []; roomPlace(r);
        }
        if (r.path.length) r.el.classList.add("walking");   // on the way there: not lying down yet
        r.el.dataset.bed = bed ? "1" : "";
        r.el.dataset.lie = bed?.lie ?? -90;
        r.el.style.setProperty("--fold", bed?.fold ?? 0);
        sitOn(r.el, seat);
        r.next = 0;
        r.el.dataset.mode = bed ? "sleep" : mode;     // ill in bed: lying down like a sleeper (🤒, not 💤)
        r.el.dataset.work = wk;
        const h = fest ? festHeld(fest, o) : fac ? fac.held || null : plays ? HOLD[gym.kind] || null : gym ? GYM_HOLD[gym.kind] || null : heldFor(o, loc, mode), held = r.el.querySelector(".held");
        held.className = "held" + (h ? " " + h.kind : "") + (o.anim === "festival" && h?.kind === "item" ? " carry" : "") + (h?.thing === "🏮" ? " glow" : "");
        held.innerHTML = heldHTML(h);
        setAct(r.el, mode, wk, h);
        if (fest) setStation(r, fest, o); else { r.el.dataset.mirror = ""; r.el.classList.remove("ringing"); r.el.toggleAttribute("data-side-on", false); r.el.style.removeProperty("--lag"); }
        if (mode !== "mourn") { r.place = null; r.lit = false; r.el.classList.remove("lit"); }
        // (eating side-on at a table: the puppet has only a front, so the food is shown on its own,
        // held in front of them and lifted to the mouth now and then; style.css "side-eat")
        setProp(r.el, mode === "sick" ? "🤒" : mode === "sleep" ? "💤" :
          mode === "work" && wk === "wash" ? "🫧" : mode === "work" && r.el.dataset.work === "sway" ? "🎵" : mode === "eat" && seat && SIDE[seat.face] ? h?.thing || "🍽️" : "");
        if (!r.path.length) {
          faceRoom(r);
          const b = r.buddy && room.people[r.buddy];
          if (b && !b.player && !b.path.length) faceRoom(b);
        }
      }
    }
    for (const r of Object.values(room.people)) {
      if (r.player || r.leaving || r.preview || here.some((o) => o.id === r.id)) continue;
      r.leaving = true; r.path = roomPath(r, room.out || room.spawn);   // off they go, out of the door
      r.pillow = null; r.el.classList.remove("away"); r.el.dataset.up = "";
      outFromBehind(r);
      sitOn(r.el, null);                                     // (up from their seat first)
      const was = r.buddy && room.people[r.buddy];
      r.mode = "wander"; r.key = ""; r.buddy = null;
      if (was && !was.player && !was.path.length) faceRoom(was);   // who they talked to turns back
      r.el.dataset.mode = "wander";
      r.el.dataset.act = "";
      setProp(r.el, "");
    }
    // the film is on while somebody runs it, or you are watching
    let film = $("room-film");
    if (loc.type === "cinema" && (me.busy?.function === "movie" || here.some((o) => o.workplace === loc.id))) {
      if (!film) { film = Object.assign(document.createElement("div"), { id: "room-film", className: "room-film", innerHTML: "<i></i><b>🍁</b><b>🚂</b><b>🌙</b>" }); stage.prepend(film); }
    } else film?.remove();
    $("room-occ").textContent = `👥 ${here.length + 1}${loc.capacity && loc.indoor !== false ? "/" + loc.capacity : ""}`;
    drawAway();
    drawRoomButtons();
  }

  function stallFor(id) {
    const stalls = ROOM_SPOTS[rk(room.loc?.id)]?.stalls;
    if (!stalls) return null;
    const taken = Object.values(room.people).filter((p) => p.id !== id)
      .map((p) => (p.path.length ? p.path[p.path.length - 1] : { fx: p.fx, fy: p.fy }));
    const s = stalls.find((s) => !taken.some((t) => Math.abs(t.fx - s.fx) < 0.03 && Math.abs(t.fy - s.fy) < 0.03));
    return s ? nearestFloor(s) : null;
  }
  // a customer goes up to someone who works here (or keeps a stall) and stands in front of them
  function shopFront(r) {
    const workers = Object.values(room.people).filter((w) => !w.player && w !== r && w.mode === "work" &&
      w.el.dataset.seat !== "1" && (people[w.id]?.workplace === room.loc?.id || people[w.id]?.anim === "festival"));
    if (!workers.length && room.people[r.want] && !room.people[r.want].player) workers.push(room.people[r.want]);
    if (!workers.length) { r.buddy = null; return null; }
    const w = workers.find((x) => x.id === r.want) || workers[hash(r.id) % workers.length];
    const t = w.path.length ? w.path[w.path.length - 1] : { fx: w.fx, fy: w.fy };
    const n = Object.values(room.people).filter((p) => p.buddy === w.id).length;   // a queue: side by side
    r.buddy = w.id;
    // beside them and a little in front, far enough apart that neither hides the other: the first on
    // the side towards the middle of the room, the next on the other side, then further out
    // (out of doors at a stall only the open side: the stall and its crates are on the other)
    // behind a counter: across it from them, side by side along its front
    const served = (w.post || w.stage != null) && ROOM_SPOTS[rk(room.loc.id)]?.served;
    if (served) return nearestFloor({ fx: t.fx + [0, -1, 1, -2, 2][n % 5] * 0.07, fy: served });
    const out = room.loc?.indoor === false;
    const side = (t.fx > .5 ? -1 : 1) * (n % 2 && !out ? -1 : 1);
    const step = out ? n : Math.floor(n / 2);
    const spot = { fx: Math.min(.92, Math.max(.08, t.fx + side * (0.085 + 0.08 * step) / zoom())), fy: Math.min(.9, t.fy + 0.04 / zoom()) };
    return clearFloor(spot, r.id);
  }
  // the floor cell nearest a point (a spot by a counter may be on the furniture)
  function nearestFloor(p) {
    let best = null;
    for (const [x, y] of freeCells()) {
      const c = cellCentre(x, y), d = Math.hypot(c.fx - p.fx, c.fy - p.fy);
      if (!best || d < best.d) best = { c, d };
    }
    return best ? best.c : p;
  }
  // where you can really walk about: every cell your feet fit in that joins up with the door. A chair, a
  // bed, the gap behind a table are not in it, and keys alone cannot take you off them
  function openCells() {
    const g = room.grid;
    if (g.open) return g.open;
    const fits = (x, y) => { const c = cellCentre(x, y); return cellFree(x, y) && feetFit(c.fx, c.fy); };
    const from = room.spawn || findSpawn();
    const start = freeCells().filter(([x, y]) => fits(x, y))
      .map(([x, y]) => { const c = cellCentre(x, y); return [Math.hypot(c.fx - from.fx, c.fy - from.fy), x, y]; }).sort((a, b) => a[0] - b[0])[0];
    g.open = new Set();
    const q = start ? [[start[1], start[2]]] : [];
    for (const [x, y] of q) {                            // (grows while it is walked)
      const n = y * g.w + x;
      if (g.open.has(n) || !fits(x, y)) continue;
      g.open.add(n);
      q.push([x + 1, y], [x - 1, y], [x, y + 1], [x, y - 1]);
    }
    return g.open;
  }
  // the nearest place to step to from a spot you cannot walk away from; null when you can
  function wayOut(p) {
    const g = room.grid;
    if (!g) return null;
    const open = openCells();
    if (!open.size || (feetFit(p.fx, p.fy) && open.has(Math.floor(p.fy * g.h) * g.w + Math.floor(p.fx * g.w)))) return null;
    let best = null;
    for (const n of open) {
      const c = cellCentre(n % g.w, Math.floor(n / g.w)), d = Math.hypot(c.fx - p.fx, (c.fy - p.fy) * 0.75);
      if (!best || d < best.d) best = { c, d };
    }
    return best.c;
  }
  // how someone stands when they get there: in a seat its own way, chatting towards whoever they
  // talk to (customer and shopkeeper too), otherwise towards you
  function faceRoom(r) {
    if (r.speaking) { r.el.classList.remove("turned"); return pose(r, 0, 1, 0); }   // a eulogy: to everyone
    if (r.mode === "mourn") {                          // towards the grave: from the side you see their face and the candle
      const side = r.place?.side || "up";
      r.el.classList.toggle("turned", side === "up");
      r.el.dataset.mirror = side === "right" ? "1" : "";
      r.el.dataset.act = side === "up" ? "" : "mourn";
      pose(r, 0, side === "up" ? -1 : 1, 0);
      return;
    }
    if (r.toTable && cardChairs[r.id]?.up) { pose(r, 0, -1, 0); r.el.classList.add("turned"); return; }   // at the near end of the card table
    const b = r.buddy && room.people[r.buddy];
    const talking = b && ["chat", "shop"].includes(r.mode) || Object.values(room.people).some((p) => p.buddy === r.id && p.mode === "shop" && !p.path.length);
    r.el.classList.remove("turned");
    if (r.el.dataset.seat !== "1" && talking) {
      const other = b || Object.values(room.people).find((p) => p.buddy === r.id);
      const dx = other.fx - r.fx, dy = other.fy - r.fy;
      if (Math.abs(dx) > Math.abs(dy) * 0.6) pose(r, dx, 0, 0); else pose(r, 0, dy, 0);
      r.el.classList.toggle("turned", r.dir !== "down");   // the puppet has only a front
      return;
    }
    if (r.el.dataset.seat === "1" && r.el.dataset.face === "lie") return pose(r, 0, 1, 0);
    if (r.el.dataset.seat === "1" && SIDE[r.el.dataset.face]) return pose(r, SIDE[r.el.dataset.face], 0, 0);
    if (r.browse && r.mode === "wander" && r.el.dataset.seat !== "1") {   // at the shelves: looking at them
      pose(r, 0, -1, 0);
      r.el.classList.add("turned");
      return;
    }
    pose(r, 0, facing(r), 0);
  }
  // someone standing and chatting who has nobody yet: you go and stand facing them
  function chatBuddy(r) {
    const want = r.want && room.people[r.want];
    if (want && !want.player) {                      // the one their plan names, wherever they are
      r.buddy = want.id;
      if (!want.buddy && want.mode === "chat") want.buddy = r.id;
      const t = want.path.length ? want.path[want.path.length - 1] : { fx: want.fx, fy: want.fy };
      return clearFloor({ fx: Math.min(.92, Math.max(.08, t.fx + (t.fx > .5 ? -0.075 : 0.075) / zoom())), fy: t.fy }, r.id);
    }
    for (const b of Object.values(room.people)) {
      if (b === r || b.player || b.mode !== "chat" || b.buddy) continue;
      b.buddy = r.id; r.buddy = b.id;
      const t = b.path.length ? b.path[b.path.length - 1] : { fx: b.fx, fy: b.fy };
      return clearFloor({ fx: Math.min(.92, Math.max(.08, t.fx + (t.fx > .5 ? -0.075 : 0.075) / zoom())), fy: t.fy }, r.id);
    }
    r.buddy = null;
    return null;
  }

  // names never on top of each other (a row of sitters, a queue). Front to back, each name stays by
  // its own person: where it would cover a name already placed, it goes to the other end of them
  // (under their feet instead of over their head, or the other way), then one step further out.
  let labelsAt = 0;
  function declutterLabels(now) {
    if (now - labelsAt < 300) return;
    labelsAt = now;
    const k = stage.getBoundingClientRect().width / (stage.offsetWidth || 1) || 1;   // the room may be zoomed
    const placed = [];
    const hits = (b, dy) => placed.some((p) => b.left < p.right - 2 && b.right > p.left + 2 && b.top + dy < p.bottom - 1 && b.bottom + dy > p.top + 1);
    for (const r of Object.values(room.people).sort((a, b) => b.fy - a.fy)) {
      const lab = r.el.querySelector(".label");
      if (!lab || r.el.dataset.mode === "sleep") continue;          // asleep: the name shows on hover only
      lab.style.translate = "";
      const b = lab.getBoundingClientRect();
      if (!b.width) continue;
      const body = r.el.querySelector(".sprite").getBoundingClientRect(), h = b.height + 2;
      const over = b.bottom <= body.top + h;                       // the name is over their head now
      const other = over ? body.bottom + 2 - b.top : body.top - 2 - b.bottom;
      // sitting, their legs are in the seat or under the table: the name only goes further up
      const tries = r.el.dataset.seat === "1" ? [0, over ? -h : h, over ? -2 * h : 2 * h] : [0, other, over ? -h : h, over ? other + h : other - h];
      const dy = tries.find((d) => !hits(b, d)) ?? 0;
      if (dy) lab.style.translate = `0 ${dy / k}px`;
      placed.push({ left: b.left, right: b.right, top: b.top + dy, bottom: b.bottom + dy });
    }
  }

  function roomTick(dt, pathDt = dt) {
    // keys move by the short step (no stepping through a thin wall); walking a path takes the
    // time that really passed (a slow page walks as far, in bigger steps along the same path)
    if (!room.loc || !room.people.__player) return;
    moveView(me.game_over ? spirit(dt) : room.people.__player);
    const ROOM_SPEED = SPEED / zoom() ** 0.82;       // on the screen a little faster in a big place: it is a long way across
    const now = performance.now(), sw = stage.clientWidth || 1;
    declutterLabels(now);
    const aspect = sw / Math.max(1, stage.clientHeight);
    const strideLen = 13 * (stage.clientHeight * personH()) / SPRITE_H * (zoom() > 2 ? 1.9 : 1);   // steps scale with the people; long strides over a big place, not a patter of feet
    drawGym();
    facilities.step(dt);
    for (const r of Object.values(room.people)) {
      if (r.station?.ring && !r.path?.length && !r.leaving && !(r.player && !r.joined)) ringStep(r, dt, aspect, strideLen);
    }
    // on the treadmill: running where they are, their back to you
    for (const r of Object.values(room.people)) {
      if (r.station?.kind !== "run" || r.path?.length || r.el.dataset.work !== "run" || r.el.dataset.gest) continue;
      const pace = Math.min(4, clockSpeed);
      if (pace > 0) pose(r, 0, -1, strideLen * dt * 8 * Math.sqrt(pace), strideLen);
    }
    // you
    const you = room.people.__player, k = keyDir();
    pushOff(k.any);
    if (k.any && you.joined) leaveStation(you);
    if (k.any && you.rite) { you.rite = false; you.path = []; you.el.dataset.act = ""; you.el.dataset.mirror = ""; puppetHold(you.el, null); }
    if (k.any && !me.busy && !me.game_over) {
      const ox = you.fx, oy = you.fy;
      const nx = you.fx + k.dx * ROOM_SPEED * dt, ny = you.fy + k.dy * ROOM_SPEED * aspect * dt;
      if (feetFit(nx, you.fy)) you.fx = nx;
      if (feetFit(you.fx, ny)) you.fy = ny;
      if (you.fx === ox && you.fy === oy) {            // on a chair, or boxed in behind a table: any key gets you off it
        const out = wayOut(you);
        if (out) {
          const dx = out.fx - ox, dy = (out.fy - oy) / aspect, d = Math.hypot(dx, dy), f = Math.min(1, ROOM_SPEED * dt / (d || 1));
          sitOn(you.el, null);
          you.path = [];
          you.fx += (out.fx - ox) * f; you.fy += (out.fy - oy) * f;
        }
      }
      you.el.classList.add("walking");
      pose(you, k.dx, k.dy, Math.hypot((you.fx - ox) * sw, (you.fy - oy) * sw / aspect) || 0.0001, strideLen);
      roomPlace(you);
      // walking down into the door (just below the floor by the door): out you go
      if (k.dy > 0 && !feetFit(you.fx, ny) && Math.abs(you.fx - room.out.fx) < 0.06 && you.fy >= room.out.fy - (room.out === room.spawn ? 0.04 : 0.01)) {
        return closeRoom(true);
      }
      const outs = SIDE_OUTS[room.loc?.type];        // the other ways out
      if (outs) {
        if (k.dx < 0 && you.fx < outs.west) return closeRoom(true, "west");
        if (k.dx > 0 && you.fx > outs.east) return closeRoom(true, "east");
        if (k.dy < 0 && you.fy < outs.north) return closeRoom(true, "north");
      }
    } else if (you.path?.length) {                 // walking over to where you do what you started
      let budget = ROOM_SPEED * 0.7 * pathDt;
      const ox = you.fx, oy = you.fy;
      while (budget > 0 && you.path.length) {
        const t = you.path[0], dx = t.fx - you.fx, dy = (t.fy - you.fy) / aspect, d = Math.hypot(dx, dy);
        if (d <= budget) { you.fx = t.fx; you.fy = t.fy; you.path.shift(); budget -= d; }
        else { you.fx += dx / d * budget; you.fy += dy / d * budget * aspect; budget = 0; }
      }
      you.el.classList.add("walking");
      pose(you, you.fx - ox, (you.fy - oy) / aspect, Math.hypot((you.fx - ox) * sw, (you.fy - oy) * sw / aspect) || 0.0001, strideLen);
      roomPlace(you);
      if (!you.path.length) { you.el.classList.remove("walking"); settle(you); }   // there: face the room (or the table)
    } else if (you.station?.ring || facilities.busy(you)) { /* dancing, on the swing */ }
    else if (you.el.classList.contains("walking")) { you.el.classList.remove("walking"); pose(you, 0, 0, 0); }

    // everyone else: game time drives them (paused = still, faster time = brisker, capped)
    const pace = Math.min(4, clockSpeed);
    for (const r of Object.values(room.people)) {
      if (r.player) continue;
      if (r.post || r.el.dataset.behind) behindClip(r);
      const o = people[r.id], g = o?.gait || { speed: 1, stride: 1 };
      let close = false;
      if (o?.follow && !r.leaving) {                // walking with you: stay a step from you
        const side = r.fx > you.fx ? 1 : -1, d = Math.hypot((you.fx - r.fx), (you.fy - r.fy) / aspect);
        if (d > 0.09 / zoom()) r.path = [{ fx: Math.min(.95, Math.max(.05, you.fx + side * 0.06 / zoom())), fy: you.fy }];
        close = true;
      }
      if (!close && !r.path.length && r.mode === "swim" && now > r.next && pace > 0) {   // a few strokes on
        const soak = room.loc.type === "bathhouse";      // a bath: they stay where they sit, now and then another corner
        if (!soak || !inWater(r.fx, r.fy) || r.next && Math.random() < .3) r.path = roomPath(r, waterSpot(r.id));
        r.next = now + (soak ? 20000 : 2500 + Math.random() * 4000) / pace;
      }
      if (!close && !r.path.length && (r.mode === "wander" || r.mode === "home") && now > r.next && pace > 0) {
        // in a shop, the library, the museum: most stops are at the shelves, looking at them
        r.browse = r.mode === "wander" && (BROWSE.has(rk(room.loc.id)) || BROWSE.has(room.loc.type)) && Math.random() < 0.65;
        r.el.classList.remove("turned");
        r.path = roomPath(r, r.browse ? shelfFloor(r) : randomFloor());
        r.next = now + ((r.mode === "home" ? 6000 : r.browse ? 7000 : 3000) + Math.random() * 4000) / pace;
      }
      if ((r.station?.ring || facilities.busy(r)) && !r.path.length && !close && !r.leaving) continue;
      // called away from what they were at (to talk to you): back to it a little later
      if (r.station && !r.path.length && !close && !r.leaving && pace > 0) {
        const s = r.station, end = s.from ? facilities.place(s) : s.off ? s : nearestFloor(s);
        if (Math.hypot(end.fx - r.fx, end.fy - r.fy) < 0.03 / zoom()) r.backAt = 0;
        else if (!r.backAt || r.said?.isConnected) r.backAt = now + 5000;
        else if (now > r.backAt) { r.backAt = 0; r.path = s.from ? facPath(r, s) : stationPath(r, s); }
      }
      if (!r.path.length || (pace === 0 && !close && !r.toTable)) {
        if (r.el.classList.contains("walking")) {
          r.el.classList.remove("walking");
          faceRoom(r);                // everyone faces you (what they hold is in front), a seat its own way, a chat each other
          const b = r.buddy && room.people[r.buddy];   // and whoever they came up to turns to them
          if (b && !b.player && !b.path.length) faceRoom(b);
        }
        continue;
      }
      let budget = close ? ROOM_SPEED * 0.9 * pathDt : r.toTable ? ROOM_SPEED * 0.75 * pathDt : ROOM_SPEED * 0.5 * pace * g.speed * pathDt;
      const ox = r.fx, oy = r.fy;
      while (budget > 0 && r.path.length) {
        const t = r.path[0], dx = t.fx - r.fx, dy = (t.fy - r.fy) / aspect, d = Math.hypot(dx, dy);
        if (d <= budget) { r.fx = t.fx; r.fy = t.fy; r.path.shift(); budget -= d; }
        else { r.fx += dx / d * budget; r.fy += dy / d * budget * aspect; budget = 0; }
      }
      if (r.leaving && !r.path.length) { r.el.remove(); r.said?.remove(); delete room.people[r.id]; continue; }
      r.el.classList.add("walking");
      pose(r, r.fx - ox, (r.fy - oy) / aspect, Math.hypot((r.fx - ox) * sw, (r.fy - oy) * sw / aspect), strideLen * g.stride);
      roomPlace(r);
    }
  }

  // ================================================================ gestures
  // What people do with their body: waves, nods, hugs... The AI picks one for whoever answers you
  // (and for you, when you say you hug someone); people also do them to each other now and then.
  // The cut-out puppet does the motion (CSS: .npc[data-gest="wave"] ...); a little sign pops up.
  const PAIR = new Set(["hug", "handshake", "high_five"]);
  const GEST_FX = { wave: "👋", wave_small: "👋", laugh: "😆", cheer: "🎉", clap: "👏", think: "💭", surprised: "❗",
    shy: "😳", cry: "💧", sigh: "💨", yawn: "🥱", scratch_head: "❓", thumbs_up: "👍", hand_on_heart: "❤️",
    dance: "🎵", stomp: "💢", facepalm: "🤦", hug: "❤️", handshake: "🤝", high_five: "✋", shrug: "🤷",
    cross_arms: "😤", hands_on_hips: "😤", bow: "🙇", nod: "✔️", shake_head: "✖️", point: "👉" };
  const GEST_MS = { nod: 1800, shake_head: 1800, bow: 2400, handshake: 2600, high_five: 1800, hug: 3200 };
  // the elements that show someone: on the street and, when you are in their room, in the room
  const bodiesOf = (id) => [people[id]?.el, room.people[id]?.el].filter(Boolean);
  function whereIs(id) {
    const r = room.people[id];
    if (room.loc && r) return { x: r.fx * (stage.clientWidth || 1), room: true };
    const o = people[id];
    return o && o.x !== null ? { x: o.x, room: false } : null;
  }
  // At a funeral nobody laughs, waves, dances or claps hands: a nod, a sigh, a tear.
  const atFuneral = (id) => !!festival?.on && festival.id === "funeral" && people[id]?.location_id === festival.venue;
  const MOURN_GEST = ["nod", "sigh", "hand_on_heart", "cry", "bow", "hug"];
  const wordsToCome = () => !!festival?.on && festival.id === "funeral" && room.loc?.id === festival.venue && funeralRun[festival.dead] !== "done";
  // everybody there who faces you shows a sad face (their puppet has one; the walk frames all smile)
  setInterval(() => {
    for (const o of [...Object.values(people), ...Object.values(room.people)]) {
      const id = o.id || "__player";
      o.el?.classList.toggle("grieving", id !== "__player" && atFuneral(id) && ((o.dir || "down") === "down" || !!o.el.dataset.gest));
    }
  }, 300);
  function gesture(id, name, partnerId) {
    if (!name || !bodiesOf(id).length) return;
    if (id !== "__player" && atFuneral(id) && !MOURN_GEST.includes(name)) name = ["nod", "sigh", "hand_on_heart"][hash(id + name) % 3];
    const p = people[id];
    if (p?.anim === "sleep" || room.people[id]?.el.dataset.mode === "sleep") return;
    const me_ = whereIs(id), other = partnerId && whereIs(partnerId);
    const toward = other && me_ ? (other.x >= me_.x ? 1 : -1) : 0;
    const seated = (i) => room.people[i]?.el.dataset.seat === "1";
    if (PAIR.has(name) && other && !seated(id) && !seated(partnerId)) comeClose(id, partnerId);
    if (p && !p.isPlayer) holdUp([id], (GEST_MS[name] || 3000) + 800);   // they stop for it
    for (const el of bodiesOf(id)) {
      // sitting with their back or side to you, the front-facing puppet can't show it: just the sign
      if (el.dataset.seat === "1" && el.dataset.face !== "viewer") {
        const fx = el.querySelector(".gest-fx");
        if (fx) { fx.textContent = GEST_FX[name] || ""; fx.classList.remove("pop"); void fx.offsetWidth; fx.classList.add("pop"); }
        continue;
      }
      el.dataset.gest = name;
      // the motions use the arm on the left of the picture: mirror the puppet to reach to the right
      el.dataset.side = toward > 0 ? "r" : "l";
      el.style.setProperty("--toward", toward);
      const fx = el.querySelector(".gest-fx");
      if (fx) { fx.textContent = GEST_FX[name] || ""; fx.classList.remove("pop"); void fx.offsetWidth; fx.classList.add("pop"); }
      clearTimeout(el._gestTimer);
      el._gestTimer = setTimeout(() => { delete el.dataset.gest; }, GEST_MS[name] || 3000);
    }
  }
  // a hug or a handshake needs you side by side: the other one steps up to you
  function comeClose(id, partnerId) {
    const mover = id === "__player" ? partnerId : id, still = mover === id ? partnerId : id;
    if (mover === "__player") return;
    let a = room.people[mover], b = room.people[still];
    if (room.loc && a && b) {
      // whoever is at work (a stall, a counter) stays there: the other one comes over
      if (a.mode === "work" && b.mode !== "work" && !b.player) [a, b] = [b, a];
      // both ask (two NPCs greet each other): one walks, once; side by side already, nobody does
      // whoever sits stays sat (at dinner, in a film): the one on their feet comes over, or they talk from their seats
      const sat = (p) => p.el.dataset.seat === "1" || p.pillow != null || facilities.busy(p);
      if (sat(a) && !b.player) [a, b] = [b, a];
      if (sat(a) || a.path.length || b.path.length) return;
      if (a.stage != null) return;                 // minding the counter: they talk over it, nobody leaves their post
      if (Math.abs(a.fx - b.fx) < 0.08 / zoom() && Math.abs(a.fy - b.fy) < 0.04 / zoom()) return;
      const side = a.fx >= b.fx ? 1 : -1;
      const to = { fx: Math.min(.95, Math.max(.05, b.fx + side * 0.055 / zoom())), fy: b.fy };
      a.path = room.grid ? roomPath(a, nearestFloor(to)) : [to];   // round the furniture, onto floor
      return;
    }
    const o = people[mover], t = people[still];
    if (!o || !t || o.x === null || t.x === null || o.inside) return;
    const side = o.x >= t.x ? 1 : -1;
    o.chatUntil = 0;
    o.path = [{ x: t.x + side * 24, y: t.y }];
  }
  function playReplyGestures(d) {
    const npc = d.reply?.speaker_id || d.action?.target_id;
    if (d.player_gesture) gesture("__player", d.player_gesture, npc);
    if (d.gesture && d.reply) {
      const go = () => gesture(d.reply.speaker_id, d.gesture, "__player");
      PAIR.has(d.player_gesture) ? setTimeout(go, 150) : go();
    }
    if (d.reply) {                                   // and a sound in their own voice
      const t = d.action?.type, said = d.reply.text || "";
      const no = (["follow", "come_here"].includes(t) && !d.company) ||
        (PAIR.has(d.player_gesture) && d.gesture !== d.player_gesture);
      const md = (d.changes?.npcs || []).find((c) => c.id === d.reply.speaker_id)?.mood_delta || 0;
      voiceFor(d.reply.speaker_id, no ? "refuse" : emotionFor(d.reply.speaker_id, d.gesture, md, said));
    }
  }

  // ================================================================ voices
  // Everyone has a fixed voice (app/voices.py: woman/man, young/adult/old), with a short sound
  // for each mood: a laugh, a hello, "aww...", "hmph!", "huh?"... (scripts/make_voices.py).
  // What they do and how they feel picks the sound; their temperament picks how they laugh.
  let voiceBank = {};
  fetch("/static/assets/voices/voices.json").then((r) => r.ok ? r.json() : {}).then((v) => { voiceBank = v; }).catch(() => {});
  const LAUGH = { cheerful: "laugh", dramatic: "laugh", grumpy: "chuckle", calm: "chuckle", lazy: "chuckle", shy: "giggle" };
  function emotionFor(id, g, moodDelta = 0, said = "", greeting = false) {
    const t = people[id]?.temper;
    if (atFuneral(id)) return g === "cry" ? "cry" : g === "nod" ? "sad" : "sigh";
    if (["laugh", "cheer", "high_five", "dance", "clap"].includes(g)) return LAUGH[t] || "laugh";
    if (greeting || ["wave", "wave_small", "bow"].includes(g))
      return t === "shy" ? "shy" : t === "cheerful" && Math.random() < .5 ? "laugh" : t === "grumpy" ? "chuckle" : "hello";
    const byGesture = { hug: "happy", hand_on_heart: "happy", thumbs_up: "happy", cry: "cry", sigh: "sigh",
      yawn: "yawn", cross_arms: "angry", stomp: "angry", hands_on_hips: "angry", surprised: "surprised",
      facepalm: "sigh", think: "think", shrug: "think", scratch_head: "question", nod: "agree", handshake: "agree",
      shake_head: "refuse", shy: "shy", point: "agree" };
    if (byGesture[g]) return t === "shy" && byGesture[g] === "happy" ? "giggle" : byGesture[g];
    if (moodDelta < 0) return t === "grumpy" ? "angry" : "sad";
    if (/\?\s*$/.test(said)) return "question";
    if (moodDelta > 0) return LAUGH[t] === "laugh" ? "happy" : LAUGH[t];
    return "hello";
  }
  let lastVoiceAt = 0;
  function voiceFor(id, emotion, volume = 0.8) {
    const v = people[id]?.voice;
    if (!v || !emotion || !(voiceBank[v] || []).includes(emotion)) return;
    const a = new Audio(`/static/assets/voices/${v}/${emotion}.wav`);
    a.volume = volume;
    a.playbackRate = { lazy: 0.92, cheerful: 1.06, dramatic: 1.04, shy: 1.0, grumpy: 0.97, calm: 0.97 }[people[id]?.temper] || 1;
    if (people[id]?.child) { a.preservesPitch = false; a.playbackRate *= 1.22; }      // a small, high voice
    a.play().catch(() => {});                        // the browser waits for a first click: fine
    lastVoiceAt = performance.now();
  }
  // who should be here by the clock but has not come in yet (still on the road, not through the door):
  // nobody hears them before they are here
  const stillComing = (near) => Object.values(people).filter((o) => !o.isPlayer && o.location_id === people.__player?.location_id &&
    !near.includes(o.id) && (room.loc ? !room.people[o.id] : o.path.length > 0)).map((o) => o.id);
  // somebody you are with may say hello first (POST /api/greet: they like you or remember you)
  async function lookForGreeting() {
    if (wordsToCome()) return;                       // someone is speaking at the graveside: silence
    if (!me || !mapData || document.hidden || me.busy || me.game_over || !people.__player || sendBtn.disabled) return;
    const mine = people.__player, near = nearbyNpcs();
    const together = Object.values(people).some((o) => !o.isPlayer && !o.path.length &&
      o.location_id === mine.location_id && !mine.path.length && !mine.away);
    if (!near.length && !together) return;
    const r = await api("POST", "/api/greet", { nearby: near, coming: stillComing(near) }).catch(() => null);
    const gr = r?.ok && r.data.greeting;
    if (!gr) return;
    appendLogs([gr.log]);
    // you may have walked on while they were thinking of something to say
    if (room.loc ? !room.people[gr.speaker_id] : !nearbyNpcs().includes(gr.speaker_id)) return;
    holdUp([gr.speaker_id], 6000);
    say(gr.speaker_id, gr.text);
    gesture(gr.speaker_id, gr.gesture, "__player");
    voiceFor(gr.speaker_id, emotionFor(gr.speaker_id, gr.gesture, 0, gr.text, true));
    if (gr.belongings) showBelongings(gr.belongings);
    gotThings(gr.got);
    if (gr.invite) showInvite(gr.invite);
  }
  setInterval(lookForGreeting, 5000);

  // ---- a friend asks you along (app/stories.py): a small card with two buttons. Yes: they lead the
  // way, and what you came for begins once you are both there.
  let invite = null, inviteBusy = false;
  function showInvite(i) {
    invite = i || null;
    const card = $("invite-card"), ask = invite && !invite.going;
    card.hidden = !ask;
    if (!ask || card.dataset.key === invite.npc_id + invite.what) return;
    card.dataset.key = invite.npc_id + invite.what;
    $("invite-text").innerHTML = `${invite.icon} <b>${esc(invite.name)}</b> asks you along: ${esc(invite.what)} at <b>${esc(invite.place)}</b>`;
  }
  async function answerInvite(answer) {
    if (inviteBusy || !invite) return;
    inviteBusy = true;
    try {
      const r = await api("POST", "/api/invite", { answer });
      if (!r.ok) { if (r.status !== 400) { showInvite(null); toast(r.data?.error?.message || "Another time, then", "warning"); } return; }
      const d = r.data;
      showInvite(d.invite);
      if (answer === "no") return;
      appendLogs(d.log);
      const o = people[d.company.npc_id];
      if (answer === "yes" && o) {                    // as with "take me to...": they go ahead, you after them
        o.lead = true; o.follow = false; o.location_id = d.changes.player.location_id; o.chatUntil = 0;
        if (people.__player) { people.__player.guide = o.id; people.__player.ledTo = o.location_id; o.path = []; }
      }
      applyPlayerChange(d.changes.player, true);
      drawRoomButtons();
      renderMe();
      refreshPeople();
    } finally { inviteBusy = false; }
  }
  $("invite-yes").onclick = () => answerInvite("yes");
  $("invite-no").onclick = () => answerInvite("no");
  setInterval(() => {                                // you are there (and so are they): it begins
    const to = people.__player, spot = to?.ledTo && locById[to.ledTo];
    if (spot && !to.path.length) {                   // somewhere in the open air: its close-up opens, as a door would
      to.ledTo = null;
      if (to.location_id === spot.id && spot.indoor === false && spot.interior_url && !room.loc) { openRoom(spot); refreshPeople(); }
    }
    const you = people.__player, o = invite?.going && people[invite.npc_id], loc = invite?.going && locById[invite.location_id];
    if (!you || !o || !loc || me.busy || you.location_id !== loc.id || you.path.length) return;
    if (loc.interior_url ? room.loc?.id === loc.id && room.people[o.id] : !o.path.length) answerInvite("start");
  }, 1200);
  // now and then two people standing together greet each other, laugh, shrug... in their own way
  setInterval(() => {
    if (!clockSpeed || document.hidden) return;
    const now = performance.now(), idle = (o) => !o.isPlayer && !atFuneral(o.id) && !o.path.length && !(o.chatUntil > now) &&
      o.anim !== "sleep" && !o.el.dataset.gest;
    const pairs = [];
    if (room.loc) {
      const list = Object.values(room.people).filter((r) => !r.player && !r.path.length && !r.leaving &&
        ["wander", "home", "chat", "rest", "shop", "work"].includes(r.el.dataset.mode) && people[r.id] && idle(people[r.id]));
      for (const a of list) for (const b of list) if (a.id < b.id && Math.abs(a.fx - b.fx) < 0.18 && Math.abs(a.fy - b.fy) < 0.1) pairs.push([a.id, b.id]);
    } else {
      const list = Object.values(people).filter((o) => idle(o) && !o.inside && o.x !== null);
      for (const a of list) for (const b of list) if (a.id < b.id && Math.hypot(a.x - b.x, a.y - b.y) < 60) pairs.push([a.id, b.id]);
    }
    if (!pairs.length || Math.random() < 0.5) return;
    const [a, b] = pairs[Math.floor(Math.random() * pairs.length)];
    const pick = (id) => { const g = people[id].gestures; return g?.length ? g[Math.floor(Math.random() * g.length)] : "nod"; };
    if (Math.random() < 0.15) { gesture(a, "high_five", b); setTimeout(() => gesture(b, "high_five", a), 100); return; }
    const ga = pick(a), gb = pick(b);
    gesture(a, ga, b);
    setTimeout(() => gesture(b, gb, a), 900);
    // close to you (same room, or a few steps away on the street): you hear them, softly
    const you = people.__player, pa = people[a];
    const close = room.loc ? !!room.people[a] : you && pa.x !== null && Math.hypot(pa.x - you.x, pa.y - you.y) < 160;
    if (close && performance.now() - lastVoiceAt > 4000) voiceFor(a, emotionFor(a, ga), 0.35);
  }, 14000);

  // ================================================================ festivals
  // Every few days the town holds a festival (app/festivals.py). While it is on, the venue is
  // decorated, most people go, and what they do there depends on the festival: at Market Day
  // everyone sells what they make (a baker brings bread), at Lantern Night they carry lanterns
  // and make wishes, at the Harvest Fair they eat and cheer, at Music Night they dance.
  var festival = null;
  const FEST_DECO = {
    market: ["🎪", "🧺", "🍎", "🧀", "🎪", "🥖", "🧺"],
    lantern: ["🏮", "🏮", "✨", "🏮", "🏮", "✨", "🏮"],
    harvest: ["🎃", "🌽", "🥧", "🍂", "🎃", "🌾", "🍎"],
    music: ["🎶", "🎸", "🎺", "🥁", "🎻", "🎶", "🎵"],
    wedding: ["💐", "🤍", "🕊️", "💒", "💐", "🤍", "🎀"],
    funeral: ["🕯️", "💐", "🕊️", "🕯️", "🤍", "💐", "🕯️"],
  };
  const FEST_GEST = {
    market: ["point", "thumbs_up", "nod", "wave", "laugh"],
    lantern: ["hand_on_heart", "think", "wave_small", "surprised"],
    harvest: ["clap", "laugh", "thumbs_up", "cheer"],
    music: ["dance", "dance", "clap", "cheer"],
    wedding: ["clap", "cheer", "hand_on_heart", "wave", "laugh", "clap"],
    funeral: ["bow", "hand_on_heart", "sigh", "cry", "bow"],
  };
  // Market Day: your stall sells what you make
  const STALL = [["pastry", "🧁"], ["baker", "🥖"], ["roaster", "☕"], ["barista", "☕"], ["flower", "💐"], ["florist", "💐"],
    ["farm", "🥕"], ["carpenter", "🪑"], ["blacksmith", "🔨"], ["librar", "📚"], ["teacher", "📚"], ["music", "🎻"],
    ["pianist", "🎹"], ["singer", "🎤"], ["bartender", "🍺"], ["tavern", "🍺"], ["innkeeper", "🍯"], ["shop", "📦"],
    ["store", "📦"], ["doctor", "🩹"], ["nurse", "🩹"], ["curator", "🖼️"], ["mail", "✉️"], ["post", "✉️"]];
  const pickBy = (id, list) => list[[...id].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7) % list.length];
  function festHold(o) {
    const f = festival;
    if (!f || !o) return "";
    if (f.id === "lantern") return "🏮";
    if (f.id === "funeral") return pickBy(o.id, ["💐", "🕯️", "💐", "🌹", ""]);
    if (f.id === "harvest") return pickBy(o.id, ["🍎", "🥧", "🌽", "🍺", "🍏"]);
    if (f.id === "market") {
      const occ = (o.occupation || "").toLowerCase();
      return STALL.find(([k]) => occ.includes(k))?.[1] || pickBy(o.id, ["🧺", "🛍️", "🍎"]);
    }
    return "";                                       // Music Night: hands free to dance
  }
  function showFestival(f) {
    festival = f || null;
    const chip = $("fest-chip");
    if (chip) {
      chip.hidden = !f;
      if (f) {
        const when = f.rained_off ? "waiting for the rain to stop" : f.on ? "on now" : f.in_days === 0 ? `today ${f.start}` : f.in_days === 1 ? "tomorrow" : `in ${f.in_days} days`;
        chip.textContent = `${f.icon} ${f.name} · ${when}`;
        chip.title = `${f.name} at ${locName(f.venue)}, ${f.start}–${f.end}. Everyone's welcome.`;
        chip.classList.toggle("on", !!f.on);
      }
    }
    // the venue on the map, dressed up
    town.querySelectorAll(".location.fest-on").forEach((el) => {
      el.classList.remove("fest-on"); delete el.dataset.fest; el.querySelector(".fest-deco")?.remove();
    });
    const el = f?.on && town.querySelector(`.location[data-id="${CSS.escape(f.venue)}"]`);
    if (el) {
      el.classList.add("fest-on");
      el.dataset.fest = f.id;
      const d = document.createElement("span");
      d.className = "fest-deco";
      d.style.setProperty("--fs", Math.max(18, Math.min(34, (locById[f.venue]?.width || 120) * 0.17)) + "px");
      d.innerHTML = FEST_DECO[f.id].map((c, i) => `<i style="--i:${i}">${c}</i>`).join("");
      el.appendChild(d);
    }
    // and inside, when the festival is in a building you are in
    roomBox.dataset.fest = f?.on && room.loc?.id === f.venue ? f.id : "";
    const strip = $("room-fest");
    // (a big open place has its own flags, and a row that sticks to the window hangs over the people in it)
    if (roomBox.dataset.fest && zoom() < 2) {
      const s = strip || Object.assign(document.createElement("div"), { id: "room-fest", className: "room-fest" });
      s.innerHTML = FEST_DECO[f.id].concat(FEST_DECO[f.id]).map((c, i) => `<i style="--i:${i}">${c}</i>`).join("");
      if (!strip) roomView.appendChild(s);
    } else strip?.remove();
  }
  // people at the festival keep doing festival things
  setInterval(() => {
    if (!festival?.on || !clockSpeed || document.hidden) return;
    const list = Object.values(people).filter((o) => !o.isPlayer && o.anim === "festival" && !o.path.length && !o.el.dataset.gest &&
      !room.people[o.id]?.station && !(festival.id === "funeral" && room.loc?.id === festival.venue));
    const moves = FEST_GEST[festival.id] || ["clap"];
    for (let k = 0; k < Math.min(2, list.length); k++) {
      const o = list.splice(Math.floor(Math.random() * list.length), 1)[0];
      gesture(o.id, moves[Math.floor(Math.random() * moves.length)]);
    }
  }, 7000);

  // ================================================================ music
  // One quiet piece at a time, chosen by where you are and what is going on: folk guitar by day,
  // a nocturne at night, a rag in the tavern (two others at its card table), the Moonlight Sonata at a funeral, a piece
  // of its own for every kind of building and every festival. It fades from
  // one to the next, and rests a while between two pieces. The files and who made them:
  // static/assets/music/music.json (shown under "Music credits").
  const MUSIC = "/static/assets/music/";
  const music = { list: {}, on: localStorage.getItem("musicOn") !== "0", volume: +(localStorage.getItem("musicVolume") || 45),
    scene: "", want: "", since: 0, audio: null, track: "", restUntil: 0, turn: 0, ready: false };
  const PIECES = { day: ["day_town", "day_town_2", "day_town_3"], cards: ["cards", "cards_2"] };   // these take turns
  const ROOM_MUSIC = { tavern: "tavern", cafe: "cafe", tea_house: "cafe", ice_cream: "cafe", bakery: "cafe", chapel: "chapel",
    cemetery: "funeral", house: "home", apartment: "home", hotel: "home", gym: "gym", pool: "pool", bathhouse: "clinic", clinic: "clinic",
    library: "library", bookshop: "library", school: "school", salon: "salon", store: "store", toy_shop: "school", post: "post_office",
    fire_station: "post_office", flower: "flower", greenhouse: "flower", farm: "farm", windmill: "farm", fishing_hut: "fair",
    workshop: "workshop", town_hall: "town_hall", museum: "museum", cinema: "cinema", music_hall: "music_hall",
    park: "park", plaza: "square", fair: "fair" };                     // (every kind of building: tests/test_farewell.py)
  const OPEN_AIR = new Set(["park", "plaza", "fair", "farm"]);         // there you hear the night and the rain instead
  const FEST_MUSIC = { market: "fest_market", lantern: "fest_lantern", music: "fest_music" };
  function musicScene() {
    if (me.game_over) return "funeral";
    if (cards.isOpen()) return "cards";
    const loc = room.loc, f = festival?.on && festival.venue === (loc?.id || people.__player?.location_id) ? festival : null;
    if (f) return f.id === "funeral" ? "funeral" : f.id === "wedding" ? "wedding" : FEST_MUSIC[f.id] || "festival";
    if (loc && ROOM_MUSIC[loc.type] && !OPEN_AIR.has(loc.type)) return ROOM_MUSIC[loc.type];
    if (weather.kind === "rain" || weather.kind === "storm") return "rain";
    return clockMin < 330 || clockMin > 1170 ? "night" : (loc && ROOM_MUSIC[loc.type]) || "day";
  }
  // turn a piece up or down over some seconds (then stop it)
  function fadeMusic(a, to, secs, stop = false) {
    clearInterval(a._fade);
    const from = a.volume, t0 = performance.now();
    a._fade = setInterval(() => {
      const k = Math.min(1, (performance.now() - t0) / 1000 / secs);
      a.volume = Math.max(0, Math.min(1, from + (to - from) * k));
      if (k === 1) { clearInterval(a._fade); if (stop) a.pause(); }
    }, 60);
  }
  const loudness = () => (music.volume / 100) ** 1.6;                // even steps to the ear
  function playMusic(scene) {
    const some = PIECES[scene], track = some ? some[music.turn++ % some.length] : scene;
    if (!music.list[track]) return;
    const a = new Audio(`${MUSIC}${track}.mp3`);
    a.volume = 0;
    a.onended = () => { if (music.audio === a) { music.audio = null; music.restUntil = performance.now() + (scene === "cards" ? 2500 : 9000 + Math.random() * 12000); showMusic(); } };
    a.onerror = () => { if (music.audio === a) { music.audio = null; music.restUntil = performance.now() + 60000; } };
    music.audio = a; music.track = track; music.scene = scene;
    a.play().then(() => { fadeMusic(a, loudness(), 2.5); showMusic(); })
      .catch(() => { if (music.audio === a) { music.audio = null; music.ready = false; } });   // the browser wants a click first
  }
  function stopMusic(secs = 1.6) {
    if (music.audio) fadeMusic(music.audio, 0, secs, true);
    music.audio = null; music.scene = "";
  }
  function showMusic() {
    const m = music.list[music.track];
    $("music-now").textContent = !music.on ? "Off" : music.audio && m ? `♪ ${m.title} · ${m.composer}` : "…";
    $("music-btn").classList.toggle("off", !music.on);
  }
  setInterval(() => {
    if (!music.on || !music.ready || document.hidden) return;
    const want = musicScene(), now = performance.now();
    if (want !== music.want) { music.want = want; music.since = now; }
    if (now - music.since < 1200) return;                            // just passing through a door
    if (music.scene && music.scene !== want) { stopMusic(); music.restUntil = now + 900; showMusic(); return; }
    if (!music.audio && now > music.restUntil) playMusic(want);
  }, 400);
  for (const ev of ["pointerdown", "keydown"]) addEventListener(ev, () => { music.ready = true; }, { capture: true });
  document.addEventListener("visibilitychange", () => {
    if (!music.audio) return;
    if (document.hidden) music.audio.pause(); else if (music.on) music.audio.play().catch(() => {});
  });
  $("music-btn").addEventListener("click", () => {
    const p = $("music-panel"); p.hidden = !p.hidden;
    $("music-btn").setAttribute("aria-expanded", String(!p.hidden));
  });
  $("music-on").checked = music.on;
  $("music-volume").value = music.volume;
  $("music-on").addEventListener("change", (e) => {
    music.on = e.target.checked; localStorage.setItem("musicOn", music.on ? "1" : "0");
    if (!music.on) stopMusic(0.5);
    music.restUntil = 0; showMusic();
  });
  $("music-volume").addEventListener("input", (e) => {
    music.volume = +e.target.value; localStorage.setItem("musicVolume", music.volume);
    if (music.audio) { clearInterval(music.audio._fade); music.audio.volume = loudness(); }
  });
  fetch(MUSIC + "music.json").then((r) => (r.ok ? r.json() : {})).then((d) => {
    music.list = d || {};
    $("credits-list").innerHTML = Object.values(music.list).map((m) => `<li class="mb-1"><a href="${esc(m.page_url)}" target="_blank" rel="noopener">${esc(m.title)}</a>
      by ${esc(m.composer)}${m.performer && m.performer !== m.composer ? `, played by ${esc(m.performer)}` : ""} ·
      ${m.licence_url ? `<a href="${esc(m.licence_url)}" target="_blank" rel="noopener">${esc(m.licence)}</a>` : esc(m.licence)}</li>`).join("");
    showMusic();
  }).catch(() => {});

  // ---- a funeral (app/festivals.py funeral): the town stands together in front of the graves,
  // backs to you, and the people closest to the one who died step forward one by one and say a
  // few words (GET /api/funeral, written once). Where they gather: the scene's "gather" spot.
  // ---- the ceremony, step by step: the bell; candles, lit from one to the next; the words; flowers,
  // laid one after another; a minute's silence; doves and paper lanterns; then they hold each other.
  const GATHER = { cemetery: { fx: 0.5, fy: 0.46 }, default: { fx: 0.5, fy: 0.55 } };
  const gatherAt = () => ROOM_SPOTS[rk(room.loc?.id)]?.gather || GATHER[room.loc?.type] || GATHER.default;
  const graveAt = () => (festival?.dead && stoneOf(festival.dead)) || gatherAt();
  // the places round the grave: half circles, one behind the other, open at the front of it
  function mournPlaces() {
    const g = graveAt(), key = `${room.loc.id}|${g.fx}|${g.fy}`;
    if (room.mourn?.key === key) return room.mourn.list;
    const list = [], z = zoom();
    const from = room.grid ? openCells() : null, reach = (x, y) => !from || from.has(Math.floor(y * room.grid.h) * room.grid.w + Math.floor(x * room.grid.w));
    for (let row = 0; row < 9 && list.length < 60; row++) {
      const rx = (0.16 + row * 0.085) / z, ry = (0.25 + row * 0.075) / z, n = 5 + row * 3;
      for (let i = 0; i < n; i++) {
        const a = Math.PI * (0.04 + 0.92 * i / (n - 1)), fx = g.fx + rx * Math.cos(a), fy = g.fy + ry * Math.sin(a);
        if (!floorAt(fx, fy) || !reach(fx, fy)) continue;
        if (list.some((q) => Math.abs(q.fx - fx) < 0.085 / z && Math.abs(q.fy - fy) < 0.062 / z)) continue;
        list.push({ fx, fy, side: fx - g.fx < -0.045 ? "right" : fx - g.fx > 0.045 ? "left" : "up", row });
      }
    }
    room.mourn = { key, list };
    return list;
  }
  function mournSpot(id) {
    const r = room.people[id], list = mournPlaces();
    const used = Object.values(room.people).filter((p) => p !== r).map((p) => p.place);
    if (r?.place && list.includes(r.place)) return r.place;
    const free = list.filter((q) => !used.includes(q));
    const q = free[0] || clearFloor(gatherAt(), id);
    if (r) r.place = q;
    return q;
  }
  const pause = (ms) => new Promise((ok) => setTimeout(ok, ms / Math.min(3, Math.max(0.5, clockSpeed || 1))));
  const funeralRun = {};                             // dead id -> how far the ceremony is (once per visit)
  const laid = {};                                   // dead id -> flowers and candles at the grave: [thing, x, y]
  let bellCtx = null;
  function bell(times = 1) {                          // a church bell, made here: a few partials dying away
    if (!music.ready || !clockSpeed) return;
    try {
      bellCtx ||= new AudioContext();
      for (let t = 0; t < times; t++) for (const [f, v, d] of [[196, .5, 5], [392, .3, 3.6], [466, .22, 2.8], [588, .16, 2.2], [784, .12, 1.6], [1046, .06, 1]]) {
        const o = bellCtx.createOscillator(), g = bellCtx.createGain(), at = bellCtx.currentTime + 0.05 + t * 2.4;
        o.frequency.value = f; o.connect(g); g.connect(bellCtx.destination);
        g.gain.setValueAtTime(0, at); g.gain.linearRampToValueAtTime(v * 0.16, at + 0.012); g.gain.exponentialRampToValueAtTime(0.0001, at + d);
        o.start(at); o.stop(at + d + 0.1);
      }
    } catch { /* no sound: fine */ }
  }
  function rite(text) {                              // what is happening, over the scene
    let el = $("room-rite");
    if (!text) return el?.remove();
    if (!el) { el = Object.assign(document.createElement("div"), { id: "room-rite", className: "room-rite" }); roomView.appendChild(el); }
    if (el.textContent !== text) { el.textContent = text; el.style.animation = "none"; void el.offsetWidth; el.style.animation = ""; }
  }
  function drawLaid() {
    stage.querySelectorAll(".laid").forEach((e) => e.remove());
    const dead = festival?.on && festival.id === "funeral" && room.loc?.id === festival.venue ? festival.dead : null;
    if (!dead) return;
    const g = graveAt();
    for (const [thing, x, y] of laid[dead] || []) {
      const e = Object.assign(document.createElement("span"), { className: "laid" + (thing === "🕯️" ? " lit" : ""), textContent: thing });
      Object.assign(e.style, { left: (g.fx + x) * 100 + "%", top: (g.fy + y) * 100 + "%", zIndex: 8 + Math.round((g.fy + y) * 1000) });
      stage.appendChild(e);
    }
  }
  function lay(thing) {
    const n = (laid[festival.dead] ||= []).length, z = zoom();
    // a heap that grows: rows in front of the stone
    laid[festival.dead].push([thing, ((n % 7) - 3) * 0.018 / z * 1.4 + (Math.floor(n / 7) % 2) * 0.012 / z, (0.09 + Math.floor(n / 7) % 4 * 0.022) / z]);
    if (laid[festival.dead].length > 56) laid[festival.dead].shift();
    drawLaid();
  }
  // beside the grave, on whichever side they come from
  const bySide = (from) => { const g = graveAt(), d = from.fx < g.fx ? -1 : 1; return { ...nearestFloor({ fx: g.fx + d * 0.085 / zoom(), fy: g.fy + 0.17 / zoom() }), mirror: d < 0 }; };
  async function walkTo(p, spot, most = 9000) {
    p.path = roomPath(p, spot);
    for (let t = 0; t < most && p.path?.length && room.people[p.id] === p; t += 200) await new Promise((ok) => setTimeout(ok, 200));
    return room.people[p.id] === p;
  }
  // up to the grave, down on one knee, the flower on the heap
  async function layFlower(p, thing) {
    const spot = bySide(p);
    p.speaking = false; p.rite = true;
    if (!await walkTo(p, spot)) return;
    p.el.classList.remove("turned", "walking");
    p.el.dataset.mirror = spot.mirror ? "1" : "";
    p.el.dataset.act = "kneel"; puppetHold(p.el, { kind: "lefty", thing });
    await pause(1500);
    if (room.people[p.id] !== p || !festival?.on) return;
    lay(thing); puppetHold(p.el, null);
    await pause(1100);
    p.el.dataset.act = ""; p.el.dataset.mirror = ""; p.rite = false;
    if (p.player || room.people[p.id] !== p) return;
    p.path = roomPath(p, mournSpot(p.id));
  }
  function release(things, n) {                      // doves and lanterns go up from the crowd
    const g = graveAt();
    for (let i = 0; i < n; i++) setTimeout(() => {
      if (!room.loc) return;
      const e = Object.assign(document.createElement("span"), { className: "goes-up " + (i % 3 ? "lamp" : "dove"), textContent: things[i % things.length] });
      Object.assign(e.style, { left: (g.fx + (Math.random() - .5) * .42 / zoom()) * 100 + "%", top: (g.fy + (0.1 + Math.random() * .2) / zoom()) * 100 + "%" });
      e.style.setProperty("--drift", (Math.random() - .5) * 160 + "px");
      stage.appendChild(e);
      setTimeout(() => e.remove(), 9500);
    }, i * 260);
  }
  setInterval(async () => {
    const f = festival;
    const here = () => festival?.on && festival.id === "funeral" && festival.dead === f.dead && room.loc?.id === f.venue;
    if (!f?.on || f.id !== "funeral" || !here() || !clockSpeed) { if (!festival?.on || festival.id !== "funeral" || room.loc?.id !== festival.venue) { rite(""); stage.classList.remove("vigil"); } return; }
    if (funeralRun[f.dead]) return;
    funeralRun[f.dead] = "busy";
    const crowd = () => Object.values(room.people).filter((p) => !p.player && !p.leaving && p.mode === "mourn");
    const near = (list) => list.sort((a, b) => (a.place?.row ?? 9) - (b.place?.row ?? 9) || Math.abs(a.fx - graveAt().fx) - Math.abs(b.fx - graveAt().fx));
    const r = await api("GET", "/api/funeral").catch(() => null);
    const words = r?.ok ? r.data.words : [], name = f.dead_name || "them";
    if (!words.length) { funeralRun[f.dead] = undefined; return; }
    try {
      drawLaid();
      rite(`🔔 The town gathers for ${name}`); bell(3);
      for (let i = 0; i < 10 && here() && crowd().some((p) => p.path.length); i++) await pause(900);
      if (!here()) return;
      rite("🕯️ One flame, passed from hand to hand");
      stage.classList.add("vigil");
      for (const p of near(crowd())) { if (!here()) return; p.lit = true; p.el.classList.add("lit"); await pause(230); }
      await pause(1500);
      rite(`🤍 Those who knew ${name} best say a few words`);
      for (const w of words) {
        if (!here()) return;
        let p = room.people[w.speaker];
        for (let i = 0; i < 6 && !p; i++) { await pause(1000); p = room.people[w.speaker]; }
        if (!p) continue;                              // not here (ill in bed): the next one
        p.speaking = true;                             // beside the grave, facing everyone
        const spot = bySide(p);
        if (!await walkTo(p, spot, 5000)) continue;
        faceRoom(p);
        gesture(w.speaker, "bow");
        await pause(1300);
        say(w.speaker, w.text);
        gesture(w.speaker, w.gesture);
        voiceFor(w.speaker, w.gesture === "cry" ? "cry" : "sigh", 0.5);
        addLocalLog("action", `${people[w.speaker]?.name || w.speaker}: "${w.text}"`);
        // the others: a bowed head, a hand on the heart, a tear
        setTimeout(() => near(crowd()).filter((q) => q !== p).slice(0, 12).forEach((q) => Math.random() < 0.35 && gesture(q.id, ["hand_on_heart", "cry", "bow"][Math.floor(Math.random() * 3)])), 1800);
        await new Promise((ok) => setTimeout(ok, Math.max(6500, readTime(w.text))));
        p.speaking = false;
        if (room.people[w.speaker]) p.path = roomPath(p, mournSpot(w.speaker));
        await pause(700);
      }
      if (!here()) return;
      rite(`💐 A flower for ${name}`);
      const line = near(crowd());
      for (let i = 0; i < line.length; i += 2) {       // two at a time, one on each side
        if (!here()) return;
        const go = line.slice(i, i + 2).map((p, k) => layFlower(p, ["🌹", "💐", "🌼", "🌷", "🌻"][(i + k) % 5]));
        await (i < 6 ? Promise.all(go) : pause(900));
      }
      await pause(4000);
      if (!here()) return;
      rite("🙏 A minute of silence");
      stage.classList.add("silence"); bell(1);
      if (music.audio) fadeMusic(music.audio, loudness() * 0.25, 1.5);
      await pause(8000);
      stage.classList.remove("silence");
      if (music.audio) fadeMusic(music.audio, loudness(), 3);
      if (!here()) return;
      rite(`🕊️ Goodbye, ${name}`); bell(1);
      release(["🕊️", "🏮", "🏮"], 27);
      for (const p of crowd()) if (Math.random() < 0.4) gesture(p.id, "hand_on_heart");
      await pause(9000);
      funeralRun[f.dead] = "done";
      if (here()) rite(`🤍 ${name} is not forgotten`);
      refreshGraves();                                // the words stay with the grave
    } finally {
      if (funeralRun[f.dead] === "busy") funeralRun[f.dead] = undefined;       // you left before the end: again when you come back
      stage.classList.remove("silence");
      for (const p of Object.values(room.people)) { p.speaking = false; p.rite = false; }
      setTimeout(() => { if (funeralRun[f.dead] === "done") rite(""); }, 7000);
    }
  }, 1500);
  // afterwards: they stay a while, hold each other, somebody goes up once more
  setInterval(() => {
    if (!festival?.on || festival.id !== "funeral" || funeralRun[festival.dead] !== "done" || room.loc?.id !== festival.venue || !clockSpeed || document.hidden) return;
    const all = Object.values(room.people).filter((p) => !p.player && p.mode === "mourn" && !p.path.length && !p.rite && !p.el.dataset.gest);
    if (!all.length) return;
    const a = all[Math.floor(Math.random() * all.length)];
    const b = all.filter((p) => p !== a).sort((p, q) => Math.hypot(p.fx - a.fx, p.fy - a.fy) - Math.hypot(q.fx - a.fx, q.fy - a.fy))[0];
    if (b && Math.random() < 0.7) { gesture(a.id, "hug", b.id); setTimeout(() => { for (const p of [a, b]) if (p.place && room.people[p.id] === p) p.path = roomPath(p, p.place); }, 6000); }
    else layFlower(a, "🌼");
  }, 9000);
  // what you can do yourself, on buttons over the scene: at a funeral, and at a festival (join in)
  async function youRite(what) {
    const you = room.people.__player;
    if (!you || you.rite || me.busy) return;
    if (what === "join") {
      const all = festPlan() || [], used = Object.values(room.people).map((p) => p.station);
      const free = all.filter((s) => !used.includes(s) && !s.seller).sort((a, b) => Math.hypot(a.fx - you.fx, a.fy - you.fy) - Math.hypot(b.fx - you.fx, b.fy - you.fy));
      const s = free.find((q) => q.kind !== you.lastKind && !["snack", "clap"].includes(q.kind)) || free[0];
      if (!s) return toast("Every place is taken just now.");
      you.station = s; you.lastKind = s.kind; you.joined = true;
      sitOn(you.el, null); setStation(you, s, null);
      you.path = stationPath(you, s);
      return;
    }
    if (what === "bow") return gesture("__player", "bow");
    await layFlower(you, what === "candle" ? "🕯️" : "🌹");
  }
  function setStation(r, s, o) {                      // the motion, what is in their hands, which way they look
    r.el.dataset.mirror = s.mirror ? "1" : "";
    r.el.classList.remove("ringing");
    r.el.toggleAttribute("data-side-on", !!(s.side || ["tug", "haggle", "toss", "roast", "wish"].includes(s.kind) && !s.front));
    r.el.style.setProperty("--lag", s.rope ? "0s" : `-${(hash(r.id) % 40) / 10}s`);
    setAct(r.el, "work", s.kind, festHeld(s, o));
    r.el.dataset.mode = "work"; r.el.dataset.work = s.kind;
  }
  function leaveStation(r) {
    r.station = null; r.joined = false;
    r.el.classList.remove("ringing"); r.el.dataset.mirror = ""; r.el.toggleAttribute("data-side-on", false);
    r.el.dataset.act = ""; r.el.dataset.mode = ""; r.el.dataset.work = "";
    puppetHold(r.el, null);
  }

  // ---- the gravestones in the cemetery's picture: whoever has died here has their name on one.
  // The eight that face you first, from the path outwards, then the ones further back.
  const STONES = [[0.4995, 0.386], [0.4595, 0.386], [0.54, 0.386], [0.4189, 0.386], [0.5806, 0.386], [0.3789, 0.386], [0.6211, 0.386],
    [0.3009, 0.2266], [0.699, 0.2266], [0.2345, 0.2266], [0.7655, 0.2266], [0.2345, 0.31], [0.7655, 0.31], [0.201, 0.247], [0.7984, 0.247]];
  function stoneOf(id) {
    if (room.loc?.type !== "cemetery") return null;
    const i = (mapData.graves || []).findIndex((g) => g.id === id);
    return i >= 0 && STONES[i] ? { fx: STONES[i][0], fy: STONES[i][1] } : null;
  }
  const DIED_OF = { hunger: "hunger", exhaustion: "exhaustion", illness: "an illness", despair: "a broken heart" };
  const graveCard = (g) => `<div class="hc-title">🪦 ${esc(g.name)}${g.id === "__player" ? " (you)" : ""}</div>
    <div class="hc-desc">Died on day ${esc(g.day)} at ${esc(g.time)}${g.cause ? `, of ${esc(DIED_OF[g.cause] || g.cause)}` : ""}. Rest in peace.</div>
    ${(g.words || []).map((w) => `<div class="hc-desc grave-words">“${esc(w.text)}” <b>${esc(w.name)}</b></div>`).join("")}`;
  // Trees, lamps, posts and strings of flags of an open-air place, cut out of its picture (scripts/make_fronts.py):
  // whoever stands further up than a tree's foot is behind its crown, and you walk under the flags
  let FRONTS = {};
  fetch("/static/assets/interiors/front/fronts.json").then((r) => (r.ok ? r.json() : {})).then((d) => { FRONTS = d || {}; drawFronts(); }).catch(() => {});
  function drawFronts() {
    stage.querySelectorAll(".front").forEach((el) => el.remove());
    const f = FRONTS[room.loc?.interior_url?.match(/([a-z_]+)\.jpg/)?.[1]];
    if (!f) return;
    const [W, H] = f.of, [sw, sh] = f.sheet, name = room.loc.interior_url.match(/([a-z_]+)\.jpg/)[1];
    for (const [x, y, w, h, sx, sy, foot, tree] of f.pieces) {
      const el = document.createElement("i");
      el.className = "front";
      Object.assign(el.style, { left: x / W * 100 + "%", top: y / H * 100 + "%", width: w / W * 100 + "%", height: h / H * 100 + "%",
        zIndex: 10 + Math.round(foot / H * 1000) });
      for (const [k, v] of Object.entries({ sheet: `url("/static/assets/interiors/front/${name}.webp")`, size: `${sw / w * 100}% ${sh / h * 100}%`,
        at: `${sx / (sw - w) * 100}% ${sy / (sh - h) * 100}%` })) el.style.setProperty("--" + k, v);
      if (tree) el._tree = [x / W, y / H, (x + w) / W, foot / H];
      stage.appendChild(el);
    }
  }
  // the tree you are behind goes half see-through: you never lose yourself
  function fadeTrees(you) {
    const top = you.fy - personH() * .55, half = personH() * .2;
    for (const el of stage.querySelectorAll(".front")) {
      const t = el._tree;
      if (t) el.classList.toggle("see", you.fx > t[0] - half && you.fx < t[2] + half && you.fy < t[3] && you.fy > t[1] && top < t[3]);
    }
  }
  function drawStones() {
    stage.querySelectorAll(".headstone").forEach((el) => el.remove());
    if (room.loc?.type !== "cemetery") return;
    (mapData.graves || []).slice(0, STONES.length).forEach((g, i) => {
      const el = document.createElement("span");
      el.className = "headstone" + (i > 6 ? " small" : "");
      el.dataset.id = g.id;
      Object.assign(el.style, { left: STONES[i][0] * 100 + "%", top: STONES[i][1] * 100 + "%" });
      el.innerHTML = `<b>${esc(g.name)}</b><i>Day ${esc(g.day)}</i><u>💐</u>`;
      attachHover(el, () => graveCard(g));
      stage.appendChild(el);
    });
  }
  async function refreshGraves() {
    const r = await api("GET", "/api/map").catch(() => null);
    if (!r?.ok) return;
    mapData.graves = r.data.graves;
    drawGraves(); drawStones();
  }

  // ================================================================ townspeople talk to each other
  // Two people with you chat (POST /api/chatter): friends laugh and pass on news, including
  // what you did ("guess what Tester gave me!"), people who don't get along snipe or quarrel, and
  // one may storm off home. Their lines come one after another, with gestures and soft sounds.
  let chatting = false;
  let talkers = [];                                  // the two who are talking to each other right now
  const LINE_MS = 2800;
  // You don't cut into other people's conversation: a pop-up says so, and closes when they are done.
  const noticeModal = () => bootstrap.Modal.getOrCreateInstance($("talking-modal"));
  function dontInterrupt(text = "") {
    const [a, b] = talkers.map((id) => people[id]?.name || id), zh = /[\u4e00-\u9fff]/.test(text);
    $("talking-title").textContent = zh ? "他们正在对话" : "They are talking";
    $("talking-text").textContent = a && b
      ? zh ? `${a} 和 ${b} 正在对话，你不能打扰他们。等他们说完再开口吧。` : `${a} and ${b} are talking to each other. You can't interrupt them: wait until they have finished.`
      : zh ? "居民正在对话，你不能打扰他们。等他们说完再开口吧。" : "They are talking to each other. You can't interrupt them: wait until they have finished.";
    noticeModal().show();
  }
  // who the player's words are for: someone they name, else the person whose card is open, else
  // nobody in particular (then it only disturbs when there is nobody else here)
  function wouldInterrupt(text, target) {
    if (!talkers.length) return false;
    const low = text.toLowerCase();
    const named = Object.values(people).filter((o) => !o.isPlayer && o.name && low.includes(o.name.toLowerCase())).map((o) => o.id);
    if (named.length) return talkers.includes(named[0]);
    if (target) return talkers.includes(target);
    const here = room.loc ? Object.keys(room.people).filter((id) => id !== "__player") : nearbyNpcs();
    return here.length > 0 && here.every((id) => talkers.includes(id));
  }
  async function lookForChatter() {
    if (wordsToCome()) return;
    if (festival?.on && festival.id === "funeral" && Math.random() < 0.6) return;   // few words at a funeral
    if (chatting || !me || !mapData || document.hidden || me.busy || me.game_over || !people.__player || sendBtn.disabled) return;
    const mine = people.__player, near = nearbyNpcs();
    // the people of a place count only while you are in it (its room open), not once you are out
    // of the door: then only those right beside you on the street
    const inside = !!room.loc && room.loc.id === mine.location_id;
    const here = inside ? Object.values(people).filter((o) => !o.isPlayer && o.location_id === mine.location_id &&
      o.anim !== "sleep") : [];
    if (near.length + here.length < 2) return;
    const r = await api("POST", "/api/chatter", { nearby: near, inside, coming: stillComing(near) }).catch(() => null);
    const c = r?.ok && r.data.chat;
    if (!c || !c.lines?.length) return;
    if (sending) return appendLogs(c.log);           // you have just said something: they let you speak
    chatting = true;
    talkers = [c.a, c.b];
    // across the room from each other: one walks over first, then they talk
    const ra = room.people[c.a], rb = room.people[c.b];
    const apart = ra && rb && (Math.abs(ra.fx - rb.fx) > 0.12 / zoom() || Math.abs(ra.fy - rb.fy) > 0.08 / zoom());
    if (apart) comeClose(c.a, c.b);
    const wait = apart ? 1800 : 0;
    const total = c.lines.length * LINE_MS + wait;
    holdUp([c.a, c.b], total + 2000);
    c.lines.forEach((ln, i) => setTimeout(() => {
      const other = ln.speaker === c.a ? c.b : c.a;
      say(ln.speaker, ln.text);
      gesture(ln.speaker, ln.gesture, other);
      // soft: they're talking to each other, not to you
      if (i === 0 || c.kind === "quarrel" || c.kind === "makeup")
        voiceFor(ln.speaker, emotionFor(ln.speaker, ln.gesture, c.kind === "quarrel" ? -1 : 0, ln.text), 0.4);
    }, wait + i * LINE_MS));
    appendLogs(c.log);
    // somebody stormed off: they head home now
    setTimeout(() => {
      chatting = false; talkers = [];
      noticeModal().hide();
      if (c.storm) refreshPeople();
    }, total + 600);
  }
  setInterval(lookForChatter, 8000);

  // ================================================================ creek
  // The creek is painted into the background; ripples are drawn on top and slide downstream.
  function drawWater() {
    town.querySelector(".water-flow")?.remove();
    const NS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("class", "water-flow");
    // the creek flows on through the land north and south of the town: cover the whole world
    coverLand(svg);
    for (const w of mapData.water || []) {
      if (!w.path) continue;
      const pts = w.path.map(([x, y]) => `${x},${y}`).join(" ");
      for (const [cls, width] of [["flow-wide", w.width * 0.55], ["flow-thin", 3], ["flow-glint", 2]]) {
        const line = document.createElementNS(NS, "polyline");
        line.setAttribute("points", pts);
        line.setAttribute("class", cls);
        line.setAttribute("stroke-width", width);
        svg.appendChild(line);
      }
    }
    town.appendChild(svg);
  }

  // ================================================================ god mode: new roads and graves
  // Roads in the seed are painted into the pictures. Roads grown in god mode (r.added), and the
  // door paths of buildings put up beside them, are drawn here, under the buildings.
  function drawAddedRoads() {
    town.querySelector(".added-roads")?.remove();
    const NS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("class", "added-roads");
    coverLand(svg);
    // the paving of the town's own roads (data/textures/road.png), and a grey one for stone slabs
    svg.innerHTML = `<defs>${["cobble", "stone"].map((k) => `<pattern id="pave-${k}" patternUnits="userSpaceOnUse" width="150" height="150">
      <image href="/static/assets/map/road_${k}.jpg" width="150" height="150"/></pattern>`).join("")}</defs>`;
    const dot = ([x, y], cls, r) => {                  // a rounded dead end
      const c = document.createElementNS(NS, "circle");
      for (const [k, v] of Object.entries({ cx: x, cy: y, r, class: cls })) c.setAttribute(k, v);
      svg.appendChild(c);
    };
    const line = (pts, cls, width) => {
      const l = document.createElementNS(NS, "polyline");
      l.setAttribute("points", pts.map(([x, y]) => `${x},${y}`).join(" "));
      l.setAttribute("class", cls);
      l.setAttribute("stroke-width", width);
      svg.appendChild(l);
    };
    // a door path from the door to the edge of its road: {pts, wide: how far it opens there, dir}
    const lane = (fp) => {
      const end = fp[fp.length - 1];
      let near = null, best = 1e9;
      for (const r of mapData.roads || []) for (let i = 1; i < (r.path || []).length; i++) {
        const d = segDist(end[0], end[1], r.path[i - 1], r.path[i]);
        if (d < best) { best = d; near = r; }
      }
      const pts = cut([...rounded(fp)].reverse(), Math.max(0, (near?.width || 44) / 2 + 2)).reverse();
      const [a, b] = pts.slice(-2), d = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
      return { pts, dir: [(b[0] - a[0]) / d, (b[1] - a[1]) / d] };
    };
    const mouth = ({ pts, dir: [ux, uy] }, cls, half) => {   // the flared end
      const [x, y] = pts[pts.length - 1], at = (back, side) => `${x - ux * back - uy * side} ${y - uy * back + ux * side}`;
      const p = document.createElementNS(NS, "path"), wide = half + 9;
      const into = cls === "lane-fill" ? 13 : 0;            // the paving runs on into the road's own
      p.setAttribute("d", `M${at(20, half)} Q${at(7, half)} ${at(3, wide)} L${at(-into, wide)} L${at(-into, -wide)} L${at(3, -wide)} Q${at(7, -half)} ${at(20, -half)} Z`);
      p.setAttribute("class", cls + " mouth");
      svg.appendChild(p);
    };
    // the creek beyond the picture (the same colours as scripts/make_outskirts.py paints it)
    for (const [cls, w] of [["creek-bank", (c) => c + 16], ["creek-shore", (c) => c + 6], ["creek-water", (c) => c], ["creek-deep", (c) => c * 0.45]])
      for (const c of mapData.water || []) if (c.wild && c.path) line(c.path, cls, w(c.width));
    const added = new Set(mapData.locations.filter((l) => l.added).map((l) => l.id));
    const doorXY = new Set([...added].map((id) => mapData.nav.doors?.[id]).filter(Boolean)
      .map((n) => mapData.nav.nodes[n].join(",")));
    const paths = (mapData.nav.footpaths || []).filter((fp) => doorXY.has(fp[0].join(",")));
    // a road that branches off a painted one starts at that road's edge, not on top of its paving
    const cut = (path, px) => {
      let left = px || 0;
      const p = path.map((q) => [...q]);
      while (left > 0 && p.length > 2) {
        const d = Math.hypot(p[1][0] - p[0][0], p[1][1] - p[0][1]);
        if (d > left) { p[0] = [p[0][0] + (p[1][0] - p[0][0]) * left / d, p[0][1] + (p[1][1] - p[0][1]) * left / d]; break; }
        left -= d; p.shift();
      }
      return p;
    };
    const roads = (mapData.roads || []).filter((r) => r.added && r.path?.length > 1)
      .map((r) => { // over: the paving runs a little way onto the old road, so the two grow together
        const at = (more) => cut(cut(r.path, r.trim && Math.max(1, r.trim - more)).reverse(), r.trim_end && Math.max(1, r.trim_end - more)).reverse();
        return { ...r, path: at(0), over: at(9), ends: [!r.trim, !r.trim_end] };
      });
    // surface (cobble / dirt / stone / gravel) picks the colours and the pattern on top; width comes from the road
    const surf = (r) => ["cobble", "stone", "gravel"].includes(r.surface) ? r.surface : "dirt";
    const road = (r, path, cls, w) => {
      line(path, cls, w);
      if (r.ends[0]) dot(path[0], cls, w / 2);
      if (r.ends[1]) dot(path[path.length - 1], cls, w / 2);
    };
    for (const r of roads) road(r, r.path, `road-edge ${surf(r)}`, (r.width || 44) + 6);
    // the way to a new front door: the town's own cobbles between two rows of kerbstones, with round
    // bends, opening out a little where it meets the road
    const lanes = paths.map((fp) => lane(fp));
    for (const l of lanes) { line(l.pts, "lane-shade", 36); mouth(l, "lane-edge", 12); line(l.pts, "lane-edge", 24); line(l.pts, "lane-kerb", 21.5); }
    for (const r of roads) road(r, r.over, `road-fill ${surf(r)}`, r.width || 44);
    for (const l of lanes) { mouth(l, "lane-fill", 9); line(l.pts, "lane-fill", 17); dot(l.pts[0], "lane-fill", 8.5); }
    for (const l of lanes) for (const g of lanePlants(l.pts, lanes)) svg.appendChild(g);
    for (const r of roads) {
      const w = r.width || 44;
      if (surf(r) === "dirt") line(r.path, "road-rut", 2);
      else if (surf(r) === "gravel") line(r.path, "road-grain gravel", w - 8);
    }
    // a wooden bridge where a new road crosses the creek
    for (const r of roads) for (const c of mapData.water || []) {
      const on = (c.path || []).length ? bridgeSpan(r.path, c) : [];
      for (const span of on) {
        const w = r.width || 44;
        line(span, "bridge-rail", w + 16);
        line(span, "bridge-deck", w + 6);
        line(span, "bridge-plank", w + 4);
      }
    }
    if (svg.childNodes.length > 1) town.appendChild(svg);
  }
  // a path with its corners rounded off (each corner cut twice as fine, three times over)
  function rounded(path) {
    let p = path.map((q) => [...q]);
    const mix = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
    for (let k = 0; k < 3; k++) {
      const out = [p[0]];
      for (let i = 1; i < p.length - 1; i++) out.push(mix(p[i], p[i - 1], .28), mix(p[i], p[i + 1], .28));
      p = [...out, p[p.length - 1]];
    }
    return p;
  }
  // grass tufts, flowers and a pair of low lamps along a door path; always the same ones for a path
  function lanePlants(pts, lanes) {
    const NS = "http://www.w3.org/2000/svg", out = [];
    const clear = (x, y) => !mapData.locations.some((l) => l.type !== "plaza" && x > l.x - 4 && x < l.x + l.width + 4 && y > l.y + l.height * .3 && y < l.y + l.height - 4)
      && !(mapData.roads || []).some((r) => (r.path || []).some((q, i) => i && segDist(x, y, r.path[i - 1], q) < (r.width || 44) / 2 + 7))
      && !lanes.some((l) => l.pts.some((q, i) => i && segDist(x, y, l.pts[i - 1], q) < 14));
    const put = (x, y, html) => {
      const g = document.createElementNS(NS, "g");
      g.setAttribute("transform", `translate(${x.toFixed(1)} ${y.toFixed(1)})`);
      g.innerHTML = html;
      out.push(g);
    };
    const tuft = '<path class="lane-tuft" d="M-5 1Q-5 -4 -7 -6M-2 1Q-2 -6 -3 -9M1 1Q1 -6 3 -9M4 1Q4 -4 7 -5"/>';
    const bloom = (c) => tuft + [[-4, -6], [1, -9], [5, -5]].map(([x, y]) => `<circle cx="${x}" cy="${y}" r="2.6" fill="${c}"/><circle cx="${x}" cy="${y}" r="1" fill="#fff3b0"/>`).join("");
    const colours = ["#f4f1e6", "#e9b44c", "#d9738a", "#a58bd6"];
    let seed = Math.abs(Math.round(pts[0][0] * 7 + pts[0][1] * 13));
    const rnd = () => (seed = (seed * 9301 + 49297) % 233280) / 233280;
    let gone = 0, next = 14, side = rnd() < .5 ? 1 : -1;
    for (let i = 1; i < pts.length; i++) {
      const [a, b] = [pts[i - 1], pts[i]], d = Math.hypot(b[0] - a[0], b[1] - a[1]);
      if (!d) continue;
      while (next <= gone + d) {
        const t = (next - gone) / d, off = side * (17 + rnd() * 4);
        const x = a[0] + (b[0] - a[0]) * t - (b[1] - a[1]) / d * off, y = a[1] + (b[1] - a[1]) * t + (b[0] - a[0]) / d * off;
        if (clear(x, y)) put(x, y, rnd() < .6 ? bloom(colours[Math.floor(rnd() * colours.length)]) : tuft);
        next += 11 + rnd() * 12;
        side = -side;
      }
      gone += d;
    }
    return out;
  }
  // the stretches of a road that lie over the water, bank to bank: [[[x, y], ...], ...]
  function bridgeSpan(path, water) {
    const reach = water.width / 2 + 14, out = [];
    const wet = ([x, y]) => {
      for (let i = 1; i < water.path.length; i++) {
        const [ax, ay] = water.path[i - 1], [bx, by] = water.path[i], dx = bx - ax, dy = by - ay;
        const t = Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy || 1)));
        if (Math.hypot(x - ax - t * dx, y - ay - t * dy) < reach) return true;
      }
      return false;
    };
    let span = null;
    for (let i = 1; i < path.length; i++) {
      const [ax, ay] = path[i - 1], [bx, by] = path[i], n = Math.max(1, Math.round(Math.hypot(bx - ax, by - ay) / 6));
      for (let k = 0; k < n; k++) {
        const p = [ax + (bx - ax) * k / n, ay + (by - ay) * k / n];
        if (wet(p)) (span ||= []).push(p);
        else if (span) { if (span.length > 1) out.push(span); span = null; }
      }
    }
    if (span?.length > 1) out.push(span);
    return out;
  }
  // Street lamps on the streets round the square: beside the road, never on it (nor on a path, a house, a
  // lot or the water). On a road that runs across they stand on its far side, on one that runs up and down
  // at its left and right by turns. The lantern hangs higher than a person is tall: you walk by under it.
  const LAMP_W = 30, LAMP_H = 100;
  function drawLamps() {
    town.querySelectorAll(".lamp").forEach((el) => el.remove());
    lampLight.replaceChildren();
    const pl = mapData.plaza;
    if (!pl) return;
    const near = (pts, x, y, d) => (pts || []).some((q, i) => i && segDist(x, y, pts[i - 1], q) < d);
    const inBox = (b, x, y, m) => x > b.x - m && x < b.x + b.width + m && y > b.y - m && y < b.y + b.height + m;
    const roads = (mapData.roads || []).filter((r) => r.path?.length > 1), stood = [];
    // the foot, and the post and lantern above it, over nothing you walk on
    const clear = (x, y) => [0, 25, 50, 75, 95].every((up) => {
      const v = y - up;
      return Math.hypot(x - pl.cx, v - pl.cy) > pl.r + 14 && !roads.some((r) => near(r.path, x, v, (r.width || 44) / 2 + 11)) &&
        !footpaths.some((fp) => near(fp, x, v, 24)) && !(mapData.water || []).some((w) => near(w.path, x, v, w.width / 2 + 14)) &&
        !mapData.locations.some((l) => l.type !== "plaza" && inBox(l, x, v, 10)) && !(mapData.lots || []).some((l) => inBox(l, x, v, 10));
    });
    let turn = 1;
    for (const r of roads.filter((q) => (q.kind || "street") === "street")) {
      let gone = 90;                                   // px since the last one
      for (let i = 1; i < r.path.length; i++) {
        const [ax, ay] = r.path[i - 1], [bx, by] = r.path[i], d = Math.hypot(bx - ax, by - ay) || 1;
        gone += d;
        if (gone < 170 || Math.hypot(bx - pl.cx, by - pl.cy) > 750) continue;
        let nx = -(by - ay) / d, ny = (bx - ax) / d;
        const across = Math.abs(ny) > 0.6;
        if (across ? ny > 0 : nx * turn < 0) { nx = -nx; ny = -ny; }
        const off = (r.width || 44) / 2 + 14;
        const at = [[bx + nx * off, by + ny * off], ...(across ? [] : [[bx - nx * off, by - ny * off]])]
          .find(([x, y]) => clear(x, y) && !stood.some((s) => Math.hypot(s[0] - x, s[1] - y) < 120));
        if (!at) continue;
        gone = 0; turn = -turn; stood.push(at);
        const glow = document.createElement("i");
        Object.assign(glow.style, { left: at[0] + OX + "px", top: at[1] + OY - LAMP_H + 21 + "px" });
        lampLight.appendChild(glow);
        // the lantern is a piece of its own, over whoever walks by below it (and the marks above their head)
        for (const [cls, h, z] of [["lamp", LAMP_H, 0], ["lamp lantern", 28, 60]]) {
          const el = document.createElement("div");
          el.className = "map-item " + cls;
          Object.assign(el.style, { left: at[0] - LAMP_W / 2 + "px", top: at[1] - LAMP_H + 4 + "px", width: LAMP_W + "px", height: h + "px",
            zIndex: DEPTH + Math.round(at[1]) + z });
          town.appendChild(el);
        }
      }
    }
  }
  // Trees on the empty land, each a picture of its own (scripts/make_trees.py) in one depth order with the
  // people and houses: thick in the woods, in loose groups elsewhere, always the same ones in the same
  // spots. Where a road, a path or a house comes, the trees in its way are gone.
  const TREES = 8;
  const chance = (...n) => { let h = 2166136261; for (const v of n) { h = Math.imul(h ^ (v & 0xffff), 16777619); h ^= h >>> 13; } h = Math.imul(h, 1540483477); return ((h ^ (h >>> 15)) >>> 0) / 4294967296; };
  function drawTrees() {
    town.querySelector(".trees")?.remove();
    const wood = document.createElement("div");
    wood.className = "trees";                           // no box of its own: the trees stand among everything else
    const ways = [...(mapData.roads || []).filter((r) => r.path?.length > 1).map((r) => [r.path, (r.width || 44) / 2]),
      ...footpaths.map((fp) => [fp, 12]), ...(mapData.water || []).map((w) => [w.path, w.width / 2 + 8])]
      .map(([p, half]) => ({ p, half, x0: Math.min(...p.map((q) => q[0])), x1: Math.max(...p.map((q) => q[0])), y0: Math.min(...p.map((q) => q[1])), y1: Math.max(...p.map((q) => q[1])) }));
    const boxes = [...mapData.locations.filter((l) => l.type !== "plaza"), ...(mapData.lots || []), ...(mapData.graves || []).map((g) => ({ x: g.x - 14, y: g.y - 34, width: 28, height: 40 }))];
    const pl = mapData.plaza;
    // the whole tree, crown and all, over nothing you walk on or go into
    const clear = (x, y, w, h) => !boxes.some((b) => x + w / 2 > b.x - 6 && x - w / 2 < b.x + b.width + 6 && y > b.y - 6 && y - h < b.y + b.height + 14) &&
      !(pl && Math.hypot(x - pl.cx, Math.max(0, Math.abs(y - h / 2 - pl.cy) - h / 2)) < pl.r + w / 2 + 6) &&
      !ways.some((r) => { const m = r.half + w * 0.42 + 4;
        return x + m > r.x0 && x - m < r.x1 && y + m > r.y0 && y - h - m < r.y1 && [0.3, 0.55, 0.8].some((k, n) => r.p.some((q, i) => i && segDist(x, y - h * k, r.p[i - 1], q) < m)) ||
          r.p.some((q, i) => i && segDist(x, y, r.p[i - 1], q) < r.half + 14); });
    const CELL = 84, inWoods = (x, y) => (mapData.woods || []).some((z) => x > z.x && x < z.x + z.width && y > z.y && y < z.y + z.height);
    for (let j = Math.floor(land.y0 / CELL); j <= land.y1 / CELL; j++) for (let i = Math.floor(land.x0 / CELL); i <= land.x1 / CELL; i++) {
      const x = (i + 0.12 + 0.76 * chance(i, j, 1)) * CELL, y = (j + 0.12 + 0.76 * chance(i, j, 2)) * CELL;
      const grove = chance(Math.floor(i / 4 + 0.4 * chance(j, 9)), Math.floor(j / 4), 3);      // some corners are full of trees, most are open
      if (chance(i, j, 4) > (inWoods(x, y) ? 0.92 : x > 0 && x < W && y > 0 && y < H ? 0.5 : grove > 0.8 ? 0.42 : grove > 0.45 ? 0.07 : 0.015)) continue;
      const h = 84 + 34 * chance(i, j, 5), w = h * 140 / 180;
      if (x - w / 2 < land.x0 || x + w / 2 > land.x1 || y > land.y1 || y - h < land.y0 || !clear(x, y, w, h)) continue;
      const el = document.createElement("i");
      el.className = "tree";
      el.style.cssText = `left:${(x - w / 2).toFixed(1)}px;top:${(y - h).toFixed(1)}px;width:${w.toFixed(1)}px;height:${h.toFixed(1)}px;z-index:${DEPTH + Math.round(y)};background-position-x:${(Math.floor(chance(i, j, 6) * TREES) / (TREES - 1) * 100).toFixed(3)}%`;
      if (chance(i, j, 7) < 0.5) el.style.transform = "scaleX(-1)";
      wood.appendChild(el);
    }
    town.appendChild(wood);
  }
  function drawGraves() {
    town.querySelectorAll(".grave").forEach((el) => el.remove());
    for (const g of mapData.graves || []) {
      const el = document.createElement("div");
      el.className = "map-item grave";
      Object.assign(el.style, { left: g.x - 12 + "px", top: g.y - 30 + "px", zIndex: DEPTH + Math.round(g.y) });
      el.innerHTML = `<span class="stone">🪦</span><span class="label">${esc(g.name)}</span>`;
      attachHover(el, () => graveCard(g));
      town.appendChild(el);
    }
  }
  // after a god command: the map of your world changed, so draw it again
  async function reloadMap() {
    const r = await api("GET", "/api/map");
    if (!r.ok) return;
    mapData = r.data;
    openLand();
    layLand();
    applyView();
    buildNav();
    buildBlockers();
    drawWater();
    drawAddedRoads();
    drawDistrictsAndLots();
    drawBuildings(); drawLamps(); drawTrees();
    drawGraves();
    for (const o of Object.values(people)) {           // a walk planned on the old map may lead nowhere now
      if (!o.isPlayer) { o.path = []; o.goal = null; }
    }
    await refreshPeople();
    status.textContent = `${mapData.locations.filter((l) => !l.ruined).length} places · ${Object.keys(people).length - 1} residents`;
  }

  // ================================================================ sky: day/night + weather
  // Weather comes from the server (/api/people "weather"); the look is drawn here.
  const sky = $("sky"), skyCtx = sky.getContext("2d");
  let weather = { kind: "clear", intensity: 0 };
  let drops = [], leaves = [], clouds = [], fogBanks = [];
  const rand = (a, b) => a + Math.random() * (b - a);

  // multiply colour for the time of day: white = full daylight
  const LIGHT = [[0, [72, 82, 150]], [300, [72, 82, 150]], [390, [255, 200, 160]], [450, [255, 255, 255]],
    [1020, [255, 255, 255]], [1110, [255, 190, 140]], [1200, [96, 100, 168]], [1440, [72, 82, 150]]];
  function daylight(min) {
    for (let i = 1; i < LIGHT.length; i++) {
      const [m1, c1] = LIGHT[i], [m0, c0] = LIGHT[i - 1];
      if (min <= m1) {
        const t = (min - m0) / (m1 - m0 || 1);
        return c0.map((v, k) => Math.round(v + (c1[k] - v) * t));
      }
    }
    return [255, 255, 255];
  }
  function applyDaylight() {
    const hour = preview.get("hour");
    let c = daylight(hour !== null ? (Number(hour) * 60) % 1440 : clockMin);
    if (weather.kind === "rain" || weather.kind === "storm") c = c.map((v) => Math.round(v * 0.82));
    else if (weather.kind === "cloudy" || weather.kind === "fog") c = c.map((v) => Math.round(v * 0.93));
    $("daylight").style.backgroundColor = `rgb(${c.join(",")})`;
    // a room gets darker with the sky too (its lamps keep it from going as dark as the street)
    document.body.style.setProperty("--room-light", (0.6 + 0.4 * (c[0] + c[1] + c[2]) / 765).toFixed(3));
    document.body.classList.toggle("is-night", clockMin < 330 || clockMin > 1170);
  }

  // preview only (does not change the server): /village?seats=cafe opens that room with somebody in
  // every seat, to check the sitting poses against the furniture (scripts/find_seats.py)
  async function seatPreview(locId) {
    const base = "/static/assets/interiors/" + locId;   // house_v1..v5: the rooms of houses built later
    const loc = locById[locId] || (locById[locId] = { ...locById.alice_home, id: locId, name: locId, room: locId,
      interior_url: base + ".jpg", floor_url: base + "_walk.png" });
    await openRoom(loc);
    const cast = Object.values(people).filter((o) => !o.isPlayer && o.walk);
    seatsOf(locId).forEach((seat, i) => {
      const o = cast[i % cast.length], id = "__seat" + i;
      const r = room.people[id] = roomPerson(id, o.name, o.avatar, o.walk, false, seat);
      r.preview = true; r.mode = "rest"; r.el.dataset.preview = i;
      r.el.dataset.mode = "rest";
      sitOn(r.el, seat);
      setAct(r.el, "rest", "", null);
      faceRoom(r);
    });
    const spot = ROOM_SPOTS[rk(locId)]?.sleep;          // and somebody in the bed (both sides of a double one)
    (spot ? [spot, spot.second && { ...spot, ...spot.second }] : []).filter(Boolean).forEach((bed, i) => {
      const o = people[loc.owner] || cast[(locId.length + 7 * i) % cast.length], id = "__bed" + i;
      const r = room.people[id] = roomPerson(id, o.name, o.avatar, o.walk, false, bed);
      r.preview = true; r.mode = "sleep"; r.pillow = i;
      Object.assign(r.el.dataset, { preview: "bed" + i, mode: "sleep", bed: "1", lie: bed.lie });
      r.el.style.setProperty("--fold", bed.fold);
      sitOn(r.el, null); setAct(r.el, "sleep", "", null);
    });
  }
  // preview only (does not change the server): /village?sky=storm&hour=21
  const preview = new URLSearchParams(location.search);
  const SKY_PREVIEW = { clear: "☀️ Clear", cloudy: "☁️ Cloudy", windy: "🍂 Windy", fog: "🌫️ Foggy", rain: "🌧️ Rain", storm: "⛈️ Thunderstorm" };
  function setWeather(w) {
    if (!w) return;
    const forced = preview.get("sky");
    if (SKY_PREVIEW[forced]) {
      const [icon, ...label] = SKY_PREVIEW[forced].split(" ");
      w = { ...w, kind: forced, icon, label: label.join(" ") + " (preview)" };
    }
    const changed = w.kind !== weather.kind;
    weather = w;
    $("weather").textContent = `${w.icon} ${w.label} · ${w.temp_c}°C`;
    $("weather").dataset.kind = w.kind;
    if (changed) resetSky();
    applyDaylight();
  }
  function resizeSky() {
    sky.width = viewport.clientWidth; sky.height = viewport.clientHeight;
  }
  function resetSky() {
    resizeSky();
    const W = sky.width, H = sky.height;
    const nRain = weather.kind === "storm" ? 520 : weather.kind === "rain" ? 260 : 0;
    drops = Array.from({ length: nRain }, () => ({ x: rand(0, W), y: rand(0, H), v: rand(700, 1000), l: rand(10, 20) }));
    const nLeaves = weather.kind === "windy" ? 60 : weather.kind === "storm" ? 25 : weather.kind === "clear" ? 6 : 12;
    const colors = ["#d9642a", "#e88f2e", "#c4402c", "#e8b23a"];
    leaves = Array.from({ length: nLeaves }, () => ({ x: rand(0, W), y: rand(0, H), vx: rand(30, 90), vy: rand(20, 50),
      r: rand(0, 6.28), vr: rand(-3, 3), s: rand(4, 7), c: colors[Math.floor(rand(0, colors.length))] }));
    const nClouds = { cloudy: 6, rain: 7, storm: 8, windy: 4, fog: 2, clear: 1 }[weather.kind] || 0;
    clouds = Array.from({ length: nClouds }, () => ({ x: rand(-300, W), y: rand(0, H), r: rand(140, 260), v: rand(8, 22) }));
    fogBanks = weather.kind === "fog" ? Array.from({ length: 7 }, () => ({ x: rand(-200, W), y: rand(0, H), r: rand(220, 380), v: rand(4, 10) })) : [];
  }
  let lastSky = performance.now(), nextFlash = performance.now() + 4000;
  function drawSky(now) {
    const dt = Math.min(0.1, (now - lastSky) / 1000); lastSky = now;
    const W = sky.width, H = sky.height, wind = weather.kind === "windy" || weather.kind === "storm" ? 2.2 : 1;
    skyCtx.clearRect(0, 0, W, H);
    for (const c of clouds) {                          // soft cloud shadows drifting across
      c.x += c.v * wind * dt; if (c.x - c.r > W) { c.x = -c.r * 2; c.y = rand(0, H); }
      const g = skyCtx.createRadialGradient(c.x, c.y, 0, c.x, c.y, c.r);
      g.addColorStop(0, "rgba(20,30,40,.16)"); g.addColorStop(1, "rgba(20,30,40,0)");
      skyCtx.fillStyle = g; skyCtx.beginPath(); skyCtx.ellipse(c.x, c.y, c.r * 1.4, c.r, 0, 0, 6.29); skyCtx.fill();
    }
    for (const f of fogBanks) {
      f.x += f.v * dt; if (f.x - f.r > W) { f.x = -f.r; f.y = rand(0, H); }
      const g = skyCtx.createRadialGradient(f.x, f.y, 0, f.x, f.y, f.r);
      g.addColorStop(0, "rgba(235,238,240,.55)"); g.addColorStop(1, "rgba(235,238,240,0)");
      skyCtx.fillStyle = g; skyCtx.beginPath(); skyCtx.ellipse(f.x, f.y, f.r * 1.6, f.r, 0, 0, 6.29); skyCtx.fill();
    }
    if (drops.length) {                                // rain streaks, slanted by the wind
      skyCtx.strokeStyle = "rgba(200,215,235,.55)"; skyCtx.lineWidth = 1.2; skyCtx.beginPath();
      const slant = weather.kind === "storm" ? 0.35 : 0.18;
      for (const d of drops) {
        d.y += d.v * dt; d.x += d.v * slant * dt;
        if (d.y > H) { d.y = -20; d.x = rand(-100, W); }
        skyCtx.moveTo(d.x, d.y); skyCtx.lineTo(d.x - d.l * slant, d.y - d.l);
      }
      skyCtx.stroke();
    }
    for (const l of leaves) {                          // maple leaves blowing past
      l.x += l.vx * wind * dt; l.y += (l.vy + Math.sin(now / 600 + l.r) * 20) * dt; l.r += l.vr * dt;
      if (l.x > W + 10 || l.y > H + 10) { l.x = rand(-60, W * 0.6); l.y = -10; }
      skyCtx.save(); skyCtx.translate(l.x, l.y); skyCtx.rotate(l.r); skyCtx.fillStyle = l.c;
      skyCtx.beginPath(); skyCtx.ellipse(0, 0, l.s, l.s * 0.55, 0, 0, 6.29); skyCtx.fill(); skyCtx.restore();
    }
    if (weather.kind === "storm" && now > nextFlash) { // lightning
      const el = $("lightning"); el.classList.remove("flash"); void el.offsetWidth; el.classList.add("flash");
      nextFlash = now + rand(5000, 12000);
    }
    requestAnimationFrame(drawSky);
  }
  window.addEventListener("resize", () => resetSky());

  // ================================================================ clock
  let clockMin = 0, clockSpeed = 1, clockDay = 0;
  const fmt = (m) => `${String(Math.floor(m / 60) % 24).padStart(2, "0")}:${String(Math.floor(m) % 60).padStart(2, "0")}`;
  function showClock() {
    $("clock").textContent = "🕒 " + fmt(clockMin);
    $("clock-day").textContent = `Day ${clockDay} · ${["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][(clockDay + 6) % 7]}`;
  }
  // time runs on smoothly with the real clock (not in jumps of a whole second: at 20x that put the
  // page up to 20 game minutes ahead of the server, and your own log lines out of order)
  let clockAt = performance.now();
  function advanceClock() {
    const t = performance.now();
    clockMin += clockSpeed * (t - clockAt) / 1000;
    clockAt = t;
    if (clockMin >= 1440) { clockMin -= 1440; clockDay += 1; }
  }
  setInterval(() => { advanceClock(); showClock(); applyDaylight(); }, 1000);
  function setClock(d) {
    advanceClock();
    const [h, m] = d.game_time.split(":").map(Number);
    // the page counts on by itself between updates; a server time a few minutes behind it
    // (rounding, network delay) would make the clock jump back, so small steps back are skipped
    const behind = d.game_day === clockDay && d.game_speed === clockSpeed ? clockMin - (h * 60 + m) : 0;
    if (!(behind > 0 && behind < 30)) { clockMin = h * 60 + m; clockAt = performance.now(); }
    clockSpeed = d.game_speed; clockDay = d.game_day;
    showClock();
    // leg swing etc. speed up with time too (capped: past 4x the legs would just blur)
    document.documentElement.style.setProperty("--tempo", Math.min(4, Math.max(clockSpeed, 0.5)));
    document.body.classList.toggle("time-paused", clockSpeed === 0);
    if (d.speeds) drawSpeeds(d.speeds);
    document.querySelectorAll("#time-speeds button").forEach((b) =>
      b.classList.toggle("on", Number(b.dataset.speed) === clockSpeed));
  }

  // speed buttons: ⏸ ½× 1× 2× 5× 20×  (POST /api/clock, your world only)
  function drawSpeeds(speeds) {
    const box = $("time-speeds");
    if (box.childElementCount) return;
    for (const s of speeds) {
      const b = document.createElement("button");
      b.type = "button"; b.dataset.speed = s;
      b.textContent = s === 0 ? "⏸" : s === 0.5 ? "½×" : s + "×";
      b.title = s === 0 ? "Pause time" : s < 1 ? "Slow down" : s === 1 ? "Normal speed (1 s = 1 game minute)" : "Fast forward";
      b.onclick = async () => {
        const r = await api("POST", "/api/clock", { speed: s });
        if (r.ok) { setClock(r.data); refreshPeople(); }
        else toast(r.data?.error?.message || "Could not change the speed", "warning");
      };
      box.appendChild(b);
    }
  }

  // save: logged-in players keep their world in the cloud; it is loaded again when they log in
  $("save-btn").onclick = async () => {
    const r = await api("POST", "/api/save");
    if (r.ok) { setClock(r.data); toast(`Saved · Day ${r.data.game_day}, ${r.data.game_time}`, "success"); }
    else if (r.status === 401) { $("login-modal-reason").textContent = "Log in to keep your world in the cloud. Next time you log in, it is loaded again."; bootstrap.Modal.getOrCreateInstance($("login-modal")).show(); }
    else toast("Could not save, try again", "warning");
  };
  // leaving the page saves too, so time in your world stops right here
  window.addEventListener("pagehide", () => { if (me && !me.guest) navigator.sendBeacon("/api/save"); });

  // ---- how long you have not touched anything, in game minutes: past an hour your character
  // looks after themselves (the server decides what they do, /api/people?idle=)
  // (and never within 25 real seconds of your last key or click, however fast the clock runs)
  let touched = null, touchedAt = performance.now();
  const absMin = () => clockDay * 1440 + clockMin;
  for (const ev of ["keydown", "pointerdown", "wheel", "input"]) window.addEventListener(ev, () => { advanceClock(); touched = absMin(); touchedAt = performance.now(); }, { capture: true, passive: true });
  const idleMinutes = () => { advanceClock(); if (touched === null || touched > absMin() + 1 || performance.now() - touchedAt < 25000) touched = absMin(); return Math.max(0, Math.floor(absMin() - touched)); };

  // things that happened by themselves: into the log, the big ones also as a message on screen
  function showNews(news) {
    for (const e of news || []) {
      appendLogs([e]);
      if (e.toast) toast(e.text, /💔/.test(e.text) ? "warning" : "success", 7000);
      if (/are married/.test(e.text)) confetti();
    }
  }
  function confetti() {
    const box = document.createElement("div");
    box.className = "confetti";
    box.innerHTML = Array.from({ length: 48 }, (_, i) => `<i style="left:${Math.random() * 100}%;animation-delay:${(Math.random() * 3).toFixed(2)}s;font-size:${14 + Math.random() * 16}px">${["🌸", "❤️", "🤍", "🌼", "✨"][i % 5]}</i>`).join("");
    $("game").appendChild(box);
    setTimeout(() => box.remove(), 9000);
  }

  async function refreshPeople() {
    const r = await api("GET", "/api/people" + (clockDay ? `?idle=${idleMinutes()}` : ""));
    if (!r.ok) return;
    const d = r.data;
    if (d.map_version !== undefined && mapData.version !== d.map_version) {    // someone moved in with you, or out
      mapData.version = d.map_version;
      setTimeout(reloadMap, 0);
    }
    shut = d.shut || {};
    if (!inviteBusy) showInvite(d.invite);
    setClock(d);
    setWeather(d.weather);
    festival = d.festival || null;
    if (festival?.id === "funeral" && festival.dead && !localStorage.getItem("ai-town-died-" + festival.dead)) {
      localStorage.setItem("ai-town-died-" + festival.dead, "1");
      toast(`🕯️ ${festival.dead_name} has died. The funeral is ${festival.in_days ? "tomorrow" : "today"}, ` +
        `${festival.start}–${festival.end}, at ${locName(festival.venue)}.`, "warning");
    }
    d.npcs.forEach((n) => ensurePerson(n, false));
    const alive = new Set(d.npcs.map((n) => n.id));
    for (const [id, o] of Object.entries(people)) {    // died in god mode: gone from the town
      if (o.isPlayer || alive.has(id)) continue;
      o.el.remove();
      delete people[id];
      if (selectedNpc === id) { infoCard.hidden = true; selectedNpc = null; }
    }
    // they went off on their own: walk them there (a snack from the bag is eaten where they stand)
    const you = people.__player, auto = d.player.busy?.auto && !d.player.busy.item;
    if (you && auto && (you.location_id !== d.player.location_id || (you.free && !you.inside && !you.path.length))) {
      you.free = false; you.away = false;
      if (room.loc && room.loc.id !== d.player.location_id) closeRoom(false);
    }
    ensurePerson({ ...d.player, id: "__player" }, true);
    if (d.player.needs) { me.needs = d.player.needs; renderNeeds(me.needs); }
    showBelongings(d.player);
    applyBusy(d.player.busy);
    showNews(d.news);
    showLocks();
    showGameOver(d.player.game_over);
    layout();
    syncRoom();
    showFestival(d.festival);
    shownOut();
    toTheAltar();
    updateTalk();
  }

  // ================================================================ info panel
  const infoCard = $("info-card"), info = $("info");
  $("info-close").onclick = () => { infoCard.hidden = true; selectedLoc = null; selectedNpc = null; };
  const locName = (id) => locById[id]?.name ?? id;

  function showLocation(loc) {
    selectedLoc = loc;
    const here = whoIsHere(loc), word = loc.indoor !== false ? "Inside" : "Here now";
    if (loc.ruined) {
      info.innerHTML = `<h2 class="h5 pe-4">Ruins of ${esc(loc.name)}</h2>
        <p class="small">It collapsed. Nobody can go in. Pick ⚡ God in the box below to rebuild it, or to put up something new here.</p>`;
      infoCard.hidden = false;
      return;
    }
    info.innerHTML = `<h2 class="h5 pe-4">${esc(loc.name)}${loc.visible ? "" : ' <span class="badge text-bg-secondary">hidden</span>'}</h2>
      <p class="small">${esc(loc.description)}</p>
      <p class="small mb-2">${hoursLine(loc) ? hoursLine(loc) + " · " : ""}${roomLine(loc, here)} · <b>${word}:</b> ${esc(here.join(", ") || "nobody")}</p>
      ${loc.visible ? `<div class="fn-buttons">${offers(loc).map((f) => {
        const mine = !f.owner_only || loc.id === MY_HOME, ok = canNow(loc, f);
        return `<button class="btn btn-sm ${ok ? "btn-warning" : "btn-outline-secondary"} fn-btn" data-fn="${esc(f.id)}" ${ok ? "data-ok" : ""} ${ok && !tied() ? "" : "disabled"}
          title="${esc(fx(f))}">${f.icon} ${esc(f.label)}${mine ? ok ? "" : isOpen(loc) ? ` (${hoursText(f.hours)})` : " (closed)" : " (residents only)"}<small>${esc(fx(f))}</small></button>`;
      }).join("")}</div>${loc.stock?.length ? `<div class="shop-title">🛒 To take along <small>you have 🪙 ${me.money}</small></div>
        <div class="shop-list">${loc.stock.map((i) => `<button class="btn btn-sm btn-light shop-item" data-item="${esc(i.id)}" title="${esc(itemFx(i))}"
          ${isOpen(loc) && i.price <= me.money && !tied() ? "" : "disabled"}>${i.icon} ${esc(i.name)} <b>🪙${i.price}</b></button>`).join("")}</div>` : ""}` : ""}
      <div class="d-flex gap-2 flex-wrap">
        ${loc.indoor === false && loc.interior_url && people.__player?.location_id === loc.id ?
          `<button class="btn btn-sm btn-dark" id="look-around">🔍 Look around</button>` : ""}
        ${!me.guest ? `<button class="btn btn-sm btn-outline-secondary" id="toggle-visible">${loc.visible ? "Hide this building" : "Show it again"}</button>` : ""}
      </div>`;
    infoCard.hidden = false;
    info.querySelectorAll(".fn-btn").forEach((b) => b.addEventListener("click", () => useFunction(loc.id, b.dataset.fn)));
    info.querySelectorAll(".shop-item").forEach((b) => b.addEventListener("click", async () => {
      const r = await act("/api/player/buy", { location_id: loc.id, item: b.dataset.item });
      if (r) showLocation(loc);
    }));
    $("toggle-visible")?.addEventListener("click", () => toggleVisible(loc));
    $("look-around")?.addEventListener("click", () => { infoCard.hidden = true; selectedLoc = null; openRoom(loc); });
  }

  // the card shows no likes or ties: who they get on with stays in the game (it decides who chats
  // and who argues) and the AI knows it, but the player finds it out by watching
  async function showNpc(id) {
    const r = await api("GET", `/api/people/${encodeURIComponent(id)}`);
    if (!r.ok) return;
    const n = r.data;
    info.innerHTML = `<div class="d-flex gap-3 align-items-start pe-4">
        <img class="portrait" src="${esc(n.avatar_url)}" alt="">
        <div><h2 class="h5 mb-0">${esc(n.name)}</h2>
          <div class="small text-muted">${esc(n.occupation)} · lives at ${esc(locName(n.home))}</div>
          ${n.temper_label ? `<span class="badge temper-badge t-${esc(n.temper)}" title="Their temperament: how they talk and move">${esc(n.temper_label)}</span>` : ""}
          ${n.with_you ? `<span class="badge text-bg-success ms-1">${{ follow: "Walking with you", party: "At your party", doctor: "Looking after you", lead: "Showing you around", with: "Spending time with you", cards: "Playing cards with you" }[n.with_you] || "Came over to you"}</span>` : ""}
          <div class="tie">${n.love ? "❤️" : "🤝"} ${esc(n.tie)}${n.hearts || n.love ? ` <span class="hearts" title="How much is in the air between you">${"❤️".repeat(n.hearts)}${"🤍".repeat(5 - n.hearts)}</span>` : ""}</div>
          ${n.family?.length ? `<div class="small text-muted">👪 ${n.family.map((f) => `${f.label === "Married to" ? "Married to" : f.label + ":"} ${esc(f.name)}`).join(" · ")}</div>` : ""}
          <div class="small text-muted">🎂 ${n.birthday.in_days ? `Birthday in ${n.birthday.in_days} day${n.birthday.in_days === 1 ? "" : "s"}` : "<b>Birthday today!</b>"}</div>
          ${needBars(n.needs)}
        </div></div>
      <p class="small mt-2 mb-1"><b>Now:</b> ${esc(n.activity)} at ${esc(locName(n.location_id))}</p>
      ${n.background ? `<p class="small mb-1"><b>Background (written by you):</b> ${esc(n.background)}</p>` : ""}
      <p class="small text-muted mb-2">Add to their story in the box below, e.g. <i>${esc(n.name)}'s background: ...</i></p>
      <div class="d-flex gap-2 align-items-center flex-wrap">
        <button class="btn btn-sm btn-dark" id="talk-to">Talk to ${esc(n.name)}</button>
        <button class="btn btn-sm btn-outline-secondary" id="give-to">🎁 Give something</button>
        <button class="btn btn-sm btn-outline-secondary" id="lead-me">🧭 Show me around</button>
      </div>
      <div class="small text-muted mt-1" id="talk-hint" hidden></div>`;
    infoCard.hidden = false;
    selectedNpc = n.id;
    if (nearbyNpcs().includes(n.id)) holdUp([n.id], 15000);   // you call out to them: they stop
    updateTalk();
    $("give-to").onclick = () => showBag(n.id);
    $("lead-me").onclick = () => { $("chat-input").value = `${n.name}, take me to `; $("chat-input").focus(); };
    // no "talk to" picker: start the command with their name and let the AI read it
    $("talk-to").onclick = () => {
      if (talkers.includes(n.id)) return dontInterrupt($("chat-input").value || navigator.language.replace(/^zh.*/, "中"));
      const box = $("chat-input");
      if (!box.value.toLowerCase().includes(n.name.toLowerCase())) box.value = `Tell ${n.name} `;
      box.focus();
    };
  }

  // People out on the street right next to you (not in a building): you can stop and chat.
  const NEAR_PX = 80;
  function nearbyNpcs() {
    const mine = people.__player;
    if (!mine || mine.x === null || mine.inside || room.loc) return [];
    return Object.values(people).filter((o) => !o.isPlayer && !o.inside && o.x !== null &&
      Math.hypot(o.x - mine.x, o.y - mine.y) < NEAR_PX).map((o) => o.id);
  }

  // Inside a place: who stands within a step or two of you, the closest first. Words that name nobody are
  // for them, not for somebody at the other end of the fair.
  let spokenTo = null;                               // who was closest when you began to write: still them if a dancer comes past
  function besideYou() {
    const mine = room.loc && room.people.__player;
    if (!mine) return [];
    const near = Object.entries(room.people).filter(([id, r]) => id !== "__player" && !r.leaving && people[id]?.anim !== "sleep" && !talkers.includes(id))
      .map(([id, r]) => [id, Math.hypot((r.fx - mine.fx) * zoom() / 0.08, (r.fy - mine.fy) / tall())])
      .filter(([id, d]) => d < (id === spokenTo ? 5 : 2.6)).sort((a, b) => (b[0] === spokenTo) - (a[0] === spokenTo) || a[1] - b[1]);
    return near.slice(0, 4).map(([id]) => id);
  }
  // what the people of this room are seen doing (on the swing, at the guitar), so that what they say fits it
  const seenDoing = () => Object.fromEntries(Object.entries(room.loc ? room.people : {})
    .filter(([id, r]) => id !== "__player" && r.station?.kind && !r.path?.length).map(([id, r]) => [id, r.station.kind]));

  // someone stopped on the street by you waits a moment for you to speak
  function holdUp(ids, ms) {
    const until = performance.now() + ms;
    for (const id of ids) if (people[id]) people[id].chatUntil = Math.max(people[id].chatUntil || 0, until);
  }

  // You can only talk to someone who is right here with you: otherwise the button is greyed out.
  let selectedNpc = null;
  function updateTalk() {
    const btn = $("talk-to");
    if (!btn || !selectedNpc || !people[selectedNpc]) return;
    const them = people[selectedNpc], mine = people.__player;
    const here = !!mine && ((them.location_id === mine.location_id && !mine.path.length && !mine.away) ||
      nearbyNpcs().includes(selectedNpc));
    const key = `${selectedNpc}|${here}|${them.location_id}|${!!them.path.length}|${tied()}|${me.busy?.with}`;
    if (btn.dataset.state === key) return;
    btn.dataset.state = key;
    btn.disabled = !here || (tied() && me.busy.with !== selectedNpc);
    $("give-to").disabled = btn.disabled;
    $("lead-me").disabled = !here || tied();
    btn.title = here ? "" : `Go to ${locName(them.location_id)} first`;
    $("talk-hint").hidden = here;
    $("talk-hint").textContent = here ? "" : `${them.name} is ${them.path.length ? "on the way to" : "at"} ${locName(them.location_id)}. You can only talk to people who are with you: walk up to them first.`;
  }

  function showLot(lot) {
    selectedLoc = null;
    const d = (mapData.districts || []).find((z) => z.id === lot.district);
    info.innerHTML = `<h2 class="h5 pe-4">Empty lot</h2>
      <p class="small mb-1">A plot kept free for a new building${d ? ` in <b>${esc(d.name)}</b>` : ""}.</p>
      <p class="small text-muted mb-0">${lot.width} × ${lot.height} px · id <code>${esc(lot.id)}</code></p>`;
    infoCard.hidden = false;
  }

  function showPlayer() {
    info.innerHTML = `<h2 class="h5 pe-4">${esc(me.display_name)}${me.guest ? " <span class='badge text-bg-light border'>guest</span>" : ""}</h2>
      <p class="small mb-1">${esc(mapData.town.background)}</p>
      <p class="small mb-1">🪙 <b>${me.money}</b> coins · 🎂 ${me.birthday.in_days ? `your birthday is in ${me.birthday.in_days} day${me.birthday.in_days === 1 ? "" : "s"}` : "<b>it is your birthday!</b>"}</p>
      ${me.partner ? `<p class="small mb-1">❤️ ${{ dating: "Together with", engaged: "Engaged to", married: "Married to" }[me.partner.stage]} <b>${esc(me.partner.name)}</b>${me.partner.wedding ? ` · the wedding is on Day ${me.partner.wedding}` : ""}</p>` : ""}
      <p class="small mb-1"><b>Location:</b> ${esc(locName(people.__player?.location_id))}</p>
      ${needBars(me.needs)}
      <p class="small text-muted mb-0">Walk on the roads with WASD or the arrow keys and walk into a door to go in. Type in the box below to chat with someone, give a gift, or invite someone to a party.</p>`;
    infoCard.hidden = false;
  }

  // a button's action: do it, show what came of it. Returns the answer, or null when it did not happen
  async function act(url, body, walkIn = true) {
    const r = await api("POST", url, body);
    if (!r.ok) { const why = r.data?.error?.message || "Can't do that here"; addLocalLog("error", why); toast(why, "warning"); return null; }
    const d = r.data;
    appendLogs(d.log);
    applyPlayerChange(d.changes.player, walkIn);
    drawRoomButtons();
    if (!d.did && d.log[0]) toast(d.log[0].text, "warning");                     // it did not happen: say why
    if (d.reply) say(d.reply.speaker_id, d.reply.text);
    gotThings(d.got);
    return d.did ? d : null;
  }
  const useFunction = (locId, fnId) => act("/api/player/use", { location_id: locId, function: fnId });

  // ---- the backpack
  const itemFx = (i) => Object.entries(i.effects).map(([k, v]) => `${k === "hunger" ? "Food" : NEED_NAME[k]} ${(k === "hunger" ? -v : v) > 0 ? "+" : "−"}${Math.abs(v)}`).join(", ") || "a present for someone";
  const USE_WORD = { eat: "Eat", read: "Read", play: "Play" };
  const useWord = (i) => (["coffee", "tea", "wine"].includes(i.id) ? "Drink" : USE_WORD[i.use]);
  const useItem = (id) => act("/api/player/item", { item: id }, false);
  function showBelongings(p) {
    if (cards.busy?.()) p = { ...p, money: me.money };     // the round is still being shown: your purse must not give the end away
    for (const k of ["money", "bag", "bag_size", "auto", "partner", "birthday"]) if (k in p) me[k] = p[k];
    const n = (me.bag || []).reduce((s, i) => s + i.count, 0);
    if ($("money").textContent !== String(me.money)) {
      $("money").textContent = me.money;
      $("bag-btn").classList.remove("changed"); void $("bag-btn").offsetWidth; $("bag-btn").classList.add("changed");
    }
    $("bag-count").textContent = n;
    $("auto-toggle").checked = me.auto !== false;
    if (!infoCard.hidden && info.dataset.view === "bag" && info.querySelector(".bag")) drawBag();
  }
  let giveTo = null;
  function showBag(who = null) {
    giveTo = who; selectedLoc = null; selectedNpc = null;
    drawBag();
    infoCard.hidden = false;
  }
  // who is with you to give something to: the one you picked, else whoever is here
  function someoneHere() {
    const mine = people.__player, near = nearbyNpcs();
    return Object.values(people).filter((o) => !o.isPlayer && o.anim !== "sleep" &&
      (near.includes(o.id) || (o.location_id === mine?.location_id && !mine.away && !o.path.length))).map((o) => o.id);
  }
  function drawBag() {
    const here = someoneHere(), to = giveTo && here.includes(giveTo) ? giveTo : here[0];
    const n = (me.bag || []).reduce((s, i) => s + i.count, 0), key = JSON.stringify([me.bag, me.money, to, here, tied()]);
    info.dataset.view = "bag";
    if (info.querySelector(".bag")?.dataset.key === key) return;
    info.innerHTML = `<h2 class="h5 pe-4">🎒 Backpack <small class="text-muted">${n}/${me.bag_size}</small></h2>
      <p class="small mb-2">🪙 <b>${me.money}</b> coins</p>
      <div class="bag">${(me.bag || []).map((i) => `<div class="bag-item"><span class="bag-icon">${i.icon}</span>
        <span class="bag-name"><b>${esc(i.name)}</b>${i.count > 1 ? ` ×${i.count}` : ""}<small>${esc(itemFx(i))}</small></span>
        ${i.use ? `<button class="btn btn-sm btn-warning" data-use="${esc(i.id)}" ${tied() ? "disabled" : ""}>${useWord(i)}</button>` : ""}
        <button class="btn btn-sm btn-outline-secondary" data-give="${esc(i.name)}" ${to && !tied() ? "" : "disabled"} title="${to ? "" : "Nobody is here"}">Give</button></div>`).join("") ||
        '<p class="small text-muted">Empty. Buy things in the shops, or ask someone nicely.</p>'}</div>
      ${here.length ? `<label class="small mt-2">Give to <select class="form-select form-select-sm d-inline-block w-auto" id="give-who">${here.map((id) =>
        `<option value="${esc(id)}" ${id === to ? "selected" : ""}>${esc(people[id].name)}</option>`).join("")}</select></label>` : ""}
      <p class="small text-muted mt-2 mb-0">Earn coins with "Work a shift" in the shops, on the farm or in the workshop.</p>`;
    info.querySelector(".bag").dataset.key = key;
    info.querySelectorAll("[data-use]").forEach((b) => { b.onclick = () => useItem(b.dataset.use); });
    info.querySelectorAll("[data-give]").forEach((b) => { b.onclick = () => {
      const who = $("give-who").value;
      $("chat-mode").value === "god" && setMode("me");
      $("chat-input").value = `I give ${people[who].name} the ${b.dataset.give}`;
      giveTarget = who;
      $("chat-form").requestSubmit();
    }; });
    if ($("give-who")) $("give-who").onchange = () => { giveTo = $("give-who").value; };
  }
  let giveTarget = null;
  new ResizeObserver(([e]) => $("game").style.setProperty("--bar", e.target.offsetTop + e.target.offsetHeight + 8 + "px")).observe($("bag-btn").closest(".hud"));
  $("bag-btn").onclick = () => { if (!infoCard.hidden && info.querySelector(".bag")) infoCard.hidden = true; else showBag(); };
  // something new in the backpack: say so, and food can be eaten right away
  function gotThings(list) {
    for (const i of list || []) {
      const a = document.createElement("div");
      a.className = "alert alert-success py-2 px-3 mb-2 shadow-sm got";
      a.innerHTML = `${i.icon} <b>${esc(i.name)}</b> is in your backpack.${i.use === "eat" ? ` <button type="button" class="btn btn-sm btn-warning ms-2">${useWord(i)} it now</button>` : ""}`;
      a.querySelector("button")?.addEventListener("click", () => { a.remove(); useItem(i.id); });
      $("toast-zone").appendChild(a);
      setTimeout(() => a.remove(), 8000);
    }
  }
  $("auto-toggle").onchange = async (e) => {
    const r = await api("POST", "/api/player/auto", { on: e.target.checked });
    if (r.ok) { me.auto = r.data.auto; applyBusy(r.data.busy); }
  };

  async function toggleVisible(loc) {
    const r = await api("PATCH", `/api/map/objects/${encodeURIComponent(loc.id)}`, { visible: !loc.visible });
    if (!r.ok) return addLocalLog("error", r.data?.error?.message || "Change failed");
    Object.assign(loc, r.data.object);
    drawBuildings(); drawLamps(); drawTrees();
    showLocation(loc);
  }

  // ---- game over: your character died
  const CAUSE = { hunger: "of hunger", exhaustion: "of exhaustion", illness: "of illness", despair: "of a broken heart (too unhappy for too long)" };
  function showGameOver(g) {
    if (me) me.game_over = g || null;
    const box = $("game-over");
    if (!g) { box.hidden = true; return; }
    cards.close(false);
    document.body.classList.add("dead");
    if (!box.hidden || me.at_grave) return;
    $("game-over-name").textContent = me.display_name === "Guest" ? "You" : me.display_name;
    $("game-over-day").textContent = `Day 1 – Day ${g.day}`;
    $("see-grave").hidden = me.display_name === "Guest";
    $("game-over-text").textContent =
      `${me.display_name === "Guest" ? "You" : me.display_name} died ${CAUSE[g.cause] || ""} on Day ${g.day} at ${g.time}. ` +
      `You lived ${g.days_lived} day${g.days_lived === 1 ? "" : "s"}.`;
    box.hidden = false;
    $("new-game").focus();
  }
  // your funeral: the town at your graveside, saying what they really remember of you
  $("see-grave").onclick = async () => {
    $("see-grave").disabled = true;
    const r = await api("POST", "/api/farewell").catch(() => null);
    $("see-grave").disabled = false;
    if (!r?.ok || !r.data.venue) return toast(r?.data?.error?.message || "Could not go there, try again", "warning");
    me.at_grave = true;
    if (funeralRun.__player === "done") { funeralRun.__player = undefined; laid.__player = []; }      // seen already: once more, from the start
    setClock(r.data.clock);                            // by day, and time is running: that is when they come
    $("game-over").hidden = true;
    if (room.loc) closeRoom(false);
    await reloadMap();
    await openRoom(locById[r.data.venue]);
  };
  $("new-game").onclick = async () => {
    $("new-game").disabled = true;
    const r = await api("POST", "/api/new_game");
    if (r.ok) location.reload();
    else { $("new-game").disabled = false; toast("Could not start a new game, try again", "warning"); }
  };

  // ---- busy: one thing at a time, and each thing takes game time
  function applyBusy(b) {
    const was = me.busy;
    me.busy = b || null;
    if (b) cards.close();                                 // off doing something else: up from the card table
    const chip = $("busy-chip");
    chip.hidden = !me.busy;
    if (me.busy) {
      const done = 1 - me.busy.minutes_left / Math.max(1, me.busy.minutes);
      const mate = people[me.busy.with]?.name;
      chip.innerHTML = `${me.busy.icon} ${esc(me.busy.label)}${mate ? ` with ${esc(mate)}` : ""} · until ${esc(me.busy.until)}` +
        (me.busy.auto ? ` <em title="${esc(me.busy.why || "")}. You did nothing for a while, so your character looks after themselves. Do anything to take over.">on their own</em>` : "") + (me.busy.function === "pass_out" ? "" : ` <button type="button" class="busy-stop" id="busy-stop" title="Stop now: you keep the part you did">Stop</button>`) +
        `<i style="width:${Math.round(done * 100)}%"></i>`;
      const stop = $("busy-stop");
      if (stop) stop.onclick = stopBusy;
      chip.title = `Busy at ${locName(me.busy.location_id)}. Speed up time to finish sooner.`;
    }
    people.__player?.el.classList.toggle("passed-out", me.busy?.function === "pass_out");
    document.querySelectorAll(".fn-btn[data-ok]").forEach((btn) => { btn.disabled = tied(); });
    // god mode doesn't wait for you: you being busy only holds up your own box
    const asGod = $("chat-mode").value === "god";
    $("chat-send").disabled = sending || (hushed() && !asGod);
    if (!asGod) $("chat-input").placeholder = hushed() ? `Busy until ${me.busy.until}...`
      : tied() ? `Talk to ${people[me.busy.with]?.name || "them"} while you are at it...`
      : "Say or do something as yourself... e.g. Morning Alice! I brought you maple syrup";
    if (selectedNpc) { const t = $("talk-to"); if (t) t.dataset.state = ""; updateTalk(); }
    if (was && !me.busy && !was.auto) showFinished();      // (what they did on their own comes with the news)
    const fh = people.__player?.el.querySelector(".fest-hold");      // eating out on the street: you see what
    if (fh) fh.textContent = me.busy?.item ? me.busy.icon : "";
    if (me.busy?.function === "pass_out" && was?.function !== "pass_out") {
      showFinished();                                  // the line about it
      toast("You passed out from exhaustion. Go to bed before your energy runs out.", "warning");
    }
    syncPlayerAction();
  }
  // you touch the keys while they do something on their own: they stop, you are in charge
  let takingOver = false;
  async function takeOver() {
    if (takingOver) return;
    takingOver = true;
    try { await stopBusy(); } finally { takingOver = false; }
  }
  async function stopBusy() {
    const r = await api("POST", "/api/player/stop");
    if (!r.ok) { me.busy = null; return refreshPeople(); }      // over already
    showBelongings(r.data);
    me.busy = null;                                       // the server's line about it is in the answer
    appendLogs(r.data.log);
    me.needs = r.data.needs; renderNeeds(me.needs);
    applyBusy(null);
    drawRoomButtons();
  }
  async function showFinished() {          // the "You helped in the fields..." line the server wrote
    const r = await api("GET", "/api/logs?limit=1");
    if (r.ok && r.data.entries.length) appendLogs(r.data.entries);
  }

  // walkIn: an action that happens inside (going somewhere, using a place) takes you in;
  // a chat or a gift out on the street leaves you standing where you are
  function applyPlayerChange(p, walkIn = true) {
    if (p.needs) { me.needs = p.needs; renderNeeds(p.needs); }
    showBelongings(p);
    if ("busy" in p) applyBusy(p.busy);
    const o = people.__player;
    if (!o) return;
    if (p.location_id !== o.location_id || (!o.inside && walkIn)) {
      o.free = false; o.away = false;
      if (room.loc && room.loc.id !== p.location_id) closeRoom(false);
    }
    o.location_id = p.location_id;
    layout();
  }

  // ================================================================ log panel
  const logList = $("log-list"), logBody = $("log-body"), logPanel = $("log-panel");
  let oldestId = null;
  const TYPE_LABEL = { player_command: "You", npc_reply: "", action: "·", system: "Info", error: "!", god_command: "God", god: "⚡", npc_chat: "💬" };

  function logItem(e) {
    const li = document.createElement("li");
    li.className = "log-" + e.type;
    li.dataset.id = e.id || "";
    li.innerHTML = `<span class="log-time">${esc(e.game_time || "")}</span>` +
      (TYPE_LABEL[e.type] ? `<span class="log-tag">${esc(TYPE_LABEL[e.type])}</span>` : "") +
      `<span class="log-text">${esc(e.text)}</span>`;
    return li;
  }
  function appendLogs(entries) {           // entries oldest -> newest
    const stick = logBody.scrollTop + logBody.clientHeight >= logBody.scrollHeight - 20;
    for (const e of entries) logList.appendChild(logItem(e));
    if (stick) logBody.scrollTop = logBody.scrollHeight;
    updateCount();
  }
  function addLocalLog(type, text) { advanceClock(); appendLogs([{ type, text, game_time: fmt(clockMin) }]); }
  function updateCount() { $("log-count").textContent = logList.children.length ? `(${logList.children.length})` : ""; }

  async function loadLogs(before) {
    const r = await api("GET", "/api/logs?limit=30" + (before ? `&before=${encodeURIComponent(before)}` : ""));
    if (!r.ok) return;
    const entries = r.data.entries.slice().reverse();   // API gives newest first
    if (before) {
      const h = logBody.scrollHeight;
      for (const e of entries.slice().reverse()) logList.insertBefore(logItem(e), logList.firstChild);
      logBody.scrollTop += logBody.scrollHeight - h;
      updateCount();
    } else {
      appendLogs(entries);
      logBody.scrollTop = logBody.scrollHeight;
    }
    oldestId = r.data.next_before;
    $("log-more").hidden = !oldestId;
  }
  $("log-more").onclick = () => oldestId && loadLogs(oldestId);

  function setLogOpen(open) {
    logPanel.classList.toggle("collapsed", !open);
    $("log-toggle").setAttribute("aria-expanded", String(open));
    localStorage.setItem("logOpen", open ? "1" : "0");
    if (open) logBody.scrollTop = logBody.scrollHeight;
  }
  $("log-toggle").onclick = () => setLogOpen(logPanel.classList.contains("collapsed"));
  setLogOpen(localStorage.getItem("logOpen") !== "0");

  // ================================================================ chat box
  var sending = false;                               // an answer is on its way: one message at a time
  const form = $("chat-form"), input = $("chat-input"), sendBtn = $("chat-send");
  const uuid = () => (crypto.randomUUID ? crypto.randomUUID()
    : "m-" + Date.now().toString(36) + Math.random().toString(36).slice(2));

  // ---- your own AI: paste a key, test it, save it in this browser (never on our server)
  (() => {
    const btn = $("chat-ai"), modalEl = $("ai-modal");
    if (!btn || !modalEl) return;
    const WHERE = {
      gemini: 'Get a free key at <a href="https://aistudio.google.com/apikey" target="_blank" rel="noopener">aistudio.google.com/apikey</a>.',
      claude: 'Get a key at <a href="https://platform.claude.com/settings/keys" target="_blank" rel="noopener">platform.claude.com</a>.',
    };
    const NOW = { own: "Now: <b>your own AI</b> talks for the townspeople.",
      shared: "Now: <b>the town's own AI</b> (the town pays for it).", rules: "Now: <b>simple ready-made lines</b> (no AI)." };
    const prov = $("ai-provider"), keyBox = $("ai-key"), out = $("ai-result");
    const show = () => {
      const ai = me?.ai || "rules";
      btn.dataset.ai = ai;
      btn.title = ai === "rules" ? "Use your own AI for smarter townspeople" : "AI settings";
      $("ai-now").innerHTML = NOW[ai] || NOW.rules;
      $("ai-where").innerHTML = WHERE[prov.value];
    };
    window.addEventListener("ai-town-me", show);
    prov.onchange = show;
    btn.onclick = () => {
      prov.value = localStorage.getItem(AI_PROV) || "gemini";
      keyBox.value = localStorage.getItem(AI_KEY) || "";
      out.textContent = ""; show();
      bootstrap.Modal.getOrCreateInstance(modalEl).show();
    };
    const tryKey = async () => {
      const key = keyBox.value.trim();
      if (!key) { out.textContent = "Paste a key first."; return false; }
      out.textContent = "Testing...";
      const r = await fetch("/api/ai/check", { method: "POST", credentials: "same-origin",
        headers: { "X-AI-Key": key, "X-AI-Provider": prov.value } }).then((x) => x.json()).catch(() => null);
      out.innerHTML = r?.ok ? '<span class="text-success">It works.</span>'
        : `<span class="text-danger">It did not work: ${esc(r?.error || "no answer")}</span>`;
      return !!r?.ok;
    };
    $("ai-test").onclick = tryKey;
    $("ai-save").onclick = async () => {
      if (!(await tryKey())) return;
      localStorage.setItem(AI_KEY, keyBox.value.trim());
      localStorage.setItem(AI_PROV, prov.value);
      await refreshMe(); show();
      setTimeout(() => bootstrap.Modal.getOrCreateInstance(modalEl).hide(), 600);
    };
    $("ai-remove").onclick = async () => {
      localStorage.removeItem(AI_KEY); localStorage.removeItem(AI_PROV);
      keyBox.value = ""; out.textContent = "Removed. The townspeople use ready-made lines again.";
      await refreshMe(); show();
    };
  })();

  // ---- speak instead of typing: the browser turns your voice into text in the box (Chrome and
  // Edge; free, nothing is sent to our server). You read it over, then press Enter or Send.
  (() => {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition, mic = $("chat-mic");
    if (!SR || !mic) return;
    mic.hidden = false;
    // It keeps listening through your pauses. The browser ends a take by itself now and then, so a new one
    // is started where the last one stopped, until you have been quiet for QUIET, or click, type or send.
    const QUIET = 5000;
    let rec = null, on = false, before = "", timer = 0;
    const cjk = /[\u3000-\u9fff\uff00-\uffef]$/;
    const stop = () => {
      on = false; clearTimeout(timer);
      mic.classList.remove("listening");
      const r = rec; rec = null; r?.abort();
    };
    const heard = () => { clearTimeout(timer); timer = setTimeout(() => { stop(); input.focus(); }, QUIET); };
    function listen() {
      const r = rec = new SR();
      r.lang = navigator.language?.startsWith("zh") ? "zh-CN" : (navigator.language || "en-US");
      r.interimResults = true;
      r.continuous = true;
      before = input.value && !cjk.test(input.value) ? input.value.replace(/\s*$/, " ") : input.value;
      r.onresult = (e) => {
        if (r !== rec) return;                         // a late word after you sent it
        heard();
        const text = [...e.results].map((x) => x[0].transcript).join("");
        input.value = (before + text).slice(0, 500);
        if ($("chat-mode").value !== "god") holdUp(nearbyNpcs(), QUIET + 4000);   // they wait to hear you
      };
      r.onerror = (e) => {
        if (r !== rec || e.error === "aborted" || e.error === "no-speech") return;   // only a pause
        stop();
        if (e.error === "not-allowed" || e.error === "service-not-allowed")
          toast("Allow the microphone for this page to speak instead of typing.", "warning");
        else toast(`Voice input stopped (${e.error}).`, "warning");
      };
      r.onend = () => { if (r === rec) setTimeout(() => { if (on && r === rec) listen(); }, 150); };
      r.start();
    }
    mic.onclick = () => {
      if (on) { stop(); return input.focus(); }
      on = true;
      mic.classList.add("listening");
      heard(); listen();
    };
    form.addEventListener("submit", stop);
    input.addEventListener("input", stop);             // you type on yourself
  })();

  // typing with people right next to you: they wait to hear what you say
  input.addEventListener("input", () => {
    if (!input.value.trim()) spokenTo = null; else spokenTo ??= besideYou()[0] || null;
  });
  input.addEventListener("input", () => { if ($("chat-mode").value !== "god") holdUp(nearbyNpcs(), 10000); });

  // ---- the same box, typed as god: kill or revive people, collapse or put up buildings, grow
  // roads out to the left or right, bring new people. It changes your own saved world only.
  const modeSel = $("chat-mode");
  const PLACEHOLDER = { me: "Say or do something as yourself... e.g. Morning Alice! I brought you maple syrup",
    god: "As god... e.g. The library collapses · Grow a road to the left and build 3 houses · A barber named Lily moves in" };
  function setMode(mode) {
    if (mode === "god" && me?.guest) {
      modeSel.value = "me";
      $("login-modal-reason").textContent = "God mode changes your own saved world, so it needs an account. Log in first.";
      return bootstrap.Modal.getOrCreateInstance($("login-modal")).show();
    }
    modeSel.value = mode;
    form.classList.toggle("god", mode === "god");
    input.placeholder = PLACEHOLDER[mode];
    sendBtn.textContent = mode === "god" ? "⚡ Do it" : "Send";
    applyBusy(me.busy);                               // the busy lock is for your own box only
  }
  modeSel.addEventListener("change", () => { setMode(modeSel.value); input.focus(); });
  // after a god command: look at what it made (new roads and buildings), unless you are in a room
  async function showWhatIsNew(reload) {
    const ids = () => new Set([...(mapData.roads || []).filter((r) => r.added), ...mapData.locations.filter((l) => l.added)].map((x) => x.id));
    const before = ids(), known = new Set(Object.keys(mapData.junctions || {}));
    await reload();
    if (room.loc) return;
    const pts = [];
    for (const r of mapData.roads || []) if (r.added && !before.has(r.id)) pts.push(...r.path);
    for (const l of mapData.locations) if (l.added && !before.has(l.id)) pts.push([l.x, l.y], [l.x + l.width, l.y + l.height]);
    if (!pts.length) return;
    // more than fits in the window: the last thing that was made, not the middle of it all
    const room4 = (ps, i, size) => Math.max(...ps.map((p) => p[i])) - Math.min(...ps.map((p) => p[i])) < size / coverScale();
    if (!room4(pts, 0, viewport.clientWidth) || !room4(pts, 1, viewport.clientHeight)) {
      const l = mapData.locations.filter((l) => l.added && !before.has(l.id)).pop();
      const j = Object.entries(mapData.junctions || {}).filter(([k]) => !known.has(k)).map(([, p]) => p).pop();
      if (l || j) return centerOn(l ? l.x + l.width / 2 : j.x, l ? l.y + l.height / 2 : j.y, coverScale());
    }
    const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
    const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    const s = Math.min(1, viewport.clientWidth / (x1 - x0 + 300), viewport.clientHeight / (y1 - y0 + 300));
    centerOn((x0 + x1) / 2, (y0 + y1) / 2, s);
  }
  async function sendGod(text) {
    sendBtn.disabled = sending = true;
    let r;
    try { r = await api("POST", "/api/god", { text }); } catch (_) { r = { ok: false, status: 0, data: null }; }
    sendBtn.disabled = sending = false;
    if (r.ok) {
      input.value = "";
      appendLogs(r.data.log);
      setLogOpen(true);
      if (r.data.changed) await showWhatIsNew(reloadMap);
    } else if (r.status === 401) {
      bootstrap.Modal.getOrCreateInstance($("login-modal")).show();
    } else {
      addLocalLog("error", r.data?.error?.message || `God mode failed (${r.status || "network error"})`);
    }
    input.focus();
  }

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text || sendBtn.disabled) return;
    if (modeSel.value === "god") return sendGod(text);
    const near = nearbyNpcs();
    const body = { text, client_msg_id: uuid(), nearby: near };
    // the person whose card is open, when they are with you, is who you are talking to (unless you name someone)
    const sel = selectedNpc && people[selectedNpc], mine = people.__player;
    if (sel && !infoCard.hidden && (near.includes(selectedNpc) || (sel.location_id === mine?.location_id && !mine.away))) body.target_id = selectedNpc;
    if (giveTarget) body.target_id = giveTarget;
    if (wouldInterrupt(text, body.target_id)) return dontInterrupt(text);      // (what you wrote stays in the box)
    giveTarget = null;
    if (talkers.length) body.talking = talkers;
    const beside = besideYou();
    if (room.loc) Object.assign(body, { beside, doing: seenDoing() });
    spokenTo = null;
    holdUp(near, 12000);                              // they stop and listen (and reply) before walking on
    sendBtn.disabled = sending = true;
    const sentFrom = mine?.location_id;
    const low = text.toLowerCase(), named = Object.values(people).find((o) => !o.isPlayer && o.name && low.includes(o.name.toLowerCase()));
    const asked = named ? (named.id === body.target_id || beside.includes(named.id) || near.includes(named.id) ? named.id : null)
      : body.target_id || (near.length === 1 ? near[0] : beside[0]);
    if (asked) say(asked, "…");                       // heard you, thinking
    input.value = "";                                 // you can already write the next thing
    sendBtn.textContent = "⏳";
    let r;
    try {
      r = await api("POST", "/api/messages", body);
    } catch (_) {
      // network hiccup: retry once with the SAME client_msg_id, the server won't run it twice
      try { r = await api("POST", "/api/messages", body); } catch (err) { r = { ok: false, status: 0, data: null }; }
    }
    sendBtn.disabled = sending = false;
    sendBtn.textContent = modeSel.value === "god" ? "⚡ Do it" : "Send";
    if (r.status !== 201 && !input.value) input.value = text;     // not said: it is still there to send again
    applyBusy(me.busy);

    if (r.status === 201) {
      const d = r.data, where = d.changes.player;
      // your words moved you nowhere, but you may have walked on since: you are where you are now
      if (where.location_id === sentFrom && people.__player) where.location_id = people.__player.location_id;
      appendLogs(d.log);
      const led = d.action?.type === "lead" && d.company && people[d.company.npc_id];
      if (led) {                                      // they go ahead, you after them
        led.lead = true; led.follow = false; led.location_id = d.changes.player.location_id;
        led.chatUntil = 0;
        if (people.__player) { people.__player.guide = led.id; people.__player.ledTo = led.location_id; led.path = []; }
      }
      applyPlayerChange(d.changes.player, ["move", "use", "lead", "buy"].includes(d.action?.type));
      drawRoomButtons();
      gotThings(d.got);
      for (const ch of d.changes.npcs) if (people[ch.id]) people[ch.id].mood = ch.mood;
      if (d.reply) say(d.reply.speaker_id, d.reply.text);
      playReplyGestures(d);
      if (d.invite_accepted) setTimeout(() => answerInvite("yes"), 1800);     // "yes, let's go", in your own words
      if (d.company) {                                // someone now walks with you / comes over / goes off
        const o = people[d.company.npc_id];
        if (o) o.follow = d.company.kind === "follow";
        refreshPeople();
      }
      if (me.guest) me.guest_messages_left = d.guest_messages_left;
      renderMe();
      if (me.guest && d.guest_messages_left === 0) addLocalLog("system", "You are out of guest messages. Log in to keep playing.");
    } else if (r.status === 401) {
      bootstrap.Modal.getOrCreateInstance($("login-modal")).show();
    } else if (r.data?.error?.code === "in_conversation") {
      dontInterrupt(text);
    } else {
      addLocalLog("error", r.data?.error?.message || `Could not send (${r.status || "network error"})`);
    }
    input.focus();
  });


  // flash messages (e.g. after login) fade out
  setTimeout(() => $("toast-zone").querySelectorAll(".alert").forEach((a) => a.remove()), 4000);

  // ================================================================ start
  (async function start() {
    const [m, mp] = await Promise.all([api("GET", "/api/me"), api("GET", "/api/map")]);
    if (!m.ok || !mp.ok) { status.textContent = "Failed to load, please refresh"; return; }
    me = m.data; mapData = mp.data;
    renderMe();
    renderNeeds(me.needs);
    showBelongings(me);
    $("town-name").textContent = mapData.town.name;
    W = mapData.width; H = mapData.height;
    town = document.createElement("div");
    town.className = "town";
    Object.assign(town.style, { width: W + "px", height: H + "px" });
    if (mapData.background_url) town.style.backgroundImage = `url("${mapData.background_url}")`;
    map.appendChild(town);
    openLand();
    layLand();
    fit();
    buildNav();
    buildBlockers();
    drawWater();
    drawAddedRoads();
    drawDistrictsAndLots();
    drawBuildings(); drawLamps(); drawTrees();
    drawGraves();
    await refreshPeople();
    if (!clockSpeed) {                                 // the page was closed at the card table: up from it, time runs again
      const r = await api("POST", "/api/cards", { action: "leave" });
      if (r.ok && r.data.clock) { showBelongings(r.data); setClock(r.data.clock); }
    }
    await loadLogs();
    const mine = people.__player;
    if (mine) {
      centerOn(mine.x, mine.y - SPRITE_H / 2, coverScale());     // the smallest zoom: you can only zoom in
      const here = locById[mine.location_id];
      if (here && here.indoor !== false && shut[here.id] && !me.busy) {   // closed since: you stand at its door
        Object.assign(mine, outside(here, 20), { free: true, away: false });
        setInside(mine, false);
        place(mine);
      } else if (here && here.indoor !== false) { mine.free = true; openRoom(here); }   // you start indoors
      else if (here?.interior_url && !here.ruined) { mine.free = true; openRoom(here); }              // or in the park, the cemetery...
    }
    if (preview.get("seats")) seatPreview(preview.get("seats"));
    requestAnimationFrame(tick);
    requestAnimationFrame(drawSky);
    // NPCs follow their schedule as game time passes. Ask about every 10 game minutes
    // (the length of one NPC step), so at 20x they move and get things done 20x faster too.
    (async function poll() {
      await refreshPeople();
      setTimeout(poll, clockSpeed > 0 ? Math.min(3000, Math.max(500, 10000 / clockSpeed)) : 3000);
    })();
    status.textContent = `${mapData.locations.length} places · ${Object.keys(people).length - 1} residents`;
    if (!me.guest) addLocalLog("system", me.saved_at
      ? `Welcome back. Your world is loaded: Day ${me.game_day}, ${me.game_time}.`
      : `This is your own town. Nobody else can change it. Day ${me.game_day}, ${me.game_time}.`);
    if (me.guest) addLocalLog("system", `You are a guest. You can send ${me.guest_messages_left} messages to try it out.`);
  })();
})();

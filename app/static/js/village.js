// Fetch the world from the backend and draw it.
// Every picture is loaded from the URL stored in the database.
(async function () {
  const map = document.getElementById("map");
  const wrap = map.parentElement;
  const status = document.getElementById("map-status");
  const info = document.getElementById("info");
  const clock = document.getElementById("clock");
  const clockLabel = document.getElementById("clock-label");

  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  let world;
  try {
    const res = await fetch("/api/world");
    if (!res.ok) throw new Error("HTTP " + res.status);
    world = await res.json();
  } catch (e) {
    status.textContent = "地图加载失败：" + e.message;
    return;
  }

  const W = world.map.width || 2000, H = world.map.height || 1300;
  map.style.width = W + "px";
  map.style.height = H + "px";
  if (world.map.background_url) map.style.backgroundImage = `url("${world.map.background_url}")`;
  document.getElementById("town-name").textContent = world.map.town_name || "AI 小镇";

  function fit() {
    const scale = Math.min(1, wrap.clientWidth / W);
    map.style.transform = `scale(${scale})`;
    wrap.style.height = H * scale + "px";
  }
  window.addEventListener("resize", fit);
  fit();

  const locById = Object.fromEntries(world.locations.map((l) => [l.id, l]));
  const locName = (id) => locById[id]?.name ?? id;

  // ---- buildings
  for (const loc of world.locations) {
    const el = document.createElement("button");
    el.type = "button";
    el.className = "map-item location";
    Object.assign(el.style, { left: loc.x + "px", top: loc.y + "px", width: loc.width + "px", height: loc.height + "px" });
    el.innerHTML = `<img src="${esc(loc.image_url)}" alt=""><span class="label">${esc(loc.name)}</span>`;
    el.addEventListener("click", () => showLocation(loc));
    map.appendChild(el);
  }

  // ---- people
  const SPRITE_W = 48, SPRITE_H = 72;
  const people = world.npcs.map((n) => ({ ...n, kind: "npc" }));
  people.push({ id: "__player", name: world.player.display_name + "（你）", kind: "player",
                avatar_url: world.map.player_avatar_url, current_location: world.player.current_location, schedule: [] });

  for (const p of people) {
    const el = document.createElement("button");
    el.type = "button";
    el.className = "map-item npc" + (p.kind === "player" ? " player" : "");
    el.innerHTML = `<img src="${esc(p.avatar_url)}" alt=""><span class="label">${esc(p.name)}</span>`;
    el.addEventListener("click", () => (p.kind === "player" ? showPlayer() : showNpc(p)));
    map.appendChild(el);
    p.el = el;
  }

  function whereAt(p, hhmm) {
    if (hhmm === null || !p.schedule?.length) return p.current_location;
    let loc = p.schedule[p.schedule.length - 1].location;      // still there from yesterday
    for (const s of p.schedule) if (s.time <= hhmm) loc = s.location;
    return loc;
  }
  function activityAt(p, hhmm) {
    if (!p.schedule?.length) return "";
    let act = p.schedule[p.schedule.length - 1].activity;
    for (const s of p.schedule) if (hhmm === null || s.time <= hhmm) { act = s.activity; if (hhmm === null) break; }
    return act;
  }

  // People stand on the path in front of the door, side by side.
  function placeAll(hhmm) {
    const count = {};
    for (const p of people) {
      p.at = whereAt(p, hhmm);
      const loc = locById[p.at];
      if (!loc) continue;
      const i = (count[p.at] = (count[p.at] || 0) + 1) - 1;
      const doorX = loc.x + loc.width / 2, doorY = loc.y + loc.height;
      const side = i % 2 === 0 ? 1 : -1, step = Math.floor(i / 2);
      const x = loc.type === "plaza" ? loc.x + 10 + i * 34 : doorX + side * (16 + step * 40) - (side < 0 ? SPRITE_W : 0);
      const y = loc.type === "plaza" ? loc.y + loc.height - SPRITE_H / 2 : doorY - SPRITE_H + 22;
      p.el.style.left = x + "px";
      p.el.style.top = y + "px";
    }
  }

  // ---- info panel
  function showLocation(loc) {
    const here = people.filter((p) => p.at === loc.id).map((p) => p.name);
    const residents = world.npcs.filter((n) => n.home === loc.id).map((n) => n.name);
    info.innerHTML = `<h2 class="h5">${esc(loc.name)}</h2>
      <p>${esc(loc.description)}</p>
      <p class="small mb-1"><b>现在在这里：</b>${esc(here.join("、") || "没有人")}</p>
      ${residents.length ? `<p class="small mb-0"><b>住在这里：</b>${esc(residents.join("、"))}</p>` : ""}`;
  }

  function showNpc(n) {
    const now = currentTime();
    const rows = n.schedule.map((s) => {
      const active = whereAt(n, now) === s.location && activityAt(n, now) === s.activity;
      return `<li class="${active ? "fw-semibold text-primary" : ""}">${esc(s.time)} ${esc(locName(s.location))} · ${esc(s.activity)}</li>`;
    }).join("");
    info.innerHTML = `<div class="d-flex gap-3 align-items-start">
        <img class="portrait" src="${esc(n.avatar_url)}" alt="">
        <div><h2 class="h5 mb-0">${esc(n.name)}</h2>
          <div class="small text-muted">${esc(n.occupation)} · 住在${esc(locName(n.home))} · 心情 ${n.mood}</div>
          <div class="mt-1">${(n.traits || []).map((t) => `<span class="badge text-bg-light border me-1">${esc(t)}</span>`).join("")}</div>
        </div></div>
      <p class="small mt-2 mb-1">${esc(n.backstory)}</p>
      <p class="small mb-1"><b>喜欢：</b>${esc((n.likes || []).join("、"))}　<b>讨厌：</b>${esc((n.dislikes || []).join("、"))}</p>
      <p class="small mb-1"><b>说话风格：</b>${esc(n.speech_style)}</p>
      <p class="small mb-1"><b>今天的日程：</b></p><ul class="small schedule mb-0">${rows}</ul>`;
  }

  function showPlayer() {
    info.innerHTML = `<h2 class="h5">${esc(world.player.display_name)}</h2>
      <p class="small mb-1">${esc(world.map.town_background || "")}</p>
      <p class="small mb-0 text-muted">下一阶段：走到 NPC 身边和他们对话。</p>`;
  }

  // ---- clock: drag to watch NPCs follow their schedules
  const fmt = (m) => `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
  let clockUsed = false;
  const currentTime = () => (clockUsed ? fmt(+clock.value) : null);
  clock.addEventListener("input", () => {
    clockUsed = true;
    clockLabel.textContent = fmt(+clock.value);
    placeAll(fmt(+clock.value));
  });

  placeAll(null);
  showPlayer();
  status.textContent = `已加载 ${world.locations.length} 个地点、${world.npcs.length} 个 NPC。拖动时间滑块，看 NPC 按日程移动。`;
})();

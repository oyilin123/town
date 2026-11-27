// Fetch the world from the backend and draw it.
// Every picture is loaded from the URL stored in the database.
(async function () {
  const map = document.getElementById("map");
  const status = document.getElementById("map-status");
  const infoTitle = document.getElementById("info-title");
  const infoBody = document.getElementById("info-body");

  function showInfo(title, body) {
    infoTitle.textContent = title;
    infoBody.textContent = body;
  }

  function makeItem(cls, imgUrl, label, x, y, width, onClick) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "map-item " + cls;
    btn.style.left = x + "px";
    btn.style.top = y + "px";
    if (width) btn.style.width = width + "px";
    const img = document.createElement("img");
    img.src = imgUrl;
    img.alt = label;
    const span = document.createElement("span");
    span.className = "label";
    span.textContent = label;
    btn.append(img, span);
    btn.addEventListener("click", onClick);
    map.appendChild(btn);
    return btn;
  }

  // Scale the fixed-size map to fit its container.
  function fit() {
    const scale = Math.min(1, map.parentElement.clientWidth / 960);
    map.style.transform = `scale(${scale})`;
    map.parentElement.style.height = 640 * scale + "px";
  }
  window.addEventListener("resize", fit);
  fit();

  let world;
  try {
    const res = await fetch("/api/world");
    if (!res.ok) throw new Error("HTTP " + res.status);
    world = await res.json();
  } catch (e) {
    status.textContent = "地图加载失败：" + e.message;
    return;
  }

  if (world.map.background_url) {
    map.style.backgroundImage = `url("${world.map.background_url}")`;
  }

  const locById = {};
  for (const loc of world.locations) {
    locById[loc.id] = loc;
    makeItem("location", loc.image_url, loc.name, loc.x, loc.y, loc.width,
      () => showInfo(loc.name, loc.description));
  }

  // Place NPCs next to the building they are in; spread several apart.
  const countAt = {};
  function spot(locId) {
    const loc = locById[locId];
    if (!loc) return { x: 20, y: 20 };
    const i = (countAt[locId] = (countAt[locId] || 0) + 1) - 1;
    return { x: loc.x + loc.width + i * 52, y: loc.y + loc.height / 2 - 10 };
  }

  for (const npc of world.npcs) {
    const p = spot(npc.current_location);
    const where = locById[npc.current_location]?.name ?? npc.current_location;
    makeItem("npc", npc.avatar_url, npc.name, p.x, p.y, null,
      () => showInfo(`${npc.name}（${npc.occupation}）`,
        `${npc.personality} 现在在：${where}。心情：${npc.mood}`));
  }

  const p = spot(world.player.current_location);
  makeItem("npc player", world.map.player_avatar_url || "", world.player.display_name + "（你）", p.x, p.y, null,
    () => showInfo(world.player.display_name, "这是你。下一阶段可以走到 NPC 身边和他们对话。"));

  status.textContent = `已加载 ${world.locations.length} 个地点、${world.npcs.length} 个 NPC。`;
})();

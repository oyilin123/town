/* The card table in the tavern: blackjack with the townspeople who are there.
   The server deals, plays the others and keeps the shoe (app/cards.py, POST /api/cards); it answers with
   what happened, step by step ("events"), and the table as it is afterwards. This page shows the steps
   one after another, then the table. Used by village.js: CardTable({ ... }).open(). */
window.CardTable = ({ api, toast, esc, box, people, others, coins, onChange, onSeats, onClose }) => {
  const SUIT = { S: "♠", H: "♥", D: "♦", C: "♣" };
  const MOVE = { hit: ["Hit", "Take one more card"], stand: ["Stand", "Keep what you have"],
    double: ["Double", "Double your bet, take exactly one card"], split: ["Split", "Make two hands of the pair, the same bet on each"] };
  const DONE = { win: "Wins", lose: "Loses", push: "Push", bust: "Bust", blackjack: "Blackjack!" };
  const SHORT = { win: "You win", lose: "You lose", push: "Push", bust: "Bust", blackjack: "Blackjack!" };
  const YOURS = { win: "You win", lose: "You lose", push: "Push: nobody wins", bust: "Bust: over 21", blackjack: "Blackjack!" };
  let table = null, open = false, running = false, skip = false, run = 0;
  let said = {}, acts = {}, line = "", bet = 2, fresh = "", turned = "";     // fresh = the card just dealt (it slides in), turned = turned over

  const wait = (ms) => new Promise((ok) => {
    const end = performance.now() + ms;
    const tick = () => (skip || performance.now() >= end ? ok() : setTimeout(tick, 30));
    tick();
  });
  const face = (id) => (id === "you" ? people.__player?.avatar : people[id]?.avatar) || "";
  const cardHTML = (c, key) => (c ? `<i class="pc${"HD".includes(c[1]) ? " red" : ""}${key === fresh ? " new" : key === turned ? " flip" : ""}"><b>${c[0] === "T" ? "<s>10</s>" : c[0]}</b><u>${SUIT[c[1]]}</u></i>`
    : `<i class="pc back${key === fresh ? " new" : ""}"></i>`);
  const plus = (n) => (n > 0 ? "+" + n : n < 0 ? "−" + -n : "±0");

  // You look across the table from your own chair: the dealer opposite, the others round the far side,
  // their forearms on the table and their cards on the cloth in front of them, yours in your left hand.
  // Drawn on an 800 x 540 stage that is scaled to the room.
  // Everybody has a sheet of six poses (scripts/make_card_poses.py); the figures stay on the stage and
  // change pose, only the cards and labels are drawn anew at every step.
  const PLACES = { 0: [], 1: [77], 2: [18, 82], 3: [10.5, 30, 80], 4: [10.5, 29.5, 70.5, 89.5] };
  let chairs = {};                                             // id -> x %: everybody keeps their chair; a free one stays empty until somebody takes it
  function seatThem(ids) {
    const all = Object.keys(chairs).length && Object.values(chairs).every((x) => x != null) ? PLACED_AT : PLACES[ids.length] || PLACES[4];
    const spare = (at) => at.filter((x) => !ids.some((id) => chairs[id] === x));
    if (ids.filter((id) => chairs[id] == null).length > spare(all).length) { chairs = {}; PLACED_AT = PLACES[ids.length] || PLACES[4]; }   // more people than chairs: move up
    else PLACED_AT = all;
    const free = spare(PLACED_AT);
    chairs = Object.fromEntries(ids.map((id) => [id, chairs[id] ?? free.shift()]));
  }
  let PLACED_AT = PLACES[4];
  const LEFT = { broke: "is out of coins and gets up.", sour: "has had enough of losing and gets up.", enough: "stops for tonight." };
  const LOOKERS = [40, 60, 20, 80];                            // in the gaps between the chairs
  const POSE = { wait: 0, think: 1, tap: 2, wave: 3, won: 4, lost: 5 };                      // someone playing
  const DEALING = { wait: 0, deal: 1, give: 2, turn: 3, pay: 4, shrug: 5 };                  // whoever deals
  const AS_PLAYER = { wait: 0, deal: 2, give: 2, turn: 1, pay: 4, shrug: 0 };                // a stand-in without a dealer's sheet
  const HANDS = { hold: 0, rest: 1, tap: 2, wave: 3, chips: 4, take: 5 };                    // your own
  const TABLE = 0.85;                                          // where the table's edge is on a sheet (TABLE in the script)
  const rim = (x) => 252 + 88 * (1 - Math.sqrt(1 - ((x * 8 - 400) / 570) ** 2));             // the far edge of the table at x %
  const sheets = {};                                           // name -> url, or null when there is none
  const assets = () => (people.__player?.avatar || "").replace(/[^/]*$/, "") + "cards/";
  // whose pictures they have: someone who moved in later (n_1) looks like a person of the library
  const looks = (id) => /([\w-]+)\.png/.exec(people[id]?.avatar || "")?.[1] || id;
  function sheet(name) {
    if (name in sheets) return sheets[name];
    sheets[name] = undefined;                                  // on its way
    const img = new Image(), url = `${assets()}${name}.webp`;
    img.onload = () => { sheets[name] = url; if (table) draw(); };
    img.onerror = () => { sheets[name] = null; if (table) draw(); };
    img.src = url;
    return undefined;
  }
  // change to a pose: the new one comes in over the old one, so nobody flickers
  function setPose(el, url, n) {
    const key = `${url}|${n}`;
    if (el.dataset.pose === key) return;
    // another pose off the same sheet: turn to it at once. Laid over each other, the old head shows behind the new one.
    const now = el.lastElementChild, same = now?.tagName === "I" && el.dataset.pose?.startsWith(`${url}|`);
    el.dataset.pose = key;
    if (same) { now.style.backgroundPositionX = `${n * 20}%`; return; }
    const i = document.createElement("i");
    i.style.backgroundImage = `url('${url}')`;
    i.style.backgroundPositionX = `${n * 20}%`;
    const old = [...el.children];
    el.append(i);
    setTimeout(() => { i.style.animation = "none"; old.forEach((o) => o.remove()); }, 170);   // (also where frames are slow to come)
  }
  const chips = (n) => (n ? `<span class="fp-chips">${"<i></i>".repeat(n >= 20 ? 6 : n >= 10 ? 5 : n >= 4 ? 3 : 2)}<b>${n}</b></span>` : "");
  let does = {}, dealing = "wait", hand = "rest", lookAt = null;   // id -> pose, the dealer's, your right hand's

  const SCENE = `<div class="fp"><div class="fp-stage"><div class="fp-people back"></div><div class="fp-table"></div>
      <svg class="fp-print" viewBox="0 0 800 90"><path id="fp-arc" d="M150 20 Q400 92 650 20" fill="none"/><text><textPath href="#fp-arc" startOffset="50%" text-anchor="middle">BLACKJACK PAYS 3 TO 2</textPath></text></svg>
      <div class="fp-people front"></div><div class="fp-cloth"></div>
      <div class="fp-mine"><div class="fp-hand left"></div><div class="fp-held"></div><div class="fp-hand left thumb"></div><div class="fp-hand right"></div></div></div></div>
    <div class="ct-bar"></div>`;

  function person(id, x, size, url, n, cls, ask, name) {
    const all = box.querySelector(`.fp-people.${cls === "looks" ? "back" : "front"}`);
    let el = walking?.el.dataset.id === id ? walking.el : all.querySelector(`[data-id="${CSS.escape(id)}"]`);
    if (!el) {
      el = document.createElement("button");
      el.type = "button"; el.dataset.id = id;
      el.innerHTML = '<span class="fp-pose"></span><q>?</q><span class="ct-say" hidden></span>';
      el.style.setProperty("--d", `${-(all.children.length * 1.3)}s`);
      all.append(el);
    }
    el.className = `fp-person ${cls} ${walking?.el === el ? walking.how : ""}`;
    el.style.cssText += `;left:${x}%;width:${size}px;height:${size}px;margin-left:${-size / 2}px;top:${(rim(x) + 3 - size * TABLE).toFixed(1)}px`;
    el.disabled = !ask;
    if (ask) { el.dataset.ask = id; el.title = `Ask ${name} what to do`; } else { delete el.dataset.ask; el.title = ""; }
    const pose = el.querySelector(".fp-pose");
    if (url) { pose.querySelector(".fp-bust")?.remove(); setPose(pose, url, n); }
    else if (url === null && !pose.querySelector("img")) pose.innerHTML = face(id) ? `<span class="fp-bust"><img src="${esc(face(id))}" alt=""></span>` : '<b class="fp-hat">🎩</b>';
    const say = el.querySelector(".ct-say");
    say.hidden = !said[id];
    if (say.textContent !== (said[id] || "")) say.textContent = said[id] || "";
    return el;
  }

  function draw() {
    if (!table) return;
    if (!box.querySelector(".fp-people")) box.innerHTML = SCENE;
    const $ = (q) => box.querySelector(q);
    const t = table, mine = !running && t.phase === "play" && t.turn != null, betting = !running && t.phase === "bet";
    const tag = (h, i) => (h.result ? `<em>${(h.who === "you" ? SHORT : DONE)[h.result]}${h.net ? " " + plus(h.net) : ""}</em>` : acts[i] ? `<em class="act">${acts[i]}</em>` : h.total > 21 ? "<em class='over'>Bust</em>" : "");
    const laid = (h, i) => `<div class="ct-hand ${h.result || ""}">
        <span class="ct-cards">${h.cards.map((c, k) => cardHTML(c, `${i}:${k}`)).join("")}</span>
        <span class="ct-sum">${h.cards.length ? `<b>${h.total}</b>` : ""}${chips(h.bet)}</span>${tag(h, i)}</div>`;
    const mood = (id) => { const r = t.hands.filter((h) => h.who === id && h.result); const n = r.reduce((x, h) => x + h.net, 0); return !r.length || r.length < t.hands.filter((h) => h.who === id).length ? "" : n > 0 ? "won" : n < 0 ? "lost" : ""; };
    const mates = t.seats.filter((s) => s.id !== "you"), you = t.seats.find((s) => s.id === "you"), look0 = new Set(t.gone || []);
    seatThem(mates.map((s) => s.id));
    const at = mates.map((s) => chairs[s.id]);
    const dealer = people[t.dealer_id], did = t.dealer_id || "house", yours = t.hands.map((h, i) => [h, i]).filter(([h]) => h.who === "you");

    // the people
    const here = new Set([did, ...mates.map((s) => s.id)]);
    for (const el of $(".fp-people.front").querySelectorAll(".fp-person")) if (!here.has(el.dataset.id)) el.remove();
    // the rest of the room: they stand behind and look on (four chairs, no more)
    const look = others().filter((id) => !here.has(id) && !look0.has(id) && people[id]).slice(0, 4);
    for (const el of $(".fp-people.back").querySelectorAll(".fp-person")) if (!look.includes(el.dataset.id) && el !== walking?.el) el.remove();
    look.forEach((id, k) => person(id, LOOKERS[k], 176, sheet(looks(id)), POSE.wait, "looks", false, people[id].name));
    const own = dealer ? sheet(looks(did) + "_deal") : null, spare = own === null && dealer ? sheet(looks(did)) : own;
    const over = t.phase === "bet" && !running && t.hands.length && t.dealer.cards.length > 1;
    const dp = over ? (t.hands.reduce((n, h) => n + (h.net || 0), 0) > 0 ? "shrug" : "wait") : dealing;
    person(did, 50, 226, own || spare, (own ? DEALING : AS_PLAYER)[dp], "dealer" + (dp === "deal" || dp === "give" ? " busy" : ""), false, dealer?.name);
    mates.forEach((s, k) => {
      const pose = look0.has(s.id) ? "wait" : does[s.id] || mood(s.id) || (lookAt === s.id ? "think" : "wait");
      person(s.id, at[k], 226, sheet(looks(s.id)), POSE[pose], `${at[k] < 25 ? "leftmost" : at[k] > 75 ? "rightmost" : ""} ${pose} ${said[s.id] ? "talks" : ""}`, mine, s.name);
    });

    // names, cards and chips on the cloth
    PLACED = Object.fromEntries(mates.map((s, k) => [s.id, at[k]]));
    const held = yours.find(([, i]) => i === t.turn) || yours[0], aside = yours.filter((y) => y !== held);
    $(".fp-cloth").innerHTML = `<div class="fp-name" style="left:50%;top:${rim(50) + 38}px"><b>${esc(dealer?.name || "The house")}</b> deals</div>
        <div class="fp-spot dealer" style="left:50%;top:${rim(50) + 62}px"><div class="ct-hand"><span class="ct-cards">${t.dealer.cards.map((c, k) => cardHTML(c, `d:${k}`)).join("")}</span>
          <span class="ct-sum">${t.dealer.total ? `<b>${t.dealer.total}</b>` : ""}</span></div></div>
        ${mates.map((s, k) => `<div class="fp-name" style="left:${at[k]}%;top:${rim(at[k]) + 36}px"><b>${esc(s.name)}</b>${t.hands_played ? ` <span class="${s.net > 0 ? "up" : s.net < 0 ? "down" : ""}">${plus(s.net)}</span>` : ""}${s.read ? `<small>${esc(s.read)}</small>` : ""}</div>
          <div class="fp-spot" style="left:${at[k]}%;top:${rim(at[k]) + 74}px">${t.hands.map((h, i) => (h.who === s.id ? laid(h, i) : "")).join("")}</div>`).join("")}
        ${aside.length ? `<div class="fp-spot aside">${aside.map(([h, i]) => laid(h, i)).join("")}</div>` : ""}
        <div class="ct-shoe" title="Cards left before the shoe is empty; it is shuffled when about 40 are left"><i class="pc back"></i><i class="pc back"></i><small>${t.left} left</small></div>
        ${t.hands_played ? `<div class="fp-you">You <span class="${you.net > 0 ? "up" : you.net < 0 ? "down" : ""}">${plus(you.net)}</span></div>` : ""}`;

    // your own hands
    const n = held?.[0].cards.length || 0;
    $(".fp-mine").classList.toggle("empty", !n);
    $(".fp-held").className = `fp-held ${held?.[0].result || ""}`;
    $(".fp-held").innerHTML = held && n ? `<span class="fp-cards">${held[0].cards.map((c, k) => cardHTML(c, `${held[1]}:${k}`).replace("<i class", `<i style="--r:${(14 - (n - 1 - k) * Math.min(23, 58 / n)).toFixed(1)}deg" class`)).join("")}</span>
        <span class="fp-info"><b>${held[0].total}</b>${chips(held[0].bet)}</span>${tag(held[0], held[1])}` : "";
    const hs = sheet("hands");
    if (hs) {
      for (const l of box.querySelectorAll(".fp-hand.left")) setPose(l, hs, HANDS.hold);   // fingers behind the cards, thumb over them
      setPose($(".fp-hand.right"), hs, HANDS[hand]);
      $(".fp-hand.right").className = `fp-hand right ${hand}`;
    }

    const bar = `<span class="ct-line">${esc(line || (mine ? "Your turn. Not sure? Click on someone to ask them." : betting ? (t.hands_played ? "Another round?" : "Place your bet.") : ""))}</span>
        <span class="ct-btns">${mine ? ["hit", "stand", "double", "split"].filter((m) => t.can.includes(m)).map((m) => `<button type="button" class="btn btn-sm btn-warning" data-move="${m}" title="${MOVE[m][1]}">${MOVE[m][0]}</button>`).join("")
          : betting ? t.bets.map((b) => `<button type="button" class="ct-chip${b === bet ? " on" : ""}" data-bet="${b}" ${b > coins() ? "disabled" : ""} title="${b ? b + " coins" : "Play for matchsticks: no coins"}">${b}</button>`).join("") + '<button type="button" class="btn btn-sm btn-warning" data-deal>Deal</button>'
          : '<button type="button" class="btn btn-sm btn-outline-light" data-skip>Skip ▸▸</button>'}
          <button type="button" class="btn btn-sm btn-outline-light" data-leave>Get up</button></span>`;
    if (bar !== lastBar || !$(".ct-bar").firstChild) $(".ct-bar").innerHTML = lastBar = bar;
    fit();
  }
  let walking = null;                                          // {el, how}: on the way to or from a chair
  let PLACED = {}, lastBar = "";
  function fit() {
    const f = box.querySelector(".fp"), s = f?.firstElementChild;
    if (s && f.clientWidth) s.style.transform = `translate(-50%, 0) scale(${Math.max(f.clientWidth / 800, f.clientHeight / 540)})`;
  }
  new ResizeObserver(fit).observe(box);

  // one step of what happened, onto the table on screen
  // (who is doing what is shown by their pose: does, dealing, hand)
  async function step(e, now, next) {
    const h = now.hands[e.hand];
    fresh = "";
    if (e.t === "bet") { if (h) h.bet = e.bet; else now.hands[e.hand] = { who: e.who, cards: [], bet: e.bet, total: 0 }; return; }
    if (e.t === "shuffle") { line = "The cards are shuffled."; dealing = "wait"; draw(); await wait(900); line = ""; return; }
    if (e.t === "went") {                                      // they stand up, step back and walk off
      if (!now.seats.some((s) => s.id === e.who)) return;
      line = `${e.name} ${LEFT[e.why] || "gets up from the table."}`; acts = {}; draw(); await wait(500);
      said = {}; now.gone = (now.gone || []).concat(e.who); draw();
      await walk(e.who, "goes", chairs[e.who] < 50 ? -260 : 260);
      now.seats = now.seats.filter((s) => s.id !== e.who);
      return draw();
    }
    if (e.t === "came") {                                      // somebody from the room takes the free chair
      if (now.seats.some((s) => s.id === e.who)) return;
      const from = box.querySelector(`.fp-people.back [data-id="${CSS.escape(e.who)}"]`)?.style.left;
      now.seats = next.seats.filter((s) => s.id === e.who || now.seats.some((o) => o.id === s.id)).map((s) => now.seats.find((o) => o.id === s.id) || s);
      line = `${e.name || people[e.who]?.name || "Somebody"} takes the free chair.`; draw();
      const x = chairs[e.who];
      return walk(e.who, "comes", from ? (parseFloat(from) - x) * 8 : x < 50 ? -260 : 260);
    }
    if (e.t === "say") { said = { [e.who]: e.text }; draw(); return wait(1000); }
    if (e.t === "card") {
      if (h.who === "you" && now.dealing && !h.cards.length) { hand = "chips"; draw(); await wait(420); }
      // the dealer reaches out first, then the card slides over
      dealing = h.who === "you" ? "give" : "deal";
      if (!now.dealing) { draw(); await wait(220); }
      h.cards.push(e.card); h.total = e.total; now.left--; fresh = `${e.hand}:${h.cards.length - 1}`;
      from(h.who === "you" ? 48 : PLACED[h.who] ?? 50, h.who === "you" ? 430 : 350);
      hand = h.who === "you" ? "take" : "rest";
      draw(); await wait(now.dealing ? 260 : 620);
      if (!now.dealing) { dealing = "wait"; hand = "rest"; does = {}; }
      return;
    }
    if (e.t === "dealer") {
      dealing = "give"; hand = "rest"; does = {}; lookAt = null;
      if (e.total) { draw(); await wait(260); }
      now.dealer.cards.push(e.card); now.left--; now.dealing = now.dealing && now.dealer.cards.length < 2;
      if (e.total) now.dealer.total = e.total; else if (e.card) now.dealer.total = e.card[0] === "A" ? 11 : +e.card[0] || 10;
      fresh = `d:${now.dealer.cards.length - 1}`; from(50, 320); draw(); await wait(e.total ? 700 : 240);
      dealing = "wait"; return;
    }
    if (e.t === "reveal") {
      acts = {}; does = {}; lookAt = null; dealing = "turn"; line = "The dealer turns the hidden card."; draw(); await wait(650);
      now.dealer.cards[1] = e.card; now.dealer.total = e.total; turned = "d:1"; draw(); await wait(800);
      turned = ""; dealing = "wait"; line = ""; return;
    }
    if (e.t === "act") {
      if (e.who === "you") {
        said = {};                                             // you heard the advice; now you play
        hand = e.act === "stand" ? "wave" : e.act === "hit" ? "tap" : "chips"; draw(); await wait(620);
        hand = "rest"; return draw();
      }
      acts = {}; does = {}; lookAt = e.who; draw(); await wait(650);             // eyes on the cards first
      acts = { [e.hand]: MOVE[e.act][0] }; does = { [e.who]: e.act === "stand" ? "wave" : "tap" }; draw(); await wait(800);
      if (e.act === "stand") { does = {}; lookAt = null; }
      return;
    }
    if (e.t === "split") { acts = {}; now.hands.splice(e.hand + 1, 0, { who: h.who, cards: [h.cards.pop()], bet: h.bet, total: 0 }); draw(); return wait(350); }
    if (e.t === "bust") { acts = { [e.hand]: "Bust!" }; if (h.who !== "you") does = { [h.who]: "lost" }; draw(); return wait(700); }
    if (e.t === "result") { acts = {}; does = {}; lookAt = null; h.result = e.result; h.net = e.net;
      const s = now.seats.find((x) => x.id === h.who);
      if (s) s.net += e.net;
      dealing = e.net > 0 ? "pay" : "wait"; draw(); return wait(e.net > 0 ? 480 : 300); }
  }
  // to or from their chair: behind the table's edge, so the table hides them from the waist down
  async function walk(id, how, dx) {
    const el = box.querySelector(`.fp-people.front [data-id="${CSS.escape(id)}"]`);
    if (!el) return;
    const home = el.parentElement;
    box.querySelector(".fp-people.back").append(el);
    el.style.setProperty("--go", `${dx.toFixed(0)}px`);
    walking = { el, how };
    el.classList.add(how);
    await wait(1250);
    walking = null;
    el.classList.remove(how);
    if (how === "comes" && open) home.append(el); else el.remove();
  }
  // where a new card comes from: out of the dealer's hand
  function from(x, y) {
    const s = box.querySelector(".fp-stage");
    s?.style.setProperty("--dx", `${(50 - x) * 8}px`); s?.style.setProperty("--dy", `${296 - y}px`);
  }

  async function send(body) {
    if (running || !open) return;
    running = true; skip = false; line = ""; acts = {}; does = {}; lookAt = null; hand = "rest"; dealing = "wait";
    const mine = ++run;
    if (body.action === "deal") { said = {}; Object.assign(table, { hands: [], dealer: { cards: [], total: 0 }, dealing: true, hands_played: table.hands_played || 0 }); }
    draw();
    const r = await api("POST", "/api/cards", body).catch(() => ({ ok: false }));
    if (!open || mine !== run) return;
    if (!r.ok) {
      running = false;
      toast(r.data?.error?.message || "The table did not answer. Try again.", "warning");
      if (!table || ["busy", "game_over", "closed"].includes(r.data?.error?.code) || r.status === 400) return close(false);
      if (body.action === "deal") table.phase = "bet";
      return draw();
    }
    const next = r.data.table;
    if (!table) table = { ...next, seats: next.seats, dealer: { ...next.dealer, cards: [...next.dealer.cards] } };
    // who gets up or sits down does so in its turn, in the steps below
    table.dealer_id = next.dealer_id;
    if (r.data.events.some((e) => e.t === "shuffle")) table.left = 104;
    // in the room they get up, come over and sit down round the table; then you look across it
    const come = onSeats?.(next.seats.map((s) => s.id).filter((id) => id !== "you"), next.dealer_id);
    if (body.action === "sit") {
      await come;
      if (!open || mine !== run) return;
      box.hidden = false; draw();
    }
    for (const e of r.data.events) {
      await step(e, table, next);
      if (!open || mine !== run) return;
    }
    table = next; running = false; fresh = turned = ""; acts = {}; does = {}; lookAt = null; hand = "rest"; dealing = "wait";
    if (next.phase === "bet" && body.action !== "sit" && body.action !== "ask") {
      const h = next.hands.filter((x) => x.who === "you"), net = h.reduce((a, x) => a + x.net, 0);
      line = h.length > 1 ? `Your two hands: ${plus(net)}.` : `${YOURS[h[0].result]}${net ? ` (${plus(net)} coins)` : ""}.`;
      if (next.seats.length < 2 && r.data.events.some((e) => e.t === "went")) line += " Just you and the dealer now.";
      else if (next.dealer.total > 21) line += " The dealer went over.";
    }
    onChange(r.data);
    if (bet > coins()) bet = Math.max(...next.bets.filter((b) => b <= coins()));
    draw();
  }

  box.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b || b.disabled) return;
    if ("skip" in b.dataset) skip = true;
    else if ("leave" in b.dataset) close();
    else if ("deal" in b.dataset) send({ action: "deal", bet });
    else if (b.dataset.bet) { bet = +b.dataset.bet; draw(); }
    else if (b.dataset.move) send({ action: b.dataset.move });
    else if (b.dataset.ask) send({ action: "ask", npc_id: b.dataset.ask });
  });

  async function sit() {
    if (open) return;
    open = true; chairs = {}; table = null; running = false; said = {}; acts = {}; line = "";
    await send({ action: "sit" });
    if (open && table && table.seats.length < 2 && !line) { line = "Nobody else feels like cards right now. You play alone against the dealer."; draw(); }
  }
  function close(tell = true) {
    if (!open) return;
    open = false; run++; running = false; box.hidden = true; box.innerHTML = "";
    const played = table?.hands_played, net = table?.seats.find((s) => s.id === "you")?.net || 0;
    table = null;
    if (tell && played) toast(`You got up from the table after ${played} hand${played > 1 ? "s" : ""}: ${plus(net)} coins.`, "info");
    api("POST", "/api/cards", { action: "leave" }).then((r) => r.ok && onChange(r.data)).catch(() => {});
    onClose?.();
  }
  return { open: sit, close, isOpen: () => open, busy: () => open && running, atTable: (id) => open && !!table?.seats.some((s) => s.id === id),
    // what someone at the table answers when you talk to them through the message box
    say(id, text) { said = { [id]: text }; if (table && !running) draw(); } };
};

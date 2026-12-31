/* Things to do in the open-air places: swings, slides, a seesaw, the sandbox, hoops, fishing, chess...
   Each place has a list of spots ("stations"); whoever takes one walks there, and step() moves them and
   the thing they use together: the swing's ropes, the plank, the ball, the line in the water. What moves
   is cut out of the scene's own picture, so it always matches. Positions are fractions of the picture
   (app/static/assets/interiors/<id>.jpg, scripts/make_open_scenes.py). Used by village.js. */
window.Facilities = ({ room, stage, seatPlace, sitOn, pose, roomPlace, personH, hash, pace }) => {
  const SWING = (x, shift) => ({ kind: "swing", held: { kind: "fists" }, at: [x, 0.2565], bar: 0.2265, half: 0.0046, shift, from: { fx: x, fy: 0.275 } });
  const CHESS = (cx, cy, dx, sy) => [-1, 1].map((d) => ({ kind: "chess", at: [cx + d * dx, sy], face: d < 0 ? "right" : "left", table: `${cx},${cy}`, board: [cx, cy], from: { fx: cx + d * (dx + 0.012), fy: sy + 0.012 } }));
  const RIDE = (id, seats, x, y) => seats.map((n, i) => ({ kind: "ride", on: id, n, table: id, fx: x + i % (seats.length / 2) * 0.026, fy: y + Math.floor(i / (seats.length / 2)) * 0.032 }));     // (two rows wait in front)
  const PLACES = {
    park: [
      SWING(0.2300, 0.0525), SWING(0.2491, 0.034),
      { kind: "slide", held: { kind: "fists" }, from: { fx: 0.3335, fy: 0.272 }, loop: [["climb", 0.3335, 0.2275], ["walk", 0.3215, 0.2235], ["slide", 0.3005, 0.2745, "viewer"], ["walk", 0.3005, 0.2885], ["walk", 0.322, 0.2885], ["walk", 0.3335, 0.272]] },
      { kind: "slide", held: { kind: "fists" }, from: { fx: 0.2005, fy: 0.340 }, loop: [["stairs", 0.2125, 0.3085, "right"], ["walk", 0.2235, 0.3065], ["slide", 0.2455, 0.3315, "right"], ["walk", 0.2515, 0.3425], ["walk", 0.2005, 0.3425]] },
      ...[-1, 1].map((d) => ({ kind: "seesaw", side: d, table: "seesaw", from: { fx: 0.3005 + d * 0.036, fy: 0.338 },
        beam: { at: [0.3003, 0.3172], r: [0.0225, 0.0275], tilt: 15.9,
          plank: [[0.2725, 0.3035], [0.2815, 0.3045], [0.2835, 0.3005], [0.2875, 0.3015], [0.2868, 0.3068], [0.2975, 0.3098], [0.3003, 0.3095], [0.3035, 0.3125], [0.3215, 0.3158], [0.3222, 0.3152], [0.3265, 0.3155], [0.3275, 0.3205], [0.3255, 0.3235], [0.3352, 0.3258], [0.3342, 0.3345], [0.2725, 0.3118]],
          foot: [[0.2965, 0.3325], [0.2985, 0.3185], [0.3035, 0.3185], [0.3065, 0.3325]],
          clean: [[0.271, 0.299, 0.302, 0.340, 0.0655], [0.302, 0.310, 0.336, 0.340, 0.0335]] } })),
      { kind: "sand", fx: 0.384, fy: 0.3345, from: { fx: 0.366, fy: 0.335 } }, { kind: "sand", fx: 0.400, fy: 0.3215, from: { fx: 0.4195, fy: 0.325 } },
      { kind: "lookout", held: { kind: "fists" }, from: { fx: 0.3855, fy: 0.283 }, loop: [["climb", 0.3855, 0.2495], ["stay", 0.3855, 0.2495]] },
      ...[[0.650, 0.283], [0.637, 0.318]].map(([fx, fy]) => ({ kind: "shoot", fx, fy, hoop: [0.6082, 0.2495], land: [0.612, 0.292] })),
      ...[[0.745, 0.283], [0.758, 0.318]].map(([fx, fy]) => ({ kind: "shoot", fx, fy, mirror: true, hoop: [0.7872, 0.2495], land: [0.783, 0.292] })),
      { kind: "fish", fx: 0.3085, fy: 0.669, from: { fx: 0.335, fy: 0.648 }, float: [0.2850, 0.694] },
      { kind: "fish", fx: 0.3215, fy: 0.676, from: { fx: 0.335, fy: 0.648 }, mirror: true, float: [0.3392, 0.704] },
      { kind: "feed", fx: 0.336, fy: 0.612, to: [0.316, 0.634] }, { kind: "feed", fx: 0.4035, fy: 0.672, to: [0.386, 0.689] }, { kind: "feed", fx: 0.4635, fy: 0.752, to: [0.440, 0.764] },
      ...CHESS(0.7577, 0.6555, 0.0212, 0.6625), ...CHESS(0.7097, 0.6945, 0.0208, 0.7005), ...CHESS(0.6632, 0.7345, 0.0208, 0.7415),
      ...[0.7575, 0.7745, 0.7915].map((fx) => ({ kind: "snack", fx, fy: 0.786, held: { kind: "food", thing: "🍦" }, plain: true })),
    ],
    plaza: [
      ...RIDE("carousel", [0, 1, 2, 3, 4, 5], 0.279, 0.386),
      ...CHESS(0.2857, 0.6185, 0.0238, 0.6275), ...CHESS(0.3527, 0.6605, 0.0240, 0.6695), ...CHESS(0.2857, 0.7045, 0.0238, 0.7135),
      { kind: "sing", fx: 0.713, fy: 0.7215, held: { kind: "food", thing: "🎤" }, from: { fx: 0.652, fy: 0.700 }, plain: true },
      { kind: "guitar", fx: 0.694, fy: 0.7165, held: { kind: "both", thing: "🎸" }, from: { fx: 0.652, fy: 0.700 }, plain: true },
    ],
    fair: [
      ...RIDE("wheel", [0, 2, 4, 6, 1, 3, 5, 7], 0.2155, 0.396), ...RIDE("carousel", [0, 1, 2, 3, 4, 5], 0.7165, 0.406),
      ...[0.7179, 0.7559, 0.7939].map((x) => ({ kind: "aim", with: "arrow", fx: x - 0.0066, fy: 0.552, to: [x, 0.4698] })),
      ...[0.192, 0.216].map((x) => ({ kind: "aim", with: "hoop", fx: x, fy: 0.543, to: [x === 0.192 ? 0.1985 : 0.2285, 0.4905] })),
      ...[0.2990, 0.3315].map((x) => ({ kind: "aim", with: "cork", fx: x - 0.0061, fy: 0.543, to: [x, 0.4655], lies: [x, 0.4885] })),
      { kind: "roast", fx: 0.2535, fy: 0.746, held: { kind: "skewer" }, mirror: true }, { kind: "roast", fx: 0.300, fy: 0.746, held: { kind: "skewer" } },
    ],
    farm: [
      ...[[0.7360, 0.2660], [0.8110, 0.2660], [0.7360, 0.3860]].map(([fx, fy]) => ({ kind: "pick", fx: fx + 0.008, fy: fy - 0.020, from: { fx, fy }, plain: true })),
      { kind: "pick", held: { kind: "fists" }, from: { fx: 0.6385, fy: 0.2660 }, loop: [["climb", 0.6430, 0.2320], ["stay", 0.6430, 0.2320]], top: [0.6530, 0.1840] },
      { kind: "pick", held: { kind: "fists" }, from: { fx: 0.6835, fy: 0.3860 }, loop: [["climb", 0.6785, 0.3520], ["stay", 0.6785, 0.3520]], top: [0.6700, 0.3040] },
      { kind: "tyre", held: { kind: "fists" }, at: [0.7665, 0.5400], from: { fx: 0.7560, fy: 0.565 } },
      { kind: "maze", from: { fx: 0.757, fy: 0.822 }, loop: [[0.757, 0.779], [0.721, 0.779], [0.721, 0.6375], [0.775, 0.6375], [0.775, 0.660], [0.775, 0.6375], [0.812, 0.6375], [0.812, 0.704], [0.757, 0.704], [0.757, 0.779], [0.812, 0.779], [0.812, 0.752], [0.812, 0.779], [0.757, 0.779], [0.757, 0.822]].map(([x, y]) => ["walk", x, y]) },
      { kind: "feed", fx: 0.2745, fy: 0.735, to: [0.252, 0.750] }, { kind: "feed", fx: 0.2240, fy: 0.712, to: [0.2115, 0.733] },
      { kind: "feed", fx: 0.2830, fy: 0.772, to: [0.2590, 0.764] }, { kind: "feed", fx: 0.2720, fy: 0.707, to: [0.2585, 0.7135] },
    ],
    pool: [
      { kind: "flume", held: { kind: "fists" }, from: { fx: 0.7455, fy: 0.432 }, loop: [["climb", 0.7400, 0.3930], ["walk", 0.7310, 0.3950], ["flume", 0.7345, 0.4300], ["flume", 0.7318, 0.4510], ["flume", 0.7195, 0.4730], ["flume", 0.6980, 0.4840], ["flume", 0.6700, 0.4900],
        ["splash", 0.6560, 0.4980], ["swim", 0.6450, 0.4450], ["swim", 0.6375, 0.4170], ["climb", 0.6375, 0.3930], ["walk", 0.6375, 0.3830], ["walk", 0.7150, 0.3730], ["walk", 0.7455, 0.3800], ["walk", 0.7455, 0.4320]] },
      ...[[0.6900, 0.285], [0.7720, 0.285]].map(([fx, fy], i) => ({ kind: "volley", table: "net", side: i ? 1 : -1, fx, fy, mirror: !i, from: { fx: i ? 0.79 : 0.672, fy: 0.322 } })),
      ...[[0.2215, 0.7120], [0.2700, 0.7120], [0.2460, 0.7030], [0.2460, 0.7260]].map(([x, y], i) => ({ kind: "soak", hot: true, fx: x, fy: y, from: { fx: i % 2 ? 0.2930 : 0.2080, fy: 0.788 } })),
      ...[[0.2250, 0.3000], [0.3010, 0.2980], [0.2480, 0.3200], [0.2860, 0.3200]].map(([x, y], i) => ({ kind: "soak", kid: true, fx: x, fy: y, from: { fx: i % 2 ? 0.300 : 0.225, fy: 0.356 } })),
    ],
  };
  // what turns all day, with or without anybody on it (scripts/make_scene_parts.py): the box of its patch
  // in the picture, its middle, how far out the horses / the cabins go; "front": the lowest edge of it
  const TURNS = {
    plaza: [{ id: "carousel", art: "square_carousel", box: [0.22292, 0.17020, 0.16417, 0.21987], at: [0.3050, 0.3142], r: [0.0356, 0.0190], front: 0.367,
      roof: [[113, 205], [118, 160], [170, 112], [205, 105], [285, 95], [294, 50], [306, 50], [360, 66], [352, 86], [315, 90], [325, 108], [395, 108], [440, 130], [490, 175], [492, 270], [485, 282], [455, 292], [430, 305], [360, 312], [330, 326], [270, 326], [240, 312], [175, 300], [125, 285], [113, 265]] }],
    fair: [{ id: "carousel", art: "fair_carousel", box: [0.65792, 0.18025, 0.16417, 0.21987], at: [0.7422, 0.3305], r: [0.0362, 0.0201], front: 0.384,
      roof: [[113, 210], [122, 160], [170, 130], [220, 118], [288, 122], [300, 62], [312, 62], [368, 72], [352, 96], [313, 98], [322, 122], [395, 118], [440, 132], [490, 170], [503, 215], [500, 268], [470, 292], [400, 312], [360, 318], [258, 318], [215, 312], [150, 298], [124, 278]] },
      { id: "wheel", art: "fair_wheel", box: [0.15917, 0.13002, 0.20167, 0.27009], at: [0.25496, 0.2547], r: 0.0581, front: 0.375 }],
  };
  for (const s of Object.values(PLACES).flat()) if (s.fx == null) Object.assign(s, s.from);
  // what can be clicked in the picture: [function, x1, y1, x2, y2]
  const SPOTS = {
    park: [["swing", 0.208, 0.218, 0.272, 0.279], ["slide", 0.293, 0.205, 0.339, 0.282], ["slide", 0.2, 0.292, 0.251, 0.337], ["hoops", 0.586, 0.222, 0.619, 0.292], ["hoops", 0.777, 0.222, 0.812, 0.292],
      ["go_fishing", 0.3, 0.612, 0.376, 0.692], ["park_chess", 0.63, 0.722, 0.695, 0.756], ["park_chess", 0.683, 0.683, 0.737, 0.735], ["park_chess", 0.731, 0.643, 0.786, 0.697], ["ice_cream", 0.747, 0.71, 0.789, 0.775],
      ...[[0.4355, 0.437], [0.5645, 0.437], [0.403, 0.5095], [0.5885, 0.503], [0.4505, 0.566], [0.5525, 0.574]].map(([x, y]) => ["picnic", x - 0.019, y - 0.021, x + 0.019, y + 0.019])],
    plaza: [["carousel", 0.252, 0.19, 0.358, 0.368], ["park_chess", 0.255, 0.6, 0.317, 0.665], ["park_chess", 0.322, 0.645, 0.383, 0.71], ["park_chess", 0.255, 0.688, 0.317, 0.755], ["busk", 0.655, 0.6, 0.747, 0.752], ["fountain", 0.455, 0.435, 0.545, 0.55]],
    fair: [["ferris_wheel", 0.185, 0.16, 0.325, 0.378], ["carousel", 0.688, 0.2, 0.797, 0.382], ["archery", 0.696, 0.43, 0.827, 0.5], ["ring_toss", 0.178, 0.412, 0.246, 0.518], ["ring_toss", 0.283, 0.412, 0.365, 0.518], ["campfire", 0.256, 0.705, 0.298, 0.75], ["fair_stalls", 0.768, 0.602, 0.824, 0.777]],
    farm: [["pick_apples", 0.63, 0.15, 0.84, 0.265], ["pick_apples", 0.63, 0.27, 0.84, 0.392], ["hay_maze", 0.695, 0.602, 0.838, 0.812], ["tyre_swing", 0.753, 0.5, 0.78, 0.556], ["feed_ducks", 0.182, 0.718, 0.266, 0.796], ["farm_work", 0.165, 0.162, 0.373, 0.376]],
    pool: [["water_slide", 0.662, 0.376, 0.743, 0.563], ["volleyball", 0.646, 0.222, 0.817, 0.312], ["hot_tub", 0.195, 0.67, 0.298, 0.79], ["sunbathe", 0.415, 0.24, 0.45, 0.292], ["sunbathe", 0.548, 0.24, 0.612, 0.292], ["swim", 0.328, 0.402, 0.66, 0.59]],
  };
  // what hangs over people's heads (parasols): laid over the picture again, in front of whoever is under it
  const UNDER = (list) => list.map(([x, y]) => [x / 1500 * 0.76 + 0.12, y / 1119 * 0.76 + 0.12]);
  const PARASOLS = { pool: UNDER([[613, 297], [890, 297], [320, 512], [652, 729], [846, 729], [1111, 805], [1150, 927]]), plaza: UNDER([[997, 185], [1208, 185], [1110, 262], [1012, 293], [1201, 293]]) };
  // which activity takes you to what ("Playing chess in the park"), and what children go for
  const DOES = [[/\bfishing\b/i, ["fish"]], [/\bchess\b/i, ["chess"]], [/\bhoops|basketball\b/i, ["shoot"]], [/\bducks\b/i, ["feed"]], [/\bice cream\b/i, ["snack"]],
    [/\bcarousel\b/i, ["ride"], "carousel"], [/\bferris wheel\b/i, ["ride"], "ferris_wheel"], [/\barchery\b/i, ["aim"], "archery"], [/\b(ring toss|stall games)\b/i, ["aim"], "ring_toss"], [/\bapples?\b/i, ["pick"]], [/\bmaze\b/i, ["maze"]], [/\bvolleyball\b/i, ["volley"]], [/\bhot tub\b/i, ["soak"]],
    [/\bwater slide\b/i, ["flume"]], [/\bsinging on the\b/i, ["sing", "guitar"]], [/\bcampfire\b/i, ["roast"]]];
  const KIDS = ["swing", "swing", "slide", "slide", "seesaw", "seesaw", "sand", "lookout", "shoot", "feed", "ride", "ride", "ride", "maze", "maze", "tyre", "tyre", "pick", "soak", "soak", "flume", "flume", "aim"];
  const KID_SPELL = 14, SPELL = 45;                            // game minutes at one thing
  const FN = { swing: ["swing"], slide: ["slide"], hoops: ["shoot"], park_chess: ["chess"], go_fishing: ["fish"], feed_ducks: ["feed"], ice_cream: ["snack"],
    carousel: ["ride"], ferris_wheel: ["ride"], archery: ["aim"], ring_toss: ["aim"], pick_apples: ["pick"], hay_maze: ["maze"], tyre_swing: ["tyre"], volleyball: ["volley"], hot_tub: ["soak"], water_slide: ["flume"], busk: ["sing", "guitar"], campfire: ["roast"] };
  const ONLY = { carousel: (s) => s.on === "carousel", ferris_wheel: (s) => s.on === "wheel", archery: (s) => s.with === "arrow", ring_toss: (s) => s.with !== "arrow", hot_tub: (s) => s.hot };
  const PAIRED = new Set(["chess", "seesaw", "volley"]);                 // better with two
  const KINDS = new Set(["swing", "slide", "sand", "lookout", "shoot", "fish", "feed", "aim", "pick", "tyre", "volley"]);     // the puppet moves (the rest sit side-on, or have a motion in style.css)

  const all = () => PLACES[room.loc?.type] || [], here = (k) => all().some((s) => s.kind === k);
  const others = (r) => Object.values(room.people).filter((p) => p !== r && !p.leaving && p.station?.kind);
  // a free place at one of these; at a board (or on a seesaw) somebody waits at, if there is one
  function free(r, kinds, near, only = null) {
    const busy = others(r).map((p) => p.station), list = all().filter((s) => kinds.includes(s.kind) && !busy.includes(s) && (!only || only(s)) && !(s.kid && !r.child));
    const waits = list.filter((s) => s.table && PAIRED.has(s.kind) && busy.some((b) => b.table === s.table));
    const pick = waits.length ? waits : list.filter((s) => !s.table || !PAIRED.has(s.kind) || !busy.some((b) => b.table === s.table));
    const from = near || r, spot = (s) => s.from || s;
    return pick.sort((a, b) => Math.hypot(spot(a).fx - from.fx, spot(a).fy - from.fy) - Math.hypot(spot(b).fx - from.fx, spot(b).fy - from.fy));
  }
  const alone = (r, kind) => others(r).some((p) => p.station.kind === kind && p.station.table && !others(r).some((q) => q !== p && q.station.table === p.station.table));
  // what a townsperson does here now: null = strolls, sits, chats, as they would anyway
  function take(r, o, day, minute, playing) {
    if (!all().length) return null;
    const n = playing ? KID_SPELL : SPELL, spell = `fac${day}:${Math.floor((minute + hash(r.id) % n) / n)}`;
    if (r.facSpell === spell) return (r.station = r.facAt);
    const was = r.facAt?.kind, h = hash(r.id + spell);
    r.child = !!playing || !!o.child;
    let [, kinds, which] = DOES.find(([re]) => re.test(o.activity || "")) || [];
    if (playing && !kinds) {
      const can = KIDS.filter((k) => here(k) && k !== was && (k !== "seesaw" || alone(r, "seesaw") || others(r).some((p) => p.child)));
      kinds = alone(r, "seesaw") ? ["seesaw"] : can.length ? [can[h % can.length]] : null;
    } else if (!kinds && /\b(walk|stroll)/i.test(o.activity || "")) kinds = alone(r, "chess") ? ["chess"] : h % 10 < 2 ? ["feed"] : null;
    let list = kinds ? free(r, kinds, null, ONLY[which]) : [];
    if (playing && !list.length) list = free(r, ["swing", "slide", "sand", "lookout", "feed", "ride", "maze", "soak", "pick"].filter((k) => k !== was));
    r.facSpell = spell;
    r.station = r.facAt = list.length ? (PAIRED.has(list[0].kind) || !playing ? list[0] : list[h % list.length]) : null;
    return r.station;
  }
  const forFunction = (r, fn, near) => (FN[fn] ? free(r, FN[fn], near, ONLY[fn])[0] || null : null);
  const wants = (o) => DOES.some(([re, k]) => re.test(o.activity || "") && k.some(here));
  // where their feet end up when they are on it
  function place(s) {
    if (s.loop) return s.from;
    if (s.beam) return seatPlace({ at: [s.beam.at[0] + s.side * s.beam.r[s.side < 0 ? 0 : 1], s.beam.at[1] - 0.005], face: s.side < 0 ? "right" : "left" });
    return s.at ? seatPlace({ at: s.at, face: s.face || "viewer" }) : { fx: s.fx, fy: s.fy };
  }

  // ---- pieces of the picture that move: a polygon cut from it, or (shift) a clean patch laid over it
  const ASPECT = 1200 / 896;
  let bits = {};                                               // key -> element
  function bit(key, make) {
    if (!bits[key]?.isConnected) bits[key] = stage.appendChild(make());
    bits[key]._on = true;
    return bits[key];
  }
  function cut(poly, dx = 0, dy = 0, z = 1) {
    const xs = poly.map((p) => p[0]), ys = poly.map((p) => p[1]);
    const x = Math.min(...xs), y = Math.min(...ys), w = Math.max(...xs) - x, h = Math.max(...ys) - y;
    const el = document.createElement("span");
    el.className = "fac-bit";
    Object.assign(el.style, { left: x * 100 + "%", top: y * 100 + "%", width: w * 100 + "%", height: h * 100 + "%", zIndex: z,
      backgroundSize: `${100 / w}% ${100 / h}%`, backgroundPosition: `${(x + dx) / (1 - w) * 100}% ${(y + dy) / (1 - h) * 100}%`,
      clipPath: `polygon(${poly.map(([a, b]) => `${(a - x) / w * 100}% ${(b - y) / h * 100}%`).join(",")})` });
    return el;
  }
  const box = (x1, y1, x2, y2) => [[x1, y1], [x2, y1], [x2, y2], [x1, y2]];
  const make = (cls, html = "") => () => Object.assign(document.createElement("span"), { className: cls, innerHTML: html });

  // ---- the motions. T = seconds, faster when the clock runs faster, still when it is paused
  let T = 0;
  const mix = (a, b, k) => a + (b - a) * k, ease = (k) => k * k * (3 - 2 * k), clamp = (k) => Math.max(0, Math.min(1, k));
  // keys = [[phase, { lu, ll, ru, rl, hd, sq, bend }], ...]: the arms (upper, lower; left and right in the picture), the head...
  function limbs(r, keys, p) {
    const pup = r.el.querySelector(".puppet");
    if (!pup) return;
    let i = keys.findIndex(([at]) => at > p);
    if (i < 0) i = keys.length;
    const a = keys[Math.max(0, i - 1)], b = keys[i % keys.length], span = (i < keys.length ? b[0] : 1) - a[0];
    const k = ease(clamp((p - a[0]) / (span || 1)));
    for (const n of Object.keys(a[1])) pup.style.setProperty("--" + n, mix(a[1][n], b[1][n] ?? a[1][n], k).toFixed(2) + (n === "sq" ? "" : "deg"));
  }
  const still = (r) => { const p = r.el.querySelector(".puppet"); if (p) for (const n of ["lu", "ll", "lh", "ru", "rl", "rh", "hd", "sq", "bend"]) p.style.removeProperty("--" + n); };
  const cycle = (r, s) => { const t = T / s + (hash(r.id) % 100) / 100; return [t % 1, Math.floor(t)]; };
  const height = (r) => personH() * (r.el.classList.contains("child") ? 0.74 : 1);
  const put = (el, fx, fy, z) => { el.style.left = fx * 100 + "%"; el.style.top = fy * 100 + "%"; if (z != null) el.style.zIndex = z; };
  const above = (r) => 12 + Math.round(r.fy * 1000);

  // Seen from behind, the puppet's own arms (cut for the front) come off at the shoulder: these are drawn whole,
  // from the shoulder over the elbow to a closed hand, in the colours of their own sleeves. They hang behind the
  // body, as what the hands do is on its far side. hands: points of their 96 x 144 frame (l = left in the picture)
  const GUN = '<path d="M-4.5 25L4.5 25L4 8L2.6-2L-2.6-2L-4 8Z" fill="#9a5a2e" stroke="#2f1a10" stroke-width="2.4" stroke-linejoin="round"/><path d="M-1.7-52H1.7V-24H-1.7Z" fill="#8f98a3" stroke="#23252c" stroke-width="2.4"/><path d="M-3-32H3V-2H-3Z" fill="#b06a38" stroke="#2f1a10" stroke-width="2.4" stroke-linejoin="round"/><path d="M-3.4-4H3.4V6H-3.4Z" fill="#6b727c" stroke="#23252c" stroke-width="2"/><path d="M-.6-50V-26" stroke="#dfe5ea" stroke-width="1"/>';
  const HELD = '<path d="M-4.6 21L4.8 21L3.6 5L2.6-4L-2.6-4L-3.4 5Z" fill="#9a5a2e" stroke="#2f1a10" stroke-width="2.4" stroke-linejoin="round"/><path d="M-2.2-94H2.2V-50H-2.2Z" fill="#8f98a3" stroke="#23252c" stroke-width="2.4"/><path d="M-3.4-58H3.4V-12H-3.4Z" fill="#b06a38" stroke="#2f1a10" stroke-width="2.4" stroke-linejoin="round"/><path d="M-3.8-15H3.8V-1H-3.8Z" fill="#6b727c" stroke="#23252c" stroke-width="2"/><path d="M-.8-91V-60" stroke="#dfe5ea" stroke-width="1.3"/>';     // (as it is held: barrel up past their head)
  const ARROW = (nock) => `<g transform="translate(0 ${nock})"><path d="M0 0V-38" stroke="#2f1a10" stroke-width="3.4"/><path d="M0 0V-38" stroke="#e0b880" stroke-width="1.6"/><path d="M-3-37L0-45L3-37Z" fill="#aab2ba" stroke="#23252c" stroke-width="1.2"/><path d="M-2.6 1V-6L0-9L2.6-6V1Z" fill="#d8392c" stroke="#5a1712" stroke-width="1"/></g>`;
  const sleeves = {};
  function sleevesOf(r) {                                                           // (from the arm pieces of their own puppet: scripts/make_rigs.py)
    const who = /\/walk\/(\w+)\.png/.exec(getComputedStyle(r.el.querySelector(".backview") || r.el).backgroundImage)?.[1];
    if (!who || sleeves[who]) return sleeves[who] || ["#777", "#777"];
    sleeves[who] = ["#777", "#777"];
    const base = "/static/assets/npcs/rig/" + who, img = new Image();
    fetch(base + ".json").then((q) => q.json()).then(({ cell, layers }) => {
      img.onload = () => {
        const c = document.createElement("canvas"), [w, h] = [img.width / layers.length, img.height];
        c.width = w; c.height = h;
        const g = c.getContext("2d", { willReadFrequently: true });
        const common = (layer, least = 130) => {                                                // the colour there is most of, outlines left out
          g.clearRect(0, 0, w, h);
          g.drawImage(img, layers.indexOf(layer) * w, 0, w, h, 0, 0, w, h);
          const d = g.getImageData(0, 0, w, h).data, seen = {};
          for (let i = 0; i < d.length; i += 4) if (d[i + 3] > 200 && d[i] + d[i + 1] + d[i + 2] > least) { const q = seen[[d[i] >> 5, d[i + 1] >> 5, d[i + 2] >> 5]] ||= [0, 0, 0, 0]; q[0]++; for (let j = 0; j < 3; j++) q[j + 1] += d[i + j]; }
          const best = Object.values(seen).sort((a, b) => b[0] - a[0])[0];
          return best ? `rgb(${best.slice(1).map((v) => Math.round(v / best[0])).join(",")})` : least > 95 ? common(layer, 95) : "#777";
        };
        sleeves[who] = [common("arm_l_upper"), common("arm_l_lower"), common("hand_l", 250)];
      };
      img.src = base + ".png";
    }).catch(() => {});
    return sleeves[who];
  }
  // tool: what they hold, behind them; the near (right) arm is in front of the body. elbow: where that one bends
  function backArms(r, l, rt, tool = "", elbow = null) {
    const [up, low, skin] = sleevesOf(r), f = (q) => q.map((v) => v.toFixed(1)).join(" ");
    const arm = (S, H, out, E = null) => {
      if (!E) {
        const dx = H[0] - S[0], dy = H[1] - S[1], d = Math.hypot(dx, dy) || 1, L = tool ? 17 : Math.max(13, d * 0.53), h = Math.sqrt(Math.max(0, L * L - d * d / 4));
        E = [(S[0] + H[0]) / 2 - dy / d * h, (S[1] + H[1]) / 2 + dx / d * h];
        if ((E[0] - (S[0] + H[0]) / 2) * out < 0) E = [S[0] + H[0] - E[0], S[1] + H[1] - E[1]];
      }
      return `<g fill="none" stroke-linecap="round" stroke-linejoin="round"><path d="M${f(S)}L${f(E)}L${f(H)}" stroke="#2a1420" stroke-width="12"/><path d="M${f(E)}L${f(H)}" stroke="${low}" stroke-width="8.4"/><path d="M${f(S)}L${f(E)}" stroke="${up}" stroke-width="8.8"/><path d="M${f(S)}L${f([S[0] - out * 5, S[1] + 1])}" stroke="${up}" stroke-width="7.6"/></g>`;
    };
    const fist = (H) => `<circle cx="${H[0].toFixed(1)}" cy="${H[1].toFixed(1)}" r="5" fill="var(--skin, #f0c090)" stroke="#2a1420" stroke-width="1.8"/>`;
    const far = !l ? arm([32, 78], [40, 96], -1, [24, 92]) : l[1] > 77 ? arm([31, 77], l, -1) : "";      // (none given: it reaches round the front; raised, it is hidden by the head)
    for (const [k, z, html] of [["arms", -1, far + tool + (l ? fist(l) : "")], ["arm", 1, arm([65, 78], rt, 1, elbow) + fist(rt)]]) {
      const el = bit(k + r.id, make("fac-arms"));
      el.style.setProperty("--skin", skin || r.el.style.getPropertyValue("--skin") || "#f0c090");
      el.style.height = height(r) * 100 + "%";
      put(el, r.fx, r.fy, (+r.el.style.zIndex || above(r) - 2) + z);
      el.innerHTML = `<svg viewBox="0 0 96 144">${html}</svg>`;
    }
  }

  // hand over hand up the rungs, their back to you: one arm and the other leg at a time
  function climb(r, w) {
    const RUNG = 0.0095;
    if (w.y0 == null) w.y0 = r.fy;
    const p = Math.abs(r.fy - w.y0) / RUNG / 2, k = p % 1;
    const hi = { u: 126, l: 50 }, lo = { u: 66, l: 104 }, up = (q) => { const t = ease(q < 0.5 ? q * 2 : 2 - q * 2); return [mix(lo.u, hi.u, t), mix(lo.l, hi.l, t)]; };
    const [lu, ll] = up(k), [ru, rl] = up((k + 0.5) % 1), v = { lu, ll, ru, rl, lh: 0, rh: 0, hd: 0 };
    limbs(r, [[0, v]], 0);
    r.el.style.setProperty("--step", k < 0.5 ? "33.333%" : "100%");
  }

  const MOVES = {
    // the ropes hang where their hands are, however broad they are
    swing(r, s) {
      const [x, y] = s.at, h = y - s.bar, id = "swing" + x, a = s.half, w = r.ride;
      w.t = Math.min(1, (w.t || 0) + w.dt / 5);                                     // (they get going first)
      const th = 0.62 * w.t * Math.sin(T * 2.3 + x * 90), up = h * (0.42 * Math.sin(th) - (1 - Math.cos(th))), sc = 1 + th * 0.16, px = up * stage.clientHeight;
      r.el.style.translate = `0 ${px}px`;
      r.el.style.setProperty("--sc", sc);
      limbs(r, [[0, { lu: 38, ll: 108, lh: 0, ru: 38, rl: 108, rh: 0, hd: -2 }], [0.5, { lu: 38, ll: 108, lh: 0, ru: 38, rl: 108, rh: 0, hd: 3 }]], (T / 5.4) % 1);
      const g = !w.hand && ["gl", "gr"].map((c) => r.el.querySelector(".grip." + c)?.getBoundingClientRect().left);
      if (g && g[0] != null && g[1] > g[0] + 4) w.hand = (g[1] - g[0]) / 2 / stage.getBoundingClientRect().width / sc;
      const hand = w.hand || a;
      bit(id + "bg", () => cut(box(x - a - 0.0035, s.bar, x + a + 0.0035, y + 0.0085), s.shift));
      const seat = bit(id + "s", make("fac-seat")), z = above(r) - 3;
      put(seat, x, y + 0.001 + up, z);
      Object.assign(seat.style, { width: (hand * sc + 0.0022) * 200 + "%", height: 0.0072 * sc * 100 + "%" });
      for (const d of [-1, 1]) {
        const rope = bit(id + "r" + d, make("fac-rope"));
        put(rope, x + d * hand * sc, s.bar, z);
        rope.style.height = (h + up) * 100 + "%";
      }
    },
    // round and round: up the steps, down the chute, back to the steps
    slide(r, s) {
      const w = r.ride, n = s.loop.length;
      w.leg ??= 0;
      const [how, fx, fy, face] = s.loop[w.leg], dx = fx - r.fx, dy = (fy - r.fy) / ASPECT, d = Math.hypot(dx, dy);
      if (how === "stay") return;
      if ((how === "slide" || how === "flume") && !w.down) {                                             // sit down at the top, and off
        w.wait = (w.wait ?? 0.7) - w.dt;
        w.down = seatPlace({ at: [r.fx, r.fy], face: how === "flume" ? "left" : face }); w.v = 0;
        w.lift = r.fy - w.down.fy; r.el.classList.remove("walking");
        sitOn(r.el, w.down); r.el.dataset.act = face === "viewer" ? "slide" : "";
        pose(r, face === "right" ? 1 : face === "left" || how === "flume" ? -1 : 0, face === "viewer" ? 1 : 0, 0);
      }
      if (w.wait > 0) w.wait -= w.dt;
      else {
        const v = how === "slide" || how === "flume" || how === "splash" ? (w.v = Math.min(0.055, (w.v || 0) + 0.06 * w.dt)) : how === "swim" ? 0.012 : how === "climb" ? 0.011 : 0.017, k = Math.min(1, v * w.dt / (d || 1e-6));
        r.fx += dx * k; r.fy += dy * ASPECT * k;
        if (how !== "slide" && how !== "flume" && how !== "splash") {
          r.el.dataset.act = how === "climb" ? "climb" : ""; r.el.classList.toggle("walking", how !== "climb");
          if (how === "climb") climb(r, w);
          else pose(r, how === "stairs" ? (face === "right" ? 1 : -1) : dx, how === "stairs" ? 0 : dy, v * w.dt * (stage.clientWidth || 1) * 0.9, 13 * (stage.clientHeight * height(r)) / 66);
        }
        if (k >= 1) {
          const next = s.loop[(w.leg + 1) % n][0];
          if (w.down && next !== "flume" && next !== "splash") { sitOn(r.el, null); w.down = null; w.wait = 0; }
          if (how === "climb") { w.y0 = null; still(r); }
          w.leg = (w.leg + 1) % n;
          if (next === "slide" || next === "flume" && how !== "flume") w.wait = 0.8;
        }
      }
      r.el.style.translate = w.down ? `0 ${-w.lift * stage.clientHeight}px` : "";
      roomPlace(r);
      if (w.down) limbs(r, [[0, { lu: 138, ll: 18, ru: 138, rl: 18, hd: -3 }], [0.5, { lu: 150, ll: 6, ru: 150, rl: 6, hd: 3 }]], (T / 0.9) % 1);
    },
    seesaw(r, s) {
      const b = s.beam, two = Object.values(room.people).filter((p) => p.ride && p.station?.table === s.table).length > 1;
      const c = Math.cos(T * 1.9), a = two ? b.tilt * Math.sign(c) * Math.abs(c) ** 0.7 : s.side * (b.tilt - 2.5 * Math.max(0, Math.sin(T * 3)));
      for (const [i, [x1, y1, x2, y2, dx]] of b.clean.entries()) bit("seesaw" + i, () => cut(box(x1, y1, x2, y2), dx));
      bit("seesawf", () => cut(b.foot, 0, 0, 2));
      const plank = bit("seesawp", () => cut(b.plank, 0, 0, 3)), xs = b.plank.map((p) => p[0]), ys = b.plank.map((p) => p[1]);
      const x0 = Math.min(...xs), y0 = Math.min(...ys), [px, py] = b.at;
      plank.style.transformOrigin = `${(px - x0) / (Math.max(...xs) - x0) * 100}% ${(py - y0) / (Math.max(...ys) - y0) * 100}%`;
      plank.style.transform = `rotate(${a - b.tilt}deg)`;
      const rad = a * Math.PI / 180, br = b.r[s.side < 0 ? 0 : 1];
      r.el.style.translate = `${s.side * br * (Math.cos(rad) - 1) * stage.clientWidth}px ${s.side * br * Math.sin(rad) * stage.clientWidth}px`;
    },
    // on their knees, a sandcastle growing under their hands
    sand(r) {
      const [p] = cycle(r, 1.5), w = r.ride, h = height(r);
      w.t = (w.t || 0) + w.dt;
      limbs(r, [[0, { sq: 1, lu: -6, ll: -52, ru: 14, rl: -40, hd: 6, bend: -3 }], [0.5, { sq: 1, lu: 14, ll: -40, ru: -6, rl: -52, hd: 2, bend: 3 }]], p);
      const c = bit("castle" + r.station.fx, make("fac-castle", '<svg viewBox="0 0 34 24"><path d="M1 23V13h2v2h2v-2h2v2h2v-2h2v3h2V7h2v2h2V7h2v2h2V7h2v9h2v-3h2v2h2v-2h2v2h2v-2h1v10z"/><path class="d" d="M15 23v-5q2-3 4 0v5zM5 19h2v2H5zM27 19h2v2h-2z"/><path class="f" d="M17 7V1l6 2-5 2v2z"/></svg>'));
      put(c, r.fx, r.fy + h * 0.13, above(r) + 2);
      c.style.width = h / ASPECT * 0.6 * 100 + "%";
      c.style.transform = `translate(-50%, -100%) scale(1, ${mix(0.25, 1, clamp(w.t / 30))})`;
      c.classList.toggle("done", w.t > 30);
    },
    lookout(r, s) {
      if (s.loop[r.ride.leg || 0][0] !== "stay") return MOVES.slide(r, s);
      if (r.el.dataset.act !== "lookout") { r.el.dataset.act = "lookout"; pose(r, 0, 1, 0); }
      const [p] = cycle(r, 3.2);
      limbs(r, [[0, { lu: 12, ll: 20, ru: 12, rl: 20, hd: 0 }], [0.25, { lu: 148, ll: 26, ru: 12, rl: 30, hd: -4 }], [0.37, { lu: 140, ll: -14, ru: 12, rl: 30, hd: 3 }], [0.5, { lu: 148, ll: 26, ru: 12, rl: 30, hd: -4 }], [0.62, { lu: 140, ll: -14, ru: 12, rl: 30, hd: 3 }], [0.8, { lu: 12, ll: 20, ru: 12, rl: 20, hd: 0 }]], p);
    },
    // bounce it, up, throw: through the hoop, or off the rim
    shoot(r, s) {
      const [p, n] = cycle(r, 6), h = height(r), d = s.mirror ? 1 : -1, wd = h / ASPECT, good = hash(r.id + n) % 5 < 3, [hx, hy] = s.hoop, [gx, gy] = s.land;
      const hand = [r.fx + d * wd * 0.33, r.fy - h * 0.42], top = [r.fx + d * wd * 0.12, r.fy - h * 1.06], ball = bit("ball" + s.fx, make("fac-ball"));
      let x, y;
      const arc = (a, b, k, rise) => { x = mix(a[0], b[0], k); y = mix(a[1], b[1], k) - rise * 4 * k * (1 - k); };
      if (p < 0.4) { x = hand[0]; y = mix(r.fy - h * 0.04, hand[1], Math.abs(Math.sin(p / 0.4 * Math.PI * 4 + Math.PI / 2))); }
      else if (p < 0.5) arc(hand, top, ease((p - 0.4) / 0.1), 0);
      else if (p < 0.55) [x, y] = top;
      else if (p < 0.7) arc(top, [hx + (good ? 0 : -d * 0.004), hy - 0.002], (p - 0.55) / 0.15, 0.05);
      else if (p < 0.78) { if (good) arc([hx, hy], [hx, gy], ((p - 0.7) / 0.08) ** 1.6, 0); else arc([hx - d * 0.004, hy], [gx - d * 0.012, gy + 0.004], (p - 0.7) / 0.08, 0.018); }
      else { const k = (p - 0.78) / 0.22, a = good ? [hx, gy] : [gx - d * 0.012, gy + 0.004]; x = mix(a[0], hand[0], k); y = mix(a[1], r.fy - h * 0.04, k) - Math.abs(Math.sin(k * Math.PI * 2.5)) * h * 0.4 * (1 - k * 0.3); }
      put(ball, x, y, above(r) + 1);
      ball.style.rotate = -d * p * 1400 + "deg";
      ball.style.setProperty("--b", personH() * stage.clientHeight * 0.2 + "px");
      const low = { lu: 40, ll: 22, ru: -4, rl: -30, hd: 0, sq: 0.12 }, up = { lu: 58, ll: 6, ru: -4, rl: -30, hd: 0, sq: 0.12 };
      limbs(r, [[0, up], [0.05, low], [0.1, up], [0.15, low], [0.2, up], [0.25, low], [0.3, up], [0.35, low], [0.41, up], [0.49, { lu: 96, ll: 74, ru: -96, rl: -74, hd: -5, sq: 0.35 }], [0.55, { lu: 128, ll: 20, ru: -110, rl: -50, hd: -7, sq: 0 }],
        [0.68, { lu: 122, ll: 10, ru: -100, rl: -40, hd: -7, sq: 0 }], [0.76, good ? { lu: 150, ll: 10, ru: 150, rl: 10, hd: 0, sq: 0 } : { lu: 20, ll: 100, ru: 20, rl: 100, hd: 6, sq: 0 }], [0.9, low]], p);
    },
    // the line out on the water; now and then one bites
    fish(r, s) {
      const [p, n] = cycle(r, 17), h = height(r), wd = h / ASPECT, d = s.mirror ? 1 : -1, W = 2400, H = 1792;
      const pull = p > 0.86 ? Math.sin((p - 0.86) / 0.14 * Math.PI) : p < 0.06 ? 1 - p / 0.06 : 0, bite = p > 0.78 && p < 0.86;
      const grip = [r.fx + d * wd * 0.33, r.fy - h * 0.4], tip = [r.fx + d * wd * mix(1.02, 0.7, pull), r.fy - h * mix(0.98, 1.4, pull) + (bite ? h * 0.09 * Math.sin(T * 26) : 0)];
      const out = pull ? [mix(s.float[0], tip[0], pull * 0.8), mix(s.float[1], r.fy - h * 0.5, pull)] : [s.float[0], s.float[1] + 0.0012 * Math.sin(T * 1.7) + (bite ? 0.003 * Math.abs(Math.sin(T * 13)) : 0)];
      const el = bit("fish" + s.fx, make("fac-line", `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none"><path class="ln"/><path class="rod o"/><path class="rod"/><circle r="3.2"/></svg><b>🐟</b>`));
      const P = (q) => `${(q[0] * W).toFixed(1)} ${(q[1] * H).toFixed(1)}`, back = [grip[0] - d * wd * 0.2, grip[1] + h * 0.12];
      const [ln, o, rod, dot] = el.firstChild.children;
      ln.setAttribute("d", `M${P(tip)} Q${P([mix(tip[0], out[0], 0.75), mix(tip[1], out[1], pull ? 0.5 : 0.45)])} ${P(out)}`);
      for (const e of [o, rod]) e.setAttribute("d", `M${P(back)} Q${P([mix(grip[0], tip[0], 0.6), mix(grip[1], tip[1], 0.72)])} ${P(tip)}`);
      dot.setAttribute("cx", out[0] * W); dot.setAttribute("cy", out[1] * H);
      const fish = el.lastChild, caught = p > 0.86 && hash(r.id + n) % 3 > 0;
      fish.style.display = caught ? "" : "none";
      fish.style.fontSize = h * stage.clientHeight * 0.26 + "px";
      put(fish, out[0], out[1] + 0.003);
      el.style.zIndex = above(r);
      limbs(r, [[0, { lu: 84, ll: 40, ru: -70, rl: -60, hd: -4 }], [0.08, { lu: 50, ll: 34, ru: -34, rl: -62, hd: 2 }], [0.45, { lu: 47, ll: 38, ru: -32, rl: -64, hd: 5 }], [0.8, { lu: 50, ll: 34, ru: -34, rl: -62, hd: 0 }], [0.93, { lu: 88, ll: 40, ru: -74, rl: -58, hd: -6 }]], p);
    },
    feed(r, s) {
      const [p] = cycle(r, 4.6), h = height(r), wd = h / ASPECT, d = s.mirror ? 1 : -1, k = clamp((p - 0.36) / 0.22);
      limbs(r, [[0, { lu: 8, ll: -20, ru: -14, rl: -80, hd: 5 }], [0.2, { lu: -30, ll: -90, ru: -14, rl: -80, hd: 7 }], [0.36, { lu: 92, ll: 10, ru: -14, rl: -80, hd: -5 }], [0.6, { lu: 20, ll: 0, ru: -14, rl: -80, hd: -3 }], [0.8, { lu: 8, ll: -20, ru: -14, rl: -80, hd: 4 }]], p);
      const el = bit("crumb" + s.fx, make("fac-crumbs", "<i></i><i></i><i></i>")), a = [r.fx + d * wd * 0.4, r.fy - h * 0.55];
      [...el.children].forEach((c, i) => {
        const b = [s.to[0] + (i - 1) * 0.005, s.to[1] + (i % 2) * 0.006];
        put(c, mix(a[0], b[0], k), mix(a[1], b[1], k) - 0.018 * 4 * k * (1 - k));
        c.style.opacity = k > 0 && p < 0.92 ? 1 : 0;
      });
      el.style.zIndex = above(r);
    },
    maze(r, s) { MOVES.slide(r, s); },
    flume(r, s) { MOVES.slide(r, s); },
    sing() {}, guitar() {}, roast() {},
    // on a horse, or in a cabin: they get on when theirs comes by the front (turn() moves them)
    ride(r, s) {
      const w = r.ride, t = turning[s.on];
      if (!t) return;
      if (s.on === "wheel") {
        const a = t.a + s.n / 8 * 6.283, low = Math.cos(a) > 0.985;                 // 0 = at the bottom
        if (!w.on && !low) return;
        if (!w.on) { w.on = true; r.el.dataset.act = "wheel"; pose(r, 0, 1, 0); r.el.toggleAttribute("data-riding", true); }
        const [x, y] = t.spot(a), h = height(r);
        r.el.style.translate = `${(x - r.fx) * stage.clientWidth}px ${(y + 0.0252 + h * 0.27 - r.fy) * stage.clientHeight}px`;
        r.el.style.zIndex = t.z + 4;
        const p = (T / 3.2) % 1, up = Math.cos(a) < -0.2;                            // up at the top they wave
        limbs(r, up ? [[0, { lu: 138, ll: 30, ru: 6, rl: 30, hd: -4 }], [0.25, { lu: 132, ll: -10, ru: 6, rl: 30, hd: 3 }], [0.5, { lu: 138, ll: 30, ru: 6, rl: 30, hd: -4 }], [0.75, { lu: 132, ll: -10, ru: 6, rl: 30, hd: 3 }]] : [[0, { lu: 6, ll: -40, ru: 6, rl: -40, hd: -3 }], [0.5, { lu: 6, ll: -40, ru: 6, rl: -40, hd: 3 }]], p);
        return;
      }
      const a = t.a + s.n / 6 * 6.283;
      if (!w.on && Math.sin(a) < 0.96) return;
      w.on = true;
      const face = Math.sin(a) > 0 ? "right" : "left", [x, y] = t.spot(a);
      const seat = seatPlace({ at: [x, y - t.saddle], face }), fy = y - t.saddle + (seat.fy - y + t.saddle) * 0.82;      // (drawn a little smaller, about their feet)
      if (r.el._seat?.face !== face) { sitOn(r.el, (w.seat = seat)); r.el.dataset.act = ""; pose(r, face === "right" ? 1 : -1, 0, 0); }
      r.el.style.translate = `${(seat.fx - r.fx) * stage.clientWidth}px ${(fy - r.fy) * stage.clientHeight}px`;
      r.el.toggleAttribute("data-riding", true);
      r.el.style.zIndex = t.depth(a) + 1;
    },
    // their back to you: draw and let go, throw a ring, shoot a cork
    aim(r, s) {
      const bow = s.with === "arrow", gun = s.with === "cork", [p, n] = cycle(r, bow ? 5.5 : 4.2), u = height(r) / 144;
      const at = (x, y) => [r.fx + (x - 48) * u / ASPECT, r.fy - (143 - y) * u];                                   // a point of their own frame (96 x 144), in the picture
      const off = ((hash(r.id + n) % 9) - 4) / 4, near = s.with === "hoop" && (n + hash(r.id)) % 3 ? 0.1 : 1, goal = [s.to[0] + off * 0.004 * near, s.to[1] + ((hash(n + r.id) % 7) - 3) / 3 * 0.005];
      const el = bit("aim" + s.fx, make("fac-aim " + s.with, bow ? `<svg viewBox="-6 -46 12 50">${ARROW(0)}</svg><b></b>` : "<i></i><b></b>")), thing = el.firstChild, pop = el.lastChild;
      const go = 0.55, k = clamp((p - go) / 0.09);
      r.el.style.setProperty("--step", "0%");
      el.style.zIndex = above(r) + 1;
      el.style.setProperty("--b", personH() * stage.clientHeight * 0.2 + "px");
      if (s.with === "hoop") {                                                       // back, and an easy swing up from the hip
        const back = [84, 104], out = [92, 58], rest = [73, 104], q = p < 0.3 ? 0 : p < 0.45 ? ease((p - 0.3) / 0.15) : p < go ? 1 - ease((p - 0.45) / (go - 0.45)) : 0;
        const hand = p < go && p > 0.45 ? [mix(out[0], back[0], q), mix(out[1], back[1], q)] : p >= go && p < 0.7 ? out : p >= 0.7 ? [mix(out[0], rest[0], ease(clamp((p - 0.7) / 0.2))), mix(out[1], rest[1], ease(clamp((p - 0.7) / 0.2)))] : [mix(rest[0], back[0], q), mix(rest[1], back[1], q)];
        backArms(r, [23, 104], hand);
        const from = at(hand[0] + 2, hand[1] - 1);
        put(thing, mix(from[0], goal[0], k), mix(from[1], goal[1], k) - 0.022 * 4 * k * (1 - k));
        thing.style.opacity = p > 0.12 && p < 0.95 ? 1 : 0;
        thing.style.scale = mix(1, 0.8, k);
        pop.style.opacity = 0;
        return;
      }
      // As games draw it from behind: the gun (or the arrow on its bow) stands straight up along the side of
      // the head, the near hand on the grip at the ribs with the elbow down; the far hand is hidden by the body
      const kick = p > go ? Math.max(0, 1 - (p - go) / 0.07) : 0, load = gun ? Math.sin(clamp((p - 0.74) / 0.22) * Math.PI) : 0;
      const grip = [gun ? 73 : 79, (gun ? 97 : 30) + kick * 4 + load * 7], from = at(...grip);
      const angle = Math.atan2((s.to[0] - from[0]) * ASPECT, from[1] - s.to[1]) + Math.sin(T * 1.3) * 0.008 * (p < go ? 1 : 0) + load * 0.16;
      const along = (d) => [grip[0] + Math.sin(angle) * d, grip[1] - Math.cos(angle) * d];
      const pull = bow ? (p < 0.2 ? 0 : p < 0.42 ? ease((p - 0.2) / 0.22) : p < go ? 1 : 0) : 0, string = -8 - 30 * pull;
      const limb = "M-27 9Q-21-2-7-3Q0 1 7-3Q21-2 27 9";
      const tool = `<g transform="translate(${grip[0].toFixed(2)} ${grip[1].toFixed(2)}) rotate(${(angle * 57.296).toFixed(2)})">` + (gun ? `${HELD}</g>`
        : `<path d="M-26 8L0 ${-string}L26 8" fill="none" stroke="#f4ecd8" stroke-width="1.6"/><path d="${limb}" fill="none" stroke="#2f1a10" stroke-width="7.4" stroke-linecap="round"/><path d="${limb}" fill="none" stroke="#b5713d" stroke-width="3.8" stroke-linecap="round"/>${p < go && p > 0.1 ? ARROW(-string) : ""}</g>`);
      const open = p >= go ? ease(clamp((p - go) / 0.05)) * (1 - ease(clamp((p - 0.8) / 0.18))) : 0;           // (the drawing hand flies back past the ear, then down for the next arrow)
      backArms(r, bow ? grip : null, gun ? along(0) : p < go ? along(string) : [mix(along(-38)[0], 88, open), mix(p < 0.8 ? along(-38)[1] : along(-8)[1], 78, open)], tool, gun ? [77, 90 + kick * 3 + load * 5] : null);
      const tip = at(...along(gun ? 97 : 20)), fly = p >= go && (gun ? k < 1 : p < 0.95);
      thing.style.opacity = fly ? 1 : 0;
      thing.style.rotate = angle + "rad";
      thing.style.scale = mix(1, bow ? 0.62 : 0.8, k);
      put(thing, mix(tip[0], goal[0], k), mix(tip[1], goal[1], k));
      const burst = gun ? (p >= go && p < go + 0.035 ? tip : k === 1 && p < go + 0.15 ? goal : null) : null;       // pop! ... and a hit
      pop.style.opacity = burst ? 1 : 0;
      if (burst) put(pop, ...burst);
    },
    // reach up into the tree, an apple comes off, down into the basket at their feet
    pick(r, s) {
      if (s.loop && s.loop[r.ride.leg || 0][0] !== "stay") return MOVES.slide(r, s);
      if (r.el.dataset.act !== "pick") { r.el.dataset.act = "pick"; r.el.style.setProperty("--step", "0%"); }
      const [p] = cycle(r, 4.4), h = height(r), one = s.loop;
      const top0 = [90, 46], low0 = one ? [80, 98] : [84, 102], k0 = p < 0.3 ? ease(p / 0.3) : p < 0.5 ? 1 : 1 - ease(clamp((p - 0.5) / 0.22));
      const hand = [mix(low0[0], top0[0], k0), mix(low0[1], top0[1], k0) - (p > 0.36 && p < 0.5 ? Math.sin((p - 0.36) / 0.14 * Math.PI) * -3 : 0)];
      backArms(r, one ? null : [24, 104], hand);
      const foot = one ? s.from.fy : r.fy, basket = [r.fx + (one ? 0.018 : 0.0125), foot + 0.004];
      const b = bit("basket" + s.fx + s.fy, make("fac-basket", '<svg viewBox="0 0 26 20"><g class="ap"><circle cx="8" cy="7" r="3.4"/><circle cx="14" cy="5.6" r="3.4"/><circle cx="19" cy="7.4" r="3.2"/></g><path d="M3 8h20l-2.4 10h-15z"/><path class="l" d="M4 11.4h18M5 14.8h16"/></svg>'));
      put(b, ...basket, 12 + Math.round(basket[1] * 1000));
      b.classList.toggle("some", (r.ride.t = (r.ride.t || 0) + r.ride.dt) > 6);
      const a = bit("apple" + s.fx + s.fy, make("fac-apple")), inHand = [r.fx + (hand[0] - 48) * h / 144 / ASPECT, r.fy - (143 - hand[1] + 6) * h / 144];
      const q = clamp((p - 0.74) / 0.12), at = [mix(inHand[0], basket[0], q), mix(inHand[1], basket[1] - 0.006, q * q)];
      a.style.opacity = p > 0.3 && p < 0.86 ? 1 : 0;
      put(a, ...at, above(r) + 2);
    },
    // sat in the tyre: rope, tyre and they swing together from the branch
    tyre(r, s) {
      const w = r.ride, [x, y] = s.at, o = tyreAt(s);
      w.t = Math.min(1, (w.t || 0) + w.dt / 5);
      const g = !w.hand && ["gl", "gr"].map((c) => r.el.querySelector(".grip." + c)?.getBoundingClientRect().left);
      if (g && g[0] != null && g[1] > g[0] + 4) w.hand = (g[1] - g[0]) / 2 / stage.getBoundingClientRect().width;
      const th = 13 * w.t * Math.sin(T * 1.9), rad = th * Math.PI / 180, L = (y - TYRE_TOP) * stage.clientHeight;
      o.set(w.hand || 0.0062, th, above(r) - 3);
      r.el.style.translate = `${-Math.sin(rad) * L}px ${(Math.cos(rad) - 1) * L}px`;
      r.el.style.rotate = th + "deg"; r.el.style.transformOrigin = `0 ${(y - r.fy) * stage.clientHeight}px`;      // (where they sit: the box itself is drawn moved by -50% -100%)
      limbs(r, [[0, { lu: 38, ll: 108, lh: 0, ru: 38, rl: 108, rh: 0, hd: -3 }], [0.5, { lu: 38, ll: 108, lh: 0, ru: 38, rl: 108, rh: 0, hd: 3 }]], (T / 3.3) % 1);
    },
    // over the net and back; on their own they keep it up in the air
    volley(r, s) {
      const mate = others(r).find((p) => p.ride && p.station.table === s.table), h = height(r), P = 3.4, t = T / P, p = t % 1, mine = s.side < 0 ? p : (p + 0.5) % 1;     // (each hits at 0 of their own time)
      const hit = { lu: 142, ll: 26, ru: 142, rl: 26, hd: -5, sq: 0 }, ready = { lu: 14, ll: -62, ru: 14, rl: -62, hd: 0, sq: 0.18 }, dip = { lu: 4, ll: -56, ru: 4, rl: -56, hd: -4, sq: 0.36 };      // (hands together low in front, up past the head to hit it)
      limbs(r, mate ? [[0, hit], [0.14, ready], [0.8, ready], [0.92, dip]] : [[0, hit], [0.12, ready], [0.38, dip], [0.5, hit], [0.62, ready], [0.88, dip]], mine);
      if (mate && s.side > 0) return;                                                // (one of the two moves the ball)
      const ball = bit("volley", make("fac-ball volley")), over = (q) => [q.fx, q.fy - height(q) * 1.16];
      const A = over(r), B = mate ? over(mate) : A, k = (p * 2) % 1, [a, b] = mate ? (p < 0.5 ? [A, B] : [B, A]) : [A, A];
      put(ball, mix(a[0], b[0], k), mix(a[1], b[1], k) - (mate ? 0.055 : 0.04) * 4 * k * (1 - k), 12 + Math.round(0.33 * 1000));
      ball.style.setProperty("--b", personH() * stage.clientHeight * 0.2 + "px");
      ball.style.rotate = p * 720 + "deg";
    },
    soak(r, s) {
      const w = r.ride;
      if (!w.wet) { w.wet = true; r.el.classList.add("swimming"); if (!s.hot) r.el.dataset.act = ""; }
      const [p, n] = cycle(r, s.hot ? 7 : 3), look = s.hot ? 0 : hash(r.id + n) % 3 - 1;
      if (!s.hot && w.n !== n) { w.n = n; pose(r, look, look ? 0 : 1, 0); }
      else if (s.hot && w.n == null) { w.n = 0; pose(r, s.fx < 0.24 ? 1 : s.fx > 0.255 ? -1 : 0, s.fy > 0.72 ? -1 : 1, 0); }
    },
    // the pieces on the board: every few seconds one of them moves
    chess(r, s) {
      if (s.face !== "right" && others(r).some((p) => p.ride && p.station.table === s.table)) return;       // (one of the two draws it)
      const n = Math.floor(T / 5), el = bit("chess" + s.table, make("fac-chess", "<i></i>".repeat(12)));
      if (el._n === n) return;
      el._n = n;
      put(el, s.board[0], s.board[1], 2);
      const seen = new Set();
      [...el.children].forEach((c, i) => {
        const last = n - ((n - i) % 12 + 12) % 12, white = i < 6;                    // when this one last moved
        let k = hash(s.table + i + ":" + last) % 24;
        while (seen.has(k)) k = (k + 5) % 24;
        seen.add(k);
        c.className = white ? "w" : "";
        c.style.left = (k % 6 + 0.5) / 6 * 100 + "%"; c.style.top = ((Math.floor(k / 6) + 0.5) / 4) * 100 + "%";
      });
    },
  };

  function on(r) {
    const s = r.station;
    r.ride = { s, dt: 0 };
    if ((s.at || s.beam) && !s.plain) {
      r.ride.seat = place(s);
      sitOn(r.el, r.ride.seat);
      r.el.dataset.act = KINDS.has(s.kind) ? s.kind : "";
      pose(r, r.ride.seat.face === "right" ? 1 : r.ride.seat.face === "left" ? -1 : 0, r.ride.seat.face === "viewer" ? 1 : 0, 0);
    } else pose(r, 0, 1, 0);
    r.el.classList.remove("turned", "walking");
    r.el.dataset.mirror = s.mirror ? "1" : "";
    r.el.toggleAttribute("data-side-on", ["shoot", "fish", "feed", "volley", "roast"].includes(s.kind));
  }
  function off(r) {
    const w = r.ride;
    r.ride = null;
    r.el.style.translate = r.el.style.rotate = r.el.style.transformOrigin = "";
    r.el.style.removeProperty("--sc");
    r.el.removeAttribute("data-riding");
    if (w.wet) r.el.classList.remove("swimming");
    still(r);
    roomPlace(r);
    if (r.station !== w.s) { r.el.dataset.mirror = ""; r.el.toggleAttribute("data-side-on", false); }
    if ((w.seat && r.el._seat === w.seat) || (w.down && r.el._seat === w.down)) sitOn(r.el, null);
  }
  // ---- the Ferris wheel and the carousels
  let turning = {}, turned = null;
  const ART = "/static/assets/interiors/parts/", COLORS = ["#d8423c", "#f0a52e", "#3f9e46", "#3c7fcf", "#d8423c", "#f0a52e", "#3f9e46", "#3c7fcf"];
  function cabin(c) {                                  // roof and posts behind whoever rides, the basket in front
    const dark = `color-mix(in srgb, ${c} 62%, #2a1430)`;
    return [`<svg viewBox="0 0 80 116"><path d="M17 6V80M63 6V80" stroke="#23181f" stroke-width="8"/><path d="M17 6V80M63 6V80" stroke="${c}" stroke-width="4"/><rect x="12" y="60" width="56" height="26" fill="${dark}" stroke="#23181f" stroke-width="3"/></svg>`,
      `<svg viewBox="0 0 80 116"><rect x="5" y="-20" width="70" height="25" rx="9" fill="${c}" stroke="#23181f" stroke-width="4"/><path d="M12 -13h40" stroke="#fff" stroke-opacity=".45" stroke-width="4" stroke-linecap="round"/><path d="M7 -1h66" stroke="${dark}" stroke-width="4"/>
        <path d="M6 72h68v18q-3 22-20 22H26Q9 112 6 90z" fill="${c}" stroke="#23181f" stroke-width="4"/><path d="M8 75h64" stroke="#fff" stroke-opacity=".5" stroke-width="3"/><path d="M8 93h64" stroke="${dark}" stroke-width="3"/><rect x="30" y="80" width="20" height="21" rx="2" fill="${dark}" stroke="#23181f" stroke-width="2.5"/><circle cx="40" cy="90" r="4" fill="#ffe08a"/></svg>`];
  }
  function build(t) {
    const [bx, by, bw, bh] = t.box, base = 12 + Math.round(t.front * 1000), add = (cls, html = "", z = 1) => { const e = make("fac-turn " + cls, html)(); e.style.zIndex = z; return stage.appendChild(e); };
    const place4 = (e, x, y, w, h) => Object.assign(e.style, { left: x * 100 + "%", top: y * 100 + "%", width: w * 100 + "%", height: h * 100 + "%" });
    const o = { els: [], a: hash(t.id) % 6 }, keep = (e) => { o.els.push(e); return e; };
    const img = keep(add("patch")); place4(img, bx, by, bw, bh); img.style.backgroundImage = `url(${ART}${t.art}.webp)`;
    if (t.id === "wheel") {
      o.z = base; const [cx, cy] = t.at, R = t.r;
      o.spot = (a) => [cx + R * Math.sin(a), cy + R * ASPECT * Math.cos(a)];
      const rim = (cls, r) => `<svg class="${cls}" viewBox="-200 -200 400 400">${["o", "i"].map((c) => `<g class="${c}"><circle r="${r}"/><circle r="${r * 0.55}"/>${Array.from({ length: 8 }, (_, i) => `<path d="M0 0L${(r * Math.sin(i / 8 * 6.283)).toFixed(1)} ${(r * Math.cos(i / 8 * 6.283)).toFixed(1)}"/>`).join("")}</g>`).join("")}</svg>`;
      const S = R / 173 * 200, wh = (e, dy) => place4(e, cx - S, cy - S * ASPECT + dy, 2 * S, 2 * S * ASPECT);
      o.back = keep(add("rim far", rim("", 173), base - 6)); wh(o.back, -0.0135);
      o.rim = keep(add("rim", rim("", 173), base + 1)); wh(o.rim, 0);
      const legs = keep(add("legs", '<svg viewBox="-200 -200 400 400"><g class="o"><path d="M0 0L-105 252M0 0L105 252"/></g><g class="i"><path d="M0 0L-105 252M0 0L105 252"/></g><circle r="24" fill="#a03a30" stroke="#2b2026" stroke-width="5"/><path d="M0-14L4-5 14-4 6 3 9 13 0 7-9 13-6 3-14-4-4-5z" fill="#ffd56a"/></svg>', base + 2)); wh(legs, 0);
      o.cabins = COLORS.map((c) => cabin(c).map((h, i) => keep(add("cabin", h, base + (i ? 5 : 3)))));
    } else {
      const [cx, cy] = t.at, [rx, ry] = t.r, u = t.box[2] / 600, v = t.box[3] / 600;
      o.saddle = 57 * v;
      o.spot = (a) => [cx + rx * Math.cos(a), cy + ry * Math.sin(a) + (o.bob?.(a) || 0)];
      o.bob = (a) => 0.0028 * Math.sin(T * 2.2 + Math.round((a - o.a) / 1.047) * 2);
      o.depth = (a) => base - 30 + Math.round(12 * Math.sin(a)) * 2;
      o.horses = Array.from({ length: 6 }, (_, i) => { const e = keep(add("horse", '<b></b><i></i>')); e.style.width = 126 * u * 100 + "%"; e.style.height = 105 * v * 100 + "%"; e.lastChild.style.filter = `hue-rotate(${[0, 205, 95, 280, 45, 150][i]}deg)`; return e; });
      const col = keep(add("post", "", base - 30)); place4(col, bx + 238 * u, by + 300 * v, 124 * u, 122 * v);
      Object.assign(col.style, { backgroundImage: `url(${ART}${t.art}.webp)`, backgroundSize: `${600 / 124 * 100}% ${600 / 122 * 100}%`, backgroundPosition: `${238 / (600 - 124) * 100}% ${300 / (600 - 122) * 100}%` });
      const roof = keep(cut(t.roof.map(([x, y]) => [bx + x * u, by + y * v]), 0, 0, base)); roof.classList.add("fac-turn"); stage.appendChild(roof);
    }
    return o;
  }
  function turn(dt) {
    const key = room.loc ? room.loc.id : null;
    if (turned !== key) { for (const o of Object.values(turning)) o.els.forEach((e) => e.remove()); turning = {}; turned = key; for (const t of TURNS[room.loc?.type] || []) turning[t.id] = build(t); }
    const go = pace() > 0 ? dt * Math.min(3, pace()) ** 0.5 : 0;
    for (const [id, o] of Object.entries(turning)) {
      if (id === "wheel") {
        o.a += go * 0.2;
        for (const e of [o.rim, o.back]) e.style.rotate = -o.a * 57.296 + "deg";
        o.cabins.forEach((two, i) => { const [x, y] = o.spot(o.a + i / 8 * 6.283); for (const e of two) put(e, x, y); });
      } else {
        o.a -= go * 0.55;
        o.horses.forEach((e, i) => { const a = o.a + i / 6 * 6.283, [x, y] = o.spot(a); put(e, x, y, o.depth(a)); e.style.scale = Math.sin(a) > 0 ? "" : "-1 1"; });
      }
    }
  }
  // the tyre on its two ropes: hangs there still until somebody swings on it
  const TYRE_TOP = 0.5035;
  let tyreEl = null;
  function tyreAt(s) {
    if (!tyreEl?.isConnected) {
      tyreEl = stage.appendChild(make("fac-tyre", '<i></i><i></i><svg viewBox="0 0 60 24"><ellipse cx="30" cy="13" rx="28" ry="10" fill="#1d1d23"/><ellipse cx="30" cy="10" rx="28" ry="9" fill="#4a4b55" stroke="#1d1d23" stroke-width="2.4"/><ellipse cx="30" cy="10" rx="14" ry="3.8" fill="#26262c" stroke="#1d1d23" stroke-width="1.6"/><path d="M8 6Q18 2.4 30 2.6" fill="none" stroke="#7f818d" stroke-width="1.6"/></svg>')());
      Object.assign(tyreEl.style, { left: s.at[0] * 100 + "%", top: TYRE_TOP * 100 + "%", height: (s.at[1] + 0.004 - TYRE_TOP) * 100 + "%" });
      tyreEl.set = (hand, th, z) => { tyreEl.style.width = hand * 200 + "%"; tyreEl.style.rotate = th + "deg"; tyreEl.style.zIndex = z; };
    }
    return tyreEl;
  }
  // the things that lie there until somebody takes them up
  let lying = [], ladder = null;
  const LADDER = [[0.7462, 0.4350], [0.7385, 0.3660]];               // up the back of the water slide: foot, top
  function lie() {
    if (!all().some((s) => s.kind === "flume")) { ladder?.remove(); ladder = null; }
    else if (!ladder?.isConnected) {
      const [[x, y], [tx, ty]] = LADDER, w = (tx - x) * stage.clientWidth, h = (y - ty) * stage.clientHeight;
      ladder = stage.appendChild(make("fac-ladder")());
      put(ladder, x, y, 12 + Math.round(ty * 1000));
      Object.assign(ladder.style, { height: Math.hypot(w, h) / stage.clientHeight * 100 + "%", rotate: Math.atan2(w, h) * 57.296 + "deg" });
    }
    const spots = all().filter((s) => s.with === "cork");
    if (lying.length !== spots.length || lying.some((e) => !e.isConnected)) {
      lying.forEach((e) => e.remove());
      lying = spots.map((s, i) => { const e = stage.appendChild(make("fac-lying", `<svg viewBox="-48 -14 96 28"><g transform="translate(-14 0) rotate(${i ? 84 : 78})">${GUN}</g></svg>`)()); put(e, s.lies[0], s.lies[1], 3); return e; });
    }
    const tyre = all().find((s) => s.kind === "tyre");
    if (!tyre) { tyreEl?.remove(); tyreEl = null; }
    else if (!Object.values(room.people).some((r) => r.ride && r.station === tyre)) tyreAt(tyre).set(0.0062, 2 * Math.sin(T * 0.9), 12 + Math.round(tyre.at[1] * 1000));
    spots.forEach((s, i) => { lying[i].style.opacity = Object.values(room.people).some((r) => r.ride && r.station === s) ? 0 : 1; });
  }
  const using = (r) => r.station && MOVES[r.station.kind] && !r.path?.length && !r.leaving && r.el.dataset.work === r.station.kind && !r.el.classList.contains("away");
  // is this person on something now (they stay on it: no strolling, no turning round)
  const busy = (r) => !!r.ride;
  function step(dt) {
    const v = pace();
    T += dt * Math.min(3, v) ** 0.5 * (v > 0 ? 1 : 0);
    for (const b of Object.values(bits)) b._on = false;
    turn(dt);
    lie();
    for (const r of Object.values(room.people)) {
      const at = using(r) && (r.ride?.s === r.station || Math.hypot(place(r.station).fx - r.fx, place(r.station).fy - r.fy) < 0.02);
      if (r.ride && (!at || r.ride.s !== r.station)) off(r);
      if (!at) continue;
      if (!r.ride) on(r);
      r.ride.dt = v > 0 ? dt * Math.min(3, v) ** 0.5 : 0;
      MOVES[r.station.kind](r, r.station);
    }
    for (const [k, b] of Object.entries(bits)) if (!b._on) { b.remove(); delete bits[k]; }
  }
  // the facilities you can click on, each with what it offers
  function drawSpots(offers, use) {
    stage.querySelectorAll(".fac-spot, .fac-over").forEach((e) => e.remove());
    for (const [x, y] of PARASOLS[room.loc?.type] || []) {
      const dome = Array.from({ length: 24 }, (_, i) => { const a = i / 24 * 6.283; return [x + 0.0197 * Math.cos(a), y + 0.0148 * Math.sin(a)]; });
      const el = cut(dome, 0, 0, 12 + Math.round((y + 0.06) * 1000));
      el.classList.add("fac-over");
      stage.appendChild(el);
    }
    for (const [fn, x1, y1, x2, y2] of SPOTS[room.loc?.type] || []) {
      const f = offers.find((o) => o.id === fn);
      if (!f) continue;
      const el = document.createElement("button");
      el.type = "button"; el.className = "fac-spot"; el.tabIndex = -1;
      el.dataset.label = `${f.icon} ${f.label}${f.price ? ` 🪙${f.price}` : ""}`;
      el.setAttribute("aria-label", f.label);
      Object.assign(el.style, { left: x1 * 100 + "%", top: y1 * 100 + "%", width: (x2 - x1) * 100 + "%", height: (y2 - y1) * 100 + "%" });
      el.addEventListener("click", () => use(fn));
      stage.appendChild(el);
    }
  }
  const clear = () => { for (const o of Object.values(turning)) o.els.forEach((e) => e.remove()); turning = {}; turned = null; for (const b of Object.values(bits)) b.remove(); bits = {}; stage.querySelectorAll(".fac-spot, .fac-over").forEach((e) => e.remove()); };
  return { take, wants, forFunction, place, step, busy, drawSpots, clear, has: () => !!all().length, KINDS, PLACES };
};

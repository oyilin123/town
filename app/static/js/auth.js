// Login / register page: residents take turns greeting you, your name tag follows
// what you type, plus live checks (username free?, password strength, passwords match).
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const town = window.TOWN_NAME || "town";

  // ---------------------------------------------------------------- greetings
  const cast = [...document.querySelectorAll(".cast-member[data-name]")];
  const extras = [
    `Welcome to ${town}!`,
    "Oh! Are you the newcomer?",
    "Pick a good name. Everyone will be talking about it by dinner.",
    "Come by sometime, I'll be around.",
    "The Maple Festival is coming up, you know.",
  ];
  let turn = 0;
  function greet() {
    if (!cast.length) return;
    cast.forEach((c) => c.classList.remove("talking"));
    const who = cast[turn % cast.length];
    const own = who.dataset.line;
    const line = turn % 2 === 0 && own ? `${own} ${extras[turn % extras.length]}` : extras[(turn * 3 + 1) % extras.length];
    who.classList.add("talking");
    $("speech-name").textContent = `${who.dataset.name} (${who.dataset.job})`;
    $("speech-text").textContent = line;
    const speech = $("speech"), stage = $("stage");
    // put the bubble above whoever is talking, but keep it inside the stage
    const center = who.offsetLeft + who.offsetWidth / 2 + who.parentElement.offsetLeft;
    const half = Math.min(speech.offsetWidth, stage.clientWidth) / 2;
    speech.style.left = Math.max(half + 4, Math.min(stage.clientWidth - half - 4, center)) + "px";
    speech.style.setProperty("--tail", `${center - parseFloat(speech.style.left) + speech.offsetWidth / 2}px`);
    speech.classList.remove("show");
    void speech.offsetWidth;                         // restart the pop-in animation
    speech.classList.add("show");
    turn++;
  }
  greet();
  setInterval(greet, 4200);

  // ---------------------------------------------------------------- show / hide password
  document.querySelectorAll(".pw-toggle").forEach((btn) => {
    btn.addEventListener("click", () => {
      const input = $(btn.dataset.target);
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      btn.textContent = show ? "Hide" : "Show";
      btn.setAttribute("aria-label", show ? "Hide password" : "Show password");
    });
  });

  const form = $("register-form");
  if (!form) return;                                 // login page stops here

  // ---------------------------------------------------------------- name tag
  const user = $("username"), display = $("display_name"), tag = $("player-tag");
  const updateTag = () => { tag.textContent = display.value.trim() || user.value.trim() || "You"; };
  user.addEventListener("input", updateTag);
  display.addEventListener("input", updateTag);
  updateTag();

  // ---------------------------------------------------------------- username check
  const uHint = $("username-hint");
  const setHint = (el, text, state) => { el.textContent = text; el.dataset.state = state || ""; };
  let timer = null, lastAsked = "";
  user.addEventListener("input", () => {
    clearTimeout(timer);
    const name = user.value.trim();
    if (!name) return setHint(uHint, "3-20 letters, digits or underscores");
    if (!/^[A-Za-z0-9_]{3,20}$/.test(name)) return setHint(uHint, "Use 3-20 letters, digits or underscores", "bad");
    setHint(uHint, "Checking...", "");
    timer = setTimeout(async () => {
      lastAsked = name;
      try {
        const r = await fetch(`/api/username?u=${encodeURIComponent(name)}`);
        const d = await r.json();
        if (lastAsked !== user.value.trim()) return;  // user kept typing
        d.available ? setHint(uHint, `"${name}" is free`, "good") : setHint(uHint, `"${name}" is already taken`, "bad");
      } catch (_) { setHint(uHint, "3-20 letters, digits or underscores"); }
    }, 350);
  });

  // ---------------------------------------------------------------- password strength
  const pw = $("password"), confirm = $("confirm"), bar = $("strength-bar"), sHint = $("strength-hint"), cHint = $("confirm-hint");
  const LEVELS = [["Too short", "bad"], ["Weak", "bad"], ["Okay", "ok"], ["Good", "good"], ["Strong", "good"]];
  function strength(p) {
    if (p.length < 6) return 0;
    let s = 1;
    if (p.length >= 10) s++;
    if (/[a-z]/.test(p) && /[A-Z]/.test(p)) s++;
    if (/\d/.test(p) && /[^A-Za-z0-9]/.test(p)) s++;
    else if (/\d/.test(p) || /[^A-Za-z0-9]/.test(p)) s += 0.5;
    return Math.min(4, Math.floor(s));
  }
  function checkPw() {
    const p = pw.value;
    if (!p) { bar.style.width = "0"; setHint(sHint, "At least 6 characters"); }
    else {
      const s = strength(p);
      bar.style.width = `${(s + 1) * 20}%`;
      bar.dataset.level = s;
      setHint(sHint, LEVELS[s][0], LEVELS[s][1]);
    }
    if (!confirm.value) setHint(cHint, "\u00a0");
    else if (confirm.value === p) setHint(cHint, "Passwords match", "good");
    else setHint(cHint, "Passwords don't match yet", "bad");
  }
  pw.addEventListener("input", checkPw);
  confirm.addEventListener("input", checkPw);

  // a little hop when you submit
  form.addEventListener("submit", () => document.querySelector(".is-player")?.classList.add("hop"));
})();

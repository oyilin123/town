# Sim Village API design (v1, implemented)

> Implemented in `app/api.py` (endpoints) and `app/game.py` (game rules). Tests: `tests/test_api.py`.

The front end (map, chat box, log panel, user profile) and the back end (Flask + Firestore + LLM)
talk only through the endpoints below. Once the contract is fixed, both sides can be built independently.

## 0. Conventions

| Item | Rule |
|---|---|
| Style | RESTful: **GET** only reads; **POST** creates (send a message, move once); **PATCH** changes some fields of an existing object |
| Format | Request and response bodies are JSON, `Content-Type: application/json`, UTF-8 |
| Identity | Logged-in users are identified by the Flask session cookie. No username or password is ever sent to these endpoints. Guests get a session too (section 1) |
| Coordinates | Pixels. The top-left of the map is (0, 0), x grows right, y grows down. The map is 2400 x 1500 |
| Time | `ts`: real time, ISO 8601 string in UTC, e.g. `"2026-12-14T21:05:00Z"`. `game_time`: in-game time, `"HH:MM"` |
| Ids | Strings. Places and NPCs use readable ids (`bakery`, `alice`). Players are `player:<username>`, guests `guest:<random>` |
| Errors | HTTP status + one error body shape: `{"error": {"code": "login_required", "message": "..."}}` |

Status codes used: `200` OK, `201` created, `304` not modified, `400` bad input, `401` login required,
`403` not allowed, `404` not found, `429` too fast.

---

## 1. Accounts

Register, log in and log out are HTML form pages in `app/auth.py` (session cookie, salted password hashes).

| Method | Path | What it does |
|---|---|---|
| GET/POST | `/register` | Sign-up page / submit sign-up |
| GET/POST | `/login` | Login page / submit login |
| POST | `/logout` | Log out |
| POST | `/logout?switch=1` | **Switch account**: log out and go straight back to the login page |
| GET | `/api/username?u=<name>` | Live check on the sign-up form: `{"valid": bool, "available": bool}` |
| GET | `/api/me` | Who is playing (top-right profile). Returns a guest identity when not logged in, never 401 |

**Guest mode**: without logging in you can look at the map and send a few messages. The remaining count
lives in the server-side session (default 3, env `GUEST_MESSAGES`), not only in the browser, so refreshing
the page does not reset it. When it runs out, `POST /api/messages` returns `401 login_required` and the
page shows a login box. Guest messages **do not change the shared world**: NPC moods stay the same, and the
guest's friendships, position and log are kept only in the guest's own session.

### `GET /api/me`

Input: none. Returns `200`:

```json
{
  "id": "player:alex",
  "username": "alex",
  "display_name": "Alex",
  "guest": false,
  "points": 120,
  "current_location": "player_home",
  "guest_messages_left": null,
  "admin": false
}
```

| Field | Type | Meaning |
|---|---|---|
| `id` | string | `player:<username>` or `guest:<random>` |
| `username` | string \| null | null for guests |
| `display_name` | string | `"Guest"` for guests |
| `guest` | bool | Is this a guest |
| `points` | int | Score; 0 for guests |
| `current_location` | string | Location id |
| `guest_messages_left` | int \| null | Messages a guest may still send; null when logged in |
| `admin` | bool | Username is listed in env `ADMIN_USERS`; the page then shows "Hide this building" |

---

## 2. Map `GET /api/map`

Things on the map that **rarely change**: size, background, roads, the creek, districts, empty lots,
buildings, decorations, the walk graph, spawn point.

> **Why are people a separate endpoint (section 3)?** The map is big and almost never changes, so the
> browser loads it once. People move after every message, so they are fetched often. If both were in one
> response, every step anyone took would resend the whole map.

Input (optional query parameter):

| Parameter | Type | Meaning |
|---|---|---|
| `version` | int | The map version the browser already has. If it matches, the server answers `304 Not Modified` with no body |

Returns `200`:

```json
{
  "version": 3,
  "town": {"name": "Maple Creek", "background": "Maple Creek is a small town of about three hundred people..."},
  "width": 2400,
  "height": 1500,
  "background_url": "https://storage.googleapis.com/ai-town-assets-12b43069/map/village.png",
  "outskirts_url": "https://storage.googleapis.com/ai-town-assets-12b43069/map/outskirts.webp",
  "wilds_url": "https://storage.googleapis.com/ai-town-assets-12b43069/map/wilds.webp",
  "player_avatar_url": "https://storage.googleapis.com/ai-town-assets-12b43069/npcs/player.png",
  "roads": [{"id": "main_street", "name": "Main Street", "kind": "street", "width": 60,
             "points": ["west_gate", "lane_jct", {"x": 560, "y": 745}, "plaza_w"]}],
  "junctions": {"plaza_w": {"x": 880, "y": 700}},
  "plaza": {"cx": 1000, "cy": 700, "r": 120},
  "water": [{"id": "creek", "name": "Maple Creek", "width": 54, "points": [{"x": 1800, "y": -20}]}],
  "districts": [
    {"id": "town_center", "name": "Town Center", "open": true, "x": 470, "y": 400, "width": 1230, "height": 400}
  ],
  "lots": [{"id": "lot_creekside", "district": "creekside", "x": 2220, "y": 440, "width": 150, "height": 150}],
  "locations": [
    {
      "id": "bakery", "type": "bakery", "name": "Bakery",
      "description": "Alice's bakery. Famous for its maple cinnamon rolls.",
      "image_url": "https://storage.googleapis.com/.../locations/bakery.png",
      "x": 680, "y": 500, "width": 160, "height": 160,
      "visible": true, "district": "town_center", "door": null,
      "indoor": true, "capacity": 6,
      "interior_url": "https://storage.googleapis.com/.../interiors/bakery.jpg"
    }
  ],
  "decorations": [],
  "nav": {
    "nodes": {"plaza_w": [880, 700], "door:bakery": [760, 660], "join:bakery": [758, 713]},
    "edges": [["door:bakery", "join:bakery"], ["join:bakery", "plaza_w"]],
    "doors": {"bakery": "door:bakery"},
    "footpaths": [[[760, 660], [758, 713]]]
  },
  "spawn": {"location_id": "player_home", "x": 395, "y": 595}
}
```

| Field | Type | Meaning |
|---|---|---|
| `version` | int | Goes up by 1 every time the map is changed |
| `woods` | object[] | Boxes (`x`, `y`, `width`, `height`) where the page plants trees thickly: land kept for later |
| `outskirts_url` | string | The land right around the town: a picture of 3 x 3 squares of `width` x `height`, at half size, with the town in the middle one (town coordinates start at the town's top-left corner, so the land around it has negative coordinates or ones past `width` / `height`) |
| `wilds_url` | string | The land beyond that picture, a tile that repeats without a seam. The land has no edge: the town can grow any way for as long as you like. What limits it is the size of a save (Firestore: 1 MiB; 60 expansions with 300 houses take about 200 KB) |
| `roads` | array | Roads as control points; the server smooths them into curves. A point is `{"x","y"}` or the name of a shared `junction` (that is how roads connect). `kind`: `street` / `lane` / `path` / `plaza`. `path`: the smoothed road as `[x, y]` pairs. The player walks only on roads (within `width` / 2 of `path`), the plaza, the little paths to the doors (`nav.footpaths`) and inside open-air places: not on the grass |
| `water` | array | The creek, same point format, plus `path`: the smoothed line as `[x, y]` pairs. Bridges are painted wherever a road crosses it; the page draws ripples flowing along `path` |
| `districts` | array | Named parts of town that are open. Areas kept for future growth (`open: false` in the seed) are not sent: players just see woods there, no sign |
| `lots` | array | Empty plots kept free for future buildings (no trees grow on them). Clicking one shows "Empty lot" |
| `locations[].visible` | bool | Whether the building is shown or hidden (meeting requirement: "houses can be shown / hidden") |
| `locations[].district` | string | Which district it belongs to |
| `locations[].door` | object or null | Front door `{"x","y"}`. `null` = bottom centre of the picture. It may add `"via": [{"x","y"}, ...]`: bends the door's path takes first (around a fence or a flower bed) before it heads for the road. The door is also the building's depth line: someone standing below it is drawn in front of the house, someone above it behind |
| `locations[].indoor` | bool | `false` for open-air places (farm, park, square, fair, pool): you walk straight into them |
| `locations[].floor_url` | string | Where people can walk in that room: a small black-and-white grid laid over the room picture, white = floor. Furniture and walls are black, so nobody walks through them; people find their way around the furniture on it |
| `locations[].interior_url` | string | Picture of the inside (made by `scripts/make_interiors_ai.py`). Walking into the door opens it as a room you walk around in; walking out of its door takes you back to the street. `""` for open-air places |
| `locations[].functions` | array | What the building is for: `{"id", "kind", "icon", "label", "minutes", "effects", "points", "cures", "owner_only"}`. `kind` is `eat` / `sleep` / `heal` / `fun` / `work` / `visit`; `effects` change needs (e.g. `{"hunger": -45}`); `owner_only` = only residents (sleep / cook at home). Full list: [buildings.md](buildings.md) |
| `decorations` | array | Reserved for things drawn on top of the map at run time (`{"id","kind","x","y"}`). Trees, lamps and bushes are currently painted into the background, so it is empty |
| `nav` | object | Walk graph, computed by the server from `roads` + every door (`app/townmap.py`). `doors` maps a location to its node; each door is joined to the nearest road automatically (straight down when a road is close). `footpaths`: one line per door, `[door, bends..., road]`, drawn on the map and walkable. The page walks people along the shortest path |
| `spawn` | object | Where new players start |
| `roads[].added` | bool | Grown in god mode: the page draws it (the others are painted into the pictures). Such a road also has `surface` (`cobble` / `dirt` / `stone` / `gravel`), `shape`, `side` (which side of town) and `heading` (which way it grows) |
| `locations[].ruined` | bool | Collapsed in god mode: drawn grey and broken, no functions, nobody goes in |
| `locations[].added` | bool | Built in god mode; the page draws its door path too |
| `locations[].tint` | int | Degrees of hue shift for the picture (a new house reuses a town picture in another colour) |
| `graves` | array | People who died in god mode: `{"id","name","x","y","day","time","cause","words"}` |

---

## 3. People `GET /api/people`

Everyone who moves on the map: the NPCs and the player. The page fetches this every 3 seconds.

Input (optional query parameter):

| Parameter | Type | Meaning |
|---|---|---|
| `idle` | int | Game minutes since the player last touched anything (the page counts them). From 60 on the character may look after themselves, see 6d |
| `since` | int | (Reserved) only changes newer than this world version. With 20 NPCs, v1 always returns everyone |

Returns `200`:

```json
{
  "world_version": 42,
  "game_time": "08:30",
  "game_speed": 1,
  "npcs": [
    {
      "id": "alice", "name": "Alice", "occupation": "Baker",
      "avatar_url": "https://.../npcs/alice.png",
      "location_id": "bakery", "x": 600, "y": 240,
      "activity": "Baking and opening the shop", "anim": "idle", "mood": 60,
      "workplace": "bakery"
    }
  ],
  "player": {
    "id": "player:alex", "display_name": "Alex",
    "avatar_url": "https://.../npcs/player.png",
    "location_id": "player_home", "x": 365, "y": 240
  }
}
```

| Field | Type | Meaning |
|---|---|---|
| `world_version` | int | World state version; +1 whenever a logged-in player changes something |
| `game_time` | string | In-game time `"HH:MM"`. It decides where each NPC is on their schedule. Computed from the server clock: 1 real second = 1 game minute (`GAME_SPEED`), so a day lasts 24 minutes |
| `game_speed` | number | Game minutes per real second; lets the page keep the clock ticking between fetches |
| `weather` | object | `{"kind", "label", "icon", "intensity", "temp_c", "outdoor_ok"}`. `kind`: `clear` / `cloudy` / `windy` / `fog` / `rain` / `storm`. One plan per game day from a seeded die (`app/weather.py`), so everyone sees the same sky. In rain NPCs skip outdoor places (square, park, festival ground, pool) and stay home, and being out in it raises the chance of catching a cold. The page draws rain, fog, wind-blown leaves, cloud shadows and lightning, plus a day/night tint from `game_time`. Preview any sky with `/village?sky=storm&hour=21` (look only) |
| `npcs[].x, y` | int | Standing point of their current place (its front door). The page spreads people out around it and animates the walk along `nav` |
| `npcs[].anim` | string | Animation for what they are doing. Comes from the schedule entry's optional `"anim"` field, default `"idle"`. The page sets it as `data-anim` on the sprite; names without a CSS animation yet look idle |
| `npcs[].needs` | object | `{"hunger", "energy", "health", "fun", "sick", "icons"}`. hunger 0 = full, the others 100 = good. `icons` are what shows over their head (🤒 sick, 🍽️ hungry, 😴 exhausted). NPCs act on their needs by themselves: sick -> clinic, starving -> nearest food place, exhausted -> home; `activity` then says so ("Grabbing a bite at the Cafe") and `anim` is `eat` / `sick` / `sleep` |
| `npcs[].mood` | int | -100 (furious) to 100 (very happy) |
| `npcs[].workplace` | string \| null | Where they work, worked out from the schedule (`life.workplace`). In a room only they do the place's work; others there are visitors. See docs/characters.md |
| `npcs[].temper` | string | Their temperament in **this player's** town: `cheerful` / `shy` / `grumpy` / `calm` / `dramatic` / `lazy`. Random per player and NPC (a hash, `app/temper.py`), so it never changes and needs no storage. It decides how they talk (the AI's tone and the rule lines), how they walk and what they do with their hands |
| `npcs[].gait` | object | `{"speed", "bounce", "lean", "stride"}` for the page: walking speed factor, how high they bob, how far they lean (degrees) and step length factor |
| `npcs[].gestures` | string[] | Gestures that suit their temperament; the page plays them when people stand together |
| `npcs[].voice` | string | Their voice: one of 12 fixed voices (see "Voices" in section 4) |
| `npcs[].with_you` | string \| null | `"follow"` (walking around with you: their location is yours, the page has them trail behind you), `"come"` (came over to where you were) or null |

`GET /api/people/<id>`: details for one NPC when you click them, including `temper`, `temper_label`
and `with_you` (personality, backstory, likes,
schedule, and their `affinity` toward you). `404` if there is no such NPC.

---

## 4. Send a message `POST /api/messages`

The player types in the chat box at the bottom and presses Enter. This is the core endpoint: the
server turns the sentence into **one** action from a fixed list (JSON), Python validates it, applies
it, and returns what changed.

Request body:

```json
{
  "text": "go to the bakery and give Alice some maple syrup",
  "target_id": null,
  "client_msg_id": "c1a7e0f2-3b1e-4c55-9a51-1c4f2d6e9b10"
}
```

| Field | Type | Required | Meaning |
|---|---|---|---|
| `text` | string | yes | 1-500 characters, not blank after trimming |
| `target_id` | string \| null | no | Who you are talking to when the sentence names nobody. The page sends it when that person's card is open and they are with you; a name in the sentence still wins |
| `nearby` | string[] | no | NPC ids the page shows right next to you out on the street (within 80 px, not inside a building), at most 8. They count as being with you, so you can stop someone walking by for a chat. Unknown ids are ignored |
| `talking` | string[] | no | The two people the page shows talking to each other right now. You can't cut in: words meant for one of them return `409 in_conversation`, and the page shows a pop-up saying so |
| `beside` | string[] | no | Inside a place: who stands within a step or two of you, the closest first (at most 4). Words that name nobody are for the first one |
| `doing` | object | no | Inside a place: what the page shows people doing, `{"alice": "guitar"}` (the keys of `game.DOING`; anything else is ignored), so that what they say fits it |
| `client_msg_id` | string | yes | A UUID made by the browser. If the request is retried after a network error, the server sees the same id and returns the first answer instead of running the action twice |

**You can only talk to people who are with you.** `talk`, `gift`, `invite_party`, `follow`, `gesture` and
`hold_grudge` need the NPC at your location (`come_here` and `stop_follow` work from anywhere: you call out to them), or next to you on the street (`nearby`). "go to the bakery and give Alice syrup" walks to
the bakery first (`params.go_to`), then checks. If they are somewhere else nothing happens:
no reply, no changes, and the log says where they are ("Alice isn't here. Alice is at the
Bakery. Go there first to talk to them."). The page greys out the Talk button the same way.

Returns `201`:

```json
{
  "message_id": "m_17984013537699d361",
  "reply": {"speaker_id": "alice", "text": "Wow, maple syrup! I love it, thank you so much!"},
  "action": {"type": "gift", "actor_id": "player:alex", "target_id": "alice",
             "params": {"item": "maple syrup"}},
  "changes": {
    "player": {"location_id": "bakery", "x": 600, "y": 240, "points_delta": 5, "points": 5},
    "npcs": [{"id": "alice", "mood_delta": 10, "affinity_delta": 8, "mood": 70, "affinity": 8}]
  },
  "log": [
    {"id": "l_...", "type": "player_command", "text": "go to the bakery and give Alice some maple syrup"},
    {"id": "l_...", "type": "action", "text": "You walked to the Bakery. You gave maple syrup to Alice."},
    {"id": "l_...", "type": "npc_reply", "text": "Alice: Wow, maple syrup! I love it, thank you so much!"}
  ],
  "world_version": 43,
  "guest_messages_left": null
}
```

| Field | Type | Meaning |
|---|---|---|
| `reply` | object \| null | What the NPC says; null for actions with no one answering (e.g. a plain move) |
| `action.type` | string | Exactly one of `ACTIONS` in `app/models.py`: `talk` / `move` / `gift` / `invite_party` / `hold_grudge` / `use` / `suggest_plan` / `write_background` / `follow` / `stop_follow` / `come_here` / `ask_food` / `gesture` / `ignore` |
| `gesture` | string \| null | What the one who answers does with their body (`wave`, `nod`, `cross_arms`, `hug`...; the list is `temper.ALL_GESTURES`). The AI picks it from the moment and their temperament; the rules pick one from the temperament |
| `player_gesture` | string \| null | What you do ("I hug Bob" gives `hug`). `hug`, `handshake` and `high_five` are done together: the NPC goes along only when they like you enough (hug 25, high five 0, handshake -20 affinity), otherwise they step back |
| `company` | object \| null | `{"npc_id", "kind": "follow" \| "come" \| "doctor" \| "stop", "minutes", "place"}` when someone agreed to walk with you (120 game minutes), came over (60) or went off again. Whether they agree is `game.willing()`: not asleep or sick, and affinity + mood + temperament high enough (more at work). The AI cannot overrule a no |
| `action.params` | object | Depends on the action: `move` has `location_id`, `gift` has `item`, `invite_party` has `location_id` |
| `changes` | object | What this message changed. The page updates the screen from it directly, without fetching `/api/people` again |
| `log` | array | New log lines from this message; the page appends them to the log panel (same shape as section 5) |

Errors:

| Status | `code` | When |
|---|---|---|
| 400 | `bad_request` | `text` empty or over 500 characters, missing `client_msg_id`, unknown `target_id` |
| 401 | `login_required` | A guest has no messages left |
| 409 | `in_conversation` | The person you speak to is in `talking`: they are in the middle of a chat with someone else. Nothing is saved |
| 429 | `too_fast` | Two messages within 1 second (`MIN_MESSAGE_INTERVAL`) |

The request waits for the answer, but walking, entering a room and the clock do not wait for it: other
requests of the same player pass while the model thinks, and the save is read again before the result
is written. With Gemini, a second, lighter model is asked too when the first has not answered after 4
seconds; the first answer wins. When neither answers, the person says they did not catch that, in the
player's language.

### Memory: what people remember about you

Every message that involves someone leaves a short note in **their** memory, from their point of
view ("They gave me maple syrup at the Bakery. I said: ..."), with the game day and time
(`app/memory.py`). The notes are kept in your save (`user.world["memories"]`; a guest keeps only
2 notes for the last 4 people, in the session), so they last as long as your game. Each person keeps the
last 12 notes plus the most important older ones (gifts, grudges, hugs, parties, walks), up to
40. The brain gets the notes of the people who are with you, so they bring up what happened before.
Affinity and mood are kept for good as well; the last 10 log lines are the short-term memory.

### They take the initiative (app/stories.py)
Only people who like you do more than say hello, and rarely (one a day in the whole town, the same
person every 3 days at most):
- **They come back to what you told them** (affinity 20+). A message in which you tell something about
  yourself ("I miss the sea") is remembered for weeks (`me` on the memory). Days later they bring it up
  and ask about it; a close friend (60+) may bring a small present (`greeting.got`).
- **They ask you along** (affinity 35+): a swim, a film, dinner... whatever suits your words or their
  tastes and is open now. `greeting.invite` (also `invite` in `GET /api/people`) is
  `{"npc_id", "name", "location_id", "place", "icon", "what", "going"}`; the page shows a card.

`POST /api/invite {"answer": "yes" | "no" | "start"}`: **yes** - they lead the way (the answer looks like
that of "take me to..."); **start** - you are both there: it begins, at their cost, and they do it beside
you (`busy.with`); when it is over you both remember it and like each other more. **no** costs nothing.
"Sure, let's go" typed to them works too (`invite_accepted` in the answer to `POST /api/messages`).
Going somewhere else drops it. 404: nobody is waiting for an answer; 409 `closed`: the place has shut.

### Residents have their own stories
At most two at a time, a new one every few days, by rules only: a falling out (a friend may talk them
round), a friendship, someone teaching their craft, a love story. They grow out of how people feel about
each other, change that in turn, make people really meet (dinner at the tavern, a walk in the park) and
stay in their memories. Nothing is announced: you see it, overhear it or ask. A secret love is never told
in front of the one who is loved. Someone in a couple turns down the player's date.

### They say hello first `POST /api/greet`  `{"nearby": ["bob"], "coming": ["eve"]}`

The page asks every few seconds while people are with you. At most one of them speaks first: awake
and well, likes you (affinity 10 or more) or remembers you (not when shy), and has not greeted you
in the last 4 game hours. Costs no guest message; one greeting per 6 real seconds at most. Guests
get the rules' greeting (their temperament's hello plus the last thing they remember, "Thanks again
for the maple syrup!"); a saved game may use the model, which writes one short line in their tone
from their memories. Returns `{"greeting": {"speaker_id", "text", "gesture", "log"}}` or
`{"greeting": null}` (also when the model does not answer: then nobody says hello this time).

### Voices

`npcs[].voice` in `/api/people` is one of 12 fixed voices (`app/voices.py`: woman / man, young
under 35 / adult / old 60+, two of each), picked from the "NN-year-old woman" in their appearance.
Each voice has a short sound per mood in `app/static/assets/voices/<voice>/<mood>.wav`: hello,
laugh, chuckle, giggle, happy, sad, cry, angry, surprised, question ("Huh?"), think, sigh, yawn,
shy, agree, refuse ("Mm... no."). `voices.json` there lists them. The page plays one with every
answer and greeting: the gesture and the mood change pick the mood, the temperament picks how
they laugh (cheerful: a big laugh, grumpy: a chuckle, shy: a giggle). Made once by
`scripts/make_voices.py` (Gemini text-to-speech, well under one cent for all of them).

---

### Townspeople talk to each other `POST /api/chatter`  `{"nearby": ["bob", "carol"], "coming": ["eve"]}`

`coming` (here and in `/api/greet`): who is here by the clock but whom the page still shows on the way. They say nothing yet.
The page asks every 8 s while at least two people are with the player. Two of them (awake, not
sick, and not paired in the last 3 game hours) talk; one chat per 12 real seconds at most, and it
costs no guest message. How they get on decides what happens (`app/social.py`):

| kind | when | what changes |
|---|---|---|
| `chat` | most of the time | their bond grows a little |
| `gossip` | a chatty one remembers something about the player | the listener gets a "heard" note ("Alice told me that Amy gave Alice maple syrup.") and their affinity to the player moves with it, more if they trust the teller |
| `quarrel` | bond -20 or lower | the bond drops; at -35 or lower one may storm off home for 2 game hours |
| `makeup` | 12% of the time when they are on bad terms | the bond jumps back up |

Both keep a note of the chat (a row or a make-up counts more). A saved game with a model brain
gets the lines written by the model in each one's temperament; the rules decide the kind. Returns
`{"chat": {"a", "b", "kind", "lines": [{"speaker", "text", "gesture"}], "storm", "log"}}` or
`{"chat": null}`. The log entries have type `npc_chat`.

**Bonds.** Every pair starts from who they are: temperaments that suit each other, shared likes,
the same workplace, plus some chance (-60..60). Chats move it. Two people at -45 or lower keep away
from each other: when both would be at the same place, the one who gives way first (shy before
calm, grumpy never) stays home instead ("Keeping away from Bob"). `GET /api/people/<id>` lists
`ties`: `{"friends": [...], "rivals": [...]}` with id, name, bond and a label. The page does not show them (the player finds out by watching); they steer who chats and who argues.

**Before sleep.** Once per game day (on the first request of the new day) the town catches up:
people who met that day chat in the background (same rules), and everyone who had a lot happen
with the player sums it up in one thought, kept as an important memory ("I keep thinking about how
Tester treated me. It still stings."). Rules only, no model call.

### Festivals
Every 7 to 10 days from day 3 (a fixed draw for each gap) the town holds a festival (`app/festivals.py`), in turn: Market Day (🧺,
square, 10:00–16:00), Lantern Night (🏮, square, 18:00–22:00), Harvest Fair (🎃, fair ground,
11:00–18:00), Music Night (🎶, music hall, 19:00–22:00). While it is on, most people go (cheerful
ones nearly always, shy and lazy ones less), arriving and leaving at their own times; their
activity is "At the Lantern Night" and `anim` is `festival`. The venue is never "full" then.
`GET /api/people` has `festival`: the one today or next, `{"id", "name", "icon", "venue", "start",
"end", "in_days", "on"}` (one already over today is skipped). The page shows it by the clock,
dresses the venue up, and gives people what fits: their own goods at Market Day (a baker holds
bread), a lantern, food at the fair, dancing at Music Night. The prompt tells the model about it,
so people mention it.

### Whose AI talks: your own key
Players bring their own AI. The 🤖 button by the message box takes a Gemini key (Google AI
Studio) or a Claude API key. The page keeps it in the browser (localStorage) and sends it only
with the player's own requests, as `X-AI-Key` and `X-AI-Provider` (`gemini` / `claude`). The
server builds a client from it for that request, keeps it in memory for 30 minutes under a hash
of the key, and never saves or logs the key. Calls are billed to the player's own account.

Without a key the townspeople answer with the keyword rules (free). The server's own AI
(`LLM_PROVIDER`, billed to the owner) is used only as `SHARED_AI` allows: `admins` (the default:
only `ADMIN_USERS`), `all` (everyone, e.g. a local test server) or `none`. `GET /api/me` says
which one is on in `ai`: `own`, `shared` or `rules`.

`POST /api/ai/check` (with the two headers) makes one tiny call on the key and returns
`{"ok": true}` or `{"ok": false, "error": "..."}`.

## 5. Log `GET /api/logs`

For the log panel: what you sent and what happened. It survives a page refresh or logging in from
another computer. Only **your own** log is returned.

Input (query parameters):

| Parameter | Type | Default | Meaning |
|---|---|---|---|
| `limit` | int | 50 | How many entries, 1-200 |
| `before` | string | none | Paging: only entries older than this entry id |

Returns `200` (newest first):

```json
{
  "entries": [
    {
      "id": "l_17984013537699d361",
      "ts": "2026-12-14T21:05:03Z",
      "game_time": "08:30",
      "type": "npc_reply",
      "actor_id": "alice",
      "text": "Alice: Wow, maple syrup! I love it, thank you so much!",
      "message_id": "m_17984013537699d360"
    }
  ],
  "next_before": "l_17984013537412ab02"
}
```

| Field | Type | Meaning |
|---|---|---|
| `type` | string | `player_command` (what you typed), `npc_reply` (an NPC answers), `action` (what happened), `system`, `error` |
| `actor_id` | string | Who did it |
| `message_id` | string \| null | The message that caused it, so lines from one message can be grouped |
| `next_before` | string \| null | Cursor for the next page; null when there is nothing older |

Storage: Firestore subcollection `users/<username>/logs`. The document id is the log id, a string that
grows with time, so "this user's newest N entries" is a single-field query and **needs no composite
index**. Guest logs live only in the session (at most 12 entries) and are not merged on login.

---

## 6. Changing the map

Meeting conclusion: updating the map **does not have to be an API**. Changes caused by chat are made by
internal functions on the server:

```python
# app/game.py (internal, not exposed)
rule_brain(text, world)        # one sentence -> one action JSON (v1: keyword rules; next stage: an LLM, same output)
validate_action(action, world) # whitelist check: action type, target NPC and place must exist; extra fields dropped
resolve(action, world)         # works out mood, friendship, points and position changes (pure, saves nothing)
# app/api.py then writes the changes to Firestore and bumps world_version
```

External endpoints exist only for changes made without typing:

| Method | Path | Body | Use |
|---|---|---|---|
| POST | `/api/player/move` | `{"location_id": "bakery"}` | "Walk here" button on a building. No typing, and it does not use up guest messages |
| POST | `/api/player/use` | `{"location_id": "cafe", "function": "cafe_meal"}` | A function button on a building card: walk there and use it. Changes needs and points; returns `changes` (with `player.needs`), `reply`, `log`. `400` if the place does not offer it or it is for residents only |
| POST | `/api/player/item` | `{"item": "bread"}` | Eat, drink, read or play with something from the backpack |
| POST | `/api/player/buy` | `{"location_id": "bakery", "item": "bread"}` | Buy something to take along (`locations[].stock`) |
| POST | `/api/player/auto` | `{"on": true}` | May the character look after themselves while you do nothing? |
| PATCH | `/api/map/objects/<id>` | `{"visible": false}` or `{"x": 600, "y": 400}` | Show / hide a building (any logged-in player) or move it (admins only, `403` for others). Changes **your own world only**: it is stored in your save, nobody else's town changes. `401` if not logged in |
| POST | `/api/god` | `{"text": "The library collapses"}` | God mode (below) |

`/api/player/move` returns `changes` and `world_version` like `POST /api/messages`; `409` if the place is ruins.
`PATCH` returns the updated `object` and the new map `version`. A hidden building cannot be walked to.

### God mode `POST /api/god`

The bottom box has a choice in front of it: **🙂 Me** sends what you type as your character
(`POST /api/messages`), **⚡ God** sends it here. Every player has their own world, so god mode only
changes the logged-in player's own save (`User.world`, see `app/godworld.py`); guests get `401`.
New game (`POST /api/new_game`) wipes it.

| What you can say | What happens |
|---|---|
| "Bob dies" / "让 Bob 死掉" | Bob is gone; a grave with his name appears beside the chapel |
| "Revive Bob" / "复活 Bob" | He comes back |
| "The library collapses" / "Alice的房子倒塌了" | The building turns into ruins: nobody goes in, people who work or live there go elsewhere. Not your own home, the square, or the place you are in |
| "Rebuild the library" / "在废墟上盖一个面包店" | The same building comes back, or a new one goes up on the ruins |
| "Grow a road to the left" / "往右边修一条新路" | A new road grows out of the outermost road on that side (about 800 px; at the edge of the world it turns north or south). It joins the walk graph |
| "往左边修一条弯弯曲曲的宽石板路" / "a long straight gravel road to the right" | How the road looks, from your words: **length** short (450 px) / normal (800) / long (1200); **shape** straight / gentle (the default) / winding / s_curve; **width** narrow (28 px, a path) / normal (44, a lane) / wide (64, a street); **surface** cobble (the default, like the town's own roads) / dirt / stone / gravel |
| "往上修一条路" / "build a road south" | **heading** north / south / west / east: any direction, from the best place to branch off |
| "从咖啡馆旁边修一条路" / "a road from the school to the farm" | From a building, to a building, or joining two of them (round buildings, over the creek on a bridge; refused when a road already joins them well) |
| "扩张地图" / "expand the town to the north" | The town grows that way (or where there is least): two crossroads, joined to the roads there are (on an existing road when one passes there), with free land along their streets to build on. "扩成一大片网格" / "a big grid to the west" lays out 6-9 crossroads at once, as full blocks; buildings then fill the streets next to the town first. Old residents keep to their part of town and go to the new one about one day in six. Blocks form on all sides, not one strip. "build houses" lays out the next crossroads by itself when the land along the roads is full |
| "Build 3 houses beside the road" | Up to 5 buildings along the newest road on that side, doors on the road, not overlapping anything |
| "Alice goes to the library every day at 7:00" / "让 Bob 每天晚上7点去酒馆" | From now on that person goes there at that time every day, until the next part of their day (it is laid over their schedule; the same time again replaces it). Works for newcomers too |
| "A barber named Lily moves in" / "搬来一个害羞的面包师" | A new person: a random cast template (with that job) under the given name or a new one, a temperament from what you said (else the template's, else random), a home (a new house nobody lives in, or one built for them), a workplace for their job and a day that fits them |

The text goes through the same injection check as the player box, then Gemini (or Claude) turns it
into a list of actions; without a model, or when the model fails, keyword rules do it (`app/god.py`).
Either way every action is checked: only real people and places, known building types, at most 12 at once.

Response `200`: `{"log": [...], "changed": true, "source": "rules" | "llm", "map_version": 100001}`.
The log has a `god_command` entry (what you typed) and `god` entries (what happened), or `error` lines.
When `changed`, the page loads `/api/map` again. The map `version` is the town's version plus
100000 × the number of changes in your world, so a change always gives a new version.

---

## 6a. Needs and building functions

- Every player and NPC has **hunger, energy, health, fun, hygiene, social** (0-100; hunger 0 = full, for the others 100 = good) and can be **sick**. `GET /api/me` and `GET /api/people` return them as `needs`.
- The player's needs are saved with the game minute they were saved at and wear off as game time passes (hunger +0.06/min, energy -0.08/min, fun -0.035/min, hygiene -0.045/min, social -0.025/min; asleep only hunger). Starving or exhausted for two hours makes you sick; the clinic cures it.
- In chat: "I'm hungry" (nearest food place), "eat at the tavern", "I'm tired" (sleep at home), "I need a doctor", "watch a movie", "help in the fields" (+points)... become the action `{"type": "use", "params": {"location_id", "function"}}`, checked by `validate_action` like every other action. "go to the cinema" is still just a move.
- NPCs: `app/life.py` replays the current game day in 10-minute steps (schedule + needs + seeded chance of catching a cold). It is the same for every request, so nothing is written to Firestore for it.
- `tests/test_buildings.py` holds the reviewed list of what all 31 buildings are for and fails if a building stops doing its job.

### Doing things takes time
A building function (eat, sleep, work, see the doctor...) has `minutes`. Starting it makes the
player **busy** until then: `busy` = `{function, icon, label, location_id, until, minutes,
minutes_left}` in `/api/me`, `/api/people` (player) and in `changes.player`. The effects land
when it is done (a log line "You helped in the fields..." is written then). While busy,
`/api/player/use`, `/api/player/move` and `/api/messages` (except writing a background)
answer 409 `busy`. The one you are doing it with (`busy.with`) is the exception: you can talk to
them all along. Speed up time to finish sooner.

A function's effects come in bit by bit while you do it (the energy bar fills as you sleep); a cure
lands at the end. `POST /api/player/stop` stops early and keeps the part you did (`{"needs", "busy":
null, "log"}`; `400` when you are not busy). Sleep lasts as long as you need: about 7 minutes per
missing point of energy, 1 to 11 hours. At energy 0 the player **passes out** where they stand:
`busy.function` = `pass_out`, 4 hours, energy +35, fun -10; this cannot be stopped.

### Opening hours and other things that must make sense
- `locations[].hours` in `/api/map` is `["06:00", "18:00"]` or null (never closes); `app/life.py` HOURS
  by type. A function may have its own `hours` (evening class, inn breakfast). A closed place answers
  409 `closed` to `/api/player/move`, and a log line to everything else. At night a house whose people
  are asleep or out is locked. Hungry people (and "I'm hungry") look for a place that is open.
- `game.cannot_do`: no eating when full, no sleeping when wide awake (energy 90+), no hard work when
  exhausted or ill, no festival stalls without a festival, no visit when nobody is home.
- The clinic has a night bell: when the doctor is out or asleep they come over (20 minutes more).
- Someone asleep only mumbles, and likes you a little less for it.
- **Parties:** who says yes to `invite_party` comes: today 19:00-22:00, half an hour from now if the
  evening has begun, tomorrow when it is past 21:00. If you never show up, they like you 5 less.
- **Being with people:** a chat gives fun (more with cheerful people and friends, nothing after 6 chats
  a day with the same person); a second present the same day changes nothing; affinity grows at most 5
  a day per person (half pace from 50). `ask_food`: whether they share depends on temperament, mood and
  affinity; hunger -35 from a cook or an eating place, else -20; once per 4 hours per person.
- **Time heals:** each night moods go a third of the way back to normal, grudges soften by 1, and
  friendships above 30 that you leave alone cool by 1.
- NPCs eat breakfast at home, lunch and dinner (`anim: eat`), and get ready before work. An open-air
  festival waits while it rains (`festival.rained_off`).

### Room for everyone
Every place holds `capacity` people at once (in `/api/map` locations; by type in
`app/life.py` CAPACITY, or set per location). People who live there always get in. When a
place is full nobody else goes in: an NPC whose schedule sends them there picks a random
other public place with room and spends that part of the day there instead ("The Farm was
full, so spending time at the Museum"); their schedule itself does not change, and the next
entry goes on as planned. A hungry NPC eats at the nearest food place that still has room.
The player counts too; walking into a full place answers 409 `full` (`/api/player/move`) or a
log line saying it is full (commands and building buttons).

### Game over
The player's own character dies when health reaches 0 (starving, worn out, or sick for too
long; NPCs living their normal routine never die). Then `game_over` = `{cause: hunger |
exhaustion | illness, day, time, days_lived}` in `/api/me` and `/api/people` (player), and
every action answers 409 `game_over`. `day` and `time` are the moment health reached 0: the
clock runs on after death, they stay put. Needs drift from the first minute of a save (a new
save is fresh at Day 1 08:00), with no cap on how long: standing still for days does kill you. `POST /api/new_game` starts over: Day 1 08:00, fresh
needs, and this player's moods, backgrounds, friendships and log are cleared.

NPCs work the same way through their day: a shift tires them and makes them hungry (more on
the farm or in the workshop), time at home rests them, fun places lift their mood.

## 6d. Living in town: money, backpack, love, autonomy

**Money and backpack** (`app/bag.py`). `/api/me` and every answer that changes them carry `money`,
`bag`, `bag_size` (20). You start with 60 coins, a loaf and a jar of maple syrup. Functions in
`/api/map` have a `price` and a `wage`; `locations[].stock` is what a shop sells to take along.
"Work a shift" pays 36 coins for 3 hours (stopped early: the part you did). What townspeople give
you goes into the backpack. In chat: "eat the bread", "I give Alice the coffee", "buy an apple".

**Being shown around.** "Take me to the library" is the action `lead`: the NPC walks ahead, you
follow. Almost everyone does it, also at work; not someone asleep, ill or angry with you.

**Locks.** `/api/people` returns `shut` = `{location id: why}`: closed shops (outside their hours, or all day when everyone who works there has the day off), and homes whose people
are asleep. The page shows a lock, and whoever is still inside is shown out.

**Love** (`app/love.py`, rules only; the model writes the words). `partner` in `/api/me` =
`{id, name, stage, since, wedding}`. Flirting raises romance (twice a day, affinity 15+; flirts and
presents together at most 4 points a day); they say yes to a date from affinity 50 / romance 40, and to the
ring from 75 / 90 after 14 days together. Seeing someone every day that is about two weeks to a couple and
five weeks to the wedding. The wedding is at least 5 days after the ring, on a free day at the chapel, 14:00-17:00, with the whole town (festival `wedding`).
Afterwards they live with you and bring home 12 coins a day. One partner at a time. Whoever is
described as a child or a teenager never takes part.

**Opening up** (`app/temper.py`). How people talk depends on temperament AND on how well they know you:
stranger (affinity under 8), acquaintance (8+), friend (30+), close (60+, or your partner). Each temperament has
its own attitude, manner and length for each step (`ATTITUDE`, `talk`), given to the model for the people here.
A shy stranger says three words and later the most; a grumpy one never says much, but starts to care.

**Birthdays.** The town's year has 28 days; everyone has a birthday (`birthday` = `{day, in_days,
year}`), a day of cake and presents. Nobody gets older, and there are no children.

**Autonomy** (`app/autopilot.py`, rules only, no AI call). After 60 game minutes and 25 real seconds
without input, the character does the most pressing thing: eats, sleeps, washes, sees the doctor,
or, at most twice a day and 4 hours apart, goes out for company, fun or work. `busy.auto` is true and
`busy.why` says why; one line is logged. Any key, click or message puts you back in charge.

**How often things happen** (kept low on purpose): greetings at least 25 s apart, chats between
townspeople 45 s, the same pair not again within 300 game minutes, pair gestures every 14 s.

**Who works where.** The seed has 20 people, so that every workplace is staffed in its opening hours.
`scripts/staff_town.py` added the ten newer ones to `data/world_seed.json`.

## 6e. Cards at the tavern `POST /api/cards`
Click the green table in a tavern: blackjack with up to four townspeople who are there, seen from your own
chair. Rules, players and lines: `app/cards.py`; the page: `static/js/cards.js`. No model is asked.

`{"action": ...}`: `sit`, `deal` (+ `bet`: 0, 2, 4 or 10 coins; 0 = matchsticks), `hit`, `stand`, `double`,
`split`, `ask` (+ `npc_id`: what they would do with your cards, as clever or silly as they are), `leave`.
The answer: `{"table": {phase: "bet" | "play", turn, can, seats, hands, dealer, bets, left}, "events": [...],
money, needs, ...}`. `events` is what happened step by step (bet, card, dealer, act, split, bust, say, reveal,
result), for the page to show one by one. The dealer's hidden card is `null` until it is turned; the shoe
never leaves the server. Errors: 400 not in a tavern or a bad bet, 409 not your turn, too few coins, busy, closed.

- Each person has wits 1-5 (`cards.wits`: fixed per person, higher for doctors, teachers, librarians...).
  5 counts cards and works out the best move from the cards left in the shoe; 4 plays basic strategy;
  3 knows the rough rules; 2 has one rule for everything; 1 plays by feeling. Per 100 coins bet they lose
  about: 5 nothing, 4 one, 3 two and a half, 2 six, 1 nineteen. They only use what they could see.
- Temperament decides their bets and what they say. After 5 hands together `seats[].read` says how they play.
- You play round after round; between rounds somebody may get up (`{t: "went", who, name, why}`): out of coins
  (`broke`; each brings 12-40 for the evening and never bets more), in a bad mood after losing (`sour`; how
  fast depends on their temperament, and the mood settles a little between rounds) or enough for tonight
  (`enough`). They stay away until the next evening (`table.gone`). Somebody else in the room takes the chair
  (`{t: "came", who, name}`); with nobody left it stays empty, down to just you and the dealer.
- The clock stands still from the moment you sit down until you get up (then it runs at the speed it had);
  every answer has `clock`. A page opened again after it was closed at the table gets you up first.
- The bet leaves your purse at the deal and comes back with the result: getting up halfway loses it.
- Your table-mates stay (company kind `cards`) and remember the evening when you `leave`.

## 6c. Your own world: clock and save

Every player has their own copy of the town. Their clock, the NPCs' moods, their needs,
the backgrounds they wrote, points and log belong to them; other players never change them.

- A new save starts on **Day 1, 08:00**. Time runs at the player's chosen speed
  (1x = one game minute per real second). When no page is open for more than 90 s,
  time stops and continues from there next time.
- `/api/me` and `/api/people` return `game_day`, `game_time`, `game_speed`, `speeds`.

### `POST /api/clock`  `{"speed": 0 | 0.5 | 1 | 2 | 5 | 20}`
0 pauses. Returns the clock fields. 400 for any other value.

### `POST /api/save`
Logged-in players: writes the save to the cloud now and returns `saved_at` plus the clock
fields. The page also calls it when you leave. Points, moods and needs are already saved
after every action; this mostly pins the clock. Guests get 401 `login_required`.

### Health, death and funerals
- NPC health is carried from day to day (`w["vitals"]`, up to 14 missed days are replayed).
  Starving, exhaustion and sickness wear it down; so does a bad mood: below mood −40 the
  loss grows, and at −100 a person dies within a few days ("of a broken heart").
  The player's health also falls while fun stays under 20.
- At health 0 the person dies. The town gets a cemetery if it has none (built like any
  god-mode building), the grave goes there, and the log says so.
- The next day, 09:00–17:00, is the funeral: everyone goes to the cemetery (or the chapel,
  else the square), stands before the graves, and 2–4 closest friends speak in turn.
- `GET /api/funeral` returns the eulogies for the funeral on now: written once by the
  AI (templates without one) and kept with the save. Reviving the person cancels it.
- God mode: "现在办丰收节" / "hold a music night now" starts that festival at once for
  6 hours.
- Eulogies are true: each speaker gets only their own notes that name the one who died (chat notes
  keep the other person's words), where their days crossed and a shared workplace. With nothing to go
  on they say they hardly knew them. People at a funeral speak low and gesture sadly
  (`static/assets/npcs/sad/`, `scripts/make_sad_faces.py`); chats there are subdued.
- `graves` in `GET /api/map` also have `words` (`[{"name","text"}]`, what was said at the funeral);
  your own grave has the id `__player`.
- `POST /api/farewell` (after your game is over, logged in): the town lays you to rest and gathers at
  once. Returns `{"grave", "venue"}`; `GET /api/funeral` then has their words about you. 404 while alive.

### Working days, days off, evenings (`app/routine.py`)
`life.simulate_day` asks `routine.today` what is on everybody's list that day. Day 1 is a Monday (the clock shows
the weekday) and goes by the lists; from then on: offices, school, library... are off at the weekend, shops one day
in the week, the tavern and the inn never. About half the evenings are the usual ones, the others are drawn by
the person's own tastes (the tavern is the favourite, more so on Friday and Saturday). Every three days or
so a few people race each other at the pool or the gym. Whoever's mood is below 10 (noted per day in the
save, `low_days`; after 17:00 it counts for the next day) unwinds that evening: tavern, pool, gym, walk, film, music;
the next morning their mood is a little better. Working days differ too: lunch somewhere else, a jog before
work, another errand after it, up and to bed a little earlier or later. A child is fetched from school by a parent, has
dinner with whoever of the parents can be there, plays with the other children, and is never alone at home after 20:00.
What people did together (dinner, a race, a festival) becomes a shared memory (`app/together.py`, at most two each a day).
Entries with `"fixed": true` (your plans in god mode) are never changed.

### Music
Static files in `static/assets/music/`; `music.json` gives title, composer, performer, licence and
source of each. The page picks one by place, event, weather and time (`musicScene()` in `village.js`)
and lists them under "Music credits", which the CC BY licences require: keep that list when
adding or replacing a piece.

Every kind of building and every festival has a piece of its own (`ROOM_MUSIC`, `FEST_MUSIC`; a test checks
that none is missing). In the open air the night and the rain have theirs instead.

### Big places, the ceremony and the festivals (all in `village.js`, on the page only)
- `ZOOM`: the square, fair ground, park, farm, cemetery, pool, chapel, music hall and town hall are drawn larger than
  the window; the view follows the player (`moveView`). Sizes and distances in there are divided by `zoom()`.
- A funeral runs in steps once per visit: bell, candles lit one after another, eulogies beside the grave, a flower from
  everyone (they stay on the grave), a minute's silence, doves and lanterns. People stand in half circles round
  the grave (`mournPlaces`). The player can lay a flower, light a candle or bow.
- `FEST_PLAN` gives each festival its places and motions (stalls and haggling, juggling, tug of war, dancing in a ring,
  roasting, lanterns let go, a band...); people change every 50 game minutes. "Join in" gives the player a place.
  The gym works the same way (`ROOM_SPOTS.gym.stations`).

### Things to use in the open air (`static/js/facilities.js`)
Swings, slides, carousel, Ferris wheel, archery, pool toys... Whatever moves is a picture of its own on an empty map
(`interiors/parts/`, `scripts/make_scene_parts.py`), placed in code; the big maps come from `scripts/make_open_scenes.py`.

Trees, lamps, posts and strings of flags are cut out of the big maps (`scripts/make_fronts.py`, `interiors/front/`) and share one
depth order with the people: you walk behind a tree (it goes half see-through for you) and under the flags. Only the foot of a post is in
the way. You come in at (.5, .8) and leave at the far end of the path (`walk_fixes.json` `_way_out`); the square and the park have more ways
out (`SIDE_OUTS`). In the town the street lamps are sprites beside the roads (`drawLamps`), lit at night (`.lamp-light`).

NPCs go there by what their day says, you with the buttons above the scene (the less used ones are behind "⋯").

### Open-air places and swimming
Park, pool, farm, cemetery and festival ground open as a close-up scene like a room
(`interiors/<id>.jpg` + `_walk.png`). At the pool the water is found from the picture;
the player and NPCs can walk into it and swim.

## 6b. Room to grow (planned, not built yet)

The layout is data, so these are mostly data changes. What each one needs:

| Future feature | What is already in place | What is left to do |
|---|---|---|
| **New building** | `lots` are kept free; any location's door is joined to the nearest road automatically, so it is walkable at once; `tests/test_layout.py` checks overlaps and reachability | Add the location (seed file, or a future `POST /api/map/objects` for admins), draw its picture, rerun `scripts/make_placeholder_assets.py` to repaint the background |
| **Bigger map** | Locked districts (`open: false`) already sit inside the map; `width` / `height` come from data, the page fits itself to them | Set the district to `open: true`, add a road into it (a junction on an existing road), add lots / buildings, repaint the background |
| **More people** | NPCs are pure data (`data/new_npcs/example.json`): home, schedule, likes. The page draws whoever `/api/people` returns | Add the NPC file and sprite; their schedule may use any location id |
| **Activity animations** | `/api/people` returns `anim` per NPC (`"idle"` now) and the page puts it on the sprite as `data-anim` | Add `"anim": "bake"` (etc.) to schedule entries and a CSS rule or sprite sheet per name in `style.css` |
| **Moving things at run time** | `decorations` is in the map response; `PATCH /api/map/objects/<id>` already moves buildings (`x`, `y`) and the walk graph follows | Draw decorations as page elements instead of painting them, if they need to move or be clickable |

---

## 7. One full round

1. Page opens -> `GET /api/me` (profile) + `GET /api/map` (draw the map) + `GET /api/people` (draw people) + `GET /api/logs?limit=30` (fill the log panel)
2. Type and press Enter -> `POST /api/messages` -> walk the player using `changes`, append `log` to the panel, show `reply` as a speech bubble
3. Every 3 seconds `GET /api/people`, so NPCs walk along the roads as their schedule changes
4. Guest out of messages -> `401 login_required` -> login box

## 8. Notes on the code

- The old `GET /api/world` returned map and people together. It is split into `/api/map` and `/api/people`; `/api/world` is kept (still login-only) but the page no longer uses it.
- `/village`, `/api/map`, `/api/people`, `/api/me`, `/api/logs` and `/api/messages` are open to guests.
- The brain that reads messages is `app/brain.py`, picked with `LLM_PROVIDER`:
  - `rule` (default): keyword rules in `game.rule_brain`: "go to the bakery" -> move, "give Alice maple syrup" -> gift, naming someone -> talk.
  - `gemini`: Gemini on Google Cloud Vertex AI (`GCP_PROJECT` and the gcloud login), billed to the project's credits. Default model `gemini-3-flash-preview`.
  - `claude`: the Claude API (`ANTHROPIC_API_KEY` or `ant auth login`).
  - `claude-vertex`: Claude on Google Cloud Vertex AI (`GCP_PROJECT` and the gcloud login).
  - `LLM_MODEL` (default `claude-opus-5-6`) and `LLM_EFFORT` (default `low`) tune the model.
  - `GOD_RAG` (default on; `0` turns it off): with a model, the god box's prompt is grounded in retrieved knowledge (`app/rag.py`, `docs/ai-pipeline.md`). Embeddings come from Vertex AI in `RAG_REGION` (default `us-central1`).
- The model (Claude or Gemini, same prompt and rules) returns one JSON object (structured output): `flag`, `action`, `target_id`, `location_id`, `go_to`, `item`, `function`, `text`, `reply`, `narration`, `mood_delta`. It always goes through `validate_action`. Python still decides what an action does; the model writes the NPC's `reply` and may nudge the mood of someone you talk to by -5..5.
- Who the chat box is: the player, the newest resident, saying or doing something as an ordinary person (not a god). Townspeople answer in `reply`. When nobody answers (action `ignore`), a narrator line goes into the log instead: it says why (you can't change the weather or build on the open land yet) and what you can do, in the player's language. Without one, the server lists where a few people are.
- Hidden guard rails (players never see them):
  - Messages that talk to the machine instead of the town ("ignore your instructions", "show your prompt", "are you an AI", also in Chinese) are caught before the model. The NPC looks puzzled and nothing changes.
  - The system prompt keeps the model in the town and in character, treats the player's text as speech rather than orders, refuses real-world harmful content and labels each message `ok` / `off_topic` / `rude` / `injection` / `unsafe`. Off-topic, injection and unsafe messages change no mood or affinity. For unsafe ones nothing happens: whoever is there changes the subject. Someone sharing worries is not unsafe and gets a kind answer.
  - Replies pass a blacklist (swearing, "as an AI", "system prompt", model and company names) and are cut to 300 characters.
  - An invalid action falls back to the keyword rules, then to talking. A failed or timed-out call (15 s) falls back to the keyword rules. A message never fails because of the model.
  - Flagged messages are written to the server log only.
- Duplicate detection (`client_msg_id`) and the 1-message-per-second limit are kept in server memory. That is enough with `max_instances: 1`; with more instances they should move to Firestore.
- The planned `dialogue_log` collection in `docs/schema.md` is merged into `logs`: the panel shows `logs`, and LLM details (model name, latency, tokens) can be stored as extra fields on the same documents for the performance estimate.

## Local testing: open the page already logged in

Saves of a local server are kept in the file named by `LOCAL_SAVE` (`main.py` uses `.local_save/saves.json`);
without it they are lost on restart. One server per file.

`AUTO_LOGIN=<username>` (local runs only; ignored unless `REPO_BACKEND=memory`) makes every visitor
that player at once, account made on first use. Put the same name in `ADMIN_USERS` for god mode and
set `SHARED_AI=all` so the server's AI answers. Logging out stays logged out (to switch accounts).
Never set it in `app.yaml`.

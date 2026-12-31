# The AI pipeline

How AI Town turns what a player types into a change in the game, and how the art is made.
It is not one prompt: a **prompt template** is one stage of a pipeline. The model only
*proposes* a structured action; deterministic code checks it, applies the game rules and saves
the result. That split controls the trade-off between **freedom** (players can say anything, in
English or Chinese) and **stability** (the world only changes in ways the game allows).

```
player text
  │
  ├─ 1. guard            regex: "ignore your rules", "show your prompt" ... never reach the model
  │
  ├─ 2. retrieval (RAG)  god mode only: top-k rules, building types, missing things and worked
  │                      examples for this command (app/rag.py)
  │
  ├─ 3. prompt template  fixed system rules
  │                      + this player's world (people, jobs, buildings, ruins, ids)
  │                      + the retrieved knowledge
  │
  ├─ 4. the model        Gemini 3 Flash on Vertex AI (or Claude); structured output:
  │                      the answer must fit a JSON schema (fixed action types and enums)
  │
  ├─ 5. validator        whitelist: real ids, known action types, valid times, clamped counts;
  │                      anything else is dropped
  │
  ├─ 6. game rules       plain Python decides what happens (moods, needs, who agrees,
  │                      where a road can go, where a house fits)
  │
  └─ 7. save             per player: users/{username} in Firestore (their own copy of the town)

  fallback: no network, quota, timeout or bad JSON at any step → keyword rules (free, always on)
```

## Two kinds of input

| | Player box ("🙂 Me") | God box ("⚡ God") |
|---|---|---|
| Code | `app/brain.py`, `app/game.py` | `app/god.py`, `app/rag.py`, `app/godworld.py` |
| Output | one action: talk, give, go to, suggest a plan... plus the NPC's reply | up to 5 actions: kill, revive, collapse, build, road, spawn, routine |
| Freedom | high: the NPC writes its own reply in character | low: only fixed actions with fixed fields |
| Who decides | the rules (affinity, mood, needs) decide *whether* it works; the model only words the answer | the model proposes; the checker and `godworld` decide whether it can be done |

## 1. Guard
`brain.guard()` catches attempts to talk to the machine before any model call. In the player box,
the NPC looks puzzled. In the god box, nothing happens. The model also labels every message
(`ok`, `off_topic`, `rude`, `injection`, `unsafe`) as a second layer.

## 2. Retrieval (RAG): grounding god mode
**Why:** with only the system prompt, Gemini often guessed. "往右修一条S形的土路" became a road to the
*left* with no shape. "盖一个机场" became a house. "镇长去世了" found nobody, because the prompt
listed names and not jobs.

**Knowledge base** (`app/knowledge/god_kb.json`, written by hand, plus the building catalogue):

| Kind | What | Count |
|---|---|---|
| rule | how words map to fields: "S形 / snake" → `s_curve`, "石板 / cobblestone" → `stone`, "晚上7点" → 19:00, people named by job | 14 |
| building | each buildable type with its description and other names ("伐木厂", "sawmill" → `workshop`) | 23 |
| missing | what the town does not have (airport, castle, subway...) and the closest thing it has | 6 |
| example | a command and its correct JSON answer (few-shot), kept apart from the test set | 38 |

**Index:** `scripts/build_god_index.py` embeds each entry once with Vertex AI
`gemini-embedding-001` (256 dimensions; cost well under one cent) and saves the vectors in
`app/knowledge/god_index.json`. For an example, only its command is embedded, so a command is
compared with commands.

**Search** (per command, about 0.2 s):
- embed the command (one call; cached);
- score = cosine similarity + 0.3 × word overlap (English words and Chinese character pairs);
- an exact name from a building or missing entry adds +1, so "伐木厂" always finds `workshop`;
- keep the best 5 examples, 5 rules, 3 building types and 2 missing things;
- buildings and missing things below a similarity of 0.75 are dropped as noise.

With no embedding model (tests, no network), word overlap alone still works.

**Why in memory and not a vector database:** about 80 entries fit in memory and are searched in
microseconds. A vector store (for example Firestore vector search) only pays off once the
catalogue grows, for instance with AI-generated buildings.

**Live grounding:** the prompt also lists every person and place in *this player's* town with
what they are. For example: "henry (Henry): Tavern Owner, works at tavern" and "tavern (Tavern):
tavern, where Henry works" (`god.describe()`). This is not retrieved, because the town is small;
it is built for each request, since every player's world is different (deaths, ruins, newcomers).

## 3. Prompt template
`god.prompt()` builds the system prompt from:
1. **fixed rules:** what each action means, the allowed values, the flags;
2. **this player's town:** the live directory above;
3. **retrieved knowledge:** sorted by kind under clear headings, with the instruction that it
   overrides guesses.

The player's text is the user message. It is never mixed into the instructions.

## 4. Structured output
The answer must fit a JSON schema (`god._schema()`): fixed action `type`, enums for side, heading,
length, shape, width and surface, and a top-level `flag`. With grounding, **every field is
required and may be null**. Gemini tended to leave out optional fields (no `shape` even when the
player said "S形"). Making it state each field, even as null, fixed that. An `unavailable` field
lets the model say "this town has no airport" instead of building something else.

## 5. Validator
`god.check()` keeps only what the game can do: ids that exist in this player's town, building
types from the catalogue, valid "HH:MM" times, counts from 1 to 5 and clean names. A made-up id
is dropped and never reaches the world.

## 6. Game rules
`app/godworld.py` does the actions on the player's own world. It finds space for a building with a
reachable door, grows roads from the right end, turns at the world edge and refuses impossible
requests with a reason. For chat, `game.resolve()` decides whether an NPC agrees to a new habit
(affinity and mood), and the model only writes how they say it. The same goes for walking with
the player (`follow`, `come_here`): `game.willing()` decides from affinity, mood and temperament,
and the prompt already tells the model for each person whether they would come, so the reply
matches. A refused hug keeps the game's answer too.

**Memory.** Each person keeps notes about the player (`app/memory.py`, in the player's save). The
prompt lists the notes of the people who are with the player under "What Alice remembers about the
player", and the rules ask the model to let them colour the reply without inventing shared
memories. The same notes let people say hello first (`POST /api/greet`): a second, small prompt
(`GREET_RULES`, schema `{reply, gesture}`) for one line in their tone.

**Temperaments.** Each NPC gets one of six temperaments per player (`app/temper.py`, a hash of
player and NPC id). The prompt lists it with its tone next to their personality ("GRUMPY: short,
blunt, complains a little..."), and the model must make that tone obvious in every reply. The
schema has two more required fields, `gesture` and `player_gesture`, enums of the gesture names,
so the model also says what the person does with their body; the page plays it on their puppet.

**Memories fade.** Borrowed from Stanford's Generative Agents (Park et al., 2023): a memory
stream with importance and retrieval by recency, importance and relevance, plus a daily
reflection. Each note gets an importance (1–10, by kind, raised by a big mood change: a hello 1,
a gift 5, rudeness 8). How clearly it is remembered halves after `1 day × 0.7 × importance^1.5`
of game time, counted from the last time it came to mind. Importance 8 and up never fades. Under
4% it is forgotten and dropped. What comes to mind is drawn by chance: the clearer, the more
important and the more it has to do with what the player just said, the likelier. The last two
notes and the unforgettable ones always come. A faint one is shown to the model as "(vaguely
remembered)", and remembering something makes it clear again. Unlike the paper there are no
embeddings and no model calls for this: word overlap for relevance, rules for the importance and
for the nightly thought, so it costs nothing.

**People with each other.** The situation also lists how the people present feel about each other
("Alice and Bob: close friends") and today's or the next festival. NPC-to-NPC chats (`POST
/api/chatter`) use a third small prompt (`CHAT_RULES`, schema: a list of `{speaker, text,
gesture}`): the rules pick what kind of chat it is and the model only writes the lines, in each
one's temperament. Any failure falls back to the rules' lines.

## 7. Save
Everything is per player: `users/{username}.world` holds deaths, ruins, roads, buildings, new
people and changed plans. `godworld.view()` lays it over the shared starting town. Nobody else's
town changes. In Firestore `world` is one compressed field (`app/repository/packing.py`).

## Measuring it
`evals/god/cases.json` has 45 commands with the expected actions: English and Chinese, people
named by job, road looks, ruins, routines, things the town lacks, small talk and injection.
`scripts/eval_god.py` runs each command 3 times and reports:
- **correct:** share of runs whose actions match the expected ones (same order, same fields);
- **consistent:** share of commands that gave the same answer in all 3 runs;
- **fallback:** share of runs that fell back to the keyword rules.

Gemini 3 Flash, thinking level low, 3 runs per command (`evals/god/results/`):

| Version | Test set (45): correct | consistent | Held-out (20): correct | consistent | Seconds per command |
|---|---|---|---|---|---|
| Keyword rules only | 0.689 | 1.0 | 0.35 | 1.0 | 0 |
| Gemini, prompt template only (before) | 0.711 | 0.711 | 0.583 | 0.65 | 3.7 to 4.1 |
| + strict schema and live directory, nothing retrieved | 0.956 | 0.844 | 0.933 | 0.70 | 3.5 to 4.5 |
| + retrieval (full RAG, now the default) | **1.0** | **0.911** | **1.0** | **0.95** | **1.5 to 1.6** |

- The **held-out set** (`evals/god/holdout.json`) was written after the knowledge base was finished
  and was never used to tune it. It checks that the examples did not just memorise the test set.
- **Consistent** compares the whole answer, including free text such as a newcomer's personality
  or a routine's activity line. The remaining differences are mostly there; the actions themselves
  were right in every run.
- Retrieval also made answers **faster** (about 1.5 s instead of 3.5 to 4.5 s): with worked examples
  in front of it, the model spends less time thinking.
- Before, the main errors were dropped fields (a road "to the east" grew west, with no shape),
  people named by job ("镇长", "the town doctor") not found, and unknown buildings (an airport)
  turned into houses by the fallback.
- These sets are small (65 commands), so they show the direction rather than an exact rate.
  The whole measurement cost well under one US dollar.

Run it again:
```
.venv/Scripts/python scripts/eval_god.py --brain gemini -n 3 --rag
.venv/Scripts/python scripts/eval_god.py --brain gemini -n 3 --rag --cases evals/god/holdout.json --name holdout-gemini-rag
.venv/Scripts/python scripts/eval_god.py --brain gemini -n 3 --rag --no-knowledge --name gemini-schema-only
```

## Fallback
Every model call can fail: no network, quota, timeout or bad JSON. Then the keyword rules
(`god.rules()`, `game.rule_brain()`) answer, so the game always responds. The rule brain is also the
default for local development, so it costs nothing.

## The art pipeline
The same idea applies to art: a **template** plus deterministic post-processing, so every new
character works without hand-drawn frames.

```
character picture + walk template sheet
  → Gemini image model redraws the template with this character (same grid, same poses)
  → script: key out the background, same height, feet on the cell floor, mirror left → right
  → side_steps(): rebuild the side rows as step / pass / step / pass (legs_together)
  → checks (clean background, no empty frames); a failed sheet is drawn again
  → uploaded to Cloud Storage; the page picks the row from the walking direction
```
- **Sleep** is one formula for everyone: the back-view frame, head on the pillow, the body under
  the blanket (CSS clip). No per-character sleep pictures.
- **Buildings and interiors:** images generated from prompts (`scripts/make_flow_prompts.py`,
  `scripts/make_interiors_ai.py`) and uploaded to Cloud Storage.
- **Cut-out puppets:** Gemini redraws each character once in an A-pose
  (`scripts/make_rigs.py`); the script cuts it into 10 parts with joints, and shared CSS
  keyframes turn the joints, so every hand action works for every character with no new images.

## Files
| File | Role |
|---|---|
| `app/brain.py` | the player box: guard, prompt, schema, Gemini / Claude, voice |
| `app/game.py` | keyword rules, validate_action, resolve |
| `app/god.py` | the god box: keyword rules, prompt template, schema, checker, decide |
| `app/rag.py` | knowledge entries, retriever, prompt block |
| `app/knowledge/god_kb.json` | the hand-written knowledge |
| `app/knowledge/god_index.json` | the knowledge with embeddings |
| `app/godworld.py` | god actions on the player's own world |
| `scripts/build_god_index.py` | builds the index |
| `scripts/eval_god.py`, `evals/god/` | the test set and results |

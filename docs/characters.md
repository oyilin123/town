# Characters: how to add one

Every character (NPCs and the player) is built the same way, so a new one is one JSON file
and one command.

## What a character is made of

| Piece | File | Made by |
|---|---|---|
| Data: name, job, home, schedule, personality, relationships | `data/new_npcs/<id>.json` -> `data/world_seed.json` | you |
| Portrait (standing picture, 64 x 96) | `app/static/assets/npcs/<id>.png` | Flow image, cut by `add_npc.py` |
| Walk animation (4 x 4 sheet) | `app/static/assets/npcs/walk/<id>.png` | `scripts/make_sprites_ai.py` |

## The walk animation formula

All sheets come from one template, `data/templates/walk_template.png`, so every character
walks the same way:

- **Grid:** 4 x 4 cells of 96 x 144 px.
  - Rows: 1 walking down (towards you), 2 left, 3 right, 4 up (away from you).
  - Columns: the 4 steps of one walk cycle.
- **Drawing:** Gemini on Vertex AI gets the portrait and the template. It redraws the template
  frame for frame with the new character.
- **Cutting:** the script treats every sheet alike.
  - It keys out the magenta and gives every character the same height.
  - It puts the feet on the bottom of each cell.
  - It makes row 2 face left and mirrors it into row 3.
  - It rebuilds the side rows as a real walk cycle: step, pass, step, pass. The template's side
    frames all have the same leg in front, so on their own they slide. "Pass" is the widest step
    with the feet pulled in under the hips and the body 2 px higher (`side_steps()`).
    `python scripts/make_sprites_ai.py --steps` redoes this for the sheets that already exist.
  - It rejects sheets with a dirty background or empty frames, and draws those again.
- **Playing:** the page uses one rule for everyone (`pose()` in `app/static/js/village.js`).
  - The row comes from the walking direction.
  - The column moves on every 13 px walked.
  - Inside a building the stride is scaled to the room.

The template comes from Alice's sheet. To change how everybody walks, replace the template,
then redraw everyone with `python scripts/make_sprites_ai.py <all ids>`.

## Adding a character

1. Write `data/new_npcs/<id>.json`. `data/new_npcs/example.json` shows the fields. The home
   and the schedule places must be existing location ids.
2. Make a portrait in Flow in the same style as the others: full body, plain background.
3. Run:

   ```
   python scripts/add_npc.py data/new_npcs/<id>.json --avatar <portrait.png>
   ```

   The script:
   1. checks the JSON;
   2. cuts the portrait;
   3. draws the walk sheet from the template, which takes about one minute of Vertex AI time;
   4. draws and cuts the cut-out puppet for hand actions (see below), one more Gemini image;
   5. adds the character to `world_seed.json`;
   6. uploads the pictures and writes Firestore.

   Use `--local-only` to skip the upload and Firestore. Use `--no-walk` to skip the walk sheet;
   the character then slides without steps until you run
   `python scripts/make_sprites_ai.py <id>`.
4. Restart the server; the seed picks up the new files at start.

## The cast: characters waiting to move in

`data/cast.json` holds 86 ready-made characters: the library god mode takes newcomers from (nobody in it lives in town
until they are asked for). Each has a
name, age, job, appearance, personality, traits, backstory, likes, dislikes and a way of
speaking (`speech_style`, with a `sample_line`). Every kind of workplace has at least one of
them; men and women and all ages are mixed. Another 14 were written and set aside in
`data/cast_spare.json` (no pictures, not used).

25 of the 86 were drawn. The others cost nothing. For 14 of them `python scripts/make_variants.py` puts one
person's head on another one's body and repaints the clothes and the hair, in every picture they
need (walking, puppet, standing, sitting, asleep, sad, portrait, and the card table, where they wear
the same colours). Its table `WHO` says who is made of whom; to add someone, add a line with the id
of a person in `cast_spare.json` and run it with that id: they move to `cast.json`.

The other 47 are someone already drawn in other colours: `python scripts/make_recolors.py` repaints
the skin, the hair and each piece of clothing, again in every picture (the card table too). To add one,
add a line to its table `WHO` (id from `cast_spare.json`, whom to recolour, skin, hair, clothes; the
colour names are in `COLOURS`) and run it with that id. Look at the result with `--sheet PATH`.

- `python scripts/make_cast.py --text` writes the characters. Gemini fills in a roster fixed by
  the script (job, gender, age group), so the cast stays varied. A second run fills any gaps.
- `python scripts/make_cast.py --art 5` draws the next 5; `--art <id> <id>` draws those. Two
  pictures per character, both with `gemini-3-pro-image` (about $0.13 each):
  1. the character straight in the puppet's A-pose, drawn from the appearance text (two
     portraits for the style, `data/templates/rig_template.png` for the pose);
  2. the walk sheet, drawn from the portrait.

  The portrait costs nothing. The full-size A-pose drawing is cut along the puppet's lines and
  put together with the arms hanging, then made small like the other portraits. The puppet is
  then cut again with the walk frame's head. The cheaper `gemini-2.5-flash-image` was tried:
  its A-pose pictures were fine, but its walk sheets copied the template's own person.
- `python scripts/make_cast.py --sheet` puts every drawn portrait on one page to check.

When god mode moves someone in, the cast are only templates: a face, a character and a way of
speaking, with no fixed name. The town draws one at random from those whose pictures are ready
and who are not in this player's town yet (one with the asked-for job, if a job was given).

- **Name.** The player's, if they gave one. Otherwise a new one from `NAMES` in
  `app/godworld.py` that fits the template's gender and nobody in town has. The template's own
  name is replaced by theirs in the personality, backstory and speech.
- **Character.** If the player said what they are like ("a grumpy baker"), that sentence
  replaces the personality. Otherwise the template's personality stays.
- **Temperament** (stored on the person, so it is the same in every save). It comes from, in
  order:
  1. the player's words ("她很害羞", "a lazy one");
  2. else the template's traits and personality;
  3. else a random draw.
- **Their day** (`daily_routine`) follows the temperament, with a little randomness:
  - when they get up and go to bed (lazy people sleep late, calm ones go to bed early);
  - when work starts;
  - a random cafe, tavern or bakery for lunch;
  - an evening that fits them (cheerful at the tavern or square, shy and calm in the library or
    park, grumpy at home);
  - their `sleep` hours match the day.
- **Home.** A new house nobody lives in, else one is built for them, named after them.

The AI is told each person's personality and way of speaking whenever they talk, so each
newcomer sounds like themselves. With no template left, the old way still works: a look is
borrowed from the townspeople.

## Checking a sheet

Open `app/static/assets/npcs/walk/<id>.png`. All 16 frames should show the same person at the
same size, and the two middle rows should face left and right. If one looks wrong, run
`python scripts/make_sprites_ai.py <id>` again; each run is a fresh drawing.

## What characters do inside buildings

Inside buildings, characters use the same sheet. Nothing extra has to be drawn or set up for
a new character: their room animations come from three things that already exist.

1. **Where they work.** The server works it out from the schedule (`life.workplace`): the
   place where they spend the most on-duty time. Sleeping, resting, meals, drinks and walks do
   not count, and hours at home count 3/4. A live-in job such as a farm or a tavern still wins,
   while an evening of writing at home does not. Only at their workplace do they do the place's
   work; anywhere else they are a visitor.
2. **What the schedule says they are doing.** The activity text decides the mode:
   - "lunch", "dinner" or "a bite" means **eat**: food in both hands, lifted to the mouth, at a
     table spot away from the door.
   - "reading" means an **open book**: thumbs on the pages, a page turns now and then.
   - "writing" means a **notepad and pencil**.
   - "sorting" or "shelving" means a stack carried in the arms.
   - "working out" means **dumbbells**, "a movie" or "praying" means **sitting**, "music" or a
     "concert" means **swaying**. Anyone does these, not only the staff (`ACTIVITY_ANIM`).
   - "visiting", "shopping" or "delivering" means **wandering**.
   - Sleeping and being sick come from the needs.
3. **The kind of place.** It decides what the workers hold or do:
   - **Two hands:** bread at the bakery, a cup at the cafe, a clipboard at the clinic.
   - **One hand:** a hammer at the workshop, scissors at the salon.
   - **The whole body:** dumbbells at the gym, swaying at the music hall.

   The table is `HELD_ITEM`, `HELD_TOOL` and `WORK_ANIM` in `app/static/js/village.js`. Add a
   row there for a new kind of place.

Hand actions are done with a **cut-out puppet**, like a paper doll with pinned joints. The
walk sheet has the arms against the body, so the arms cannot be cut out of it. Instead
`scripts/make_rigs.py` asks Gemini for one more picture of the character: the same person in an
A-pose, arms held away from the body, empty hands (`data/templates/rig_template.png` shows the
pose; about $0.13). The script then:

1. keys out the background and scales the figure to the walk frame's height;
2. finds each arm as what lies beyond the gap between arm and body, the shoulder from the
   armpit, the fingertips as the far end, and the wrist where the skin starts;
3. cuts 10 parts: upper legs, lower legs, torso, head, and for each arm upper arm, forearm and
   hand;
4. takes the head (and long hair) from the character's own walk frame, so the face is exactly
   the one you see when they walk;
5. saves `app/static/assets/npcs/rig/<id>.png` (the 10 parts side by side) and `<id>.json`
   (the joints, and the turn that lets each arm hang).

The page nests the parts (upper arm > forearm > hand > what the hand holds) and turns them
around the joints with CSS variables. One set of keyframes (`pp-eat`, `pp-read`, `pp-write`,
`pp-lift`, `pp-hammer`, `pp-snip`, `pp-hold`, `pp-sway`) moves every character, because the
turns are angles, not positions. Eating, for example, raises the forearm until the hand is at the
mouth and tips the head a little. What a hand holds sits at the palm and stays upright. A
character without a puppet falls back to the walk frame. Run
`python scripts/make_rigs.py --recut --preview` to cut again for free and see every character in
every pose on one sheet (`D:/ai-town-work/rig_preview.png`).

Rooms with a bed or rows of seats list them in `ROOM_SPOTS` (fractions of the room picture).
Whoever sleeps there lies down in the bed, turned away from you: the back-view frame of their
own walk sheet, turned to run along the bed, head on the pillow. Each bed lists three things:
the pillow (`fx`, `fy`), which way the bed runs (`lie`: -90 pillow on the left, 90 on the right,
0 at the top) and where the bed's own turned-down blanket starts (`fold`). The page then lays a
piece of the room picture itself, cut from that blanket onwards, over the body. So the neck runs
under the real blanket, the shoulders show between pillow and blanket, and the pattern always
matches the bed. The head size comes from the character's puppet joints, not a fixed share of the
frame, so hats and long hair are not cut. Without a bed they lie the same way on a bedroll the
page draws, under a plain blanket. A new bedroom needs one `ROOM_SPOTS` line, measured on its
picture. This needs no extra picture, so a new character
sleeps the same way as soon as it has a walk sheet. (Closing the eyes in the front view was tried:
the faces differ too much, with glasses, fringes and eye colours, to find the eyes reliably.)
Nobody takes a spot someone else is in or walking to, or one right in front of somebody, where
they would hide each other (`crowded()`, measured by how tall people are drawn); in a full place they
take the emptiest spot there is. Strips of a floor mask where nobody should stand (flower beds) are
closed under `_closed` in `scripts/walk_fixes.json`. A speech bubble goes over or under its speaker,
wherever it covers the fewest faces. You (the player) use the same spots and
the same hands when you use a place.

Someone who is ill lies in bed too: at home in their own bed, at the clinic on the patients' bed
(its own `ROOM_SPOTS` line), with 🤒 over them instead of 💤. If the bed is taken, they sit on a
waiting chair and shiver there.

Names stay apart. In a row of sitters or a queue, a name that would cover one in front of it goes
to the other end of its person (under their feet instead of over their head), then one step
further out; it never drifts away from whoever it belongs to. A sitter's legs are in the seat or
under the table, so their name only goes further up, never down there. Food shows once someone has
sat down at the table, not on the way to it.

### Sitting down: one standard for every chair

Who sits: workers whose job is done sitting (a clerk at a desk), anyone resting, eating, watching a
film or praying, and a visitor who reads. They walk to a free seat, then sit. Every seat in every
room is one record in `app/static/assets/interiors/seats.json`:

| Field | Meaning |
|---|---|
| `box` | where the seat is in the room picture, `[x1, y1, x2, y2]` as fractions |
| `face` | where the person sitting there looks: `viewer` (towards you), `away` (back to you), `left`, `right` |
| `table` | a table or desk right in front of them |
| `back` | `away` seats only, optional: the backrest, the part of the picture laid over the person (a stool has none: the lower part of its box is used) |

`seatPlace()` in `village.js` turns a record into where the feet go and what hides what. The sitting
pictures are cut from the walk sheet and the puppet by `scripts/make_sit_frames.py`
(`npcs/sit/<id>.png`), free and the same for everyone; run it after redrawing a character. The same
goes for `scripts/make_sleep_faces.py` (`npcs/sleep/<id>.png`: on their back, eyes closed). One rule
per direction:

- **Towards you:** thighs folded, hips on the seat and shins hanging in front of it, so they sit
  *in* an armchair, not stand before it. With a table in front, the table in the picture hides their shins and feet
  (the lowest 22% of their standing height), so their body shows above the table as someone
  sitting behind it.
- **Sideways:** the side frame of their walk sheet is cut at the hip and the knee (the joints come
  from their puppet). The thigh lies flat on the seat and the shin hangs in front of it, never on top
  of the plank. A bench, a sofa or a chair with nothing close in front has `"edge": [x, y]`: the
  front edge the legs hang over, and how far down the picture they sit. At a chair drawn up to a
  table the shins are under the table (`tucked`). A child sits a little nearer the edge.
  To eat, the arm away from us takes the food to the mouth (`eatArm()`), over a picture without that hand
  (`npcs/eat/<id>.png`, made with the sitting ones). You sit and eat the same way.
- **Back to you:** the back frame, mid-back at the top of the backrest. The backrest itself is cut
  out of the room picture and laid over them, the same way the blanket is laid over someone in
  bed. So the head and shoulders show above the real chair, and the chair always matches.

Seats come from `scripts/find_seats.py`. It sends each room picture to Gemini
(`gemini-3-flash-preview`, high thinking, a few cents for all rooms) and keeps only seats a person
can walk to on the room's walk grid. On a long bench seen side-on the model marks a seat every
arm's length, and sitters there would cover each other: of sideways seats right above one another
(closer than 0.16 of the room's height) every other one is kept (`roomy()`). Rows facing you or
facing away stay whole, as in a real audience. Rooms where the model gets it wrong (the cinema and
chapel rows, a sofa's seats marked on its arms, a missed desk chair) are measured by hand in
`scripts/seats_manual.json`, which always wins; most rooms, and the benches out of doors, are in it
by now. `python scripts/find_seats.py --refilter` redoes the
checks and the merge without asking the model again. To check a room:

- `python scripts/find_seats.py --overlay` draws every seat on its picture
  (`D:/flow_assets/seats_check/`).
- Open the village with `?seats=<room>` (for example `/village?seats=cafe`) to fill every seat in
  that room with cast members, and its beds with sleepers. Zoom in and compare every seat empty and
  taken: is the body centred on it, and is the top of the chair back where the picture has it?

A new room needs no code: draw it, run `find_seats.py`, check it as above.

### Customers and friends

A visitor whose plan names someone in the room ("Chatting with Ivy", "Visiting Bob") goes to them.
If that person works there, the visitor stands at their counter; anyone else, they stand and talk.
Other visitors to a shop go up to whoever works there now and then (two in five, a new draw each
hour); one who came to buy, order, pick up or send something ("Buying stamps", "Sending a letter")
always does. A customer stands beside the worker and a little in front, far enough apart that neither
hides the other; a second one stands on the other side, then further out. Out of doors at a stall
they queue only on the open side, because the stall and its crates are on the other. Staff are
placed first, so a customer who comes in with them still finds them. Both turn to face each other.
The worker puts their work down while they talk (the puppet has only a front, so they show their
own walk frame turned towards the customer) and turns back when the customer leaves.

Someone whose plan is to talk ("Chatting on at the tavern") and who names nobody there stands and
talks with another talker if there is one. If not, they sit down beside someone already sitting
(the next stool at the bar, the same table), so they are placed after everyone else in the room.
Someone waiting in a room with chairs sits on one, and a patient who finds the clinic's bed taken
sits on a waiting chair. In the cinema and the chapel every visitor sits in the rows, facing the
front, whatever their plan's words. At the salon visitors sit in the chairs. At home people sit on
the sofa or a chair about half the time and potter about the rest (a new draw every hour and a
half).

When two people greet each other with a hug or a handshake, only one walks over, once, and whoever
is working (a stall keeper, a shopkeeper) stays where they are. Two people already side by side
do not move.

The chair behind a desk belongs to whoever works there: the doctor's, the librarian's, the post
office's, the mayor's. Visitors and you never take it, and the doctor, the librarian and the mayor
sit in it while they work (the post office's clerk works at the counter instead). `STAFF_SEAT` in `village.js` names it by its
box in `seats.json`, and `tests/test_walk.py` checks each one still matches a seat after a re-cut.

In the general store, the library, the museum and the flower shop, someone wandering about stops
at the back wall most of the time (shelves, books, pictures) and stands there looking at it, back to
you, a little longer than an ordinary stop. Wherever people stop and stand, there is floor two cells
either side of them, so nobody ends up half over a display case or a counter beside them.

### Behind the counter

Where the work is behind a counter (the cafe's espresso machine, the tavern's bar, the post
office's pigeonholes), the worker stands behind it, and the counter in the picture hides their
legs, the same way a table hides a sitter. It is set in `ROOM_SPOTS` in `village.js`, per room:

- `counter`: the furniture between them and you, as `[x1, x2, top]`: its left and right ends
  and the back edge of its top, in the room picture. Behind it, a person is cut off at `top`.
  A taller piece (the cafe's pastry case, the post office's sign post) is its own entry with a
  higher `top`, so whoever walks behind it shows only their head.
- `posts` with `in: true`: where they stand. A post's `fy` is a little below `top`, so the
  counter hides a quarter to a third of them (the puppets' heads are big: hiding half leaves a
  head on the counter). Staff take a post behind the counter before one outside it.
- `front`: the counter's open end. The floor behind a counter is not on the walk grid (nobody
  else goes there), so they walk to its end and step in, and come back out the same way before
  going anywhere else, never through the counter.
- `served`: where customers stand, across the counter from the worker, side by side along it.

A new counter room needs only these four lines; measure them on the picture with a grid over it.
`tests/test_walk.py` checks that the way in is floor, the posts are not, the counter covers each
post and hides no more than their legs, and customers stand in front.

### Where people can walk

Each room's walk grid (`interiors/<id>_walk.png`, 64 x 48, white = floor) is painted by Gemini
(`make_interiors_ai.py --masks`). It sometimes paints a rug, a mat or a strip of floor black, and
then nobody stands on the cafe's rug in front of the counter or behind the general store's
counter. Those boxes are listed by hand in `scripts/walk_fixes.json` and opened as floor: when a
mask is cut, and with `make_interiors_ai.py --fix-walk` on the masks there now (it only adds
floor; a box that is not joined to the rest of the floor is dropped, and the test says so).

On the town map people walk by the time that really passed, not frame by frame: a page left in
the background does not leave everyone hours behind the clock, still walking to work at noon. In a
room, walking along a path does the same (in steps of up to half a second), so on a slow computer
people still reach their table before their meal is over. Keys still move you in short steps, so you
cannot step through a thin wall.

### The square up close

The square opens like a building ("🔍 Look around" on its card, or walk in). Its picture
(`interiors/square.jpg`) comes from `make_interiors_ai.py`, like the rooms. Everyone on the
square, and everyone still walking there, shows up in it, each doing something different. Some
stroll, pairs chat and turn to face each other, some rest on the 12 bench seats, and some stop
at a stall to talk with whoever works it. A plan that says so comes first: someone "eating a
sandwich on a bench" sits on a bench and eats one (what they eat comes from the plan's words when
it names a food). On a festival the mix changes: Market Day keepers stand beside the four stalls
(on the open side, not on the crates), Lantern Night walkers carry lanterns, a concert sets people
swaying. On the town
map the crowd spreads out in rings around the fountain instead of standing in one heap.

## Temperament, gestures and walking with you

Every character gets one of six temperaments in each player's town: cheerful, shy, grumpy, calm,
dramatic or laid-back (`app/temper.py`). It is random (a hash of the player and the character), so
two players meet a different Bob, but it never changes for one player. Nothing has to be set up
for a new character. The temperament decides:

- **how they talk:** the AI gets the tone ("shy: short, hesitant, trails off...") and the rule
  brain has lines in that tone for hello, busy, low mood, yes and no;
- **how they walk:** `gait` gives speed, bounce, lean and step length. Shy people walk slowly and
  stoop a little; cheerful ones are quick and bouncy;
- **their gestures:** a grumpy person crosses their arms, a cheerful one waves or cheers;
- **how readily they come along with you.**

Gestures are puppet motions like the room actions (`.npc[data-gest="wave"]` in `style.css`):
wave, wave_small, nod, shake_head, bow, laugh, shrug, think, clap, cheer, point, facepalm,
cross_arms, hands_on_hips, surprised, shy, cry, sigh, yawn, scratch_head, thumbs_up,
hand_on_heart, dance, stomp, and for two people hug, handshake and high_five. The motions are
written for the arm on the left of the picture; the page mirrors the puppet to reach towards
someone on the right, and for a pair the other person steps up next to you first. A sign pops up
over the head (👋, 💧, ❤️...). The AI picks the gesture for whoever answers, and for you when you
say you do something ("*waves*", "I hug Ivy"). People standing together also greet each other
now and then with their own gestures.

Ask someone to walk with you ("follow me", "跟我走", "come to the cafe with me") and, if they
want to, they trail a few steps behind you on the street and come into buildings with you, for
two game hours or until you let them go ("you can go now"). "Bob, come here!" calls someone
over from anywhere. They say no when asleep, sick, busy at work without liking you a lot, or
just not keen; the temperament changes how easily they agree.


## Voice and memory

A character's voice needs nothing extra either. `app/voices.py` reads "NN-year-old woman/man" in
the appearance and gives them one of 12 fixed voices (woman/man; young under 35, adult, old 60+;
two of each, the id picks which). Every voice has the same 16 short sounds: hello, laugh,
chuckle, giggle, happy, sad, cry, angry, surprised, question ("Huh?"), think, sigh, yawn, shy,
agree, refuse ("Mm... no."). The page plays one with each answer and greeting. Their gesture and
mood change decide the feeling; their temperament decides how it comes out (a cheerful person
laughs out loud, a grumpy one chuckles, a shy one giggles) and plays it a little faster or slower.
To add or redo sounds: `python scripts/make_voices.py [--only m_old_a] [--redo]`.

Characters remember what happened with the player (`app/memory.py`): gifts, rudeness, hugs, walks
and what was said, with the day. They bring it up in conversation, and someone who likes or
remembers the player says hello first when the player comes by ("Oh, hey... the cinnamon roll...
yeah, that was nice of you.").

Memories fade like real ones: small things are forgotten within days, what really mattered
(rudeness, a hug on a bad day) never is, and something they keep thinking about stays clear (see
`docs/ai-pipeline.md`). At night they sum up a big day in one thought.

## Friends, rivals and festivals

Nothing extra to set for a new character either. How two people get on starts from their
temperaments, likes and workplace (`app/social.py`) and changes as they chat. Friends laugh and
pass on what the player did; people who can't stand each other snipe, quarrel (stomping, crossed
arms) and sometimes storm off home, and at the worst they keep out of each other's way. Now and
then two rivals make up. A character's card lists who they get on with and who they don't.

On festival days (`app/festivals.py`) most of the town goes to the venue. What they hold and do
there comes from the festival and their occupation (village.js `festHold`, `FEST_GEST`): a baker
brings bread to Market Day, everyone carries a lantern on Lantern Night and makes wishes, the
Harvest Fair is food and cheering, Music Night is dancing and clapping.
In the venue's close-up scene everyone has a place and something to do there (`FEST_PLAN`, see docs/api.md).

## At the card table

`scripts/make_card_poses.py` asks Gemini for one more picture per character: the same person with natural
proportions, from the waist up at a card table, in six poses (waiting, thinking, asking for a card, waving one
off, won, lost). It keys the background out, puts the table's edge on the same line in all six and writes
`npcs/cards/<id>.webp`. `henry_deal` is the dealer's sheet (dealing, turning the hidden card, paying) and
`hands` is the player's own two hands. About $0.13 each, once; `--recut` cuts again for free. Characters with
purple or pink hair go in `GREEN` (drawn on green instead of magenta). A new character without a sheet sits at
the table as their portrait, cut off at the waist by the table.

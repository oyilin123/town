"""Who lives in town besides the first eleven (data/world_seed.json): 30 grown-ups, all of them drawn
originals (the recoloured people stay in the library for god mode), and three children.

The faces and characters come from the cast (data/cast.json: all their pictures are drawn already);
the job, the home and the day are written here, the families too (app/family.py). The children's
pictures: scripts/make_recolors.py KIDS. Run again any time: people already in are replaced.
    python scripts/staff_town.py
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED, CAST = ROOT / "data" / "world_seed.json", ROOT / "data" / "cast.json"
VARIANTS = ROOT / "data" / "building_variants.json"

# houses for the two families, on lots that were kept free: (lot, ready-made house, name). After a change
# here draw the map again (scripts/make_placeholder_assets.py): the path to the door is in the picture.
HOUSES = {"sasha_home": ("lot_lane_north", "house_v4", "Sasha and Kellan's House"),
          "rhonda_home": ("lot_creekside", "house_v2", "Rhonda's House")}
VIA = {"sasha_home": [{"x": 346, "y": 184}]}     # where a door path bends, so that it does not run behind the house

# id: home, changes to the cast text, the day [(time, place, what)]. Lunch hours are staggered, so
# the cafe is not full at noon, and each place is staffed through its busy hours (life.HOURS).
STAFF = {
    "toby": ("apartment", {}, [
        ("07:00", "apartment", "Having breakfast at home"), ("08:00", "general_store", "Opening the store and stacking the shelves"),
        ("12:30", "cafe", "Having lunch"), ("13:15", "general_store", "Serving customers at the counter"),
        ("18:30", "tavern", "Having dinner at the tavern"), ("20:30", "apartment", "Relaxing at home")]),
    "sasha": ("sasha_home", {}, [
        ("06:00", "gym", "Morning training at the gym"), ("11:30", "bakery", "Having lunch"),
        ("12:15", "gym", "Training people at the gym"), ("17:30", "park", "Leading a jog through the park"),
        ("18:30", "sasha_home", "Having dinner at home"), ("19:30", "sasha_home", "Relaxing at home")]),
    "jasper": ("apartment", {"backstory": "Jasper left a high-end salon in the city because he preferred the 'honest faces' of Maple Creek, "
                             "though he still complains about the lack of fashion. He is trying to convince Mayor Frank to dye his hair turquoise."}, [
        ("07:30", "apartment", "Having breakfast at home"), ("08:30", "salon", "Cutting hair"),
        ("13:00", "cafe", "Having lunch"), ("13:45", "salon", "Cutting hair"),
        ("18:00", "square", "Chatting with friends"), ("19:30", "tavern", "Having dinner at the tavern"),
        ("21:30", "apartment", "Relaxing at home")]),
    "sadie": ("apartment", {}, [
        ("09:30", "apartment", "Having breakfast at home"), ("10:30", "library", "Reading about old films"),
        ("12:00", "cinema", "Selling popcorn and showing the films"), ("17:00", "cafe", "Having dinner"),
        ("17:45", "cinema", "Selling popcorn and showing the films"), ("22:45", "apartment", "Relaxing at home")]),
    "eleanor": ("apartment", {}, [
        ("07:00", "apartment", "Having breakfast at home"), ("08:15", "museum", "Showing visitors around the collection"),
        ("12:00", "tavern", "Having lunch"), ("12:45", "museum", "Looking after the collection"),
        ("17:15", "library", "Writing her memoirs"), ("19:00", "apartment", "Having dinner at home"),
        ("20:00", "apartment", "Reading at home")]),
    "victor": ("hotel", {}, [
        ("07:00", "hotel", "Welcoming guests at the front desk"), ("13:30", "cafe", "Having lunch"),
        ("14:15", "hotel", "Welcoming guests at the front desk"), ("20:00", "tavern", "Having dinner at the tavern"),
        ("21:00", "hotel", "Resting upstairs")]),
    "arthur": ("workshop", {}, [
        ("07:00", "workshop", "Having breakfast at home"), ("08:00", "workshop", "Sawing and mending furniture"),
        ("12:00", "square", "Eating a sandwich on a bench in the square"), ("12:45", "workshop", "Sawing and mending furniture"),
        ("18:00", "tavern", "Having dinner at the tavern"), ("20:00", "workshop", "Resting upstairs")]),
    "jonah": ("apartment", {}, [
        ("06:45", "apartment", "Having breakfast at home"), ("07:45", "chapel", "Lighting the candles and leading prayers"),
        ("12:15", "bakery", "Having lunch"), ("13:00", "chapel", "Listening to people's worries"),
        ("17:00", "park", "Taking an evening walk"), ("18:30", "apartment", "Having dinner at home"),
        ("20:00", "apartment", "Reading at home")]),
    "vera": ("hotel", {}, [
        ("09:00", "hotel", "Having breakfast at the inn"), ("10:00", "park", "Humming along with the birds"),
        ("12:00", "music_hall", "Rehearsing at the piano"), ("16:30", "tavern", "Having dinner"),
        ("17:15", "music_hall", "Playing the evening concert"), ("22:00", "hotel", "Resting upstairs")]),
    "kellan": ("sasha_home", {"occupation": "Lifeguard", "backstory": "A former prize fighter who grew tired of hurting people. Now he watches over "
                             "the swimming pool, teaches anyone who is afraid of the water, and rescues stray cats."}, [
        ("06:15", "sasha_home", "Having breakfast at home"), ("07:15", "pool", "Watching over the swimmers"),
        ("12:45", "tavern", "Having lunch"), ("13:30", "pool", "Watching over the swimmers"),
        ("17:30", "gym", "Working out after work"), ("18:30", "sasha_home", "Having dinner at home"),
        ("19:30", "sasha_home", "Relaxing at home")]),
    # ---- ten more of the drawn originals. Where somebody works already, they come at other hours or do the other half
    "beatrice": ("bakery", {"backstory": "Beatrice baked beside Alice's grandmother for thirty years and lives over the bakery. The shop is Alice's now, and "
                            "Beatrice minds it whenever Alice is out. She believes the mountain air is the secret ingredient that makes her crusts so flaky."}, [
        ("07:30", "bakery", "Having breakfast at home"), ("08:30", "bakery", "Kneading the dough"),
        ("13:15", "cafe", "Having lunch"), ("14:00", "bakery", "Selling bread"),
        ("18:00", "park", "Taking an evening walk"), ("19:00", "bakery", "Having dinner at home"), ("20:00", "bakery", "Resting upstairs")]),
    "silas": ("hotel", {"backstory": "Silas moved from the big city to find peace, but he ended up bringing his frantic work ethic to Bob's cafe instead. "
                        "He spent his first month in town trying to convince everyone that espresso is a food group."}, [
        ("08:00", "hotel", "Having breakfast at the inn"), ("09:00", "gym", "Working out"),
        ("10:30", "library", "Reading about coffee"), ("12:30", "cafe", "Making coffee and drawing in the foam"),
        ("20:00", "tavern", "Having dinner at the tavern"), ("21:30", "hotel", "Resting upstairs")]),
    "oliver": ("apartment", {"backstory": "Fresh out of university, Oliver came to help Grace at the school because he wanted a 'pastoral experience' to inspire "
                             "his unfinished novel. He often gets lost on the way to the schoolhouse despite it being one street over."}, [
        ("07:00", "apartment", "Having breakfast at home"), ("07:50", "school", "Teaching class"),
        ("12:00", "bakery", "Having lunch"), ("12:45", "school", "Teaching class"),
        ("16:30", "cafe", "Writing his novel"), ("18:30", "tavern", "Having dinner at the tavern"), ("20:30", "apartment", "Reading at home")]),
    "naomi": ("apartment", {"occupation": "Junior doctor", "backstory": "Naomi arrived as a medical intern and fell in love with the village's calm pace. She stayed to work beside Eve at "
                            "the clinic. She has already digitized the entire town's medical records, much to the confusion of the older residents."}, [
        ("07:30", "park", "Taking a morning jog"), ("08:45", "apartment", "Having breakfast at home"),
        ("10:00", "clinic", "Seeing patients"), ("13:30", "cafe", "Having lunch"), ("14:15", "clinic", "Seeing patients"),
        ("19:30", "tavern", "Having dinner at the tavern"), ("21:00", "apartment", "Relaxing at home")]),
    "felix": ("tavern", {"backstory": "Felix moved to Maple Creek to help his uncle Henry run the tavern and lives upstairs. He soon realized he had a talent for mixology and mediation. "
                         "He has a notebook full of 'cocktail recipes' that are actually just observations on human nature."}, [
        ("10:00", "tavern", "Having breakfast at home"), ("11:00", "park", "Taking a walk"),
        ("13:00", "tavern", "Polishing the glasses"), ("17:15", "square", "Having a snack"), ("18:00", "tavern", "Mixing drinks")]),
    "clara": ("apartment", {}, [
        ("07:15", "apartment", "Having breakfast at home"), ("08:15", "town_hall", "Sorting the town's papers"),
        ("12:30", "bakery", "Having lunch"), ("13:15", "town_hall", "Stamping permits"),
        ("17:30", "library", "Reading"), ("19:00", "cafe", "Having dinner"), ("20:00", "apartment", "Relaxing at home")]),
    "otis": ("hotel", {"backstory": "Otis has carried the mail since the town was half its current size. Jack does the rounds now, but the counter is still his. "
                       "He knows everyone's address by heart and refuses to use a GPS."}, [
        ("07:00", "hotel", "Having breakfast at the inn"), ("08:00", "park", "Taking his morning walk"),
        ("09:00", "post_office", "Weighing parcels at the counter"), ("12:30", "tavern", "Having lunch"),
        ("13:15", "post_office", "Serving customers at the counter"), ("17:30", "square", "Chatting with friends"),
        ("18:30", "hotel", "Having dinner at the inn"), ("20:00", "hotel", "Resting upstairs")]),
    "gus": ("farm", {"backstory": "Gus works as a hand on Dave's farm and lives there with his daughter Poppy, whom he raises on his own since her mother left. "
                     "He is the only one who knows how to fix the village's ancient tractor."}, [
        ("06:00", "farm", "Feeding the animals"), ("07:15", "farm", "Having breakfast at home"), ("08:00", "farm", "Working the fields"),
        ("12:15", "bakery", "Having lunch"), ("13:00", "farm", "Working the fields"),
        ("18:00", "farm", "Having dinner at home"), ("19:00", "farm", "Resting indoors")]),
    "rhonda": ("rhonda_home", {"backstory": "She took over the forge when her father retired and now shares the woodshop with Arthur, crafting intricate iron gates. "
                               "She has raised her son Theo alone since his father died."}, [
        ("07:00", "rhonda_home", "Having breakfast at home"), ("08:15", "workshop", "Hammering iron and mending gates"),
        ("12:30", "cafe", "Having lunch"), ("13:15", "workshop", "Hammering iron and mending gates"),
        ("17:15", "general_store", "Shopping"), ("18:00", "rhonda_home", "Having dinner at home"), ("19:00", "rhonda_home", "Relaxing at home")]),
    "martha": ("hotel", {"occupation": "Retired librarian", "backstory": "Martha managed the Maple Creek library for forty years before she handed the keys to Carol. She still comes in every day and has "
                         "surreptitiously corrected the grammar of every town notice ever posted. She claims the library basement is haunted by a very literate ghost."}, [
        ("08:00", "hotel", "Having breakfast at the inn"), ("09:30", "library", "Sorting the card catalogue"),
        ("12:45", "cafe", "Having lunch"), ("13:30", "library", "Helping readers"),
        ("16:30", "chapel", "Praying quietly"), ("17:30", "hotel", "Having dinner at the inn"), ("19:00", "hotel", "Resting upstairs")]),
}
SLEEP = {"sadie": ("23:45", "09:00"), "vera": ("23:30", "08:30"), "sasha": ("21:30", "05:15"), "jasper": ("23:00", "07:00"),
         "beatrice": ("21:30", "07:00"), "silas": ("23:00", "07:15"), "naomi": ("23:00", "07:00"), "felix": ("02:00", "09:30"),
         "otis": ("21:30", "06:00"), "martha": ("21:30", "07:00")}
# the families: husband and wife, and whose child is whose
COUPLES = [("sasha", "kellan")]
MORE = {"sasha": " She is married to Kellan; they have a son, Finn.", "kellan": " He is married to Sasha; they have a son, Finn."}


def school(home: str, up: str = "07:00") -> list:
    return [(up, home, "Having breakfast at home"), ("08:00", "school", "Reading and writing in class"),
            ("12:00", "park", "Eating a sandwich in the park"), ("13:00", "school", "Reading and writing in class"),
            ("15:00", "park", "Playing in the park"), ("16:30", "square", "Playing on the square"),
            ("17:50", home, "Having dinner at home"), ("18:50", home, "Playing at home")]


KID_SLEEP = {"from": "20:30", "to": "06:50"}
KIDS = [
    dict(id="finn", name="Finn", age=8, gender="boy", home="sasha_home", parents=["sasha", "kellan"], temper="cheerful",
         looks="Messy auburn hair, light brown skin, a green striped jumper and dark trousers.",
         personality="He races everyone everywhere and never stops asking 'Why?'. He wants to be a prize fighter who rescues kittens, just like his dad.",
         traits=["Energetic", "Curious", "Brave"], likes=["Racing", "Kittens", "Pancakes"], dislikes=["Bedtime", "Broccoli", "Sitting still"],
         backstory="Finn is the son of Sasha and Kellan. He can swim two lengths under water and tells everybody about it.",
         speech_style="Fast and excited, everything is 'the best ever' or 'so unfair', one question after another."),
    dict(id="poppy", name="Poppy", age=6, gender="girl", home="farm", parents=["gus"], temper="shy",
         looks="Long wavy brown hair with a flower in it, tanned skin and a yellow flowery dress.",
         personality="She knows every animal on the farm by name and talks to them more than to people. She hides behind her dad when somebody new comes.",
         traits=["Shy", "Gentle", "Dreamy"], likes=["Ducklings", "Wildflowers", "Bedtime stories"], dislikes=["Thunder", "Loud people", "Itchy socks"],
         backstory="Poppy lives on the farm with her dad Gus. She has a duckling called Button that follows her everywhere.",
         speech_style="Very short and quiet sentences, often about what her duckling Button thinks."),
    dict(id="theo", name="Theo", age=10, gender="boy", home="rhonda_home", parents=["rhonda"], temper="calm",
         looks="Messy black hair, dark brown skin and an orange hoodie.",
         personality="He takes things apart to see how they work and mostly gets them back together. He looks after the smaller children without being asked.",
         traits=["Clever", "Patient", "Inventive"], likes=["Old clocks", "Maps", "Drawing machines"], dislikes=["Being called little", "Rain", "Peas"],
         backstory="Theo lives with his mum Rhonda, the blacksmith. He is building a flying machine out of scrap from the woodshop.",
         speech_style="Thoughtful for his age, starts with 'Actually...' and explains how things work."),
]
# who gets on with whom, both ways: (a, b, a feels, b feels)
TIES = [("toby", "dave", 40, 45), ("toby", "alice", 45, 40), ("sasha", "kellan", 65, 65), ("jasper", "ivy", 50, 45),
        ("jasper", "sadie", 35, 25), ("sadie", "carol", 40, 35), ("eleanor", "carol", 55, 50), ("eleanor", "frank", -20, 10),
        ("victor", "jack", 20, 15), ("arthur", "henry", 60, 60), ("arthur", "frank", 35, 40),
        ("jonah", "grace", 45, 50), ("jonah", "eve", 45, 45), ("vera", "grace", 50, 45), ("vera", "victor", 30, -10),
        ("kellan", "eve", 35, 35), ("jasper", "arthur", 15, -15),
        ("beatrice", "alice", 65, 60), ("beatrice", "dave", 35, 35), ("silas", "bob", 35, 40), ("silas", "sadie", 35, 35),
        ("oliver", "grace", 45, 40), ("oliver", "carol", 30, 15), ("naomi", "eve", 50, 50), ("naomi", "sasha", 40, 40),
        ("felix", "henry", 65, 65), ("felix", "vera", 40, 40), ("clara", "frank", 40, 50), ("clara", "toby", 25, 30),
        ("otis", "jack", 40, 35), ("otis", "martha", 45, 40), ("gus", "dave", 50, 55), ("gus", "rhonda", 35, 35),
        ("rhonda", "arthur", 50, 55), ("martha", "carol", 45, 50), ("martha", "bob", -20, 10),
        ("finn", "poppy", 40, 30), ("finn", "theo", 55, 45), ("poppy", "theo", 45, 45), ("finn", "grace", 35, 40),
        ("poppy", "grace", 45, 45), ("theo", "grace", 45, 45), ("theo", "arthur", 55, 50), ("poppy", "dave", 45, 45)]
# what is no longer true of the first eleven now that others have come
TOLD_ANEW = {"grace": ("The only teacher at the town school;", "Runs the town school, with young Oliver to help her;"),
             "eve": ("The town's only doctor.", "The town's doctor.")}


def main():
    seed = json.loads(SEED.read_text(encoding="utf-8"))
    cast = {c["id"]: c for c in json.loads(CAST.read_text(encoding="utf-8"))}
    places = {l["id"] for l in seed["locations"]}
    kids = {k["id"] for k in KIDS}
    seed["npcs"] = [n for n in seed["npcs"] if n["id"] not in STAFF and n["id"] not in kids]
    for n in seed["npcs"]:
        if n["id"] in TOLD_ANEW:
            n["backstory"] = n["backstory"].replace(*TOLD_ANEW[n["id"]])
    lots, ready = {z["id"]: z for z in seed["map"]["lots"]}, {v["id"]: v for v in json.loads(VARIANTS.read_text(encoding="utf-8"))}
    for hid, (lot, style, name) in HOUSES.items():
        if hid in places:
            continue
        z, v = lots.pop(lot), ready[style]
        x, y = z["x"] + (z["width"] - v["width"]) // 2, z["y"] + (z["height"] - v["height"]) // 2
        seed["locations"].append({"id": hid, "type": "house", "name": name, "description": v["description"], "image": v["image"], "x": x, "y": y,
                                  "width": v["width"], "height": v["height"], "door": {"x": x + v["door"]["x"], "y": y + v["door"]["y"]},
                                  "district": z["district"], "room": style})
        places.add(hid)
    for loc in seed["locations"]:
        if loc["id"] in VIA:
            loc["door"]["via"] = VIA[loc["id"]]
    seed["map"]["lots"] = list(lots.values())
    family = {k["id"]: {"parents": k["parents"]} for k in KIDS}
    for k in KIDS:
        for p in k["parents"]:
            family.setdefault(p, {}).setdefault("children", []).append(k["id"])
    for a, b in COUPLES:
        family[a]["spouse"], family[b]["spouse"] = b, a
    for pid, (home, changes, day) in STAFF.items():
        c = dict(cast[pid], **changes)
        assert home in places and all(p in places for _, p, _ in day), pid
        n = {k: c[k] for k in ("id", "name", "occupation")}
        n.update(home=home, **{k: c[k] for k in ("personality", "traits", "backstory", "likes", "dislikes", "speech_style")},
                 mood=55, current_location=day[1][1], avatar=f"npcs/{pid}.png",
                 schedule=[{"time": t, "location": p, "activity": a} for t, p, a in day],
                 appearance=f"{c['age']}-year-old {c['gender']}. {c['appearance']}")
        n["backstory"] += MORE.get(pid, "")
        if pid in family:
            n["family"] = family[pid]
        if pid in SLEEP:
            n["sleep"] = dict(zip(("from", "to"), SLEEP[pid]))
        seed["npcs"].append(n)
    for k in KIDS:
        seed["npcs"].append(dict({x: k[x] for x in ("id", "name", "home", "personality", "traits", "backstory", "likes", "dislikes", "speech_style", "temper")},
                                 occupation="Pupil", mood=65, current_location="school", avatar=f"npcs/{k['id']}.png", child=True, family=family[k["id"]],
                                 schedule=[{"time": t, "location": p, "activity": a} for t, p, a in school(k["home"])], sleep=KID_SLEEP,
                                 appearance=f"{k['age']}-year-old {k['gender']}. {k['looks']}"))
    ids = {n["id"] for n in seed["npcs"]}
    seed["relationships"] = [r for r in seed["relationships"] if not {r["from_id"], r["to_id"]} & (set(STAFF) | kids)]
    home = [(a, b, 85, 85) for a, b in COUPLES] + [(p, k["id"], 90, 90) for k in KIDS for p in k["parents"]]
    for a, b, x, y in [t for t in TIES if set(t[:2]) != {"sasha", "kellan"}] + home:
        if a in ids and b in ids:
            seed["relationships"] += [{"from_id": a, "to_id": b, "affinity": x}, {"from_id": b, "to_id": a, "affinity": y}]
    SEED.write_text(json.dumps(seed, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(len(seed["npcs"]), "people,", len(seed["relationships"]), "relationships")


if __name__ == "__main__":
    main()

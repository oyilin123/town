"""Not the same day every day (app/routine.py): work, days off, evenings that vary, a drink when low."""
import time
from collections import Counter

import pytest

from app import create_app, life, routine


@pytest.fixture(scope="module")
def town():
    r = create_app({"TESTING": True, "REPO_BACKEND": "memory", "SECRET_KEY": "t"}).extensions["repo"]
    return {n.id: n for n in r.list_npcs()}, {l.id: l for l in r.list_locations()}


def _at(town, day, minute, **k):
    return {i: d.location for i, d in life.simulate_day(*town, day, minute, **k).items()}


def test_the_first_day_is_the_usual_one(town):
    npcs, locs = town
    for i, n in routine.today(npcs.values(), 1, locs).items():
        if n.family:                                   # (a parent may fetch a child from school: below)
            continue
        assert n.schedule == sorted(npcs[i].schedule, key=lambda e: e["time"])


def test_the_same_day_plays_out_the_same_way(town):
    assert _at(town, 9, 1230) == _at(town, 9, 1230)
    before = {i: list(n.schedule) for i, n in town[0].items()}
    routine.today(town[0].values(), 12, town[1])
    assert before == {i: n.schedule for i, n in town[0].items()}          # the lists themselves never change


def test_the_tavern_is_not_the_same_every_evening(town):
    crowds = [frozenset(i for i, at in _at(town, d, 20 * 60 + 30).items() if at == "tavern" and i not in ("henry", "felix")) for d in range(2, 30)]
    assert len(set(crowds)) > 20 and len(frozenset().union(*crowds)) >= 14
    assert max(Counter(i for c in crowds for i in c).values()) < 28       # nobody is there every night
    assert sum(map(len, crowds)) / len(crowds) >= 2.5                     # and it is not empty


def test_work_on_working_days_and_days_off(town):
    npcs, locs = town
    for d in range(2, 16):
        today = routine.today(npcs.values(), d, locs)
        for i, n in npcs.items():
            if n.child:
                assert life.workplace(n) is None
                continue
            job, off = life.workplace(n), routine.day_off(n, d, locs)
            there = [e for e in today[i].schedule if e["location"] == job]
            if not off:
                assert there, (d, i)
                if job != n.home and not n.family:       # (a parent may leave for the school gate and come back)
                    # the work itself stays as listed; lunch, and what they do before and after, varies
                    at_work = lambda s: [(e["time"], e["activity"]) for e in s if e["location"] == job and e["time"] < "17:00"]   # noqa: E731
                    assert at_work(today[i].schedule) == at_work(n.schedule), (d, i)
            elif job != n.home:
                assert not there, (d, i)
    grace, alice, henry = npcs["grace"], npcs["alice"], npcs["henry"]
    assert [routine.weekday(d) for d in range(2, 9) if routine.day_off(grace, d, locs)] == [5, 6]     # school: the weekend
    assert len([d for d in range(2, 9) if routine.day_off(alice, d, locs)]) == 1                      # a shop: a day in the week
    assert not any(routine.weekday(d) >= 5 and routine.day_off(alice, d, locs) for d in range(2, 30))
    assert not any(routine.day_off(henry, d, locs) for d in range(2, 30))
    # the two at the tavern take turns: never both off, each has a day in the week
    free = {i: {d for d in range(2, 9) if any("slow breakfast" in e["activity"] for e in routine.today(npcs.values(), d, locs)[i].schedule)}
            for i in ("henry", "felix")}
    assert len(free["henry"]) == len(free["felix"]) == 1 and not free["henry"] & free["felix"]


def test_no_two_working_days_are_the_same(town):
    npcs, locs = town
    days = [routine.today(npcs.values(), d, locs) for d in range(2, 30)]
    for i, n in npcs.items():
        seen = {tuple((e["location"], e["activity"]) for e in t[i].schedule) for t in days}
        assert len(seen) >= 8, (i, len(seen))


def test_families_eat_together_and_nobody_leaves_a_child_alone_at_night(town):
    npcs, locs = town
    kids, alone = [n for n in npcs.values() if n.child], 0
    for d in range(2, 30):
        t = routine.today(npcs.values(), d, locs)
        for k in kids:
            dinner = next(e for e in t[k.id].schedule if "Having dinner" in e["activity"])
            who = [p for p in k.family["parents"] if npcs[p].name in dinner["activity"]]
            alone += not who
            for p in who:
                e = life._schedule_entry(t[p], life._hhmm(life._hm(dinner["time"]) + 10))
                assert e["location"] == k.home and k.name in e["activity"], (d, k.id, p)
            for m in (1210, 1260, 1290):
                assert any(life._schedule_entry(t[p], life._hhmm(m))["location"] == k.home for p in k.family["parents"]), (d, k.id)
    assert alone < 28 * len(kids) * .25


def test_children_play_together(town):
    npcs, locs = town
    seen = 0
    for d in range(2, 30):
        t = routine.today(npcs.values(), d, locs)
        for k in (n for n in npcs.values() if n.child):
            for e in t[k.id].schedule:
                mate = next((o for o in npcs.values() if o.child and o.id != k.id and f"with {o.name}" in e["activity"]), None)
                if mate:
                    seen += 1
                    assert life._schedule_entry(t[mate.id], life._hhmm(life._hm(e["time"]) + 10))["location"] == e["location"], (d, k.id)
    assert seen > 20


def test_every_list_makes_sense(town):
    npcs, locs = town
    for d in range(2, 44):
        for i, n in routine.today(npcs.values(), d, locs, low=["carol", "eve"]).items():
            times = [e["time"] for e in n.schedule]
            assert times == sorted(set(times)) and all(e["location"] in locs and e["activity"] for e in n.schedule), (d, i)
            assert n.schedule[-1]["location"] == npcs[i].schedule[-1]["location"] or n.schedule[-1]["location"] == n.home
            if n.schedule != npcs[i].schedule:
                for e in n.schedule:
                    if e not in npcs[i].schedule:
                        assert life.is_open(locs[e["location"]], e["time"]) or e["location"] == n.home, (d, i, e)


def test_low_spirits_are_walked_swum_or_drunk_away(town):
    npcs, locs = town
    ways, acts = Counter(), {a for _, a, _ in routine.UNWIND}
    for i in ("carol", "eve", "bob", "arthur", "grace"):
        for d in range(2, 30):
            e = [e for e in routine.today(npcs.values(), d, locs, low=[i])[i].schedule if e["activity"] in acts]
            assert len(e) == 1 and e[0]["time"] >= "17:00", (i, d)
            ways[locs[e[0]["location"]].type] += 1
    assert ways.most_common(1)[0][0] == "tavern" and ways["tavern"] < .6 * sum(ways.values()) and len(ways) >= 5
    plain, sad = _at(town, 3, 16 * 60), _at(town, 3, 16 * 60, low=["carol"])
    assert plain == sad                                                   # nothing earlier in the day depends on it


def test_what_you_arranged_in_god_mode_stays(town):
    from copy import copy
    npcs, locs = dict(town[0]), town[1]
    npcs["dave"] = copy(npcs["dave"])
    npcs["dave"].schedule = npcs["dave"].schedule + [{"time": "20:00", "location": "library", "activity": "Reading", "fixed": True}]
    for d in range(2, 20):
        assert life._schedule_entry(routine.today(npcs.values(), d, locs)["dave"], "20:30")["location"] == "library"


def test_reading_with_carol_only_when_carol_is_there(town):
    npcs, locs = town
    for d in range(2, 30):
        t = routine.today(npcs.values(), d, locs)
        for e in t["eve"].schedule:
            if "with Carol" in e["activity"]:
                assert life._schedule_entry(t["carol"], "18:30")["location"] == e["location"]


def test_a_contest_now_and_then(town):
    npcs, locs = town
    days = 0
    for d in range(1, 60):
        t = routine.today(npcs.values(), d, locs)
        team = {i for i, n in t.items() for e in n.schedule if "race" in e["activity"] or "contest" in e["activity"]}
        if team:
            days += 1
            at = {(e := life._schedule_entry(t[i], "19:00"))["location"] for i in team}
            assert 2 <= len(team) <= 4 and len(at) == 1 and locs[at.pop()].type in ("pool", "gym") and d > 1
            assert all(" with " in life._schedule_entry(t[i], "19:00")["activity"] for i in team)
    assert 10 <= days <= 30


def test_a_low_mood_is_noted_for_this_evening_or_the_next():
    app = create_app({"TESTING": True, "REPO_BACKEND": "memory", "SECRET_KEY": "t"})
    c = app.test_client()
    c.post("/register", data={"username": "amy", "display_name": "Amy", "password": "secret1", "confirm": "secret1"})
    c.get("/api/me")
    repo = app.extensions["repo"]

    def at(game, **moods):
        u = repo.get_user("amy")
        u.clock, u.moods = dict(u.clock, game=game, real=time.time()), moods
        repo.save_user(u)
        return {n["id"]: n for n in c.get("/api/people").get_json()["npcs"]}
    at(3 * 1440 + 12 * 60, carol=-20)
    at(3 * 1440 + 18 * 60, eve=-20)
    low = repo.get_user("amy").world["low_days"]
    assert low == {"3": ["carol"], "4": ["eve"]}
    t = routine.today(repo.list_npcs(), 3, {l.id: l for l in repo.list_locations()}, low=["carol"])["carol"]
    e = next(e for e in t.schedule if e["activity"] in {a for _, a, _ in routine.UNWIND})
    if life.weather.weather_at(3, life._hm(e["time"]) + 20)["outdoor_ok"]:
        assert at(3 * 1440 + life._hm(e["time"]) + 20)["carol"]["location_id"] == e["location"]   # cheered up since, but it was the plan


def test_a_parent_fetches_the_child_from_school_and_they_go_home_together(town):
    npcs, locs = town
    came = Counter()
    for d in range(1, 29):
        for kid in ("finn", "poppy", "theo"):
            folks = npcs[kid].family["parents"]
            at, home = _at(town, d, 14 * 60 + 50), _at(town, d, 15 * 60 + 30)
            who = [p for p in folks if at[p] == "school"]
            assert len(who) <= 1 and (not who or routine.weekday(d) < 5), (d, kid)
            for p in who:
                assert at[kid] == "school" and home[kid] == home[p] == npcs[kid].home, (d, kid)
                came[p] += 1
        assert _at(town, d, 16 * 60 + 30)["gus"] != "school"
    assert came["gus"] == 20 and came["sasha"] >= 4 and came["kellan"] >= 4      # Poppy is six; Finn's parents take turns
    assert 1 <= came["rhonda"] <= 12                                             # Theo is ten and mostly comes home alone


def test_children_never_go_to_the_tavern_and_have_no_work(town):
    npcs, locs = town
    kids = {i for i, n in npcs.items() if n.child}
    assert kids == {"finn", "poppy", "theo"}
    for d in range(1, 22):
        for m in range(8 * 60, 23 * 60, 60):
            at = _at(town, d, m)
            assert all(at[k] != "tavern" for k in kids), (d, m)
        if routine.weekday(d) < 5:
            assert all(_at(town, d, 10 * 60)[k] in ("school", "clinic") for k in kids)    # (or ill)
    assert all(_at(town, 1, 10 * 60)[k] == "school" for k in kids)


def test_another_errand_does_not_keep_the_old_round(town):
    """The mayor's round (an entry with "route") swapped for an errand: he is where the label says."""
    people, places = town
    usual = {(e["activity"]) for n in people.values() for e in n.schedule if e.get("route")}
    for day in range(2, 30):
        for n in routine.today(people.values(), day, places).values():
            for e in n.schedule:
                assert not e.get("route") or e["activity"] in usual, (day, n.id, e)


def test_one_slow_breakfast_on_a_day_off(town):
    people, places = town
    seen = [life.simulate_day(people, places, 14, m)["frank"].activity for m in (7 * 60, 7 * 60 + 30, 8 * 60)]
    assert not any("breakfast" in a.lower() for a in seen), seen          # (the slow one is at 8:20)
    assert "breakfast" in life.simulate_day(people, places, 14, 8 * 60 + 25)["frank"].activity.lower()


def test_a_shop_is_shut_when_its_people_have_the_day_off(town):
    """A shop with one baker is closed on the baker's day off, for the player as for everybody else."""
    from app import game
    npcs, locs = town
    bakers = [n for n in npcs.values() if life.workplace(n) == "bakery"]
    alone = {i: n for i, n in npcs.items() if n not in bakers[1:]}
    off = next(d for d in range(2, 9) if routine.day_off(bakers[0], d, locs))
    assert routine.resting(alone.values(), off, locs)["bakery"] == [bakers[0].name]
    assert "bakery" not in routine.resting(alone.values(), off + 1, locs)
    w = game.World(locs, alone, "10:00", "square", day=off + 1)               # (the world counts days from 1)
    assert "closed today" in game.door_shut(w, "bakery") and bakers[0].name in game.door_shut(w, "bakery")
    assert game.door_shut(game.World(locs, alone, "10:00", "square", day=off + 2), "bakery") is None
    today = routine.today(alone.values(), off, locs)
    assert not any(e["location"] == "bakery" for n in today.values() if n.id != bakers[0].id for e in n.schedule if "lunch" in e["activity"].lower())


def test_old_residents_look_in_at_the_new_part_of_town_now_and_then():
    """The town has grown a new quarter to the west: people from the old town go there, but not often."""
    from app import godworld
    r = create_app({"TESTING": True, "REPO_BACKEND": "memory", "SECRET_KEY": "t"}).extensions["repo"]
    base, npcs, s = r.list_locations(), r.list_npcs(), r.get_map_settings()
    w = godworld.empty()
    view = lambda: godworld.view(w, base, npcs, s)                                    # noqa: E731
    godworld.expand(w, view(), "west", 9)
    for kind, n in (("house", 5), ("house", 5), ("house", 5), ("cafe", 3), ("bookshop", 1), ("tea_house", 1)):
        godworld.build(w, view(), base, kind, n, "west")
    for job in ("Barista", "Barista", "Barista", "Tea maker", "Bookseller"):      # (nobody comes where nobody serves)
        godworld.spawn(w, view(), base, npcs, None, job)
    v = view()
    trips, days = {}, 21
    for day in range(2, 2 + days):
        for i, p in routine.today(v.npcs.values(), day, v.locations).items():
            if i.startswith("n_"):
                continue
            far = [e for e in p.schedule if e["location"] not in (p.home, life.workplace(v.npcs[i]))
                   and routine._reach(v.npcs[i], v.locations[e["location"]], v.locations) > routine.FAR]
            assert len(far) <= 1, (day, i, far)
            if far:
                trips.setdefault(i, []).append(day)
                assert routine.outing_day(v.npcs[i], day)
    total = sum(map(len, trips.values()))
    assert len(trips) >= len(v.npcs) / 4                  # many have been there...
    assert total / days < len(v.npcs) * .15               # ...few on any one day...
    assert max(map(len, trips.values())) <= days / 3      # ...and nobody all the time

"""Town map geometry: curved roads, the creek, doors and the walk graph.

The layout lives in data/world_seed.json ("map" + every location's x/y/size).
Everything else is derived from it here, so adding a building, a road or a
new district is a data change only:

  * roads    - control points, smoothed into curves (Catmull-Rom). A point is
               either {"x", "y"} or the name of a junction shared by roads.
  * doors    - every location's front door (bottom centre, or its own "door").
               Each door is joined to the nearest road automatically.
  * nav      - the walk graph sent to the browser: nodes + edges. People walk
               along it with a shortest-path search, so a new road or building
               is walkable without code changes.

Points are stored as {"x", "y"} dicts because Firestore cannot hold nested
arrays. The API sends nav as plain [x, y] pairs, which it can.
"""
from __future__ import annotations

import heapq
import math

SAMPLE_STEP = 28        # px between points on a smoothed road


# ---------------------------------------------------------------- points
def as_xy(p) -> tuple:
    """A point {"x", "y"} (or [x, y], as older saves have it)."""
    return (p["x"], p["y"]) if isinstance(p, dict) else tuple(p)


def point(p, junctions: dict) -> tuple[float, float]:
    if isinstance(p, str):
        p = junctions[p]
    return float(p["x"]), float(p["y"])


DROP_MAX = 90   # px: a door this close above a road gets a straight path down to it


def door_point(loc) -> tuple[int, int]:
    """Where a location's door is: its own "door" if set, else bottom centre."""
    door = getattr(loc, "door", None) if not isinstance(loc, dict) else loc.get("door")
    if door:
        return int(door["x"]), int(door["y"])
    get = (lambda k: loc[k]) if isinstance(loc, dict) else (lambda k: getattr(loc, k))
    return get("x") + get("width") // 2, get("y") + get("height")


def _catmull(p0, p1, p2, p3, t):
    t2, t3 = t * t, t * t * t
    return tuple(0.5 * (2 * b + (-a + c) * t + (2 * a - 5 * b + 4 * c - d) * t2 + (-a + 3 * b - 3 * c + d) * t3)
                 for a, b, c, d in zip(p0, p1, p2, p3))


def smooth(ctrl: list[tuple[float, float]], step: float = SAMPLE_STEP) -> list[list]:
    """Curve through every control point. Returns [(index_of_ctrl_or_None, (x, y)), ...]."""
    out = []
    n = len(ctrl)
    for i in range(n - 1):
        p0, p1, p2 = ctrl[max(i - 1, 0)], ctrl[i], ctrl[i + 1]
        p3 = ctrl[min(i + 2, n - 1)]
        k = max(1, round(math.dist(p1, p2) / step))
        out.append((i, p1))
        for j in range(1, k):
            out.append((None, _catmull(p0, p1, p2, p3, j / k)))
    out.append((n - 1, ctrl[-1]))
    return out


def road_curves(m: dict) -> list[dict]:
    """Every road as a dense polyline: [{"id", "kind", "width", "draw", "points": [(x, y), ...]}]."""
    junctions = m.get("junctions", {})
    curves = []
    for r in (r for r in m.get("roads", []) if "points" in r):
        ctrl = [point(p, junctions) for p in r["points"]]
        pts = [xy for _, xy in smooth(ctrl)] if r.get("smooth", True) else ctrl
        curves.append(dict(id=r["id"], kind=r.get("kind", "street"), width=r.get("width", 50),
                           draw=r.get("draw", True), points=pts))
    return curves


def water_curves(m: dict) -> list[dict]:
    return [dict(id=w["id"], width=w.get("width", 50),
                 points=[xy for _, xy in smooth([point(p, {}) for p in w["points"]])])
            for w in m.get("water", [])]


# ---------------------------------------------------------------- walk graph
def _project(p, a, b):
    """Closest point to p on segment a-b, and its distance."""
    ax, ay = a
    dx, dy = b[0] - ax, b[1] - ay
    L = dx * dx + dy * dy
    t = 0.0 if L == 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L))
    q = (ax + t * dx, ay + t * dy)
    return q, math.dist(p, q), t


GRID = 400               # px: the squares roads are looked up by (build_nav)


def _crossing(nodes, line, line2):
    """The first place two roads cross without sharing a node: (i, j, (x, y)) = between their
    nodes i, i + 1 and j, j + 1; None = they do not."""
    for i in range(len(line) - 1):
        (ax, ay), (bx, by) = nodes[line[i]], nodes[line[i + 1]]
        for j in range(len(line2) - 1):
            if {line[i], line[i + 1]} & {line2[j], line2[j + 1]}:
                continue
            (cx, cy), (dx, dy) = nodes[line2[j]], nodes[line2[j + 1]]
            if max(ax, bx) < min(cx, dx) or max(cx, dx) < min(ax, bx) or max(ay, by) < min(cy, dy) or max(cy, dy) < min(ay, by):
                continue
            den = (bx - ax) * (dy - cy) - (by - ay) * (dx - cx)
            if not den:
                continue
            t = ((cx - ax) * (dy - cy) - (cy - ay) * (dx - cx)) / den
            u = ((cx - ax) * (by - ay) - (cy - ay) * (bx - ax)) / den
            if 1e-6 < t < 1 - 1e-6 and 1e-6 < u < 1 - 1e-6:
                return i, j, (ax + t * (bx - ax), ay + t * (by - ay))
    return None


def build_nav(m: dict, locations) -> dict:
    """Walk graph: {"nodes": {id: [x, y]}, "edges": [[a, b], ...],
    "doors": {location_id: node_id}, "footpaths": [[door_xy, (bend_xy, ...) road_xy], ...]}.
    A door may list "via" points ({"x", "y", "via": [{"x", "y"}, ...]}): its path bends there first,
    e.g. down past a fence or a flower bed, before it heads for the nearest road."""
    junctions = m.get("junctions", {})
    nodes: dict[str, tuple[float, float]] = {}
    edges: set[tuple[str, str]] = set()
    lines: list[tuple[str, bool, list]] = []            # (road id, made in god mode, its node ids)

    def add_edge(a, b):
        if a != b:
            edges.add((a, b) if a < b else (b, a))

    for r in m.get("roads", []):
        if "points" not in r:               # old rectangle roads (data not re-seeded yet): skip
            continue
        ctrl_ids = [p if isinstance(p, str) else f"{r['id']}.{i}" for i, p in enumerate(r["points"])]
        ctrl = [point(p, junctions) for p in r["points"]]
        samples = smooth(ctrl) if r.get("smooth", True) else [(i, p) for i, p in enumerate(ctrl)]
        prev, seg, line = None, 0, []
        lines.append((r["id"], bool(r.get("added")), line))
        for idx, xy in samples:
            if idx is not None:
                nid, seg = ctrl_ids[idx], idx
            else:
                nid = f"{r['id']}.{seg}.{len(nodes)}"
            nodes.setdefault(nid, xy)
            if prev:
                add_edge(prev, nid)
            prev = nid
            line.append(nid)

    # where a road made in god mode crosses another one: a crossroads, people can turn there
    # (a town can grow without end, so only roads whose boxes touch are compared)
    boxes = [(min(p[0] for p in q), min(p[1] for p in q), max(p[0] for p in q), max(p[1] for p in q))
             for q in ([nodes[n] for n in line] for _, _, line in lines)]
    for i, (rid, new, line) in enumerate(lines):
        if not new:
            continue
        for j, (other, new2, line2) in enumerate(lines):
            if j == i or (new2 and j < i):
                continue
            p, q = boxes[i], boxes[j]
            if p[2] < q[0] or q[2] < p[0] or p[3] < q[1] or q[3] < p[1]:
                continue
            hit = _crossing(nodes, line, line2)
            while hit:
                a, c, xy = hit
                nid = f"x:{rid}:{other}:{len(nodes)}"
                nodes[nid] = xy
                for ln, k in ((line, a), (line2, c)):
                    p, q = ln[k], ln[k + 1]
                    edges.discard((p, q) if p < q else (q, p))
                    add_edge(p, nid)
                    add_edge(nid, q)
                    ln.insert(k + 1, nid)
                hit = _crossing(nodes, line, line2)

    grid: dict[tuple[int, int], set] = {}               # the stretches of road in each square of the land

    def cells(a, b):
        (ax, ay), (bx, by) = nodes[a], nodes[b]
        for i in range(int(min(ax, bx) // GRID), int(max(ax, bx) // GRID) + 1):
            for j in range(int(min(ay, by) // GRID), int(max(ay, by) // GRID) + 1):
                yield i, j

    for e in edges:
        for c in cells(*e):
            grid.setdefault(c, set()).add(e)

    def around(x, y, r):                                # every stretch of road within r (and some more)
        found = set()
        for i in range(int((x - r) // GRID), int((x + r) // GRID) + 1):
            for j in range(int((y - r) // GRID), int((y + r) // GRID) + 1):
                found |= grid.get((i, j), set())
        return found

    doors, footpaths = {}, []
    for loc in locations:
        lid = loc["id"] if isinstance(loc, dict) else loc.id
        door = d = door_point(loc)
        raw = getattr(loc, "door", None) if not isinstance(loc, dict) else loc.get("door")
        via = [tuple(map(float, as_xy(v))) for v in ((raw or {}).get("via") or [])]
        if via:
            d = via[-1]                         # the road is joined from the last bend
        best = drop = None
        r = GRID
        while edges and r < 10 ** 8:                    # look further out until the nearest road is surely in
            near = around(*d, r) if r < 64 * GRID else edges
            if near and min(_project(d, nodes[a], nodes[b])[1] for a, b in near) * 1.6 <= r:
                break
            if near is edges:
                break
            r *= 2
        for a, b in sorted(near if edges else ()):
            q, dist, t = _project(d, nodes[a], nodes[b])
            if best is None or dist < best[1]:
                best = (q, dist, t, a, b)
            (ax, ay), (bx, by) = nodes[a], nodes[b]   # straight down from the door onto this road
            if ax != bx and min(ax, bx) <= d[0] <= max(ax, bx):
                t = (d[0] - ax) / (bx - ax)
                y = ay + t * (by - ay)
                if y > d[1] and (drop is None or y - d[1] < drop[1]):
                    drop = ((d[0], y), y - d[1], t, a, b)
        if best and drop and drop[1] <= max(DROP_MAX, best[1] * 1.6):
            best = drop                          # a straight path down looks right in this view
        door_id = f"door:{lid}"
        nodes[door_id] = door
        doors[lid] = door_id
        if best is None:
            continue
        q, _, t, a, b = best
        if t <= 0.0001:
            join = a
        elif t >= 0.9999:
            join = b
        else:                                   # split the road edge at the joining point
            join = f"join:{lid}"
            nodes[join] = q
            old = (a, b) if a < b else (b, a)
            edges.discard(old)
            for c in cells(*old):
                grid[c].discard(old)
            for e in ((a, join), (join, b)):
                add_edge(*e)
                for c in cells(*e):
                    grid.setdefault(c, set()).add(tuple(sorted(e)))
        prev = door_id
        for i, v in enumerate(via):
            nodes[f"via:{lid}.{i}"] = v
            add_edge(prev, f"via:{lid}.{i}")
            prev = f"via:{lid}.{i}"
        add_edge(prev, join)
        footpaths.append([list(map(round, p)) for p in [door, *via, nodes[join]]])

    return {
        "nodes": {k: [round(v[0]), round(v[1])] for k, v in nodes.items()},
        "edges": sorted([a, b] for a, b in edges),
        "doors": doors,
        "footpaths": footpaths,
    }


def shortest_path(nav: dict, start: str, goal: str) -> list[str] | None:
    """Dijkstra on the walk graph (the browser runs the same search)."""
    adj: dict[str, list[str]] = {}
    for a, b in nav["edges"]:
        adj.setdefault(a, []).append(b)
        adj.setdefault(b, []).append(a)
    nodes = nav["nodes"]
    dist, prev = {start: 0.0}, {}
    heap = [(0.0, start)]
    while heap:
        d, u = heapq.heappop(heap)
        if u == goal:
            path = [u]
            while u in prev:
                u = prev[u]
                path.append(u)
            return path[::-1]
        if d > dist.get(u, math.inf):
            continue
        for v in adj.get(u, []):
            nd = d + math.dist(nodes[u], nodes[v])
            if nd < dist.get(v, math.inf):
                dist[v], prev[v] = nd, u
                heapq.heappush(heap, (nd, v))
    return None

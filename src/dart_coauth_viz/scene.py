"""The co-author network scene: positions, labels, notes and new-organization pop-ups, and drawing
one frame of it with matplotlib. Used for the video, the still and the web export.

One node per author, one link per pair who share a paper. Node color = the domain most of that
author's papers fall in; node size = number of papers so far. Labels show each named author's
affiliation as of the year on screen. Each organization's first appearance flashes as a short label
beside the author who brought it, where there is room, and joins the "New organizations" list.
"""
from __future__ import annotations

import collections
import math
import re
from dataclasses import dataclass

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import networkx as nx
import numpy as np
from matplotlib.collections import LineCollection

from . import openalex
from .affiliations import new_orgs, timelines
from .config import ACCENT, DOMAINS, THEMES, Config
from .graph import build, layout, network


def clip(text, n):
    """Shorten to at most n characters at a word boundary."""
    if len(text) <= n:
        return text
    cut = text[:n - 1].rsplit(" ", 1)[0].rstrip(",(–-")
    return cut + "…"


@dataclass
class Data:
    """Everything read from the inputs, shared by the dark and light scenes and the web export."""
    cfg: Config
    A: dict
    P: list
    G: nx.Graph
    first_link: dict
    works: dict
    first: int
    last: int


def load_data(cfg: Config, fetch=True, log=print) -> Data:
    """Read the publication list, build the graph and get affiliations (fetching any DOIs missing
    from the OpenAlex cache unless fetch=False)."""
    if not cfg.pubs or not cfg.pubs.exists():
        raise FileNotFoundError(f"publication list not found: {cfg.pubs}")
    A, P_all = build(cfg, warn=log)
    first, last = cfg.years(p["year"] for p in P_all)
    P, G, first_link = network(A, P_all, first, last)
    if fetch:
        works = openalex.update_cache(cfg, [p["doi"] for p in P], log=log)
    else:
        works = openalex.load_works(cfg)
        missing = sum(1 for p in P if p["doi"] and p["doi"] not in works)
        if missing:
            log(f"warning: {missing} DOIs are not in the OpenAlex cache; their affiliations are left out")
    log(f"{len(P)} papers {first}-{last}, {G.number_of_nodes()} authors, {G.number_of_edges()} co-author links")
    return Data(cfg, A, P, G, first_link, works, first, last)


class Scene:
    def __init__(self, data: Data, mode="dark", relayout=False, counter="pairs", log=print):
        cfg = self.cfg = data.cfg
        self.data, self.log = data, log
        self.first, self.last = data.first, data.last
        self.W, self.H, self.DPI = cfg.width, cfg.height, cfg.dpi
        self.t = THEMES[mode]
        ci = 0 if mode == "dark" else 1
        self.colors = {name: cols[ci] for name, *cols in DOMAINS}
        self.colors.setdefault("Unclassified", self.t["ink2"])
        A, P, G = data.A, data.P, data.G
        self.A, self.P, self.G = A, P, G
        pos = layout(G, cfg, relayout)
        self.keys = list(G.nodes)
        self.xy = np.array([pos[k] for k in self.keys])
        self.idx = {k: i for i, k in enumerate(self.keys)}
        self.born = np.array([A[k]["first"] for k in self.keys])
        # paper times per author, to grow node size over time
        self.ptimes = [np.sort([P_i["time"] for P_i in P if k in P_i["authors"]]) for k in self.keys]
        self.ncol = [self.colors[A[k]["domains"].most_common(1)[0][0]] for k in self.keys]
        edges = sorted(data.first_link.items(), key=lambda kv: kv[1])
        self.e_ab = np.array([(self.idx[a], self.idx[b]) for (a, b), _ in edges]).reshape(-1, 2)
        self.e_t = np.array([t for _, t in edges])
        self.e_w = np.array([G.edges[e]["weight"] for e, _ in edges])
        self.paper_t = np.sort([p["time"] for p in P])
        # pairs who have co-authored 2+ papers: counted from the date of their second shared paper
        shared = collections.defaultdict(list)
        for p in P:
            ks = p["authors"]
            for i, a in enumerate(ks):
                for b in ks[i + 1:]:
                    shared[tuple(sorted((a, b)))].append(p["time"])
        self.counter = counter
        self.repeat_t = np.sort([sorted(ts)[1] for ts in shared.values() if len(ts) > 1])
        top = sorted(self.keys, key=lambda k: -len(A[k]["papers"]))[:cfg.n_labels]
        team = [k for k in cfg.team if k in self.idx]
        missing = set(cfg.team) - set(team)
        if missing:
            log("warning: team members not in the author list: " + ", ".join("|".join(k) for k in sorted(missing)))
        self.team = {self.idx[k] for k in team}
        # team first so their labels get the clearest spots;
        # affiliation steps [(time, text)] per label, shown as of the animation date
        aff = self.timelines = timelines(P, data.works, cfg)
        self.labels = [(self.idx[k], cfg.team[k], aff.get(k, [])) for k in team] + \
                      [(self.idx[k], A[k]["name"], aff.get(k, [])) for k in top if k not in cfg.team]
        self.label_off = self.place_labels()
        self.view = None
        # separate groups (no co-author link to the main network): the largest gets a callout,
        # other sizeable ones a short note, in the final hold
        comps = sorted(nx.connected_components(G), key=len, reverse=True)
        self.outer_groups = [np.array([self.idx[k] for k in g]) for g in comps[1:]]
        self.callout, self.notes = None, []
        if len(comps) > 1:
            grp = comps[1]
            gp = sorted((p for p in P if set(p["authors"]) & grp), key=lambda p: p["time"])
            yrs = sorted(p["year"] for p in gp)
            title = cfg.callout_title or self._topic(gp[0]["title"])
            self.callout = dict(
                idx=np.array([self.idx[k] for k in grp]),
                text=f"{title}\n{len(grp)} authors, {len(gp)} papers, {yrs[0]}–{yrs[-1]}\n"
                     "no co-authors in the main network")
        for grp in comps[2:]:
            if len(grp) < cfg.note_min_authors:
                continue
            gp = sorted((p for p in P if set(p["authors"]) & grp), key=lambda p: p["time"])
            topic = self._topic(gp[0]["title"])
            yrs = sorted({p["year"] for p in gp})
            when = f"{yrs[0]}" if len(yrs) == 1 else f"{yrs[0]}–{yrs[-1]}"
            npap = "" if len(gp) == 1 else f", {len(gp)} papers"
            self.notes.append(dict(idx=np.array([self.idx[k] for k in grp]),
                                   text=f"{topic}\n{len(grp)} authors{npap}, {when}"))
        if self.callout:
            self.place_notes()
        # organizations, at their first appearance
        self.orgs = [(t, org, self.idx[k]) for t, org, k in new_orgs(P, data.works, cfg) if k in self.idx]
        self.org_t = np.array([t for t, _, _ in self.orgs])
        self.org_off = self.place_orgs()

    def _topic(self, title):
        title = re.sub(r"<[^>]+>", "", title)
        return next((v for k, v in self.cfg.group_topics.items() if k.lower() in title.lower()),
                    title[:38] + ("…" if len(title) > 38 else ""))

    def place_notes(self):
        """Place the ocean callout and the group notes beside their groups in the final view:
        inside the frame, clear of the name labels, every outer group and each other, with short
        leader lines and as few nodes covered as possible."""
        cx, cy, r = self.target_view(self.last + 2)
        ppu = (self.H / self.DPI * 72) / (2 * r)
        P_ = (self.xy - [cx, cy]) * ppu
        half_w, half_h = 0.74 * self.W / self.DPI * 72 / 2, self.H / self.DPI * 72 / 2
        boxes = list(self.label_boxes)
        items = [dict(self.callout, fs=13)] + [dict(n, fs=10.5) for n in self.notes]
        geo = []
        for it in items:
            g = P_[it["idx"]]
            c = g.mean(0)
            gr = max(np.linalg.norm(g - c, axis=1).max() * 1.35, 8)
            geo.append((c, gr))
        # labelled groups are obstacles; other small groups just count as covered dots
        rings = [(c[0] - gr, c[1] - gr, c[0] + gr, c[1] + gr) for c, gr in geo]
        overlap = lambda b, o: not (b[2] < o[0] or b[0] > o[2] or b[3] < o[1] or b[1] > o[3])
        placed = []
        for n_it, (it, (c, gr)) in enumerate(zip(items, geo)):
            # obstacles: labels, notes placed so far, and every other labelled group's ring
            obst = boxes + [rb for j, rb in enumerate(rings) if j != n_it]
            hit = lambda b: any(overlap(b, o) for o in obst + [rings[n_it]])  # box also clear of own ring
            fs = it["fs"]
            nl = it["text"].count("\n") + 1
            w = 0.53 * fs * max(map(len, it["text"].split("\n"))) + 1.2 * fs + 4
            h = nl * fs * 1.35 + 1.2 * fs
            away = math.atan2(c[1], c[0])
            best = None
            for dist in np.arange(gr + 12, gr + 360, 12):
                for k in range(64):
                    a = 2 * math.pi * k / 64
                    dx, dy = dist * math.cos(a), dist * math.sin(a)
                    ha = "left" if dx >= 0 else "right"
                    x0 = c[0] + dx if ha == "left" else c[0] + dx - w
                    b = (x0 - 4, c[1] + dy - h / 2 - 4, x0 + w + 4, c[1] + dy + h / 2 + 4)
                    if b[0] < -half_w + 6 or b[2] > half_w - 6 or b[1] < -half_h + 6 or b[3] > half_h - 6:
                        continue
                    if hit(b):
                        continue
                    # the leader line must not cross another label or note
                    seg = [(c[0] + dx * f, c[1] + dy * f) for f in np.linspace(gr / dist, 1, 12)]
                    if any(o[0] < x < o[2] and o[1] < y < o[3] for x, y in seg for o in obst):
                        continue
                    inside = ((P_[:, 0] > b[0]) & (P_[:, 0] < b[2]) & (P_[:, 1] > b[1]) & (P_[:, 1] < b[3])).sum()
                    dev = abs((a - away + math.pi) % (2 * math.pi) - math.pi)
                    score = 4 * inside + dist + 25 * dev
                    if best is None or score < best[0]:
                        best = (score, dx, dy, ha, b)
            if best is None:  # nowhere clear: straight outward
                self.log('note placement fallback: ' + it['text'].split(chr(10))[0])
                dx, dy = (gr + 12) * math.cos(away), (gr + 12) * math.sin(away)
                ha = "left" if dx >= 0 else "right"
            else:
                _, dx, dy, ha, b = best
                boxes.append(b)
            placed.append(dict(off=(dx, dy), ha=ha, ring_pts=gr))
        self.callout.update(placed[0])
        for n, p in zip(self.notes, placed[1:]):
            n.update(p)

    def place_labels(self, fs=11, fs_aff=8.5):
        """Fixed label offsets (in points) that don't overlap in the final frame. Earlier frames
        are more zoomed in, so nodes are further apart and these stay clear there too."""
        cx, cy, r = self.target_view(self.last + 2)  # the widest (final) view
        ppu = (self.H / self.DPI * 72) / (2 * r)          # points per data unit in the final view
        pts = lambda xy: ((xy[0] - cx) * ppu, (xy[1] - cy) * ppu)
        boxes, out = [], {}
        self.label_box_rel = {}
        inbox = lambda px, py, o: o[0] < px < o[2] and o[1] < py < o[3]
        # leader lines placed so far, as sample points outside their own label
        leads = []

        def lead_pts(x, y, dx, dy, b):
            return [(x + dx * f, y + dy * f) for f in np.linspace(0.08, 1, 14)
                    if not inbox(x + dx * f, y + dy * f, b)]

        # the dashed rings drawn round the sizeable separate groups in the final hold
        rings = []
        for g in sorted(nx.connected_components(self.G), key=len, reverse=True)[1:]:
            if len(g) >= self.cfg.note_min_authors:
                gp = np.array([pts(self.xy[self.idx[k]]) for k in g])
                c = gp.mean(0)
                gr = max(np.linalg.norm(gp - c, axis=1).max() * 1.35, 8) + 4
                rings.append((c[0] - gr, c[1] - gr, c[0] + gr, c[1] + gr))
        overlaps = lambda b: any(not (b[2] < o[0] or b[0] > o[2] or b[3] < o[1] or b[1] > o[3])
                                 for o in boxes + rings)

        shrink = lambda o, m=5: (o[0] + m, o[1] + m, o[2] - m, o[3] - m)  # the text itself, without the gap

        def crossings(b, seg):
            # this leader crossing another label's text, or another leader crossing this label's text
            return sum(inbox(px, py, shrink(o)) for px, py in seg for o in boxes) + \
                   sum(inbox(px, py, shrink(b)) for px, py in leads)

        for i, name, steps in self.labels:
            aff = max((txt for _, txt in steps), key=len, default="")  # room for the longest one
            x, y = pts(self.xy[i])
            w = max(0.58 * fs * len(name), 0.56 * fs_aff * len(aff)) + 8
            h = 1.6 * fs + (1.35 * fs_aff if aff else 0)
            away = math.atan2(y, x)
            angs = sorted((2 * math.pi * k / 16 for k in range(16)),
                          key=lambda a: abs((a - away + math.pi) % (2 * math.pi) - math.pi))
            # never overlap another label or group ring; otherwise trade distance against crossings
            # (one crossed sample point costs as much as 25 points of extra leader)
            best = None
            for rad in (8, 28, 50, 75, 105, 140, 180, 220):
                for a in angs:
                    dx, dy = rad * math.cos(a), rad * math.sin(a)
                    ha = "left" if dx >= 0 else "right"
                    x0 = x + dx if ha == "left" else x + dx - w
                    m = 5  # clear gap between labels, in points
                    b = (x0 - m, y + dy - h / 2 - m, x0 + w + m, y + dy + h / 2 + m)
                    if overlaps(b):
                        continue
                    seg = lead_pts(x, y, dx, dy, b) if rad > 8 else []
                    cost = 25 * crossings(b, seg) + rad
                    if best is None or cost < best[0]:
                        best = (cost, dx, dy, ha, rad, b, seg)
            _, dx, dy, ha, rad, b, seg = best
            boxes.append(b)
            leads.extend(seg)
            out[i] = (dx, dy, ha, rad > 8)
            self.label_box_rel[i] = (b[0] - x, b[1] - y, b[2] - x, b[3] - y)
        self.label_boxes = boxes
        return out

    def place_orgs(self, fs=9):
        """Fixed offsets for the new-organization pop-ups, or None where there's no room. Each is
        placed in the camera view at its time, clear of the name labels showing then, the other
        pop-ups on screen at the same time, and the frame edge."""
        half_w, half_h = 0.74 * self.W / self.DPI * 72 / 2, self.H / self.DPI * 72 / 2
        overlap = lambda b, o: not (b[2] < o[0] or b[0] > o[2] or b[3] < o[1] or b[1] > o[3])
        placed = []  # (time, node, box offsets relative to node) for pop-ups on the map
        out = []
        for t, org, i in self.orgs:
            cx, cy, r = self.target_view(t)
            ppu = (self.H / self.DPI * 72) / (2 * r)
            pt = lambda j: ((self.xy[j][0] - cx) * ppu, (self.xy[j][1] - cy) * ppu)
            x, y = pt(i)
            obst = []
            for j, name, steps in self.labels:  # name labels showing at t
                if self.born[j] <= t:
                    lx, ly = pt(j)
                    b = self.label_box_rel[j]
                    obst.append((lx + b[0], ly + b[1], lx + b[2], ly + b[3]))
            showing = [(t2, j, b) for t2, j, b in placed if t - t2 < self.cfg.org_life]
            if len(showing) >= self.cfg.org_max_on_map:  # map full: this one goes to the side list only
                out.append(("+ " + clip(org, 34), None))
                continue
            for t2, j, b in showing:          # pop-ups on screen at t
                if True:
                    lx, ly = pt(j)
                    obst.append((lx + b[0], ly + b[1], lx + b[2], ly + b[3]))
            text = "+ " + clip(org, 34)
            w, h = 0.55 * fs * len(text) + 10, 1.7 * fs
            away = math.atan2(y, x)
            angs = sorted((2 * math.pi * k / 16 for k in range(16)),
                          key=lambda a: abs((a - away + math.pi) % (2 * math.pi) - math.pi))
            best = None
            for rad in (14, 30, 50):
                for a in angs:
                    dx, dy = rad * math.cos(a), rad * math.sin(a)
                    ha = "left" if dx >= 0 else "right"
                    x0 = dx if ha == "left" else dx - w
                    rel = (x0 - 3, dy - h / 2 - 3, x0 + w + 3, dy + h / 2 + 3)
                    box = (x + rel[0], y + rel[1], x + rel[2], y + rel[3])
                    if box[0] < -half_w + 4 or box[2] > half_w - 4 or box[1] < -half_h + 4 or box[3] > half_h - 4:
                        continue
                    if not any(overlap(box, o) for o in obst):
                        best = (dx, dy, ha, rel)
                        break
                if best:
                    break
            if best:
                placed.append((t, i, best[3]))
            out.append((text, best[:3]) if best else (text, None))
        return out

    def counts_at(self, now):
        """[(value, label)] for the side panel, depending on self.counter."""
        rows = [(self.paper_t, "papers"), (self.born, "authors"), (self.org_t, "organizations")]
        if self.counter in ("links", "both"):
            rows.append((self.e_t, "co-author links"))
        if self.counter in ("pairs", "both"):
            rows.append((self.repeat_t, "pairs on 2+ papers"))
        return [(int((ts <= now).sum()), lab) for ts, lab in rows]

    def target_view(self, now, lookahead=0.0):
        vis = self.xy[self.born <= now + lookahead]
        if len(vis) < 3:
            c, r = np.zeros(2), 0.25
        else:
            c = np.median(vis, 0)
            d = np.linalg.norm(vis - c, axis=1)
            if now > self.last + 1:            # final hold: pull back to show every group
                c = np.zeros(2)
                r = np.linalg.norm(vis, axis=1).max() * 1.06
            elif len(vis) < 40:           # early years: keep every author in shot
                lo, hi = vis.min(0), vis.max(0)
                c, r = (lo + hi) / 2, max((hi - lo).max() / 2 * 1.3, 0.15)
            else:                          # frame the bulk; far-off small groups may sit outside
                r = max(np.percentile(d, 92) * 1.25, 0.15)
        return np.array([c[0], c[1], r])

    def draw(self, now, fig=None, smooth=None):
        t = self.t
        fig = fig or plt.figure(figsize=(self.W / self.DPI, self.H / self.DPI), dpi=self.DPI, facecolor=t["surface"])
        fig.clf()
        ax = fig.add_axes([0.0, 0.0, 0.74, 1.0], facecolor=t["surface"])
        ax.set_aspect("equal")
        ax.axis("off")

        # camera: follows the visible network, eased so it glides rather than jumps
        # look half a year ahead so the camera is already pulling back when someone new appears
        tgt = self.target_view(now, lookahead=0.5 if smooth is not None and now <= self.last + 1 else 0.0)
        # smooth = (zoom-in rate, zoom-out rate): pull back fast when someone appears out of shot
        if self.view is None or smooth is None:
            self.view = tgt
        else:
            k = smooth[1] if tgt[2] > self.view[2] else smooth[0]
            self.view = self.view + k * (tgt - self.view)
        cx, cy, r = self.view
        aspect = (0.74 * self.W) / self.H
        ax.set_xlim(cx - r * aspect, cx + r * aspect)
        ax.set_ylim(cy - r, cy + r)

        # links: fade in over ~half a year
        on = self.e_t <= now
        if on.any():
            age = np.clip((now - self.e_t[on]) / 0.5, 0, 1)
            seg = self.xy[self.e_ab[on]]
            alpha = (0.10 + 0.25 * np.clip(self.e_w[on], 0, 1)) * age
            col = matplotlib.colors.to_rgba_array([t["ink2"]] * len(seg))
            col[:, 3] = alpha
            # new links flash in the accent color
            fresh = (now - self.e_t[on]) < 0.4
            col[fresh] = matplotlib.colors.to_rgba(ACCENT, 0.8)
            ax.add_collection(LineCollection(seg, colors=col, linewidths=0.6))

        # nodes: pop in, grow with each paper
        vis = np.where(self.born <= now)[0]
        if len(vis):
            n = np.array([np.searchsorted(self.ptimes[i], now, side="right") for i in vis])
            pop = np.clip((now - self.born[vis]) / 0.3, 0, 1)
            size = (6 + 14 * np.sqrt(n)) * pop
            ax.scatter(self.xy[vis, 0], self.xy[vis, 1], s=size, c=[self.ncol[i] for i in vis],
                       linewidths=0.6, edgecolors=t["surface"], zorder=3)

        for i, name, steps in self.labels:
            if self.born[i] <= now:
                a = float(np.clip((now - self.born[i]) / 0.5, 0, 1))
                # affiliation as of now; a new one fades in over ~0.4 years
                cur = [st for st in steps if st[0] <= now] or steps[:1]
                aff = cur[-1][1] if cur else ""
                a_aff = a if len(cur) < 2 else a * float(np.clip((now - cur[-1][0]) / 0.4, 0, 1))
                dx, dy, ha, lead = self.label_off[i]
                # two lines: name, then the affiliation in smaller, quieter type, centered on (dx, dy)
                ny = dy + (6 if aff else 0)
                bb = dict(boxstyle="round,pad=0.2", fc=t["surface"], ec="none", alpha=0.75 * a)
                # the leader line leaves from whichever line is nearer the node, so it never crosses the other
                arrow = dict(arrowstyle="-", color=t["ink2"], lw=0.8, alpha=a, shrinkA=0, shrinkB=3) if lead else None
                from_aff = bool(aff) and dy > 0
                ax.annotate(name, self.xy[i], xytext=(dx, ny), textcoords="offset points", fontsize=11,
                            ha=ha, va="center", color=t["ink"], alpha=a, zorder=5, bbox=bb,
                            arrowprops=None if from_aff else arrow)
                if aff:
                    ax.annotate(aff, self.xy[i], xytext=(dx, dy - 8), textcoords="offset points",
                                fontsize=8.5, ha=ha, va="center", color=t["ink2"], alpha=a_aff, zorder=5,
                                bbox=dict(bb, alpha=0.75 * a_aff),
                                arrowprops=arrow if from_aff else None)  # the leader keeps its own alpha

        # new organizations: a short accent-edged label beside the author who brought it
        for (t0, org, i), (text, off) in zip(self.orgs, self.org_off):
            age = now - t0
            if off is None or age < 0 or age > self.cfg.org_life:
                continue
            a = float(min(np.clip(age / 0.15, 0, 1), np.clip((self.cfg.org_life - age) / 0.3, 0, 1)))
            dx, dy, ha = off
            ax.annotate(text, self.xy[i], xytext=(dx, dy), textcoords="offset points", fontsize=9,
                        ha=ha, va="center", color=t["ink"], alpha=a, zorder=6,
                        bbox=dict(boxstyle="round,pad=0.25", fc=t["surface"], ec=ACCENT, lw=0.8, alpha=0.85 * a),
                        arrowprops=dict(arrowstyle="-", color=ACCENT, lw=0.7, alpha=a, shrinkA=0, shrinkB=2))

        # final hold: the ocean callout, then quieter notes on the other sizeable separate groups
        if now > self.last + 1 and self.callout:
            ppu = (self.H / self.DPI * 72) / (2 * r)
            styles = [(self.callout, 1.2, ACCENT, 13, 1.5, 1.0)] + \
                     [(n, 2.2, t["ink2"], 10.5, 1.0, 0.6) for n in self.notes]
            for item, delay, ec, fs, ring_lw, box_lw in styles:
                a = float(np.clip((now - (self.last + 1) - delay) / 0.8, 0, 1))
                if a <= 0:
                    continue
                c = self.xy[item["idx"]].mean(0)
                ax.add_patch(plt.Circle(c, item["ring_pts"] / ppu, fill=False, ec=ec, lw=ring_lw,
                                        ls=(0, (3, 2)), alpha=a, zorder=6))
                ax.annotate(item["text"], c, xytext=item["off"], textcoords="offset points",
                            ha=item["ha"], va="center", fontsize=fs, linespacing=1.35,
                            color=t["ink"], alpha=a, zorder=7,
                            bbox=dict(boxstyle="round,pad=0.4", fc=t["surface"], ec=ec, lw=box_lw,
                                      alpha=0.9 * a),
                            arrowprops=dict(arrowstyle="-", color=ec, lw=box_lw + 0.3, alpha=a, shrinkA=0,
                                            shrinkB=item["ring_pts"]))

        # side panel
        rows = self.counts_at(now)
        step = {3: 0.06, 4: 0.055}.get(len(rows), 0.048)
        yr = min(int(now), self.last)
        fig.text(0.765, 0.90, self.cfg.title, fontsize=26, color=t["ink"], fontweight="bold", va="center")
        fig.text(0.765, 0.80, f"{yr}", fontsize=64, color=t["ink"], fontweight="bold", va="center")
        for j, (v, lab) in enumerate(rows):
            y = 0.68 - j * step
            fig.text(0.765, y, f"{v:,}", fontsize=22, color=t["ink"], va="center")
            fig.text(0.86, y, lab, fontsize=15, color=t["ink2"], va="center")
        fig.text(0.765, 0.445, "Color: author's main domain", fontsize=11.5, color=t["ink2"], va="center")
        for j, (name, *_cols) in enumerate(reversed(DOMAINS)):
            y = 0.415 - j * 0.028
            fig.patches.append(plt.Circle((0.771, y), 0.0055, color=self.colors[name],
                                          transform=fig.transFigure, figure=fig))
            fig.text(0.782, y, name, fontsize=11.5, color=t["ink"], va="center")
        # the newest organizations, newest on top
        fig.text(0.765, 0.21, "New organizations", fontsize=11.5, color=t["ink2"], va="center")
        n_on = int((self.org_t <= now).sum())
        for j, (t0, org, _) in enumerate(reversed(self.orgs[max(0, n_on - self.cfg.org_feed):n_on])):
            a = float(np.clip((now - t0) / 0.15, 0, 1)) if j == 0 else 1.0
            fig.text(0.765, 0.185 - j * 0.022, clip(org, 44), fontsize=10, color=t["ink"], alpha=a, va="center")
        fig.text(0.765, 0.012, "Lines join co-authors. Size: papers per author.\n"
                 "Affiliations: as of each year, from papers (OpenAlex).\n" + self.cfg.source_note,
                 fontsize=8.5, color=t["ink2"], va="bottom", linespacing=1.3)
        return fig

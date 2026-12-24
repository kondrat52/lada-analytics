"""Offline tracker for our players (on ice + bench zone). Foot-point constant-velocity + Hungarian."""
import os, numpy as np, pandas as pd, sys
from scipy.optimize import linear_sum_assignment
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rink import rink, jersey
FPS = 8

def load(path):
    """path: dets.csv (may be a symlink). The far-boards curve boards_poly.npy (from boards.py) and rink.json
    sit next to the real file. `ours` = wearing our jersey that game (rink.jersey)."""
    full = os.path.dirname(os.path.realpath(path))
    P = np.load(os.path.join(full, "boards_poly.npy"))
    d = pd.read_csv(path, header=None, names="frame t x1 y1 x2 y2 conf blue white purple red dark lblue bhue".split())
    d["i"] = d.groupby("frame").cumcount()
    d["fx"] = (d.x1 + d.x2) / 2; d["fy"] = d.y2; d["h"] = d.y2 - d.y1
    d["board"] = np.polyval(P, d.fx)
    d["onice"] = rink(full).onice(d.fx, d.fy - d.board)
    d["ours"] = jersey(full)["ours"](d)
    return d

def track(d, max_lost=24, gate=1.0):
    """d with a `tid` per detection. The live tracks are parallel lists, oldest first; each frame matches all of them
    against all its detections at once."""
    d = d.sort_values(["frame", "i"]).reset_index(drop=True)
    tid = np.full(len(d), -1); nxt = 0
    ids, x, y, h, vx, vy, lost = [], [], [], [], [], [], []
    frame, FX, FY, FH = d.frame.values, d.fx.values, d.fy.values, d.h.values
    edges = np.r_[0, np.flatnonzero(np.diff(frame)) + 1, len(d)] if len(d) else [0]
    for lo, hi in zip(edges[:-1], edges[1:]):
        gx, gy, gh = FX[lo:hi], FY[lo:hi], FH[lo:hi]
        used = set()
        if ids:
            H, L = np.array(h, float), np.array(lost)
            dt = L + 1
            px, py = np.array(x, float) + np.array(vx) * dt, np.array(y, float) + np.array(vy) * dt
            hh = 0.5 * (H[:, None] + gh)
            dist = np.hypot(gx - px[:, None], (gy - py[:, None]) * 1.5) / hh
            lim = gate * (1 + 0.25 * np.minimum(L, 8))
            hr = np.abs(np.log(gh / H[:, None]))
            C = np.where((dist < lim[:, None]) & (hr < 0.5), dist + 2 * hr, 1e6)
            hit = set()
            for a, b in zip(*(q.tolist() for q in linear_sum_assignment(C))):
                if C[a, b] >= 1e6: continue
                n = lost[a] + 1; bx, by, bh = float(gx[b]), float(gy[b]), float(gh[b])
                vx[a] = 0.6 * ((bx - x[a]) / n) + 0.4 * vx[a]; vy[a] = 0.6 * ((by - y[a]) / n) + 0.4 * vy[a]
                x[a], y[a], h[a], lost[a] = bx, by, 0.7 * h[a] + 0.3 * bh, 0
                tid[lo + b] = ids[a]; used.add(b); hit.add(a)
            for a in range(len(ids)):
                if a not in hit: lost[a] += 1
        for b in range(hi - lo):
            if b in used: continue
            ids.append(nxt); x.append(float(gx[b])); y.append(float(gy[b])); h.append(float(gh[b]))
            vx.append(0.0); vy.append(0.0); lost.append(0)
            tid[lo + b] = nxt; nxt += 1
        if max(lost) > max_lost:
            keep = [k for k, n in enumerate(lost) if n <= max_lost]
            ids, x, y, h, vx, vy, lost = ([q[k] for k in keep] for q in (ids, x, y, h, vx, vy, lost))
    d["tid"] = tid
    return d

if __name__ == "__main__":
    d = load(sys.argv[1])
    R = rink(os.path.dirname(os.path.realpath(sys.argv[1])))
    lb = d[d.ours & (d.conf >= 0.3) & (d.onice | R.bench_zone(d.fx, d.fy - d.board))]
    t = track(lb)
    L = t.groupby("tid").agg(n=("frame", "size"), f0=("frame", "min"), f1=("frame", "max"))
    L["dur"] = (L.f1 - L.f0 + 1) / FPS
    print("tracks:", len(L)); print(L.dur.describe().round(1).to_dict())
    print("tracks >5s:", (L.dur > 5).sum(), " >20s:", (L.dur > 20).sum())
    print(L.sort_values("dur", ascending=False).head(15).to_string())
    t.to_csv(sys.argv[2], index=False)

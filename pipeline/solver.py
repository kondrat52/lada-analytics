"""Joint shift inference: per-player on/off HMM coupled by '5 skaters on ice' (Lagrangian relaxation).

Evidence (1-second bins):
  - labeled segments of player p  -> p is on ice during the segment
  - segment ending behind the bench boards  -> p off shortly after
  - segment starting at the bench           -> p off shortly before
Transitions are cheap near bench activity (any light-blue track starting/ending at the bench), expensive elsewhere.
"""
import numpy as np, pandas as pd

BIG = 1e3


def viterbi_all(on_cost, off_cost, trans):
    """Two-state Viterbi for all players at once. on_cost/off_cost: (P,T), trans: (T,), never negative.

    solve() calls it 300 times a period, so the loop does the additions and comparisons and nothing else: rows of
    (T,P) arrays, results written in place. The way back needs no loop: with trans >= 0 the two states can't both
    have come from the other one at a bin, so a bin where one did fixes the state before it (on where "off" came
    from "on", off where "on" came from "off"), and any other bin passes the later state back unchanged."""
    P, T = on_cost.shape
    on, off, tr = list(on_cost.T.copy()), list(off_cost.T.copy()), trans.tolist()
    B0, B1 = np.zeros((T, P), bool), np.zeros((T, P), bool)   # came from the other state: into off, into on
    r0, r1 = list(B0), list(B1)
    d0, d1 = off[0].copy(), on[0].copy()
    sw0, sw1 = np.empty(P), np.empty(P)
    add, less, least = np.add, np.less, np.minimum
    for b in range(1, T):
        t = tr[b]
        add(d1, t, sw0); add(d0, t, sw1)
        less(sw0, d0, r0[b]); less(sw1, d1, r1[b])
        least(d0, sw0, d0); add(d0, off[b], d0)
        least(d1, sw1, d1); add(d1, on[b], d1)
    # the state at bin b is set by the first bin after b that fixes one, else by the cheaper end state
    fixed = np.zeros((T, P), np.int8); fixed[:-1] = B0[1:]; fixed[-1] = d1 < d0
    known = np.ones((T, P), bool); known[:-1] = B0[1:] | B1[1:]
    nxt = np.where(known, np.arange(T)[:, None], T)
    nxt = np.minimum.accumulate(nxt[::-1], axis=0)[::-1]
    return np.take_along_axis(fixed, nxt, axis=0).T


def solve(S, players, T, bench_events, target=None, iters=300, active=None, boxed=(), kept=(),
          w_direct=3.0, w_prop=1.2, w_bench=1.5, tr_base=10.0, tr_bench=1.5):
    """S: segments with t0,t1,plabel,num,nreads,bench0,bench1,d0,d1 (bench depth at start/end, rink.py).
    T: number of 1s bins.
    bench_events: array of times (s) of light-blue track starts/ends at the bench.
    target: (T,) desired skaters on ice (default 5). active: (T,) bool, bins where the game is live.
    boxed: [(player, t0, t1)], players held off the ice then: in the penalty box (the box isn't our bench, so without
    this a shift runs on through the penalty), seen off by hand (`off` spans), or outside the `on` spans of a player
    known only from those (run2.py). It changes no target: a kill's one skater fewer is the caller's target.
    kept: [(player, t0, t1)], players seen on the ice then whose tracks were lost (`on` spans)."""
    P = len(players); idx = {p: k for k, p in enumerate(players)}
    on_c = np.zeros((P, T)); off_c = np.zeros((P, T))
    for _, s in S[S.plabel.isin(players)].iterrows():
        k = idx[s.plabel]
        a, b = int(np.floor(s.t0)), int(np.ceil(s.t1))
        w = w_direct * min(1.0, 0.4 + 0.2 * s.nreads) if s.num == s.plabel else w_prop
        off_c[k, a:b + 1] += w
        if s.bench1 and s.d1 > -10:
            on_c[k, b + 3:b + 20] += w_bench
        if s.bench0 and s.d0 > -10:
            on_c[k, max(a - 20, 0):max(a - 2, 0)] += w_bench
    trans = np.full(T, tr_base)
    for e in bench_events:
        trans[max(int(e) - 4, 0):int(e) + 5] = tr_bench
    for p, a, b in boxed:
        if p in idx:
            on_c[idx[p], a:b] += BIG
    for p, a, b in kept:
        if p in idx:
            off_c[idx[p], a:b] += BIG
    if target is None:
        target = np.full(T, 5.0)
    if active is not None:
        on_c[:, ~active] += BIG  # nobody on ice during breaks
        trans[~active] = 0.0
        target = np.where(active, target, 0)
    # the bins before the period (video seconds, so most of a 3rd period's) hold nobody and cost nothing: leave them
    # out of the iterations, but for one that starts every player off the ice
    skip = 0
    if active is not None and active.any():
        busy = np.flatnonzero(active | off_c.any(0) | (on_c != BIG).any(0))
        skip = max(int(busy[0]) - 1, 0)
        on_c, off_c, trans, target = on_c[:, skip:], off_c[:, skip:], trans[skip:], target[skip:]
        T -= skip
    lam = np.zeros(T); best = None
    for it in range(iters):
        st = viterbi_all(on_c + lam, off_c, trans)
        cnt = st.sum(0)
        err = cnt - target
        viol = np.abs(err).sum()
        if best is None or viol < best[0]:
            best = (viol, st.copy())
        if viol == 0:
            break
        step = 1.0 / (1 + it / 30)
        lam += step * np.sign(err) * 0.5
    return np.hstack([np.zeros((P, skip), np.int8), best[1]]), best[0]


def to_shifts(st, players, active=None):
    rows = []
    for k, p in enumerate(players):
        s = np.r_[0, st[k], 0]
        d = np.diff(s)
        for a, b in zip(np.where(d == 1)[0], np.where(d == -1)[0]):
            rows.append(dict(player=p, t0=a, t1=b, dur=b - a))
    return pd.DataFrame(rows).sort_values(["player", "t0"]).reset_index(drop=True)

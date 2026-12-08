# Knapsack Blitz: Hybrid Exact Solver
#
# Exact 0/1 knapsack solver, Python 3.13 standard library only.
# Reads one batch from /input/<id>.in, writes one answer per case to
# /output/<id>.out (file I/O, not stdin/stdout, per the competition rules).
#
# Per case the solver picks the cheapest exact method for that case's regime:
#   * every usable item fits            -> sum of values (O(n))
#   * n*W small                         -> SWAR packed DP over capacities
#   * n*totalValue small                -> SWAR packed DP over values
#   * n <= 32 and capacities/values huge -> meet-in-the-middle
#   * anything else (off-guarantee)     -> sparse Pareto-frontier DP
# SWAR = SIMD Within A Register: the whole DP row lives in one Python int,
# one lane per capacity/value, and each item costs ~15 big-int ops instead
# of a Python loop over the whole row.  Lane-wise max/min use a guard bit
# per lane: in (x | H) - y the guard bit of a lane is set exactly when
# x >= y in that lane, and the subtraction can never borrow across a lane
# because every lane's result stays inside [1, 2**(B+1) - 1].
#
# Dispatch constants were calibrated by local benchmark (see STRATEGY.md):
# SWAR costs ~30 ns per (item x 64-bit limb); MITM costs ~25x that per
# generated subset element, so MITM only wins when both SWAR rows are huge.

import os
import sys
from bisect import bisect_right
from operator import itemgetter

_W0 = itemgetter(0)
_V0 = itemgetter(1)

# --------------------------------------------------------------------------
# SWAR DP over capacities: dp[w] = max value with total weight <= w.
# "At most" semantics: dp is monotone in w, so the answer is the top lane.
# --------------------------------------------------------------------------
def _dp_weight(items, W, tot_v, use_cache=False):
    B = tot_v.bit_length()          # bits per value lane
    L = B + 1                       # lane width incl. guard bit
    lanes = W + 1
    FULL = (1 << (lanes * L)) - 1
    REP = FULL // ((1 << L) - 1)    # 1 in the low bit of every lane
    H = REP << B                    # guard bit of every lane
    ONES = (1 << L) - 1
    # Mask of lanes >= w (reused only when few distinct weights repeat a lot).
    cache = {} if use_cache else None
    dp = 0
    for w, v in items:
        sh = w * L
        if cache is None:
            mge = (FULL << sh) & FULL
        else:
            mge = cache.get(sh)
            if mge is None:
                mge = (FULL << sh) & FULL
                cache[sh] = mge
        cand = ((dp << sh) + v * REP) & mge
        g = ((dp | H) - cand) & H
        m = (g >> B) * ONES         # full-lane mask where dp >= cand
        dp = (dp & m) | (cand & (FULL ^ m))
    return (dp >> (W * L)) & ((1 << B) - 1)


# --------------------------------------------------------------------------
# SWAR DP over values: dp[v] = min weight to reach total value >= v.
# "At least" semantics: taking an item alone reaches every v <= its value,
# which is exactly what the zero-filled low lanes of the shift give.
# --------------------------------------------------------------------------
def _dp_value(items, W, tot_v, max_w):
    B = (W + max_w + 1).bit_length()  # bits per weight lane
    L = B + 1
    lanes = tot_v + 1
    FULL = (1 << (lanes * L)) - 1
    REP = FULL // ((1 << L) - 1)
    H = REP << B
    ONES = (1 << L) - 1
    INF = W + 1
    dp = INF * REP - INF             # lane 0 = 0, every other lane INF
    for w, v in items:
        sh = v * L
        cand = ((dp << sh) + w * REP) & FULL
        g = ((cand | H) - dp) & H
        m = (g >> B) * ONES         # full-lane mask where cand >= dp
        dp = (dp & m) | (cand & (FULL ^ m))
    # Largest value whose min weight is <= W: guard bits mark those lanes.
    t = (((W * REP) | H) - dp) & H
    return (t.bit_length() - 1 - B) // L


# --------------------------------------------------------------------------
# Meet-in-the-middle for small n with huge capacities/values.
# Subsets are packed into one int per subset (weight in the high bits,
# value in the low 36 bits; a subset value is < 2**35 here), so sorting is
# a fast C sort of ints.  Subsets heavier than W are pruned while they are
# generated: weights are positive, so no completion of one can ever fit.
# --------------------------------------------------------------------------
def _mitm(items, W):
    VMASK = (1 << 36) - 1

    def pareto(part):
        keys = [0]
        for w, v in part:
            d = (w << 36) | v
            lim = W - w
            keys += [k + d for k in keys if (k >> 36) <= lim]
        keys.sort()
        out_w = []
        out_v = []
        best = -1
        for k in keys:
            v = k & VMASK
            if v > best:
                best = v
                out_w.append(k >> 36)
                out_v.append(v)
        return out_w, out_v

    aw, av = pareto(items[:len(items) // 2])
    bw, bv = pareto(items[len(items) // 2:])
    ans = 0
    for w, v in zip(aw, av):
        j = bisect_right(bw, W - w) - 1
        if j >= 0:
            s = v + bv[j]
            if s > ans:
                ans = s
    return ans


# --------------------------------------------------------------------------
# Sparse Pareto-frontier DP: last-resort exact method for cases that meet
# none of the four stated bounds (should not occur in the hidden tests).
# Keeps only (weight, value) pairs no other pair beats, merged per item.
# --------------------------------------------------------------------------
def _pareto(items, W):
    front = [(0, 0)]
    for w, v in items:
        cand = [(cw + w, cv + v) for cw, cv in front if cw + w <= W]
        merged = sorted(front + cand)
        new = []
        best = -1
        last_w = -1
        for cw, cv in merged:
            if cv > best:
                if cw == last_w:
                    new[-1] = (cw, cv)
                else:
                    new.append((cw, cv))
                last_w = cw
                best = cv
        front = new
    return front[-1][1] if front else 0


# --------------------------------------------------------------------------
# Per-case dispatch.  Costs are in units of ~30 ns (one SWAR item x limb).
# --------------------------------------------------------------------------
def _solve_case(items, W, tot_v, tot_w):
    n = len(items)
    if n == 0:
        return 0
    if tot_w <= W:
        return tot_v
    Bw = tot_v.bit_length()
    limbs_w = ((W + 1) * (Bw + 1) + 63) // 64
    cost_w = n * (limbs_w + 15)
    # Lower bound on the value-DP cost: its lane width is at least
    # bit_length(W + 1) + 1, whatever the largest weight is.  When the
    # weight DP already beats that bound, the max-weight scan is skipped.
    Bv_lb = (W + 1).bit_length()
    limbs_v_lb = ((tot_v + 1) * (Bv_lb + 1) + 63) // 64
    cost_v_lb = n * (limbs_v_lb + 15)
    cost_m = ((1 << (n // 2)) + (1 << (n - n // 2))) * 25 if n <= 32 else None
    if cost_w <= cost_v_lb:
        if cost_m is not None and cost_m < cost_w:
            return _mitm(items, W)
        if limbs_w > 4000000:
            return _pareto(items, W)
        use_cache = False
        if n > 1000:
            max_w = min_w = items[0][0]
            for w, _ in items[1:]:
                if w > max_w:
                    max_w = w
                elif w < min_w:
                    min_w = w
            use_cache = (max_w - min_w) <= 1000
        return _dp_weight(items, W, tot_v, use_cache)
    max_w = 0
    for w, _ in items:
        if w > max_w:
            max_w = w
    Bv = (W + max_w + 1).bit_length()
    limbs_v = ((tot_v + 1) * (Bv + 1) + 63) // 64
    cost_v = n * (limbs_v + 15)
    best = cost_w
    method = 0  # 0 = DP by weight, 1 = DP by value, 2 = MITM, 3 = Pareto
    if cost_v < best:
        best = cost_v
        method = 1
    if cost_m is not None and cost_m < best:
        method = 2
    # A SWAR row over ~4M limbs (~32 MB int) is never worth building;
    # such a case meets none of the stated bounds, so fall back to Pareto.
    if method in (0, 1) and (limbs_w if method == 0 else limbs_v) > 4000000:
        method = 3
    if method == 0:
        return _dp_weight(items, W, tot_v, False)
    if method == 1:
        return _dp_value(items, W, tot_v, max_w)
    if method == 2:
        return _mitm(items, W)
    return _pareto(items, W)


def main():
    # The harness mounts the case at /input and /output, and also names
    # them in the environment (MAKEFUN_INPUT_DIR / MAKEFUN_OUTPUT_DIR):
    # in the grader both are /input and /output, while the process driver
    # used by grade-local passes host temp directories instead, so read
    # the variables first and fall back to the mount paths.
    in_dir = os.environ.get('MAKEFUN_INPUT_DIR') or '/input'
    out_dir = os.environ.get('MAKEFUN_OUTPUT_DIR') or '/output'
    inpath = None
    try:
        names = os.listdir(in_dir)
        if names:
            inpath = in_dir + '/' + names[0]
    except OSError:
        inpath = None

    if inpath is None:
        data = sys.stdin.buffer.read()
        outpath = None
    else:
        with open(inpath, 'rb') as f:
            data = f.read()
        base = os.path.basename(inpath)
        outname = (base[:-3] + '.out') if base.endswith('.in') else (base + '.out')
        outpath = out_dir + '/' + outname
        os.makedirs(out_dir, exist_ok=True)

    nums = list(map(int, data.split()))
    if not nums:
        answers = []
    else:
        t = nums[0]
        i = 1
        answers = []
        ap = answers.append
        for _ in range(t):
            N = nums[i]
            W = nums[i + 1]
            i += 2
            # Slice weights/values apart (C speed), filter usable in one
            # list comprehension, sum with C-speed map/itemgetter.
            ws = nums[i:i + 2 * N:2]
            vs = nums[i + 1:i + 2 * N:2]
            i += 2 * N
            items = [(w, v) for w, v in zip(ws, vs) if v and w <= W]
            tot_w = sum(map(_W0, items))
            tot_v = sum(map(_V0, items))
            ap(_solve_case(items, W, tot_v, tot_w))

    out = '\n'.join(map(str, answers))
    if answers:
        out += '\n'
    if outpath is None:
        sys.stdout.write(out)
    else:
        with open(outpath, 'w') as f:
            f.write(out)


if __name__ == '__main__':
    main()

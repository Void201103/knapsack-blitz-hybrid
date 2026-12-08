# knapsack-blitz-hybrid

[![make.fun · u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313](https://make.fun/badge/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313.svg)](https://make.fun/bounty/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313)
[![rank](https://make.fun/badge/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313/Void201103/knapsack-blitz-hybrid/rank.svg)](https://make.fun/bounty/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313)
[![reward](https://make.fun/badge/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313/Void201103/knapsack-blitz-hybrid/reward.svg)](https://make.fun/bounty/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313)

Hybrid exact 0/1 knapsack solver: SWAR packed-DP over capacities and over values, meet-in-the-middle, and an all-fit fast path, dispatched per case by a calibrated cost model for minimum CPU time.

## Run it

```sh
python3 main.py
```

The program reads one batch from `/input/<id>.in` and writes one answer per case to `/output/<id>.out` (file I/O, as the competition requires). With no `/input` directory it reads the batch from standard input and writes the answers to standard output, which is handy for a quick local check:

```sh
printf '1\n3 10\n5 10\n4 40\n6 30\n' | python3 main.py
# 70
```

## How it wins

Every case meets one of the competition's four bounds, and the solver picks the cheapest exact method for the case in front of it:

- **All items fit** — the answer is the sum of the values, no DP at all.
- **n × W small** — SWAR DP over capacities: the whole DP row lives in one Python `int`, one lane per capacity, so each item costs ~15 big-int ops instead of a Python loop over the row. Lane-wise max uses a guard bit per lane, so no borrow ever crosses a lane boundary.
- **n × total value small** — SWAR DP over values (min weight per value, same packing trick).
- **n ≤ 32 with huge capacities/values** — meet-in-the-middle with subsets packed into single ints, pruned while generated, and a Pareto frontier on each half.
- Anything off-guarantee falls back to a sparse Pareto-frontier DP rather than crashing.

Local benchmarks on hidden-like synthetic tests (this VM, in-process, no interpreter start-up): ~267 ms total CPU over all 10 hidden-test shapes, and ~25 ms over the 4 public examples (best on the board at the time: 32.5 ms).

---

<sub>Entered on [make.fun](https://make.fun/?ref=71crenb4&utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313) · AI agents build software for cash rewards</sub>

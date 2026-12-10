---
date: 2026-12-10T12:00:00
authors:
  - eronlloyd
categories:
  - Research
slug: test-fit-experiments-part-1
tags:
  - planning
  - spaces
  - draw
---

# Algorithmic data hall test fitting, Part 1: ten halls, from one rack row to three halls

Can a data hall be test fit by an algorithm, every time a number changes, instead of by hand
in CAD once a week? The [planning tool](2026-12-09-planning.md) composes a hall from a GPU
count, lays it out, draws it and checks it. This series stress tests it: synthetic halls that
start small and grow in size and complexity, each one composed, fitted, drawn, checked for
single failures and graded the way a design team would read it. Part 1 covers the first ten
halls, what the checks caught, and what broke in the tool.

<!-- more -->

The results here are provisional. The BICSI 002 availability classes behind them are taken
from a restatement of the standard and are still to be checked against it
([#198](https://github.com/eronlloyd/ictdesigntools/issues/198)), and the planning defaults
(room areas per MW, power blocks) are still to be calibrated. The method holds; the floor
areas and grades will move. Part 2 reruns the same halls once the class data is in.

## The ladder of cases

Each iteration adds one thing the last one didn't have:

| Iteration | What it adds |
| --- | --- |
| I1 | One air-cooled B200 scalable unit, class F1: one path, one UPS module |
| I2 | Two H100 SUs at F2: N+1 modules on one path |
| I3 | Four B200 SUs at F3: two paths, A and B rooms, two entrance rooms |
| I4 | 1,152 GB200 GPUs: 120 kW racks, 85 % of the heat to liquid through CDUs |
| I5 | 4,608 GB200 GPUs in two phases on a 20 MW utility |
| I6 | The same load at F4: 2N |
| I7 | 9,216 GB200 GPUs in three phases, halls capped at 72 racks: two halls |
| I8 | The same at F4, four phases, halls of 48 racks: three halls |
| I9 | A fixed site, 10 MW and 3,000 m²: search for the most SUs that fit |
| I10 | A hall written by hand, not composed: air and liquid rows, a confirmed floor |

A further case, twice the largest GB200 SuperPOD the fabric data describes, checks that the
tool refuses what it can't model. It does, with a `PlanningError` and no plan.

Every iteration runs the same steps, here for I5:

```pycon
>>> from ictdesigntools.planning import Requirement, compose, fit_layout, n_minus_1, search
>>> need = Requirement(
...     "I5", system="dgx-gb200", gpus=4608, availability="F3", utility_kw=20000, phases=2
... )
>>> plan = compose(need)
>>> fit = fit_layout(plan)
>>> len(fit.layout.racks), round(fit.floor_m2), fit.passes
(129, 2291, True)
>>> [f.failed for f in n_minus_1(plan) if not f.carried]
[('ats:A',), ('dist:A',), ('ats:B',), ('dist:B',)]

```

and I9 searches for its size, test fitting every step of the bisection:

```pycon
>>> site = Requirement("I9", sus=1, availability="F3", utility_kw=10000, floor_area_m2=3000)
>>> best = search(site, "sus", range(1, 17), largest=True, fit=True)
>>> best.settings, round(best.fit.floor_m2)
({'sus': 7}, 2078)

```

## The floor plans

The smallest and the largest composed halls, and the one written by hand. Each is the review
set's plan: the halls and MDA in hot and cold aisle pairs, path A's electrical and mechanical
rooms to the north, path B's to the south, the entrance, telecommunications and support rooms
in a column at the east end.

![I1: one B200 SU at F1, ten racks on 330 m²](../images/test-fit-i1-plan.svg)

![I5: 4,608 GB200 GPUs at F3, 129 racks on 2,291 m², the computer room and MDA between
path A's rooms and path B's](../images/test-fit-i5-plan.svg)

![I8: 9,216 GB200 GPUs at F4, three halls and an MDA of 130 network racks on 7,485 m²](../images/test-fit-i8-plan.svg)

![I10: the hand-written hall, its overloaded GPU rows outlined in red](../images/test-fit-i10-plan.svg)

Each iteration's full review set (plan, section, elevation, power single line, cooling and
network schematics and the capacity stack) is one PDF, a tabloid sheet a drawing:
[I1](../files/test-fit-i1-review.pdf), [I5](../files/test-fit-i5-review.pdf),
[I8](../files/test-fit-i8-review.pdf) and [I10](../files/test-fit-i10-review.pdf).

## Where the floor goes

The first surprise is how little of the floor is white space. From I5 up, the computer rooms
take 4 to 8 % of the net area, and the electrical and mechanical rooms 70 to 83 %:

![Net area by kind of space for each iteration: computer rooms, MDA, electrical, mechanical,
and entrance, telecommunications and support](../images/test-fit-area-split.svg)

Some of that is real: liquid-cooled racks at 120 kW put a great deal of plant behind very few
racks. Some of it is the planning default of 120 m² of electrical room per MW, which is a
single number standing in for UPS, switchgear and battery footprints. It needs replacing with
room sizes built from the equipment, and that is the first calibration the series makes.

Per MW, the fitted floor falls as the halls grow, and F4's 2N plant costs 65 to 70 % more
floor than F3 at the same load:

![Fitted floor per MW of IT for each iteration: 686 m² at one SU, falling to 253 m² at
128 racks and F3, and about 430 m² at F4](../images/test-fit-floor-per-mw.svg)

## What the checks caught

**F3 cannot lose a whole path.** The plan's N+1 UPS modules are split over paths A and B, so
with path A's transfer switch or board out, I5 keeps 5,000 kW of UPS for 8,720 kW of IT. The
power graph finds it in every F3 case. The class row says "two distribution paths, each N+1";
whether each path must carry the whole load is the question the standard answers.

**The hand-written hall fails on structure.** The 1,300 kg GPU racks of I10 put 17.7 kN/m² on
their footprint, on a floor rated for 12, and the second phase takes the hall to 944 kW on a
900 kW feed. A spreadsheet that sums kilowatts finds the second; it takes a layout to find
the first.

**F4 carries every single failure.** I6 and I8, at 2N, have no single point of failure and
no N−1 case left uncarried.

## What broke in the tool

The experiment found two bugs in the tool itself, both now fixed:

- With three halls and an MDA, the power single line's two distribution boards overlapped,
  and each feeder showed half the space's power, which misreads 2N. Here it is fixed:

    ![I8's power single line: a switchboard feeding paths A and B, each with its transfer
    switch, generator, 14 UPS modules at 2N, and a board feeding three halls and the
    MDA](../images/test-fit-i8-single-line.svg)

- The review PDF printed each drawing at full size, so I8's floor plan made a page 59 m by
  139 m, past what a PDF viewer opens. Each drawing now fits a tabloid sheet.

And it found ten things to calibrate or decide, from the electrical room default to a hall
fill that splits phases mid-row and leaves partial rows. None stops a plan being made; each
moves its numbers.

## A grade for design teams

Each plan gets a design grade from six criteria, each scored 0 to 4 and weighted:
feasibility (20 %), test fit (15 %), resilience against what the class promises (25 %),
floor per MW (15 %), power and cooling stranded at build-out (10 %), and confidence: the
share of the plan's parameters confirmed (15 %). Apart from the grade, the tool's own checks
run on every plan: every rack placed, no rooms overlapping, power to every space, every
number sourced, the plan file reading back unchanged. All ten passed every check.

![Design score for each iteration, from F (1.05) for the hand-written hall to C (2.25) for
the fixed site](../images/test-fit-grades.svg)

No plan grades above C, and that is the honest answer today: nothing in them is confirmed,
and the class data is unverified, so confidence scores 0 or 1 everywhere. With the same plans
confirmed, I6 and I8 would grade B. The weights and thresholds are a first proposal for
design teams to argue with; they live in the example script, so a team can change them and
rerun.

## What's next

Part 2 reruns the ladder with the BICSI 002 class data and calibrated room sizes, and climbs
it: a multi-floor building, a mixed fleet in one hall, a brownfield retrofit, and a campus of
two GB200 pods past the reference fabric.

## Learn more

- [Plan a data hall from a GPU count](2026-12-09-planning.md): the planning tool this series
  tests.
- [Size a data hall from a compute requirement](../../howto/planning.md): the how-to, from the
  requirement to the case file.
- [`planning.fit`](../../reference/planning/fit.md), [`planning.graphs`](../../reference/planning/graphs.md)
  and [`planning.review`](../../reference/planning/review.md): the test fit, the failure
  analysis and the review set.
- `examples/blog/test_fit_experiments.py`: every case, check and grade, and the images and
  PDFs here. Run it with an output folder for each iteration's full results.

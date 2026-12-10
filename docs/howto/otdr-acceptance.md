# Accept a fiber link from its OTDR traces

An OTDR trace shows every connection, splice and bend along a fiber, where it is and what it
loses. This guide checks installed traces against the channel you designed: each designed
event found where it belongs and within its limit, nothing the design doesn't have, and a
fiber that ends where it should. It uses [`optical.otdr`](../reference/optical/otdr.md) to
read and compare traces, and the same check runs from the command line as `ictutils otdr`
([command-line guide](command-line.md)).

Real traces come from your instrument as `.sor` files, which `otdr.read()` opens. Here,
`otdr.synthetic()` makes license-clean traces of the design with faults planted in them, so
every block runs as written. Each code block is run as a test, so the output shown here is
what you'll see.

## Describe the link

The design is a channel, as in the [`ictutils` guide](command-line.md): a 3 m launch cord,
the building 1 patch panel, 1.2 km of OS2 and the building 2 panel, with a 3 m tail cord
behind it so the OTDR can see the far connection:

```pycon
>>> from ictdesigntools.cabling.catalog import channel
>>> from ictdesigntools.optical import otdr
>>> link = channel(
...     [
...         "2LCU-2LCU-OS2-3M-B",
...         "lc-adapter",
...         "2LCU-2LCU-OS2-1.2KM-B",
...         "lc-adapter",
...         "2LCU-2LCU-OS2-3M-B",
...     ],
...     "Building 1 to building 2",
... )
>>> round(link.length_m, 2)
1206.04
```

## Compare a trace with the design

`compare()` pairs each designed event with the nearest measured one, within the pulse's
length in the fiber (5 m at least). A clean shot passes:

```pycon
>>> shot = otdr.synthetic(link, 1310, 10, seed=1)
>>> result = otdr.compare(shot, link)
>>> result.passes
True
>>> print("\n".join(result.lines()))
OTDR acceptance at 1310 nm: PASS (fiber 1,206.0 m, design 1,206.0 m)
  connection at 3 m (LC adapter): 0.38 dB, limit 0.75 dB
  connection at 1203 m (LC adapter): 0.38 dB, limit 0.75 dB
```

The limits come from `testing.otdr_events()`: the ANSI/TIA-568.3 maxima unless you pass a
connector `grade`, and a reflectance limit when you pass a return loss `rl_grade`. A dirty
connector at the far panel fails on both:

```pycon
>>> dirty = otdr.synthetic(
...     link, 1310, 10, seed=4, omit=[1], extra=[otdr.SyntheticEvent(1203.0, 1.2, -35.0)]
... )
>>> for p in otdr.compare(dirty, link, rl_grade="2").problems:
...     print(p.kind, p.position_m, "|", p.message)
loss 1203.0 | connection at 1203 m (LC adapter): loses 1.20 dB, over its 0.75 dB limit
reflectance 1203.0 | connection at 1203 m (LC adapter): reflects -35.0 dB, over its -45 dB limit
```

Each problem has a `kind`, a `message`, a `position_m`, the event it `refs` and a
`severity`. A warning, such as a designed splice too good to show, doesn't fail the link.

## Tell a bend from a splice

An event the design doesn't have is either an unplanned splice or a bend. A bend loses more
at the longer wavelength, so one trace can't say which:

```pycon
>>> bent = otdr.synthetic(link, 1550, 10, seed=2, extra=[otdr.SyntheticEvent(600.0, 0.8)])
>>> [p.kind for p in otdr.compare(bent, link).problems]
['extra-event']
```

Give it the 1310 nm shot as `other` and it can:

```pycon
>>> short = otdr.synthetic(link, 1310, 10, seed=3, extra=[otdr.SyntheticEvent(600.0, 0.15)])
>>> [p.message for p in otdr.compare(bent, link, other=short).problems]
['a bend at 600.0 m: 0.80 dB at the longer wavelength against 0.15 dB']
```

## Use both directions

A splice between two fibers that backscatter differently reads high from one end and low,
even as a gain, from the other. Shoot from the B end too and pass it as `b_to_a`: its events
are mirrored to the A end, and each event's loss is the mean of the two directions, as
`testing.bidirectional_loss_db()` gives it. `Comparison.matches` keeps both readings:

```pycon
>>> from_b = otdr.synthetic(link, 1310, 10, seed=5)
>>> result = otdr.compare(shot, link, b_to_a=from_b)
>>> [(m.expected.position_m, m.loss_db) for m in result.matches]
[(3.0, 0.375), (1203.0, 0.375)]
```

## Find the events yourself

The events in a `.sor` file are the instrument's reading of its own samples, made with its
own thresholds. `analyze()` reads the samples again, the same way for every instrument: it
finds each step and reflection, fits each event's loss by least squares over the whole
sections either side of it, and takes each section's slope as its attenuation:

```pycon
>>> found = otdr.analyze(bent)
>>> [(round(e.position_m, 1), e.kind, e.loss_db) for e in found.events]
[(599.8, 'non-reflective', 0.8), (1203.0, 'reflective', None), (1206.0, 'reflective', 25.357)]
>>> [round(s.db_per_km, 2) for s in found.sections[:2]], found.noise_db
([0.4, 0.4], 0.0194)
```

The far panel's connection is only 3 m from the end of the fiber, closer than a section
can be fitted, so its loss is part of the end's and reads None. An event closer to the start
than three pulses can't be found at all, which is what a launch cord is for: this design's
3 m one is too short. `apply()` puts the events found in place of the instrument's, so
`compare()` (and [`optical.otdr.draw`](../reference/optical/otdr/draw.md)) can use them:

```pycon
>>> [(p.kind, round(p.position_m)) for p in otdr.compare(found.apply(bent), link).problems]
[('missing', 3), ('extra-event', 600)]
```

## Hand the result on

`to_dict()` gives JSON-safe values for a pipeline or a test report:

```pycon
>>> data = otdr.compare(bent, link, other=short).to_dict()
>>> data["passes"], data["problems"][0]["kind"], round(data["problems"][0]["position_m"], 1)
(False, 'bend', 600.0)
```

From the command line, give the A-to-B traces (one per wavelength, which pairs them for the
bend check), the channel file and, if you have them, the B-to-A traces:

```console
$ ictutils otdr a-1310.sor a-1550.sor --channel link.toml --b-to-a b-1310.sor b-1550.sor
```

It exits 0 when every trace passes, 1 when one fails, and 2 when a file can't be read; add
`--json` for the values above, and `--analyze` to find the events in the samples. To see a trace, its events and the designed ones together,
draw it with [`optical.otdr.draw`](../reference/optical/otdr/draw.md).

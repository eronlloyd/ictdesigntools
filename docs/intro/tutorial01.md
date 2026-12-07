# Tutorial: design a point-to-point fibre link

In this tutorial you'll design a 10 Gb/s fibre link between switches in two buildings, then
check that it works. You'll describe the cabling as it will be installed, budget its loss, run
the transceivers' power budget against it, and look at what the results tell you.

Each code block is a Python session you can follow along in, and each one is run as a test,
so the output shown here is what you'll see.

## What we're building

Switch A in building 1 connects to switch B in building 2 over single-mode fibre:

- an **equipment cord** from switch A to a patch panel in building 1's main cross-connect;
- a **permanent link**: the installed cable, 1.2 km of OS2, from that panel to a panel in
  building 2's telecommunications room;
- another **equipment cord** from that panel to switch B.

The three together make the **channel**: everything between the two switches' ports.

## Define the cords and the permanent link

The library comes with generic cable assemblies. A 3 m LC duplex OS2 patch cord will do for
both equipment cords:

```pycon
>>> from ictdesigntools.cabling.assemblies import assembly
>>> cord = assembly("lc-lc-duplex-os2-3m")
>>> cord.name, cord.type, cord.end_label("A")
('LC-LC duplex OS2, 3 m', 'smf-os2', '2 × LC/UPC')
```

The permanent link is the same kind of cable, only longer. `replace()` copies the cord with a
new name and length:

```pycon
>>> from dataclasses import replace
>>> link = replace(cord, name="Permanent link, OS2, 1.2 km", length=1200)
>>> link.length_m
1200.0
```

## Put the channel together

A `Channel` lists everything in order from one switch port to the other: the equipment at each
end, the cords and link, and the LC adapters in each patch panel. Each panel is named with its
TIA-606 identifier:

```pycon
>>> from ictdesigntools.cabling.channels import Channel, Equipment, Part
>>> channel = Channel(
...     (
...         Equipment("Switch A", "lc", ports=2),
...         cord,
...         Part("lc-adapter", panel="1MC.AA01-40"),
...         link,
...         Part("lc-adapter", panel="2TR.AB01-40"),
...         cord,
...         Equipment("Switch B", "lc", ports=2),
...     ),
...     name="Building 1 to building 2",
... )
>>> channel.problems()
[]
>>> channel.length_m
1206.044
```

`problems()` checks that every plug fits the next part, that plugs meet sockets, and that
polishes match. An empty list means the channel goes together. The length includes the
adapters the light passes through.

## Budget the loss

`loss()` adds up the worst-case loss along one fibre of the channel at a wavelength, using the
ANSI/TIA-568.3 maxima: 1.0 dB/km for indoor single-mode cable at 1310 nm, and 0.75 dB for each
mated pair of connectors inside the channel. The switches' own ports aren't counted: they're
part of the transceivers' budget.

```pycon
>>> for row in channel.loss(1310):
...     print(f"{row.what}: {row.db:.2f} dB")
Fiber, 1206 m: 1.21 dB
Mated pairs, 2 × 0.75 dB: 1.50 dB
>>> loss = channel.total_loss(1310)
>>> round(loss, 2)
2.71
```

There are two mated pairs on each fibre's path: one in each patch panel.

## Run the power budget

The transceivers set how much loss the link can have. A 10GBASE-LR module launches at least
−8.2 dBm and needs at least −14.4 dBm at the receiver (typical data sheet figures; check your
own module's). `calculate_power()` works out the budget against our channel's loss:

```pycon
>>> from ictdesigntools.optical.budget import PowerInput, calculate_power
>>> budget = calculate_power(PowerInput.from_preset("10gbase-lr", attenuation_max_db=round(loss, 2)))
>>> round(budget.max_attenuation_db, 2), round(budget.min_attenuation_db, 2)
(6.2, 0.0)
>>> budget.rx_power_min_dbm, budget.passes
(-10.91, True)
>>> round(budget.sensitivity_margin_db, 2), round(budget.used_pct)
(3.49, 44)
```

## Analyse the results

The link works. The receiver sees at least −10.91 dBm, 3.49 dB above its sensitivity, and the
channel uses 44 % of the 6.2 dB the transceivers allow. The minimum attenuation is 0 dB, so the
receiver can't be overloaded however short the link is.

What uses the budget? The two mated pairs cost more than the 1.2 km of fibre. That's typical
of short links: connectors, not distance, use most of the budget.

**What if the buildings were 5 km apart?** Try it:

```pycon
>>> far = replace(link, length=5000)
>>> far_channel = Channel(channel.items[:3] + (far,) + channel.items[4:])
>>> far_loss = round(far_channel.total_loss(1310), 2)
>>> far_budget = calculate_power(PowerInput.from_preset("10gbase-lr", attenuation_max_db=far_loss))
>>> far_loss, far_budget.passes, round(far_budget.sensitivity_margin_db, 2)
(6.51, False, -0.31)
```

At 6.51 dB the channel is 0.31 dB over budget. But the TIA figures are worst cases: specifying
connectors to IEC 61753-1 grade B (at most 0.25 dB a mated pair) instead brings it back:

```pycon
>>> graded = round(far_channel.total_loss(1310, grade="B"), 2)
>>> graded, calculate_power(PowerInput.from_preset("10gbase-lr", attenuation_max_db=graded)).passes
(5.51, True)
```

This is how a design decision gets made: the numbers show that a 5 km link needs better
connectors (or lower-loss cable), and by how much.

## Set the acceptance test limit

When the link is installed it will be tested. The Tier 1 loss limit for a one-cord reference
adds the two test connections at the ends to the channel's loss:

```pycon
>>> from ictdesigntools.optical.testing import loss_limit
>>> limit = loss_limit(channel, 1310)
>>> round(limit.limit_db, 2)
4.21
```

A measured loss above 4.21 dB at 1310 nm means something was installed badly.

## Draw it

`channel_drawing()` draws the channel from the side, with the loss budget under it:

```pycon
>>> from ictdesigntools.cabling.channels import channel_drawing
>>> from ictdesigntools.draw import svg_file
>>> svg = svg_file(channel_drawing(channel, wavelength_nm=1310))
```

![The channel drawn from the side](images/channel.svg)

## What's next

- See every option of [`cabling.channels`](../reference/cabling/channels.md) and
  [`optical.budget`](../reference/optical/budget.md).
- Plan acceptance testing in full with [`optical.testing`](../reference/optical/testing.md).
- Learn what the cords and links are made of in the
  [cable assemblies](../blog/posts/2026-12-07-cable-assemblies.md) post, and check this channel
  from the command line with [`ictutils`](../blog/posts/2026-12-07-ictutils.md).
- Ready for something bigger? [Check a wavelength across a ROADM network](../howto/roadm-path.md).

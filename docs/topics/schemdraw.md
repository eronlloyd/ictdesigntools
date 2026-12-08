# Coming from schemdraw

[`schematic`](../reference/schematic/index.md) follows the API of
[schemdraw](https://schemdraw.readthedocs.io/), Collin Delker's library for drawing
electronic circuits in Python. If you know schemdraw, you know most of this one. This page
maps one onto the other and says where they differ. [Schematics](schematics.md) explains the
ideas, and [Draw a single line diagram](../howto/schematics.md) works through an example.

## The same

Both open a drawing and add elements to it, each starting where the last ended:

=== "ictdesigntools"

    ```python
    from ictdesigntools.schematic import Arrow, Box, Schematic

    with Schematic("Uplink") as d:
        d += Box("SW-2-01")
        d += Arrow().right().length(30).label("2 × 100G")
        d += Box("Core-1")
    d.save("uplink.svg")
    ```

=== "schemdraw"

    ```python
    import schemdraw
    from schemdraw import flow

    with schemdraw.Drawing(file="uplink.svg") as d:
        flow.Box().label("SW-2-01")
        flow.Arrow().right().length(3).label("2 × 100G")
        flow.Box().label("Core-1")
    ```

These work the same way in both:

| | ictdesigntools and schemdraw |
| --- | --- |
| Direction | `right()`, `left()`, `up()`, `down()`, `theta(degrees)`; the next element keeps it |
| Where it starts | `at(point)`, `anchor(name)` |
| How far it reaches | `length()`, `to(point)`, `tox(x)`, `toy(y)` |
| Where the chain goes on | `drop(name)`, `hold()` |
| Labels | `label(text, loc)`, with `loc` one of `"top"`, `"bottom"`, `"left"`, `"right"`, `"center"` |
| The pen | `d.here`, `d.theta`, `d.push()`, `d.pop()`, `d.move(dx, dy)` |
| Anchors | attributes of a placed element (`box.south`), and `anchors` |
| Elements | `Line`, `Arrow`, `Gap`, `Dot` (and `Dot(open=True)`), `Label`, `Ground` |
| Your own elements | subclass `Element`, or `Element2Term` for a symbol with leads |

## The differences

| | ictdesigntools | schemdraw |
| --- | --- | --- |
| Adding elements | `d += element` or `d.add(element)` | `d += element`, `d.add(element)`, or just creating it inside `with` |
| Units | millimeters on the sheet, y down | drawing units, y up |
| Default length | `unit_mm`, 10 mm | `unit`, 3 drawing units |
| Blocks | stay upright; their direction picks the entry and exit sides | turn with the drawing direction |
| A connection between two points | `d.route(a, b, media)` finds a path around the blocks | `Wire("-|")` and the other shapes, drawn as told |
| Look | named styles for the whole schematic (`styles=`) | `color()`, `fill()`, `linestyle()` … on each element |
| Output | SVG, PDF and DXF through the drawing engine, with layers | Matplotlib or SVG |
| Data | an element's `id` and values go into its `Meta` | none |
| Symbols | ICT and power single lines | electronic circuits, logic, flowcharts and more |

`flip()`, `reverse()`, `shift()` and `scale()`, and schemdraw's `hold()` as a context manager
around several elements, have no equivalent yet. Use `push()` and `pop()` in place of the
last.

## A symbol of your own

The two subclass alike, but where a schemdraw element appends segments in `__init__`, an
element here returns its shapes, which are the [drawing engine's](../reference/draw/shapes.md)
own, from a method:

=== "ictdesigntools"

    ```python
    from ictdesigntools.draw import Circle
    from ictdesigntools.schematic import Element2Term


    class Meter(Element2Term):
        kind = "meter"
        default_layer = "power"
        symbol_mm = 6.0

        def symbol(self, ctx):
            return [Circle(0, 0, 3.0, style="wire")]
    ```

=== "schemdraw"

    ```python
    from schemdraw.elements import Element2Term
    from schemdraw.segments import SegmentCircle


    class Meter(Element2Term):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.segments.append(SegmentCircle((0.3, 0), 0.3))
    ```

Here the leads stretch to fill the element's length on either side of `symbol_mm`; extra
anchors come from `symbol_anchors()`. A block subclasses `Box`, or `Element` with a `local()`
that returns its shapes and anchors.

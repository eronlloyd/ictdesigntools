# Installation

`ictdesigntools` needs Python 3.14 or newer.

=== "uv"

    ```sh
    uv add ictdesigntools
    ```

=== "pip"

    ```sh
    python -m pip install ictdesigntools
    ```

## Optional extras

The core library has no dependencies. Three extras add output formats to the drawing engine:

| Extra | Adds | Installs |
| --- | --- | --- |
| `pdf` | [`draw.pdf`](../reference/draw/pdf.md): drawings as PDF | reportlab |
| `dxf` | [`draw.dxf`](../reference/draw/dxf.md): drawings as DXF for CAD | ezdxf |
| `png` | [`draw.png`](../reference/draw/png.md): drawings as PNG images | Pillow |

```sh
python -m pip install "ictdesigntools[pdf,dxf,png]"
```

## Check the installation

```pycon
>>> import ictdesigntools
>>> ictdesigntools.__version__  # doctest: +SKIP
'0.4.0'
```

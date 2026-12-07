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

The core library has no dependencies. Two extras add output formats to the drawing engine:

| Extra | Adds | Installs |
| --- | --- | --- |
| `pdf` | [`draw.pdf`](../reference/draw/pdf.md): drawings as PDF | reportlab |
| `dxf` | [`draw.dxf`](../reference/draw/dxf.md): drawings as DXF for CAD | ezdxf |

```sh
python -m pip install "ictdesigntools[pdf,dxf]"
```

## Check the installation

```pycon
>>> import ictdesigntools
>>> ictdesigntools.__version__  # doctest: +SKIP
'0.3.2'
```

# Check designs in a pipeline with `ictutils`

`ictutils` puts the library on the command line, so a build, a scheduled job or a CI check can
use it without any Python of its own. This guide checks a channel's budget, validates a SKU
list and builds a catalog, then runs the same checks in GitHub Actions. The full list of
commands and options is in the [command-line reference](../reference/commands.md), and the
[`ictutils` post](../blog/posts/2026-12-07-ictutils.md) on the blog tours what it can do.

## Check a channel

Describe the channel in TOML: its items in order, by part number or join slug, the wavelengths
to budget and, optionally, the equipment at its ends:

```toml
name = "Building 1 to building 2"
items = ["2LCU-2LCU-OS2-3M-B", "lc-adapter", "2LCU-2LCU-OS2-1.2KM-B", "lc-adapter",
         "2LCU-2LCU-OS2-3M-B"]
wavelengths_nm = [1310, 1550]
preset = "10gbase-lr"
```

```console
$ ictutils channel link.toml
Building 1 to building 2: 1206.04 m

Loss at 1310 nm (TIA-568.3 maxima)
  Fiber, 1206 m: 1.21 dB
  Mated pairs, 2 × 0.75 dB: 1.50 dB
  Total: 2.71 dB
...
Sensitivity margin     3.49 dB
Budget used            44 %
Result                 pass
```

The exit code says whether it passed: 0 for a pass, 1 when the channel doesn't mate or the
budget fails, 2 when the file can't be read. That is all a pipeline needs to stop.

## Read the result as JSON

Every command takes `--json`, so the next step can read the numbers instead of the text:

```console
$ ictutils budget --preset 10gbase-lr --loss 2.71 --json | jq .sensitivity_margin_db
3.49
```

## Accept the installed link

Once the link is in, `ictutils otdr` checks its OTDR traces against the same file: each
designed connection found and within its limit, nothing extra, the fiber ending where it
should. Give it a trace per wavelength and it tells bends from splices; the
[OTDR acceptance guide](otdr-acceptance.md) covers what it checks:

```console
$ ictutils otdr a-1310.sor a-1550.sor --channel link.toml
```

## Check and build a catalog

`--check` validates a SKU list without writing anything; each problem goes to standard error
with its row:

```console
$ ictutils catalog skus.toml --check
...
5 assemblies, 1 kit, 0 problems
$ ictutils catalog skus.toml -o catalog/ --page A4
```

The whole catalog is built in a temporary folder beside the output folder first, so if
anything fails while building, the output folder is left as it was. The files are then moved
into place one at a time, and sheets an earlier run wrote for SKUs no longer in the list are
removed, so the folder holds only what the index lists.

## Run it in CI

A GitHub Actions job that fails a pull request when a channel or a SKU stops passing:

```yaml
- run: pip install "ictdesigntools[pdf]"
- run: ictutils catalog catalog/skus.toml --check
- run: |
    for f in channels/*.toml; do ictutils channel "$f" || exit 1; done
- run: ictutils catalog catalog/skus.toml -o build/catalog
- uses: actions/upload-artifact@v7
  with:
    name: catalog
    path: build/catalog
```

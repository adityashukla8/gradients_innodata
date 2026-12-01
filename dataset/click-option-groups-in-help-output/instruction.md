# Add `help_group` to `click.Option` to group options into help sections

## Background

Commands with many options produce one long `Options:` list in their help page, which is hard to scan. Users want to sort related options into named sections, such as "Network" or "Output options", so the help page shows them under separate headings. This should be opt-in: commands that don't use the feature must render exactly as they do today.

## Requirements

1. `click.Option` (and so `@click.option(...)`) must accept a new keyword parameter `help_group`, of type `str | None`, defaulting to `None`. Its value must be stored on the instance as the public attribute `help_group`.
2. Validation happens at construction time:
   - If `help_group` is not `None` and is not a `str` (for example `1`, `["Network"]` or `b"Network"`), raise `TypeError` with exactly this message: `'help_group' must be a string or None.`
   - If `help_group` is a string that is empty or contains only whitespace (for example `""` or `"   "`), raise `ValueError` with exactly this message: `'help_group' must not be empty.`
3. Help rendering, done by `Command.format_options` and therefore by `get_help` / `--help`:
   - Options whose `help_group` is `None` are listed under the existing `Options:` section, with output identical to current behaviour.
   - Each distinct group name gets its own section, written after the `Options` section. The heading is the group name used verbatim (no case changes and no whitespace collapsing), followed by `:`, in the same style as existing sections (e.g. `Network:`). Sections are separated by a blank line, as existing sections are.
   - Group sections appear in the order in which the first option of each group was declared. Inside a section, options keep their declaration order.
   - The automatic help option (whatever its names, including custom `help_option_names` such as `-h, --usage`) is always listed under `Options`.
   - Hidden options are left out. A section with no visible options is not written at all. This applies to `Options:` too: if every visible option is grouped and there is no help option, no `Options:` heading appears.
   - Each section aligns its two-column definition list on its own. The column width of one section must not affect another section.
   - Positional arguments are never placed in option groups. The existing `Positional arguments` section is unaffected.
   - On a `click.Group`, the `Commands:` section still comes after all option sections, including the group sections.
4. `Option.to_info_dict()` must include the key `"help_group"` with the group name when `help_group` is set. When it is `None`, the key must be absent. This also applies to the per-parameter dicts returned by `Command.to_info_dict(ctx)`.

## Interface

```python
class Option(Parameter):
    help_group: str | None

    def __init__(
        self,
        param_decls: Sequence[str] | None = None,
        ...,                      # existing parameters unchanged
        deprecated: bool | str = False,
        help_group: str | None = None,
        **attrs: t.Any,
    ) -> None: ...
```

`Command.format_options(self, ctx, formatter) -> None` keeps its signature. Only its output changes, as described above.

## Examples (illustrative)

With terminal width 80:

```python
@click.command()
@click.option("--host", help="Server host.", help_group="Network")
@click.option("--verbose", is_flag=True, help="Be loud.")
def cli(host, verbose): ...
```
`cli --help` prints:
```
Usage: cli [OPTIONS]

Options:
  --verbose  Be loud.
  --help     Show this message and exit.

Network:
  --host TEXT  Server host.
```

```python
@click.command()
@click.option("--format", help="Output format.", help_group="Output options")
@click.option("--host", help="Server host.", help_group="Network options")
@click.option("--color", is_flag=True, help="Colorize.", help_group="Output options")
@click.option("--port", type=int, help="Server port.", help_group="Network options")
def cli(format, host, color, port): ...
```
After the `Options:` section (which holds only `--help`), the help page contains:
```
Output options:
  --format TEXT  Output format.
  --color        Colorize.

Network options:
  --host TEXT     Server host.
  --port INTEGER  Server port.
```

```python
click.Option(["--host"], help_group="Network").to_info_dict()["help_group"]  # "Network"
"help_group" in click.Option(["--host"]).to_info_dict()                     # False
click.Option(["--host"], help_group="  ")  # ValueError: 'help_group' must not be empty.
click.Option(["--host"], help_group=1)     # TypeError: 'help_group' must be a string or None.
```

## Constraints

- Keep all existing behaviour and the public API backward compatible. Help output for commands that don't use `help_group` must not change.
- Do not add dependencies.
- Do not modify existing tests.

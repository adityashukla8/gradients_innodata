# Group help: list subcommands in categorised sections

## Background
Groups with many subcommands produce one long flat `Commands:` list in `--help`. Authors want to group related commands under their own headings (e.g. "Setup", "Inspection") and control the order of those headings. Help output for groups that use no categories must stay exactly as it is today.

## Requirements
1. `Command` accepts a new keyword argument `help_category` (default `None`). It is stored as the attribute `help_category`. It is also accepted by `click.command(...)`, `click.group(...)`, and `Group.command(...)` / `Group.group(...)`, and is also accepted by `Group` and any `Command` subclass.
2. `help_category` must be `None` or a non-empty `str`. Any other type (including `bytes`, `bool`, `int`, `list`) raises `TypeError`. An empty string raises `ValueError`. Validation happens at construction, including when created via decorators.
3. `Command.to_info_dict` includes a `"help_category"` key with the value (`None` when unset), alongside the existing keys.
4. `Group` accepts a new keyword argument `category_order` (a sequence of `str`, default `None`), stored as the attribute `category_order`, always a `list` (`[]` when `None`). A single `str`, or any sequence containing a non-`str` item, raises `TypeError`. A tuple is accepted and converted to a list. The attribute may be reassigned after construction and the new value is honoured when rendering help (this also applies to `CommandCollection`).
5. In a group's help, visible subcommands are listed in one titled section per category. The section heading is the category name. Commands with no category appear under the heading `Commands` (the existing translated heading). A command whose category is literally `"Commands"` is merged into that default section.
6. Section order: the default `Commands` section comes first, unless `"Commands"` appears in `category_order`. Next come the categories named in `category_order`, in that order. All remaining categories follow in alphabetical order. Names in `category_order` that have no visible commands are silently ignored, and a duplicated name produces one section only.
7. Within a section, commands keep the order given by the group's `list_commands`.
8. Hidden commands are omitted. A section whose commands are all hidden is not shown at all (including `Commands`). A hidden command does not affect the other commands in its section.
9. Deprecated commands keep their `(DEPRECATED)` marker inside their category section.
10. Each section aligns its own name/help columns independently. The short-help truncation width is computed per section, based on the longest command name in that section.
11. Subcommands that a `CommandCollection` takes from its sources are categorised by their own `help_category` too.
12. If no command has a category, the help output is byte-for-byte identical to the current output.

## Interface
```python
class Command:
    def __init__(self, name, context_settings=None, callback=None, params=None,
                 help=None, epilog=None, short_help=None, options_metavar="[OPTIONS]",
                 add_help_option=True, no_args_is_help=False, hidden=False,
                 deprecated=False, help_category: str | None = None) -> None: ...
    help_category: str | None

class Group(Command):
    def __init__(self, name=None, commands=None, invoke_without_command=False,
                 no_args_is_help=None, subcommand_metavar=None, chain=False,
                 result_callback=None,
                 category_order: Sequence[str] | None = None, **kwargs) -> None: ...
    category_order: list[str]
```

## Examples
(Illustrative.)

```python
@click.group()
def cli(): ...

@cli.command(help_category="Setup")
def init(): """Initialise."""

@cli.command()
def plain(): """Plain one."""
```
`--help` lists `Commands:` (with `plain`) first, then `Setup:` (with `init`).

With `@click.group(category_order=["Setup", "Commands", "Inspection"])` and commands in those three categories, the headings appear as `Setup:`, `Commands:`, `Inspection:`.

`click.Command("x", help_category="")` raises `ValueError`; `click.Group("g", category_order="Setup")` raises `TypeError`.

A single hidden command with category `"Ghost"` plus a visible one in `"Vis"`: output contains `Vis:` and no `Ghost`, and no `Commands:` heading.

## Constraints
- Keep existing behaviour and public API backward compatible. Existing positional parameters are unchanged, and the new parameters are added without disturbing them.
- Do not add dependencies.
- Do not modify existing tests. Update any expectation of the `to_info_dict` output only through the new key.

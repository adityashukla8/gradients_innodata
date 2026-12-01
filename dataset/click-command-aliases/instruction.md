# Add command aliases

## Background

Users of Click-based CLIs often want short or alternative names for subcommands, such as `rm` or `del` for `remove`, or `ls` for `list`. Today the only way to get this is to register the same command several times under different names. That clutters help output, and completion and "did you mean" suggestions don't treat the names as one command. Click should support aliases natively: a command declares its alternative names, its parent group resolves them, and help shows the command once with its aliases.

## Requirements

1. `click.Command` must accept a new keyword parameter `aliases`, placed after all existing parameters, with a default of `None`. The value is stored on the public attribute `Command.aliases`, which is always a `tuple[str, ...]`:
   - `None` or an empty sequence gives `()`.
   - A single string `"rm"` gives `("rm",)`.
   - Any other sequence is converted to a tuple in its original order, e.g. `["rm", "del"]` gives `("rm", "del")`.
2. Because the decorators forward keyword arguments, `click.command`, `click.group`, `Group.command` and `Group.group` must all accept `aliases=...`. This works for groups as well as plain commands.
3. When a command is registered on a `Group`, each of its aliases is registered on that group as well. This covers `Group.add_command`, the decorators, and the `commands=` constructor argument whether it is a list or a mapping. Aliases are registered for the name used at registration time. For example, `add_command(cmd, name="other")` registers the aliases for `other`, and the command's own `name` is then not resolvable.
4. `Group.get_command(ctx, alias)` must return the same command object that the primary name returns. Unknown names still return `None`.
5. A command invoked by an alias runs normally, and the following must reflect the alias exactly as the user typed it:
   - `ctx.info_name`
   - the parent's `ctx.invoked_subcommand`
   - `ctx.command_path`
   - the subcommand's usage line, e.g. `Usage: cli rm [OPTIONS] PATH`

   `ctx.command.name` stays the primary name. Aliases must also work in these cases:
   - in chained groups
   - for nested groups
   - together with `token_normalize_func`: the normalized token is resolved against names and aliases
   - through `CommandCollection`, where an alias of a source group's command resolves and appears in the collection's help
6. `Group.list_commands` and `Group.commands` must contain primary names only, never aliases.
7. In the group's help listing, each command appears once. A command that has aliases appears as `name (alias1, alias2)`, with the aliases in declaration order, duplicates removed, and joined by `", "`. The help column is aligned and truncated with this full label as the first column, as usual. Only aliases that currently resolve to that command in the group are shown.
8. Each of the following raises `ValueError` with exactly this message (names are shown with `repr`). A failed registration must leave the group unchanged.
   - An alias equals the name it is being registered under: `Alias 'remove' for command 'remove' is the same as the command name.`
   - An alias equals an existing command name in the group: `Alias 'rm' for command 'remove' conflicts with existing command 'rm'.`
   - An alias equals an alias of a different command name in the group: `Alias 'rm' for command 'remove' conflicts with existing alias 'rm' of command 'delete'.`
   - The new command's name equals an existing alias of a different command: `Command 'rm' conflicts with existing alias 'rm' of command 'remove'.`

   These checks apply to `add_command`, to the decorators, and to the `Group` constructor. Different groups may use the same alias independently.
9. Registering a command under a name that is already in use replaces the old command and drops all aliases the old command was registered with. The new command may reuse those aliases, and the dropped aliases become free for other commands. If a command is removed from `group.commands` (e.g. `del group.commands["remove"]`), or replaced by assigning into that mapping directly, its aliases must stop resolving. They must also stop appearing in help, completion and suggestions, and they must be free to register again.
10. When an unknown subcommand is given, the "Did you mean" possibilities (`NoSuchCommand.possibilities`) must include the group's command names plus all of its currently active aliases. For example, typing `lss` suggests `Did you mean 'ls'?`.
11. Subcommand shell completion offers a command under its primary name when that name starts with the incomplete value. Only when the primary name does not match does it offer each alias that matches instead. Each completion item's help text is the command's short help. This also applies when completing in chained groups.
12. A hidden command's aliases still resolve and can be invoked. They never appear in help or in completion.
13. `Command.to_info_dict(ctx)` must include the key `"aliases"` with a `list` of the aliases (declaration order) when the command has any aliases. When it has none, the key must be left out entirely.

## Interface

```python
class Command:
    aliases: tuple[str, ...]

    def __init__(
        self,
        name: str | None,
        context_settings: cabc.MutableMapping[str, t.Any] | None = None,
        callback: t.Callable[..., t.Any] | None = None,
        params: list[Parameter] | None = None,
        help: str | None = None,
        epilog: str | None = None,
        short_help: str | None = None,
        options_metavar: str | None = "[OPTIONS]",
        add_help_option: bool = True,
        no_args_is_help: bool = False,
        hidden: bool = False,
        deprecated: bool | str = False,
        aliases: cabc.Sequence[str] | None = None,
    ) -> None: ...
```

`Group`, `click.command`, `click.group`, `Group.command` and `Group.group` accept `aliases` through their existing keyword-argument forwarding. No other public signatures change.

## Examples (illustrative)

```python
@click.group()
def cli(): pass

@cli.command(aliases=["rm", "del"])
@click.argument("path")
def remove(path):
    """Remove a file."""
    click.echo(f"remove {path} as {click.get_current_context().info_name}")

@cli.command(aliases=["ls"])
def list():
    """List files."""

@cli.command()
def deploy():
    """Deploy it."""
```

- `cli rm x` prints `remove x as rm`.
- `cli --help` lists:
  ```
  Commands:
    deploy            Deploy it.
    list (ls)         List files.
    remove (rm, del)  Remove a file.
  ```
- Completing the incomplete value `d` offers `del` and `deploy`. Completing `r` offers only `remove`, and completing `rm` offers only `rm`.
- `cli.add_command(click.Command("x", aliases=["ls"]))` raises `ValueError: Alias 'ls' for command 'x' conflicts with existing alias 'ls' of command 'list'.`

## Constraints

- Keep existing behaviour and public API backward compatible. Commands without aliases must behave exactly as before, including registering the same command object under several names.
- Do not add dependencies.
- Do not modify existing tests.

# Add `CliRunner.collect_help` to export the help page of every command

## Background

Projects built on Click often want to generate reference documentation, snapshot tests, or man-page-like output for their whole command tree. Today the only way is to call `CliRunner.invoke(cli, [..., "--help"])` once for each command path, which means walking the tree by hand. Some paths also fail or run code that should not run during an export. `CliRunner` should provide a single method that collects the rendered help page of a command and of all its nested subcommands, without running any command callback.

## Requirements

1. `click.testing.CliRunner` must have a new public method `collect_help(cli, include_hidden=False, prog_name=None, *, env=None, color=False)` that returns a `dict[str, str]`.
2. Each key must be a command path: the root name followed by subcommand names, separated by single spaces (for example `"cli"`, `"cli a"`, `"cli a leaf"`). Each value must be the full help text for that path, including the trailing newline.
3. For every path, the value must be exactly equal to the `output` of `runner.invoke(cli, [*subcommand_names, "--help"], prog_name=..., env=..., color=...)` when called with the same runner and the same `prog_name`, `env` and `color`. This includes:
   - usage lines that show the full command path (for example `Usage: cli a leaf [OPTIONS] NAME`);
   - wrapping at the runner's terminal width, the same as `invoke` (lines no longer than 80 columns by default);
   - color handling: with `color=False` (the default), ANSI style codes must be stripped; with `color=True`, they must be kept.
4. Keys must be inserted in depth-first pre-order. The root comes first. Then each subcommand is visited in the order returned by the group's `list_commands(ctx)`, and a nested group's own subtree is fully visited before its next sibling. The default `Group.list_commands` sorts names alphabetically, but a custom `list_commands` order must be respected.
5. If `cli` is a plain command (not a group), the result must contain exactly one entry: the root.
6. Hidden commands (`hidden=True`) and everything below them must be left out by default. With `include_hidden=True`, they and their subcommands must be included. The root command must always be included, even if it is hidden, and its visible subcommands must still be walked.
7. If `get_command` returns `None` for a name listed by `list_commands`, that name must be skipped silently.
8. `prog_name` sets the root name. It is used as the first word of every key and in every usage line. If `prog_name` is `None`, the runner's `get_default_prog_name(cli)` must be used. This means subclass overrides are respected, and an unnamed command gets `"root"`.
9. No command callback (for the root, groups, or leaves) may be called. Required options and required arguments must not cause errors during collection.
10. `env` must work the same way as in `invoke`. The runner's own `env` applies, the per-call `env` overrides it, and any `os.environ` changes are only in effect while the method runs. They must be undone afterwards.
11. Exceptions raised while building a command's context or rendering its help (for example, from `format_help` or `get_help`) must propagate to the caller unchanged. This applies even when the runner was created with `catch_exceptions=True`. Unlike `invoke`, the method must not return a `Result`.
12. Add an entry under a new "Unreleased" section in `CHANGES.md`.

## Interface

```python
class CliRunner:
    def collect_help(
        self,
        cli: Command,
        include_hidden: bool = False,
        prog_name: str | None = None,
        *,
        env: cabc.Mapping[str, str | None] | None = None,
        color: bool = False,
    ) -> dict[str, str]: ...
```

## Examples (illustrative)

```python
@click.group()
def cli():
    """Root group."""

@cli.command()
def b(): ...

@cli.group()
def a(): ...

@a.command()
@click.argument("name")
def leaf(name): ...

runner = CliRunner()
pages = runner.collect_help(cli)
list(pages)
# ["cli", "cli a", "cli a leaf", "cli b"]

pages["cli a leaf"].startswith("Usage: cli a leaf [OPTIONS] NAME\n")   # True
pages["cli a"] == runner.invoke(cli, ["a", "--help"]).output           # True
```

```python
list(runner.collect_help(cli, prog_name="tool"))
# ["tool", "tool a", "tool a leaf", "tool b"]
```

```python
# With a hidden subcommand "secret" and a hidden group "internal" containing "tool":
list(runner.collect_help(cli2))                       # ["cli", "cli shown"]
list(runner.collect_help(cli2, include_hidden=True))
# ["cli", "cli internal", "cli internal tool", "cli secret", "cli shown"]
```

```python
unnamed = click.Group()
unnamed.add_command(click.Command("sub"))
list(CliRunner().collect_help(unnamed))   # ["root", "root sub"]
```

## Constraints

- Keep all existing behaviour and the public API backward compatible. `invoke` and the other `CliRunner` methods must behave exactly as before.
- Do not add new dependencies.
- Do not modify existing tests.

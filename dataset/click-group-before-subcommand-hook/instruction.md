# Add `Group.before_invoke` to run callbacks before each subcommand

## Background

Groups often need logic that runs before every subcommand: authorization checks, logging, or setting up shared state in `ctx.obj`. Right now the group callback is the only place for this. It runs before the subcommand's arguments are parsed, it does not have the subcommand's context, and in chain mode it runs only once. Users need a hook, registered on the group, that runs immediately before each direct subcommand is invoked and receives that subcommand's context.

## Requirements

1. `click.Group` (and so every group made with `@click.group()` or `@group.group()`) must have a public instance attribute `before_invoke_callbacks`. It is a list of the registered callbacks in registration order. A new group starts with an empty list, and each group has its own list (not shared between instances).
2. `Group.before_invoke(f)` must append `f` to that group's `before_invoke_callbacks` and return `f` unchanged (the same object), so it can be used as a plain decorator: `@cli.before_invoke`.
3. Each registered callback is called with exactly one positional argument, the subcommand's `click.Context`, where:
   - `ctx.command` is the subcommand being invoked and `ctx.info_name` is the name it was invoked as;
   - `ctx.params` already holds the subcommand's parsed parameters;
   - `ctx.parent` is the group's context: `ctx.parent.command` is the group, `ctx.parent.params` holds the group's parameters, and `ctx.parent.invoked_subcommand` is set;
   - `click.get_current_context()` returns this subcommand context while the callback runs;
   - `ctx.obj` is the shared object from the group context, so changes the callback makes are visible to the subcommand (for example through `@click.pass_obj`).
4. Order of execution: the group's own callback runs first. Next, every registered callback runs in registration order. The subcommand's callback runs last. Click ignores the callbacks' return values, so the subcommand's return value (for example from `main(..., standalone_mode=False)`) stays the same as before.
5. Chain mode (`chain=True`): the callbacks run once for each subcommand in the chain. They run right before that subcommand is invoked, not all at the start. Example: for `a 1 b a 2` the order is group callback, hooks for `a`, `a`, hooks for `b`, `b`, hooks for `a`, `a`. Any `result_callback` still runs after all subcommands, as it does today.
6. The callbacks must not run when:
   - the group is invoked without a subcommand (for example with `invoke_without_command=True`), in both chain and non-chain mode;
   - `--help` is requested for the group;
   - `--help` is requested for a subcommand (`cli sub --help`), in both chain and non-chain mode.
7. Nesting: callbacks fire only for a group's direct subcommands. If the subcommand is itself a group, the outer group's callbacks fire once, before the nested group's invocation, with the nested group's context. The nested group's callbacks then fire for its own subcommands. The outer callbacks do not fire again for the nested group's subcommands.
8. Errors: if a callback raises, any later callbacks and the subcommand itself must not run, and the exception propagates through the usual Click error handling:
   - In standalone mode, a `click.UsageError` raised with the subcommand context is reported against the subcommand. That means usage and help lines such as `Usage: cli sub [OPTIONS]` / `Try 'cli sub --help' for help.`, a blank line, then `Error: <message>`, with exit code 2. Anything the group callback printed earlier still appears first.
   - A `click.ClickException` prints `Error: <message>` and exits with code 1. `click.Abort` prints `Aborted!` and exits with code 1.
   - With `standalone_mode=False`, non-Click exceptions (for example `ValueError`) propagate to the caller of `main`.
   - In chain mode, subcommands that already ran keep their output, and the remaining subcommands in the chain do not run.
9. Callbacks run while the subcommand's context is active. If a callback raises, that context still closes normally, so cleanup registered with `ctx.call_on_close` on the subcommand context still runs.
10. Groups with no registered callbacks must behave exactly as before.

## Interface

```python
class Group(Command):
    before_invoke_callbacks: list[Callable[[Context], Any]]

    def before_invoke(self, f: F) -> F: ...
```

## Examples

These are illustrative only.

```python
@click.group()
def cli():
    click.echo("group")

@cli.before_invoke
def first(ctx):
    click.echo("hook1")

@cli.before_invoke
def second(ctx):
    click.echo("hook2")

@cli.command()
def sub():
    click.echo("sub")
```
Running `cli sub` prints `group`, `hook1`, `hook2`, `sub` on separate lines and exits with code 0. Running `cli` with no subcommand (exit code 2, usage shown), `cli --help`, or `cli sub --help` does not run either hook.

```python
@click.group(chain=True)
def cli(): pass

@cli.before_invoke
def hook(ctx):
    if ctx.info_name == "b":
        raise click.ClickException("no b")

@cli.command()
def a(): click.echo("a")

@cli.command()
def b(): click.echo("b")

@cli.command()
def c(): click.echo("c")
```
Running `cli a b c` prints `a\nError: no b\n` and exits with code 1.

```python
def hook(ctx): ...
assert cli.before_invoke(hook) is hook
assert cli.before_invoke_callbacks == [hook]
```

## Constraints

- Keep all existing behaviour and the public API backward compatible.
- Do not add any new dependencies.
- Do not modify existing tests.
- You may add a changelog entry to `CHANGES.md` (optional).

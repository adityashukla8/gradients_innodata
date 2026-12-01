# Add an `allow_negative_numbers` context setting so negative numbers are parsed as values

## Background

Click treats every token that starts with `-` as an option. So a command like `calc -3 4` fails with `No such option '-3'.`, and users have to type `calc -- -3 4`. This is awkward for numeric CLIs such as calculators, coordinate tools, or anything that takes offsets. The new opt-in setting makes tokens that look like negative numbers parse as positional arguments or option values. Commands that really declare number-like options (such as `-1`) keep their current behaviour.

## Requirements

1. **Setting and default.** There must be a new context setting named `allow_negative_numbers`. It defaults to `False`, and while it is `False` parsing behaves exactly as it does today (for example `-3` gives `No such option '-3'.`).
2. **Where the value comes from.** `click.Context` must accept a keyword argument `allow_negative_numbers: bool | None = None`, so it can also be set via `context_settings`. The resolved value must be exposed as the attribute `Context.allow_negative_numbers`, which is always a `bool`. Resolution order:
   - an explicit non-`None` value (constructor keyword or `context_settings`);
   - otherwise the command's `allow_negative_numbers` class attribute, if it is not `None`;
   - otherwise the parent context's value;
   - otherwise `False`.

   This means child contexts (subcommands, including chained ones) inherit the setting. A subcommand can turn it on or off for itself through its own `context_settings` or its class attribute.
3. **Class attribute.** `click.Command` must have a new class attribute `allow_negative_numbers: bool | None = None`. `Group` inherits it, so it is also `None` there. A subclass can set it to `True` or `False`.
4. **What counts as a negative number.** A token counts only if the whole token matches this pattern: a single `-`, then either
   - one or more digits, optionally followed by `.` and zero or more digits, or
   - `.` followed by one or more digits,

   and then an optional exponent: `e` or `E`, an optional `+`/`-`, and one or more digits.
   - These count: `-5`, `-0.5`, `-.5`, `-5.`, `-1e3`, `-1E3`, `-1e-3`, `-2.5e+2`.
   - These do not count and are still handled as options: `-5x`, `-e`, `-1e`, `-.`, `-1.2.3`, `--5`.
5. **Effect when active.** When the setting is enabled for a command, a negative-number token in that command's arguments must be treated as a plain value, never as an option. This applies wherever a value can go:
   - positional arguments, including `nargs=-1`, mixed in with real options;
   - values of short and long options, including every value of an option with `nargs > 1` (`--pt -1 -2` gives `(-1, -2)`);
   - group arguments and group option values that come before a subcommand.

   An option with an optional value (`is_flag=False` plus a `flag_value`) must take a negative number as its value only while the handling is active. When the setting is off, `--level -5` still fails with `No such option '-5'.`. Option values like `--offset -5` keep working with the setting on or off, as they do today.
6. **Declared number-like options turn the handling off.** If a command declares any option name that matches the pattern in rule 4 (for example `-1` or `-1.5`), negative-number handling is off for that command's parsing. Declared options then match as they do today, short options still cluster (`-15` with `-1` and `-5` declared sets both flags), and an optional-value option does not take such a token. This only affects the command that declares the option. Its subcommands are not affected.
7. **Explanatory error.** If all of these are true:
   - the setting is enabled,
   - the handling is off because of rule 6,
   - a token that matches rule 4 cannot be resolved as an option,

   then the error must be a `NoSuchOption` (exit code 2) for the **whole token**, with this exact message:

   `No such option '<token>'. Negative numbers are parsed as options because the option '<opt>' looks like a number. Use '--' to pass them as arguments.`

   `<opt>` is the first number-like option name the command declares, in parameter declaration order. For example, with `@option("-x", "-2", ...)` declared before `@option("-3", ...)`, `<opt>` is `-2`.
   - Tokens that do not match rule 4 keep the usual `No such option '<token>'.` message.
   - Without the setting, the usual message is used.
   - With `ignore_unknown_options`, such tokens are collected as unknown options as usual, and no error is raised.
8. **Interaction with other features.**
   - `--` must keep working whether the setting is on or off, and whether or not number-like options are declared.
   - With `ignore_unknown_options`, negative numbers are values and other unknown options are still collected.
   - If a group gets a negative number where it expects a subcommand name, including leftover tokens in a chained group, the error must be `No such command '-3'.`.
9. **Shell completion must match the parser.** When the setting is active for the context being completed (including when it is inherited by a subcommand) and the handling is not turned off by rule 6:
   - an incomplete token that matches rule 4 (such as `-1`) is completed as a parameter value, not as an option name;
   - a negative number already typed after an option with `nargs > 1` does not end that option's values;
   - a negative positional value already typed counts as filling that argument.

   A bare `-` still completes option names. When the setting is off, or when rule 6 applies, completion behaves as it does today.

## Interface

```python
class Context:
    def __init__(
        self,
        command: Command,
        parent: Context | None = None,
        ...,  # existing parameters unchanged
        allow_negative_numbers: bool | None = None,
        ...,
    ) -> None: ...
    allow_negative_numbers: bool

class Command:
    allow_negative_numbers: bool | None = None
```

## Examples (illustrative)

```python
@click.command(context_settings={"allow_negative_numbers": True})
@click.argument("a", type=int)
@click.argument("b", type=int)
def cli(a, b):
    click.echo(f"a={a!r} b={b!r}")
# cli -3 4        -> "a=-3 b=4"
# Without the setting -> "Error: No such option '-3'." (exit 2)
```

```python
@click.command(context_settings={"allow_negative_numbers": True})
@click.option("-1", "one", is_flag=True)
@click.option("-5", "five", is_flag=True)
@click.argument("x", required=False)
def cli(one, five, x): ...
# cli -15 -> one=True, five=True
# cli -7  -> "Error: No such option '-7'. Negative numbers are parsed as options
#            because the option '-1' looks like a number. Use '--' to pass them
#            as arguments."
```

```python
class NumberGroup(click.Group):
    allow_negative_numbers = True
# Subcommands of a NumberGroup accept `sub -4` as a value.
```

## Constraints

- Keep existing behaviour and the public API backward compatible. With the setting at its default, nothing changes.
- Do not add new dependencies.
- Do not modify existing tests.

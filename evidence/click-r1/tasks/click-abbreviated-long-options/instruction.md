# Allow abbreviated long options via a context setting

## Background

Python's `argparse` lets users type any unambiguous prefix of a long option, for example `--verb` for `--verbose` (`allow_abbrev`). Click has no such feature, so people moving from argparse, or who just want shorter typing, have to spell out every option in full. Click should offer this as an opt-in context setting. It must stay off by default so that existing CLIs behave exactly as they do today.

## Requirements

1. `click.Context.__init__` must accept a new keyword parameter `allow_abbreviated_options: bool | None = None`, added after the existing parameters. It must be settable through `context_settings` like any other context setting.
2. The context must expose the resolved value as the attribute `Context.allow_abbreviated_options` (a `bool`). When the parameter is `None`, the value is inherited from the parent context, or is `False` if there is no parent. An explicit `True` or `False` overrides the inherited value, so a subcommand can turn the setting off even when its group turned it on.
3. When the setting is off, parsing must not change in any way. An unknown option such as `--verb` still raises `click.NoSuchOption` (message `No such option '--verb'`, exit code 2) with `option_name` set to the token as typed.
4. When the setting is on and an option token does not exactly match a known option name, the token must be resolved to the long option whose name starts with it, provided exactly one option matches. Once resolved, it behaves exactly as if the full name had been typed:
   - Flags, value options (`--lev 3` and `--lev=3`), `multiple=True` options, both sides of boolean flag pairs (`--col` → `--color`, `--no-c` → `--no-color`) and the built-in `--help` option (`--he`) all work.
   - Existing errors still apply to the resolved option. Giving a value to a flag (`--verb=1`) fails with "does not take a value". A value option with no value (`--lev` at the end of the arguments) fails with "requires an argument".
   - Options of a group are resolved while the group's own arguments are parsed (e.g. `--deb sub` → `--debug sub`).
5. An exact match always wins. If both `--ver` and `--verbose` exist, `--ver` selects `--ver` and `--verb` selects `--verbose`.
6. A token is a prefix only of option names that use the same prefix characters. For example, `--verb` must not match a single-dash option `-verbose`. Custom prefixes work too: `++verb` resolves to `++verbose`, and `-verb` resolves to `-verbose`.
7. Matching uses the token after `token_normalize_func` has been applied. With a lower-casing normalizer, `--VERB` resolves to `--verbose`.
8. Short options and clusters must not be affected:
   - A single-character prefix followed by a single character (e.g. `-v`) is never treated as an abbreviation. If no such option exists it is still a `NoSuchOption` error, even when `-verbose` exists.
   - If a single-character-prefix token's first two characters form an existing short option (e.g. `-abc` where `-a` exists, or `-nu` where `-n` exists), it is handled exactly as before: as a short-option cluster or as a short option with an attached value. It is never resolved as an abbreviation of a long option such as `-abcdef` or `--number`.
9. If the token is a prefix of names that belong to two or more *different* options, parsing must fail with `click.BadOptionUsage`:
   - `option_name` is the abbreviated token (the part without any `=value`).
   - The message (`format_message()`) is exactly ``Option '<token>' is ambiguous (<candidates>).``
   - `<candidates>` lists every matching option name, sorted alphabetically and joined by `", "`. Example: `Option '--ver' is ambiguous (--verbose, --version).`
   - The order does not depend on the order in which the options were declared. The token used with an attached value (`--ver=3`) produces the same message for `--ver`.
   - In standalone mode this shows as `Error: Option '--ver' is ambiguous (--verbose, --version).` with exit code 2, and the command callback does not run.
10. Several names that belong to the *same* option are not ambiguous. With `@click.option("--output", "--output-file", "out")`, the token `--out` resolves to that option.
11. A token that is a prefix of no option still raises `NoSuchOption` (e.g. `No such option '--xyz'`).
12. Subcommand names are never abbreviated. `stat` for a command named `status` still fails with `No such command 'stat'`.

## Interface

```python
class Context:
    allow_abbreviated_options: bool

    def __init__(
        self,
        command: Command,
        parent: Context | None = None,
        info_name: str | None = None,
        obj: t.Any | None = None,
        auto_envvar_prefix: str | None = None,
        default_map: cabc.MutableMapping[str, t.Any] | None = None,
        terminal_width: int | None = None,
        max_content_width: int | None = None,
        resilient_parsing: bool = False,
        allow_extra_args: bool | None = None,
        allow_interspersed_args: bool | None = None,
        ignore_unknown_options: bool | None = None,
        help_option_names: list[str] | None = None,
        token_normalize_func: t.Callable[[str], str] | None = None,
        color: bool | None = None,
        show_default: bool | None = None,
        allow_abbreviated_options: bool | None = None,
    ) -> None: ...
```

## Examples (illustrative)

```python
@click.command(context_settings={"allow_abbreviated_options": True})
@click.option("--verbose", is_flag=True)
@click.option("--level", type=int, default=0)
def cli(verbose, level):
    click.echo(f"verbose={verbose} level={level}")
```

- `cli --verb` → prints `verbose=True level=0`
- `cli --l=3` → prints `verbose=False level=3`
- `cli --xyz` → exit code 2, output contains `No such option '--xyz'`

If the command also had a `--version` flag, then `cli --ver` would exit with code 2 and output containing:

```
Error: Option '--ver' is ambiguous (--verbose, --version).
```

```python
click.Context(click.Command("cmd")).allow_abbreviated_options  # False
```

## Constraints

- Keep existing behaviour and the public API backward compatible. With the setting off (the default), parsing must be identical to before.
- Do not add dependencies.
- Do not modify existing tests.
- Add a changelog entry to `CHANGES.md`.

# Let a parameter take its default from another parameter (`default_from`)

## Background

CLIs often have a parameter whose sensible default is "whatever another parameter got". For example, `--display-name` should default to `--username`, or `--output` should default to the input path. Today this needs a callback that reads `ctx.params`, which depends on processing order, skips the dependent's type conversion, and makes `--help` misleading. Click should support this directly with a new `default_from` parameter option.

## Requirements

1. `Parameter`, `Option` and `Argument`, and the `click.option` / `click.argument` decorators, must accept a new keyword argument `default_from: str | None = None`. The value is stored in a public attribute `default_from`, which is `None` when the argument is not given.
2. `default_from` names another parameter by its **parameter name** (`Parameter.name`, e.g. `"src"` or `"all_"`), not by a flag such as `"--src"`.
3. Passing both `default` (any value, including `None`, `0` or a callable) and `default_from` must raise `TypeError` when the parameter is constructed, with the message `Parameter '<name>' cannot use both 'default' and 'default_from'.` (`<name>` is the parameter's name, e.g. `dst`).
4. If the dependent parameter gets no value from the command line, its environment variable (including `auto_envvar_prefix`), or the default map, it must take the **processed** value of the named source parameter. "Processed" means after the source's own type conversion and callback, from wherever the source got its value: command line, env var, default map, its default, a prompt, or the winning option of a feature-switch group. The copied value must then go through the dependent's own type conversion and callback, just like a default value. `ctx.get_parameter_source()` must report `ParameterSource.DEFAULT` for it. A default-map entry for the dependent always wins, even when it is `None`, and is reported as `DEFAULT_MAP`. A callable in the default map is called as usual.
5. The copied value is not treated as a callable, and it does not trigger flag shorthands. For example, copying `True` into a non-boolean flag that has a `flag_value` gives `"True"` after conversion by the dependent's type, not the `flag_value`. Copying into a boolean flag or a `count=True` option gives the copied value. A `count=True` option that uses `default_from` gets no implicit `0` default: its `to_info_dict()["default"]` is `None`, and it is `None` when the source has no value. Count options without `default_from` keep their `0` default.
6. How the name is found: Click first looks for a parameter with that name on the dependent's own command. If there is none, it checks the parent contexts' commands, from nearest to farthest, and uses the first command that declares the name. The nearest declaration wins even if its value is unset; Click must not fall back further. This must also work for subcommands of chained groups. A parameter with `expose_value=False` can be a source.
7. Click must always process a source on the same command before the parameters that copy from it. This holds for its type conversion, callback, prompt and value, even when the source is declared later or the dependent comes first on the command line. Apart from that, the existing order is kept: eager parameters with no such dependency still come first, and unrelated parameters keep their relative order. The public `iter_params_for_processing` must return parameters in this order.
8. If a `default_from` name matches no parameter on the command or any parent command, Click must raise `TypeError` when the context is created (`make_context` / argument parsing), including with `--help` or `resilient_parsing=True`. It must not raise when the command is declared. The message is: `Parameter '<name>' has default_from='<ref>', but no parameter named '<ref>' exists on the command or its parent commands.` This also applies to a subcommand's own `make_context` called without a parent context.
9. A cycle of `default_from` links among a command's parameters must raise `TypeError` when the context is created, even if values were given on the command line, with the message `Parameter '<P>' has a circular 'default_from' dependency: <chain>.` `<P>` is the member of the cycle that comes first in processing order. `<chain>` starts at `<P>`, follows the `default_from` links, and ends with `<P>` again, joined by ` -> `. Examples: `a -> b -> a`, `a -> a`, `a -> c -> b -> a`. Each step appears once, even when several options share a name. A source shared by several dependents is not a cycle.
10. If the source's processed value is `None` or an empty tuple, the dependent is treated as having no value. It gets its normal missing value (`None`, `()` for `multiple`, `False` for a boolean flag), or Click raises the usual `Missing option '--dst'.` / `Missing argument 'DST'.` error if it is required.
11. An `Argument` with `default_from` is not required unless `required=True` is passed explicitly, so its usage shows `[DST]`. Arguments without `default_from` keep their existing required detection.
12. Help output: when defaults are shown (`show_default=True` on the option, or the context's `show_default`), and the default comes from `default_from`, help must show `[default: (same as <src>)]`. `<src>` is the source's option name with the longest prefix (`--src` rather than `-s`) for an option, or its human-readable name/metavar (e.g. `USERNAME`) for an argument. This also works for parent and unexposed sources. It combines with other extras as usual, e.g. `[default: (same as --src); required]`. A string `show_default` overrides it. If the default map has a value for the dependent, that value is shown instead (a callable shows `(dynamic)` and must not be called while rendering help). Nothing is shown when defaults are not shown.
13. Prompts: a prompting dependent must offer the copied value as its prompt default, e.g. `Display name [alice]: `. A boolean-flag prompt shows `[Y/n]` when `True` was copied and `[y/N]` when the source is unset. A prompting source is asked before its dependents.
14. Error messages: if a `BadParameter` (but not a missing-parameter error) is raised while converting or validating a **copied** value, either by the type or by the callback, and the error has no explicit `param_hint`, the message must name the source: `Invalid value for '<dependent hint>' (copied from '<src>'): <message>`. Here `<dependent hint>` is the dependent's usual error hint (e.g. `--dst`, `[DST]`) and `<src>` is named as in rule 12. Errors on values from the command line, the env var or the default map, and errors on the source itself, are unchanged. An explicit `param_hint` is kept as-is. Errors still exit with code 2.
15. With `resilient_parsing=True`, an invalid copied value must not raise. The dependent becomes `None`.

## Interface

```python
class Parameter:
    default_from: str | None
    def __init__(self, param_decls=None, type=None, required=False, default=UNSET,
                 callback=None, nargs=None, multiple=False, metavar=None,
                 expose_value=True, is_eager=False, envvar=None,
                 shell_complete=None, deprecated=False, help=None,
                 default_from: str | None = None) -> None: ...
```

`Option(...)`, `Argument(...)`, `click.option(...)` and `click.argument(...)` accept and forward `default_from=` as a keyword argument.

## Examples (illustrative)

```python
@click.command()
@click.option("--dst", type=int, default_from="src", show_default=True)
@click.option("-s", "--src")
def cli(dst, src):
    click.echo(repr(dst))
```
- `cli --src 42` prints `42`, and `dst`'s source is `DEFAULT`.
- `cli --src 42 --dst 7` prints `7`, and the source is `COMMANDLINE`.
- `cli` prints `None`.
- `cli --src abc` exits 2 with `Error: Invalid value for '--dst' (copied from '--src'): 'abc' is not a valid integer.`
- `cli --help` contains `[default: (same as --src)]`.

A subcommand can default to a group option:
```python
@click.group()
@click.option("--src")
def grp(src): ...

@grp.command()
@click.option("--dst", default_from="src")
def sub(dst): click.echo(dst)
```
`grp --src a sub` prints `a`.

`click.Option(["--dst"], default="x", default_from="src")` raises `TypeError: Parameter 'dst' cannot use both 'default' and 'default_from'.`

## Constraints

- Keep existing behaviour and the public API backward compatible for parameters that do not use `default_from`.
- Do not add dependencies.
- Do not modify existing tests.

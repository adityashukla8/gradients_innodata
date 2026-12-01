# Support a dotenv-style `env_file` as a fallback source for environment variables

## Background

Many CLI tools built with Click read configuration from environment variables, through explicit `envvar=` names or through names built from `auto_envvar_prefix`. Users often keep these variables in a `.env` file, so today they have to source the file in their shell or load it themselves before calling the CLI. Click should accept the path of such a file as a context setting and use its values whenever a variable is missing from the real environment.

## Requirements

1. `click.Context.__init__` must accept a new keyword parameter `env_file`, added after `show_default` as the last parameter. It defaults to `None` and accepts a `str`, an `os.PathLike[str]`, or `None`. The value must be stored on the public attribute `Context.env_file`. A plain `click.Context(cmd)` must have `ctx.env_file is None`.
2. Because it is a normal context parameter, `env_file` must work both through `context_settings={"env_file": ...}` on a command or group and as an extra keyword to `Command.main` (and so to `CliRunner.invoke(cli, args, env_file=...)`).
3. Inheritance: if `env_file` is `None` and the context has a parent, the context must use the parent's `env_file` value. A sub-command that sets its own `env_file` (for example, through its own `context_settings`) must override the inherited one for its own lookups.
4. Lookup semantics: every place where Click reads a parameter's environment variable must check `os.environ` first. Only if the variable is **absent** from `os.environ` may it fall back to the value parsed from the context's `env_file`. This covers:
   - explicit `envvar` on options **and** arguments, given as one string or as a list of names (the first non-empty value wins, as today);
   - option names built from `auto_envvar_prefix` (`{PREFIX}_{NAME}`), including prefixes extended for sub-commands (e.g. `PREFIX_SUB_LEVEL`).
5. A value taken from the file must behave exactly like a real environment variable value:
   - `ctx.get_parameter_source(name)` must report `ParameterSource.ENVIRONMENT`;
   - an empty value counts as unset, just like an empty real variable, so resolution moves on to `default_map` or the default;
   - multi-value splitting must apply in the same way (whitespace splitting for `multiple=True` / `nargs>1`, `os.pathsep` splitting for `click.Path`), and so must flag conversion (e.g. `true` → `True`).
6. Precedence, from highest to lowest: command line > real environment > `env_file` > `default_map` > parameter default.
7. A missing `env_file` must be ignored silently, as if it had no variables.
8. The file must be read lazily and at most once per root invocation. Sub-contexts that inherit the same `env_file` must reuse the values already parsed by their ancestor, so changes made to the file during the invocation (for example, by a group callback) do not affect its sub-commands. A new invocation (a new root context) must read the file again.
9. A malformed file must make the command fail like a usage error. The user sees the command's usage line (e.g. `Usage: cli [OPTIONS]`), then `Error: Invalid line <n> in environment file '<path>'.`, and the exit code is 2.
10. Add a new public function `click.utils.parse_env_file(path)` that takes a `str` or `os.PathLike[str]` and returns a `dict[str, str]`. It must:
    - read the file as UTF-8 and return `{}` if the file does not exist;
    - strip leading and trailing whitespace from each line, and ignore blank lines and lines whose stripped text starts with `#`;
    - remove an optional leading `export ` prefix;
    - split at the first `=`, strip whitespace around the key and the value, and allow the value to contain further `=` characters;
    - remove one pair of matching surrounding quotes (both `"` or both `'`) from a value of at least 2 characters. Whitespace inside the quotes is kept. Mismatched quotes are left unchanged. There is no escape processing or variable expansion, and a `#` inside a value is kept as part of the value;
    - allow empty values (`KEY=` → `""`, `KEY=""` → `""`);
    - use the last value when a key appears more than once;
    - raise `click.UsageError` if a non-blank, non-comment line has no `=` or has an empty key. `format_message()` must return exactly `Invalid line <n> in environment file '<path>'.`, where `<n>` is the 1-based physical line number in the file (blank and comment lines are counted) and `<path>` is the path shown as a filename.

## Interface

```python
# click/core.py
class Context:
    env_file: str | os.PathLike[str] | None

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
        env_file: str | os.PathLike[str] | None = None,
    ) -> None: ...

# click/utils.py
def parse_env_file(path: str | os.PathLike[str]) -> dict[str, str]: ...
```

## Examples (illustrative)

A `.env` file containing:

```
# settings
export APP_NAME="hello world"
APP_EQ=a=b=c
APP_DUP=first
APP_DUP=second
```

```python
click.utils.parse_env_file(".env")
# {'APP_NAME': 'hello world', 'APP_EQ': 'a=b=c', 'APP_DUP': 'second'}
click.utils.parse_env_file("missing.env")
# {}
```

```python
@click.command(context_settings={"env_file": ".env"})
@click.option("--name", envvar="APP_NAME", default="dflt")
@click.pass_context
def cli(ctx, name):
    click.echo(f"{name!r} {ctx.get_parameter_source('name').name}")

CliRunner().invoke(cli, []).output                        # "'hello world' ENVIRONMENT\n"
CliRunner().invoke(cli, [], env={"APP_NAME": "x"}).output  # "'x' ENVIRONMENT\n"
CliRunner().invoke(cli, ["--name", "c"]).output           # "'c' COMMANDLINE\n"
```

A file whose second line is `broken` (no `=`) makes `CliRunner().invoke(cli, [])` exit with code 2, and the output contains `Error: Invalid line 2 in environment file '<path>'.`

## Constraints

- Keep existing behaviour and the public API backward compatible. Without `env_file`, environment lookups must behave exactly as before.
- Do not add new dependencies (do not use `python-dotenv` or similar).
- Do not modify existing tests.

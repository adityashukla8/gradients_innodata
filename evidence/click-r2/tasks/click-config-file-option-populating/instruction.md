# Add `click.config_option`: populate defaults from a JSON/TOML config file

## Background

Many CLIs let users keep their usual settings in a configuration file instead of repeating flags every time. Click already supports `Context.default_map`, but every application has to write its own code to load a file into it, handle nested subcommands, and report errors. This task adds a built-in `config_option` decorator. It adds a `--config PATH` option that reads a JSON or TOML file and uses its contents as parameter defaults. Values given on the command line or through environment variables still take precedence.

## Requirements

1. Add a public decorator `click.config_option`, defined in `click.decorators` and re-exported from `click`. Like `click.version_option`, it adds an `Option` to a command or group.
2. Option declaration: if no `param_decls` are given, the option is `--config`, so its parameter name is `config`. Custom declarations such as `config_option("--settings", "-s")` must work. Extra `**kwargs` are passed on to `click.option`. By default the option:
   - is eager, so the file is applied before any other parameter is processed, even if it is declared after them;
   - is not passed to the command callback (`expose_value=False`);
   - takes a file path, with `FILE` as the help metavar (`--config FILE`);
   - has the help text `Read default values from a configuration file.`
   
   As with any option, its own value can come from an `envvar` or from `auto_envvar_prefix` (for example `APP_CONFIG`). In that case its parameter source is `ENVIRONMENT`.
3. File format: if a `loader` callable is given, it is called with the path string and its return value is used. Otherwise, a path ending in `.toml` (case-insensitive) is parsed with `tomllib`. Any other path, whatever its extension, is parsed as JSON.
4. Section selection: `section` is a dotted key such as `"tool.app"`. It selects a nested table of the loaded data. If any part of the section is missing, the result is an empty mapping and no defaults change.
5. The loaded data (after section selection) is deep merged into `ctx.default_map` for the context of the command that declares the option:
   - an existing `default_map`, for example one from `context_settings`, is kept;
   - on conflict, values from the file win;
   - nested mappings are merged recursively;
   - a mapping from the file replaces an existing value at the same key that is not a mapping;
   - the original `default_map` object passed in must not be modified.
   
   Values from the file become defaults. They are converted by the parameter's type, are reported as `ParameterSource.DEFAULT_MAP`, and are shown as the default when the option prompts. Command-line and environment-variable values still win. Nested tables reach subcommands through the existing nesting of `default_map`: `{"sub": {"n": 1}}` sets the default of `n` in subcommand `sub`.
6. Before merging, the data is checked against the command tree:
   - Keys whose value is `null`/`None` are dropped first. They do not override existing `default_map` entries and do not count as unknown or duplicate keys.
   - For keys with non-mapping values, `-` is replaced with `_`, so `dry-run` sets `dry_run`. Keys with mapping values, such as subcommand names like `sync-db`, are kept verbatim.
   - If two keys end up with the same name at the same level, this is an error.
   - If a key names a subcommand of a group, and the group has no parameter with that name, its value must be a mapping. If the group does have a parameter with that name, a scalar value sets that parameter.
   - Subcommand tables are checked the same way, recursively, against that subcommand.
   - With `strict=True`, every key must name a parameter of the command, or a subcommand of a group. Hidden options and arguments count as parameters. This check applies recursively to subcommand tables. Mapping-valued keys that are neither a parameter nor a subcommand are rejected. With `strict=False`, unknown keys are accepted and kept.
   - Validation runs against the command that declares the option. For example, a strict option on a subcommand rejects keys that belong only to the parent group.
7. `default`: a path to use when the option is not given. If a default file does not exist, it is silently ignored unless `required=True`. If the user gives a path explicitly, on the command line or through an environment variable, that path must exist. If an explicit path is given, the default file is not loaded.
8. `required=True`: if there is no value and no default, the standard `Missing option '--config'.` error is raised. If a default file is missing, the "does not exist" error is raised.
9. `multiple=True` (passed through kwargs): the option can be given several times. Files are loaded and merged in the order given, so the last file wins. An environment-variable value is split on `os.pathsep`. `default` may be a sequence of paths. Each missing default file is skipped individually, unless `required=True`. Giving no value loads nothing.
10. Every file that is actually loaded is appended, as given (a `str`), to the tuple `ctx.meta["click.config_files"]`. The meta dict is shared by the whole context tree, so files loaded by a parent's config option and then by a subcommand's config option all appear in order. If no file was loaded, the key is not set.
11. During resilient parsing (`resilient_parsing=True`, as used in shell completion), nothing is loaded and no errors are raised. `default_map` and `meta` are left untouched.
12. Errors are raised as `click.BadParameter` for the option and exit with status 2, so the output looks like `Error: Invalid value for '--config': <message>`. In each message, `<path>` is the path as given, formatted with `repr`:
    - `File '<path>' does not exist.` (missing file)
    - `File '<path>' is a directory.` (path is a directory)
    - `Could not parse '<path>': <reason>`, where `<reason>` is `str()` of the `ValueError` or `OSError` raised by parsing, including errors raised by a custom `loader`
    - `Config must be a mapping.` (the loaded value, the selected section, or a loader result is not a mapping, for example a list, string, number or `null`)
    - `Key '<key>' in '<path>' must be a mapping.`
    - `Duplicate key '<key>' in '<path>'.`
    - `Unknown key '<key>' in '<path>'.`
    
    In these messages, `<key>` is the normalized key, as a dotted path relative to the selected section, for example `sub.n_x`, `grp.leaf.w` or `dry_rn`.

## Interface

```python
def config_option(
    *param_decls: str,
    default: str | os.PathLike[str] | cabc.Sequence[str | os.PathLike[str]] | None = None,
    loader: t.Callable[[str], t.Any] | None = None,
    section: str | None = None,
    required: bool = False,
    strict: bool = False,
    **kwargs: t.Any,
) -> t.Callable[[FC], FC]: ...
```

It is available as `click.config_option`.

## Examples

These examples are illustrative.

```python
@click.group()
@click.config_option()
@click.option("--verbose", type=int, default=0)
def cli(verbose): click.echo(f"verbose={verbose}")

@cli.command()
@click.option("--n", type=int, default=0)
def sub(n): click.echo(f"n={n}")
```

- With `c.json` = `{"verbose": 2, "sub": {"n": 1}}`, running `cli --config c.json sub` prints `verbose=2` and then `n=1`. Running `cli --config c.json sub --n 5` prints `n=5`.
- With `c.json` = `{"sub": 5}`, the command exits with code 2 and prints `Error: Invalid value for '--config': Key 'sub' in 'c.json' must be a mapping.`
- With `config_option(section="tool.app")` and a `pyproject.toml` containing `[tool.app]\nname = "pp"`, the `name` parameter defaults to `"pp"`.
- With `config_option(multiple=True)` and `--config one.json --config two.json`, values from `two.json` win, and `ctx.meta["click.config_files"] == ("one.json", "two.json")`.

## Constraints

- Existing behaviour and the public API must stay backward compatible.
- Do not add new dependencies. Use `json` and `tomllib` from the standard library. TOML support may require Python 3.11 or later.
- Do not modify existing tests.

"""Tests for ``click.config_option``.

``config_option`` adds an eager ``--config PATH`` option. The file is parsed
as TOML when it ends in ``.toml`` and as JSON otherwise (or with a custom
``loader``), an optional dotted ``section`` is selected, and the result is
deep merged into ``Context.default_map``. Values then arrive with
``ParameterSource.DEFAULT_MAP`` while command line and envvar values still
win. A missing ``default`` file is silently ignored; a missing explicit file,
a parse error, or a non-mapping value is a usage error with exit code 2.

Before merging, the data is prepared against the command tree: ``null``
values are dropped, scalar keys have ``-`` normalized to ``_`` while
subcommand tables keep their names, keys colliding after normalization are
an error, subcommand keys must hold a mapping, and ``strict=True`` rejects
unknown keys recursively. With ``multiple=True`` several files are merged in
order (last wins). Every loaded file is recorded, in order, in the tuple
``ctx.meta["click.config_files"]`` shared by the whole context tree.
"""

import contextlib
import json
import os

import pytest

import click


@contextlib.contextmanager
def _chdir(path):
    old = os.getcwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(old)


def _write(path, data):
    path.write_text(data if isinstance(data, str) else json.dumps(data))
    return str(path)


def _make_cli(**config_kwargs):
    @click.command()
    @click.config_option(**config_kwargs)
    @click.option("--name", default="default-name")
    @click.option("--count", type=int, default=0)
    @click.pass_context
    def cli(ctx, name, count):
        click.echo(f"name={name} count={count}")
        click.echo(f"source={ctx.get_parameter_source('name').name}")

    return cli


# --- Values from the file become defaults with source DEFAULT_MAP -----------


def test_config_value_used_with_default_map_source(runner, tmp_path):
    path = _write(tmp_path / "c.json", {"name": "x"})
    result = runner.invoke(_make_cli(), ["--config", path])
    assert result.exit_code == 0, result.output
    assert "name=x count=0" in result.output
    assert "source=DEFAULT_MAP" in result.output


def test_command_line_wins_over_config(runner, tmp_path):
    path = _write(tmp_path / "c.json", {"name": "x"})
    result = runner.invoke(_make_cli(), ["--name", "y", "--config", path])
    assert result.exit_code == 0, result.output
    assert "name=y" in result.output
    assert "source=COMMANDLINE" in result.output


def test_envvar_wins_over_config(runner, tmp_path):
    @click.command()
    @click.config_option()
    @click.option("--name", envvar="APP_NAME", default="d")
    @click.pass_context
    def cli(ctx, name):
        click.echo(f"{name} {ctx.get_parameter_source('name').name}")

    path = _write(tmp_path / "c.json", {"name": "x"})
    result = runner.invoke(cli, ["--config", path], env={"APP_NAME": "env"})
    assert result.exit_code == 0, result.output
    assert result.output == "env ENVIRONMENT\n"


def test_config_value_is_converted_by_param_type(runner, tmp_path):
    path = _write(tmp_path / "c.json", {"count": "7"})
    result = runner.invoke(_make_cli(), ["--config", path])
    assert result.exit_code == 0, result.output
    assert "count=7" in result.output


def test_no_config_given_uses_normal_defaults(runner):
    result = runner.invoke(_make_cli(), [])
    assert result.exit_code == 0, result.output
    assert "name=default-name count=0" in result.output
    assert "source=DEFAULT" in result.output


def test_config_option_not_exposed_and_custom_name(runner, tmp_path):
    @click.command()
    @click.config_option("--settings", "-s")
    @click.option("--name")
    def cli(**kwargs):
        click.echo(sorted(kwargs))
        click.echo(kwargs["name"])

    path = _write(tmp_path / "c.json", {"name": "x"})
    result = runner.invoke(cli, ["-s", path])
    assert result.exit_code == 0, result.output
    assert result.output == "['name']\nx\n"


def test_help_lists_config_option(runner):
    result = runner.invoke(_make_cli(), ["--help"])
    assert result.exit_code == 0
    assert "--config FILE" in result.output
    assert "Read default values from a configuration file." in result.output


def test_config_is_eager_even_when_declared_after_options(runner, tmp_path):
    @click.command()
    @click.option("--name", default="d")
    @click.config_option()
    def cli(name):
        click.echo(name)

    path = _write(tmp_path / "c.json", {"name": "x"})
    result = runner.invoke(cli, ["--config", path])
    assert result.exit_code == 0, result.output
    assert result.output == "x\n"


# --- File format: .toml uses tomllib, everything else JSON, loader overrides --


def test_toml_file(runner, tmp_path):
    pytest.importorskip("tomllib")
    path = _write(tmp_path / "c.toml", 'name = "t"\ncount = 3\n')
    result = runner.invoke(_make_cli(), ["--config", path])
    assert result.exit_code == 0, result.output
    assert "name=t count=3" in result.output


@pytest.mark.parametrize("filename", ["c.json", "c.cfg", "config", "c.yaml"])
def test_non_toml_extensions_parsed_as_json(runner, tmp_path, filename):
    path = _write(tmp_path / filename, {"name": "j"})
    result = runner.invoke(_make_cli(), ["--config", path])
    assert result.exit_code == 0, result.output
    assert "name=j" in result.output


def test_toml_content_in_json_file_is_parse_error(runner, tmp_path):
    path = _write(tmp_path / "c.json", 'name = "t"\n')
    result = runner.invoke(_make_cli(), ["--config", path])
    assert result.exit_code == 2
    assert f"Invalid value for '--config': Could not parse {path!r}: " in (
        result.output
    )


@pytest.mark.parametrize("filename", ["c.json", "c.toml", "c.txt"])
def test_custom_loader_overrides_builtin(runner, tmp_path, filename):
    calls = []

    def loader(path):
        calls.append(path)
        return {"name": "loaded"}

    path = _write(tmp_path / filename, "not parseable by json or toml {{")
    result = runner.invoke(_make_cli(loader=loader), ["--config", path])
    assert result.exit_code == 0, result.output
    assert "name=loaded" in result.output
    assert calls == [path]


@pytest.mark.parametrize("exc", [ValueError("bad stuff"), OSError("bad stuff")])
def test_custom_loader_error_is_parse_error(runner, tmp_path, exc):
    def loader(path):
        raise exc

    path = _write(tmp_path / "c.json", "{}")
    result = runner.invoke(_make_cli(loader=loader), ["--config", path])
    assert result.exit_code == 2
    assert (
        f"Error: Invalid value for '--config': Could not parse {path!r}: bad stuff"
        in result.output
    )


def test_custom_loader_returning_non_mapping(runner, tmp_path):
    path = _write(tmp_path / "c.json", "{}")
    result = runner.invoke(_make_cli(loader=lambda p: [1]), ["--config", path])
    assert result.exit_code == 2
    assert "Invalid value for '--config': Config must be a mapping." in result.output


# --- Nested dicts reach subcommands through default_map nesting --------------


def test_nested_config_reaches_subcommand(runner, tmp_path):
    @click.group()
    @click.config_option()
    @click.option("--verbose", type=int, default=0)
    def cli(verbose):
        click.echo(f"verbose={verbose}")

    @cli.command()
    @click.option("--n", type=int, default=0)
    @click.pass_context
    def sub(ctx, n):
        click.echo(f"n={n} {ctx.get_parameter_source('n').name}")

    @cli.command()
    @click.option("--n", type=int, default=0)
    def other(n):
        click.echo(f"other n={n}")

    path = _write(tmp_path / "c.json", {"verbose": 2, "sub": {"n": 1}})
    result = runner.invoke(cli, ["--config", path, "sub"])
    assert result.exit_code == 0, result.output
    assert result.output == "verbose=2\nn=1 DEFAULT_MAP\n"

    result = runner.invoke(cli, ["--config", path, "other"])
    assert result.exit_code == 0, result.output
    assert result.output == "verbose=2\nother n=0\n"

    result = runner.invoke(cli, ["--config", path, "sub", "--n", "5"])
    assert result.output == "verbose=2\nn=5 COMMANDLINE\n"


def test_config_option_on_subcommand(runner, tmp_path):
    @click.group(context_settings={"default_map": {"sub": {"a": "ctx"}}})
    def cli():
        pass

    @cli.command()
    @click.config_option()
    @click.option("--a")
    @click.option("--b")
    def sub(a, b):
        click.echo(f"{a} {b}")

    path = _write(tmp_path / "c.json", {"b": "file"})
    result = runner.invoke(cli, ["sub", "--config", path])
    assert result.exit_code == 0, result.output
    assert result.output == "ctx file\n"


# --- Deep merge with an existing default_map; file values win ----------------


def test_deep_merge_with_context_settings_default_map(runner, tmp_path):
    existing = {
        "name": "ctx-name",
        "count": 1,
        "sub": {"n": 10, "m": "ctx-m"},
    }

    @click.group(context_settings={"default_map": existing})
    @click.config_option()
    @click.option("--name")
    @click.option("--count", type=int)
    def cli(name, count):
        click.echo(f"name={name} count={count}")

    @cli.command()
    @click.option("--n", type=int)
    @click.option("--m")
    def sub(n, m):
        click.echo(f"n={n} m={m}")

    path = _write(tmp_path / "c.json", {"name": "file-name", "sub": {"n": 20}})
    result = runner.invoke(cli, ["--config", path, "sub"])
    assert result.exit_code == 0, result.output
    assert result.output == "name=file-name count=1\nn=20 m=ctx-m\n"

    # The context_settings default_map is not modified by the merge.
    assert existing == {"name": "ctx-name", "count": 1, "sub": {"n": 10, "m": "ctx-m"}}
    result = runner.invoke(cli, ["sub"])
    assert result.exit_code == 0, result.output
    assert result.output == "name=ctx-name count=1\nn=10 m=ctx-m\n"


def test_file_mapping_replaces_non_mapping_existing_value(runner, tmp_path):
    @click.group(context_settings={"default_map": {"sub": None}})
    @click.config_option()
    def cli():
        pass

    @cli.command()
    @click.option("--n", type=int, default=0)
    def sub(n):
        click.echo(n)

    path = _write(tmp_path / "c.json", {"sub": {"n": 4}})
    result = runner.invoke(cli, ["--config", path, "sub"])
    assert result.exit_code == 0, result.output
    assert result.output == "4\n"


# --- section selects a dotted sub-table; missing section is empty ------------


def test_section_selects_dotted_subtable(runner, tmp_path):
    path = _write(
        tmp_path / "c.json",
        {"name": "top", "tool": {"app": {"name": "sec"}, "other": {"name": "o"}}},
    )
    result = runner.invoke(_make_cli(section="tool.app"), ["--config", path])
    assert result.exit_code == 0, result.output
    assert "name=sec" in result.output
    assert "source=DEFAULT_MAP" in result.output


def test_section_in_toml(runner, tmp_path):
    pytest.importorskip("tomllib")
    path = _write(tmp_path / "pyproject.toml", '[tool.app]\nname = "pp"\ncount = 9\n')
    result = runner.invoke(_make_cli(section="tool.app"), ["--config", path])
    assert result.exit_code == 0, result.output
    assert "name=pp count=9" in result.output


@pytest.mark.parametrize(
    "data", [{}, {"tool": {}}, {"tool": {"other": {"name": "o"}}}, {"name": "top"}]
)
def test_missing_section_is_empty(runner, tmp_path, data):
    path = _write(tmp_path / "c.json", data)
    result = runner.invoke(_make_cli(section="tool.app"), ["--config", path])
    assert result.exit_code == 0, result.output
    assert "name=default-name" in result.output
    assert "source=DEFAULT\n" in result.output


def test_section_that_is_not_mapping_is_error(runner, tmp_path):
    path = _write(tmp_path / "c.json", {"tool": {"app": "oops"}})
    result = runner.invoke(_make_cli(section="tool.app"), ["--config", path])
    assert result.exit_code == 2
    assert "Invalid value for '--config': Config must be a mapping." in result.output


# --- Error paths: missing file, parse error, non-mapping (exit code 2) -------


def test_missing_file_error(runner, tmp_path):
    with _chdir(tmp_path):
        result = runner.invoke(_make_cli(), ["--config", "c.json"])
    assert result.exit_code == 2
    assert (
        "Error: Invalid value for '--config': File 'c.json' does not exist."
        in result.output
    )


def test_directory_is_error(runner, tmp_path):
    result = runner.invoke(_make_cli(), ["--config", str(tmp_path)])
    assert result.exit_code == 2
    assert f"Invalid value for '--config': File {str(tmp_path)!r} is a directory." in (
        result.output
    )


def test_json_parse_error(runner, tmp_path):
    with _chdir(tmp_path):
        with open("c.json", "w") as f:
            f.write("{not json")

        result = runner.invoke(_make_cli(), ["--config", "c.json"])
    assert result.exit_code == 2
    expected = "Error: Invalid value for '--config': Could not parse 'c.json': "
    assert expected in result.output
    reason = result.output.split(expected, 1)[1].strip()
    try:
        json.loads("{not json")
    except ValueError as e:
        assert reason == str(e)


def test_toml_parse_error(runner, tmp_path):
    tomllib = pytest.importorskip("tomllib")
    with _chdir(tmp_path):
        with open("c.toml", "w") as f:
            f.write("name = = 1\n")

        result = runner.invoke(_make_cli(), ["--config", "c.toml"])
    assert result.exit_code == 2
    expected = "Error: Invalid value for '--config': Could not parse 'c.toml': "
    assert expected in result.output
    reason = result.output.split(expected, 1)[1].strip()
    try:
        tomllib.loads("name = = 1\n")
    except ValueError as e:
        assert reason == str(e)


@pytest.mark.parametrize("content", ["[1, 2]", '"text"', "3", "null"])
def test_top_level_not_mapping(runner, tmp_path, content):
    path = _write(tmp_path / "c.json", content)
    result = runner.invoke(_make_cli(), ["--config", path])
    assert result.exit_code == 2
    assert (
        "Error: Invalid value for '--config': Config must be a mapping."
        in result.output
    )


# --- default file: loaded only if it exists; required ------------------------


def test_default_file_loaded_when_present(runner, tmp_path):
    with _chdir(tmp_path):
        with open("app.json", "w") as f:
            json.dump({"name": "from-default"}, f)

        result = runner.invoke(_make_cli(default="app.json"), [])
    assert result.exit_code == 0, result.output
    assert "name=from-default" in result.output
    assert "source=DEFAULT_MAP" in result.output


def test_missing_default_file_ignored(runner, tmp_path):
    with _chdir(tmp_path):
        result = runner.invoke(_make_cli(default="app.json"), [])
    assert result.exit_code == 0, result.output
    assert "name=default-name" in result.output


def test_explicit_config_overrides_default_file(runner, tmp_path):
    with _chdir(tmp_path):
        with open("app.json", "w") as f:
            json.dump({"name": "from-default", "count": 5}, f)
        with open("other.json", "w") as f:
            json.dump({"name": "explicit"}, f)

        result = runner.invoke(_make_cli(default="app.json"), ["--config", "other.json"])
    assert result.exit_code == 0, result.output
    assert "name=explicit count=0" in result.output


def test_explicit_missing_file_errors_even_with_default(runner, tmp_path):
    with _chdir(tmp_path):
        with open("app.json", "w") as f:
            json.dump({"name": "from-default"}, f)

        result = runner.invoke(_make_cli(default="app.json"), ["--config", "nope.json"])
    assert result.exit_code == 2
    assert "File 'nope.json' does not exist." in result.output


def test_required_without_value(runner):
    result = runner.invoke(_make_cli(required=True), [])
    assert result.exit_code == 2
    assert "Error: Missing option '--config'." in result.output


def test_required_with_missing_default_file(runner, tmp_path):
    with _chdir(tmp_path):
        result = runner.invoke(_make_cli(default="app.json", required=True), [])
    assert result.exit_code == 2
    assert (
        "Error: Invalid value for '--config': File 'app.json' does not exist."
        in result.output
    )


def test_required_with_existing_default_file(runner, tmp_path):
    with _chdir(tmp_path):
        with open("app.json", "w") as f:
            json.dump({"name": "req"}, f)

        result = runner.invoke(_make_cli(default="app.json", required=True), [])
    assert result.exit_code == 0, result.output
    assert "name=req" in result.output


# --- Interaction: resilient parsing (shell completion) skips loading ---------


def test_resilient_parsing_does_not_load_or_fail(tmp_path):
    cli = _make_cli()
    missing = str(tmp_path / "missing.json")
    ctx = cli.make_context("cli", ["--config", missing], resilient_parsing=True)
    assert ctx.default_map is None
    assert "click.config_files" not in ctx.meta


def test_resilient_parsing_does_not_validate_strict(tmp_path):
    cli = _make_cli(strict=True)
    path = _write(tmp_path / "c.json", {"unknown": 1})
    ctx = cli.make_context("cli", ["--config", path], resilient_parsing=True)
    assert ctx.default_map is None


# --- Interaction: prompting still happens, with the config value as default --


def test_prompt_uses_config_value_as_prompt_default(runner, tmp_path):
    @click.command()
    @click.config_option()
    @click.option("--name", prompt=True)
    def cli(name):
        click.echo(f"got={name}")

    path = _write(tmp_path / "c.json", {"name": "cfg"})
    result = runner.invoke(cli, ["--config", path], input="\n")
    assert result.exit_code == 0, result.output
    assert "Name [cfg]: " in result.output
    assert "got=cfg" in result.output


# --- Interaction: the config option itself honours auto_envvar_prefix -------


def test_config_path_from_auto_envvar(runner, tmp_path):
    @click.command(context_settings={"auto_envvar_prefix": "APP"})
    @click.config_option()
    @click.option("--name", default="d")
    @click.pass_context
    def cli(ctx, name):
        click.echo(f"{name} {ctx.get_parameter_source('config').name}")

    path = _write(tmp_path / "c.json", {"name": "x"})
    result = runner.invoke(cli, [], env={"APP_CONFIG": path})
    assert result.exit_code == 0, result.output
    assert result.output == "x ENVIRONMENT\n"

    missing = str(tmp_path / "nope.json")
    result = runner.invoke(cli, [], env={"APP_CONFIG": missing})
    assert result.exit_code == 2
    assert f"File {missing!r} does not exist." in result.output


# --- Key normalization: '-' becomes '_' for values, tables kept verbatim -----


def test_dashed_keys_set_underscored_params(runner, tmp_path):
    @click.command()
    @click.config_option()
    @click.option("--dry-run", is_flag=True)
    @click.option("--max-items", type=int, default=1)
    @click.pass_context
    def cli(ctx, dry_run, max_items):
        source = ctx.get_parameter_source("dry_run").name
        click.echo(f"{dry_run} {max_items} {source}")

    path = _write(tmp_path / "c.json", {"dry-run": True, "max-items": 5})
    result = runner.invoke(cli, ["--config", path])
    assert result.exit_code == 0, result.output
    assert result.output == "True 5 DEFAULT_MAP\n"


def test_dashed_subcommand_table_kept_verbatim(runner, tmp_path):
    @click.group()
    @click.config_option()
    def cli():
        pass

    @cli.command("sync-db")
    @click.option("--batch-size", type=int, default=1)
    def sync_db(batch_size):
        click.echo(f"batch={batch_size}")

    path = _write(tmp_path / "c.json", {"sync-db": {"batch-size": 50}})
    result = runner.invoke(cli, ["--config", path, "sync-db"])
    assert result.exit_code == 0, result.output
    assert result.output == "batch=50\n"


@pytest.mark.parametrize(
    ("data", "key"),
    [
        ({"dry-run": True, "dry_run": False}, "dry_run"),
        ({"dry_run": True, "dry-run": False}, "dry_run"),
        ({"sub": {"n-x": 1, "n_x": 2}}, "sub.n_x"),
    ],
)
def test_duplicate_keys_after_normalization(runner, tmp_path, data, key):
    @click.group()
    @click.config_option()
    @click.option("--dry-run", is_flag=True)
    def cli(dry_run):
        pass

    @cli.command()
    @click.option("--n-x", type=int)
    def sub(n_x):
        pass

    path = _write(tmp_path / "c.json", data)
    result = runner.invoke(cli, ["--config", path, "sub"])
    assert result.exit_code == 2
    assert (
        f"Error: Invalid value for '--config': Duplicate key {key!r} in {path!r}."
        in result.output
    )


def test_null_and_dashed_duplicate_is_not_conflict(runner, tmp_path):
    @click.command()
    @click.config_option()
    @click.option("--dry-run", is_flag=True)
    def cli(dry_run):
        click.echo(dry_run)

    path = _write(tmp_path / "c.json", {"dry-run": None, "dry_run": True})
    result = runner.invoke(cli, ["--config", path])
    assert result.exit_code == 0, result.output
    assert result.output == "True\n"


# --- null values mean "not configured" -------------------------------------


def test_null_value_keeps_param_default(runner, tmp_path):
    path = _write(tmp_path / "c.json", {"name": None, "count": 3})
    result = runner.invoke(_make_cli(), ["--config", path])
    assert result.exit_code == 0, result.output
    assert "name=default-name count=3" in result.output
    assert "source=DEFAULT\n" in result.output


def test_null_value_does_not_override_existing_default_map(runner, tmp_path):
    @click.group(context_settings={"default_map": {"name": "ctx", "sub": {"n": 7}}})
    @click.config_option()
    @click.option("--name")
    def cli(name):
        click.echo(f"name={name}")

    @cli.command()
    @click.option("--n", type=int, default=0)
    def sub(n):
        click.echo(f"n={n}")

    path = _write(tmp_path / "c.json", {"name": None, "sub": None})
    result = runner.invoke(cli, ["--config", path, "sub"])
    assert result.exit_code == 0, result.output
    assert result.output == "name=ctx\nn=7\n"

    path = _write(tmp_path / "d.json", {"sub": {"n": None}})
    result = runner.invoke(cli, ["--config", path, "sub"])
    assert result.exit_code == 0, result.output
    assert result.output == "name=ctx\nn=7\n"


# --- Subcommand keys must hold a mapping ------------------------------------


def _nested_cli():
    @click.group()
    @click.config_option()
    def cli():
        pass

    @cli.group()
    def grp():
        pass

    @grp.command()
    @click.option("--v")
    def leaf(v):
        click.echo(f"leaf={v}")

    @cli.command()
    @click.option("--n")
    def sub(n):
        click.echo(f"sub={n}")

    return cli


@pytest.mark.parametrize(
    ("data", "key"),
    [
        ({"sub": 5}, "sub"),
        ({"sub": [1, 2]}, "sub"),
        ({"grp": {"leaf": "x"}}, "grp.leaf"),
    ],
)
def test_subcommand_key_must_be_mapping(runner, tmp_path, data, key):
    path = _write(tmp_path / "c.json", data)
    result = runner.invoke(_nested_cli(), ["--config", path, "sub"])
    assert result.exit_code == 2
    assert (
        f"Error: Invalid value for '--config': Key {key!r} in {path!r} must be a"
        " mapping." in result.output
    )


def test_nested_group_tables_reach_leaf(runner, tmp_path):
    path = _write(tmp_path / "c.json", {"grp": {"leaf": {"v": "deep"}}})
    result = runner.invoke(_nested_cli(), ["--config", path, "grp", "leaf"])
    assert result.exit_code == 0, result.output
    assert result.output == "leaf=deep\n"


def test_param_named_like_subcommand_takes_scalar(runner, tmp_path):
    @click.group()
    @click.config_option()
    @click.option("--sub")
    def cli(sub):
        click.echo(f"group sub={sub}")

    @cli.command()
    def sub():
        click.echo("ran")

    path = _write(tmp_path / "c.json", {"sub": "value"})
    result = runner.invoke(cli, ["--config", path, "sub"])
    assert result.exit_code == 0, result.output
    assert result.output == "group sub=value\nran\n"


# --- strict=True rejects unknown keys, recursively --------------------------


@pytest.mark.parametrize(
    ("data", "key"),
    [
        ({"nmae": 1}, "nmae"),
        ({"dry-rn": True}, "dry_rn"),
        ({"nope": {"a": 1}}, "nope"),
        ({"sub": {"m": 1}}, "sub.m"),
        ({"grp": {"leaf": {"w": 1}}}, "grp.leaf.w"),
        ({"grp": {"missing": {}}}, "grp.missing"),
    ],
)
def test_strict_unknown_keys(runner, tmp_path, data, key):
    @click.group()
    @click.config_option(strict=True)
    def cli():
        pass

    @cli.group()
    def grp():
        pass

    @grp.command()
    @click.option("--v")
    def leaf(v):
        pass

    @cli.command()
    @click.option("--n")
    def sub(n):
        pass

    path = _write(tmp_path / "c.json", data)
    result = runner.invoke(cli, ["--config", path, "sub"])
    assert result.exit_code == 2
    assert (
        f"Error: Invalid value for '--config': Unknown key {key!r} in {path!r}."
        in result.output
    )


def test_strict_accepts_known_keys(runner, tmp_path):
    @click.group()
    @click.config_option(strict=True)
    @click.option("--dry-run", is_flag=True)
    @click.option("--secret", hidden=True)
    def cli(dry_run, secret):
        click.echo(f"{dry_run} {secret}")

    @cli.command()
    @click.argument("src", required=False)
    def sub(src):
        click.echo(f"src={src}")

    path = _write(
        tmp_path / "c.json",
        {"dry-run": True, "secret": "s", "sub": {"src": "a"}, "ignored": None},
    )
    result = runner.invoke(cli, ["--config", path, "sub"])
    assert result.exit_code == 0, result.output
    assert result.output == "True s\nsrc=a\n"


def test_non_strict_accepts_unknown_keys(runner, tmp_path):
    path = _write(tmp_path / "c.json", {"nmae": 1, "other": {"x": 1}, "name": "ok"})
    result = runner.invoke(_make_cli(), ["--config", path])
    assert result.exit_code == 0, result.output
    assert "name=ok" in result.output


def test_strict_applies_after_section_selection(runner, tmp_path):
    path = _write(
        tmp_path / "c.json",
        {"unrelated": 1, "tool": {"app": {"name": "s", "typo": 1}}},
    )
    result = runner.invoke(
        _make_cli(strict=True, section="tool.app"), ["--config", path]
    )
    assert result.exit_code == 2
    assert f"Unknown key 'typo' in {path!r}." in result.output


def test_strict_on_subcommand_validates_against_subcommand(runner, tmp_path):
    @click.group()
    @click.option("--top")
    def cli(top):
        pass

    @cli.command()
    @click.config_option(strict=True)
    @click.option("--n")
    def sub(n):
        click.echo(f"n={n}")

    good = _write(tmp_path / "good.json", {"n": "1"})
    result = runner.invoke(cli, ["sub", "--config", good])
    assert result.exit_code == 0, result.output
    assert result.output == "n=1\n"

    bad = _write(tmp_path / "bad.json", {"top": "1"})
    result = runner.invoke(cli, ["sub", "--config", bad])
    assert result.exit_code == 2
    assert f"Unknown key 'top' in {bad!r}." in result.output


# --- multiple=True: files merged in order, last wins ------------------------


def _multi_cli(**kwargs):
    @click.group(invoke_without_command=True)
    @click.config_option(multiple=True, **kwargs)
    @click.option("--name", default="d")
    @click.option("--count", type=int, default=0)
    @click.pass_context
    def cli(ctx, name, count):
        click.echo(f"name={name} count={count}")
        click.echo(f"files={list(ctx.meta.get('click.config_files', ()))}")

    @cli.command()
    @click.option("--a")
    @click.option("--b")
    def sub(a, b):
        click.echo(f"a={a} b={b}")

    return cli


def test_multiple_files_merged_in_order(runner, tmp_path):
    one = _write(tmp_path / "one.json", {"name": "one", "count": 1, "sub": {"a": "1"}})
    two = _write(tmp_path / "two.json", {"name": "two", "sub": {"b": "2"}})
    result = runner.invoke(_multi_cli(), ["--config", one, "--config", two, "sub"])
    assert result.exit_code == 0, result.output
    assert result.output == f"name=two count=1\nfiles={[one, two]}\na=1 b=2\n"


def test_multiple_without_value_loads_nothing(runner):
    result = runner.invoke(_multi_cli(), [])
    assert result.exit_code == 0, result.output
    assert result.output == "name=d count=0\nfiles=[]\n"


def test_multiple_default_files_skip_missing_individually(runner, tmp_path):
    with _chdir(tmp_path):
        _write(tmp_path / "b.json", {"name": "b"})
        _write(tmp_path / "c.json", {"count": 3})
        cli = _multi_cli(default=("a.json", "b.json", "c.json"))
        result = runner.invoke(cli, [])
    assert result.exit_code == 0, result.output
    assert result.output == "name=b count=3\nfiles=['b.json', 'c.json']\n"


def test_multiple_required_with_missing_default_file(runner, tmp_path):
    with _chdir(tmp_path):
        _write(tmp_path / "b.json", {"name": "b"})
        cli = _multi_cli(default=("b.json", "a.json"), required=True)
        result = runner.invoke(cli, [])
    assert result.exit_code == 2
    assert "File 'a.json' does not exist." in result.output


def test_multiple_from_envvar_split_on_pathsep(runner, tmp_path):
    one = _write(tmp_path / "one.json", {"name": "one", "count": 1})
    two = _write(tmp_path / "two.json", {"name": "two"})
    cli = _multi_cli(envvar="APP_CONFIG")
    result = runner.invoke(cli, [], env={"APP_CONFIG": os.pathsep.join([one, two])})
    assert result.exit_code == 0, result.output
    assert result.output == f"name=two count=1\nfiles={[one, two]}\n"


def test_multiple_error_names_failing_file(runner, tmp_path):
    one = _write(tmp_path / "one.json", {"name": "one"})
    two = _write(tmp_path / "two.json", "[1]")
    result = runner.invoke(_multi_cli(), ["--config", one, "--config", two])
    assert result.exit_code == 2
    assert "Config must be a mapping." in result.output


# --- ctx.meta["click.config_files"] records loaded files ---------------------


def test_meta_records_loaded_file(runner, tmp_path):
    @click.command()
    @click.config_option()
    @click.pass_context
    def cli(ctx):
        click.echo(repr(ctx.meta.get("click.config_files", "absent")))

    path = _write(tmp_path / "c.json", {})
    result = runner.invoke(cli, ["--config", path])
    assert result.exit_code == 0, result.output
    assert result.output == f"{(path,)!r}\n"

    result = runner.invoke(cli, [])
    assert result.output == "'absent'\n"


def test_meta_absent_when_default_missing(runner, tmp_path):
    @click.command()
    @click.config_option(default="app.json")
    @click.pass_context
    def cli(ctx):
        click.echo(repr(ctx.meta.get("click.config_files", "absent")))

    with _chdir(tmp_path):
        result = runner.invoke(cli, [])
    assert result.output == "'absent'\n"


def test_meta_shared_across_nested_config_options(runner, tmp_path):
    @click.group()
    @click.config_option()
    def cli():
        pass

    @cli.command()
    @click.config_option("--sub-config")
    @click.option("--n")
    @click.pass_context
    def sub(ctx, n):
        click.echo(f"n={n} files={list(ctx.meta['click.config_files'])}")

    top = _write(tmp_path / "top.json", {"sub": {"n": "top"}})
    inner = _write(tmp_path / "inner.json", {"n": "inner"})
    result = runner.invoke(cli, ["--config", top, "sub", "--sub-config", inner])
    assert result.exit_code == 0, result.output
    assert result.output == f"n=inner files={[top, inner]}\n"

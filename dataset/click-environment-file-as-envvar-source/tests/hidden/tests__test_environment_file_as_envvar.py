"""Tests for the ``env_file`` context setting.

``Context(env_file=...)`` (usually given through ``context_settings`` or as an
extra argument to ``main``) names a dotenv-style ``KEY=value`` file. Parameter
environment variable lookups, both explicit ``envvar`` names and names built
from ``auto_envvar_prefix``, check the real environment first and fall back to
the values parsed from that file with ``click.utils.parse_env_file``.
"""

import os

import pytest

import click
from click.testing import CliRunner

PREFIX = "CLICK_ENVFILE_TEST"


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in list(os.environ):
        if name.startswith(PREFIX):
            monkeypatch.delenv(name)


def write(tmp_path, text, name=".env"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def make_cli(env_file, **option_kwargs):
    option_kwargs.setdefault("envvar", f"{PREFIX}_NAME")

    @click.command(context_settings={"env_file": env_file})
    @click.option("--name", **option_kwargs)
    @click.pass_context
    def cli(ctx, name):
        source = ctx.get_parameter_source("name")
        click.echo(f"{name!r} {source.name}")

    return cli


# ---------------------------------------------------------------------------
# parse_env_file: syntax rules
# ---------------------------------------------------------------------------


def test_parse_env_file_basic_syntax(tmp_path):
    path = write(
        tmp_path,
        "# a comment\n"
        "\n"
        "   \n"
        "PLAIN=value\n"
        "  SPACED  =  spaced value  \n"
        "export EXPORTED=yes\n"
        "DOUBLE=\"double quoted\"\n"
        "SINGLE='single quoted'\n"
        "MIXED=\"not stripped'\n"
        "EQUALS=a=b=c\n"
        "EMPTY=\n"
        "    # indented comment\n"
        "DUP=first\n"
        "DUP=second\n",
    )
    assert click.utils.parse_env_file(path) == {
        "PLAIN": "value",
        "SPACED": "spaced value",
        "EXPORTED": "yes",
        "DOUBLE": "double quoted",
        "SINGLE": "single quoted",
        "MIXED": "\"not stripped'",
        "EQUALS": "a=b=c",
        "EMPTY": "",
        "DUP": "second",
    }


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("KEY=value", "value"),
        ("export KEY=value", "value"),
        ('KEY="  padded  "', "  padded  "),
        ("KEY='with # hash'", "with # hash"),
        ('KEY=""', ""),
        ("KEY=\"'\"", "'"),
    ],
)
def test_parse_env_file_values(tmp_path, line, expected):
    path = write(tmp_path, line + "\n")
    assert click.utils.parse_env_file(str(path)) == {"KEY": expected}


def test_parse_env_file_missing_file_returns_empty(tmp_path):
    assert click.utils.parse_env_file(tmp_path / "does-not-exist.env") == {}


# ---------------------------------------------------------------------------
# Malformed lines raise UsageError
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "lineno"),
    [
        ("NOEQUALS\n", 1),
        ("# comment\nGOOD=1\nBAD LINE\n", 3),
        ("A=1\n=value\n", 2),
    ],
)
def test_parse_env_file_malformed_line(tmp_path, text, lineno):
    path = write(tmp_path, text)

    with pytest.raises(click.UsageError) as exc_info:
        click.utils.parse_env_file(path)

    assert exc_info.value.format_message() == (
        f"Invalid line {lineno} in environment file '{path}'."
    )


def test_malformed_env_file_fails_command(tmp_path):
    path = write(tmp_path, f"{PREFIX}_NAME=ok\nbroken\n")
    result = CliRunner().invoke(make_cli(str(path)), [])
    assert result.exit_code == 2
    assert "Usage: cli [OPTIONS]" in result.output
    assert f"Error: Invalid line 2 in environment file '{path}'." in result.output


# ---------------------------------------------------------------------------
# File values are used for envvar lookups and reported as ENVIRONMENT
# ---------------------------------------------------------------------------


def test_default_env_file_is_none():
    ctx = click.Context(click.Command("cli"))
    assert ctx.env_file is None


def test_explicit_envvar_from_file(tmp_path):
    path = write(tmp_path, f"{PREFIX}_NAME=from-file\n")
    result = CliRunner().invoke(make_cli(str(path)), [])
    assert result.exit_code == 0, result.output
    assert result.output == "'from-file' ENVIRONMENT\n"


def test_env_file_accepts_pathlike(tmp_path):
    path = write(tmp_path, f"{PREFIX}_NAME=pathlike\n")
    result = CliRunner().invoke(make_cli(path), [])
    assert result.output == "'pathlike' ENVIRONMENT\n"


def test_env_file_passed_to_main(tmp_path):
    path = write(tmp_path, f"{PREFIX}_NAME=via-main\n")
    cli = make_cli(None)
    result = CliRunner().invoke(cli, [], env_file=str(path))
    assert result.output == "'via-main' ENVIRONMENT\n"


def test_env_file_with_multiple_envvar_names(tmp_path):
    path = write(tmp_path, f"{PREFIX}_SECOND=second\n")
    cli = make_cli(str(path), envvar=[f"{PREFIX}_FIRST", f"{PREFIX}_SECOND"])
    result = CliRunner().invoke(cli, [])
    assert result.output == "'second' ENVIRONMENT\n"


def test_auto_envvar_prefix_from_file(tmp_path):
    path = write(tmp_path, f"{PREFIX}_SUB_LEVEL=deep\n{PREFIX}_TOP=top\n")

    @click.group(context_settings={"env_file": str(path)})
    @click.option("--top")
    def cli(top):
        click.echo(f"top={top}")

    @cli.command()
    @click.option("--level")
    @click.pass_context
    def sub(ctx, level):
        click.echo(f"level={level} {ctx.get_parameter_source('level').name}")

    result = CliRunner().invoke(cli, ["sub"], auto_envvar_prefix=PREFIX)
    assert result.exit_code == 0, result.output
    assert result.output == "top=top\nlevel=deep ENVIRONMENT\n"


def test_argument_envvar_from_file(tmp_path):
    path = write(tmp_path, f"{PREFIX}_ARG=arg-value\n")

    @click.command(context_settings={"env_file": str(path)})
    @click.argument("value", envvar=f"{PREFIX}_ARG")
    def cli(value):
        click.echo(value)

    result = CliRunner().invoke(cli, [])
    assert result.exit_code == 0, result.output
    assert result.output == "arg-value\n"


def test_empty_file_value_is_treated_as_unset(tmp_path):
    path = write(tmp_path, f"{PREFIX}_NAME=\n")
    result = CliRunner().invoke(make_cli(str(path), default="dflt"), [])
    assert result.output == "'dflt' DEFAULT\n"


# ---------------------------------------------------------------------------
# Precedence: command line > real environment > env file > default_map > default
# ---------------------------------------------------------------------------


def test_real_environment_takes_precedence(tmp_path):
    path = write(tmp_path, f"{PREFIX}_NAME=from-file\n")
    result = CliRunner().invoke(
        make_cli(str(path)), [], env={f"{PREFIX}_NAME": "from-env"}
    )
    assert result.output == "'from-env' ENVIRONMENT\n"


def test_real_auto_envvar_takes_precedence(tmp_path):
    path = write(tmp_path, f"{PREFIX}_NAME=from-file\n")

    @click.command(context_settings={"env_file": str(path)})
    @click.option("--name")
    def cli(name):
        click.echo(name)

    result = CliRunner().invoke(
        cli, [], auto_envvar_prefix=PREFIX, env={f"{PREFIX}_NAME": "from-env"}
    )
    assert result.output == "from-env\n"


def test_command_line_overrides_file(tmp_path):
    path = write(tmp_path, f"{PREFIX}_NAME=from-file\n")
    result = CliRunner().invoke(make_cli(str(path)), ["--name", "cli"])
    assert result.output == "'cli' COMMANDLINE\n"


@pytest.mark.parametrize(
    ("file_text", "expected"),
    [
        (f"{PREFIX}_NAME=from-file\n", "'from-file' ENVIRONMENT\n"),
        ("", "'from-map' DEFAULT_MAP\n"),
    ],
)
def test_file_overrides_default_map_and_default(tmp_path, file_text, expected):
    path = write(tmp_path, file_text)

    @click.command(
        context_settings={"env_file": str(path), "default_map": {"name": "from-map"}}
    )
    @click.option("--name", envvar=f"{PREFIX}_NAME", default="dflt")
    @click.pass_context
    def cli(ctx, name):
        click.echo(f"{name!r} {ctx.get_parameter_source('name').name}")

    assert CliRunner().invoke(cli, []).output == expected


def test_file_overrides_default(tmp_path):
    path = write(tmp_path, f"{PREFIX}_NAME=from-file\n")
    result = CliRunner().invoke(make_cli(str(path), default="dflt"), [])
    assert result.output == "'from-file' ENVIRONMENT\n"


# ---------------------------------------------------------------------------
# Missing file is ignored
# ---------------------------------------------------------------------------


def test_missing_file_is_ignored(tmp_path):
    cli = make_cli(str(tmp_path / "missing.env"), default="dflt")
    result = CliRunner().invoke(cli, [])
    assert result.exit_code == 0, result.output
    assert result.output == "'dflt' DEFAULT\n"


# ---------------------------------------------------------------------------
# Inheritance by sub-contexts and reading at most once per root context
# ---------------------------------------------------------------------------


def test_env_file_inherited_by_sub_context(tmp_path):
    path = write(tmp_path, f"{PREFIX}_SUB=inherited\n")

    @click.group(context_settings={"env_file": str(path)})
    def cli():
        pass

    @cli.command()
    @click.option("--value", envvar=f"{PREFIX}_SUB")
    @click.pass_context
    def sub(ctx, value):
        click.echo(f"{ctx.env_file} {value}")

    result = CliRunner().invoke(cli, ["sub"])
    assert result.exit_code == 0, result.output
    assert result.output == f"{path} inherited\n"


def test_sub_context_can_override_env_file(tmp_path):
    root_path = write(tmp_path, f"{PREFIX}_SUB=root\n", name="root.env")
    sub_path = write(tmp_path, f"{PREFIX}_SUB=sub\n", name="sub.env")

    @click.group(context_settings={"env_file": str(root_path)})
    def cli():
        pass

    @cli.command(context_settings={"env_file": str(sub_path)})
    @click.option("--value", envvar=f"{PREFIX}_SUB")
    def sub(value):
        click.echo(value)

    assert CliRunner().invoke(cli, ["sub"]).output == "sub\n"


def test_env_file_read_once_per_root_context(tmp_path):
    path = write(tmp_path, f"{PREFIX}_A=a1\n{PREFIX}_B=b1\n")

    @click.group(context_settings={"env_file": str(path)})
    @click.option("--a", envvar=f"{PREFIX}_A")
    def cli(a):
        click.echo(f"a={a}")
        # Changing the file after it was read has no effect on sub-commands
        # of the same invocation.
        path.write_text(f"{PREFIX}_A=a2\n{PREFIX}_B=b2\n", encoding="utf-8")

    @cli.command()
    @click.option("--b", envvar=f"{PREFIX}_B")
    def sub(b):
        click.echo(f"b={b}")

    result = CliRunner().invoke(cli, ["sub"])
    assert result.exit_code == 0, result.output
    assert result.output == "a=a1\nb=b1\n"

    # A new invocation creates a new root context and reads the file again.
    result = CliRunner().invoke(cli, ["sub"])
    assert result.output == "a=a2\nb=b2\n"


# ---------------------------------------------------------------------------
# Multi-value options split file values like real environment variables
# ---------------------------------------------------------------------------


def test_multiple_option_splits_file_value(tmp_path):
    path = write(tmp_path, f'{PREFIX}_ITEMS="x y  z"\n')

    @click.command(context_settings={"env_file": str(path)})
    @click.option("--item", multiple=True, envvar=f"{PREFIX}_ITEMS")
    def cli(item):
        click.echo(repr(item))

    assert CliRunner().invoke(cli, []).output == "('x', 'y', 'z')\n"


def test_nargs_option_splits_file_value(tmp_path):
    path = write(tmp_path, f"{PREFIX}_POINT=1 2\n")

    @click.command(context_settings={"env_file": str(path)})
    @click.option("--point", nargs=2, type=int, envvar=f"{PREFIX}_POINT")
    def cli(point):
        click.echo(repr(point))

    assert CliRunner().invoke(cli, []).output == "(1, 2)\n"


def test_path_multiple_splits_with_os_pathsep(tmp_path):
    path = write(tmp_path, f"{PREFIX}_PATHS=a{os.pathsep}b\n")

    @click.command(context_settings={"env_file": str(path)})
    @click.option("--p", multiple=True, type=click.Path(), envvar=f"{PREFIX}_PATHS")
    def cli(p):
        click.echo(repr(p))

    assert CliRunner().invoke(cli, []).output == "('a', 'b')\n"


def test_flag_from_file(tmp_path):
    path = write(tmp_path, f"{PREFIX}_FLAG=true\n")

    @click.command(context_settings={"env_file": str(path)})
    @click.option("--flag/--no-flag", envvar=f"{PREFIX}_FLAG")
    def cli(flag):
        click.echo(repr(flag))

    assert CliRunner().invoke(cli, []).output == "True\n"

"""Tests for defaults derived from another parameter (``default_from``).

A parameter declared with ``default_from="<name>"`` takes the processed value
of the parameter called ``<name>`` when it receives no value from the command
line, its environment variable or the default map. The copied value goes
through the dependent parameter's own type conversion and callback, its source
is reported as ``ParameterSource.DEFAULT``, and the source parameter is always
processed first. Unknown names and cycles raise ``TypeError`` when the context
is made, ``default`` and ``default_from`` are mutually exclusive, a ``None`` or
empty source value makes the dependent parameter missing, and ``show_default``
renders ``(same as --src)``.

The name is looked up on the command first, then on the nearest parent command
that declares it, so a subcommand can default to a group's option. A source may
use ``expose_value=False``. When a copied value fails conversion or
validation, the error names the source:
``Invalid value for '--dst' (copied from '--src'): ...``.
"""

import pytest

import click
from click.testing import CliRunner


def _report(**names):
    """Echo each parameter value with its source."""
    ctx = click.get_current_context()
    for name, value in names.items():
        source = ctx.get_parameter_source(name)
        click.echo(f"{name}={value!r} {source.name if source else None}")


# --- Public attribute and its default ---------------------------------------


def test_default_from_attribute_defaults_to_none():
    assert click.Option(["--a"]).default_from is None
    assert click.Argument(["a"]).default_from is None


def test_default_from_attribute_is_stored():
    assert click.Option(["--dst"], default_from="src").default_from == "src"
    assert click.Argument(["dst"], default_from="src").default_from == "src"


def test_decorators_accept_default_from():
    @click.command()
    @click.option("--dst", default_from="src")
    @click.argument("other", default_from="src")
    @click.option("--src")
    def cli(dst, other, src):
        pass

    by_name = {p.name: p for p in cli.params}
    assert by_name["dst"].default_from == "src"
    assert by_name["other"].default_from == "src"
    assert by_name["src"].default_from is None


# --- Value is copied from the source and reported as DEFAULT -----------------


def test_value_copied_from_source():
    @click.command()
    @click.option("--src")
    @click.option("--dst", default_from="src")
    def cli(src, dst):
        _report(src=src, dst=dst)

    result = CliRunner().invoke(cli, ["--src", "a.txt"])
    assert result.exit_code == 0, result.output
    assert result.output == "src='a.txt' COMMANDLINE\ndst='a.txt' DEFAULT\n"


def test_parameter_source_is_default_via_make_context():
    @click.command()
    @click.option("--src")
    @click.option("--dst", default_from="src")
    def cli(src, dst):
        pass

    ctx = cli.make_context("cli", ["--src", "a.txt"])
    assert ctx.params["dst"] == "a.txt"
    assert ctx.get_parameter_source("dst") is click.core.ParameterSource.DEFAULT


@pytest.mark.parametrize(
    ("src_kwargs", "env", "default_map", "expected"),
    [
        ({"default": "from-default"}, {}, None, "from-default"),
        ({"envvar": "SRC_VAR"}, {"SRC_VAR": "from-env"}, None, "from-env"),
        ({}, {}, {"src": "from-map"}, "from-map"),
    ],
)
def test_source_value_from_any_source_is_copied(src_kwargs, env, default_map, expected):
    @click.command()
    @click.option("--src", **src_kwargs)
    @click.option("--dst", default_from="src")
    def cli(src, dst):
        _report(dst=dst)

    result = CliRunner().invoke(cli, [], env=env, default_map=default_map)
    assert result.exit_code == 0, result.output
    assert result.output == f"dst={expected!r} DEFAULT\n"


def test_chained_default_from():
    @click.command()
    @click.option("--c", default_from="b")
    @click.option("--b", default_from="a")
    @click.option("--a")
    def cli(a, b, c):
        click.echo(f"{a} {b} {c}")

    result = CliRunner().invoke(cli, ["--a", "x"])
    assert result.exit_code == 0, result.output
    assert result.output == "x x x\n"

    result = CliRunner().invoke(cli, ["--a", "x", "--b", "y"])
    assert result.output == "x y y\n"


def test_argument_with_default_from():
    @click.command()
    @click.argument("src")
    @click.argument("dst", default_from="src")
    def cli(src, dst):
        _report(dst=dst)

    result = CliRunner().invoke(cli, ["a.txt"])
    assert result.exit_code == 0, result.output
    assert result.output == "dst='a.txt' DEFAULT\n"

    result = CliRunner().invoke(cli, ["a.txt", "b.txt"])
    assert result.output == "dst='b.txt' COMMANDLINE\n"


def test_option_derived_from_argument():
    @click.command()
    @click.argument("username")
    @click.option("--display-name", default_from="username")
    def cli(username, display_name):
        click.echo(display_name)

    result = CliRunner().invoke(cli, ["alice"])
    assert result.exit_code == 0, result.output
    assert result.output == "alice\n"


# --- Copied value goes through the dependent's type and callback -------------


def test_copied_value_is_type_converted():
    @click.command()
    @click.option("--src")
    @click.option("--dst", type=int, default_from="src")
    def cli(src, dst):
        click.echo(f"{src!r} {dst!r}")

    result = CliRunner().invoke(cli, ["--src", "42"])
    assert result.exit_code == 0, result.output
    assert result.output == "'42' 42\n"


def test_copied_value_failing_conversion_is_usage_error():
    @click.command()
    @click.option("--src")
    @click.option("--dst", type=int, default_from="src")
    def cli(src, dst):
        pass

    result = CliRunner().invoke(cli, ["--src", "abc"])
    assert result.exit_code == 2
    assert "Invalid value for '--dst'" in result.output


def test_copied_value_passes_through_callback():
    seen = []

    def upper(ctx, param, value):
        seen.append(value)
        return value.upper() if value is not None else value

    @click.command()
    @click.option("--username")
    @click.option("--display-name", default_from="username", callback=upper)
    def cli(username, display_name):
        click.echo(f"{username} {display_name}")

    result = CliRunner().invoke(cli, ["--username", "bob"])
    assert result.exit_code == 0, result.output
    assert result.output == "bob BOB\n"
    assert seen == ["bob"]


def test_source_callback_result_is_what_is_copied():
    @click.command()
    @click.option("--src", callback=lambda c, p, v: f"<{v}>")
    @click.option("--dst", default_from="src")
    def cli(src, dst):
        click.echo(dst)

    result = CliRunner().invoke(cli, ["--src", "v"])
    assert result.output == "<v>\n"


def test_copied_into_count_option():
    @click.command()
    @click.option("--level", type=int)
    @click.option("-v", "--verbose", count=True, default_from="level")
    def cli(level, verbose):
        click.echo(repr(verbose))

    assert CliRunner().invoke(cli, ["--level", "3"]).output == "3\n"
    assert CliRunner().invoke(cli, ["-vv"]).output == "2\n"


def test_copied_into_bool_flag():
    @click.command()
    @click.option("--all", "all_", is_flag=True)
    @click.option("--force", is_flag=True, default_from="all_")
    def cli(all_, force):
        click.echo(f"{all_} {force}")

    assert CliRunner().invoke(cli, ["--all"]).output == "True True\n"
    assert CliRunner().invoke(cli, ["--force"]).output == "False True\n"
    assert CliRunner().invoke(cli, []).output == "False False\n"


def test_count_option_with_default_from_has_no_implicit_zero():
    opt = click.Option(["-v", "--verbose"], count=True, default_from="level")
    assert opt.to_info_dict()["default"] is None

    @click.command()
    @click.option("--level", type=int)
    @click.option("-v", "--verbose", count=True, default_from="level")
    def cli(level, verbose):
        click.echo(repr(verbose))

    assert CliRunner().invoke(cli, []).output == "None\n"

    # Next to it, a count option without ``default_from`` keeps its 0 default.
    @click.command()
    @click.option("--level", type=int)
    @click.option("-q", "--quiet", count=True)
    @click.option("-v", "--verbose", count=True, default_from="level")
    def cli2(level, quiet, verbose):
        click.echo(f"{quiet!r} {verbose!r}")

    assert click.Option(["-q"], count=True).to_info_dict()["default"] == 0
    assert CliRunner().invoke(cli2, []).output == "0 None\n"


def test_copied_true_into_non_bool_flag_is_not_replaced_by_flag_value():
    @click.command()
    @click.option("--all", "all_", is_flag=True)
    @click.option("--mode", flag_value="fast", default_from="all_")
    def cli(all_, mode):
        click.echo(repr(mode))

    # The copied value is converted by the dependent's type (str), it is not
    # treated as the ``default=True`` shorthand for ``flag_value``.
    assert CliRunner().invoke(cli, ["--all"]).output == "'True'\n"
    assert CliRunner().invoke(cli, ["--mode"]).output == "'fast'\n"


# --- Command line, envvar and default_map take precedence -------------------


@pytest.mark.parametrize(
    ("args", "env", "default_map", "expected", "source"),
    [
        (["--src", "a", "--dst", "b"], {}, None, "b", "COMMANDLINE"),
        (["--src", "a"], {"DST_VAR": "env"}, None, "env", "ENVIRONMENT"),
        (["--src", "a"], {}, {"dst": "map"}, "map", "DEFAULT_MAP"),
        (["--src", "a"], {}, {"dst": None}, None, "DEFAULT_MAP"),
        (["--src", "a"], {}, {"other": "x"}, "a", "DEFAULT"),
    ],
)
def test_explicit_sources_take_precedence(args, env, default_map, expected, source):
    @click.command()
    @click.option("--src")
    @click.option("--dst", envvar="DST_VAR", default_from="src")
    def cli(src, dst):
        _report(dst=dst)

    result = CliRunner().invoke(cli, args, env=env, default_map=default_map)
    assert result.exit_code == 0, result.output
    assert result.output == f"dst={expected!r} {source}\n"


def test_auto_envvar_prefix_takes_precedence():
    @click.command()
    @click.option("--src")
    @click.option("--dst", default_from="src")
    def cli(src, dst):
        _report(dst=dst)

    result = CliRunner().invoke(
        cli, ["--src", "a"], env={"APP_DST": "env"}, auto_envvar_prefix="APP"
    )
    assert result.output == "dst='env' ENVIRONMENT\n"


# --- default and default_from are mutually exclusive ------------------------


@pytest.mark.parametrize("default", ["x", None, 0, lambda: "x"])
@pytest.mark.parametrize("cls", [click.Option, click.Argument])
def test_default_with_default_from_raises(cls, default):
    decl = "--dst" if cls is click.Option else "dst"

    with pytest.raises(TypeError) as excinfo:
        cls([decl], default=default, default_from="src")

    assert str(excinfo.value) == (
        "Parameter 'dst' cannot use both 'default' and 'default_from'."
    )


def test_default_with_default_from_raises_in_decorator():
    with pytest.raises(TypeError, match="cannot use both 'default' and"):

        @click.command()
        @click.option("--dst", default="x", default_from="src")
        @click.option("--src")
        def cli(dst, src):
            pass


# --- Processing order follows the dependency --------------------------------


def test_source_declared_later_is_processed_first():
    order = []

    def record(ctx, param, value):
        order.append(param.name)
        return value

    @click.command()
    @click.option("--dst", type=int, default_from="src", callback=record)
    @click.option("--src", callback=record)
    def cli(dst, src):
        click.echo(repr(dst))

    result = CliRunner().invoke(cli, ["--src", "7"])
    assert result.exit_code == 0, result.output
    assert result.output == "7\n"
    assert order == ["src", "dst"]


def test_source_processed_first_even_if_dependent_given_first():
    order = []

    def record(ctx, param, value):
        order.append(param.name)
        return value

    @click.command()
    @click.option("--dst", default_from="src", callback=record)
    @click.option("--src", callback=record)
    def cli(dst, src):
        pass

    result = CliRunner().invoke(cli, ["--dst", "b", "--src", "a"])
    assert result.exit_code == 0, result.output
    assert order == ["src", "dst"]


def test_unrelated_order_is_preserved():
    order = []

    def record(ctx, param, value):
        order.append(param.name)
        return value

    @click.command()
    @click.option("--first", callback=record)
    @click.option("--dst", default_from="src", callback=record)
    @click.option("--middle", callback=record)
    @click.option("--src", callback=record)
    def cli(**kwargs):
        pass

    result = CliRunner().invoke(cli, [])
    assert result.exit_code == 0, result.output
    assert order.index("src") < order.index("dst")
    assert order.index("first") < order.index("middle")


def test_eager_parameters_without_dependency_still_first():
    order = []

    def record(ctx, param, value):
        order.append(param.name)
        return value

    @click.command()
    @click.option("--dst", default_from="src", callback=record)
    @click.option("--src", callback=record)
    @click.option("--eager", is_eager=True, callback=record)
    def cli(**kwargs):
        pass

    CliRunner().invoke(cli, [])
    assert order == ["eager", "src", "dst"]


# --- Unknown names and cycles raise TypeError when the context is made -------


def test_unknown_name_raises_on_make_context():
    @click.command()
    @click.option("--dst", default_from="nope")
    def cli(dst):
        pass

    with pytest.raises(TypeError) as excinfo:
        cli.make_context("cli", [])

    assert str(excinfo.value) == (
        "Parameter 'dst' has default_from='nope', but no parameter named 'nope'"
        " exists on the command or its parent commands."
    )


def test_name_must_be_parameter_name_not_option_flag():
    @click.command()
    @click.option("--src")
    @click.option("--dst", default_from="--src")
    def cli(src, dst):
        pass

    with pytest.raises(TypeError, match="no parameter named '--src'"):
        cli.make_context("cli", [])


def test_unknown_name_in_subcommand_raises_when_invoked():
    @click.group()
    @click.option("--src")
    def grp(src):
        pass

    @grp.command()
    @click.option("--dst", default_from="nope")
    def sub(dst):
        pass

    result = CliRunner().invoke(grp, ["--src", "a", "sub"])
    assert isinstance(result.exception, TypeError)
    assert str(result.exception) == (
        "Parameter 'dst' has default_from='nope', but no parameter named 'nope'"
        " exists on the command or its parent commands."
    )


def test_cycle_raises_on_make_context():
    @click.command()
    @click.option("--a", default_from="b")
    @click.option("--b", default_from="a")
    def cli(a, b):
        pass

    with pytest.raises(TypeError) as excinfo:
        cli.make_context("cli", ["--a", "1", "--b", "2"])

    assert str(excinfo.value) == (
        "Parameter 'a' has a circular 'default_from' dependency: a -> b -> a."
    )


def test_self_reference_is_a_cycle():
    @click.command()
    @click.option("--a", default_from="a")
    def cli(a):
        pass

    with pytest.raises(TypeError) as excinfo:
        cli.make_context("cli", [])

    assert str(excinfo.value) == (
        "Parameter 'a' has a circular 'default_from' dependency: a -> a."
    )


def test_longer_cycle_names_parameters():
    @click.command()
    @click.option("--x")
    @click.option("--a", default_from="c")
    @click.option("--b", default_from="a")
    @click.option("--c", default_from="b")
    def cli(**kwargs):
        pass

    with pytest.raises(TypeError, match="circular 'default_from' dependency") as e:
        cli.make_context("cli", [])

    assert "a -> c -> b -> a" in str(e.value)


def test_cycle_through_parameters_sharing_a_name():
    # Two feature-switch options share the name "mode". Only one of them closes
    # the cycle, and the error lists each step of the cycle once.
    @click.command()
    @click.option("--a", default_from="mode")
    @click.option("--fast", "mode", flag_value="fast", default_from="x")
    @click.option("--slow", "mode", flag_value="slow", default_from="a")
    @click.option("--x")
    def cli(**kwargs):
        pass

    with pytest.raises(TypeError) as excinfo:
        cli.make_context("cli", [])

    assert str(excinfo.value) == (
        "Parameter 'a' has a circular 'default_from' dependency: a -> mode -> a."
    )


def test_shared_source_without_cycle_is_accepted():
    @click.command()
    @click.option("--b", default_from="src")
    @click.option("--a", default_from="src")
    @click.option("--c", default_from="a")
    @click.option("--src")
    def cli(a, b, c, src):
        click.echo(f"{a} {b} {c} {src}")

    result = CliRunner().invoke(cli, ["--src", "s"])
    assert result.exit_code == 0, result.output
    assert result.output == "s s s s\n"


@pytest.mark.parametrize("extra", [{"resilient_parsing": True}, {}])
def test_errors_are_raised_even_with_help_or_resilient_parsing(extra):
    @click.command()
    @click.option("--dst", default_from="nope")
    def cli(dst):
        pass

    with pytest.raises(TypeError, match="no parameter named 'nope'"):
        cli.make_context("cli", ["--help"] if not extra else [], **extra)


def test_errors_are_not_raised_at_declaration():
    @click.command()
    @click.option("--a", default_from="b")
    @click.option("--b", default_from="a")
    def cli(a, b):
        pass

    assert {p.name for p in cli.params} == {"a", "b"}


# --- None or unset source makes the dependent missing -----------------------


def test_unset_source_gives_none():
    @click.command()
    @click.option("--src")
    @click.option("--dst", default_from="src")
    def cli(src, dst):
        _report(dst=dst)

    result = CliRunner().invoke(cli, [])
    assert result.exit_code == 0, result.output
    assert result.output == "dst=None DEFAULT\n"


def test_source_callback_returning_none_gives_none():
    @click.command()
    @click.option("--src", callback=lambda c, p, v: None)
    @click.option("--dst", default_from="src")
    def cli(src, dst):
        click.echo(repr(dst))

    assert CliRunner().invoke(cli, ["--src", "a"]).output == "None\n"


def test_unset_source_with_required_option_raises_missing():
    @click.command()
    @click.option("--src")
    @click.option("--dst", required=True, default_from="src")
    def cli(src, dst):
        click.echo(dst)

    result = CliRunner().invoke(cli, [])
    assert result.exit_code == 2
    assert "Missing option '--dst'." in result.output

    result = CliRunner().invoke(cli, ["--src", "a"])
    assert result.exit_code == 0, result.output
    assert result.output == "a\n"


def test_unset_source_with_required_argument_raises_missing():
    @click.command()
    @click.option("--src")
    @click.argument("dst", required=True, default_from="src")
    def cli(src, dst):
        click.echo(dst)

    result = CliRunner().invoke(cli, [])
    assert result.exit_code == 2
    assert "Missing argument 'DST'." in result.output

    assert CliRunner().invoke(cli, ["--src", "a"]).output == "a\n"


def test_argument_with_default_from_is_optional_by_default():
    arg = click.Argument(["dst"], default_from="src")
    assert arg.required is False

    @click.command()
    @click.option("--src")
    @click.argument("dst", default_from="src")
    def cli(src, dst):
        click.echo(repr(dst))

    result = CliRunner().invoke(cli, [])
    assert result.exit_code == 0, result.output
    assert result.output == "None\n"

    result = CliRunner().invoke(cli, ["--help"])
    assert "Usage: cli [OPTIONS] [DST]" in result.output


def test_empty_multiple_source_is_missing():
    @click.command()
    @click.option("--src", multiple=True)
    @click.option("--dst", default_from="src", required=True)
    def cli(src, dst):
        pass

    result = CliRunner().invoke(cli, [])
    assert result.exit_code == 2
    assert "Missing option '--dst'." in result.output


def test_multiple_source_copied_into_multiple_dependent():
    @click.command()
    @click.option("--src", multiple=True)
    @click.option("--dst", multiple=True, type=int, default_from="src")
    def cli(src, dst):
        click.echo(repr(dst))

    result = CliRunner().invoke(cli, ["--src", "1", "--src", "2"])
    assert result.output == "(1, 2)\n"
    assert CliRunner().invoke(cli, []).output == "()\n"


def test_argument_required_detection_is_unchanged_without_default_from():
    assert click.Argument(["src"]).required is True
    assert click.Argument(["src"], default="x").required is False
    assert click.Argument(["src"], default_from="other", required=True).required


# --- Help output with show_default -------------------------------------------


def test_show_default_renders_same_as_source():
    @click.command()
    @click.option("--src")
    @click.option("--dst", default_from="src", show_default=True)
    def cli(src, dst):
        pass

    result = CliRunner().invoke(cli, ["--help"])
    assert "[default: (same as --src)]" in result.output


def test_show_default_uses_long_option_name():
    @click.command()
    @click.option("-s", "--src")
    @click.option("--dst", default_from="src", show_default=True)
    def cli(src, dst):
        pass

    result = CliRunner().invoke(cli, ["--help"])
    assert "[default: (same as --src)]" in result.output


def test_show_default_names_argument_by_metavar():
    @click.command()
    @click.argument("username")
    @click.option("--display-name", default_from="username", show_default=True)
    def cli(username, display_name):
        pass

    result = CliRunner().invoke(cli, ["--help"])
    assert "[default: (same as USERNAME)]" in result.output


def test_context_show_default_renders_same_as_source():
    @click.command(context_settings={"show_default": True})
    @click.option("--src")
    @click.option("--dst", default_from="src")
    def cli(src, dst):
        pass

    result = CliRunner().invoke(cli, ["--help"])
    assert "[default: (same as --src)]" in result.output


def test_no_show_default_hides_same_as():
    @click.command()
    @click.option("--src")
    @click.option("--dst", default_from="src")
    def cli(src, dst):
        pass

    result = CliRunner().invoke(cli, ["--help"])
    assert "same as" not in result.output


def test_show_default_string_overrides_same_as():
    @click.command()
    @click.option("--src")
    @click.option("--dst", default_from="src", show_default="the source")
    def cli(src, dst):
        pass

    result = CliRunner().invoke(cli, ["--help"])
    assert "[default: (the source)]" in result.output
    assert "same as" not in result.output


def test_show_default_with_default_map_shows_map_value():
    @click.command()
    @click.option("--src")
    @click.option("--dst", default_from="src", show_default=True)
    def cli(src, dst):
        pass

    result = CliRunner().invoke(cli, ["--help"], default_map={"dst": "mapped"})
    assert "[default: mapped]" in result.output
    assert "same as" not in result.output


def test_show_default_combined_with_required():
    @click.command()
    @click.option("--src")
    @click.option("--dst", default_from="src", show_default=True, required=True)
    def cli(src, dst):
        pass

    result = CliRunner().invoke(cli, ["--help"])
    assert "[default: (same as --src); required]" in result.output


def test_help_does_not_call_default_map_callable():
    calls = []

    def mapped():
        calls.append(1)
        return "mapped"

    @click.command()
    @click.option("--src")
    @click.option("--dst", default_from="src", show_default=True)
    def cli(src, dst):
        click.echo(dst)

    result = CliRunner().invoke(cli, ["--help"], default_map={"dst": mapped})
    assert result.exit_code == 0, result.output
    assert "[default: (dynamic)]" in result.output
    assert calls == []

    result = CliRunner().invoke(cli, ["--src", "a"], default_map={"dst": mapped})
    assert result.output == "mapped\n"
    assert calls == [1]


# --- Interaction with prompts -------------------------------------------------


def test_prompt_offers_copied_value_as_default():
    @click.command()
    @click.option("--username")
    @click.option("--display-name", default_from="username", prompt=True)
    def cli(username, display_name):
        _report(display_name=display_name)

    result = CliRunner().invoke(cli, ["--username", "alice"], input="\n")
    assert result.exit_code == 0, result.output
    assert "Display name [alice]: " in result.output
    assert "display_name='alice' PROMPT" in result.output

    result = CliRunner().invoke(cli, ["--username", "alice"], input="Al\n")
    assert "display_name='Al' PROMPT" in result.output


def test_bool_flag_prompt_with_unset_source_defaults_to_no():
    @click.command()
    @click.option("--all", "all_", is_flag=True, default=None)
    @click.option("--force", is_flag=True, default_from="all_", prompt=True)
    def cli(all_, force):
        click.echo(f"force={force!r}")

    result = CliRunner().invoke(cli, [], input="\n")
    assert result.exit_code == 0, result.output
    assert "Force [y/N]: " in result.output
    assert "force=False" in result.output

    result = CliRunner().invoke(cli, ["--all"], input="\n")
    assert "Force [Y/n]: " in result.output
    assert "force=True" in result.output


# --- Interaction with groups --------------------------------------------------


def test_default_from_in_subcommand():
    @click.group()
    @click.option("--src")
    def grp(src):
        pass

    @grp.command()
    @click.option("--dst", default_from="src")
    @click.option("--src")
    def sub(dst, src):
        click.echo(f"{src} {dst}")

    result = CliRunner().invoke(grp, ["sub", "--src", "a"])
    assert result.exit_code == 0, result.output
    assert result.output == "a a\n"


def test_prompted_source_is_asked_first_and_copied():
    @click.command()
    @click.option("--display-name", default_from="username", prompt=True)
    @click.option("--username", prompt=True)
    def cli(display_name, username):
        _report(username=username, display_name=display_name)

    result = CliRunner().invoke(cli, [], input="alice\n\n")
    assert result.exit_code == 0, result.output
    assert result.output.index("Username: ") < result.output.index(
        "Display name [alice]: "
    )
    assert "username='alice' PROMPT\ndisplay_name='alice' PROMPT\n" in result.output


def test_feature_switch_source_copies_winning_value():
    @click.command()
    @click.option("--target", default_from="mode")
    @click.option("--fast", "mode", flag_value="fast", default=True)
    @click.option("--slow", "mode", flag_value="slow")
    def cli(target, mode):
        click.echo(f"{mode} {target}")

    assert CliRunner().invoke(cli, []).output == "fast fast\n"
    assert CliRunner().invoke(cli, ["--slow"]).output == "slow slow\n"


# --- Names resolve through parent commands -----------------------------------


def test_subcommand_copies_parent_parameter():
    @click.group()
    @click.option("-s", "--src", callback=lambda c, p, v: v and v.upper())
    def grp(src):
        pass

    @grp.command()
    @click.option("--dst", default_from="src")
    def sub(dst):
        _report(dst=dst)

    result = CliRunner().invoke(grp, ["--src", "a", "sub"])
    assert result.exit_code == 0, result.output
    assert result.output == "dst='A' DEFAULT\n"

    result = CliRunner().invoke(grp, ["--src", "a", "sub", "--dst", "b"])
    assert result.output == "dst='b' COMMANDLINE\n"


def test_parent_source_unset_makes_dependent_missing():
    @click.group()
    @click.option("--src")
    def grp(src):
        pass

    @grp.command()
    @click.option("--dst", default_from="src")
    @click.option("--req", default_from="src", required=True)
    def sub(dst, req):
        click.echo(f"{dst} {req}")

    result = CliRunner().invoke(grp, ["sub"])
    assert result.exit_code == 2
    assert "Missing option '--req'." in result.output

    result = CliRunner().invoke(grp, ["sub", "--req", "r"])
    assert result.exit_code == 0, result.output
    assert result.output == "None r\n"


def test_nearest_parent_wins():
    @click.group()
    @click.option("--src")
    def top(src):
        pass

    @top.group()
    @click.option("--src")
    def mid(src):
        pass

    @mid.command()
    @click.option("--dst", default_from="src")
    def leaf(dst):
        click.echo(repr(dst))

    result = CliRunner().invoke(top, ["--src", "top", "mid", "--src", "mid", "leaf"])
    assert result.output == "'mid'\n"

    # The nearest declaration wins even if its value is unset; the grandparent
    # is not consulted.
    result = CliRunner().invoke(top, ["--src", "top", "mid", "leaf"])
    assert result.output == "None\n"


def test_grandparent_parameter_is_reachable():
    @click.group()
    @click.option("--src")
    def top(src):
        pass

    @top.group()
    def mid():
        pass

    @mid.command()
    @click.option("--dst", default_from="src")
    def leaf(dst):
        click.echo(dst)

    result = CliRunner().invoke(top, ["--src", "top", "mid", "leaf"])
    assert result.exit_code == 0, result.output
    assert result.output == "top\n"


def test_local_parameter_shadows_parent():
    @click.group()
    @click.option("--src")
    def grp(src):
        pass

    @grp.command()
    @click.option("--dst", default_from="src")
    @click.option("--src")
    def sub(dst, src):
        click.echo(repr(dst))

    assert CliRunner().invoke(grp, ["--src", "p", "sub", "--src", "l"]).output == (
        "'l'\n"
    )
    # The local parameter exists but is unset: no fallback to the parent.
    assert CliRunner().invoke(grp, ["--src", "p", "sub"]).output == "None\n"


def test_chained_subcommands_copy_group_parameter():
    @click.group(chain=True)
    @click.option("--src")
    def grp(src):
        pass

    @grp.command()
    @click.option("--dst", default_from="src")
    def one(dst):
        click.echo(f"one {dst}")

    @grp.command()
    @click.argument("dst", default_from="src")
    def two(dst):
        click.echo(f"two {dst}")

    result = CliRunner().invoke(grp, ["--src", "x", "one", "one", "--dst", "y", "two"])
    assert result.exit_code == 0, result.output
    assert result.output == "one x\none y\ntwo x\n"


def test_parent_source_in_subcommand_help():
    @click.group()
    @click.option("-s", "--src")
    def grp(src):
        pass

    @grp.command()
    @click.option("--dst", default_from="src", show_default=True)
    def sub(dst):
        pass

    result = CliRunner().invoke(grp, ["sub", "--help"])
    assert result.exit_code == 0, result.output
    assert "[default: (same as --src)]" in result.output


def test_subcommand_context_without_parent_raises():
    @click.group()
    @click.option("--src")
    def grp(src):
        pass

    @grp.command()
    @click.option("--dst", default_from="src")
    def sub(dst):
        pass

    with pytest.raises(TypeError, match="no parameter named 'src' exists"):
        sub.make_context("sub", [])


# --- Sources with expose_value=False -----------------------------------------


def test_unexposed_source_is_copied():
    @click.command()
    @click.option("--src", expose_value=False, callback=lambda c, p, v: v and v * 2)
    @click.option("--dst", default_from="src", type=int)
    def cli(**kwargs):
        click.echo(repr(kwargs))

    result = CliRunner().invoke(cli, ["--src", "5"])
    assert result.exit_code == 0, result.output
    assert result.output == "{'dst': 55}\n"


def test_unexposed_source_unset_gives_none():
    @click.command()
    @click.option("--src", expose_value=False)
    @click.option("--dst", default_from="src")
    def cli(dst):
        click.echo(repr(dst))

    assert CliRunner().invoke(cli, []).output == "None\n"


def test_unexposed_source_from_envvar_declared_later():
    order = []

    def record(ctx, param, value):
        order.append(param.name)
        return value

    @click.command()
    @click.option("--dst", default_from="src", callback=record)
    @click.option("--src", expose_value=False, envvar="SRC_VAR", callback=record)
    def cli(dst):
        click.echo(dst)

    result = CliRunner().invoke(cli, [], env={"SRC_VAR": "env"})
    assert result.exit_code == 0, result.output
    assert result.output == "env\n"
    assert order == ["src", "dst"]


def test_unexposed_source_in_parent():
    @click.group()
    @click.option("--src", expose_value=False)
    def grp():
        pass

    @grp.command()
    @click.option("--dst", default_from="src")
    def sub(dst):
        click.echo(dst)

    assert CliRunner().invoke(grp, ["--src", "a", "sub"]).output == "a\n"


def test_unexposed_source_help_and_cycle():
    @click.command()
    @click.option("--src", expose_value=False)
    @click.option("--dst", default_from="src", show_default=True)
    def cli(dst):
        pass

    result = CliRunner().invoke(cli, ["--help"])
    assert "[default: (same as --src)]" in result.output

    @click.command()
    @click.option("--a", expose_value=False, default_from="b")
    @click.option("--b", default_from="a")
    def loop(b):
        pass

    with pytest.raises(TypeError, match="circular 'default_from' dependency"):
        loop.make_context("loop", [])


# --- Errors on a copied value name the source --------------------------------


def test_conversion_error_names_source():
    @click.command()
    @click.option("-s", "--src")
    @click.option("--dst", type=int, default_from="src")
    def cli(src, dst):
        pass

    result = CliRunner().invoke(cli, ["--src", "abc"])
    assert result.exit_code == 2
    assert (
        "Error: Invalid value for '--dst' (copied from '--src'):"
        " 'abc' is not a valid integer.\n"
    ) in result.output


def test_conversion_error_names_argument_source_and_dependent():
    @click.command()
    @click.argument("src")
    @click.option("--dst", type=click.Choice(["a", "b"]), default_from="src")
    def cli(src, dst):
        pass

    result = CliRunner().invoke(cli, ["z"])
    assert result.exit_code == 2
    assert "Error: Invalid value for '--dst' (copied from 'SRC'): " in result.output

    @click.command()
    @click.option("--src")
    @click.argument("dst", type=int, default_from="src")
    def cli2(src, dst):
        pass

    result = CliRunner().invoke(cli2, ["--src", "x"])
    assert (
        "Error: Invalid value for '[DST]' (copied from '--src'):"
        " 'x' is not a valid integer.\n"
    ) in result.output


def test_callback_error_names_source():
    def check(ctx, param, value):
        if value is not None and len(value) > 3:
            raise click.BadParameter("too long")
        return value

    @click.command()
    @click.option("--username")
    @click.option("--display-name", default_from="username", callback=check)
    def cli(username, display_name):
        pass

    result = CliRunner().invoke(cli, ["--username", "alice"])
    assert result.exit_code == 2
    assert (
        "Error: Invalid value for '--display-name' (copied from '--username'):"
        " too long\n"
    ) in result.output

    result = CliRunner().invoke(cli, ["--display-name", "alice"])
    assert "Error: Invalid value for '--display-name': too long\n" in result.output


def test_callback_error_with_explicit_hint_is_kept():
    def check(ctx, param, value):
        raise click.BadParameter("nope", param_hint="'custom'")

    @click.command()
    @click.option("--src")
    @click.option("--dst", default_from="src", callback=check)
    def cli(src, dst):
        pass

    result = CliRunner().invoke(cli, ["--src", "a"])
    assert "Error: Invalid value for 'custom': nope\n" in result.output


@pytest.mark.parametrize(
    ("args", "default_map", "expected"),
    [
        (["--src", "1", "--dst", "x"], None, "Invalid value for '--dst': 'x'"),
        (["--src", "1"], {"dst": "y"}, "Invalid value for '--dst': 'y'"),
        (["--src", "z", "--dst", "1"], None, "Invalid value for '--src': 'z'"),
    ],
)
def test_errors_not_from_copied_value_are_unchanged(args, default_map, expected):
    @click.command()
    @click.option("--src", type=int)
    @click.option("--dst", type=int, default_from="src")
    def cli(src, dst):
        pass

    result = CliRunner().invoke(cli, args, default_map=default_map)
    assert result.exit_code == 2
    assert expected in result.output
    assert "copied from" not in result.output


def test_conversion_error_names_parent_source():
    @click.group()
    @click.option("-s", "--src")
    def grp(src):
        pass

    @grp.command()
    @click.option("--dst", type=int, default_from="src")
    def sub(dst):
        pass

    result = CliRunner().invoke(grp, ["--src", "abc", "sub"])
    assert result.exit_code == 2
    assert (
        "Error: Invalid value for '--dst' (copied from '--src'):"
        " 'abc' is not a valid integer.\n"
    ) in result.output


def test_bad_copied_value_is_ignored_with_resilient_parsing():
    @click.command()
    @click.option("--src")
    @click.option("--dst", type=int, default_from="src")
    def cli(src, dst):
        pass

    ctx = cli.make_context("cli", ["--src", "abc"], resilient_parsing=True)
    assert ctx.params == {"src": "abc", "dst": None}

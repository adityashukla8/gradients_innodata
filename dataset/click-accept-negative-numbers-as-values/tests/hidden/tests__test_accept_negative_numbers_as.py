"""Tests for the ``allow_negative_numbers`` context setting.

When ``Context.allow_negative_numbers`` is enabled (it defaults to
``False``), command line tokens that look like negative numbers (``-5``,
``-0.5``, ``-.5``, ``-1e-3``) are treated as positional arguments or option
values instead of unknown short options. If the command declares an option
whose name itself looks like a negative number (such as ``-1``), the
handling is disabled for that command and the declared option wins. The
setting is inherited by child contexts and can be overridden per command
through ``context_settings`` or the ``Command.allow_negative_numbers`` class
attribute. ``--`` keeps working as before.

Further rules covered here: when a declared number-like option disables the
handling, unknown number-like tokens produce an explanatory error; shell
completion treats negative numbers consistently with the parser; a negative
number where a subcommand name is expected is reported as an unknown
command; and options with an optional value only consume negative numbers
while the handling is active.
"""

import pytest

import click

ON = {"allow_negative_numbers": True}


def _two_ints(**kwargs):
    @click.command(**kwargs)
    @click.argument("a", type=int)
    @click.argument("b", type=int)
    def cli(a, b):
        click.echo(f"a={a!r} b={b!r}")

    return cli


# --- Default: the setting is off and the old behaviour is unchanged ---------


def test_default_is_false():
    cli = _two_ints()
    ctx = cli.make_context("cli", ["1", "2"])
    assert ctx.allow_negative_numbers is False


def test_default_off_negative_number_is_unknown_option(runner):
    result = runner.invoke(_two_ints(), ["-3", "4"])
    assert result.exit_code == 2
    assert "No such option '-3'." in result.output


def test_explicit_false_keeps_error(runner):
    cli = _two_ints(context_settings={"allow_negative_numbers": False})
    result = runner.invoke(cli, ["-3", "4"])
    assert result.exit_code == 2
    assert "No such option '-3'." in result.output


def test_context_attribute_from_settings():
    cli = _two_ints(context_settings=ON)
    ctx = cli.make_context("cli", ["-3", "4"])
    assert ctx.allow_negative_numbers is True
    assert ctx.params == {"a": -3, "b": 4}


def test_context_constructor_keyword():
    cli = _two_ints()
    ctx = click.Context(cli, allow_negative_numbers=True)
    assert ctx.allow_negative_numbers is True


# --- Negative numbers as positional arguments --------------------------------


def test_positional_negative_numbers(runner):
    result = runner.invoke(_two_ints(context_settings=ON), ["-3", "4"])
    assert result.exit_code == 0, result.output
    assert result.output == "a=-3 b=4\n"


def test_positional_both_negative_interspersed_with_option(runner):
    @click.command(context_settings=ON)
    @click.option("-v", "--verbose", is_flag=True)
    @click.argument("nums", nargs=-1, type=float)
    def cli(verbose, nums):
        click.echo(f"{verbose} {nums!r}")

    result = runner.invoke(cli, ["-1.5", "-v", "-2", "3"])
    assert result.exit_code == 0, result.output
    assert result.output == "True (-1.5, -2.0, 3.0)\n"


# --- Negative numbers as option values ---------------------------------------


@pytest.mark.parametrize("enabled", [False, True])
def test_option_value_negative_number(runner, enabled):
    @click.command(context_settings={"allow_negative_numbers": enabled})
    @click.option("--offset", type=int)
    def cli(offset):
        click.echo(repr(offset))

    result = runner.invoke(cli, ["--offset", "-5"])
    assert result.exit_code == 0, result.output
    assert result.output == "-5\n"


def test_option_nargs_two_negative_numbers(runner):
    @click.command(context_settings=ON)
    @click.option("--pt", nargs=2, type=int)
    def cli(pt):
        click.echo(repr(pt))

    result = runner.invoke(cli, ["--pt", "-1", "-2"])
    assert result.exit_code == 0, result.output
    assert result.output == "(-1, -2)\n"


def test_short_option_value_negative_number(runner):
    @click.command(context_settings=ON)
    @click.option("-o", "--offset", type=int)
    @click.argument("x", type=int)
    def cli(offset, x):
        click.echo(f"{offset} {x}")

    result = runner.invoke(cli, ["-o", "-5", "-6"])
    assert result.exit_code == 0, result.output
    assert result.output == "-5 -6\n"


@pytest.mark.parametrize(
    ("enabled", "expected"), [(True, "'-5'\n"), (False, None)], ids=["on", "off"]
)
def test_optional_value_option_takes_negative_number(runner, enabled, expected):
    @click.command(context_settings={"allow_negative_numbers": enabled})
    @click.option("--level", is_flag=False, flag_value="flag", default="none")
    def cli(level):
        click.echo(repr(level))

    result = runner.invoke(cli, ["--level", "-5"])

    if enabled:
        assert result.exit_code == 0, result.output
        assert result.output == expected
    else:
        assert result.exit_code == 2
        assert "No such option '-5'." in result.output


# --- Recognised numeric forms -------------------------------------------------


@pytest.mark.parametrize(
    ("token", "expected"),
    [
        ("-5", -5.0),
        ("-0.5", -0.5),
        ("-.5", -0.5),
        ("-5.", -5.0),
        ("-1e3", -1000.0),
        ("-1E3", -1000.0),
        ("-1e-3", -0.001),
        ("-2.5e+2", -250.0),
    ],
)
def test_numeric_forms_are_values(runner, token, expected):
    @click.command(context_settings=ON)
    @click.argument("x", type=float)
    def cli(x):
        click.echo(repr(x))

    result = runner.invoke(cli, [token])
    assert result.exit_code == 0, result.output
    assert result.output == f"{expected!r}\n"


@pytest.mark.parametrize("token", ["-5x", "-e", "-1e", "-.", "-1.2.3", "--5"])
def test_non_numeric_forms_are_still_options(runner, token):
    @click.command(context_settings=ON)
    @click.argument("x", required=False)
    def cli(x):
        click.echo(repr(x))

    result = runner.invoke(cli, [token])
    assert result.exit_code == 2
    assert "No such option" in result.output


def test_non_numeric_form_matches_declared_short_options(runner):
    @click.command(context_settings=ON)
    @click.option("-e", is_flag=True)
    @click.option("-x", is_flag=True)
    def cli(e, x):
        click.echo(f"{e} {x}")

    result = runner.invoke(cli, ["-e", "-x"])
    assert result.exit_code == 0, result.output
    assert result.output == "True True\n"


# --- Declared numeric-looking options disable the handling --------------------


def test_declared_numeric_short_option_wins(runner):
    @click.command(context_settings=ON)
    @click.option("-1", "one", is_flag=True)
    @click.argument("x", required=False)
    def cli(one, x):
        click.echo(f"{one} {x!r}")

    result = runner.invoke(cli, ["-1"])
    assert result.exit_code == 0, result.output
    assert result.output == "True None\n"

    # Handling is disabled for the whole parser: other negative numbers
    # are parsed as options again.
    result = runner.invoke(cli, ["-5"])
    assert result.exit_code == 2
    assert "No such option '-5'." in result.output


def test_declared_numeric_long_style_option_wins(runner):
    @click.command(context_settings=ON)
    @click.option("-1.5", "half", is_flag=True)
    @click.argument("x", required=False)
    def cli(half, x):
        click.echo(f"{half} {x!r}")

    result = runner.invoke(cli, ["-1.5"])
    assert result.exit_code == 0, result.output
    assert result.output == "True None\n"


def test_declared_numeric_option_only_affects_its_command(runner):
    @click.group(context_settings=ON)
    @click.option("-1", "one", is_flag=True)
    def cli(one):
        click.echo(f"one={one}")

    @cli.command()
    @click.argument("x", type=int)
    def sub(x):
        click.echo(f"x={x}")

    result = runner.invoke(cli, ["-1", "sub", "-7"])
    assert result.exit_code == 0, result.output
    assert result.output == "one=True\nx=-7\n"


# --- Inheritance and per-subcommand override ---------------------------------


def test_inherited_by_subcommand(runner):
    @click.group(context_settings=ON)
    def cli():
        pass

    @cli.command()
    @click.argument("x", type=int)
    def sub(x):
        click.echo(f"x={x} {click.get_current_context().allow_negative_numbers}")

    result = runner.invoke(cli, ["sub", "-7"])
    assert result.exit_code == 0, result.output
    assert result.output == "x=-7 True\n"


def test_subcommand_can_disable(runner):
    @click.group(context_settings=ON)
    def cli():
        pass

    @cli.command(context_settings={"allow_negative_numbers": False})
    @click.argument("x", type=int)
    def sub(x):
        click.echo(x)

    result = runner.invoke(cli, ["sub", "-7"])
    assert result.exit_code == 2
    assert "No such option '-7'." in result.output


def test_subcommand_can_enable(runner):
    @click.group()
    def cli():
        pass

    @cli.command(context_settings=ON)
    @click.argument("x", type=int)
    def sub(x):
        click.echo(f"x={x}")

    @cli.command()
    @click.argument("x", type=int)
    def other(x):
        click.echo(f"x={x}")

    result = runner.invoke(cli, ["sub", "-7"])
    assert result.exit_code == 0, result.output
    assert result.output == "x=-7\n"

    result = runner.invoke(cli, ["other", "-7"])
    assert result.exit_code == 2
    assert "No such option '-7'." in result.output


def test_chained_group_passes_negative_number_to_subcommand(runner):
    @click.group(chain=True, context_settings=ON)
    def cli():
        pass

    @cli.command()
    @click.argument("x", type=int)
    def a(x):
        click.echo(f"a={x}")

    @cli.command()
    @click.argument("y", type=float)
    def b(y):
        click.echo(f"b={y}")

    result = runner.invoke(cli, ["a", "-3", "b", "-1.5", "a", "4"])
    assert result.exit_code == 0, result.output
    assert result.output == "a=-3\nb=-1.5\na=4\n"


def test_group_option_value_negative_number(runner):
    @click.group(context_settings=ON)
    @click.option("--offset", type=int)
    def cli(offset):
        click.echo(f"offset={offset}")

    @cli.command()
    @click.argument("x", type=int)
    def sub(x):
        click.echo(f"x={x}")

    result = runner.invoke(cli, ["--offset", "-2", "sub", "-3"])
    assert result.exit_code == 0, result.output
    assert result.output == "offset=-2\nx=-3\n"


# --- Interaction with "--" ----------------------------------------------------


@pytest.mark.parametrize("enabled", [False, True])
def test_double_dash_still_works(runner, enabled):
    cli = _two_ints(context_settings={"allow_negative_numbers": enabled})
    result = runner.invoke(cli, ["--", "-3", "-4"])
    assert result.exit_code == 0, result.output
    assert result.output == "a=-3 b=-4\n"


def test_double_dash_negative_number_with_numeric_option_declared(runner):
    @click.command(context_settings=ON)
    @click.option("-1", "one", is_flag=True)
    @click.argument("x", type=int)
    def cli(one, x):
        click.echo(f"{one} {x}")

    result = runner.invoke(cli, ["--", "-1"])
    assert result.exit_code == 0, result.output
    assert result.output == "False -1\n"


# --- Interaction with ignore_unknown_options ----------------------------------


def test_with_ignore_unknown_options(runner):
    @click.command(
        context_settings={"allow_negative_numbers": True, "ignore_unknown_options": True}
    )
    @click.argument("x", type=int)
    @click.argument("rest", nargs=-1, type=click.UNPROCESSED)
    def cli(x, rest):
        click.echo(f"{x} {rest!r}")

    result = runner.invoke(cli, ["-3", "--unknown", "-4"])
    assert result.exit_code == 0, result.output
    assert result.output == "-3 ('--unknown', '-4')\n"


# --- Command.allow_negative_numbers class attribute ---------------------------


def test_command_class_attribute_default_is_none():
    assert click.Command.allow_negative_numbers is None
    assert click.Group.allow_negative_numbers is None


def test_command_class_attribute_enables(runner):
    class NumberCommand(click.Command):
        allow_negative_numbers = True

    @click.command(cls=NumberCommand)
    @click.argument("x", type=int)
    def cli(x):
        click.echo(f"x={x}")

    result = runner.invoke(cli, ["-4"])
    assert result.exit_code == 0, result.output
    assert result.output == "x=-4\n"


def test_command_class_attribute_overrides_parent(runner):
    class StrictCommand(click.Command):
        allow_negative_numbers = False

    @click.group(context_settings=ON)
    def cli():
        pass

    @cli.command(cls=StrictCommand)
    @click.argument("x", type=int)
    def sub(x):
        click.echo(x)

    result = runner.invoke(cli, ["sub", "-4"])
    assert result.exit_code == 2
    assert "No such option '-4'." in result.output


def test_context_settings_override_command_class_attribute(runner):
    class NumberCommand(click.Command):
        allow_negative_numbers = True

    @click.command(
        cls=NumberCommand, context_settings={"allow_negative_numbers": False}
    )
    @click.argument("x", type=int)
    def cli(x):
        click.echo(x)

    result = runner.invoke(cli, ["-4"])
    assert result.exit_code == 2
    assert "No such option '-4'." in result.output


def test_command_class_attribute_inherited_by_subcommands(runner):
    class NumberGroup(click.Group):
        allow_negative_numbers = True

    @click.group(cls=NumberGroup)
    def cli():
        pass

    @cli.command()
    @click.argument("x", type=int)
    def sub(x):
        click.echo(f"x={x}")

    result = runner.invoke(cli, ["sub", "-4"])
    assert result.exit_code == 0, result.output
    assert result.output == "x=-4\n"


# --- Error when a declared number-like option disables the handling -----------

DISABLED_MSG = (
    "Error: No such option {tok!r}. Negative numbers are parsed as options"
    " because the option {opt!r} looks like a number. Use '--' to pass them"
    " as arguments.\n"
)


def _with_numeric_option(*decls):
    @click.command(context_settings=ON)
    @click.option(*decls, "flag", is_flag=True)
    @click.option("-5", "five", is_flag=True)
    @click.argument("x", required=False)
    def cli(flag, five, x):
        click.echo(f"{flag} {five} {x!r}")

    return cli


@pytest.mark.parametrize("token", ["-7", "-17", "-1.5", "-1e3", "-.5"])
def test_disabled_error_names_whole_token_and_option(runner, token):
    cli = _with_numeric_option("-1")
    result = runner.invoke(cli, [token])
    assert result.exit_code == 2
    assert result.output.endswith(DISABLED_MSG.format(tok=token, opt="-1"))


def test_disabled_error_names_first_declared_number_like_option(runner):
    @click.command(context_settings=ON)
    @click.option("-x", "-2", "two", is_flag=True)
    @click.option("-3", "three", is_flag=True)
    def cli(two, three):
        pass

    result = runner.invoke(cli, ["-9"])
    assert result.exit_code == 2
    assert result.output.endswith(DISABLED_MSG.format(tok="-9", opt="-2"))


def test_disabled_number_like_tokens_still_cluster_short_options(runner):
    cli = _with_numeric_option("-1")
    result = runner.invoke(cli, ["-15"])
    assert result.exit_code == 0, result.output
    assert result.output == "True True None\n"


def test_disabled_non_number_tokens_keep_plain_error(runner):
    cli = _with_numeric_option("-1")
    result = runner.invoke(cli, ["-z"])
    assert result.exit_code == 2
    assert result.output.endswith("Error: No such option '-z'.\n")


def test_disabled_error_without_setting_is_plain(runner):
    @click.command()
    @click.option("-1", "one", is_flag=True)
    def cli(one):
        pass

    result = runner.invoke(cli, ["-7"])
    assert result.exit_code == 2
    assert result.output.endswith("Error: No such option '-7'.\n")


def test_disabled_with_ignore_unknown_options_collects_tokens(runner):
    @click.command(
        context_settings={"allow_negative_numbers": True, "ignore_unknown_options": True}
    )
    @click.option("-1", "one", is_flag=True)
    @click.argument("rest", nargs=-1, type=click.UNPROCESSED)
    def cli(one, rest):
        click.echo(f"{one} {rest!r}")

    result = runner.invoke(cli, ["-7", "-1"])
    assert result.exit_code == 0, result.output
    assert result.output == "True ('-7',)\n"


# --- Optional-value options and disabled handling ------------------------------


def test_optional_value_option_with_numeric_option_declared(runner):
    @click.command(context_settings=ON)
    @click.option("-1", "one", is_flag=True)
    @click.option("--level", is_flag=False, flag_value="flag", default="none")
    def cli(one, level):
        click.echo(f"{one} {level}")

    # The declared option wins: --level uses its flag value and -1 is the
    # declared flag rather than the value of --level.
    result = runner.invoke(cli, ["--level", "-1"])
    assert result.exit_code == 0, result.output
    assert result.output == "True flag\n"

    result = runner.invoke(cli, ["--level", "-5"])
    assert result.exit_code == 2
    assert result.output.endswith(DISABLED_MSG.format(tok="-5", opt="-1"))


# --- Negative number where a subcommand name is expected ----------------------


def test_group_negative_number_in_command_position(runner):
    @click.group(context_settings=ON)
    def cli():
        pass

    @cli.command()
    def sub():
        pass

    result = runner.invoke(cli, ["-3"])
    assert result.exit_code == 2
    assert result.output.endswith("Error: No such command '-3'.\n")


def test_group_negative_number_in_command_position_off(runner):
    @click.group()
    def cli():
        pass

    @cli.command()
    def sub():
        pass

    result = runner.invoke(cli, ["-3"])
    assert result.exit_code == 2
    assert result.output.endswith("Error: No such option '-3'.\n")


def test_chain_leftover_negative_number_is_unknown_command(runner):
    @click.group(chain=True, context_settings=ON)
    def cli():
        pass

    @cli.command()
    def a():
        click.echo("a")

    result = runner.invoke(cli, ["a", "-3"])
    assert result.exit_code == 2
    assert result.output.endswith("Error: No such command '-3'.\n")


def test_group_argument_takes_negative_number_before_subcommand(runner):
    @click.group(context_settings=ON)
    @click.argument("base", type=int)
    def cli(base):
        click.echo(f"base={base}")

    @cli.command()
    @click.argument("x", type=int)
    def sub(x):
        click.echo(f"x={x}")

    result = runner.invoke(cli, ["-10", "sub", "-3"])
    assert result.exit_code == 0, result.output
    assert result.output == "base=-10\nx=-3\n"


# --- Shell completion consistency ----------------------------------------------


def _complete(cli, args, incomplete):
    from click.shell_completion import ShellComplete

    comp = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE")
    return [c.value for c in comp.get_completions(args, incomplete)]


def _completion_command(enabled):
    @click.command(context_settings={"allow_negative_numbers": enabled})
    @click.option("--pt", nargs=2, type=click.Choice(["-1", "-2", "3"]))
    @click.argument("x", type=click.Choice(["-1", "-10", "5"]))
    def cli(pt, x):
        pass

    return cli


@pytest.mark.parametrize(
    ("enabled", "expected"), [(True, ["-1", "-10"]), (False, [])], ids=["on", "off"]
)
def test_completion_incomplete_negative_number(enabled, expected):
    assert _complete(_completion_command(enabled), [], "-1") == expected


@pytest.mark.parametrize("enabled", [True, False])
def test_completion_bare_dash_still_completes_options(enabled):
    assert _complete(_completion_command(enabled), [], "-") == ["--pt", "--help"]


@pytest.mark.parametrize(
    ("enabled", "expected"),
    [(True, ["-1", "-2", "3"]), (False, ["-1", "-10", "5"])],
    ids=["on", "off"],
)
def test_completion_negative_value_does_not_end_option_nargs(enabled, expected):
    assert _complete(_completion_command(enabled), ["--pt", "-1"], "") == expected


def test_completion_after_negative_positional_argument():
    @click.command(context_settings=ON)
    @click.argument("a", type=int)
    @click.argument("b", type=click.Choice(["x", "y"]))
    def cli(a, b):
        pass

    assert _complete(cli, ["-3"], "") == ["x", "y"]


def test_completion_declared_numeric_option_completes_option_names():
    @click.command(context_settings=ON)
    @click.option("-1", "one", is_flag=True)
    @click.argument("x", type=click.Choice(["-1", "-10"]))
    def cli(one, x):
        pass

    assert _complete(cli, [], "-1") == ["-1"]


def test_completion_inherited_in_subcommand():
    @click.group(context_settings=ON)
    def cli():
        pass

    @cli.command()
    @click.argument("x", type=click.Choice(["-1", "-10", "5"]))
    def sub(x):
        pass

    assert _complete(cli, ["sub"], "-1") == ["-1", "-10"]

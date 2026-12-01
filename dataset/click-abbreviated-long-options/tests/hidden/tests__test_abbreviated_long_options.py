"""Tests for abbreviated long options.

The ``allow_abbreviated_options`` context setting (default ``False``) lets a
long option be given by any unambiguous prefix of its name, for example
``--verb`` for ``--verbose``, similar to argparse's ``allow_abbrev``. An exact
match always wins over prefix matches, an ambiguous prefix is a usage error
listing the sorted candidates, matching happens after ``token_normalize_func``
normalization, short option clusters and subcommand names are unaffected, and
the setting is inherited by sub-contexts.
"""

import pytest

import click

ABBREV = {"allow_abbreviated_options": True}


def _make_cli(**context_settings):
    @click.command(context_settings=context_settings)
    @click.option("--verbose", is_flag=True)
    @click.option("--level", type=int, default=0)
    def cli(verbose, level):
        click.echo(f"verbose={verbose} level={level}")

    return cli


# --- Default: abbreviation is disabled -------------------------------------


def test_context_default_is_false():
    ctx = click.Context(click.Command("cmd"))
    assert ctx.allow_abbreviated_options is False


def test_context_parameter_sets_attribute():
    ctx = click.Context(click.Command("cmd"), allow_abbreviated_options=True)
    assert ctx.allow_abbreviated_options is True


@pytest.mark.parametrize("settings", [{}, {"allow_abbreviated_options": False}])
def test_disabled_prefix_is_no_such_option(runner, settings):
    result = runner.invoke(_make_cli(**settings), ["--verb"])
    assert result.exit_code == 2
    assert isinstance(result.exception, SystemExit)
    assert "No such option '--verb'" in result.output


def test_disabled_raises_no_such_option_standalone_off():
    with pytest.raises(click.NoSuchOption) as exc_info:
        _make_cli().main(["--verb"], standalone_mode=False)
    assert exc_info.value.option_name == "--verb"


# --- Enabled: unambiguous prefixes resolve to the full option --------------


@pytest.mark.parametrize("arg", ["--v", "--verb", "--verbos", "--verbose"])
def test_flag_prefix_resolves(runner, arg):
    result = runner.invoke(_make_cli(**ABBREV), [arg])
    assert result.exit_code == 0, result.output
    assert result.output == "verbose=True level=0\n"


@pytest.mark.parametrize(
    "args",
    [["--lev", "3"], ["--lev=3"], ["--l", "3"], ["--l=3"], ["--level=3"]],
)
def test_value_option_prefix_resolves(runner, args):
    result = runner.invoke(_make_cli(**ABBREV), args)
    assert result.exit_code == 0, result.output
    assert result.output == "verbose=False level=3\n"


def test_multiple_option_with_prefix(runner):
    @click.command(context_settings=ABBREV)
    @click.option("--name", multiple=True)
    def cli(name):
        click.echo(",".join(name))

    result = runner.invoke(cli, ["--na", "a", "--nam=b", "--name", "c"])
    assert result.exit_code == 0, result.output
    assert result.output == "a,b,c\n"


def test_prefix_of_flag_with_explicit_value_is_rejected(runner):
    result = runner.invoke(_make_cli(**ABBREV), ["--verb=1"])
    assert result.exit_code == 2
    assert "does not take a value" in result.output


def test_prefix_of_value_option_missing_value(runner):
    result = runner.invoke(_make_cli(**ABBREV), ["--lev"])
    assert result.exit_code == 2
    assert "requires an argument" in result.output


def test_unmatched_prefix_still_no_such_option(runner):
    result = runner.invoke(_make_cli(**ABBREV), ["--xyz"])
    assert result.exit_code == 2
    assert "No such option '--xyz'" in result.output


def test_boolean_flag_pair_prefixes(runner):
    @click.command(context_settings=ABBREV)
    @click.option("--color/--no-color", default=None)
    def cli(color):
        click.echo(repr(color))

    assert runner.invoke(cli, ["--col"]).output == "True\n"
    assert runner.invoke(cli, ["--no-c"]).output == "False\n"


def test_help_option_prefix(runner):
    result = runner.invoke(_make_cli(**ABBREV), ["--he"])
    assert result.exit_code == 0
    assert "Usage:" in result.output


def test_aliases_of_same_option_are_not_ambiguous(runner):
    @click.command(context_settings=ABBREV)
    @click.option("--output", "--output-file", "out")
    def cli(out):
        click.echo(out)

    result = runner.invoke(cli, ["--out", "x"])
    assert result.exit_code == 0, result.output
    assert result.output == "x\n"


# --- Exact match wins over prefix matches ----------------------------------


def test_exact_match_wins(runner):
    @click.command(context_settings=ABBREV)
    @click.option("--ver", is_flag=True)
    @click.option("--verbose", is_flag=True)
    def cli(ver, verbose):
        click.echo(f"ver={ver} verbose={verbose}")

    result = runner.invoke(cli, ["--ver"])
    assert result.exit_code == 0, result.output
    assert result.output == "ver=True verbose=False\n"

    result = runner.invoke(cli, ["--verb"])
    assert result.exit_code == 0, result.output
    assert result.output == "ver=False verbose=True\n"


# --- Ambiguous prefixes are a usage error ----------------------------------


@pytest.mark.parametrize(
    ("decl_order", "arg", "message"),
    [
        (
            ["--verbose", "--version"],
            "--ver",
            "Error: Option '--ver' is ambiguous (--verbose, --version).",
        ),
        (
            ["--version", "--verbose"],
            "--ver",
            "Error: Option '--ver' is ambiguous (--verbose, --version).",
        ),
        (
            ["--zeta", "--verbose", "--version"],
            "--v",
            "Error: Option '--v' is ambiguous (--verbose, --version).",
        ),
    ],
)
def test_ambiguous_prefix(runner, decl_order, arg, message):
    @click.command(context_settings=ABBREV)
    def cli(**kwargs):
        click.echo("ran")

    for name in decl_order:
        cli = click.option(name, is_flag=True)(cli)

    result = runner.invoke(cli, [arg])
    assert result.exit_code == 2
    assert "ran" not in result.output
    assert message in result.output


def test_ambiguous_prefix_with_value(runner):
    @click.command(context_settings=ABBREV)
    @click.option("--verbose", is_flag=True)
    @click.option("--version-name")
    def cli(verbose, version_name):
        pass

    result = runner.invoke(cli, ["--ver=3"])
    assert result.exit_code == 2
    assert "Error: Option '--ver' is ambiguous (--verbose, --version-name)." in (
        result.output
    )


def test_ambiguous_prefix_raises_bad_option_usage():
    @click.command(context_settings=ABBREV)
    @click.option("--verbose", is_flag=True)
    @click.option("--version-name")
    def cli(verbose, version_name):
        pass

    with pytest.raises(click.BadOptionUsage) as exc_info:
        cli.main(["--ver"], standalone_mode=False)

    assert exc_info.value.option_name == "--ver"
    assert exc_info.value.format_message() == (
        "Option '--ver' is ambiguous (--verbose, --version-name)."
    )


# --- Matching uses normalized tokens and only long options -----------------


def test_prefix_matching_after_token_normalization(runner):
    @click.command(
        context_settings={**ABBREV, "token_normalize_func": lambda s: s.lower()}
    )
    @click.option("--verbose", is_flag=True)
    def cli(verbose):
        click.echo(f"verbose={verbose}")

    result = runner.invoke(cli, ["--VERB"])
    assert result.exit_code == 0, result.output
    assert result.output == "verbose=True\n"


def test_single_prefix_long_option_abbreviated(runner):
    @click.command(context_settings=ABBREV)
    @click.option("-verbose", is_flag=True)
    def cli(verbose):
        click.echo(f"verbose={verbose}")

    result = runner.invoke(cli, ["-verb"])
    assert result.exit_code == 0, result.output
    assert result.output == "verbose=True\n"


def test_single_char_after_single_prefix_is_not_abbreviation(runner):
    @click.command(context_settings=ABBREV)
    @click.option("-verbose", is_flag=True)
    def cli(verbose):
        click.echo(f"verbose={verbose}")

    result = runner.invoke(cli, ["-v"])
    assert result.exit_code == 2
    assert "No such option '-v'" in result.output


def test_double_prefix_does_not_match_single_prefix_option(runner):
    @click.command(context_settings=ABBREV)
    @click.option("-verbose", is_flag=True)
    def cli(verbose):
        click.echo(f"verbose={verbose}")

    result = runner.invoke(cli, ["--verb"])
    assert result.exit_code == 2
    assert "No such option '--verb'" in result.output


def test_custom_double_prefix(runner):
    @click.command(context_settings=ABBREV)
    @click.option("++verbose", is_flag=True)
    def cli(verbose):
        click.echo(f"verbose={verbose}")

    result = runner.invoke(cli, ["++verb"])
    assert result.exit_code == 0, result.output
    assert result.output == "verbose=True\n"


# --- Short option clusters are unaffected ----------------------------------


def test_short_cluster_unaffected(runner):
    @click.command(context_settings=ABBREV)
    @click.option("-a", is_flag=True)
    @click.option("-b", is_flag=True)
    @click.option("-c", is_flag=True)
    @click.option("-abcdef", "long_", is_flag=True)
    def cli(a, b, c, long_):
        click.echo(f"a={a} b={b} c={c} long={long_}")

    result = runner.invoke(cli, ["-abc"])
    assert result.exit_code == 0, result.output
    assert result.output == "a=True b=True c=True long=False\n"


def test_short_option_with_attached_value_unaffected(runner):
    @click.command(context_settings=ABBREV)
    @click.option("-n", "--name")
    @click.option("--number", type=int)
    def cli(name, number):
        click.echo(f"name={name} number={number}")

    result = runner.invoke(cli, ["-nu"])
    assert result.exit_code == 0, result.output
    assert result.output == "name=u number=None\n"


# --- Inheritance by sub-contexts; subcommand names are not abbreviated -----


def test_setting_inherited_by_subcommand(runner):
    @click.group(context_settings=ABBREV)
    def cli():
        pass

    @cli.command()
    @click.option("--verbose", is_flag=True)
    @click.pass_context
    def sub(ctx, verbose):
        click.echo(f"verbose={verbose} inherited={ctx.allow_abbreviated_options}")

    result = runner.invoke(cli, ["sub", "--verb"])
    assert result.exit_code == 0, result.output
    assert result.output == "verbose=True inherited=True\n"


def test_subcommand_can_disable_inherited_setting(runner):
    @click.group(context_settings=ABBREV)
    def cli():
        pass

    @cli.command(context_settings={"allow_abbreviated_options": False})
    @click.option("--verbose", is_flag=True)
    def sub(verbose):
        click.echo(f"verbose={verbose}")

    result = runner.invoke(cli, ["sub", "--verb"])
    assert result.exit_code == 2
    assert "No such option '--verb'" in result.output


def test_group_options_abbreviated(runner):
    @click.group(context_settings=ABBREV)
    @click.option("--debug", is_flag=True)
    def cli(debug):
        click.echo(f"debug={debug}")

    @cli.command()
    def sub():
        click.echo("sub")

    result = runner.invoke(cli, ["--deb", "sub"])
    assert result.exit_code == 0, result.output
    assert result.output == "debug=True\nsub\n"


def test_subcommand_names_not_abbreviated(runner):
    @click.group(context_settings=ABBREV)
    def cli():
        pass

    @cli.command()
    def status():
        click.echo("status")

    result = runner.invoke(cli, ["stat"])
    assert result.exit_code == 2
    assert "No such command 'stat'" in result.output

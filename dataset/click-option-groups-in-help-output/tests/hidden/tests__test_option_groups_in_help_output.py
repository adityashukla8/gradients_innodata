"""Option groups in help output.

``click.Option`` accepts ``help_group: str | None`` (default ``None``). In the
help page, options without a group are listed under ``Options:`` exactly as
before, and every named group gets its own section, titled with the group name,
after ``Options``. Groups appear in the order their first option was declared,
and options keep declaration order within a group. The automatic ``--help``
option always stays in ``Options``. Hidden options are skipped, and sections
with no visible option are not written. Each section aligns its columns on its
own. ``Option.to_info_dict()`` includes ``help_group`` when it is set. A
non-string group raises ``TypeError`` and an empty one raises ``ValueError``.
"""

import pytest

import click
from click.testing import CliRunner


def _help(cmd, args=("--help",)):
    result = CliRunner().invoke(cmd, list(args), terminal_width=80)
    assert result.exit_code == 0, result.output
    return result.output


# --- Defaults: help_group attribute and ungrouped rendering ------------------


def test_help_group_defaults_to_none():
    opt = click.Option(["--name"])
    assert opt.help_group is None


def test_help_group_attribute_is_stored():
    opt = click.Option(["--host"], help_group="Network")
    assert opt.help_group == "Network"


def test_ungrouped_options_render_exactly_as_before():
    @click.command()
    @click.option("--name", help="Your name.")
    @click.option("--count", type=int, help="How many.")
    def cli(name, count):
        pass

    assert _help(cli) == (
        "Usage: cli [OPTIONS]\n"
        "\n"
        "Options:\n"
        "  --name TEXT      Your name.\n"
        "  --count INTEGER  How many.\n"
        "  --help           Show this message and exit.\n"
    )


# --- Named groups render as their own sections after Options ----------------


def test_group_section_after_options():
    @click.command()
    @click.option("--host", help="Server host.", help_group="Network")
    @click.option("--verbose", is_flag=True, help="Be loud.")
    def cli(host, verbose):
        pass

    assert _help(cli) == (
        "Usage: cli [OPTIONS]\n"
        "\n"
        "Options:\n"
        "  --verbose  Be loud.\n"
        "  --help     Show this message and exit.\n"
        "\n"
        "Network:\n"
        "  --host TEXT  Server host.\n"
    )


def test_groups_ordered_by_first_declared_option_and_keep_option_order():
    @click.command()
    @click.option("--format", help="Output format.", help_group="Output options")
    @click.option("--host", help="Server host.", help_group="Network options")
    @click.option(
        "--color", is_flag=True, help="Colorize.", help_group="Output options"
    )
    @click.option("--port", type=int, help="Server port.", help_group="Network options")
    def cli(format, host, color, port):
        pass

    out = _help(cli)
    assert out.index("Options:\n") < out.index("Output options:\n")
    assert out.index("Output options:\n") < out.index("Network options:\n")
    assert (
        "Output options:\n"
        "  --format TEXT  Output format.\n"
        "  --color        Colorize.\n"
        "\n"
        "Network options:\n"
        "  --host TEXT     Server host.\n"
        "  --port INTEGER  Server port.\n"
    ) in out


def test_group_name_used_verbatim_as_heading():
    @click.command()
    @click.option("--a", help_group="Advanced  Settings (expert)")
    def cli(a):
        pass

    assert "\nAdvanced  Settings (expert):\n  --a TEXT\n" in _help(cli)


# --- The --help option always stays in the default Options section ----------


def test_help_option_stays_in_options_when_all_others_grouped():
    @click.command()
    @click.option("--host", help_group="Network")
    def cli(host):
        pass

    out = _help(cli)
    assert out.index("Options:\n  --help") < out.index("Network:\n  --host")


def test_custom_help_option_names_stay_in_options():
    @click.command(context_settings={"help_option_names": ["-h", "--usage"]})
    @click.option("--host", help_group="Network")
    def cli(host):
        pass

    out = _help(cli, ["-h"])
    assert "Options:\n  -h, --usage  Show this message and exit.\n" in out


# --- No empty Options heading -----------------------------------------------


def test_no_options_heading_when_every_visible_option_is_grouped():
    @click.command(add_help_option=False)
    @click.option("--host", help="Server host.", help_group="Network")
    @click.option("--debug", is_flag=True, hidden=True)
    def cli(host, debug):
        pass

    with click.Context(cli, info_name="cli") as ctx:
        out = cli.get_help(ctx)

    assert "Options:" not in out
    assert out == "Usage: cli [OPTIONS]\n\nNetwork:\n  --host TEXT  Server host."


# --- Hidden options -----------------------------------------------------------


def test_hidden_options_omitted_from_group():
    @click.command()
    @click.option("--host", help_group="Network")
    @click.option("--secret", hidden=True, help_group="Network")
    def cli(host, secret):
        pass

    out = _help(cli)
    assert "--secret" not in out
    assert "Network:\n  --host TEXT\n" in out


def test_group_with_only_hidden_options_has_no_heading():
    @click.command()
    @click.option("--a", hidden=True, help_group="Internal")
    @click.option("--b", hidden=True, help_group="Internal")
    @click.option("--name")
    def cli(a, b, name):
        pass

    out = _help(cli)
    assert "Internal" not in out
    assert out == (
        "Usage: cli [OPTIONS]\n"
        "\n"
        "Options:\n"
        "  --name TEXT\n"
        "  --help       Show this message and exit.\n"
    )


# --- Column alignment is per section ----------------------------------------


def test_each_section_aligns_columns_independently():
    @click.command()
    @click.option("--x", help="Short.")
    @click.option("--a-very-long-option-name", help="Long.", help_group="Extra")
    def cli(x, a_very_long_option_name):
        pass

    out = _help(cli)
    assert (
        "Options:\n  --x TEXT  Short.\n  --help    Show this message and exit.\n"
    ) in out
    assert "Extra:\n  --a-very-long-option-name TEXT  Long.\n" in out


# --- Interaction with Group: commands come after option groups --------------


def test_group_commands_section_after_option_groups():
    @click.group()
    @click.option("--host", help_group="Network")
    def cli(host):
        pass

    @cli.command()
    def sync():
        """Sync things."""

    out = _help(cli)
    assert out.index("Options:\n") < out.index("Network:\n")
    assert out.index("Network:\n") < out.index("Commands:\n")
    assert "Network:\n  --host TEXT\n\nCommands:\n  sync  Sync things.\n" in out


def test_arguments_are_not_put_in_option_groups():
    @click.command()
    @click.argument("src", help="Source.")
    @click.option("--host", help_group="Network")
    def cli(src, host):
        pass

    out = _help(cli)
    assert "Positional arguments:\n  SRC  Source.\n" in out
    assert "Network:\n  --host TEXT\n" in out


# --- to_info_dict -------------------------------------------------------------


def test_info_dict_includes_help_group():
    opt = click.Option(["--host"], help_group="Network")
    assert opt.to_info_dict()["help_group"] == "Network"


def test_info_dict_in_command_info():
    @click.command()
    @click.option("--host", help_group="Network")
    def cli(host):
        pass

    with click.Context(cli) as ctx:
        info = cli.to_info_dict(ctx)

    host = next(p for p in info["params"] if p["name"] == "host")
    assert host["help_group"] == "Network"


def test_info_dict_omits_help_group_when_unset():
    opt = click.Option(["--host"])
    assert "help_group" not in opt.to_info_dict()


# --- Error paths --------------------------------------------------------------


@pytest.mark.parametrize("value", [1, ["Network"], b"Network"])
def test_non_string_help_group_raises_type_error(value):
    with pytest.raises(TypeError, match=r"^'help_group' must be a string or None\.$"):
        click.Option(["--host"], help_group=value)


@pytest.mark.parametrize("value", ["", "   "])
def test_empty_help_group_raises_value_error(value):
    with pytest.raises(ValueError, match=r"^'help_group' must not be empty\.$"):
        click.Option(["--host"], help_group=value)

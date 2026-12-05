"""Categorised command listings in group help.

``Command.help_category`` names a section heading. ``Group.format_commands``
renders one titled section per category instead of a single ``Commands:``
list. Uncategorised commands stay under ``Commands:`` (first, unless it is
named in ``Group(category_order=[...])``), named categories follow in
``category_order`` and then alphabetically, hidden commands and empty sections
are omitted, deprecated commands keep their marker, and every section aligns
its own name column. Without any category the output is unchanged.
"""

import pytest

import click
from click.testing import CliRunner


def _help(group, width=80):
    result = CliRunner().invoke(group, ["--help"], terminal_width=width)
    assert result.exit_code == 0, result.output
    return result.output


def _headings(output):
    return [x for x in output.splitlines() if x.endswith(":") and x != "Options:"]


def _make(**group_kwargs):
    @click.group(**group_kwargs)
    def cli():
        pass

    @cli.command(help_category="Setup")
    def init():
        """Initialise."""

    @cli.command(help_category="Inspection")
    def log():
        """Show log."""

    @cli.command()
    def plain():
        """Plain one."""

    @cli.command(help_category="Setup")
    def config():
        """Configure."""

    return cli


# --- Rule: uncategorised commands use 'Commands:', categorised use '<Category>:'


def test_categories_render_as_titled_sections():
    out = _help(_make())
    assert "Commands:\n  plain" in out
    assert "Setup:\n" in out
    assert "Inspection:\n" in out


def test_help_category_attribute_and_default():
    assert click.Command("x").help_category is None
    assert click.Command("x", help_category="A").help_category == "A"
    assert click.Group("x", help_category="A").help_category == "A"


def test_decorators_accept_help_category():
    @click.group()
    def cli():
        pass

    @cli.command(help_category="Alpha")
    def one():
        pass

    @cli.group(help_category="Beta")
    def two():
        pass

    @click.command(help_category="Gamma")
    def three():
        pass

    assert one.help_category == "Alpha"
    assert two.help_category == "Beta"
    assert three.help_category == "Gamma"
    out = _help(cli)
    assert "Alpha:\n  one" in out
    assert "Beta:\n  two" in out


# --- Rule: ordering of sections


def test_default_order_is_commands_then_alphabetical():
    assert _headings(_help(_make())) == ["Commands:", "Inspection:", "Setup:"]


def test_category_order_first_then_alphabetical_rest():
    @click.group(category_order=["Setup"])
    def cli():
        pass

    for name, cat in [("a", "Zeta"), ("b", "Setup"), ("c", "Alpha"), ("d", None)]:
        cli.add_command(click.Command(name, help_category=cat))

    assert _headings(_help(cli)) == ["Commands:", "Setup:", "Alpha:", "Zeta:"]


def test_commands_heading_can_be_placed_by_category_order():
    out = _help(_make(category_order=["Setup", "Commands", "Inspection"]))
    assert _headings(out) == ["Setup:", "Commands:", "Inspection:"]


def test_unknown_names_in_category_order_are_skipped():
    out = _help(_make(category_order=["Nope", "Setup"]))
    assert _headings(out) == ["Commands:", "Setup:", "Inspection:"]


def test_category_order_default_and_validation():
    assert click.Group("g").category_order == []
    assert click.Group("g", category_order=("A", "B")).category_order == ["A", "B"]


@pytest.mark.parametrize("bad", ["Setup", [1], ["a", None], 5])
def test_category_order_rejects_non_str_sequences(bad):
    with pytest.raises(TypeError):
        click.Group("g", category_order=bad)


# --- Rule: command order within a section, independent alignment


def test_commands_keep_list_commands_order_within_section():
    out = _help(_make())
    assert out.index("  config") < out.index("  init")  # alphabetical list_commands

    class G(click.Group):
        def list_commands(self, ctx):
            return ["zz", "aa"]

    g = G("g")
    g.add_command(click.Command("aa", help_category="X"))
    g.add_command(click.Command("zz", help_category="X"))
    out = _help(g)
    assert out.index("  zz") < out.index("  aa")


def test_each_section_aligns_independently():
    @click.group()
    def cli():
        pass

    cli.add_command(click.Command("a", help="short", help_category="One"))
    cli.add_command(click.Command("longername", help="long", help_category="Two"))
    out = _help(cli)
    assert "  a  short" in out
    assert "  longername  long" in out


def test_short_help_is_shortened_per_section_limit():
    @click.group()
    def cli():
        pass

    text = "word " * 40
    cli.add_command(click.Command("a", help=text, help_category="One"))
    cli.add_command(click.Command("b" * 30, help=text, help_category="Two"))
    out = _help(cli, width=60)
    lines = out.splitlines()
    line_a = next(x for x in lines if x.startswith("  a "))
    line_b = next(x for x in lines if x.startswith("  " + "b" * 30))
    assert line_a.endswith("...") and line_b.endswith("...")
    # The section with the longer name gets less room for the help text.
    assert len(line_b.split(maxsplit=1)[1]) < len(line_a.split(maxsplit=1)[1])


# --- Rule: hidden and deprecated


def test_hidden_commands_omitted_and_empty_section_not_shown():
    @click.group()
    def cli():
        pass

    cli.add_command(click.Command("v", help_category="Vis"))
    cli.add_command(click.Command("h", help_category="Ghost", hidden=True))
    out = _help(cli)
    assert "Ghost" not in out
    assert "Vis:" in out
    assert "Commands:" not in out


def test_hidden_command_in_shared_section_only_hides_itself():
    @click.group()
    def cli():
        pass

    cli.add_command(click.Command("v", help_category="S"))
    cli.add_command(click.Command("h", help_category="S", hidden=True))
    out = _help(cli)
    assert "  v" in out and "  h " not in out


def test_deprecated_marker_kept_in_category():
    @click.group()
    def cli():
        pass

    cli.add_command(click.Command("old", help="Old.", deprecated=True, help_category="Z"))
    out = _help(cli)
    assert "Z:\n  old  Old. (DEPRECATED)" in out


# --- Rule: empty categories in category_order skipped silently


def test_empty_category_in_order_is_silent():
    out = _help(_make(category_order=["Missing"]))
    assert "Missing" not in out


# --- Rule: no categories -> unchanged output


def test_no_categories_output_is_unchanged():
    @click.group()
    def cli():
        pass

    cli.add_command(click.Command("a", help="Alpha."))
    cli.add_command(click.Command("bb", help="Beta."))
    out = _help(cli)
    assert out.endswith("Commands:\n  a   Alpha.\n  bb  Beta.\n")


def test_category_named_commands_merges_with_default_section():
    @click.group()
    def cli():
        pass

    cli.add_command(click.Command("a"))
    cli.add_command(click.Command("b", help_category="Commands"))
    assert _headings(_help(cli)) == ["Commands:"]


# --- Rule: validation


@pytest.mark.parametrize("bad", [1, b"x", ["a"], True])
def test_help_category_must_be_str_or_none(bad):
    with pytest.raises(TypeError):
        click.Command("x", help_category=bad)
    with pytest.raises(TypeError):
        click.command(help_category=bad)(lambda: None)


def test_empty_help_category_raises_value_error():
    with pytest.raises(ValueError):
        click.Command("x", help_category="")


# --- Interaction: to_info_dict


def test_to_info_dict_includes_help_category():
    ctx = click.Context(click.Command("x", help_category="Setup"))
    assert ctx.to_info_dict()["command"]["help_category"] == "Setup"
    ctx = click.Context(click.Command("x"))
    assert ctx.to_info_dict()["command"]["help_category"] is None


# --- Interaction: CommandCollection sources


def test_command_collection_lists_source_categories():
    src = click.Group("src")
    src.add_command(click.Command("s1", help_category="FromSource"))
    own = click.Command("o1", help_category="Own")
    coll = click.CommandCollection("coll", sources=[src])
    coll.add_command(own)
    coll.category_order = ["Own"]
    out = _help(coll)
    assert _headings(out) == ["Own:", "FromSource:"]
    assert "FromSource:\n  s1" in out

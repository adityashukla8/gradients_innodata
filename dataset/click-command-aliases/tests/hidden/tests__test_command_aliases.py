"""Tests for command aliases.

A command can be given alternative names with ``aliases`` (on
``click.Command``, ``click.command``, ``click.group``, ``Group.command`` and
``Group.group``). ``Group.add_command`` registers every alias so that
``Group.get_command`` resolves it and the command can be invoked by it, with
``ctx.info_name`` set to the name that was typed. ``list_commands`` keeps
returning primary names only and help lists each command once as
``name (alias1, alias2)``. Clashing aliases raise ``ValueError``, "Did you
mean" suggestions and shell completion consider aliases, hidden commands'
aliases resolve but are never shown, ``to_info_dict`` reports aliases, and
replacing a command does not leave its aliases behind.
"""

import pytest

import click
from click.testing import CliRunner


def _make_cli():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=["rm", "del"])
    @click.argument("path")
    def remove(path):
        """Remove a file."""
        ctx = click.get_current_context()
        click.echo(f"remove {path} as {ctx.info_name}")

    @cli.command(aliases=["ls"])
    def list():
        """List files."""
        click.echo("list")

    @cli.command()
    def deploy():
        """Deploy it."""
        click.echo("deploy")

    return cli


def _completions(cli, args, incomplete):
    from click.shell_completion import ShellComplete

    comp = ShellComplete(cli, {}, cli.name, "_CLI_COMPLETE")
    return [c.value for c in comp.get_completions(args, incomplete)]


# --- Command.aliases attribute and defaults ---------------------------------


def test_aliases_default_is_empty_tuple():
    cmd = click.Command("remove")
    assert cmd.aliases == ()

    @click.command()
    def other():
        pass

    assert other.aliases == ()


@pytest.mark.parametrize(
    ("value", "expect"),
    [
        (["rm", "del"], ("rm", "del")),
        (("rm",), ("rm",)),
        ("rm", ("rm",)),
        (None, ()),
        ([], ()),
    ],
)
def test_aliases_are_stored_as_tuple(value, expect):
    assert click.Command("remove", aliases=value).aliases == expect


def test_decorators_accept_aliases():
    @click.command(aliases=["rm"])
    def remove():
        pass

    @click.group(aliases=["g"])
    def grp():
        pass

    @click.group()
    def cli():
        pass

    @cli.command(aliases=["ls"])
    def list_():
        pass

    @cli.group(aliases=["cfg"])
    def config():
        pass

    assert remove.aliases == ("rm",)
    assert grp.aliases == ("g",)
    assert list_.aliases == ("ls",)
    assert config.aliases == ("cfg",)


# --- Resolution and invocation by alias -------------------------------------


@pytest.mark.parametrize("typed", ["remove", "rm", "del"])
def test_invoke_by_name_or_alias_sets_info_name(typed):
    cli = _make_cli()
    result = CliRunner().invoke(cli, [typed, "x"])
    assert result.exit_code == 0, result.output
    assert result.output == f"remove x as {typed}\n"


def test_get_command_resolves_alias_to_same_command():
    cli = _make_cli()
    ctx = click.Context(cli)
    remove = cli.get_command(ctx, "remove")
    assert remove is not None
    assert cli.get_command(ctx, "rm") is remove
    assert cli.get_command(ctx, "del") is remove
    assert cli.get_command(ctx, "nope") is None


def test_alias_in_command_path_and_invoked_subcommand():
    @click.group()
    @click.pass_context
    def cli(ctx):
        click.echo(f"invoked {ctx.invoked_subcommand}")

    @cli.command(aliases=["rm"])
    @click.pass_context
    def remove(ctx):
        click.echo(ctx.command_path)
        click.echo(ctx.command.name)

    result = CliRunner().invoke(cli, ["rm"], prog_name="cli")
    assert result.exit_code == 0, result.output
    assert result.output == "invoked rm\ncli rm\nremove\n"


def test_alias_in_chained_group():
    @click.group(chain=True)
    def cli():
        pass

    @cli.command(aliases=["a"])
    def alpha():
        click.echo("alpha")

    @cli.command(aliases=["b"])
    def beta():
        click.echo("beta")

    result = CliRunner().invoke(cli, ["a", "beta", "b"])
    assert result.exit_code == 0, result.output
    assert result.output == "alpha\nbeta\nbeta\n"


def test_alias_with_token_normalize_func():
    @click.group(context_settings={"token_normalize_func": str.lower})
    def cli():
        pass

    @cli.command(aliases=["rm"])
    def remove():
        click.echo("removed")

    result = CliRunner().invoke(cli, ["RM"])
    assert result.exit_code == 0, result.output
    assert result.output == "removed\n"


def test_aliases_registered_from_group_constructor():
    remove = click.Command("remove", aliases=["rm"], callback=lambda: None)
    for commands in ([remove], {"remove": remove}):
        cli = click.Group("cli", commands=commands)
        assert cli.get_command(click.Context(cli), "rm") is remove


def test_alias_of_command_collection_source():
    src = click.Group("src")

    @src.command(aliases=["rm"])
    def remove():
        click.echo("removed")

    cli = click.CommandCollection("cli", sources=[src])
    result = CliRunner().invoke(cli, ["rm"])
    assert result.exit_code == 0, result.output
    assert result.output == "removed\n"
    assert "remove (rm)" in CliRunner().invoke(cli, ["--help"]).output


def test_alias_of_nested_group():
    @click.group()
    def cli():
        pass

    @cli.group(aliases=["cfg"])
    def config():
        pass

    @config.command(aliases=["s"])
    def show():
        click.echo("shown")

    result = CliRunner().invoke(cli, ["cfg", "s"])
    assert result.exit_code == 0, result.output
    assert result.output == "shown\n"


# --- list_commands and help listing -----------------------------------------


def test_list_commands_returns_primary_names_only():
    cli = _make_cli()
    assert cli.list_commands(click.Context(cli)) == ["deploy", "list", "remove"]


def test_help_lists_command_once_with_aliases():
    cli = _make_cli()
    result = CliRunner().invoke(cli, ["--help"])
    assert result.exit_code == 0
    lines = result.output.splitlines()
    commands = lines[lines.index("Commands:") + 1 :]
    assert [line.split()[0] for line in commands] == ["deploy", "list", "remove"]
    assert commands == [
        "  deploy            Deploy it.",
        "  list (ls)         List files.",
        "  remove (rm, del)  Remove a file.",
    ]
    assert result.output.count("rm") == 1


def test_help_short_help_truncated_with_alias_width():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=["a-very-long-alias-name"])
    def cmd():
        """Some short help that is quite long and has to be truncated at
        some point in the listing."""

    result = CliRunner().invoke(cli, ["--help"], terminal_width=60)
    row = next(
        line for line in result.output.splitlines() if "a-very-long-alias" in line
    )
    assert row.startswith("  cmd (a-very-long-alias-name)  ")
    assert row.endswith("...")
    assert len(row) <= 60


def test_subcommand_help_uses_typed_alias_in_usage():
    cli = _make_cli()
    result = CliRunner().invoke(cli, ["rm", "--help"], prog_name="cli")
    assert result.exit_code == 0
    assert result.output.startswith("Usage: cli rm [OPTIONS] PATH")


# --- Conflicts ---------------------------------------------------------------


def test_alias_conflicts_with_existing_command_name():
    cli = click.Group("cli")
    cli.add_command(click.Command("rm"))
    with pytest.raises(ValueError) as exc_info:
        cli.add_command(click.Command("remove", aliases=["rm"]))
    assert str(exc_info.value) == (
        "Alias 'rm' for command 'remove' conflicts with existing command 'rm'."
    )
    # The failed registration has no effect.
    ctx = click.Context(cli)
    assert cli.list_commands(ctx) == ["rm"]
    assert cli.get_command(ctx, "remove") is None


def test_alias_conflicts_with_existing_alias():
    cli = click.Group("cli")
    cli.add_command(click.Command("delete", aliases=["rm"]))
    with pytest.raises(ValueError) as exc_info:
        cli.add_command(click.Command("remove", aliases=["rm"]))
    assert str(exc_info.value) == (
        "Alias 'rm' for command 'remove' conflicts with existing alias 'rm' of"
        " command 'delete'."
    )


def test_name_conflicts_with_existing_alias():
    cli = click.Group("cli")
    cli.add_command(click.Command("remove", aliases=["rm"]))
    with pytest.raises(ValueError) as exc_info:
        cli.add_command(click.Command("rm"))
    assert str(exc_info.value) == (
        "Command 'rm' conflicts with existing alias 'rm' of command 'remove'."
    )


def test_alias_same_as_own_name():
    cli = click.Group("cli")
    with pytest.raises(ValueError) as exc_info:
        cli.add_command(click.Command("remove", aliases=["remove"]))
    assert str(exc_info.value) == (
        "Alias 'remove' for command 'remove' is the same as the command name."
    )


def test_conflict_raised_by_decorator():
    @click.group()
    def cli():
        pass

    @cli.command()
    def rm():
        pass

    with pytest.raises(ValueError, match="conflicts with existing command 'rm'"):

        @cli.command(aliases=["rm"])
        def remove():
            pass


def test_conflict_raised_by_group_constructor():
    a = click.Command("rm")
    b = click.Command("remove", aliases=["rm"])
    with pytest.raises(ValueError, match="conflicts with existing command 'rm'"):
        click.Group("cli", commands=[a, b])


def test_same_alias_in_different_groups_is_allowed():
    one = click.Group("one")
    two = click.Group("two")
    one.add_command(click.Command("remove", aliases=["rm"]))
    two.add_command(click.Command("delete", aliases=["rm"]))
    assert one.get_command(click.Context(one), "rm").name == "remove"
    assert two.get_command(click.Context(two), "rm").name == "delete"


# --- Did you mean suggestions ------------------------------------------------


def test_unknown_command_suggests_alias():
    cli = _make_cli()
    result = CliRunner().invoke(cli, ["lss"])
    assert result.exit_code == 2
    assert "No such command 'lss'." in result.output
    assert "Did you mean 'ls'?" in result.output


def test_unknown_command_suggests_names_and_aliases():
    import click.exceptions

    cli = _make_cli()
    ctx = click.Context(cli)
    with pytest.raises(click.exceptions.NoSuchCommand) as exc_info:
        cli.resolve_command(ctx, ["dell"])
    assert sorted(exc_info.value.possibilities) == ["del", "deploy"]


# --- Shell completion --------------------------------------------------------


@pytest.mark.parametrize(
    ("incomplete", "expect"),
    [
        ("", ["deploy", "list", "remove"]),
        ("r", ["remove"]),
        ("l", ["list"]),
        ("rm", ["rm"]),
        ("ls", ["ls"]),
        ("d", ["del", "deploy"]),
        ("x", []),
    ],
)
def test_completion_offers_alias_only_when_name_does_not_match(incomplete, expect):
    cli = _make_cli()
    assert sorted(_completions(cli, [], incomplete)) == expect


def test_completion_alias_help_is_command_short_help():
    from click.shell_completion import ShellComplete

    cli = _make_cli()
    comp = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE")
    items = comp.get_completions([], "rm")
    assert [(i.value, i.help) for i in items] == [("rm", "Remove a file.")]


def test_completion_in_chained_group_offers_alias():
    @click.group(chain=True)
    def cli():
        pass

    @cli.command(aliases=["x"])
    def alpha():
        pass

    @cli.command()
    def beta():
        pass

    assert _completions(cli, ["beta"], "x") == ["x"]
    assert _completions(cli, ["beta"], "a") == ["alpha"]


# --- Hidden commands ---------------------------------------------------------


def test_hidden_command_alias_resolves_but_is_not_shown():
    @click.group()
    def cli():
        pass

    @cli.command(hidden=True, aliases=["sec"])
    def secret():
        click.echo("secret")

    @cli.command()
    def shown():
        pass

    runner = CliRunner()
    result = runner.invoke(cli, ["sec"])
    assert result.exit_code == 0, result.output
    assert result.output == "secret\n"

    help_out = runner.invoke(cli, ["--help"]).output
    assert "sec" not in help_out

    assert _completions(cli, [], "s") == ["shown"]
    assert _completions(cli, [], "sec") == []


# --- to_info_dict ------------------------------------------------------------


def test_to_info_dict_includes_aliases_list():
    cli = _make_cli()
    ctx = click.Context(cli)
    info = cli.to_info_dict(ctx)
    assert list(info["commands"]) == ["deploy", "list", "remove"]
    assert info["commands"]["remove"]["aliases"] == ["rm", "del"]
    assert info["commands"]["list"]["aliases"] == ["ls"]
    assert "aliases" not in info["commands"]["deploy"]


def test_to_info_dict_omits_aliases_when_none():
    cmd = click.Command("plain")
    assert "aliases" not in cmd.to_info_dict(click.Context(cmd))


# --- add_command with a custom name, overriding and removing -----------------


def test_add_command_with_other_name_registers_aliases():
    cli = click.Group("cli")
    remove = click.Command(
        "remove", aliases=["rm"], help="Remove.", callback=lambda: None
    )
    cli.add_command(remove, name="other")
    ctx = click.Context(cli)
    assert cli.list_commands(ctx) == ["other"]
    assert cli.get_command(ctx, "other") is remove
    assert cli.get_command(ctx, "rm") is remove
    assert cli.get_command(ctx, "remove") is None
    assert "other (rm)" in CliRunner().invoke(cli, ["--help"]).output


def test_overriding_name_drops_old_aliases():
    cli = click.Group("cli")
    old = click.Command("remove", aliases=["rm", "del"], callback=lambda: None)
    new = click.Command("remove", aliases=["erase"], callback=lambda: None)
    cli.add_command(old)
    cli.add_command(new)
    ctx = click.Context(cli)
    assert cli.get_command(ctx, "remove") is new
    assert cli.get_command(ctx, "erase") is new
    assert cli.get_command(ctx, "rm") is None
    assert cli.get_command(ctx, "del") is None

    help_out = CliRunner().invoke(cli, ["--help"]).output
    assert "remove (erase)" in help_out
    assert "rm" not in help_out

    # The dropped alias can be registered by another command.
    cli.add_command(click.Command("delete", aliases=["rm"]))
    assert cli.get_command(ctx, "rm").name == "delete"


def test_overriding_name_with_same_aliases_is_allowed():
    cli = click.Group("cli")
    cli.add_command(click.Command("remove", aliases=["rm"]))
    new = click.Command("remove", aliases=["rm"])
    cli.add_command(new)
    assert cli.get_command(click.Context(cli), "rm") is new


def test_removing_command_drops_aliases():
    cli = _make_cli()
    del cli.commands["remove"]
    ctx = click.Context(cli)
    assert cli.get_command(ctx, "rm") is None
    assert cli.get_command(ctx, "del") is None

    runner = CliRunner()
    help_out = runner.invoke(cli, ["--help"]).output
    assert "rm" not in help_out
    assert "del" not in help_out
    assert runner.invoke(cli, ["rm", "x"]).exit_code == 2
    assert "rm" not in _completions(cli, [], "r")

    # The alias is free to use again.
    cli.add_command(click.Command("erase", aliases=["rm"]))
    assert cli.get_command(ctx, "rm").name == "erase"


def test_replacing_command_via_mapping_drops_aliases():
    cli = _make_cli()
    cli.commands["remove"] = click.Command("remove")
    ctx = click.Context(cli)
    assert cli.get_command(ctx, "rm") is None
    assert "remove (" not in CliRunner().invoke(cli, ["--help"]).output


def test_same_command_registered_without_aliases_twice_unchanged():
    cli = click.Group("cli")
    cmd = click.Command("a", callback=lambda: None)
    cli.add_command(cmd)
    cli.add_command(cmd, name="b")
    assert cli.list_commands(click.Context(cli)) == ["a", "b"]

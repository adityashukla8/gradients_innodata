"""Tests for recursive help-page export with ``CliRunner.collect_help``.

``CliRunner.collect_help(cli, include_hidden=False, prog_name=None, *, env=None,
color=False)`` walks a command and its nested groups depth-first and returns a
dict mapping each command path (``"cli sub leaf"``) to the text printed by
invoking that path with ``--help``. Hidden commands are skipped unless
requested, unresolvable listed names are skipped, rendering errors propagate,
and no command callback runs.
"""

import pytest

import click
from click.testing import CliRunner


def make_tree(calls=None):
    if calls is None:
        calls = []

    @click.group()
    def cli():
        """Root group."""
        calls.append("cli")

    @cli.command()
    @click.option("--count", type=int, help="How many.")
    def b(count):
        """Command b."""
        calls.append("b")

    @cli.group()
    def a():
        """Group a."""
        calls.append("a")

    @a.command()
    @click.argument("name")
    def leaf(name):
        """Leaf command."""
        calls.append("leaf")

    return cli


# --- Keys: depth-first order, list_commands order ---------------------------


def test_flat_group_keys():
    @click.group()
    def cli():
        pass

    @cli.command()
    def b():
        pass

    @cli.command()
    def a():
        pass

    pages = CliRunner().collect_help(cli)
    assert list(pages) == ["cli", "cli a", "cli b"]


def test_nested_depth_first_order():
    pages = CliRunner().collect_help(make_tree())
    assert list(pages) == ["cli", "cli a", "cli a leaf", "cli b"]


def test_follows_custom_list_commands_order():
    class Ordered(click.Group):
        def list_commands(self, ctx):
            return list(self.commands)

    @click.group(cls=Ordered)
    def cli():
        pass

    @cli.command()
    def zeta():
        pass

    @cli.command()
    def alpha():
        pass

    pages = CliRunner().collect_help(cli)
    assert list(pages) == ["cli", "cli zeta", "cli alpha"]


def test_single_command_returns_one_page():
    @click.command()
    def tool():
        """A tool."""

    pages = CliRunner().collect_help(tool)
    assert list(pages) == ["tool"]
    assert "A tool." in pages["tool"]


# --- Values equal the output of invoking the path with --help ---------------


@pytest.mark.parametrize(
    "path", ["cli", "cli a", "cli a leaf", "cli b"], ids=lambda p: p.replace(" ", "-")
)
def test_value_matches_help_invocation(path):
    runner = CliRunner()
    cli = make_tree()
    pages = runner.collect_help(cli)
    result = runner.invoke(cli, [*path.split()[1:], "--help"])
    assert result.exit_code == 0
    assert pages[path] == result.output


def test_usage_lines_contain_full_path():
    pages = CliRunner().collect_help(make_tree())
    assert pages["cli a leaf"].startswith("Usage: cli a leaf [OPTIONS] NAME\n")
    assert pages["cli b"].startswith("Usage: cli b [OPTIONS]\n")


def test_uses_runner_terminal_width():
    @click.command(help="word " * 60)
    def cli():
        pass

    runner = CliRunner()
    pages = runner.collect_help(cli)
    assert pages["cli"] == runner.invoke(cli, ["--help"]).output
    assert all(len(line) <= 80 for line in pages["cli"].splitlines())


@pytest.mark.parametrize("color", [False, True])
def test_color_matches_invoke(color):
    @click.command(help=click.style("Styled help.", fg="red"))
    def cli():
        pass

    runner = CliRunner()
    pages = runner.collect_help(cli, color=color)
    assert pages["cli"] == runner.invoke(cli, ["--help"], color=color).output
    assert ("\x1b[31m" in pages["cli"]) is color


def test_color_default_strips_ansi():
    @click.command(help=click.style("Styled help.", fg="red"))
    def cli():
        pass

    pages = CliRunner().collect_help(cli)
    assert "\x1b[" not in pages["cli"]
    assert "Styled help." in pages["cli"]


def test_env_overrides_apply(monkeypatch):
    import os

    monkeypatch.delenv("COLLECT_HELP_NOTE", raising=False)

    class EnvHelp(click.Command):
        def format_epilog(self, ctx, formatter):
            formatter.write_paragraph()
            formatter.write_text(os.environ.get("COLLECT_HELP_NOTE", "unset"))

    cli = EnvHelp("cli")
    runner = CliRunner(env={"COLLECT_HELP_NOTE": "from runner"})
    assert runner.collect_help(cli)["cli"].endswith("from runner\n")
    env = {"COLLECT_HELP_NOTE": "from call"}
    pages = runner.collect_help(cli, env=env)
    assert pages["cli"].endswith("from call\n")
    assert pages["cli"] == runner.invoke(cli, ["--help"], env=env).output
    assert "COLLECT_HELP_NOTE" not in os.environ


# --- Hidden commands ---------------------------------------------------------


def make_hidden_tree():
    @click.group()
    def cli():
        pass

    @cli.command()
    def shown():
        pass

    @cli.command(hidden=True)
    def secret():
        pass

    @cli.group(hidden=True)
    def internal():
        pass

    @internal.command()
    def tool():
        pass

    return cli


def test_hidden_skipped_by_default():
    pages = CliRunner().collect_help(make_hidden_tree())
    assert list(pages) == ["cli", "cli shown"]


def test_hidden_included_when_requested():
    pages = CliRunner().collect_help(make_hidden_tree(), include_hidden=True)
    assert list(pages) == [
        "cli",
        "cli internal",
        "cli internal tool",
        "cli secret",
        "cli shown",
    ]


def test_hidden_root_is_always_included():
    @click.group(hidden=True)
    def cli():
        pass

    @cli.command()
    def sub():
        pass

    assert list(CliRunner().collect_help(cli)) == ["cli", "cli sub"]


# --- prog_name ---------------------------------------------------------------


def test_prog_name_overrides_keys_and_usage():
    runner = CliRunner()
    cli = make_tree()
    pages = runner.collect_help(cli, prog_name="tool")
    assert list(pages) == ["tool", "tool a", "tool a leaf", "tool b"]
    assert pages["tool a leaf"].startswith("Usage: tool a leaf [OPTIONS] NAME\n")
    expected = runner.invoke(cli, ["a", "leaf", "--help"], prog_name="tool").output
    assert pages["tool a leaf"] == expected


def test_default_prog_name_for_unnamed_command():
    cli = click.Group()
    cli.add_command(click.Command("sub"))
    pages = CliRunner().collect_help(cli)
    assert list(pages) == ["root", "root sub"]
    assert pages["root"].startswith("Usage: root [OPTIONS] COMMAND [ARGS]...\n")


def test_default_prog_name_uses_get_default_prog_name():
    class Runner(CliRunner):
        def get_default_prog_name(self, cli):
            return "custom"

    pages = Runner().collect_help(make_tree())
    assert list(pages)[0] == "custom"
    assert pages["custom b"].startswith("Usage: custom b [OPTIONS]\n")


# --- Listed names that get_command cannot resolve ----------------------------


def test_missing_command_is_skipped():
    class Lazy(click.Group):
        def list_commands(self, ctx):
            return ["ghost", *super().list_commands(ctx)]

        def get_command(self, ctx, cmd_name):
            if cmd_name == "ghost":
                return None
            return super().get_command(ctx, cmd_name)

    @click.group(cls=Lazy)
    def cli():
        pass

    @cli.command()
    def real():
        pass

    pages = CliRunner().collect_help(cli)
    assert list(pages) == ["cli", "cli real"]


# --- Errors propagate --------------------------------------------------------


def test_help_rendering_error_propagates():
    class Broken(click.Command):
        def format_help(self, ctx, formatter):
            raise RuntimeError("cannot render")

    @click.group()
    def cli():
        pass

    cli.add_command(Broken("bad"))

    with pytest.raises(RuntimeError, match="cannot render"):
        CliRunner().collect_help(cli)


def test_error_propagates_even_with_catch_exceptions():
    @click.command()
    def cli():
        pass

    def boom(ctx):
        raise ValueError("boom")

    cli.get_help = boom

    with pytest.raises(ValueError, match="boom"):
        CliRunner(catch_exceptions=True).collect_help(cli)


# --- No callbacks invoked ----------------------------------------------------


def test_does_not_invoke_command_callbacks():
    calls = []
    pages = CliRunner().collect_help(make_tree(calls))
    assert len(pages) == 4
    assert calls == []


def test_required_params_do_not_fail():
    @click.group()
    @click.option("--token", required=True)
    def cli(token):
        raise AssertionError("callback must not run")

    @cli.command()
    @click.argument("src")
    @click.argument("dst")
    def copy(src, dst):
        raise AssertionError("callback must not run")

    pages = CliRunner().collect_help(cli)
    assert list(pages) == ["cli", "cli copy"]
    assert pages["cli copy"].startswith("Usage: cli copy [OPTIONS] SRC DST\n")

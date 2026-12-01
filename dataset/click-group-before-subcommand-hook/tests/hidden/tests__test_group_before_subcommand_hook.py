"""Tests for ``Group.before_invoke``.

``@group.before_invoke`` registers a callback ``f(ctx)`` that runs after the
group's own callback and immediately before each direct subcommand's callback.
The callback receives the subcommand's context. Callbacks are stored in
``Group.before_invoke_callbacks`` and run in registration order, once per
subcommand in chain mode. They do not run when the group is invoked without a
subcommand, for subcommands of nested groups, or for ``--help``. An exception
raised by a callback aborts the subcommand.
"""

import pytest

import click

# --- Registration: decorator returns f unchanged, default is empty ---------


def test_default_callbacks_empty():
    @click.group()
    def cli():
        pass

    assert list(cli.before_invoke_callbacks) == []


def test_before_invoke_returns_function_unchanged():
    @click.group()
    def cli():
        pass

    def hook(ctx):
        pass

    result = cli.before_invoke(hook)
    assert result is hook
    assert list(cli.before_invoke_callbacks) == [hook]


def test_independent_between_groups():
    @click.group()
    def a():
        pass

    @click.group()
    def b():
        pass

    @a.before_invoke
    def hook(ctx):
        pass

    assert list(b.before_invoke_callbacks) == []


def test_group_without_hooks_runs_normally(runner):
    @click.group()
    def cli():
        click.echo("group")

    @cli.command()
    def sub():
        click.echo("sub")

    result = runner.invoke(cli, ["sub"])
    assert result.exit_code == 0
    assert result.output == "group\nsub\n"


# --- Ordering: after group callback, before subcommand, registration order --


def test_hooks_run_in_order_between_group_and_subcommand(runner):
    @click.group()
    def cli():
        click.echo("group")

    @cli.before_invoke
    def first(ctx):
        click.echo("hook1")

    @cli.before_invoke
    def second(ctx):
        click.echo("hook2")

    @cli.command()
    def sub():
        click.echo("sub")

    result = runner.invoke(cli, ["sub"])
    assert result.exit_code == 0, result.output
    assert result.output == "group\nhook1\nhook2\nsub\n"


def test_hook_return_value_ignored(runner):
    @click.group()
    def cli():
        pass

    @cli.before_invoke
    def hook(ctx):
        return "ignored"

    @cli.command()
    def sub():
        return 42

    assert cli.main(["sub"], standalone_mode=False) == 42


# --- Context: hook receives the subcommand's context -------------------------


def test_hook_receives_subcommand_context(runner):
    seen = {}

    @click.group()
    @click.option("--user", default="anon")
    def cli(user):
        pass

    @cli.before_invoke
    def hook(ctx):
        seen["command"] = ctx.command
        seen["info_name"] = ctx.info_name
        seen["params"] = dict(ctx.params)
        seen["parent_command"] = ctx.parent.command
        seen["parent_params"] = dict(ctx.parent.params)
        seen["invoked_subcommand"] = ctx.parent.invoked_subcommand
        seen["current"] = click.get_current_context() is ctx

    @cli.command()
    @click.option("--count", type=int, default=1)
    def sub(count):
        pass

    result = runner.invoke(cli, ["--user", "bob", "sub", "--count", "3"])
    assert result.exit_code == 0, result.output
    assert seen["command"] is sub
    assert seen["info_name"] == "sub"
    assert seen["params"] == {"count": 3}
    assert seen["parent_command"] is cli
    assert seen["parent_params"] == {"user": "bob"}
    assert seen["invoked_subcommand"] == "sub"
    assert seen["current"] is True


def test_hook_can_share_state_via_obj(runner):
    @click.group()
    @click.pass_context
    def cli(ctx):
        ctx.obj = {"calls": []}

    @cli.before_invoke
    def hook(ctx):
        ctx.obj["calls"].append(ctx.info_name)
        ctx.obj["token"] = "secret"

    @cli.command()
    @click.pass_obj
    def sub(obj):
        click.echo(f"{obj['calls']} {obj['token']}")

    result = runner.invoke(cli, ["sub"])
    assert result.exit_code == 0, result.output
    assert result.output == "['sub'] secret\n"


# --- Chain mode: once per subcommand, just before it --------------------------


def test_chain_mode_runs_before_each_subcommand(runner):
    @click.group(chain=True)
    def cli():
        click.echo("group")

    @cli.before_invoke
    def hook(ctx):
        click.echo(f"before {ctx.info_name} {ctx.params}")

    @cli.command()
    @click.argument("x")
    def a(x):
        click.echo(f"a {x}")

    @cli.command()
    def b():
        click.echo("b")

    result = runner.invoke(cli, ["a", "1", "b", "a", "2"])
    assert result.exit_code == 0, result.output
    assert result.output == (
        "group\n"
        "before a {'x': '1'}\n"
        "a 1\n"
        "before b {}\n"
        "b\n"
        "before a {'x': '2'}\n"
        "a 2\n"
    )


def test_chain_mode_result_callback_after_hooks(runner):
    @click.group(chain=True)
    def cli():
        pass

    @cli.before_invoke
    def hook(ctx):
        click.echo("hook")

    @cli.result_callback()
    def done(results):
        click.echo(f"results {results}")

    @cli.command()
    def a():
        return 1

    @cli.command()
    def b():
        return 2

    result = runner.invoke(cli, ["a", "b"])
    assert result.exit_code == 0, result.output
    assert result.output == "hook\nhook\nresults [1, 2]\n"


# --- No subcommand: hooks not run with invoke_without_command ----------------


@pytest.mark.parametrize("chain", [False, True])
def test_not_run_without_subcommand(runner, chain):
    calls = []

    @click.group(invoke_without_command=True, chain=chain)
    def cli():
        click.echo("group")

    @cli.before_invoke
    def hook(ctx):
        calls.append(ctx)

    @cli.command()
    def sub():
        pass

    result = runner.invoke(cli, [])
    assert result.exit_code == 0, result.output
    assert result.output == "group\n"
    assert calls == []


# --- Errors: an exception in a hook aborts the subcommand --------------------


def test_usage_error_aborts_subcommand(runner):
    @click.group()
    def cli():
        click.echo("group")

    @cli.before_invoke
    def hook(ctx):
        raise click.UsageError("Not authorized.", ctx)

    @cli.before_invoke
    def later(ctx):
        click.echo("later hook")

    @cli.command()
    def sub():
        click.echo("sub")

    result = runner.invoke(cli, ["sub"])
    assert result.exit_code == 2
    assert result.output == (
        "group\n"
        "Usage: cli sub [OPTIONS]\n"
        "Try 'cli sub --help' for help.\n"
        "\n"
        "Error: Not authorized.\n"
    )


def test_click_exception_exit_code(runner):
    @click.group()
    def cli():
        pass

    @cli.before_invoke
    def hook(ctx):
        raise click.ClickException("denied")

    @cli.command()
    def sub():
        click.echo("ran")

    result = runner.invoke(cli, ["sub"])
    assert result.exit_code == 1
    assert result.output == "Error: denied\n"


def test_abort_in_hook(runner):
    @click.group()
    def cli():
        pass

    @cli.before_invoke
    def hook(ctx):
        raise click.Abort()

    @cli.command()
    def sub():
        click.echo("ran")

    result = runner.invoke(cli, ["sub"])
    assert result.exit_code == 1
    assert result.output == "Aborted!\n"


def test_exception_propagates_without_standalone():
    @click.group()
    def cli():
        pass

    @cli.before_invoke
    def hook(ctx):
        raise ValueError("boom")

    @cli.command()
    def sub():
        raise AssertionError("subcommand must not run")

    with pytest.raises(ValueError, match="boom"):
        cli.main(["sub"], standalone_mode=False)


def test_chain_error_stops_remaining_subcommands(runner):
    @click.group(chain=True)
    def cli():
        pass

    @cli.before_invoke
    def hook(ctx):
        if ctx.info_name == "b":
            raise click.ClickException("no b")

    @cli.command()
    def a():
        click.echo("a")

    @cli.command()
    def b():
        click.echo("b")

    @cli.command()
    def c():
        click.echo("c")

    result = runner.invoke(cli, ["a", "b", "c"])
    assert result.exit_code == 1
    assert result.output == "a\nError: no b\n"


def test_hook_exception_runs_subcontext_cleanup(runner):
    events = []

    @click.group()
    def cli():
        pass

    @cli.before_invoke
    def hook(ctx):
        ctx.call_on_close(lambda: events.append("closed"))
        raise click.ClickException("fail")

    @cli.command()
    def sub():
        pass

    result = runner.invoke(cli, ["sub"])
    assert result.exit_code == 1
    assert events == ["closed"]


# --- Nesting: hooks fire only for the group's direct subcommands -------------


def test_nested_group_hooks_only_direct_subcommands(runner):
    @click.group()
    def cli():
        pass

    @cli.before_invoke
    def outer_hook(ctx):
        click.echo(f"outer {ctx.info_name}")

    @cli.group()
    def inner():
        click.echo("inner group")

    @inner.before_invoke
    def inner_hook(ctx):
        click.echo(f"inner {ctx.info_name}")

    @inner.command()
    def leaf():
        click.echo("leaf")

    result = runner.invoke(cli, ["inner", "leaf"])
    assert result.exit_code == 0, result.output
    assert result.output == "outer inner\ninner group\ninner leaf\nleaf\n"


# --- Help: hooks not triggered by --help on the subcommand -------------------


@pytest.mark.parametrize("chain", [False, True])
def test_not_run_for_subcommand_help(runner, chain):
    calls = []

    @click.group(chain=chain)
    def cli():
        pass

    @cli.before_invoke
    def hook(ctx):
        calls.append(ctx.info_name)

    @cli.command()
    def sub():
        """Sub help text."""

    result = runner.invoke(cli, ["sub", "--help"])
    assert result.exit_code == 0, result.output
    assert "Sub help text." in result.output
    assert calls == []


def test_not_run_for_group_help(runner):
    calls = []

    @click.group()
    def cli():
        pass

    @cli.before_invoke
    def hook(ctx):
        calls.append(ctx.info_name)

    @cli.command()
    def sub():
        pass

    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert calls == []

"""Tests for conditionally required options (``Option(required_if=...)``).

``required_if`` maps parameter names to values. When every referenced parameter
has the given value (after type conversion and callbacks), the option becomes
required and a missing value fails with ``MissingParameter``:

    Error: Missing option '--host' (required when '--mode' is 'remote').

Referenced parameters are processed before the option that references them, so
the result does not depend on declaration or invocation order. Values from the
command line, an environment variable, ``default_map`` or ``default`` satisfy
the requirement. A prompting option only prompts when the conditions hold.
Unknown or cyclic references, an empty mapping, and combining with
``required=True`` raise ``TypeError``.
"""

import pytest

import click
from click.testing import CliRunner


def _make_deploy(host_first=True, **host_attrs):
    host = click.Option(["--host"], required_if={"mode": "remote"}, **host_attrs)
    mode = click.Option(["--mode"], type=click.Choice(["local", "remote"]))
    params = [host, mode] if host_first else [mode, host]

    def callback(host, mode):
        click.echo(f"mode={mode!r} host={host!r}")

    return click.Command("deploy", params=params, callback=callback)


# --- Rule: the option is required when the condition holds ------------------


def test_missing_when_condition_holds():
    result = CliRunner().invoke(_make_deploy(), ["--mode", "remote"])
    assert result.exit_code == 2
    assert (
        "Error: Missing option '--host' (required when '--mode' is 'remote')."
        in result.output
    )


def test_provided_when_condition_holds():
    result = CliRunner().invoke(_make_deploy(), ["--mode", "remote", "--host", "x"])
    assert result.exit_code == 0, result.output
    assert result.output == "mode='remote' host='x'\n"


def test_missing_parameter_exception_raised():
    cmd = _make_deploy()

    with pytest.raises(click.MissingParameter) as exc_info:
        cmd.make_context("deploy", ["--mode", "remote"])

    assert exc_info.value.param is cmd.params[0]
    assert exc_info.value.format_message() == (
        "Missing option '--host' (required when '--mode' is 'remote')."
    )


# --- Rule: the option is optional when the condition does not hold ----------


@pytest.mark.parametrize("args", [["--mode", "local"], []])
def test_not_required_when_condition_fails(args):
    result = CliRunner().invoke(_make_deploy(), args)
    assert result.exit_code == 0, result.output
    assert "host=None" in result.output


def test_expected_none_matches_absent_parameter():
    @click.command()
    @click.option("--mode")
    @click.option("--host", required_if={"mode": None})
    def cli(mode, host):
        click.echo(f"host={host}")

    runner = CliRunner()
    result = runner.invoke(cli, [])
    assert result.exit_code == 2
    assert "Missing option '--host' (required when '--mode' is None)." in (
        result.output
    )
    assert runner.invoke(cli, ["--mode", "a"]).output == "host=None\n"


# --- Rule: comparison uses the converted value, independent of order -------


@pytest.mark.parametrize("host_first", [True, False])
@pytest.mark.parametrize(
    "args", [["--mode", "remote"], ["--mode=remote"], ["--mode", "REMOTE"]]
)
def test_independent_of_declaration_order(host_first, args):
    host = click.Option(["--host"], required_if={"mode": "remote"})
    # The case-insensitive choice converts "REMOTE" to "remote".
    mode = click.Option(
        ["--mode"], type=click.Choice(["local", "remote"], case_sensitive=False)
    )
    params = [host, mode] if host_first else [mode, host]
    cmd = click.Command("deploy", params=params)
    result = CliRunner().invoke(cmd, args)
    assert result.exit_code == 2
    assert "(required when '--mode' is 'remote')" in result.output


@pytest.mark.parametrize("host_first", [True, False])
def test_independent_of_invocation_order(host_first):
    cmd = _make_deploy(host_first=host_first)
    runner = CliRunner()
    result = runner.invoke(cmd, ["--host", "h", "--mode", "remote"])
    assert result.output == "mode='remote' host='h'\n"
    result = runner.invoke(cmd, ["--mode", "remote", "--host", "h"])
    assert result.output == "mode='remote' host='h'\n"


@pytest.mark.parametrize("raw, required", [("3", True), ("03", True), ("4", False)])
def test_compares_converted_value(raw, required):
    @click.command()
    @click.option("--out", required_if={"level": 3})
    @click.option("--level", type=int)
    def cli(out, level):
        click.echo(f"out={out}")

    result = CliRunner().invoke(cli, ["--level", raw])

    if required:
        assert result.exit_code == 2
        assert "Missing option '--out' (required when '--level' is 3)." in (
            result.output
        )
    else:
        assert result.exit_code == 0
        assert result.output == "out=None\n"


def test_compares_value_returned_by_callback():
    @click.command()
    @click.option("--out", required_if={"mode": "remote"})
    @click.option("--mode", callback=lambda ctx, param, value: value.lower())
    def cli(out, mode):
        pass

    result = CliRunner().invoke(cli, ["--mode", "REMOTE"])
    assert result.exit_code == 2
    assert "(required when '--mode' is 'remote')" in result.output


def test_bool_flag_and_argument_reference():
    @click.command()
    @click.option("--reason", required_if={"force": True, "target": "prod"})
    @click.option("--force/--no-force")
    @click.argument("target")
    def cli(reason, force, target):
        click.echo(f"reason={reason}")

    runner = CliRunner()
    result = runner.invoke(cli, ["--force", "prod"])
    assert result.exit_code == 2
    assert (
        "Missing option '--reason' (required when '--force' is True and"
        " 'TARGET' is 'prod')." in result.output
    )
    assert runner.invoke(cli, ["--no-force", "prod"]).output == "reason=None\n"
    assert runner.invoke(cli, ["--force", "dev"]).output == "reason=None\n"


def test_referencing_option_callback_not_called_on_error():
    calls = []

    @click.command()
    @click.option(
        "--host",
        required_if={"mode": "remote"},
        callback=lambda ctx, param, value: calls.append(value) or value,
    )
    @click.option("--mode")
    def cli(host, mode):
        pass

    runner = CliRunner()
    assert runner.invoke(cli, ["--mode", "remote"]).exit_code == 2
    assert calls == []
    assert runner.invoke(cli, ["--mode", "local"]).exit_code == 0
    assert calls == [None]


# --- Rule: multiple entries are AND-ed --------------------------------------


@pytest.mark.parametrize(
    "args, required",
    [
        (["--mode", "remote", "--region", "eu"], True),
        (["--mode", "remote", "--region", "us"], False),
        (["--mode", "local", "--region", "eu"], False),
        (["--mode", "remote"], False),
        ([], False),
    ],
)
def test_conditions_are_and_ed(args, required):
    @click.command()
    @click.option("--host", required_if={"mode": "remote", "region": "eu"})
    @click.option("--mode")
    @click.option("--region")
    def cli(host, mode, region):
        click.echo(f"host={host}")

    result = CliRunner().invoke(cli, args)

    if required:
        assert result.exit_code == 2
        assert (
            "Error: Missing option '--host' (required when '--mode' is 'remote'"
            " and '--region' is 'eu')." in result.output
        )
    else:
        assert result.exit_code == 0, result.output
        assert result.output == "host=None\n"


# --- Rule: default_map, envvar and default satisfy the requirement ---------


@pytest.mark.parametrize(
    "host_attrs, invoke_kwargs, expected",
    [
        ({"default": "d"}, {}, "d"),
        ({"default": lambda: "c"}, {}, "c"),
        ({"envvar": "DEPLOY_HOST"}, {"env": {"DEPLOY_HOST": "e"}}, "e"),
        ({}, {"default_map": {"host": "m"}}, "m"),
        ({}, {"auto_envvar_prefix": "APP", "env": {"APP_HOST": "a"}}, "a"),
    ],
)
def test_other_value_sources_satisfy(host_attrs, invoke_kwargs, expected):
    cmd = _make_deploy(**host_attrs)
    result = CliRunner().invoke(cmd, ["--mode", "remote"], **invoke_kwargs)
    assert result.exit_code == 0, result.output
    assert result.output == f"mode='remote' host={expected!r}\n"


def test_multiple_option_empty_is_missing():
    @click.command()
    @click.option("--tag", multiple=True, required_if={"mode": "remote"})
    @click.option("--mode")
    def cli(tag, mode):
        click.echo(f"tag={tag}")

    runner = CliRunner()
    result = runner.invoke(cli, ["--mode", "remote"])
    assert result.exit_code == 2
    assert "Missing option '--tag' (required when '--mode' is 'remote')." in (
        result.output
    )
    assert runner.invoke(cli, ["--mode", "local"]).output == "tag=()\n"
    result = runner.invoke(cli, ["--mode", "remote", "--tag", "a"])
    assert result.output == "tag=('a',)\n"


def test_show_envvar_in_hint():
    cmd = _make_deploy(envvar="DEPLOY_HOST", show_envvar=True)
    result = CliRunner().invoke(cmd, ["--mode", "remote"])
    assert (
        "Missing option '--host' (env var: 'DEPLOY_HOST')"
        " (required when '--mode' is 'remote')." in result.output
    )


def test_resilient_parsing_does_not_fail():
    ctx = _make_deploy().make_context(
        "deploy", ["--mode", "remote"], resilient_parsing=True
    )
    assert ctx.params["host"] is None
    assert ctx.params["mode"] == "remote"


# --- Rule: prompts only happen when the condition holds ---------------------


def test_prompt_skipped_when_condition_fails():
    cmd = _make_deploy(prompt=True)
    result = CliRunner().invoke(cmd, ["--mode", "local"], input="")
    assert result.exit_code == 0, result.output
    assert result.output == "mode='local' host=None\n"


@pytest.mark.parametrize("host_first", [True, False])
def test_prompt_when_condition_holds(host_first):
    cmd = _make_deploy(host_first=host_first, prompt=True)
    result = CliRunner().invoke(cmd, ["--mode", "remote"], input="srv\n")
    assert result.exit_code == 0, result.output
    assert result.output == "Host: srv\nmode='remote' host='srv'\n"


# --- Rule: Option.required_if attribute and Option.required_if_met ----------


def test_required_if_attribute():
    assert click.Option(["--host"]).required_if is None
    conditions = {"mode": "remote"}
    opt = click.Option(["--host"], required_if=conditions)
    assert opt.required_if == {"mode": "remote"}
    conditions["mode"] = "local"
    assert opt.required_if == {"mode": "remote"}
    assert opt.required is False


def test_required_if_met():
    host = click.Option(["--host"], required_if={"mode": "remote", "n": 1})
    cmd = click.Command("c", params=[host, click.Option(["--mode"])])
    ctx = click.Context(cmd)
    assert host.required_if_met(ctx) is False
    ctx.params.update(mode="remote", n=1)
    assert host.required_if_met(ctx) is True
    ctx.params["n"] = 2
    assert host.required_if_met(ctx) is False
    assert click.Option(["--x"]).required_if_met(ctx) is False


# --- Rule: configuration errors raise TypeError ----------------------------


def test_required_and_required_if_conflict():
    with pytest.raises(TypeError, match=r"'required' and 'required_if' cannot be"):
        click.Option(["--host"], required=True, required_if={"mode": "remote"})


def test_empty_required_if_rejected():
    with pytest.raises(TypeError, match=r"'required_if' must not be empty\."):
        click.Option(["--host"], required_if={})


def test_unknown_parameter_name():
    @click.command()
    @click.option("--host", required_if={"nope": "remote"})
    @click.option("--mode")
    def cli(host, mode):
        pass

    with pytest.raises(TypeError) as exc_info:
        cli.main(["--mode", "remote"], standalone_mode=False)

    assert str(exc_info.value) == (
        "Option 'host' references unknown parameter 'nope' in 'required_if'."
    )


@pytest.mark.parametrize(
    "decls",
    [
        [("--a", {"a": "x"})],
        [("--a", {"b": "x"}), ("--b", {"a": "x"})],
    ],
)
def test_cyclic_reference(decls):
    params = [click.Option([decl], required_if=cond) for decl, cond in decls]
    cmd = click.Command("c", params=params)

    with pytest.raises(TypeError, match=r"has a cyclic 'required_if' reference"):
        cmd.make_context("c", [])


def test_chained_references():
    @click.command()
    @click.option("--key", required_if={"host": "secure"})
    @click.option("--host", required_if={"mode": "remote"})
    @click.option("--mode")
    def cli(key, host, mode):
        click.echo(f"{mode} {host} {key}")

    runner = CliRunner()
    result = runner.invoke(cli, ["--host", "secure"])
    assert "Missing option '--key' (required when '--host' is 'secure')." in (
        result.output
    )
    result = runner.invoke(cli, ["--key", "k", "--mode", "remote"])
    assert "Missing option '--host' (required when '--mode' is 'remote')." in (
        result.output
    )
    result = runner.invoke(cli, ["--key", "k", "--host", "secure", "--mode", "x"])
    assert result.output == "x secure k\n"

"""Tests for limiting prompt retry attempts.

``click.prompt`` accepts ``max_attempts`` (default ``None``, unlimited).
Each invalid answer (a conversion error) or confirmation mismatch counts
as a failed attempt. Once ``max_attempts`` attempts have failed, the
error for the last one is shown and :exc:`click.Abort` is raised. Empty
input re-prompted for lack of a default does not count. A value below
``1`` raises ``ValueError("max_attempts must be at least 1.")``.

``click.Option`` accepts ``prompt_max_attempts`` which is passed to the
prompt, so a command aborts with ``Aborted!`` and exit code 1.

Every test feeds a valid value *after* the allowed attempts, so an abort
is caused by the limit and not by running out of input.
"""

import pytest

import click


def _prompt_cli(**prompt_kwargs):
    @click.command()
    def cli():
        value = click.prompt("Value", **prompt_kwargs)
        click.echo(f"got={value!r}")

    return cli


# --- Default: unlimited attempts --------------------------------------------


def test_default_is_unlimited(runner):
    cli = _prompt_cli(type=int)
    bad = "x\n" * 20
    result = runner.invoke(cli, input=f"{bad}5\n")
    assert result.exit_code == 0
    assert result.output.count("Error:") == 20
    assert "got=5" in result.output


def test_explicit_none_is_unlimited(runner):
    cli = _prompt_cli(type=int, max_attempts=None)
    result = runner.invoke(cli, input="x\ny\nz\n7\n")
    assert result.exit_code == 0
    assert result.output.count("Error:") == 3
    assert "got=7" in result.output


def test_option_default_is_unlimited(runner):
    @click.command()
    @click.option("--n", prompt=True, type=int)
    def cli(n):
        click.echo(f"got={n!r}")

    result = runner.invoke(cli, input="a\nb\nc\nd\n4\n")
    assert result.exit_code == 0
    assert result.output.count("Error:") == 4
    assert "got=4" in result.output


# --- Invalid answers exhaust the limit and raise Abort ----------------------


def test_two_invalid_answers_abort(runner):
    cli = _prompt_cli(type=int, max_attempts=2)
    result = runner.invoke(cli, input="x\ny\n5\n")
    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert "Error: 'x' is not a valid integer." in result.output
    assert "Error: 'y' is not a valid integer." in result.output
    assert result.output.count("Error:") == 2
    assert "Aborted!" in result.output
    assert "got=" not in result.output


def test_abort_raised_directly(monkeypatch):
    answers = iter(["x", "y", "5"])
    monkeypatch.setattr(click.termui, "visible_prompt_func", lambda _: next(answers))
    with pytest.raises(click.Abort):
        click.prompt("Value", type=int, max_attempts=2)
    # The third answer was never read.
    assert next(answers) == "5"


@pytest.mark.parametrize("max_attempts", [1, 2, 3, 5])
def test_number_of_errors_matches_limit(runner, max_attempts):
    cli = _prompt_cli(type=int, max_attempts=max_attempts)
    bad = "x\n" * max_attempts
    result = runner.invoke(cli, input=f"{bad}5\n")
    assert result.exit_code == 1
    assert result.output.count("Error: 'x' is not a valid integer.") == max_attempts
    assert "got=" not in result.output


def test_value_proc_errors_count(runner):
    def proc(value):
        if value != "ok":
            raise click.BadParameter(f"{value} is not ok")
        return value

    cli = _prompt_cli(value_proc=proc, max_attempts=2)
    result = runner.invoke(cli, input="a\nb\nok\n")
    assert result.exit_code == 1
    assert "Error: a is not ok" in result.output
    assert "Error: b is not ok" in result.output


def test_limit_applies_to_err_stream(runner):
    cli = _prompt_cli(type=int, max_attempts=1, err=True)
    result = runner.invoke(cli, input="x\n5\n")
    assert result.exit_code == 1
    assert "Error: 'x' is not a valid integer." in result.stderr
    assert "Error:" not in result.stdout


# --- A valid value on the last allowed attempt is returned ------------------


@pytest.mark.parametrize("max_attempts", [1, 2, 3])
def test_valid_on_last_attempt(runner, max_attempts):
    cli = _prompt_cli(type=int, max_attempts=max_attempts)
    bad = "x\n" * (max_attempts - 1)
    result = runner.invoke(cli, input=f"{bad}42\n")
    assert result.exit_code == 0
    assert result.output.count("Error:") == max_attempts - 1
    assert "got=42" in result.output


def test_default_used_within_limit(runner):
    cli = _prompt_cli(type=int, default=9, max_attempts=2)
    result = runner.invoke(cli, input="x\n\n")
    assert result.exit_code == 0
    assert "got=9" in result.output


# --- Confirmation mismatches count as failed attempts -----------------------


def test_confirmation_mismatches_abort(runner):
    cli = _prompt_cli(confirmation_prompt=True, max_attempts=2)
    result = runner.invoke(cli, input="a\nb\nc\nd\ne\ne\n")
    assert result.exit_code == 1
    assert result.output.count("Error: The two entered values do not match.") == 2
    assert "Aborted!" in result.output
    assert "got=" not in result.output


def test_confirmation_match_on_last_attempt(runner):
    cli = _prompt_cli(confirmation_prompt=True, max_attempts=2)
    result = runner.invoke(cli, input="a\nb\ne\ne\n")
    assert result.exit_code == 0
    assert result.output.count("Error: The two entered values do not match.") == 1
    assert "got='e'" in result.output


def test_invalid_and_mismatch_share_budget(runner):
    cli = _prompt_cli(type=int, confirmation_prompt=True, max_attempts=2)
    # Attempt 1: conversion error. Attempt 2: confirmation mismatch.
    result = runner.invoke(cli, input="x\n1\n2\n3\n3\n")
    assert result.exit_code == 1
    assert "Error: 'x' is not a valid integer." in result.output
    assert "Error: The two entered values do not match." in result.output
    assert "got=" not in result.output


# --- Empty input without a default does not consume an attempt -------------


def test_empty_input_does_not_count(runner):
    cli = _prompt_cli(type=int, max_attempts=1)
    result = runner.invoke(cli, input="\n\n\n\n8\n")
    assert result.exit_code == 0
    assert "Error:" not in result.output
    assert "got=8" in result.output


def test_empty_input_between_failures_does_not_count(runner):
    cli = _prompt_cli(type=int, max_attempts=2)
    result = runner.invoke(cli, input="x\n\n\n8\n")
    assert result.exit_code == 0
    assert result.output.count("Error:") == 1
    assert "got=8" in result.output


def test_empty_confirmation_does_not_count(runner):
    cli = _prompt_cli(confirmation_prompt=True, max_attempts=1)
    result = runner.invoke(cli, input="a\n\n\na\n")
    assert result.exit_code == 0
    assert "Error:" not in result.output
    assert "got='a'" in result.output


# --- max_attempts below 1 raises ValueError ---------------------------------


@pytest.mark.parametrize("max_attempts", [0, -1, -10])
def test_prompt_invalid_max_attempts(max_attempts):
    with pytest.raises(ValueError, match=r"^max_attempts must be at least 1\.$"):
        click.prompt("Value", max_attempts=max_attempts)


@pytest.mark.parametrize("max_attempts", [0, -3])
def test_option_invalid_prompt_max_attempts(max_attempts):
    with pytest.raises(ValueError, match=r"^max_attempts must be at least 1\.$"):
        click.Option(["--n"], prompt=True, prompt_max_attempts=max_attempts)


def test_option_stores_prompt_max_attempts():
    assert click.Option(["--n"], prompt=True).prompt_max_attempts is None
    opt = click.Option(["--n"], prompt=True, prompt_max_attempts=3)
    assert opt.prompt_max_attempts == 3


# --- Option(prompt_max_attempts=...) in a command ---------------------------


def test_option_exceeding_attempts_aborts(runner):
    @click.command()
    @click.option("--n", prompt=True, type=int, prompt_max_attempts=2)
    def cli(n):
        click.echo(f"got={n!r}")

    result = runner.invoke(cli, input="x\ny\n5\n")
    assert result.exit_code == 1
    assert result.output.count("Error: 'x' is not a valid integer.") == 1
    assert result.output.count("Error: 'y' is not a valid integer.") == 1
    assert result.output.endswith("Aborted!\n")
    assert "got=" not in result.output


def test_option_valid_on_last_attempt(runner):
    @click.command()
    @click.option("--n", prompt=True, type=int, prompt_max_attempts=2)
    def cli(n):
        click.echo(f"got={n!r}")

    result = runner.invoke(cli, input="x\n5\n")
    assert result.exit_code == 0
    assert "got=5" in result.output


def test_option_confirmation_mismatch_aborts(runner):
    @click.command()
    @click.option(
        "--password", prompt=True, confirmation_prompt=True, prompt_max_attempts=1
    )
    def cli(password):
        click.echo(f"got={password!r}")

    result = runner.invoke(cli, input="a\nb\nc\nc\n")
    assert result.exit_code == 1
    assert "Error: The two entered values do not match." in result.output
    assert "Aborted!" in result.output


def test_option_not_prompted_when_value_given(runner):
    @click.command()
    @click.option("--n", prompt=True, type=int, prompt_max_attempts=1)
    def cli(n):
        click.echo(f"got={n!r}")

    result = runner.invoke(cli, ["--n", "3"])
    assert result.exit_code == 0
    assert "got=3" in result.output


# --- Hidden-input masking is unchanged --------------------------------------


def test_hidden_input_masked_until_abort(runner):
    @click.command()
    @click.option(
        "--pin", prompt=True, hide_input=True, type=int, prompt_max_attempts=2
    )
    def cli(pin):
        click.echo(f"got={pin!r}")

    result = runner.invoke(cli, input="secretone\nsecrettwo\n5\n")
    assert result.exit_code == 1
    assert result.output.count("Error: '***' is not a valid integer.") == 2
    assert "secretone" not in result.output
    assert "secrettwo" not in result.output
    assert "Aborted!" in result.output


def test_hidden_confirmation_mismatch_does_not_leak(runner):
    cli = _prompt_cli(hide_input=True, confirmation_prompt=True, max_attempts=1)
    result = runner.invoke(cli, input="firstone\nsecondone\nok\nok\n")
    assert result.exit_code == 1
    assert "Error: The two entered values do not match." in result.output
    assert "firstone" not in result.output
    assert "secondone" not in result.output

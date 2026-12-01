"""Tests for ``CliRunner.complete``.

``CliRunner.complete(cli, args=None, incomplete=None, prog_name=None,
shell=None, env=None, **extra)`` returns the list of ``CompletionItem`` Click
would produce for the complete ``args`` and the ``incomplete`` value, without
setting the shell-specific ``COMP_WORDS``/``COMP_CWORD`` environment
variables. With ``shell`` set, it instead returns a ``Result`` whose output is
the text the registered completion class for that shell writes for the
``{shell}_complete`` instruction and whose ``return_value`` is the item list.
When ``incomplete`` is omitted and ``args`` is a string, the incomplete word is
derived from the string the way a shell would. ``extra`` keyword arguments are
passed to the top-level ``make_context`` (``default_map``, ``obj``,
``auto_envvar_prefix``...), except ``resilient_parsing``, which is rejected.
Completion runs inside ``CliRunner.isolation`` and never invokes command
callbacks or prompts.
"""

import os

import pytest

import click
import click.shell_completion
import click.testing


@click.group()
@click.option("--debug", is_flag=True, help="Debug mode.")
def cli(debug):
    pass


@cli.command(help="Say hello.")
@click.option("--name", type=click.Choice(["alice", "bob"]))
@click.option("--count", help="How many.")
def sub(name, count):
    pass


@cli.command(help="Say bye.")
def other():
    pass


def _values(items):
    return [item.value for item in items]


def _expected(command, args, incomplete, prog_name="cli"):
    comp = click.shell_completion.ShellComplete(
        command, {}, prog_name, "_CLI_COMPLETE"
    )
    return comp.get_completions(args, incomplete)


# --- Rule: list form matches ShellComplete.get_completions ---------------------


@pytest.mark.parametrize(
    ("args", "incomplete"),
    [
        (["sub"], "--"),
        (["sub"], "--n"),
        (["sub", "--name"], ""),
        (["sub", "--name"], "a"),
        ([], ""),
        ([], "o"),
        ([], "--"),
    ],
)
def test_list_form_matches_get_completions(args, incomplete):
    runner = click.testing.CliRunner()
    items = runner.complete(cli, args, incomplete)
    assert isinstance(items, list)
    assert _values(items) == _values(_expected(cli, args, incomplete))


def test_list_form_returns_completion_items_with_type_and_help():
    runner = click.testing.CliRunner()
    items = runner.complete(cli, [], "")
    assert all(isinstance(i, click.shell_completion.CompletionItem) for i in items)
    by_value = {i.value: i for i in items}
    assert by_value["sub"].help == "Say hello."
    assert by_value["sub"].type == "plain"


def test_list_form_concrete_values():
    runner = click.testing.CliRunner()
    assert _values(runner.complete(cli, ["sub"], "--")) == ["--name", "--count", "--help"]
    assert _values(runner.complete(cli, ["sub", "--name"], "")) == ["alice", "bob"]


# --- Rule: defaults (no args, empty incomplete) -------------------------------


def test_defaults_complete_top_level():
    runner = click.testing.CliRunner()
    assert _values(runner.complete(cli)) == ["other", "sub"]


def test_default_incomplete_is_empty():
    runner = click.testing.CliRunner()
    assert _values(runner.complete(cli, ["sub", "--name"])) == ["alice", "bob"]


# --- Rule: args may be a string split with split_arg_string or a sequence -----


@pytest.mark.parametrize(
    ("as_string", "as_list"),
    [
        ("sub --name", ["sub", "--name"]),
        ("sub  --count 'a b'", ["sub", "--count", "a b"]),
        ("", []),
    ],
)
def test_string_args_equal_split_list(as_string, as_list):
    runner = click.testing.CliRunner()
    assert as_list == click.shell_completion.split_arg_string(as_string)
    assert _values(runner.complete(cli, as_string, "")) == _values(
        runner.complete(cli, as_list, "")
    )


def test_string_args_with_unclosed_quote_do_not_fail():
    seen = []

    def complete_x(ctx, param, incomplete):
        seen.append(ctx.params.get("y"))
        return ["done"]

    @click.command()
    @click.option("--y")
    @click.argument("x", shell_complete=complete_x)
    def cmd(y, x):
        pass

    runner = click.testing.CliRunner()
    # shlex.split would raise on the unclosed quote.
    assert _values(runner.complete(cmd, "--y 'a b", "")) == ["done"]
    assert seen == ["a b"]


def test_tuple_args_accepted():
    runner = click.testing.CliRunner()
    assert _values(runner.complete(cli, ("sub",), "--")) == ["--name", "--count", "--help"]


# --- Rule: shell form returns Result with the shell's formatted output --------


@pytest.mark.parametrize(
    ("shell", "comp_env"),
    [
        ("bash", {"COMP_WORDS": "cli sub --", "COMP_CWORD": "2"}),
        ("zsh", {"COMP_WORDS": "cli sub --", "COMP_CWORD": "2"}),
        ("fish", {"COMP_WORDS": "cli sub --", "COMP_CWORD": "--"}),
    ],
)
def test_shell_form_matches_complete_instruction(shell, comp_env):
    runner = click.testing.CliRunner()
    expected = runner.invoke(
        cli,
        env={"_CLI_COMPLETE": f"{shell}_complete", **comp_env},
        prog_name="cli",
    )
    assert expected.exit_code == 0

    result = runner.complete(cli, ["sub"], "--", shell=shell)
    assert isinstance(result, click.testing.Result)
    assert result.exit_code == 0
    assert result.exception is None
    assert result.output == expected.output
    assert result.stdout == expected.output


def test_shell_form_bash_exact_text():
    runner = click.testing.CliRunner()
    result = runner.complete(cli, "sub --name", "", shell="bash")
    assert result.output == "plain,alice\nplain,bob\n"
    assert result.stderr == ""
    assert _values(result.return_value) == ["alice", "bob"]


def test_shell_form_no_completions_outputs_newline():
    @click.command()
    def bare():
        pass

    runner = click.testing.CliRunner()
    result = runner.complete(bare, [], "", shell="bash")
    assert result.exit_code == 0
    assert result.output == "\n"


def test_shell_form_positional_shell_argument():
    runner = click.testing.CliRunner()
    result = runner.complete(cli, ["sub"], "--n", None, "bash")
    assert result.output == "plain,--name\n"


# --- Rule: unknown shell raises ValueError; registered classes are used -------


@pytest.mark.parametrize("shell", ["xyz", "", "Bash"])
def test_unknown_shell_raises_value_error(shell):
    runner = click.testing.CliRunner()
    with pytest.raises(ValueError) as exc_info:
        runner.complete(cli, ["sub"], "--", shell=shell)
    assert str(exc_info.value) == f"Unknown shell {shell!r}."


def test_unknown_shell_message_exact():
    runner = click.testing.CliRunner()
    with pytest.raises(ValueError, match=r"^Unknown shell 'xyz'\.$"):
        runner.complete(cli, [], "", shell="xyz")


def test_custom_completion_class_via_add_completion_class():
    class PipeComplete(click.shell_completion.ShellComplete):
        name = "clirunner-test-pipe"
        source_template = ""

        def format_completion(self, item):
            return f"{item.value}|{item.help or ''}"

    click.shell_completion.add_completion_class(PipeComplete)
    runner = click.testing.CliRunner()
    result = runner.complete(cli, [], "", shell="clirunner-test-pipe")
    assert result.exit_code == 0
    assert result.output == "other|Say bye.\nsub|Say hello.\n"


def test_custom_completion_class_registered_under_other_name():
    class StarComplete(click.shell_completion.ShellComplete):
        name = "unused-name"
        source_template = ""

        def format_completion(self, item):
            return f"*{item.value}"

    click.shell_completion.add_completion_class(StarComplete, "clirunner-test-star")
    runner = click.testing.CliRunner()
    result = runner.complete(cli, [], "o", shell="clirunner-test-star")
    assert result.output == "*other\n"


# --- Rule: runs inside isolation (env, runner.env, prog_name) -----------------


def _env_echo_command(**context_settings):
    def complete_x(ctx, param, incomplete):
        return [
            str(ctx.params.get("token")),
            os.environ.get("CLIRUNNER_TEST_VAR", "-"),
        ]

    @click.command(context_settings=context_settings)
    @click.option("--token", envvar="CLIRUNNER_TEST_TOKEN")
    @click.argument("x", shell_complete=complete_x)
    def cmd(token, x):
        pass

    return cmd


def test_env_overrides_apply_and_are_restored():
    cmd = _env_echo_command()
    runner = click.testing.CliRunner()
    items = runner.complete(
        cmd,
        [],
        "",
        env={"CLIRUNNER_TEST_TOKEN": "tok", "CLIRUNNER_TEST_VAR": "v"},
    )
    assert _values(items) == ["tok", "v"]
    assert "CLIRUNNER_TEST_TOKEN" not in os.environ
    assert "CLIRUNNER_TEST_VAR" not in os.environ


def test_runner_env_applies_and_env_argument_overrides_it():
    cmd = _env_echo_command()
    runner = click.testing.CliRunner(
        env={"CLIRUNNER_TEST_TOKEN": "base", "CLIRUNNER_TEST_VAR": "base"}
    )
    assert _values(runner.complete(cmd)) == ["base", "base"]
    items = runner.complete(cmd, env={"CLIRUNNER_TEST_VAR": "over"})
    assert _values(items) == ["base", "over"]
    result = runner.complete(cmd, shell="bash", env={"CLIRUNNER_TEST_TOKEN": None})
    assert result.output == "plain,None\nplain,base\n"


def test_auto_envvar_prefix_context_setting_applies():
    def complete_x(ctx, param, incomplete):
        return [str(ctx.params.get("level"))]

    @click.command(context_settings={"auto_envvar_prefix": "CLIRUNNERAPP"})
    @click.option("--level")
    @click.argument("x", shell_complete=complete_x)
    def cmd(level, x):
        pass

    runner = click.testing.CliRunner(env={"CLIRUNNERAPP_LEVEL": "3"})
    assert _values(runner.complete(cmd)) == ["3"]
    assert _values(runner.complete(cmd, env={"CLIRUNNERAPP_LEVEL": "7"})) == ["7"]


def test_isolation_captures_output_in_list_form(capsys):
    def complete_x(ctx, param, incomplete):
        click.echo("noise")
        return ["v"]

    @click.command()
    @click.argument("x", shell_complete=complete_x)
    def cmd(x):
        pass

    runner = click.testing.CliRunner()
    assert _values(runner.complete(cmd)) == ["v"]
    assert capsys.readouterr().out == ""


def _prog_name_command(name):
    def complete_x(ctx, param, incomplete):
        return [ctx.find_root().info_name]

    @click.command(name)
    @click.argument("x", shell_complete=complete_x)
    def cmd(x):
        pass

    return cmd


def test_default_prog_name_is_command_name():
    runner = click.testing.CliRunner()
    assert _values(runner.complete(_prog_name_command("mytool"))) == ["mytool"]


def test_default_prog_name_root_for_unnamed_command():
    def complete_x(ctx, param, incomplete):
        return [ctx.find_root().info_name]

    arg = click.Argument(["x"], shell_complete=complete_x)
    cmd = click.Command(None, params=[arg])
    runner = click.testing.CliRunner()
    assert _values(runner.complete(cmd)) == ["root"]


def test_default_prog_name_follows_get_default_prog_name_override():
    class Runner(click.testing.CliRunner):
        def get_default_prog_name(self, cli):
            return "custom-prog"

    assert _values(Runner().complete(_prog_name_command("mytool"))) == [
        "custom-prog"
    ]


def test_explicit_prog_name():
    runner = click.testing.CliRunner()
    cmd = _prog_name_command("mytool")
    assert _values(runner.complete(cmd, prog_name="given")) == ["given"]
    result = runner.complete(cmd, prog_name="given", shell="bash")
    assert result.output == "plain,given\n"


# --- Rule: exceptions from shell_complete callbacks ---------------------------


class CompletionBoom(Exception):
    pass


def _failing_command():
    def complete_x(ctx, param, incomplete):
        raise CompletionBoom("boom")

    @click.command()
    @click.argument("x", shell_complete=complete_x)
    def cmd(x):
        pass

    return cmd


def test_list_form_propagates_callback_exception():
    runner = click.testing.CliRunner()
    with pytest.raises(CompletionBoom, match="boom"):
        runner.complete(_failing_command())


def test_list_form_propagates_even_with_catch_exceptions_enabled():
    runner = click.testing.CliRunner(catch_exceptions=True)
    with pytest.raises(CompletionBoom):
        runner.complete(_failing_command(), [], "x")


def test_shell_form_captures_callback_exception():
    runner = click.testing.CliRunner()
    result = runner.complete(_failing_command(), [], "", shell="bash")
    assert isinstance(result.exception, CompletionBoom)
    assert result.exit_code == 1
    assert result.exc_info is not None
    assert result.exc_info[0] is CompletionBoom
    assert result.output == ""


def test_shell_form_reraises_when_catch_exceptions_disabled():
    runner = click.testing.CliRunner(catch_exceptions=False)
    with pytest.raises(CompletionBoom):
        runner.complete(_failing_command(), [], "", shell="bash")


def test_environment_restored_after_exception():
    runner = click.testing.CliRunner()
    with pytest.raises(CompletionBoom):
        runner.complete(_failing_command(), env={"CLIRUNNER_TEST_VAR": "x"})
    assert "CLIRUNNER_TEST_VAR" not in os.environ


# --- Rule: command callbacks are never invoked (resilient parsing) ------------


@pytest.mark.parametrize("shell", [None, "bash"])
def test_command_callbacks_not_invoked(shell):
    calls = []

    @click.group(invoke_without_command=True)
    @click.option("--req", required=True)
    def grp(req):
        calls.append("grp")

    @grp.command()
    @click.option("--opt", type=click.Choice(["one", "two"]))
    def leaf(opt):
        calls.append("leaf")

    runner = click.testing.CliRunner()
    out = runner.complete(grp, ["leaf", "--opt"], "", shell=shell)

    if shell is None:
        assert _values(out) == ["one", "two"]
    else:
        assert out.exit_code == 0
        assert out.output == "plain,one\nplain,two\n"

    assert calls == []


# --- Rule: shell form handles SystemExit from callbacks like invoke -----------


def _exiting_command(code):
    def complete_x(ctx, param, incomplete):
        raise SystemExit(code)

    @click.command()
    @click.argument("x", shell_complete=complete_x)
    def cmd(x):
        pass

    return cmd


@pytest.mark.parametrize("code", [0, None])
def test_shell_form_system_exit_success_is_not_an_exception(code):
    runner = click.testing.CliRunner()
    result = runner.complete(_exiting_command(code), shell="bash")
    assert result.exit_code == 0
    assert result.exception is None
    assert result.output == ""


@pytest.mark.parametrize("code", [1, 3])
def test_shell_form_system_exit_int_code(code):
    runner = click.testing.CliRunner()
    result = runner.complete(_exiting_command(code), shell="bash")
    assert result.exit_code == code
    assert isinstance(result.exception, SystemExit)
    assert result.output == ""


def test_shell_form_system_exit_message_code():
    runner = click.testing.CliRunner()
    result = runner.complete(_exiting_command("bad thing"), shell="bash")
    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert result.stdout == "bad thing\n"
    assert result.output == "bad thing\n"


def test_shell_form_system_exit_not_caught_by_catch_exceptions_flag():
    runner = click.testing.CliRunner(catch_exceptions=False)
    result = runner.complete(_exiting_command(2), shell="bash")
    assert result.exit_code == 2


def test_list_form_propagates_system_exit():
    runner = click.testing.CliRunner()
    with pytest.raises(SystemExit):
        runner.complete(_exiting_command(4))


# --- Rule: shell form captures unflushed writes from callbacks ----------------


@pytest.mark.parametrize("fail", [False, True])
def test_shell_form_captures_unflushed_stream_writes(fail):
    import sys

    def complete_x(ctx, param, incomplete):
        sys.stderr.write("warn")
        if fail:
            sys.stdout.write("partial")
            raise CompletionBoom("boom")
        return ["v"]

    @click.command()
    @click.argument("x", shell_complete=complete_x)
    def cmd(x):
        pass

    runner = click.testing.CliRunner()
    result = runner.complete(cmd, shell="bash")
    assert result.stderr == "warn"

    if fail:
        assert result.exit_code == 1
        assert result.stdout == "partial"
    else:
        assert result.exit_code == 0
        assert result.stdout == "plain,v\n"


# --- Rule: args=None means no arguments ---------------------------------------


@pytest.mark.parametrize("shell", [None, "bash"])
def test_args_none_is_no_arguments(shell):
    runner = click.testing.CliRunner()
    a = runner.complete(cli, None, shell=shell)
    b = runner.complete(cli, [], "", shell=shell)

    if shell is None:
        assert _values(a) == _values(b) == ["other", "sub"]
    else:
        assert a.output == b.output == "plain,other\nplain,sub\n"


# --- Rule: incomplete derived from a string when omitted ----------------------


@pytest.mark.parametrize(
    ("line", "args", "incomplete"),
    [
        ("", [], ""),
        ("o", [], "o"),
        ("sub", [], "sub"),
        ("sub ", ["sub"], ""),
        ("sub   ", ["sub"], ""),
        ("sub --n", ["sub"], "--n"),
        ("sub --name ", ["sub", "--name"], ""),
        ("sub --name a", ["sub", "--name"], "a"),
        ("sub --name=a", ["sub"], "--name=a"),
        ('sub --name ""', ["sub", "--name"], ""),
        ("sub --name '' ", ["sub", "--name", ""], ""),
    ],
)
def test_incomplete_derived_from_string(line, args, incomplete):
    runner = click.testing.CliRunner()
    assert _values(runner.complete(cli, line)) == _values(
        runner.complete(cli, args, incomplete)
    )


def test_incomplete_derived_concrete_values():
    runner = click.testing.CliRunner()
    assert _values(runner.complete(cli, "o")) == ["other"]
    assert _values(runner.complete(cli, "sub --n")) == ["--name"]
    assert _values(runner.complete(cli, "sub --name=a")) == ["alice"]
    assert _values(runner.complete(cli, "sub --name=")) == ["alice", "bob"]
    assert _values(runner.complete(cli, 'sub --name ""')) == ["alice", "bob"]


def _recording_command(seen):
    def complete_x(ctx, param, incomplete):
        seen.append((ctx.params.get("y"), incomplete))
        return []

    @click.command()
    @click.option("--y")
    @click.argument("x", shell_complete=complete_x)
    def cmd(y, x):
        pass

    return cmd


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("--y a 'b c", ("a", "b c")),
        ("--y a 'b ", ("a", "b ")),
        ("--y a b\\ ", ("a", "b ")),
        ("--y 'a b' ", ("a b", "")),
        ("--y a ", ("a", "")),
        ('"b c', (None, "b c")),
        ('"b c ', (None, "b c ")),
    ],
)
def test_derived_incomplete_respects_quotes_and_escapes(line, expected):
    seen = []
    runner = click.testing.CliRunner()
    runner.complete(_recording_command(seen), line)
    assert seen == [expected]


def test_explicit_incomplete_disables_derivation():
    seen = []
    runner = click.testing.CliRunner()
    runner.complete(_recording_command(seen), "--y a", "z")
    assert seen == [("a", "z")]
    assert _values(runner.complete(cli, "sub --n", "")) == _values(
        runner.complete(cli, ["sub", "--n"], "")
    )


def test_sequence_args_never_derive_incomplete():
    seen = []
    runner = click.testing.CliRunner()
    runner.complete(_recording_command(seen), ["--y", "a"])
    assert seen == [("a", "")]
    assert _values(runner.complete(cli, ["sub", "--n"])) == []


def test_shell_form_derives_incomplete():
    runner = click.testing.CliRunner()
    assert runner.complete(cli, "sub --n", shell="bash").output == "plain,--name\n"
    assert runner.complete(cli, "sub --name ", shell="bash").output == (
        "plain,alice\nplain,bob\n"
    )


# --- Rule: extra keyword arguments go to the top-level make_context -----------


def _source_command(**context_settings):
    def complete_x(ctx, param, incomplete):
        source = ctx.get_parameter_source("count")
        return [str(ctx.params.get("count")), source.name if source else "-"]

    @click.group(context_settings=context_settings)
    def grp():
        pass

    @grp.command()
    @click.option("--count")
    @click.argument("x", shell_complete=complete_x)
    def leaf(count, x):
        pass

    @click.command(context_settings=context_settings)
    @click.option("--count")
    @click.argument("x", shell_complete=complete_x)
    def single(count, x):
        pass

    return grp, single


def test_extra_default_map_is_used():
    _, single = _source_command()
    runner = click.testing.CliRunner()
    items = runner.complete(single, default_map={"count": "4"})
    assert _values(items) == ["4", "DEFAULT_MAP"]


def test_extra_default_map_reaches_nested_command():
    grp, _ = _source_command()
    runner = click.testing.CliRunner()
    items = runner.complete(grp, "leaf ", default_map={"leaf": {"count": "5"}})
    assert _values(items) == ["5", "DEFAULT_MAP"]


def test_command_line_beats_extra_default_map():
    grp, _ = _source_command()
    runner = click.testing.CliRunner()
    items = runner.complete(
        grp, "leaf --count 9 ", default_map={"leaf": {"count": "5"}}
    )
    assert _values(items) == ["9", "COMMANDLINE"]


def test_extra_auto_envvar_prefix_reaches_nested_command_and_beats_default_map():
    grp, _ = _source_command()
    runner = click.testing.CliRunner()
    items = runner.complete(
        grp,
        "leaf ",
        env={"MYAPP_LEAF_COUNT": "8"},
        auto_envvar_prefix="myapp",
        default_map={"leaf": {"count": "5"}},
    )
    assert _values(items) == ["8", "ENVIRONMENT"]


def test_extra_overrides_context_settings():
    _, single = _source_command(default_map={"count": "1"})
    runner = click.testing.CliRunner()
    assert _values(runner.complete(single)) == ["1", "DEFAULT_MAP"]
    items = runner.complete(single, default_map={"count": "2"})
    assert _values(items) == ["2", "DEFAULT_MAP"]


def test_extra_obj_is_available_to_callbacks():
    def complete_x(ctx, param, incomplete):
        return list(ctx.find_root().obj["choices"])

    @click.group()
    def grp():
        pass

    @grp.command()
    @click.argument("x", shell_complete=complete_x)
    def leaf(x):
        pass

    runner = click.testing.CliRunner()
    items = runner.complete(grp, "leaf ", obj={"choices": ["p", "q"]})
    assert _values(items) == ["p", "q"]
    result = runner.complete(grp, "leaf ", shell="bash", obj={"choices": ["r"]})
    assert result.output == "plain,r\n"


def test_extra_is_not_shared_between_calls():
    _, single = _source_command()
    runner = click.testing.CliRunner()
    runner.complete(single, default_map={"count": "4"})
    assert _values(runner.complete(single)) == ["None", "DEFAULT"]


def test_unknown_extra_keyword_is_type_error():
    runner = click.testing.CliRunner()

    with pytest.raises(TypeError):
        runner.complete(cli, [], "", bogus_setting=1)

    result = runner.complete(cli, [], "", shell="bash", bogus_setting=1)
    assert isinstance(result.exception, TypeError)
    assert result.exit_code == 1
    assert result.return_value is None


# --- Rule: resilient_parsing cannot be passed ---------------------------------

RESILIENT_MESSAGE = (
    "'resilient_parsing' cannot be passed to complete(),"
    " completion always uses resilient parsing."
)


@pytest.mark.parametrize("value", [True, False])
@pytest.mark.parametrize("shell", [None, "bash", "xyz"])
def test_resilient_parsing_rejected(value, shell):
    calls = []

    @click.command()
    def cmd():
        calls.append(1)

    runner = click.testing.CliRunner()

    with pytest.raises(TypeError) as exc_info:
        runner.complete(cmd, [], "", shell=shell, resilient_parsing=value)

    assert str(exc_info.value) == RESILIENT_MESSAGE
    assert calls == []


# --- Rule: shell form Result.return_value is the item list --------------------


@pytest.mark.parametrize("shell", ["bash", "zsh", "fish"])
def test_shell_form_return_value_matches_list_form(shell):
    runner = click.testing.CliRunner()
    result = runner.complete(cli, "sub --", shell=shell)
    items = result.return_value
    assert isinstance(items, list)
    assert all(isinstance(i, click.shell_completion.CompletionItem) for i in items)
    assert _values(items) == _values(runner.complete(cli, "sub --"))


def test_shell_form_return_value_empty_list_when_no_completions():
    @click.command()
    def bare():
        pass

    result = click.testing.CliRunner().complete(bare, shell="bash")
    assert result.return_value == []


def test_shell_form_return_value_none_on_exception_or_exit():
    runner = click.testing.CliRunner()
    assert runner.complete(_failing_command(), shell="bash").return_value is None
    assert runner.complete(_exiting_command(0), shell="bash").return_value is None


# --- Rule: prompts are never shown --------------------------------------------


@pytest.mark.parametrize("shell", [None, "bash"])
def test_prompts_never_shown(shell):
    def complete_x(ctx, param, incomplete):
        return [str(ctx.params.get("password"))]

    @click.command()
    @click.option("--password", prompt=True, hide_input=True, required=True)
    @click.option("--sure", prompt="Really", is_flag=True)
    @click.argument("x", shell_complete=complete_x)
    def cmd(password, sure, x):
        pass

    runner = click.testing.CliRunner()
    out = runner.complete(cmd, "", shell=shell)

    if shell is None:
        assert _values(out) == ["None"]
    else:
        assert out.exit_code == 0
        assert out.exception is None
        assert out.output == "plain,None\n"

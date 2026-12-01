"""Tests for multi-line prompt input.

``click.prompt(..., multiline=True)`` and ``click.option(..., multiline=True)``
show the prompt text once, followed by ``" (end with an empty line)"`` before
the suffix. Lines are then read until an empty line or EOF and joined with
``"\\n"``. The joined text goes through the usual default handling, type
conversion and confirmation. EOF before any line aborts, and ``multiline``
cannot be combined with ``hide_input`` (or, for options, with flags).

For options that take several values (``multiple`` or ``nargs > 1``) each line
is one value, and envvar / ``default_map`` strings are split on line breaks.
Defaults in multi-line prompts are previewed like in help output: sequences
are joined with ``", "``, and strings with line breaks show their first line
followed by ``...``. The same preview is used in ``--help``.
"""

import re

import pytest

import click
from click.testing import CliRunner

HIDE_INPUT_ERROR = re.escape("'multiline' cannot be used with 'hide_input'.")


def _prompt_command(**kwargs):
    @click.command()
    def cli():
        value = click.prompt("Desc", **kwargs)
        click.echo(f"value={value!r}")

    return cli


# --- Rule: lines are read until an empty line and joined with "\n" ---------


def test_lines_joined_until_empty_line():
    result = CliRunner().invoke(
        _prompt_command(multiline=True), input="line1\nline2\n\n"
    )
    assert result.exit_code == 0, result.output
    assert result.output == (
        "Desc (end with an empty line): line1\nline2\n\nvalue='line1\\nline2'\n"
    )


def test_prompt_text_shown_once():
    result = CliRunner().invoke(
        _prompt_command(multiline=True), input="a\nb\nc\n\n"
    )
    assert result.exit_code == 0, result.output
    assert result.output.count("Desc") == 1
    assert result.output.count("(end with an empty line)") == 1
    assert "value='a\\nb\\nc'" in result.output


def test_single_line_then_empty_line():
    result = CliRunner().invoke(_prompt_command(multiline=True), input="only\n\n")
    assert result.exit_code == 0, result.output
    assert "value='only'" in result.output


def test_lines_after_terminator_are_not_consumed():
    @click.command()
    def cli():
        first = click.prompt("Desc", multiline=True)
        second = click.prompt("Next")
        click.echo(f"first={first!r} second={second!r}")

    result = CliRunner().invoke(cli, input="a\nb\n\nc\n")
    assert result.exit_code == 0, result.output
    assert "first='a\\nb' second='c'" in result.output


def test_whitespace_only_line_does_not_terminate():
    result = CliRunner().invoke(
        _prompt_command(multiline=True), input="a\n  \nb\n\n"
    )
    assert result.exit_code == 0, result.output
    assert "value='a\\n  \\nb'" in result.output


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({}, "Desc (end with an empty line): "),
        ({"default": "x"}, "Desc [x] (end with an empty line): "),
        ({"default": "x", "show_default": False}, "Desc (end with an empty line): "),
        ({"prompt_suffix": "> "}, "Desc (end with an empty line)> "),
        (
            {"type": click.Choice(["a", "b"])},
            "Desc (a, b) (end with an empty line): ",
        ),
    ],
)
def test_prompt_format(kwargs, expected):
    result = CliRunner().invoke(
        _prompt_command(multiline=True, **kwargs), input="a\n\n"
    )
    assert result.exit_code == 0, result.output
    assert result.output.startswith(expected + "a\n")


def test_multiline_defaults_to_false():
    # Without multiline, the prompt reads a single line as before.
    result = CliRunner().invoke(_prompt_command(), input="line1\nline2\n")
    assert result.exit_code == 0, result.output
    assert result.output == "Desc: line1\nvalue='line1'\n"


# --- Rule: EOF handling ----------------------------------------------------


@pytest.mark.parametrize(
    ("data", "expected"),
    [("line1\nline2\n", "line1\nline2"), ("line1", "line1")],
)
def test_eof_after_lines_ends_input(data, expected):
    result = CliRunner().invoke(_prompt_command(multiline=True), input=data)
    assert result.exit_code == 0, result.output
    assert f"value={expected!r}" in result.output


@pytest.mark.parametrize("kwargs", [{}, {"default": "dflt"}])
def test_eof_before_any_line_aborts(kwargs):
    result = CliRunner().invoke(_prompt_command(multiline=True, **kwargs), input="")
    assert result.exit_code == 1
    assert "Aborted!" in result.output
    assert "value=" not in result.output


# --- Rule: an interrupt at any line aborts ---------------------------------


@pytest.mark.parametrize("interrupt_at", [0, 1, 2])
def test_keyboard_interrupt_aborts(monkeypatch, interrupt_at):
    calls = []

    def fake_input(prompt=""):
        calls.append(prompt)
        if len(calls) == interrupt_at + 1:
            raise KeyboardInterrupt()
        if len(calls) > interrupt_at + 1:
            # Only reached if the interrupt was swallowed: end the input.
            return ""
        return f"line{len(calls)}"

    monkeypatch.setattr(click.termui, "visible_prompt_func", fake_input)

    with pytest.raises(click.Abort):
        click.prompt("Desc", multiline=True)

    assert len(calls) == interrupt_at + 1
    assert calls[0] == "Desc (end with an empty line): "
    assert all(p == "" for p in calls[1:])


# --- Rule: empty first line uses the default or repeats --------------------


def test_empty_first_line_returns_default():
    result = CliRunner().invoke(
        _prompt_command(multiline=True, default="dflt"), input="\n"
    )
    assert result.exit_code == 0, result.output
    assert "value='dflt'" in result.output


def test_empty_first_line_without_default_repeats():
    result = CliRunner().invoke(
        _prompt_command(multiline=True), input="\n\nhello\nworld\n\n"
    )
    assert result.exit_code == 0, result.output
    assert result.output.count("Desc (end with an empty line): ") == 3
    assert "value='hello\\nworld'" in result.output


# --- Rule: type conversion applies to the joined text ----------------------


def test_type_conversion_on_joined_text():
    def count_lines(value):
        return len(value.split("\n"))

    result = CliRunner().invoke(
        _prompt_command(multiline=True, value_proc=count_lines),
        input="a\nb\nc\n\n",
    )
    assert result.exit_code == 0, result.output
    assert "value=3" in result.output


def test_conversion_error_restarts_whole_prompt():
    result = CliRunner().invoke(
        _prompt_command(multiline=True, type=int), input="1\n2\n\n42\n\n"
    )
    assert result.exit_code == 0, result.output
    assert "Error: '1\\n2' is not a valid integer." in result.output
    assert result.output.count("Desc (end with an empty line): ") == 2
    assert "value=42" in result.output


def test_default_goes_through_conversion():
    result = CliRunner().invoke(
        _prompt_command(multiline=True, type=int, default=7), input="\n"
    )
    assert result.exit_code == 0, result.output
    assert "value=7" in result.output


# --- Rule: multiline cannot be combined with hide_input --------------------


def test_prompt_multiline_with_hide_input_raises():
    with pytest.raises(TypeError, match=HIDE_INPUT_ERROR):
        click.prompt("Secret", multiline=True, hide_input=True)


def test_option_multiline_with_hide_input_raises():
    with pytest.raises(TypeError, match=HIDE_INPUT_ERROR):
        click.Option(["--secret"], prompt=True, multiline=True, hide_input=True)


def test_password_option_with_multiline_raises():
    with pytest.raises(TypeError, match=HIDE_INPUT_ERROR):

        @click.command()
        @click.password_option(multiline=True)
        def cli(password):
            pass


# --- Rule: confirmation reads the repeat in multiline mode -----------------


def test_confirmation_matching_multiline():
    result = CliRunner().invoke(
        _prompt_command(multiline=True, confirmation_prompt=True),
        input="a\nb\n\na\nb\n\n",
    )
    assert result.exit_code == 0, result.output
    assert result.output == (
        "Desc (end with an empty line): a\nb\n\n"
        "Repeat for confirmation (end with an empty line): a\nb\n\n"
        "value='a\\nb'\n"
    )


def test_confirmation_mismatch_restarts():
    result = CliRunner().invoke(
        _prompt_command(multiline=True, confirmation_prompt=True),
        input="a\nb\n\na\nc\n\nx\n\nx\n\n",
    )
    assert result.exit_code == 0, result.output
    assert "Error: The two entered values do not match." in result.output
    assert result.output.count("Desc (end with an empty line): ") == 2
    assert "value='x'" in result.output


def test_confirmation_custom_text():
    result = CliRunner().invoke(
        _prompt_command(multiline=True, confirmation_prompt="Again"),
        input="a\n\na\n\n",
    )
    assert result.exit_code == 0, result.output
    assert "Again (end with an empty line): a\n" in result.output
    assert "value='a'" in result.output


def test_confirmation_with_default():
    # As with single-line prompts, the confirmation must repeat the default.
    result = CliRunner().invoke(
        _prompt_command(multiline=True, confirmation_prompt=True, default="d"),
        input="\nd\n\n",
    )
    assert result.exit_code == 0, result.output
    assert "value='d'" in result.output


# --- Rule: Option(prompt=True, multiline=True) uses the multiline flow -----


def test_option_multiline_attribute_default():
    opt = click.Option(["--desc"], prompt=True)
    assert opt.multiline is False
    opt = click.Option(["--desc"], prompt=True, multiline=True)
    assert opt.multiline is True


def test_option_prompt_multiline_echoes_input():
    @click.command()
    @click.option("--desc", prompt=True, multiline=True)
    def cli(desc):
        click.echo(f"desc={desc!r}")

    result = CliRunner().invoke(cli, input="first\nsecond\n\n")
    assert result.exit_code == 0, result.output
    assert result.output == (
        "Desc (end with an empty line): first\nsecond\n\ndesc='first\\nsecond'\n"
    )


def test_option_multiline_command_line_value_not_prompted():
    @click.command()
    @click.option("--desc", prompt=True, multiline=True)
    def cli(desc):
        click.echo(f"desc={desc!r}")

    result = CliRunner().invoke(cli, ["--desc", "given"])
    assert result.exit_code == 0, result.output
    assert result.output == "desc='given'\n"


def test_option_multiline_default_and_type():
    @click.command()
    @click.option("--n", prompt="Number", multiline=True, type=int, default=5)
    def cli(n):
        click.echo(f"n={n!r}")

    result = CliRunner().invoke(cli, input="\n")
    assert result.exit_code == 0, result.output
    assert result.output.startswith("Number [5] (end with an empty line): ")
    assert "n=5" in result.output

    result = CliRunner().invoke(cli, input="x\n\n12\n\n")
    assert result.exit_code == 0, result.output
    assert "Error: 'x' is not a valid integer." in result.output
    assert "n=12" in result.output


def test_option_multiline_confirmation():
    @click.command()
    @click.option("--desc", prompt=True, multiline=True, confirmation_prompt=True)
    def cli(desc):
        click.echo(f"desc={desc!r}")

    result = CliRunner().invoke(cli, input="a\nb\n\na\nb\n\n")
    assert result.exit_code == 0, result.output
    assert "Repeat for confirmation (end with an empty line): a\nb\n" in result.output
    assert "desc='a\\nb'" in result.output


def test_option_multiline_eof_aborts():
    @click.command()
    @click.option("--desc", prompt=True, multiline=True)
    def cli(desc):
        click.echo(f"desc={desc!r}")

    result = CliRunner().invoke(cli, input="")
    assert result.exit_code == 1
    assert "Aborted!" in result.output


# --- Rule: multiline is not valid with flags -------------------------------

IS_FLAG_ERROR = re.escape("'multiline' is not valid with 'is_flag'.")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"is_flag": True, "prompt": True},
        {"is_flag": True},
        {"flag_value": "x"},
        {"is_flag": True, "flag_value": "x", "prompt": True},
    ],
)
def test_option_multiline_with_flag_raises(kwargs):
    with pytest.raises(TypeError, match=IS_FLAG_ERROR):
        click.Option(["--f"], multiline=True, **kwargs)


def test_secondary_bool_flag_multiline_raises():
    with pytest.raises(TypeError, match=IS_FLAG_ERROR):
        click.Option(["--on/--off"], multiline=True)


# --- Rule: multi-value options take one value per line ---------------------


def _tag_command(**kwargs):
    @click.command()
    @click.option("--tag", prompt=True, multiline=True, multiple=True, **kwargs)
    @click.pass_context
    def cli(ctx, tag):
        click.echo(f"tag={tag!r}")
        click.echo(f"source={ctx.get_parameter_source('tag').name}")

    return cli


def test_multiple_option_one_value_per_line():
    result = CliRunner().invoke(_tag_command(), input="a\nb c\n\n")
    assert result.exit_code == 0, result.output
    assert result.output == (
        "Tag (end with an empty line): a\nb c\n\ntag=('a', 'b c')\nsource=PROMPT\n"
    )


def test_multiple_option_type_applies_per_line():
    result = CliRunner().invoke(_tag_command(type=int), input="1\nx\n\n3\n4\n\n")
    assert result.exit_code == 0, result.output
    assert "Error: 'x' is not a valid integer." in result.output
    assert result.output.count("Tag (end with an empty line): ") == 2
    assert "tag=(3, 4)" in result.output


def test_multiple_option_sequence_default():
    result = CliRunner().invoke(_tag_command(default=["a", "b"]), input="\n")
    assert result.exit_code == 0, result.output
    assert result.output.startswith("Tag [a, b] (end with an empty line): \n")
    assert "tag=('a', 'b')" in result.output


def test_multiple_option_without_default_repeats_then_aborts():
    result = CliRunner().invoke(_tag_command(), input="\n\n")
    assert result.exit_code == 1
    assert result.output.count("Tag (end with an empty line): ") == 3
    assert "Aborted!" in result.output


def test_multiple_option_command_line_not_prompted():
    result = CliRunner().invoke(_tag_command(), ["--tag", "x", "--tag", "y z"])
    assert result.exit_code == 0, result.output
    assert result.output == "tag=('x', 'y z')\nsource=COMMANDLINE\n"


def test_multiple_option_confirmation_compares_joined_text():
    result = CliRunner().invoke(
        _tag_command(confirmation_prompt=True), input="a\nb\n\na\nc\n\na\n\na\n\n"
    )
    assert result.exit_code == 0, result.output
    assert "Error: The two entered values do not match." in result.output
    assert "tag=('a',)" in result.output


def _pair_command(**kwargs):
    @click.command()
    @click.option("--pt", prompt=True, multiline=True, nargs=2, type=int, **kwargs)
    def cli(pt):
        click.echo(f"pt={pt!r}")

    return cli


def test_nargs_option_one_value_per_line():
    result = CliRunner().invoke(_pair_command(), input="1\n2\n\n")
    assert result.exit_code == 0, result.output
    assert "pt=(1, 2)" in result.output


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ("1\n2\n3\n\n4\n5\n\n", "Error: Takes 2 values but 3 were given."),
        ("1 2\n\n4\n5\n\n", "Error: Takes 2 values but 1 was given."),
    ],
)
def test_nargs_option_wrong_line_count_restarts(data, message):
    result = CliRunner().invoke(_pair_command(), input=data)
    assert result.exit_code == 0, result.output
    assert message in result.output
    assert result.output.count("Pt (end with an empty line): ") == 2
    assert "pt=(4, 5)" in result.output


def test_nargs_option_tuple_default_preview():
    result = CliRunner().invoke(_pair_command(default=(7, 8)), input="\n")
    assert result.exit_code == 0, result.output
    assert result.output.startswith("Pt [7, 8] (end with an empty line): \n")
    assert "pt=(7, 8)" in result.output


def _group_command(**kwargs):
    @click.command()
    @click.option(
        "--pair", prompt=True, multiline=True, multiple=True, nargs=2, **kwargs
    )
    def cli(pair):
        click.echo(f"pair={pair!r}")

    return cli


def test_multiple_nargs_option_splits_each_line_on_whitespace():
    result = CliRunner().invoke(_group_command(), input="a b\nc   d\n\n")
    assert result.exit_code == 0, result.output
    assert "pair=(('a', 'b'), ('c', 'd'))" in result.output


def test_multiple_nargs_option_bad_group_restarts():
    result = CliRunner().invoke(_group_command(), input="a b c\n\na b\n\n")
    assert result.exit_code == 0, result.output
    assert "Error: Takes 2 values but 3 were given." in result.output
    assert "pair=(('a', 'b'),)" in result.output


def test_multiple_without_multiline_unchanged():
    # Without multiline, prompting a multiple option still fails as before.
    @click.command()
    @click.option("--tag", prompt=True, multiple=True)
    def cli(tag):
        click.echo(f"tag={tag!r}")

    result = CliRunner().invoke(cli, input="a\n")
    assert "Error: Value must be an iterable." in result.output
    assert "tag=" not in result.output


# --- Rule: envvar values are split on line breaks for multi-value options --


def test_envvar_multiple_split_on_lines():
    result = CliRunner().invoke(
        _tag_command(envvar="TAGS"), env={"TAGS": "a b\r\n\nc\n"}
    )
    assert result.exit_code == 0, result.output
    assert result.output == "tag=('a b', 'c')\nsource=ENVIRONMENT\n"


def test_envvar_whitespace_only_line_is_a_value():
    result = CliRunner().invoke(_tag_command(envvar="TAGS"), env={"TAGS": "  \nx"})
    assert result.exit_code == 0, result.output
    assert "tag=('  ', 'x')" in result.output


@pytest.mark.parametrize(
    ("kwargs", "data", "expected"),
    [
        ({}, "p\nq\n\n", "('p', 'q')"),
        ({"default": ["d"]}, "\n", "('d',)"),
    ],
)
def test_envvar_only_blank_lines_counts_as_unset(kwargs, data, expected):
    result = CliRunner().invoke(
        _tag_command(envvar="TAGS", **kwargs), env={"TAGS": "\n\n"}, input=data
    )
    assert result.exit_code == 0, result.output
    assert result.output.startswith("Tag")
    assert f"tag={expected}" in result.output
    assert "source=PROMPT" in result.output


def test_envvar_blank_lines_falls_back_to_default_without_prompt():
    @click.command()
    @click.option("--tag", multiline=True, multiple=True, envvar="TAGS", default=["d"])
    @click.pass_context
    def cli(ctx, tag):
        source = ctx.get_parameter_source("tag").name
        click.echo(f"tag={tag!r} source={source}")

    result = CliRunner().invoke(cli, env={"TAGS": "\r\n\n"})
    assert result.exit_code == 0, result.output
    assert result.output == "tag=('d',) source=DEFAULT\n"


def test_envvar_nargs_split_on_lines():
    result = CliRunner().invoke(_pair_command(envvar="PT"), env={"PT": "1\n2"})
    assert result.exit_code == 0, result.output
    assert result.output == "pt=(1, 2)\n"


def test_envvar_nargs_single_line_is_one_value():
    result = CliRunner().invoke(_pair_command(envvar="PT"), env={"PT": "1 2"})
    assert result.exit_code == 2
    assert "Takes 2 values but 1 was given." in result.output


def test_envvar_multiple_nargs_one_group_per_line():
    result = CliRunner().invoke(
        _group_command(envvar="PAIRS"), env={"PAIRS": "a b\nc d\n"}
    )
    assert result.exit_code == 0, result.output
    assert result.output == "pair=(('a', 'b'), ('c', 'd'))\n"


def test_envvar_auto_prefix_split_on_lines():
    result = CliRunner().invoke(
        _tag_command(), env={"APP_TAG": "x y\nz"}, auto_envvar_prefix="APP"
    )
    assert result.exit_code == 0, result.output
    assert "tag=('x y', 'z')" in result.output


def test_envvar_single_value_kept_verbatim():
    @click.command()
    @click.option("--desc", prompt=True, multiline=True, envvar="DESC")
    def cli(desc):
        click.echo(f"desc={desc!r}")

    result = CliRunner().invoke(cli, env={"DESC": "l1\n\nl2\n"})
    assert result.exit_code == 0, result.output
    assert result.output == "desc='l1\\n\\nl2\\n'\n"


def test_envvar_multiple_without_multiline_still_whitespace_split():
    @click.command()
    @click.option("--tag", multiple=True, envvar="TAGS")
    def cli(tag):
        click.echo(f"tag={tag!r}")

    result = CliRunner().invoke(cli, env={"TAGS": "a b\nc"})
    assert result.output == "tag=('a', 'b', 'c')\n"


# --- Rule: default_map strings are split on line breaks --------------------


def test_default_map_string_split_on_lines_without_prompt():
    @click.command()
    @click.option("--tag", multiline=True, multiple=True)
    @click.option("--pt", multiline=True, nargs=2)
    @click.pass_context
    def cli(ctx, tag, pt):
        click.echo(f"tag={tag!r} pt={pt!r}")
        click.echo(ctx.get_parameter_source("tag").name)

    result = CliRunner().invoke(cli, default_map={"tag": "a b\n\nc", "pt": "1 2\n3 4"})
    assert result.exit_code == 0, result.output
    assert result.output == "tag=('a b', 'c') pt=('1 2', '3 4')\nDEFAULT_MAP\n"


def test_default_map_string_used_as_prompt_default():
    result = CliRunner().invoke(
        _tag_command(), default_map={"tag": "a b\nc"}, input="\n"
    )
    assert result.exit_code == 0, result.output
    assert result.output.startswith("Tag [a b...] (end with an empty line): \n")
    assert "tag=('a b', 'c')" in result.output
    assert "source=PROMPT" in result.output


def test_default_map_in_nested_group():
    @click.group()
    def grp():
        pass

    @grp.command()
    @click.option("--tag", multiline=True, multiple=True)
    def sub(tag):
        click.echo(f"tag={tag!r}")

    result = CliRunner().invoke(grp, ["sub"], default_map={"sub": {"tag": "x\ny z"}})
    assert result.exit_code == 0, result.output
    assert result.output == "tag=('x', 'y z')\n"


def test_default_map_without_multiline_still_whitespace_split():
    @click.command()
    @click.option("--pt", nargs=2)
    def cli(pt):
        click.echo(f"pt={pt!r}")

    result = CliRunner().invoke(cli, default_map={"pt": "1 2"})
    assert result.output == "pt=('1', '2')\n"


def test_default_map_single_value_multiline_kept_verbatim():
    # A single-value multiline option is not split; options without
    # multiline declared next to it keep the existing default_map handling.
    @click.command()
    @click.option("--desc", multiline=True)
    @click.option("--pt", nargs=2)
    @click.option("--name")
    def cli(desc, pt, name):
        click.echo(f"desc={desc!r} pt={pt!r} name={name!r}")

    result = CliRunner().invoke(
        cli, default_map={"desc": "l1 a\nl2", "pt": "1 2", "name": "a b"}
    )
    assert result.exit_code == 0, result.output
    assert result.output == "desc='l1 a\\nl2' pt=('1', '2') name='a b'\n"


def test_default_map_single_value_multiline_prompt_default():
    @click.command()
    @click.option("--desc", prompt=True, multiline=True)
    def cli(desc):
        click.echo(f"desc={desc!r}")

    result = CliRunner().invoke(cli, default_map={"desc": "x y\nz"}, input="\n")
    assert result.exit_code == 0, result.output
    assert result.output == "Desc [x y...] (end with an empty line): \ndesc='x y\\nz'\n"


# --- Rule: default preview in the prompt and in help -----------------------


@pytest.mark.parametrize(
    ("default", "preview"),
    [
        ("l1\nl2", "l1..."),
        ("l1\r\nl2", "l1..."),
        ("\nl2", "..."),
        ("single", "single"),
        (["a", "b"], "a, b"),
        (("x",), "x"),
    ],
)
def test_prompt_default_preview(default, preview):
    @click.command()
    def cli():
        value = click.prompt("Desc", default=default, multiline=True)
        click.echo(f"value={value!r}")

    result = CliRunner().invoke(cli, input="typed\n\n")
    assert result.exit_code == 0, result.output
    assert result.output.startswith(f"Desc [{preview}] (end with an empty line): ")


def test_prompt_multiline_string_default_returned_verbatim():
    result = CliRunner().invoke(
        _prompt_command(multiline=True, default="l1\nl2"), input="\n"
    )
    assert result.exit_code == 0, result.output
    assert result.output == "Desc [l1...] (end with an empty line): \nvalue='l1\\nl2'\n"


def test_prompt_custom_show_default_string_unchanged():
    result = CliRunner().invoke(
        _prompt_command(multiline=True, default="l1\nl2", show_default="text"),
        input="\n",
    )
    assert result.output.startswith("Desc [(text)] (end with an empty line): ")


def test_single_line_prompt_default_preview_unchanged():
    result = CliRunner().invoke(_prompt_command(default=["a", "b"]), input="\n")
    assert result.output.startswith("Desc [['a', 'b']]: ")


def test_help_shows_first_line_of_multiline_default():
    @click.command()
    @click.option("--desc", multiline=True, default="l1\nl2", show_default=True)
    @click.option("--plain", default="p1\np2", show_default=True)
    @click.option(
        "--tags", multiline=True, multiple=True, default=["a", "b"], show_default=True
    )
    def cli(desc, plain, tags):
        pass

    result = CliRunner().invoke(cli, ["--help"])
    assert result.exit_code == 0, result.output
    assert "[default: l1...]" in result.output
    # Options without multiline keep the existing rendering.
    assert "[default: p1 p2]" in result.output
    assert "[default: a, b]" in result.output


def test_help_and_prompt_preview_agree_for_option():
    @click.command()
    @click.option(
        "--desc",
        prompt=True,
        multiline=True,
        default="first\nsecond",
        show_default=True,
    )
    def cli(desc):
        click.echo(f"desc={desc!r}")

    help_result = CliRunner().invoke(cli, ["--help"])
    assert "[default: first...]" in help_result.output
    result = CliRunner().invoke(cli, input="\n")
    assert result.output.startswith("Desc [first...] (end with an empty line): ")
    assert "desc='first\\nsecond'" in result.output


# --- Rule: prompt_required=False and parameter source ----------------------


def _optional_prompt_command():
    @click.command()
    @click.option("--desc", prompt=True, multiline=True, prompt_required=False)
    @click.pass_context
    def cli(ctx, desc):
        source = ctx.get_parameter_source("desc").name
        click.echo(f"desc={desc!r} source={source}")

    return cli


@pytest.mark.parametrize(
    ("args", "data", "expected"),
    [
        ([], None, "desc=None source=DEFAULT\n"),
        (["--desc", "v"], None, "desc='v' source=COMMANDLINE\n"),
        (
            ["--desc"],
            "a\nb\n\n",
            "Desc (end with an empty line): a\nb\n\ndesc='a\\nb' source=PROMPT\n",
        ),
    ],
)
def test_prompt_required_false(args, data, expected):
    result = CliRunner().invoke(_optional_prompt_command(), args, input=data)
    assert result.exit_code == 0, result.output
    assert result.output == expected

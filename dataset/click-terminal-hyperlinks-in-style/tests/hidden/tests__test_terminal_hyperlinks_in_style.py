"""Terminal hyperlinks in ``click.style`` and ``click.secho``.

``style(text, link=URL)`` wraps the text in an OSC 8 hyperlink escape
(``ESC ] 8 ; ; URL ESC \\`` ... ``ESC ] 8 ; ; ESC \\``). Color and style codes
go inside the link wrapper, and the closer is always emitted, even with
``reset=False``. An empty or ``None`` link adds no wrapper. A URL with a control
character raises ``ValueError("Invalid hyperlink URL.")``. ``unstyle``,
``echo`` when it strips styles, and text-width calculations all treat the
hyperlink escapes as invisible, so only the text remains.
"""

import io

import pytest

import click
from click.testing import CliRunner

URL = "https://x.y"
OPEN = f"\x1b]8;;{URL}\x1b\\"
CLOSE = "\x1b]8;;\x1b\\"


# --- Rule: style(link=URL) wraps text in an OSC 8 hyperlink -------------------


def test_style_link_exact_output():
    assert click.style("docs", link=URL) == (
        "\x1b]8;;https://x.y\x1b\\docs\x1b]8;;\x1b\\"
    )


def test_style_link_non_string_text_is_converted():
    assert click.style(42, link=URL) == f"{OPEN}42{CLOSE}"


def test_style_link_url_with_query_and_unicode_preserved():
    url = "https://example.com/a b?q=1&r=ü#frag"
    assert click.style("x", link=url) == f"\x1b]8;;{url}\x1b\\x{CLOSE}"


# --- Rule: color/style codes are placed inside the link wrapper ---------------


def test_style_link_with_fg_and_bold_order():
    assert click.style("docs", fg="red", bold=True, link=URL) == (
        f"{OPEN}\x1b[31m\x1b[1mdocs\x1b[0m{CLOSE}"
    )


def test_style_link_with_bg_order():
    result = click.style("docs", bg="blue", link=URL)
    assert result == f"{OPEN}\x1b[44mdocs\x1b[0m{CLOSE}"


# --- Rule: reset=False still emits the closer ---------------------------------


def test_style_link_reset_false_still_closes():
    assert click.style("docs", fg="green", link=URL, reset=False) == (
        f"{OPEN}\x1b[32mdocs{CLOSE}"
    )


def test_style_link_only_has_no_reset_code():
    assert "\x1b[0m" not in click.style("docs", link=URL)
    assert "\x1b[0m" not in click.style("docs", link=URL, reset=True)


def test_style_link_reset_false_no_styles():
    assert click.style("docs", link=URL, reset=False) == f"{OPEN}docs{CLOSE}"


# --- Rule: link=None (default) or link='' produces no wrapper -----------------


@pytest.mark.parametrize("kwargs", [{}, {"link": None}, {"link": ""}])
def test_style_no_link_is_unchanged(kwargs):
    assert click.style("docs", fg="red", **kwargs) == "\x1b[31mdocs\x1b[0m"
    assert click.style("docs", reset=False, **kwargs) == "docs"
    assert "\x1b]8" not in click.style("docs", **kwargs)


# --- Rule: invalid URLs raise ValueError --------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "https://x.y/\x1b]8;;evil",
        "https://x.y/\x07",
        "https://x.y/\n",
        "https://x.y/\t",
        "\x00",
        "https://x.y/\x1f",
        "https://x.y/\x7f",
    ],
)
def test_style_link_control_characters_rejected(url):
    with pytest.raises(ValueError, match=r"^Invalid hyperlink URL\.$"):
        click.style("docs", link=url)


def test_secho_link_control_characters_rejected():
    with pytest.raises(ValueError, match=r"^Invalid hyperlink URL\.$"):
        click.secho("docs", link="bad\x1burl", file=io.StringIO(), color=True)


# --- Rule: unstyle removes hyperlinks and keeps the visible text --------------


@pytest.mark.parametrize(
    "kwargs",
    [
        {},
        {"fg": "red"},
        {"fg": "red", "bold": True, "underline": True},
        {"reset": False},
        {"fg": (255, 0, 0), "bg": 117},
    ],
)
def test_unstyle_removes_link(kwargs):
    assert click.unstyle(click.style("docs", link=URL, **kwargs)) == "docs"


def test_unstyle_mixed_text_with_multiple_links():
    text = (
        "See "
        + click.style("docs", link=URL)
        + " and "
        + click.style("dash", link="https://d.example/x", fg="cyan")
        + "."
    )
    assert click.unstyle(text) == "See docs and dash."


def test_unstyle_removes_bel_terminated_link():
    text = "\x1b]8;;https://x.y\x07docs\x1b]8;;\x07"
    assert click.unstyle(text) == "docs"


def test_unstyle_removes_link_with_params():
    text = "\x1b]8;id=abc;https://x.y\x1b\\docs\x1b]8;;\x1b\\"
    assert click.unstyle(text) == "docs"


# --- Rule: echo strips hyperlinks when color is disabled ----------------------


def test_echo_color_false_writes_text_only():
    out = io.StringIO()
    click.echo(click.style("docs", link=URL), file=out, color=False)
    assert out.getvalue() == "docs\n"


def test_echo_color_true_keeps_link():
    out = io.StringIO()
    click.echo(click.style("docs", link=URL), file=out, color=True)
    assert out.getvalue() == f"{OPEN}docs{CLOSE}\n"


def test_echo_to_non_tty_strips_link():
    out = io.StringIO()
    click.echo(click.style("docs", link=URL, fg="red"), file=out)
    assert out.getvalue() == "docs\n"


# --- Rule: secho accepts link= -------------------------------------------------


def test_secho_link_color_true():
    out = io.StringIO()
    click.secho("docs", link=URL, fg="red", file=out, color=True)
    assert out.getvalue() == f"{OPEN}\x1b[31mdocs\x1b[0m{CLOSE}\n"


def test_secho_link_color_false():
    out = io.StringIO()
    click.secho("docs", link=URL, fg="red", file=out, color=False)
    assert out.getvalue() == "docs\n"


def test_secho_link_through_cli_runner():
    @click.command()
    def cli():
        click.secho("docs", link=URL)

    runner = CliRunner()
    assert runner.invoke(cli).output == "docs\n"
    assert runner.invoke(cli, color=True).output == f"{OPEN}docs{CLOSE}\n"


# --- Rule: visible width of a linked string equals the text length ------------


def test_help_layout_ignores_link_width():
    formatter = click.HelpFormatter(width=60)
    formatter.write_dl(
        [
            (click.style("--docs", link=URL, fg="red"), "Read the docs."),
            ("--other", "Something else."),
        ]
    )
    plain = click.HelpFormatter(width=60)
    plain.write_dl([("--docs", "Read the docs."), ("--other", "Something else.")])
    assert click.unstyle(formatter.getvalue()) == plain.getvalue()


def test_wrap_text_ignores_link_width():
    linked = " ".join(click.style("word", link=URL) for _ in range(6))
    wrapped = click.wrap_text(linked, width=15, preserve_paragraphs=False)
    assert click.unstyle(wrapped) == "word word word\nword word word"

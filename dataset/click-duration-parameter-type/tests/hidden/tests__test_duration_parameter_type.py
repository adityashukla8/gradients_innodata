"""Tests for the ``click.Duration`` parameter type.

``click.Duration(min=None, max=None, default_unit="s")`` converts strings such
as ``90s``, ``1h30m``, ``2d`` or ``1.5h`` into :class:`datetime.timedelta`.
Units ``w``, ``d``, ``h``, ``m``, ``s`` and ``ms`` are case-insensitive and
must appear in strictly decreasing order, each at most once. A bare number
uses ``default_unit``. ``timedelta`` values pass through unchanged. Invalid
input fails with ``'<value>' is not a valid duration.``; values outside the
inclusive ``min``/``max`` bounds fail with IntRange-style wording.
"""

from datetime import timedelta

import pytest

import click
from click.testing import CliRunner


def _run(cli, args, **kwargs):
    return CliRunner().invoke(cli, args, **kwargs)


def _timeout_cli(type_, **option_kwargs):
    @click.command()
    @click.option("--timeout", type=type_, **option_kwargs)
    def cli(timeout):
        click.echo(repr(timeout))

    return cli


# --- Type identity and defaults ---------------------------------------------


def test_name_and_default_attributes():
    d = click.Duration()
    assert d.name == "duration"
    assert d.min is None
    assert d.max is None
    assert d.default_unit == "s"


def test_exported_from_types_module():
    assert click.types.Duration is click.Duration


# --- Parsing unit strings ---------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("90s", timedelta(seconds=90)),
        ("1h30m", timedelta(hours=1, minutes=30)),
        ("2d", timedelta(days=2)),
        ("1.5h", timedelta(hours=1, minutes=30)),
        ("500ms", timedelta(milliseconds=500)),
        ("3w", timedelta(weeks=3)),
        ("10m", timedelta(minutes=10)),
        (
            "1w2d3h4m5s6ms",
            timedelta(weeks=1, days=2, hours=3, minutes=4, seconds=5, milliseconds=6),
        ),
        ("1m30s500ms", timedelta(minutes=1, seconds=30, milliseconds=500)),
        ("0s", timedelta(0)),
        ("2D", timedelta(days=2)),
        ("1H30M", timedelta(hours=1, minutes=30)),
        ("250MS", timedelta(milliseconds=250)),
        ("  90s  ", timedelta(seconds=90)),
    ],
)
def test_parses_unit_strings(value, expected):
    assert click.Duration().convert(value, None, None) == expected


def test_parses_on_command_line():
    cli = _timeout_cli(click.Duration())
    result = _run(cli, ["--timeout", "1h30m"])
    assert result.exit_code == 0, result.output
    assert result.output == f"{timedelta(hours=1, minutes=30)!r}\n"


# --- Bare numbers use default_unit ------------------------------------------


@pytest.mark.parametrize(
    ("default_unit", "value", "expected"),
    [
        ("s", "45", timedelta(seconds=45)),
        ("s", "2.5", timedelta(seconds=2.5)),
        ("m", "45", timedelta(minutes=45)),
        ("h", "2.5", timedelta(hours=2.5)),
        ("d", "2", timedelta(days=2)),
        ("w", "1", timedelta(weeks=1)),
        ("ms", "1500", timedelta(milliseconds=1500)),
        ("M", "45", timedelta(minutes=45)),
    ],
)
def test_bare_number_uses_default_unit(default_unit, value, expected):
    d = click.Duration(default_unit=default_unit)
    assert d.convert(value, None, None) == expected


def test_explicit_unit_overrides_default_unit():
    d = click.Duration(default_unit="m")
    assert d.convert("45s", None, None) == timedelta(seconds=45)


@pytest.mark.parametrize("unit", ["x", "", "sec", "minutes", "y"])
def test_invalid_default_unit_raises_value_error(unit):
    with pytest.raises(ValueError):
        click.Duration(default_unit=unit)


def test_number_default_is_parsed_with_default_unit():
    cli = _timeout_cli(click.Duration(default_unit="m"), default=5)
    result = _run(cli, [])
    assert result.exit_code == 0, result.output
    assert result.output == f"{timedelta(minutes=5)!r}\n"


# --- timedelta values pass through ------------------------------------------


def test_timedelta_value_returned_unchanged():
    value = timedelta(minutes=7, microseconds=3)
    assert click.Duration().convert(value, None, None) is value


def test_timedelta_default_returned_unchanged():
    default = timedelta(minutes=2)
    cli = _timeout_cli(click.Duration(), default=default)
    result = _run(cli, [])
    assert result.exit_code == 0, result.output
    assert result.output == f"{default!r}\n"


def test_string_default_is_converted():
    cli = _timeout_cli(click.Duration(), default="2m")
    result = _run(cli, [])
    assert result.exit_code == 0, result.output
    assert result.output == f"{timedelta(minutes=2)!r}\n"


def test_envvar_is_converted():
    cli = _timeout_cli(click.Duration(), envvar="APP_TIMEOUT")
    result = _run(cli, [], env={"APP_TIMEOUT": "1h"})
    assert result.exit_code == 0, result.output
    assert result.output == f"{timedelta(hours=1)!r}\n"


# --- Invalid input ----------------------------------------------------------


@pytest.mark.parametrize(
    "value",
    [
        "1x",
        "",
        "   ",
        "h",
        "ms",
        "1m1h",
        "1s1m",
        "1ms1s",
        "1h1h",
        "1s1s",
        "-5s",
        "-5",
        "+5s",
        "1h 30m",
        "1.h",
        ".5h",
        "1,5h",
        "abc",
        "1hh",
        "1h30",
        "inf",
        "nan",
    ],
)
def test_invalid_strings_fail(value):
    with pytest.raises(click.BadParameter) as exc_info:
        click.Duration().convert(value, None, None)

    assert exc_info.value.message == f"{value!r} is not a valid duration."


@pytest.mark.parametrize("value", ["1m1h", "1h1h", "-5s", "1x"])
def test_invalid_string_on_command_line(value):
    cli = _timeout_cli(click.Duration())
    result = _run(cli, ["--timeout", value])
    assert result.exit_code == 2
    assert (
        f"Invalid value for '--timeout': '{value}' is not a valid duration."
        in result.output
    )


def test_negative_number_default_fails():
    with pytest.raises(click.BadParameter) as exc_info:
        click.Duration().convert(-5, None, None)

    assert exc_info.value.message == "-5 is not a valid duration."


def test_overflowing_value_fails():
    value = "9" * 20 + "w"
    with pytest.raises(click.BadParameter) as exc_info:
        click.Duration().convert(value, None, None)

    assert exc_info.value.message == f"{value!r} is not a valid duration."


# --- min/max bounds ---------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1s", timedelta(seconds=1)),
        ("30m", timedelta(minutes=30)),
        ("1h", timedelta(hours=1)),
    ],
)
def test_bounds_are_inclusive(value, expected):
    d = click.Duration(min=timedelta(seconds=1), max=timedelta(hours=1))
    assert d.convert(value, None, None) == expected


@pytest.mark.parametrize(
    ("kwargs", "value", "message"),
    [
        (
            {"min": timedelta(seconds=1), "max": timedelta(hours=1)},
            "2h",
            "2:00:00 is not in the range 0:00:01<=x<=1:00:00.",
        ),
        (
            {"min": timedelta(seconds=1), "max": timedelta(hours=1)},
            "500ms",
            "0:00:00.500000 is not in the range 0:00:01<=x<=1:00:00.",
        ),
        (
            {"min": timedelta(minutes=1)},
            "30s",
            "0:00:30 is not in the range x>=0:01:00.",
        ),
        (
            {"max": timedelta(days=1)},
            "2d",
            "2 days, 0:00:00 is not in the range x<=1 day, 0:00:00.",
        ),
    ],
)
def test_out_of_range_fails(kwargs, value, message):
    with pytest.raises(click.BadParameter) as exc_info:
        click.Duration(**kwargs).convert(value, None, None)

    assert exc_info.value.message == message


def test_out_of_range_on_command_line():
    cli = _timeout_cli(click.Duration(max=timedelta(minutes=5)))
    result = _run(cli, ["--timeout", "10m"])
    assert result.exit_code == 2
    assert (
        "Invalid value for '--timeout': 0:10:00 is not in the range x<=0:05:00."
        in result.output
    )


def test_timedelta_default_is_range_checked():
    d = click.Duration(max=timedelta(minutes=5))
    with pytest.raises(click.BadParameter) as exc_info:
        d.convert(timedelta(minutes=6), None, None)

    assert exc_info.value.message == "0:06:00 is not in the range x<=0:05:00."


def test_min_max_attributes_stored():
    lo, hi = timedelta(seconds=1), timedelta(hours=1)
    d = click.Duration(min=lo, max=hi, default_unit="m")
    assert d.min == lo
    assert d.max == hi
    assert d.default_unit == "m"


# --- Help metavar and info dict ---------------------------------------------


def test_get_metavar():
    cli = _timeout_cli(click.Duration())
    ctx = click.Context(cli)
    param = cli.params[0]
    assert param.type.get_metavar(param, ctx) == "DURATION"


def test_help_shows_metavar():
    cli = _timeout_cli(click.Duration())
    result = _run(cli, ["--help"])
    assert result.exit_code == 0
    assert "--timeout DURATION" in result.output


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({}, {"min": None, "max": None, "default_unit": "s"}),
        (
            {"min": timedelta(0), "max": timedelta(hours=1), "default_unit": "H"},
            {"min": timedelta(0), "max": timedelta(hours=1), "default_unit": "h"},
        ),
    ],
)
def test_to_info_dict(kwargs, expected):
    info = click.Duration(**kwargs).to_info_dict()
    assert info == {"param_type": "Duration", "name": "duration", **expected}


def test_option_info_dict_includes_type():
    cli = _timeout_cli(click.Duration(default_unit="m"))
    info = cli.params[0].to_info_dict()
    assert info["type"] == {
        "param_type": "Duration",
        "name": "duration",
        "min": None,
        "max": None,
        "default_unit": "m",
    }

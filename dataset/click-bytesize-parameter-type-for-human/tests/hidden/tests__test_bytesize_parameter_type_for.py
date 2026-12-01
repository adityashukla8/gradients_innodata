"""Tests for the ``click.ByteSize`` parameter type.

``click.ByteSize(min=None, max=None, binary_default=False)`` converts
human-readable data sizes such as ``512``, ``10K``, ``1.5MB`` or ``2GiB``
into an ``int`` number of bytes. Units are case-insensitive; decimal units
(``K``/``KB``, ``M``/``MB``, ...) are powers of 1000 unless
``binary_default`` is set, and ``KiB``-style units are always powers of
1024. Fractional numbers must give a whole number of bytes, optional
inclusive ``min``/``max`` bounds are checked, ``int`` values pass through,
and the type reports a ``SIZE`` metavar and its settings in
``to_info_dict``.

The fuller version adds: ``clamp`` (out-of-range sizes snap to the nearest
bound), ``min``/``max`` given as size strings and validated at construction,
the range shown in option help like ``IntRange``, and shell completion of
units that only offers sizes the type would accept.
"""

import pytest

import click
from click.testing import CliRunner


def _size_command(size_type, **option_kwargs):
    @click.command()
    @click.option("--size", type=size_type, **option_kwargs)
    def cli(size):
        click.echo(repr(size))

    return cli


# --- Rule: exported from the click namespace, with defaults -----------------


def test_exported_and_defaults():
    from click import ByteSize

    assert click.ByteSize is ByteSize
    assert isinstance(ByteSize(), click.ParamType)
    t = ByteSize()
    assert t.min is None
    assert t.max is None
    assert t.binary_default is False
    assert t.clamp is False


def test_attributes_store_constructor_arguments():
    t = click.ByteSize(min=10, max=2048, binary_default=True)
    assert t.min == 10
    assert t.max == 2048
    assert t.binary_default is True


# --- Rule: units (case-insensitive, decimal and binary) ---------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("0", 0),
        ("512", 512),
        ("512B", 512),
        ("512b", 512),
        ("10K", 10_000),
        ("10k", 10_000),
        ("10KB", 10_000),
        ("10kb", 10_000),
        ("10Kb", 10_000),
        ("3M", 3 * 1000**2),
        ("3MB", 3 * 1000**2),
        ("3mb", 3 * 1000**2),
        ("2G", 2 * 1000**3),
        ("2GB", 2 * 1000**3),
        ("1T", 1000**4),
        ("1TB", 1000**4),
        ("1KiB", 1024),
        ("1kib", 1024),
        ("1KIB", 1024),
        ("3MiB", 3 * 1024**2),
        ("2GiB", 2 * 1024**3),
        ("1TiB", 1024**4),
    ],
)
def test_units(value, expected):
    rv = click.ByteSize().convert(value, None, None)
    assert rv == expected
    assert type(rv) is int


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("10 MB", 10_000_000),
        ("10   KiB", 10 * 1024),
        ("  10K  ", 10_000),
        ("\t5\tB", 5),
    ],
)
def test_whitespace_allowed(value, expected):
    assert click.ByteSize().convert(value, None, None) == expected


# --- Rule: binary_default ---------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1K", 1024),
        ("1KB", 1024),
        ("1k", 1024),
        ("2M", 2 * 1024**2),
        ("2MB", 2 * 1024**2),
        ("1G", 1024**3),
        ("1GB", 1024**3),
        ("1T", 1024**4),
        ("1TB", 1024**4),
        ("1KiB", 1024),
        ("1MiB", 1024**2),
        ("7", 7),
        ("7B", 7),
    ],
)
def test_binary_default(value, expected):
    assert click.ByteSize(binary_default=True).convert(value, None, None) == expected


# --- Rule: fractional numbers -----------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1.5KB", 1500),
        ("1.5K", 1500),
        ("0.5KiB", 512),
        (".5KiB", 512),
        ("2.25MB", 2_250_000),
        ("1.0B", 1),
        ("3.0", 3),
    ],
)
def test_fractional_whole_bytes(value, expected):
    assert click.ByteSize().convert(value, None, None) == expected


def test_fractional_with_binary_default():
    assert click.ByteSize(binary_default=True).convert("1.5K", None, None) == 1536


@pytest.mark.parametrize("value", ["1.5B", "1.5", "0.0001K", "1.0001KiB"])
def test_fractional_not_whole(value):
    with pytest.raises(click.BadParameter) as exc_info:
        click.ByteSize().convert(value, None, None)

    assert exc_info.value.message == f"{value!r} is not a whole number of bytes."


def test_fractional_not_whole_message_via_cli():
    result = CliRunner().invoke(_size_command(click.ByteSize()), ["--size", "1.5B"])
    assert result.exit_code == 2
    assert (
        "Invalid value for '--size': '1.5B' is not a whole number of bytes."
        in result.output
    )


# --- Rule: invalid values ---------------------------------------------------


@pytest.mark.parametrize(
    "value",
    [
        "abc",
        "",
        "   ",
        "K",
        "-1K",
        "-1",
        "+1K",
        "10XB",
        "10 KBB",
        "10Ki",
        "10KiBB",
        "1e3",
        "1.",
        "1.2.3K",
        "1,000",
        "inf",
        "nan",
        "10 M B",
        "10K 5",
    ],
)
def test_invalid_size(value):
    with pytest.raises(click.BadParameter) as exc_info:
        click.ByteSize().convert(value, None, None)

    assert exc_info.value.message == f"{value!r} is not a valid size."


def test_invalid_size_message_via_cli():
    result = CliRunner().invoke(_size_command(click.ByteSize()), ["--size", "abc"])
    assert result.exit_code == 2
    assert "Invalid value for '--size': 'abc' is not a valid size." in result.output


def test_negative_size_via_cli():
    result = CliRunner().invoke(_size_command(click.ByteSize()), ["--size=-1K"])
    assert result.exit_code == 2
    assert "Invalid value for '--size': '-1K' is not a valid size." in result.output


@pytest.mark.parametrize("value", [True, False])
def test_bool_rejected(value):
    with pytest.raises(click.BadParameter) as exc_info:
        click.ByteSize().convert(value, None, None)

    assert exc_info.value.message == f"{value!r} is not a valid size."


def test_negative_int_rejected():
    with pytest.raises(click.BadParameter) as exc_info:
        click.ByteSize().convert(-5, None, None)

    assert exc_info.value.message == "-5 is not a valid size."


@pytest.mark.parametrize("value", [1.5, 1024.0, b"10K", [1]])
def test_other_types_rejected(value):
    with pytest.raises(click.BadParameter) as exc_info:
        click.ByteSize().convert(value, None, None)

    assert exc_info.value.message == f"{value!r} is not a valid size."


# --- Rule: min / max bounds -------------------------------------------------


@pytest.mark.parametrize(
    ("kwargs", "value", "expected"),
    [
        ({"min": 1024, "max": 2048}, "1KiB", 1024),
        ({"min": 1024, "max": 2048}, "2048", 2048),
        ({"min": 1024, "max": 2048}, "1.5KiB", 1536),
        ({"min": 1024}, "1TB", 1000**4),
        ({"max": 2048}, "0", 0),
        ({"min": 0, "max": 0}, "0B", 0),
    ],
)
def test_bounds_inclusive(kwargs, value, expected):
    assert click.ByteSize(**kwargs).convert(value, None, None) == expected


@pytest.mark.parametrize(
    ("kwargs", "value", "message"),
    [
        (
            {"min": 1024, "max": 2048},
            "1K",
            "1000 bytes is not in the range 1024<=x<=2048.",
        ),
        (
            {"min": 1024, "max": 2048},
            "2049",
            "2049 bytes is not in the range 1024<=x<=2048.",
        ),
        ({"min": 1024}, "1023B", "1023 bytes is not in the range x>=1024."),
        ({"max": 1000}, "1KiB", "1024 bytes is not in the range x<=1000."),
        (
            {"min": 2000, "binary_default": True},
            "1K",
            "1024 bytes is not in the range x>=2000.",
        ),
    ],
)
def test_bounds_violation(kwargs, value, message):
    with pytest.raises(click.BadParameter) as exc_info:
        click.ByteSize(**kwargs).convert(value, None, None)

    assert exc_info.value.message == message


def test_bounds_violation_via_cli():
    cli = _size_command(click.ByteSize(min=1024, max=2048))
    result = CliRunner().invoke(cli, ["--size", "4KiB"])
    assert result.exit_code == 2
    assert (
        "Invalid value for '--size': 4096 bytes is not in the range 1024<=x<=2048."
        in result.output
    )


# --- Rule: int values pass through after the bounds check -------------------


@pytest.mark.parametrize("value", [0, 1, 1024, 10**15])
def test_int_returned_unchanged(value):
    assert click.ByteSize().convert(value, None, None) == value


def test_int_bounds_checked():
    t = click.ByteSize(min=10, max=20)
    assert t.convert(15, None, None) == 15

    with pytest.raises(click.BadParameter) as exc_info:
        t.convert(21, None, None)

    assert exc_info.value.message == "21 bytes is not in the range 10<=x<=20."


def test_int_default():
    cli = _size_command(click.ByteSize(), default=4096)
    result = CliRunner().invoke(cli, [])
    assert result.exit_code == 0, result.output
    assert result.output == "4096\n"


def test_string_default():
    cli = _size_command(click.ByteSize(), default="4KiB")
    result = CliRunner().invoke(cli, [])
    assert result.exit_code == 0, result.output
    assert result.output == "4096\n"


def test_int_default_out_of_range():
    cli = _size_command(click.ByteSize(max=100), default=4096)
    result = CliRunner().invoke(cli, [])
    assert result.exit_code == 2
    assert "4096 bytes is not in the range x<=100." in result.output


def test_none_value_is_missing():
    assert click.ByteSize()(None) is None
    result = CliRunner().invoke(_size_command(click.ByteSize()), [])
    assert result.exit_code == 0
    assert result.output == "None\n"


# --- Rule: metavar and help ---------------------------------------------------


def test_metavar():
    cli = _size_command(click.ByteSize())
    ctx = click.Context(cli)
    param = cli.params[0]
    assert click.ByteSize().get_metavar(param, ctx) == "SIZE"

    result = CliRunner().invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "--size SIZE" in result.output


def test_metavar_argument():
    @click.command()
    @click.argument("size", type=click.ByteSize())
    def cli(size):
        click.echo(size)

    result = CliRunner().invoke(cli, ["--help"])
    assert "Usage: cli [OPTIONS] SIZE" in result.output


# --- Rule: to_info_dict -------------------------------------------------------


def test_to_info_dict_defaults():
    assert click.ByteSize().to_info_dict() == {
        "param_type": "ByteSize",
        "name": "bytesize",
        "min": None,
        "max": None,
        "binary_default": False,
        "clamp": False,
    }


def test_to_info_dict_custom():
    assert click.ByteSize(min=1, max=1024, binary_default=True).to_info_dict() == {
        "param_type": "ByteSize",
        "name": "bytesize",
        "min": 1,
        "max": 1024,
        "binary_default": True,
        "clamp": False,
    }


def test_to_info_dict_through_command():
    cli = _size_command(click.ByteSize(max=10))
    info = cli.to_info_dict(click.Context(cli))
    size_param = next(p for p in info["params"] if p["name"] == "size")
    assert size_param["type"] == {
        "param_type": "ByteSize",
        "name": "bytesize",
        "min": None,
        "max": 10,
        "binary_default": False,
        "clamp": False,
    }


# --- Interaction: command line, envvar, default_map, multiple, nargs, prompt -


def test_command_line_value():
    result = CliRunner().invoke(_size_command(click.ByteSize()), ["--size", "10 MB"])
    assert result.exit_code == 0, result.output
    assert result.output == "10000000\n"


def test_envvar_value():
    cli = _size_command(click.ByteSize(), envvar="APP_SIZE")
    result = CliRunner().invoke(cli, [], env={"APP_SIZE": "2GiB"})
    assert result.exit_code == 0, result.output
    assert result.output == f"{2 * 1024**3}\n"


def test_envvar_invalid_value():
    cli = _size_command(click.ByteSize(), envvar="APP_SIZE")
    result = CliRunner().invoke(cli, [], env={"APP_SIZE": "lots"})
    assert result.exit_code == 2
    assert "'lots' is not a valid size." in result.output


def test_envvar_multiple_split_on_whitespace():
    cli = _size_command(click.ByteSize(), envvar="APP_SIZES", multiple=True)
    result = CliRunner().invoke(cli, [], env={"APP_SIZES": "1K 2KiB 3"})
    assert result.exit_code == 0, result.output
    assert result.output == "(1000, 2048, 3)\n"


@pytest.mark.parametrize(
    ("default_value", "expected"), [("5MB", 5_000_000), (2048, 2048)]
)
def test_default_map(default_value, expected):
    cli = _size_command(click.ByteSize())
    result = CliRunner().invoke(cli, [], default_map={"size": default_value})
    assert result.exit_code == 0, result.output
    assert result.output == f"{expected}\n"


def test_default_map_invalid():
    cli = _size_command(click.ByteSize())
    result = CliRunner().invoke(cli, [], default_map={"size": "1.5B"})
    assert result.exit_code == 2
    assert "'1.5B' is not a whole number of bytes." in result.output


def test_multiple():
    cli = _size_command(click.ByteSize(), multiple=True)
    result = CliRunner().invoke(cli, ["--size", "1K", "--size", "1KiB"])
    assert result.exit_code == 0, result.output
    assert result.output == "(1000, 1024)\n"


def test_multiple_one_invalid():
    cli = _size_command(click.ByteSize(max=1000), multiple=True)
    result = CliRunner().invoke(cli, ["--size", "1K", "--size", "1KiB"])
    assert result.exit_code == 2
    assert (
        "Invalid value for '--size': 1024 bytes is not in the range x<=1000."
        in result.output
    )


def test_nargs_option():
    cli = _size_command(click.ByteSize(), nargs=2)
    result = CliRunner().invoke(cli, ["--size", "1MB", "1MiB"])
    assert result.exit_code == 0, result.output
    assert result.output == f"(1000000, {1024**2})\n"


def test_nargs_argument():
    @click.command()
    @click.argument("sizes", type=click.ByteSize(), nargs=-1)
    def cli(sizes):
        click.echo(repr(sizes))

    result = CliRunner().invoke(cli, ["512", "1k", "1.5 KiB"])
    assert result.exit_code == 0, result.output
    assert result.output == "(512, 1000, 1536)\n"


def test_argument_error_hint():
    @click.command()
    @click.argument("size", type=click.ByteSize())
    def cli(size):
        click.echo(size)

    result = CliRunner().invoke(cli, ["abc"])
    assert result.exit_code == 2
    assert "Invalid value for 'SIZE': 'abc' is not a valid size." in result.output


def test_prompt_retries_invalid_value():
    cli = _size_command(click.ByteSize(), prompt="Size")
    result = CliRunner().invoke(cli, [], input="abc\n4K\n")
    assert result.exit_code == 0, result.output
    assert "Error: 'abc' is not a valid size." in result.output
    assert result.output.endswith("4000\n")


# --- Rule: clamp ------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1K", 1024),
        ("0", 1024),
        ("1KiB", 1024),
        ("1.5KiB", 1536),
        ("2048", 2048),
        ("1MB", 2048),
        ("1TiB", 2048),
        (5, 1024),
        (10**12, 2048),
    ],
)
def test_clamp(value, expected):
    t = click.ByteSize(min=1024, max=2048, clamp=True)
    assert t.convert(value, None, None) == expected


def test_clamp_single_bound():
    assert click.ByteSize(min=100, clamp=True).convert("1", None, None) == 100
    assert click.ByteSize(min=100, clamp=True).convert("1TB", None, None) == 1000**4
    assert click.ByteSize(max=100, clamp=True).convert("1K", None, None) == 100
    assert click.ByteSize(max=100, clamp=True).convert("0", None, None) == 0


def test_clamp_without_bounds_is_noop():
    assert click.ByteSize(clamp=True).convert("1TiB", None, None) == 1024**4


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("abc", "'abc' is not a valid size."),
        ("-1K", "'-1K' is not a valid size."),
        (-1, "-1 is not a valid size."),
        (True, "True is not a valid size."),
        ("1.5B", "'1.5B' is not a whole number of bytes."),
        ("0.5", "'0.5' is not a whole number of bytes."),
    ],
)
def test_clamp_does_not_hide_invalid_values(value, message):
    t = click.ByteSize(min=1024, max=2048, clamp=True)

    with pytest.raises(click.BadParameter) as exc_info:
        t.convert(value, None, None)

    assert exc_info.value.message == message


def test_clamp_default_and_envvar_via_cli():
    cli = _size_command(
        click.ByteSize(max="1MiB", clamp=True), default="1GB", envvar="APP_SIZE"
    )
    runner = CliRunner()
    result = runner.invoke(cli, [])
    assert result.exit_code == 0, result.output
    assert result.output == f"{1024**2}\n"

    result = runner.invoke(cli, [], env={"APP_SIZE": "2KiB"})
    assert result.exit_code == 0, result.output
    assert result.output == "2048\n"


def test_clamp_in_info_dict():
    info = click.ByteSize(min="1K", clamp=True).to_info_dict()
    assert info["clamp"] is True
    assert info["min"] == 1000


# --- Rule: min / max as size strings, validated at construction -------------


@pytest.mark.parametrize(
    ("kwargs", "expected_min", "expected_max"),
    [
        ({"min": "1K", "max": "1MiB"}, 1000, 1024**2),
        ({"min": "1k", "max": "1 MB"}, 1000, 1000**2),
        ({"min": "1K", "max": "1M", "binary_default": True}, 1024, 1024**2),
        ({"min": "1KiB", "binary_default": True}, 1024, None),
        ({"min": "1.5KB"}, 1500, None),
        ({"max": "0"}, None, 0),
        ({"min": 0, "max": "0B"}, 0, 0),
        ({"min": "2KiB", "max": 2048}, 2048, 2048),
    ],
)
def test_bounds_from_size_strings(kwargs, expected_min, expected_max):
    t = click.ByteSize(**kwargs)
    assert t.min == expected_min
    assert t.max == expected_max
    assert t.min is None or type(t.min) is int
    assert t.max is None or type(t.max) is int


def test_string_bounds_used_in_conversion_and_messages():
    t = click.ByteSize(min="1KiB", max="1M", binary_default=True)

    assert t.convert("1K", None, None) == 1024

    with pytest.raises(click.BadParameter) as exc_info:
        t.convert("1023", None, None)

    assert exc_info.value.message == (
        "1023 bytes is not in the range 1024<=x<=1048576."
    )


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"min": 1.5}, "ByteSize 'min' must be an int, a str or None, not float."),
        ({"max": True}, "ByteSize 'max' must be an int, a str or None, not bool."),
        ({"max": b"1K"}, "ByteSize 'max' must be an int, a str or None, not bytes."),
    ],
)
def test_bound_type_error(kwargs, message):
    with pytest.raises(TypeError) as exc_info:
        click.ByteSize(**kwargs)

    assert str(exc_info.value) == message


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"min": -1}, "ByteSize 'min' is not a valid size: -1."),
        ({"max": "lots"}, "ByteSize 'max' is not a valid size: 'lots'."),
        ({"min": "-1K"}, "ByteSize 'min' is not a valid size: '-1K'."),
        ({"min": "1.5B"}, "ByteSize 'min' is not a whole number of bytes: '1.5B'."),
        (
            {"min": "1MiB", "max": "1MB"},
            "ByteSize 'min' (1048576) must not be greater than 'max' (1000000).",
        ),
        (
            {"min": 5, "max": 4},
            "ByteSize 'min' (5) must not be greater than 'max' (4).",
        ),
    ],
)
def test_bound_value_error(kwargs, message):
    with pytest.raises(ValueError) as exc_info:
        click.ByteSize(**kwargs)

    assert str(exc_info.value) == message


def test_binary_default_changes_bound_order():
    # "1M" is 1000000 with decimal units, but 1048576 with binary units.
    assert click.ByteSize(min="1M", max=1_000_000).min == 1_000_000

    with pytest.raises(ValueError):
        click.ByteSize(min="1M", max=1_000_000, binary_default=True)


# --- Rule: range shown in option help ---------------------------------------


def _help_record(size_type, **option_kwargs):
    cli = _size_command(size_type, **option_kwargs)
    ctx = click.Context(cli)
    return cli.params[0].get_help_record(ctx)


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"min": 1024, "max": 2048}, "[1024<=x<=2048]"),
        ({"min": "1KiB"}, "[x>=1024]"),
        ({"max": "1MB"}, "[x<=1000000]"),
        ({"max": "1M", "binary_default": True}, "[x<=1048576]"),
        ({"min": 1, "max": 2, "clamp": True}, "[1<=x<=2]"),
    ],
)
def test_help_shows_range(kwargs, expected):
    assert _help_record(click.ByteSize(**kwargs)) == ("--size SIZE", expected)


def test_help_without_bounds_has_no_range():
    assert _help_record(click.ByteSize()) == ("--size SIZE", "")
    assert _help_record(click.ByteSize(clamp=True)) == ("--size SIZE", "")


def test_help_range_with_default_and_help_text():
    record = _help_record(
        click.ByteSize(min="1KiB", max="1MiB"),
        default="4KiB",
        show_default=True,
        help="Cache size.",
    )
    assert record == (
        "--size SIZE",
        "Cache size.  [default: 4KiB; 1024<=x<=1048576]",
    )


def test_help_range_on_help_page():
    cli = _size_command(click.ByteSize(max="1K"), required=True)
    result = CliRunner().invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "--size SIZE  [x<=1000; required]" in result.output


# --- Rule: shell completion of units ----------------------------------------


def _complete(size_type, incomplete):
    from click.shell_completion import ShellComplete

    cli = _size_command(size_type)
    comp = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE")
    return [(c.value, c.help) for c in comp.get_completions(["--size"], incomplete)]


def test_completion_all_units_after_number():
    assert _complete(click.ByteSize(), "2") == [
        ("2B", "2 bytes"),
        ("2K", "2000 bytes"),
        ("2KB", "2000 bytes"),
        ("2KiB", "2048 bytes"),
        ("2M", "2000000 bytes"),
        ("2MB", "2000000 bytes"),
        ("2MiB", f"{2 * 1024**2} bytes"),
        ("2G", f"{2 * 1000**3} bytes"),
        ("2GB", f"{2 * 1000**3} bytes"),
        ("2GiB", f"{2 * 1024**3} bytes"),
        ("2T", f"{2 * 1000**4} bytes"),
        ("2TB", f"{2 * 1000**4} bytes"),
        ("2TiB", f"{2 * 1024**4} bytes"),
    ]


def test_completion_singular_byte():
    assert _complete(click.ByteSize(), "1b") == [("1b", "1 byte")]


@pytest.mark.parametrize(
    ("incomplete", "expected"),
    [
        ("10k", ["10k", "10kB", "10kiB"]),
        ("10K", ["10K", "10KB", "10KiB"]),
        ("10KI", ["10KIB"]),
        ("10kib", ["10kib"]),
        ("10m", ["10m", "10mB", "10miB"]),
        ("10t", ["10t", "10tB", "10tiB"]),
    ],
)
def test_completion_keeps_typed_text(incomplete, expected):
    assert [v for v, _ in _complete(click.ByteSize(), incomplete)] == expected


@pytest.mark.parametrize(
    "incomplete", ["", "abc", "K", "-1", "-1K", "10x", "10kx", "10 K", "1.", "1e3"]
)
def test_completion_nothing_for_non_numbers(incomplete):
    assert _complete(click.ByteSize(), incomplete) == []


def test_completion_skips_fractional_bytes():
    assert [v for v, _ in _complete(click.ByteSize(), "1.5")][:4] == [
        "1.5K",
        "1.5KB",
        "1.5KiB",
        "1.5M",
    ]
    assert _complete(click.ByteSize(), "1.5b") == []
    assert _complete(click.ByteSize(), "0.0001k") == []


def test_completion_respects_bounds():
    t = click.ByteSize(min="1KiB", max="1MB")
    assert [v for v, _ in _complete(t, "1")] == ["1KiB", "1M", "1MB"]
    assert _complete(t, "1g") == []


def test_completion_with_clamp_shows_clamped_size():
    t = click.ByteSize(max="1MB", clamp=True)
    assert _complete(t, "1g") == [
        ("1g", "1000000 bytes"),
        ("1gB", "1000000 bytes"),
        ("1giB", "1000000 bytes"),
    ]


def test_completion_follows_binary_default():
    assert _complete(click.ByteSize(binary_default=True), "1k") == [
        ("1k", "1024 bytes"),
        ("1kB", "1024 bytes"),
        ("1kiB", "1024 bytes"),
    ]


def test_completion_custom_shell_complete_overrides_type():
    from click.shell_completion import ShellComplete

    @click.command()
    @click.option(
        "--size",
        type=click.ByteSize(),
        shell_complete=lambda ctx, param, incomplete: ["64K"],
    )
    def cli(size):
        pass

    comp = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE")
    assert [c.value for c in comp.get_completions(["--size"], "1")] == ["64K"]

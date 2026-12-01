"""Tests for the registry mapping Python classes to parameter types.

``click.register_type(py_type, param_type)`` maps a Python class to a
:class:`click.ParamType` instance, or to a zero-argument factory that
creates one. Afterwards ``type=py_type``, a ``default`` that is an
instance of ``py_type``, or a tuple default containing one, resolves to
the registered parameter type. Lookup follows the class's MRO.
``click.unregister_type(py_type)`` removes a registration.

A factory registered with ``pass_type=True`` is called with the concrete
class being resolved. ``click.get_registered_type(py_type)`` resolves a
class through the registry. Types are resolved when a parameter is
created, and registered types take part in every place Click converts or
describes values: command line, environment variables, ``default_map``,
prompts, help and shell completion. ``type=tuple[A, B]`` and
``typing.Tuple[A, B]`` resolve to ``click.Tuple([A, B])``.
"""

from __future__ import annotations

import enum
import pathlib
import typing
from decimal import Decimal

import pytest

import click
from click.testing import CliRunner


class DecimalType(click.ParamType):
    name = "decimal"

    def convert(self, value, param, ctx):
        if isinstance(value, Decimal):
            return value

        try:
            return Decimal(value)
        except Exception:
            self.fail(f"{value!r} is not a decimal.", param, ctx)


class Base:
    def __init__(self, value="base"):
        self.value = value


class Child(Base):
    pass


class GrandChild(Child):
    pass


class BaseType(click.ParamType):
    name = "base"

    def convert(self, value, param, ctx):
        return Base(value)


class ChildType(click.ParamType):
    name = "child"

    def convert(self, value, param, ctx):
        return Child(value)


class Color(enum.Enum):
    RED = "red"
    BLUE = "blue"


class Level(enum.IntEnum):
    LOW = 1
    HIGH = 2


class Port(int):
    pass


class PortType(click.ParamType):
    name = "port"

    def convert(self, value, param, ctx):
        return Port(value)


class CompletingDecimalType(DecimalType):
    def shell_complete(self, ctx, param, incomplete):
        from click.shell_completion import CompletionItem

        return [
            CompletionItem(v) for v in ("1.0", "2.5", "10") if v.startswith(incomplete)
        ]


@pytest.fixture(autouse=True)
def clean_registry():
    yield
    unregister_type = getattr(click, "unregister_type", None)

    if unregister_type is None:
        return

    for py_type in (
        Decimal,
        Base,
        Child,
        GrandChild,
        Color,
        Level,
        Port,
        enum.Enum,
        pathlib.Path,
    ):
        try:
            unregister_type(py_type)
        except KeyError:
            pass


# --- Rule: an explicit Python type resolves to the registered instance ---


def test_explicit_type_uses_registered_instance():
    instance = DecimalType()
    click.register_type(Decimal, instance)
    opt = click.Option(["--x"], type=Decimal)
    assert opt.type is instance


def test_registered_instance_shared_between_parameters():
    instance = DecimalType()
    click.register_type(Decimal, instance)
    a = click.Option(["--a"], type=Decimal)
    b = click.Argument(["b"], type=Decimal)
    assert a.type is instance
    assert b.type is instance


def test_registered_type_converts_command_line_value():
    click.register_type(Decimal, DecimalType())

    @click.command()
    @click.option("--x", type=Decimal)
    def cli(x):
        click.echo(repr(x))

    result = CliRunner().invoke(cli, ["--x", "1.50"])
    assert result.exit_code == 0, result.output
    assert result.output == "Decimal('1.50')\n"


def test_registered_type_failure_is_usage_error():
    click.register_type(Decimal, DecimalType())

    @click.command()
    @click.option("--x", type=Decimal)
    def cli(x):
        pass

    result = CliRunner().invoke(cli, ["--x", "abc"])
    assert result.exit_code == 2
    assert "'abc' is not a decimal." in result.output


def test_registered_type_used_by_convert_type_via_tuple_type():
    instance = DecimalType()
    click.register_type(Decimal, instance)
    tup = click.Tuple([Decimal, int])
    assert tup.types[0] is instance
    assert tup.types[1] is click.INT


def test_register_stdlib_and_enum_types():
    path_type = click.Path(path_type=pathlib.Path)
    choice = click.Choice(Color)
    click.register_type(pathlib.Path, path_type)
    click.register_type(Color, choice)
    assert click.Option(["--p"], type=pathlib.Path).type is path_type
    assert click.Option(["--c"], type=Color).type is choice


# --- Rule: a factory is called once per resolution ---


def test_factory_class_creates_fresh_instance_per_parameter():
    click.register_type(Decimal, DecimalType)
    a = click.Option(["--a"], type=Decimal)
    b = click.Option(["--b"], type=Decimal)
    assert isinstance(a.type, DecimalType)
    assert isinstance(b.type, DecimalType)
    assert a.type is not b.type


def test_factory_function_called_once_per_parameter():
    calls = []

    def factory():
        calls.append(None)
        return DecimalType()

    click.register_type(Decimal, factory)
    assert calls == []
    click.Option(["--a"], type=Decimal)
    assert len(calls) == 1
    click.Option(["--b"], default=Decimal("1"))
    assert len(calls) == 2


def test_factory_returning_non_param_type_raises_type_error():
    click.register_type(Decimal, lambda: "nope")

    with pytest.raises(TypeError, match="not a ParamType instance"):
        click.Option(["--x"], type=Decimal)


# --- Rule: lookup walks the MRO; exact registrations win ---


def test_base_registration_covers_subclasses():
    instance = BaseType()
    click.register_type(Base, instance)
    assert click.Option(["--a"], type=Child).type is instance
    assert click.Option(["--b"], type=GrandChild).type is instance


def test_exact_registration_beats_base_registration():
    base = BaseType()
    child = ChildType()
    click.register_type(Base, base)
    click.register_type(Child, child)
    assert click.Option(["--a"], type=Base).type is base
    assert click.Option(["--b"], type=Child).type is child
    # The nearest registered ancestor wins.
    assert click.Option(["--c"], type=GrandChild).type is child


def test_base_registration_covers_subclass_default():
    instance = BaseType()
    click.register_type(Base, instance)
    assert click.Option(["--a"], default=GrandChild()).type is instance


def test_registration_for_subclass_does_not_affect_base():
    click.register_type(Child, ChildType())
    opt = click.Option(["--a"], type=Base)
    assert not isinstance(opt.type, ChildType)
    assert opt.type.name == "Base"


# --- Rule: inference from defaults ---


def test_default_infers_registered_type():
    instance = DecimalType()
    click.register_type(Decimal, instance)
    opt = click.Option(["--x"], default=Decimal("1"))
    assert opt.type is instance


def test_default_inferred_type_converts_value():
    click.register_type(Decimal, DecimalType())

    @click.command()
    @click.option("--x", default=Decimal("1.5"))
    def cli(x):
        click.echo(repr(x))

    runner = CliRunner()
    result = runner.invoke(cli, [])
    assert result.output == "Decimal('1.5')\n"
    result = runner.invoke(cli, ["--x", "2.25"])
    assert result.output == "Decimal('2.25')\n"


def test_unregistered_default_falls_back_to_string():
    opt = click.Option(["--x"], default=Decimal("1"))
    assert opt.type is click.STRING


def test_nargs_default_infers_registered_type_per_item():
    instance = DecimalType()
    click.register_type(Decimal, instance)
    opt = click.Option(["--x"], nargs=2, default=(Decimal("1"), Decimal("2")))
    assert opt.type is instance


def test_tuple_default_gives_tuple_of_registered_and_builtin():
    instance = DecimalType()
    click.register_type(Decimal, instance)
    opt = click.Option(["--x"], multiple=True, default=[(Decimal("1"), 2)])
    assert isinstance(opt.type, click.Tuple)
    assert opt.type.types[0] is instance
    assert opt.type.types[1] is click.INT
    assert opt.nargs == 2


def test_tuple_default_converts_values():
    click.register_type(Decimal, DecimalType())

    @click.command()
    @click.option("--x", multiple=True, default=[(Decimal("1"), 2)])
    def cli(x):
        click.echo(repr(x))

    runner = CliRunner()
    result = runner.invoke(cli, ["--x", "3.5", "4"])
    assert result.exit_code == 0, result.output
    assert result.output == "((Decimal('3.5'), 4),)\n"


def test_explicit_param_type_instance_wins_over_registry():
    click.register_type(Decimal, DecimalType())
    opt = click.Option(["--x"], type=click.STRING, default=Decimal("1"))
    assert opt.type is click.STRING


def test_flag_value_infers_registered_type():
    instance = DecimalType()
    click.register_type(Decimal, instance)
    opt = click.Option(["--x"], flag_value=Decimal("1"))
    assert opt.type is instance


# --- Rule: built-in mappings cannot be overridden ---


@pytest.mark.parametrize("py_type", [str, int, float, bool])
def test_register_builtin_raises_value_error(py_type):
    with pytest.raises(ValueError) as exc_info:
        click.register_type(py_type, DecimalType())

    assert str(exc_info.value) == (
        f"Cannot override built-in type mapping for '{py_type.__name__}'."
    )


@pytest.mark.parametrize(
    ("py_type", "expected"),
    [(str, click.STRING), (int, click.INT), (float, click.FLOAT), (bool, click.BOOL)],
)
def test_builtin_mappings_unchanged_after_failed_register(py_type, expected):
    with pytest.raises(ValueError):
        click.register_type(py_type, DecimalType())

    assert click.Option(["--x"], type=py_type).type is expected


def test_register_object_raises_value_error():
    with pytest.raises(ValueError) as exc_info:
        click.register_type(object, DecimalType())

    assert str(exc_info.value) == "Cannot register a type mapping for 'object'."


# --- Rule: invalid arguments raise TypeError ---


@pytest.mark.parametrize(
    "py_type", [Decimal("1"), "Decimal", None, lambda value: value, 42]
)
def test_register_non_class_raises_type_error(py_type):
    with pytest.raises(TypeError, match="expects a class"):
        click.register_type(py_type, DecimalType())


@pytest.mark.parametrize("param_type", [None, "decimal", 42])
def test_register_non_callable_param_type_raises_type_error(param_type):
    with pytest.raises(TypeError, match="ParamType instance or a callable"):
        click.register_type(Decimal, param_type)


# --- Rule: unregister_type ---


def test_unregister_unknown_type_raises_key_error():
    with pytest.raises(KeyError):
        click.unregister_type(Decimal)


def test_unregister_twice_raises_key_error():
    click.register_type(Decimal, DecimalType())
    click.unregister_type(Decimal)

    with pytest.raises(KeyError):
        click.unregister_type(Decimal)


def test_unregister_restores_func_param_type_fallback():
    click.register_type(Decimal, DecimalType())
    click.unregister_type(Decimal)
    opt = click.Option(["--x"], type=Decimal)
    assert not isinstance(opt.type, DecimalType)
    # The fallback wraps the callable, named after it.
    assert opt.type.name == "Decimal"
    assert opt.type.convert("1.5", None, None) == Decimal("1.5")


def test_unregister_restores_string_fallback_for_default():
    click.register_type(Decimal, DecimalType())
    click.unregister_type(Decimal)
    assert click.Option(["--x"], default=Decimal("1")).type is click.STRING


def test_unregister_only_removes_exact_class():
    base = BaseType()
    click.register_type(Base, base)
    click.register_type(Child, ChildType())

    with pytest.raises(KeyError):
        click.unregister_type(GrandChild)

    click.unregister_type(Child)
    assert click.Option(["--x"], type=Child).type is base


# --- Rule: re-registering replaces the previous entry ---


def test_register_again_replaces_entry():
    first = DecimalType()
    second = DecimalType()
    click.register_type(Decimal, first)
    click.register_type(Decimal, second)
    assert click.Option(["--x"], type=Decimal).type is second

    # A single unregister removes it entirely.
    click.unregister_type(Decimal)

    with pytest.raises(KeyError):
        click.unregister_type(Decimal)


def test_register_returns_none():
    assert click.register_type(Decimal, DecimalType()) is None
    assert click.unregister_type(Decimal) is None


# --- Interaction: existing behaviour is preserved ---


def test_uninstantiated_param_type_still_asserts():
    with pytest.raises(AssertionError, match="uninstantiated parameter type"):
        click.Option(["--x"], type=click.types.IntParamType)


def test_registered_param_type_class_used_as_factory_not_asserted():
    click.register_type(Decimal, DecimalType)
    assert isinstance(click.Option(["--x"], type=Decimal).type, DecimalType)


def test_unregistered_callable_type_still_func_param_type():
    def upper(value):
        return value.upper()

    click.register_type(Decimal, DecimalType())
    opt = click.Option(["--x"], type=upper)
    assert opt.type.name == "upper"
    assert opt.type.convert("abc", None, None) == "ABC"


def test_builtin_subclass_can_be_registered():
    instance = PortType()
    click.register_type(Port, instance)
    assert click.Option(["--a"], type=Port).type is instance
    assert click.Option(["--b"], default=Port(80)).type is instance
    # The exact built-in is unaffected.
    assert click.Option(["--c"], type=int).type is click.INT
    assert click.Option(["--d"], default=80).type is click.INT


# --- Rule: pass_type factories receive the concrete class ---


def test_pass_type_factory_receives_concrete_subclass():
    seen = []

    def factory(cls):
        seen.append(cls)
        return BaseType()

    click.register_type(Base, factory, pass_type=True)
    click.Option(["--a"], type=GrandChild)
    click.Option(["--b"], default=Child())
    click.Option(["--c"], type=Base)
    assert seen == [GrandChild, Child, Base]


def test_pass_type_default_is_false():
    calls = []

    def factory(*args):
        calls.append(args)
        return DecimalType()

    click.register_type(Decimal, factory)
    click.Option(["--a"], type=Decimal)
    assert calls == [()]


def test_pass_type_enum_registration_with_choice():
    click.register_type(enum.Enum, click.Choice, pass_type=True)
    opt = click.Option(["--c"], type=Color)
    assert isinstance(opt.type, click.Choice)
    assert tuple(opt.type.choices) == (Color.RED, Color.BLUE)


def test_pass_type_enum_registration_covers_int_enum():
    # IntEnum has int before Enum in its MRO; int is a built-in mapping,
    # not a registry entry, so the Enum registration still applies.
    click.register_type(enum.Enum, click.Choice, pass_type=True)
    explicit = click.Option(["--a"], type=Level)
    inferred = click.Option(["--b"], default=Level.HIGH)

    for opt in (explicit, inferred):
        assert isinstance(opt.type, click.Choice)
        assert tuple(opt.type.choices) == (Level.LOW, Level.HIGH)


def test_pass_type_enum_end_to_end():
    click.register_type(enum.Enum, click.Choice, pass_type=True)

    @click.command()
    @click.option("--color", default=Color.RED, show_default=True)
    @click.option("--level", type=Level)
    def cli(color, level):
        click.echo(f"{color!r} {level!r}")

    runner = CliRunner()
    result = runner.invoke(cli, ["--color", "BLUE", "--level", "HIGH"])
    assert result.exit_code == 0, result.output
    assert result.output == "<Color.BLUE: 'blue'> <Level.HIGH: 2>\n"

    result = runner.invoke(cli, ["--help"])
    assert "--color [RED|BLUE]" in result.output
    assert "[default: RED]" in result.output
    assert "--level [LOW|HIGH]" in result.output

    result = runner.invoke(cli, ["--color", "GREEN"])
    assert result.exit_code == 2
    assert "Invalid value for '--color'" in result.output


def test_pass_type_tuple_default_passes_each_element_class():
    seen = []

    def factory(cls):
        seen.append(cls)
        return BaseType()

    click.register_type(Base, factory, pass_type=True)
    opt = click.Option(["--x"], multiple=True, default=[(Child(), GrandChild(), 1)])
    assert isinstance(opt.type, click.Tuple)
    assert seen == [Child, GrandChild]
    assert opt.type.types[2] is click.INT


def test_pass_type_with_instance_raises_type_error():
    with pytest.raises(TypeError) as exc_info:
        click.register_type(Decimal, DecimalType(), pass_type=True)

    assert str(exc_info.value) == (
        "'pass_type' requires a callable factory, not a ParamType instance."
    )

    with pytest.raises(KeyError):
        click.unregister_type(Decimal)


def test_pass_type_is_keyword_only():
    with pytest.raises(TypeError):
        click.register_type(Decimal, DecimalType, True)


def test_reregister_without_pass_type_resets_it():
    calls = []

    def factory(*args):
        calls.append(args)
        return DecimalType()

    click.register_type(Decimal, factory, pass_type=True)
    click.register_type(Decimal, factory)
    click.Option(["--a"], type=Decimal)
    assert calls == [()]


# --- Rule: get_registered_type ---


def test_get_registered_type_returns_instance():
    instance = DecimalType()
    click.register_type(Decimal, instance)
    assert click.get_registered_type(Decimal) is instance


def test_get_registered_type_walks_mro_and_prefers_exact():
    base = BaseType()
    child = ChildType()
    click.register_type(Base, base)
    assert click.get_registered_type(GrandChild) is base
    click.register_type(Child, child)
    assert click.get_registered_type(GrandChild) is child
    assert click.get_registered_type(Base) is base


def test_get_registered_type_calls_factory_each_time():
    click.register_type(enum.Enum, click.Choice, pass_type=True)
    first = click.get_registered_type(Color)
    second = click.get_registered_type(Color)
    assert isinstance(first, click.Choice)
    assert tuple(first.choices) == (Color.RED, Color.BLUE)
    assert first is not second


@pytest.mark.parametrize("py_type", [Decimal, str, int, float, bool, object, Child])
def test_get_registered_type_unregistered_returns_none(py_type):
    assert click.get_registered_type(py_type) is None


def test_get_registered_type_none_after_unregister():
    click.register_type(Decimal, DecimalType())
    click.unregister_type(Decimal)
    assert click.get_registered_type(Decimal) is None


@pytest.mark.parametrize(
    "value", [Decimal("1"), "Decimal", None, tuple[int, str], list[Decimal]]
)
def test_get_registered_type_non_class_raises_type_error(value):
    with pytest.raises(TypeError, match="expects a class"):
        click.get_registered_type(value)


@pytest.mark.parametrize("py_type", [tuple[int, str], list[Decimal]])
def test_register_generic_alias_raises_type_error(py_type):
    with pytest.raises(TypeError, match="expects a class"):
        click.register_type(py_type, DecimalType())


# --- Rule: types are resolved when the parameter is created ---


def test_registration_after_definition_does_not_change_command():
    @click.command()
    @click.option("--x", type=Decimal)
    @click.option("--y", default=Decimal("1"))
    def cli(x, y):
        pass

    click.register_type(Decimal, DecimalType())
    x, y = cli.params[:2]
    assert not isinstance(x.type, DecimalType)
    assert y.type is click.STRING


def test_unregister_after_definition_keeps_resolved_type():
    instance = DecimalType()
    click.register_type(Decimal, instance)

    @click.command()
    @click.option("--x", type=Decimal)
    def cli(x):
        click.echo(repr(x))

    click.unregister_type(Decimal)
    assert cli.params[0].type is instance
    result = CliRunner().invoke(cli, ["--x", "abc"])
    assert result.exit_code == 2
    assert "'abc' is not a decimal." in result.output


def test_replacing_registration_keeps_existing_parameter_type():
    first = DecimalType()
    click.register_type(Decimal, first)
    opt = click.Option(["--x"], type=Decimal)
    click.register_type(Decimal, DecimalType())
    assert opt.type is first


# --- Rule: registered types are used by every conversion source ---


@pytest.fixture
def decimal_cli():
    click.register_type(Decimal, CompletingDecimalType)

    @click.command()
    @click.option("--x", type=Decimal, envvar="X_VALUE")
    @click.option("--y", default=Decimal("1.5"), show_default=True)
    def cli(x, y):
        click.echo(f"{x!r} {y!r}")

    return cli


def test_environment_variable_uses_registered_type(decimal_cli):
    runner = CliRunner()
    result = runner.invoke(decimal_cli, [], env={"X_VALUE": "2.5"})
    assert result.exit_code == 0, result.output
    assert result.output == "Decimal('2.5') Decimal('1.5')\n"

    result = runner.invoke(decimal_cli, [], env={"X_VALUE": "abc"})
    assert result.exit_code == 2
    assert "Invalid value for '--x': 'abc' is not a decimal." in result.output


def test_default_map_uses_registered_type(decimal_cli):
    result = CliRunner().invoke(decimal_cli, [], default_map={"x": "3", "y": "4.25"})
    assert result.exit_code == 0, result.output
    assert result.output == "Decimal('3') Decimal('4.25')\n"


def test_prompt_uses_registered_type():
    click.register_type(Decimal, DecimalType())

    @click.command()
    @click.option("--x", type=Decimal, prompt=True)
    def cli(x):
        click.echo(repr(x))

    result = CliRunner().invoke(cli, [], input="abc\n2.5\n")
    assert result.exit_code == 0, result.output
    assert "Error: 'abc' is not a decimal." in result.output
    assert result.output.endswith("Decimal('2.5')\n")


def test_help_uses_registered_type_metavar(decimal_cli):
    result = CliRunner().invoke(decimal_cli, ["--help"])
    assert "--x DECIMAL" in result.output
    assert "--y DECIMAL" in result.output
    assert "[default: 1.5]" in result.output


def test_shell_completion_uses_registered_type(decimal_cli):
    from click.shell_completion import ShellComplete

    comp = ShellComplete(decimal_cli, {}, "cli", "_CLI_COMPLETE")
    assert [c.value for c in comp.get_completions(["--x"], "")] == [
        "1.0",
        "2.5",
        "10",
    ]
    assert [c.value for c in comp.get_completions(["--y"], "1")] == ["1.0", "10"]


def test_info_dict_reports_registered_type(decimal_cli):
    info = decimal_cli.to_info_dict(click.Context(decimal_cli))
    x_info = info["params"][0]
    assert x_info["type"]["param_type"] == "CompletingDecimalType"
    assert x_info["type"]["name"] == "decimal"


# --- Rule: tuple[...] annotations resolve to Tuple ---


@pytest.mark.parametrize("annotation", [tuple[Decimal, int], typing.Tuple[Decimal, int]])
def test_tuple_annotation_resolves_to_tuple(annotation):
    instance = DecimalType()
    click.register_type(Decimal, instance)
    opt = click.Option(["--x"], type=annotation)
    assert isinstance(opt.type, click.Tuple)
    assert opt.type.types[0] is instance
    assert opt.type.types[1] is click.INT
    assert opt.nargs == 2


def test_tuple_annotation_builtin_and_unregistered_elements():
    opt = click.Argument(["x"], type=tuple[str, float, bool, Decimal])
    types = opt.type.types
    assert types[:3] == [click.STRING, click.FLOAT, click.BOOL]
    # An unregistered class keeps the callable fallback.
    assert types[3].name == "Decimal"
    assert types[3].convert("1.5", None, None) == Decimal("1.5")
    assert opt.nargs == 4


def test_tuple_annotation_end_to_end():
    click.register_type(Decimal, DecimalType())

    @click.command()
    @click.option("--pair", type=tuple[Decimal, int], multiple=True)
    def cli(pair):
        click.echo(repr(pair))

    runner = CliRunner()
    result = runner.invoke(cli, ["--pair", "1.5", "2", "--pair", "3", "4"])
    assert result.exit_code == 0, result.output
    assert result.output == "((Decimal('1.5'), 2), (Decimal('3'), 4))\n"

    result = runner.invoke(cli, ["--help"])
    assert "--pair <DECIMAL INTEGER>..." in result.output

    result = runner.invoke(cli, ["--pair", "1", "x"])
    assert result.exit_code == 2
    assert "'x' is not a valid integer." in result.output


def test_tuple_annotation_wins_over_default():
    opt = click.Option(["--x"], type=tuple[int, int], default=("a", "b"))
    assert [ty for ty in opt.type.types] == [click.INT, click.INT]


def test_tuple_annotation_pass_type_element():
    click.register_type(enum.Enum, click.Choice, pass_type=True)
    opt = click.Option(["--x"], type=tuple[Color, Level])
    color, level = opt.type.types
    assert tuple(color.choices) == (Color.RED, Color.BLUE)
    assert tuple(level.choices) == (Level.LOW, Level.HIGH)


@pytest.mark.parametrize(
    "annotation", [tuple[Decimal, ...], typing.Tuple[int, ...], tuple[str, ...]]
)
def test_variadic_tuple_annotation_raises(annotation):
    with pytest.raises(ValueError) as exc_info:
        click.Option(["--x"], type=annotation)

    assert str(exc_info.value) == (
        "Variadic tuple types are not supported. Use 'nargs=-1' or"
        " 'multiple=True' with the element type instead."
    )


@pytest.mark.parametrize("annotation", [tuple[()], typing.Tuple])
def test_empty_tuple_annotation_raises(annotation):
    with pytest.raises(ValueError) as exc_info:
        click.Option(["--x"], type=annotation)

    assert str(exc_info.value) == "Tuple types must list their element types."


@pytest.mark.parametrize(
    "annotation",
    [tuple[tuple[int, int], str], tuple[int, typing.Tuple[str, str]]],
)
def test_nested_tuple_annotation_raises(annotation):
    with pytest.raises(ValueError) as exc_info:
        click.Option(["--x"], type=annotation)

    assert str(exc_info.value) == "Nested tuple types are not supported."


def test_plain_tuple_class_unchanged():
    # The bare ``tuple`` class is not an annotation and keeps the
    # callable fallback.
    opt = click.Option(["--x"], type=tuple)
    assert not isinstance(opt.type, click.Tuple)
    assert opt.type.name == "tuple"
    assert opt.nargs == 1


def test_tuple_annotation_uninstantiated_param_type_element_asserts():
    with pytest.raises(AssertionError, match="uninstantiated parameter type"):
        click.Option(["--x"], type=tuple[click.types.IntParamType, int])

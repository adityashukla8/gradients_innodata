# Add a registry that maps Python classes to parameter types

## Background

Click infers a parameter type from `type=` or from a `default`. This only works for `str`, `int`, `float` and `bool`. Any other class, such as `Decimal`, `pathlib.Path` or an `Enum`, either becomes a generic callable conversion (`type=Decimal`) or falls back to `STRING` (`default=Decimal("1")`). Users want to say once that "this Python class uses this `ParamType`" and have every parameter that uses the class pick it up. They also want `tuple[A, B]` annotations to work as `type=`.

## Requirements

1. Add three public functions in `click.types`, exported from `click`: `register_type`, `unregister_type` and `get_registered_type`.
2. `register_type(py_type, param_type, *, pass_type=False)` maps the class `py_type` to `param_type` and returns `None`. `param_type` is either:
   - a `ParamType` instance, which is returned as-is (shared by every parameter that uses it), or
   - a callable factory, such as a `ParamType` subclass or a function, that is called every time the type is resolved. It is called with no arguments, or, when `pass_type=True`, with the concrete class being resolved as its only argument. That class may be a subclass of `py_type`. `pass_type` is keyword-only.
3. Registering a class that is already registered replaces the earlier entry completely, including its `pass_type` setting.
4. `register_type` validation (nothing is registered if it fails):
   - `py_type` that is not a class, including generic aliases such as `tuple[int, str]` and `list[Decimal]`, raises `TypeError`. The message must contain `expects a class`.
   - `py_type` that is exactly `str`, `int`, `float` or `bool` raises `ValueError("Cannot override built-in type mapping for '<name>'.")`, e.g. `'int'`. Subclasses of these classes (such as `class Port(int)`) may be registered.
   - `py_type` of `object` raises `ValueError("Cannot register a type mapping for 'object'.")`.
   - `param_type` that is neither a `ParamType` instance nor callable raises `TypeError`. The message must contain `ParamType instance or a callable`.
   - `pass_type=True` with a `ParamType` instance raises `TypeError("'pass_type' requires a callable factory, not a ParamType instance.")`.
5. `unregister_type(py_type)` removes the registration for exactly that class and returns `None`. It raises `KeyError` if that exact class is not registered, even when a base class is registered. Registrations for base classes and subclasses are not affected.
6. When a parameter's type is resolved (`type=` given, or inferred from `default` or `flag_value`), a class with a registration resolves to the registered type:
   - The lookup walks the class's MRO, and the nearest registered class wins. A registration for a base class covers its subclasses. A registration for a subclass does not affect the base class.
   - The built-in mappings for exactly `str`, `int`, `float` and `bool` still take priority and are not part of the registry. A class whose MRO contains one of these, such as `enum.IntEnum` subclasses, still uses a registration found further up its MRO (e.g. `enum.Enum`).
   - This applies to `type=SomeClass`, to `default=instance`, to `nargs` defaults (based on the first item), to tuple defaults such as `default=[(Decimal("1"), 2)]` with `multiple=True` (each element is resolved separately into a `click.Tuple`), and to the element types of `click.Tuple([...])`.
   - An explicit `ParamType` instance passed as `type` always wins over the registry.
   - If nothing is registered, the existing behaviour stays: an explicit class becomes the callable-wrapping type named after the class, and an inferred default becomes `STRING`. Passing an uninstantiated `ParamType` subclass directly as `type` still raises the existing `AssertionError`. A `ParamType` subclass registered as a factory is valid and must not trigger that error.
   - If a factory returns something that is not a `ParamType` instance, raise `TypeError` when the type is resolved. The message must contain `not a ParamType instance`.
7. Types are resolved once, when the parameter is created. Registering, replacing or unregistering a class later does not change parameters that already exist.
8. A resolved registered type behaves like any other `ParamType` everywhere Click uses one: command-line values, environment variables, `default_map`, defaults, prompts (including re-prompting on conversion errors), help metavars and `[default: ...]`, shell completion, and `to_info_dict`. Conversion failures are reported as normal usage errors with exit code 2.
9. `get_registered_type(py_type)` returns the `ParamType` the registry gives for `py_type`, using the same MRO lookup and factory call as parameter resolution. A factory is called on every call, so it may return a new instance each time. It returns `None` when nothing in the MRO is registered, including for `str`, `int`, `float`, `bool` and `object`. A non-class, including generic aliases, raises `TypeError`. The message must contain `expects a class`.
10. Tuple annotations: `type=tuple[A, B, ...]` or `type=typing.Tuple[A, B]` resolves to `click.Tuple([A, B])`. Each element is converted the usual way, including registered classes and the built-in mappings. The parameter's `nargs` becomes the number of elements. An annotation takes priority over `default`. The bare `tuple` class is not an annotation and keeps the existing callable behaviour. Errors (`ValueError`, exact messages):
    - Variadic (`tuple[int, ...]`): `"Variadic tuple types are not supported. Use 'nargs=-1' or 'multiple=True' with the element type instead."`
    - No elements (`tuple[()]`, bare `typing.Tuple`): `"Tuple types must list their element types."`
    - An element that is itself a tuple annotation: `"Nested tuple types are not supported."`
    - An uninstantiated `ParamType` subclass used as an element still raises the existing `AssertionError`.

## Interface

```python
# click.types, re-exported from click
def register_type(
    py_type: type[t.Any],
    param_type: ParamType[t.Any] | t.Callable[..., ParamType[t.Any]],
    *,
    pass_type: bool = False,
) -> None: ...

def unregister_type(py_type: type[t.Any]) -> None: ...

def get_registered_type(py_type: type[t.Any]) -> ParamType[t.Any] | None: ...
```

## Examples (illustrative)

```python
click.register_type(Decimal, DecimalType())   # DecimalType.name == "decimal"

@click.command()
@click.option("--x", type=Decimal)
@click.option("--y", default=Decimal("1.5"), show_default=True)
def cli(x, y): click.echo(f"{x!r} {y!r}")
# cli --x 2  ->  "Decimal('2') Decimal('1.5')"
# --help shows "--x DECIMAL" and "--y DECIMAL  [default: 1.5]"
```

```python
click.register_type(enum.Enum, click.Choice, pass_type=True)
click.Option(["--c"], type=Color).type.choices   # (Color.RED, Color.BLUE)
click.get_registered_type(Color) is click.get_registered_type(Color)  # False
```

```python
opt = click.Option(["--pair"], type=tuple[Decimal, int], multiple=True)
# opt.nargs == 2; "--pair 1.5 2 --pair 3 4" -> ((Decimal('1.5'), 2), (Decimal('3'), 4))
# help: "--pair <DECIMAL INTEGER>..."
click.Option(["--x"], type=tuple[int, ...])   # ValueError (variadic)
```

## Constraints

- Keep existing behaviour and the public API backward compatible, except where stated above.
- Do not add dependencies.
- Do not modify existing tests.

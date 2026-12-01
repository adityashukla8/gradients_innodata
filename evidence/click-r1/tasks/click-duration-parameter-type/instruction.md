# Add a `Duration` parameter type

## Background

CLI tools often take time spans as options: timeouts, retry intervals, cache lifetimes. Click has no built-in type for these, so every application writes its own parser for strings like `90s` or `1h30m`. A built-in `click.Duration` type would turn those strings into `datetime.timedelta` values, with optional bounds checking and the same error reporting as the other Click types.

## Requirements

1. Add a new parameter type class `Duration` to `click.types`, subclassing `click.ParamType`, and export it from the top-level package so that `click.Duration is click.types.Duration`.
2. The constructor is `Duration(min=None, max=None, default_unit="s")`:
   - `min` / `max` are `datetime.timedelta` or `None`. They are inclusive bounds, and `None` means unbounded. Store them unchanged as the `min` and `max` attributes.
   - `default_unit` must be one of `"w"`, `"d"`, `"h"`, `"m"`, `"s"`, `"ms"`, matched case-insensitively. Store it **lowercased** in the `default_unit` attribute. Any other value (e.g. `""`, `"x"`, `"sec"`, `"minutes"`, `"y"`) must raise `ValueError` at construction.
3. The class attribute `name` must be `"duration"`.
4. String syntax accepted by `convert`:
   - Leading and trailing whitespace is ignored.
   - A duration is one or more components with no separators between them. Each component is a non-negative decimal number followed by a unit. The number is one or more ASCII digits, optionally followed by `.` and one or more digits. So `1.5` is valid, but `.5`, `1.`, `1,5`, signs (`+`/`-`), `inf` and `nan` are not.
   - Units are `w` (weeks), `d` (days), `h` (hours), `m` (minutes), `s` (seconds) and `ms` (milliseconds), matched case-insensitively (`2D`, `1H30M` and `250MS` are valid).
   - Components must appear in strictly decreasing unit order (w > d > h > m > s > ms), so each unit can appear at most once. `1m1h`, `1s1m`, `1ms1s`, `1h1h` and `1hh` are invalid.
   - A bare number with no unit (e.g. `45`, `2.5`) is interpreted in `default_unit`. A number without a unit is not allowed after other components (`1h30` is invalid).
   - Inner whitespace (`1h 30m`), unknown units (`1x`), a unit without a number (`h`, `ms`), the empty string and whitespace-only strings are invalid.
   - The result is the `timedelta` sum of the components (e.g. `1.5h` → `timedelta(hours=1, minutes=30)`).
5. Non-string input:
   - A `datetime.timedelta` value must be returned as the same object (identity preserved), but it is still checked against `min`/`max`.
   - Any other non-string value is converted with `str()` and then parsed as above. For example, an integer default `5` with `default_unit="m"` gives 5 minutes, and `-5` is invalid.
6. Invalid input must call `self.fail(...)`, which raises `click.BadParameter`, with the message `"{value!r} is not a valid duration."`, where `value` is the original value passed in. For example, `'1x' is not a valid duration.` for a string and `-5 is not a valid duration.` for the integer `-5`. This also applies when the value is syntactically valid but too large to represent as a `timedelta` (e.g. twenty `9`s followed by `w`). No other exception type may escape.
7. Bounds: if the converted `timedelta` is less than `min` or greater than `max`, fail with `"{td} is not in the range {range}."`, where `td` and the bounds are formatted with `str(timedelta)` and `range` is:
   - `{min}<=x<={max}` when both bounds are set,
   - `x>={min}` when only `min` is set,
   - `x<={max}` when only `max` is set.

   Example: `2 days, 0:00:00 is not in the range x<=1 day, 0:00:00.` Values equal to a bound are accepted.
8. On the command line, errors use Click's standard format, e.g. `Invalid value for '--timeout': '1x' is not a valid duration.` with exit code 2. String defaults, numeric defaults, `timedelta` defaults and environment variable values all go through `convert`.
9. `get_metavar(param, ctx)` must return `"DURATION"`, so help output shows e.g. `--timeout DURATION`.
10. `to_info_dict()` must return exactly `{"param_type": "Duration", "name": "duration", "min": <min>, "max": <max>, "default_unit": <lowercased unit>}`. This dict must also appear as the `"type"` entry of the parameter's own info dict.

## Interface

```python
# click/types.py  (also exported as click.Duration)
class Duration(ParamType[datetime.timedelta]):
    name: str  # "duration"
    min: timedelta | None
    max: timedelta | None
    default_unit: str

    def __init__(
        self,
        min: timedelta | None = None,
        max: timedelta | None = None,
        default_unit: str = "s",
    ) -> None: ...
    def to_info_dict(self) -> dict[str, Any]: ...
    def get_metavar(self, param: Parameter, ctx: Context) -> str: ...
    def convert(
        self, value: Any, param: Parameter | None, ctx: Context | None
    ) -> timedelta: ...
```

## Examples

These examples are illustrative.

```python
from datetime import timedelta
import click

click.Duration().convert("1w2d3h4m5s6ms", None, None)
# timedelta(weeks=1, days=2, hours=3, minutes=4, seconds=5, milliseconds=6)

click.Duration(default_unit="M").convert("45", None, None)   # timedelta(minutes=45)
click.Duration(default_unit="m").convert("45s", None, None)  # timedelta(seconds=45)

click.Duration().convert("1m1h", None, None)
# raises click.BadParameter: "'1m1h' is not a valid duration."

click.Duration(min=timedelta(seconds=1), max=timedelta(hours=1)).convert("500ms", None, None)
# raises click.BadParameter: "0:00:00.500000 is not in the range 0:00:01<=x<=1:00:00."
```

```python
@click.command()
@click.option("--timeout", type=click.Duration(max=timedelta(minutes=5)))
def cli(timeout):
    click.echo(repr(timeout))

# cli --timeout 90s  -> prints "datetime.timedelta(seconds=90)"
# cli --timeout 10m  -> exit 2, "Invalid value for '--timeout': 0:10:00 is not in the range x<=0:05:00."
```

## Constraints

- Existing behaviour and the public API must stay backward compatible.
- Do not add third-party dependencies; use only the standard library.
- Do not modify existing tests.
- A changelog entry in `CHANGES.md` is welcome but optional.

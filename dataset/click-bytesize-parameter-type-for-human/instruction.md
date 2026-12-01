# Add a `ByteSize` parameter type for human-readable data sizes

## Background

CLI tools often take data sizes such as cache limits, buffer sizes or upload caps. Today Click users have to accept a plain `int` or write their own parsing for strings like `10MB` or `2GiB`. This task adds a built-in parameter type, `click.ByteSize`, that turns human-readable sizes into a number of bytes. It supports optional bounds, clamping, range display in help text and shell completion of units.

## Requirements

1. A new class `ByteSize` must be a subclass of `click.ParamType`, importable as `click.ByteSize` and from `click.types`. Its `name` is `"bytesize"`. Its constructor must accept the keyword parameters `min=None`, `max=None`, `binary_default=False` and `clamp=False` (see the Interface section). It must expose `min`, `max`, `binary_default` and `clamp` as instance attributes. After construction, `min` and `max` are always an `int` or `None`.
2. **Accepted string syntax.** A value is optional whitespace, then a non-negative decimal number, then optional whitespace, then an optional unit, then optional whitespace. The number may be digits (`10`), digits with a fraction (`1.5`), or a leading-dot fraction (`.5`). The following must all be rejected: signs (`+`, `-`), exponents (`1e3`), a trailing dot (`1.`), several dots, thousands separators, `inf`/`nan`, a unit with no number, whitespace inside the unit (`10 M B`), and any extra trailing tokens (`10K 5`). Empty and all-whitespace strings must also be rejected.
3. **Units** are case-insensitive:
   - No unit, or `B`, means 1 byte.
   - `K`/`KB`, `M`/`MB`, `G`/`GB` and `T`/`TB` mean 1000¹ through 1000⁴. When `binary_default=True`, they mean 1024¹ through 1024⁴ instead.
   - `KiB`, `MiB`, `GiB` and `TiB` always mean 1024¹ through 1024⁴.
   - Any other unit is invalid, for example `XB`, `KBB`, `Ki` or `KiBB`.
4. **Fractions.** The result is the exact product of the number and the unit, so binary floating-point rounding must not affect it. If the product is a whole number, it must be returned as an `int`. For example, `1.5KB` is 1500 and `.5KiB` is 512. If the product is not whole, for example `1.5B`, `1.5` or `1.0001KiB`, conversion fails with `"{value!r} is not a whole number of bytes."`.
5. **Non-string values.** A non-negative `int` is accepted as a number of bytes and returned unchanged. A `bool`, a negative `int`, and any other type (`float`, `bytes`, `list`, and so on) must fail with `"{value!r} is not a valid size."`. The same message is used for every invalid string. For example, the string `-1K` gives `'-1K' is not a valid size.` and the int `-5` gives `-5 is not a valid size.`.
6. All conversion failures must raise `click.BadParameter`, as with other Click types. This gives the usual `Invalid value for '--size': ...` output and exit code 2. It also means prompts re-ask after an error.
7. **Bounds.** `min` and `max` are inclusive limits on the number of bytes. If a value is outside them and `clamp` is false, conversion fails with `"{n} bytes is not in the range {range}."`. Here `{n}` is the converted byte count. `{range}` is `{min}<=x<={max}`, `x>={min}` or `x<={max}`, depending on which bounds are set. Values passed as an `int` are checked against the bounds in the same way.
8. **Clamp.** When `clamp=True`, a size below `min` returns `min` and a size above `max` returns `max`. Invalid sizes and sizes that are not a whole number of bytes still fail with the messages from rules 4 and 5. If no bounds are set, `clamp` has no effect.
9. **Bound arguments.** `min` and `max` may each be `None`, an `int`, or a size string. A size string is parsed with the type's own units, so `binary_default` applies to it.
   - A bound of any other type, including `bool`, must raise `TypeError` with the message `ByteSize '<name>' must be an int, a str or None, not <typename>.` (for example `not float`).
   - An invalid size, including a negative int, must raise `ValueError` with the message `ByteSize '<name>' is not a valid size: <repr>.` (for example `: -1.` or `: 'lots'.`).
   - A size that is not a whole number of bytes must raise `ValueError` with the message `ByteSize '<name>' is not a whole number of bytes: <repr>.`.
   - If `min` is greater than `max`, the constructor must raise `ValueError` with the message `ByteSize 'min' (<min>) must not be greater than 'max' (<max>).`, using the converted byte values.
10. **Metavar.** The metavar must be `SIZE` for both options and arguments.
11. **`to_info_dict()`** must return the base keys plus `min`, `max`, `binary_default` and `clamp`, with `min` and `max` given as converted ints. For example, `ByteSize()` returns `{"param_type": "ByteSize", "name": "bytesize", "min": None, "max": None, "binary_default": False, "clamp": False}`.
12. **Option help.** If an option uses `ByteSize` with at least one bound, its help extra must show the range in the same format and position as `IntRange`, using the `{range}` text from rule 7. For example, `[default: 4KiB; 1024<=x<=1048576]` or `[x<=1000; required]`. With no bounds, no range is shown. Clamping does not change the displayed range.
13. **Shell completion.** Completion only applies when the incomplete text is a number, using the number syntax from rule 2, followed by zero or more letters, with no whitespace. Otherwise it returns no items. For a valid prefix:
    - Candidate units are tried in this order: `B, K, KB, KiB, M, MB, MiB, G, GB, GiB, T, TB, TiB`.
    - A unit is offered only if it starts with the typed letters, compared case-insensitively.
    - The completed value keeps the typed text exactly as typed and appends the rest of the unit in its canonical spelling. For example, `10k` gives `10k`, `10kB` and `10kiB`, and `10KI` gives `10KIB`.
    - A candidate is offered only if converting it would succeed, so fractional-byte results and out-of-range values without clamp are skipped.
    - Each item's `help` is the converted byte count. The text is `"1 byte"` when the count is 1 and `"{n} bytes"` otherwise, and with clamp it shows the clamped size.
    - A `shell_complete` callback set on the parameter still overrides the type's completion.
14. The type must work with defaults (int or string), `default_map`, environment variables, `multiple=True` (environment variable values are split on whitespace), `nargs` and prompts. A missing value (`None`) stays `None`.

## Interface

```python
class ByteSize(ParamType[int]):
    name = "bytesize"
    min: int | None
    max: int | None
    binary_default: bool
    clamp: bool

    def __init__(
        self,
        min: int | str | None = None,
        max: int | str | None = None,
        binary_default: bool = False,
        clamp: bool = False,
    ) -> None: ...
    def convert(self, value, param, ctx) -> int: ...
    def get_metavar(self, param, ctx) -> str: ...
    def to_info_dict(self) -> dict: ...
    def shell_complete(self, ctx, param, incomplete) -> list[CompletionItem]: ...
```

`ByteSize` must also be exported as `click.ByteSize`.

## Examples (illustrative)

```python
click.ByteSize().convert("10 MB", None, None)                    # 10000000
click.ByteSize(binary_default=True).convert("1.5K", None, None)  # 1536
click.ByteSize(min="1KiB", max=2048).convert("1K", None, None)
# BadParameter: "1000 bytes is not in the range 1024<=x<=2048."
click.ByteSize(max="1MB", clamp=True).convert("1GiB", None, None)  # 1000000
```

Completing `--size 1` for `ByteSize(min="1KiB", max="1MB")` offers `1KiB`, `1M` and `1MB`.

## Constraints

- Keep existing behaviour and the public API backward compatible. In particular, `IntRange` and `FloatRange` help output must not change.
- Do not add new dependencies. The standard library is fine.
- Do not modify existing tests.
- Add a changelog entry under a new unreleased section in `CHANGES.md`.

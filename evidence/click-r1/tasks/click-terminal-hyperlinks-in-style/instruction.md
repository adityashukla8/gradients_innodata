# Support terminal hyperlinks in `click.style` and `click.secho`

## Background

Many modern terminals support clickable hyperlinks through the OSC 8 escape sequence (`ESC ] 8 ; params ; URI ST`). Click users who want to print a clickable URL, such as a link to documentation, have to build these escape sequences by hand. Click also does not recognize them, so `unstyle`, `echo` (when it strips styles), and text-width calculations used for help layout and wrapping all handle them wrongly. Click should accept a `link` style option and treat hyperlink escapes as invisible styling, the same way it treats color codes.

## Requirements

1. `click.style` must accept a new keyword parameter `link`, placed after `reset`, with default `None`.
2. If `link` is a non-empty string, the result must be:
   - the opener `"\x1b]8;;" + link + "\x1b\\"`, then
   - any color/style codes, in the same order they are emitted today, then
   - the text, then
   - the reset code `"\x1b[0m"` (subject to rules 4–5), then
   - the closer `"\x1b]8;;\x1b\\"`.

   In other words, the color and style codes and the reset code all go inside the link wrapper.
3. A non-string `text` must be converted to a string, as it is today, before it is wrapped.
4. The closer must always be emitted when a link is given, even when `reset=False`. With `reset=False`, no reset code is emitted.
5. If a link is given but no color or style options are (all of `fg`, `bg`, `bold`, `dim`, `underline`, `overline`, `italic`, `blink`, `reverse`, `strikethrough` are `None`), no reset code is emitted, whatever `reset` is set to. The output is just opener + text + closer.
6. If `link` is `None` or the empty string `""`, the output must be byte-for-byte identical to the current behaviour of `style`, with no hyperlink sequences.
7. The URL must be inserted exactly as given. Spaces, query strings, `&`, `#`, and non-ASCII characters must not be escaped or encoded.
8. If `link` contains any control character (code point below 32, or 127/DEL), `style` must raise `ValueError` with exactly the message `Invalid hyperlink URL.` This includes ESC, BEL, newline, tab, NUL, and `\x1f`.
9. `click.secho` must accept `link` as one of its style keyword arguments and pass it on to `style`. The same validation applies, so an invalid URL raises the same `ValueError`. When writing to a stream with `color=True`, the hyperlink is kept. With `color=False`, only the text and a newline are written.
10. `click.unstyle` must remove OSC 8 hyperlink openers and closers and keep the visible text. It must handle:
    - sequences terminated by ST (`ESC \`) and sequences terminated by BEL (`\x07`);
    - sequences with a non-empty params field (for example `\x1b]8;id=abc;https://x.y\x1b\\`);
    - strings that contain several links mixed with plain text and other ANSI codes.
11. `click.echo` must remove hyperlink escapes everywhere it removes ANSI styles today: when `color=False`, or when it writes to a non-terminal stream with no color override. When color is forced on (`color=True`), the escapes must be kept. This applies to output captured by `CliRunner`, where `invoke(..., color=True)` keeps the link and the default strips it.
12. Text-width calculations used by Click's formatting must treat hyperlink escapes as zero-width. This covers `HelpFormatter.write_dl` and `click.wrap_text`, so a linked string has the same visible width as its plain text. For example, after unstyling, a help definition list whose term is a styled, linked `--docs` must lay out exactly like the same list with the plain term `--docs`.

## Interface

```python
def style(
    text: Any,
    fg: int | tuple[int, int, int] | str | None = None,
    bg: int | tuple[int, int, int] | str | None = None,
    bold: bool | None = None,
    dim: bool | None = None,
    underline: bool | None = None,
    overline: bool | None = None,
    italic: bool | None = None,
    blink: bool | None = None,
    reverse: bool | None = None,
    strikethrough: bool | None = None,
    reset: bool = True,
    link: str | None = None,
) -> str: ...
```

`secho(message=None, file=None, nl=True, err=False, color=None, **styles)` keeps its signature. `link` is now an accepted key in `**styles`.

## Examples (illustrative)

```python
>>> click.style("docs", link="https://x.y")
'\x1b]8;;https://x.y\x1b\\docs\x1b]8;;\x1b\\'

>>> click.style("docs", fg="red", bold=True, link="https://x.y")
'\x1b]8;;https://x.y\x1b\\\x1b[31m\x1b[1mdocs\x1b[0m\x1b]8;;\x1b\\'

>>> click.style("docs", fg="green", link="https://x.y", reset=False)
'\x1b]8;;https://x.y\x1b\\\x1b[32mdocs\x1b]8;;\x1b\\'

>>> click.unstyle("\x1b]8;;https://x.y\x07docs\x1b]8;;\x07")
'docs'

>>> click.style("docs", link="https://x.y/\n")
ValueError: Invalid hyperlink URL.
```

## Constraints

- Existing behaviour and public API must stay backward compatible. Calls without `link` (or with `link=""`) must produce exactly the same output as before, and existing ANSI stripping must keep working.
- Do not add new dependencies.
- Do not modify existing tests.
- Adding a changelog entry and docstring notes (`versionchanged:: 8.6.0`) is encouraged but not required.

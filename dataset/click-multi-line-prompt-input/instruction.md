# Add multi-line input support to `click.prompt` and prompted options

## Background

Some CLI values, such as commit-style descriptions, notes, or lists of items, are easier to type as several lines. Right now `click.prompt` and prompted options read only one line. Prompting an option with `multiple=True` also fails with "Value must be an iterable." This task adds a `multiline` mode. In this mode the user types lines until they enter an empty line (or reach EOF). For options that take several values, each line becomes one value.

## Requirements

### `click.prompt(..., multiline=True)`

1. `click.prompt` must accept a new keyword parameter `multiline: bool = False`. When it is `False`, behaviour must not change.
2. When `multiline=True`, the prompt text is shown once. The literal text ` (end with an empty line)` goes after the text, the Choice list and the default preview, and before `prompt_suffix`. Examples: `Desc (end with an empty line): `, `Desc [x] (end with an empty line): `, `Desc (a, b) (end with an empty line): `, `Desc (end with an empty line)> ` (with `prompt_suffix="> "`).
3. After the first line, the remaining lines must be read through the same visible input function (`click.termui.visible_prompt_func`) with an empty prompt string (`""`). Reading stops at the first empty line, which is not included in the result. A line that contains only whitespace does not stop reading and is kept as a line. Input after the terminating empty line must not be consumed, so a later prompt receives it.
4. The lines read are joined with `"\n"`. The joined text then goes through the existing handling, as a single line does today:
   - an empty first line means the default is used, or the whole prompt is shown again if there is no default;
   - `type`/`value_proc` conversion runs on the joined text. A conversion error (for example `Error: '1\n2' is not a valid integer.`) shows the whole prompt again;
   - the default goes through conversion as before, and a string default is returned unchanged (including any line breaks).
5. EOF after at least one line ends input normally (for example, input `"line1"` with no newline returns `"line1"`). EOF before any line must raise `click.Abort`, even when there is a default. A `KeyboardInterrupt` on any line must raise `click.Abort`, and no further lines may be read.
6. Confirmation (`confirmation_prompt=True` or a custom string) must read the repeated value in multi-line mode too. The confirmation prompt also gets the ` (end with an empty line)` text, for example `Repeat for confirmation (end with an empty line): ` or `Again (end with an empty line): `. The two joined texts are compared. If they differ, show the existing `Error: The two entered values do not match.` and restart the prompt. As with single-line prompts, the user must repeat the default when they accept it.
7. `multiline=True` together with `hide_input=True` must raise `TypeError("'multiline' cannot be used with 'hide_input'.")` right away, before any input is read.
8. Default preview in multi-line prompts only:
   - a `list`/`tuple` default is shown joined with `", "` (for example `[a, b]` or `[x]`);
   - a string default that contains line breaks (`\n` or `\r`) is shown as its first line followed by `...` (`"l1\nl2"` and `"l1\r\nl2"` → `[l1...]`, `"\nl2"` → `[...]`);
   - other defaults are shown as they are today;
   - a string `show_default` still shows as `[(text)]`, and `show_default=False` hides the preview.

   Single-line prompts keep today's preview (for example `[['a', 'b']]`).

### `click.Option(..., multiline=...)`

9. `Option` must accept `multiline: bool = False` and expose it as the attribute `Option.multiline`. It must also work through `@click.option` and `@click.password_option`.
10. A prompted option with `multiline=True` must prompt using the multi-line behaviour above (text, default handling, conversion, confirmation, EOF/abort). A value given on the command line must not cause a prompt. `prompt_required=False` must keep working: with no flag, the value is `None` from DEFAULT; with `--desc v`, it comes from COMMANDLINE; with a bare `--desc`, the user gets a multi-line prompt and the source is PROMPT.
11. When the option is built, these must raise `TypeError`:
    - `multiline` with `hide_input=True` (this includes `password_option`): message `'multiline' cannot be used with 'hide_input'.`;
    - `multiline` on any flag (`is_flag=True`, an implied flag from `flag_value`, or a secondary `--on/--off` flag): message `'multiline' is not valid with 'is_flag'.`
12. Options that take several values (`multiple=True` and/or `nargs > 1`) with `multiline=True`:
    - prompted input gives one value per non-empty line, for example `a`, `b c` → `('a', 'b c')`. The option's type is applied to each value, and any conversion or count error (for example `Error: Takes 2 values but 3 were given.`) restarts the prompt;
    - with both `multiple=True` and `nargs > 1`, each line is split on whitespace into one group (`"c   d"` → `('c', 'd')`);
    - a sequence default is shown in the prompt as `[a, b]` / `[7, 8]` and is used when the first line is empty;
    - confirmation compares the joined text.
13. Environment variables (explicit `envvar` or `auto_envvar_prefix`) for multi-value `multiline` options are split on line breaks (`\n`, `\r\n`, and so on) instead of whitespace:
    - empty lines are dropped;
    - lines that contain only whitespace are kept as values;
    - with `multiple` and `nargs > 1`, each line is split on whitespace into one group;
    - a single line such as `"1 2"` for `nargs=2` counts as one value, which is an error;
    - a value made only of blank lines counts as not set, so the option falls back to prompting or to its default.

    For single-value `multiline` options, the environment variable value is used as it is.
14. String values from `default_map` (including nested command maps) for multi-value `multiline` options are split the same way as environment variables in rule 13, for example `{"pt": "1 2\n3 4"}` with `nargs=2` → `('1 2', '3 4')`. When such a value acts as a prompt default, a string is previewed by its first line (`[a b...]`). Accepting it gives the split values with source PROMPT. For single-value `multiline` options, `default_map` strings are used as they are.
15. In `--help`, an option with `multiline=True` whose string default contains line breaks must show `[default: <first line>...]`. The help output and the prompt must show the same preview.
16. Options without `multiline` must keep their current behaviour. That includes whitespace-splitting of envvar/`default_map` values, `[default: p1 p2]` help rendering, and the "Value must be an iterable." failure when prompting a `multiple` option.

## Interface

```python
def prompt(text, default=None, hide_input=False, confirmation_prompt=False,
           type=None, value_proc=None, prompt_suffix=": ", show_default=True,
           err=False, show_choices=True, multiline: bool = False): ...

class Option(Parameter):
    multiline: bool
    def __init__(self, param_decls=None, show_default=None, prompt=False,
                 confirmation_prompt=False, prompt_required=True,
                 hide_input=False, multiline: bool = False, is_flag=None, ...): ...
```

## Examples (illustrative)

```python
click.prompt("Desc", multiline=True)
# input "line1\nline2\n\n" -> output "Desc (end with an empty line): ", returns "line1\nline2"

click.prompt("Desc", multiline=True, default="l1\nl2")
# shows "Desc [l1...] (end with an empty line): "; empty input returns "l1\nl2"

@click.option("--tag", prompt=True, multiline=True, multiple=True)
# input "a\nb c\n\n" -> tag == ("a", "b c")
# env TAGS="a b\r\n\nc\n" (with envvar="TAGS") -> tag == ("a b", "c")

@click.option("--pair", prompt=True, multiline=True, multiple=True, nargs=2)
# input "a b\nc d\n\n" -> pair == (("a", "b"), ("c", "d"))
```

## Constraints

- Keep existing behaviour and the public API backward compatible. All new parameters default to `False`.
- Do not add dependencies.
- Do not modify existing tests.

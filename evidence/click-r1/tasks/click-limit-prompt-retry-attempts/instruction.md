# Limit the number of retry attempts for `click.prompt` and prompting options

## Background

When `click.prompt` gets a value it can't convert, or a confirmation that doesn't match, it shows an error and asks again with no limit. In scripts, CI jobs or other non-interactive settings this can loop forever or flood the output. Users want to cap how many times an answer may fail before Click gives up. The cap should be available both on `click.prompt` and on options that prompt (`click.Option(prompt=...)`).

## Requirements

1. `click.prompt` must accept a new keyword parameter `max_attempts`, of type `int | None`, with a default of `None`. It must be added after all existing parameters, in every overload as well as the implementation.
2. When `max_attempts` is `None`, behaviour must not change: the prompt keeps asking until it gets a valid value.
3. A **failed attempt** is either of these:
   - the entered value can't be converted or validated. This means the type conversion, or a user-supplied `value_proc`, raises a `UsageError` such as `BadParameter`.
   - with `confirmation_prompt` enabled, the confirmation input doesn't match the first input.

   Conversion errors and confirmation mismatches draw from the same budget.
4. For every failed attempt, the existing error message must still be printed exactly as it is today, to the same stream (stdout, or stderr when `err=True`). The two messages are `Error: <message>` and `Error: The two entered values do not match.`. The existing masking of hidden input in error messages (for example `'***'`) must be kept.
5. When the number of failed attempts reaches `max_attempts`, the error for that attempt must be printed, and then `click.Abort` must be raised right away. No further input may be read after that point.
6. If a valid value is entered on the last allowed attempt (that is, after `max_attempts - 1` failures), it must be returned as usual.
7. Some input is re-prompted without an error: empty input when there is no default, or an empty first entry in the confirmation step. This must **not** count as a failed attempt. Empty input when a default exists still selects the default, as it does today.
8. If `max_attempts` is not `None` and is less than `1`, `click.prompt` must raise `ValueError("max_attempts must be at least 1.")`. This check must happen before any input is read.
9. `click.Option` must accept a new keyword parameter `prompt_max_attempts`, of type `int | None`, with a default of `None`. Its value must be stored on the instance as the public attribute `prompt_max_attempts`.
10. If `prompt_max_attempts` is not `None` and is less than `1`, `click.Option(...)` must raise `ValueError("max_attempts must be at least 1.")` when it is constructed.
11. When an option prompts for its value, `prompt_max_attempts` must be passed to `click.prompt` as `max_attempts`. Once the attempts run out, the command must abort the usual way for `Abort`: `Aborted!` is printed as the last line of output and the exit code is `1`. If the option's value is supplied on the command line, no prompt happens and the limit has no effect.
12. Boolean flag options prompt through `confirm`. `prompt_max_attempts` is not required to have any effect on them.

## Interface

```python
def prompt(
    text: str,
    default: t.Any | None = None,
    hide_input: bool = False,
    confirmation_prompt: bool | str = False,
    type: ParamType | t.Any | None = None,
    value_proc: t.Callable[[str], t.Any] | None = None,
    prompt_suffix: str = ": ",
    show_default: bool | str = True,
    err: bool = False,
    show_choices: bool = True,
    max_attempts: int | None = None,
) -> t.Any: ...
```

(The existing typed overloads of `prompt` each gain the same trailing `max_attempts: int | None = None` parameter.)

```python
class Option(Parameter):
    prompt_max_attempts: int | None

    def __init__(
        self,
        param_decls: cabc.Sequence[str] | None = None,
        ...,  # existing parameters unchanged
        deprecated: bool | str = False,
        prompt_max_attempts: int | None = None,
        **attrs: t.Any,
    ) -> None: ...
```

## Examples

These examples are illustrative.

```python
@click.command()
def cli():
    value = click.prompt("Value", type=int, max_attempts=2)
    click.echo(f"got={value!r}")
```

Invoking with input `x\ny\n5\n` prints `Error: 'x' is not a valid integer.` and then `Error: 'y' is not a valid integer.`, followed by `Aborted!`. The exit code is `1`, and `5` is never read. With input `x\n42\n` the output ends with `got=42` and the exit code is `0`.

```python
click.prompt("Value", max_attempts=0)
# ValueError: max_attempts must be at least 1.
```

```python
@click.command()
@click.option("--n", prompt=True, type=int, prompt_max_attempts=2)
def cli(n):
    click.echo(f"got={n!r}")
```

- Input `x\ny\n5\n`: two errors are shown, the output ends with `Aborted!\n`, and the exit code is `1`.
- Input `x\n5\n`: prints `got=5`.
- Arguments `["--n", "3"]`: there is no prompt, and it prints `got=3`.

With `click.prompt("Value", type=int, max_attempts=1)`, the input `\n\n\n8\n` returns `8` and shows no error, because empty lines don't count as attempts.

## Constraints

- Keep existing behaviour and the public API backward compatible. Callers that don't pass the new parameters must see no change.
- Don't add new dependencies.
- Don't modify existing tests.

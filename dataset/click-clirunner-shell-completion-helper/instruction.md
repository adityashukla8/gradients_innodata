# Add `CliRunner.complete()` for testing shell completion

## Background

Testing shell completion for a Click app is awkward right now. You have to call `CliRunner.invoke` with the `_PROG_COMPLETE` instruction variable and hand-build the shell-specific `COMP_WORDS`/`COMP_CWORD` environment variables, then parse the shell-formatted output. Users want a helper on `click.testing.CliRunner` that takes a command line and returns the completions Click would produce. Optionally, it should also return the exact text a given shell's completion script would receive.

## Requirements

1. `click.testing.CliRunner` must have a new method `complete(cli, args=None, incomplete=None, prog_name=None, shell=None, env=None, **extra)`. All parameters before `**extra` can be passed positionally, in that order.
2. **List form** (`shell` is `None`): the method must return a `list` of `click.shell_completion.CompletionItem`, with the same values, types and help as `ShellComplete(cli, {}, prog_name, ...).get_completions(args_list, incomplete)` would return. No `COMP_*` environment variables are needed.
3. **`args`**: `None` means no arguments. Any sequence of strings (list, tuple, …) is used as the complete arguments typed after the program name. A string is split with `click.shell_completion.split_arg_string`. That function tolerates unclosed quotes, so for example `"--y 'a b"` gives `["--y", "a b"]` and does not raise.
4. **`incomplete`**: this is the value being completed. If it is given (even as `""`), it is used as-is and nothing is derived from `args`. If it is omitted:
   - If `args` is a sequence or `None`, the incomplete value is `""`.
   - If `args` is a string, the incomplete value is derived the way a shell would derive it. The last split word counts as the incomplete value, and is removed from the args, when that word is still being typed. A word is still being typed when appending a non-whitespace character to the string would extend that word rather than start a new one. Otherwise (empty string, or trailing whitespace that is not quoted or escaped), the incomplete value is `""` and all words are complete args. Examples:
     - `"sub --n"` gives args `["sub"]` and incomplete `"--n"`.
     - `"sub --name "` gives `["sub","--name"]` and `""`.
     - `'sub --name ""'` gives `["sub","--name"]` and `""`.
     - `"sub --name '' "` gives `["sub","--name",""]` and `""`.
     - `"--y a 'b "` gives `["--y","a"]` and `"b "`.
     - `"--y a b\\ "` gives `["--y","a"]` and `"b "`.
     - `'"b c '` gives `[]` and `"b c "`.
5. **`prog_name`**: defaults to `self.get_default_prog_name(cli)`, so subclass overrides of that method are respected. For a command with no name, this means `"root"`. The value must be used as the root context's `info_name`.
6. **Isolation**: completion must run inside `self.isolation(env=env)`. The runner's `env` applies, and the `env` argument overrides it. A value of `None` removes a variable. Environment variables used by options (`envvar`, `auto_envvar_prefix`) are applied, and the process environment is restored afterwards, including when an exception is raised. Output written during completion (for example by a `shell_complete` callback) must be captured and must not reach the real stdout.
7. **Resilient parsing**: command callbacks must never be invoked, required options must not cause errors, and prompts must never be shown.
8. **`extra`**: extra keyword arguments must be passed to the top-level context, as if given to `make_context` (for example `obj`, `default_map`, `auto_envvar_prefix`). They override the command's `context_settings` and reach nested subcommands the usual way. Normal value-source precedence still applies: command line, then environment, then default map. `extra` must not leak between calls. An unknown keyword must produce a `TypeError`. That error propagates in the list form and is captured in the shell form (see 11).
9. Passing `resilient_parsing` in `extra` (with any value, with or without a shell, even an unknown one) must raise `TypeError("'resilient_parsing' cannot be passed to complete(), completion always uses resilient parsing.")` before anything else happens.
10. **Shell form** (`shell` is set): `shell` must name a completion class registered with `click.shell_completion` (built-ins `"bash"`, `"zsh"`, `"fish"`, plus anything added with `add_completion_class`, looked up by the registered name, case-sensitive). An unknown name must raise `ValueError(f"Unknown shell {shell!r}.")`, for example `Unknown shell 'xyz'.`. This error is raised, not captured. On success, the method returns a `click.testing.Result` with these properties:
    - `output`/`stdout` is exactly what the `{shell}_complete` instruction writes for the same command line: each item formatted with that class's `format_completion`, joined with `"\n"`, plus a trailing newline. With no items, this is just `"\n"`. An example of bash output is `"plain,alice\nplain,bob\n"`.
    - `return_value` is the list of `CompletionItem`. With no items, this is `[]`.
    - `exit_code` is `0` and `exception` is `None`.
    - Anything callbacks wrote to stdout or stderr (even without flushing) is captured in `stdout`/`stderr`/`output`.
11. **Exceptions in the shell form** must be handled like `invoke`:
    - **Other exceptions**: if `catch_exceptions` is true, the exception is stored in `Result.exception`, `exc_info` is set, `exit_code` is `1`, and nothing is written for the completions. If `catch_exceptions` is false, the exception is re-raised.
    - **`SystemExit`**: this is always captured, whatever `catch_exceptions` is set to.
      - A code of `0` or `None` gives exit code `0` and `exception` set to `None`.
      - An int code `n` gives exit code `n` and `exception` set to the `SystemExit`.
      - A non-int code is written to stdout followed by `"\n"`, gives exit code `1`, and `exception` is set to the `SystemExit`.
    - In all of these failure cases, `return_value` must be `None`.
12. In the list form, every exception (including `SystemExit`) must propagate, whatever `catch_exceptions` is set to.

## Interface

```python
class CliRunner:
    def complete(
        self,
        cli: Command,
        args: str | cabc.Sequence[str] | None = None,
        incomplete: str | None = None,
        prog_name: str | None = None,
        shell: str | None = None,
        env: cabc.Mapping[str, str | None] | None = None,
        **extra: t.Any,
    ) -> list[CompletionItem[str]] | Result: ...
```

Typing overloads that return `list[CompletionItem[str]]` when `shell` is `None` and `Result` otherwise are encouraged.

## Examples (illustrative)

Given a group `cli` with commands `sub` (options `--name` with `Choice(["alice","bob"])` and `--count`) and `other`:

```python
runner = CliRunner()
[i.value for i in runner.complete(cli)]                       # ["other", "sub"]
[i.value for i in runner.complete(cli, ["sub"], "--")]        # ["--name", "--count", "--help"]
[i.value for i in runner.complete(cli, "sub --name=")]        # ["alice", "bob"]
runner.complete(cli, "sub --name ", shell="bash").output      # "plain,alice\nplain,bob\n"
runner.complete(cli, ["sub"], "--n", None, "bash").output     # "plain,--name\n"
runner.complete(cli, shell="xyz")                             # ValueError: Unknown shell 'xyz'.
```

## Constraints

- Keep existing behaviour and the public API backward compatible.
- Do not add new dependencies.
- Do not modify existing tests.
- Adding a changelog entry in `CHANGES.md` is welcome.

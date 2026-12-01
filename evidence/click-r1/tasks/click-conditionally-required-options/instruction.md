# Conditionally required options: `Option(required_if=...)`

## Background

Many CLIs have options that only matter in some situations. For example, `--host` is needed only when `--mode remote` is given. Today Click can only make an option always required or always optional, so users have to write their own callbacks and order the parameters by hand to get the referenced value. This request adds a declarative `required_if` mapping to `click.Option`. When it is set, the option becomes required only when other parameters have specific values, and the error message says why.

## Requirements

1. `click.Option.__init__` must accept a new keyword argument `required_if`, a mapping from parameter names to expected values. The names are the Python names as stored in `Context.params`, e.g. `"mode"` for `--mode`. The default is `None`. The `@click.option` decorator must accept it too, because it forwards keyword arguments.
2. The value must be stored on the instance as the attribute `required_if`. This is a new `dict` copy of the given mapping, so later changes to the caller's mapping must not affect the option. The attribute is `None` when the argument isn't given. Setting `required_if` must not change `option.required`, which stays `False`.
3. Validation happens when the option is constructed:
   - An empty mapping must raise `TypeError` with a message containing `'required_if' must not be empty.`
   - Combining it with `required=True` must raise `TypeError` with a message containing `'required' and 'required_if' cannot be combined.`
4. The conditions are AND-ed. The option is required for an invocation only when **every** referenced parameter's final value equals the expected value under `==`. The final value is the value after type conversion and after that parameter's callback runs, e.g. `"03"` for an `int` option compares equal to `3`, and a case-insensitive `Choice` turns `"REMOTE"` into `"remote"`. A referenced parameter that has no value compares as `None`, so `required_if={"mode": None}` holds when `--mode` is not given. A condition can reference options (including boolean flags) and arguments.
5. When the conditions hold and the option has no value from any source, processing must raise `click.MissingParameter` with `param` set to the option. The sources are the command line, an environment variable (explicit `envvar` or `auto_envvar_prefix`), `default_map`, or `default` (including callable defaults). The error is raised before the option's own callback, so the callback is not called. For `multiple=True` options, an empty result counts as missing. Any of those sources satisfies the requirement.
6. The message of that error (`format_message()`) must be exactly:
   `Missing option '--host' (required when '--mode' is 'remote').`
   - The first part is the option's normal error hint. If the option has `show_envvar=True` and an envvar, that suffix stays, giving: `Missing option '--host' (env var: 'DEPLOY_HOST') (required when '--mode' is 'remote').`
   - Each condition is rendered as `<hint> is <repr(expected)>`, where `<hint>` is the referenced parameter's standard error hint (e.g. `'--mode'`, or `'TARGET'` for an argument). For referenced options, the env-var suffix is never included.
   - Conditions are joined with ` and ` in the mapping's order, e.g. `(required when '--force' is True and 'TARGET' is 'prod')`.
   - In standalone mode this shows up as `Error: Missing option ...` with exit code 2.
7. When the conditions do not hold, the option behaves as optional. Its value is `None`, or `()` for `multiple=True`.
8. Referenced parameters must be processed before the option that references them. The result must therefore be the same whatever the declaration order or the command-line order. Chains must work, e.g. `--key` depends on `--host`, which depends on `--mode`. Apart from these moves, the existing processing order must stay as it is (eager parameters first, then invocation order).
9. Bad references must raise `TypeError` while the context is being created or the arguments parsed (e.g. in `make_context` or `main`), not when the option is constructed:
   - An unknown name must give exactly: `Option 'host' references unknown parameter 'nope' in 'required_if'.`
   - A cyclic reference, including an option that references itself, must give a message of the form `Option '<name>' has a cyclic 'required_if' reference to parameter '<ref>'.` Only the substring `has a cyclic 'required_if' reference` is relied on.
10. Prompting: an option with `prompt` and `required_if` prompts for a missing value only when the conditions hold. Otherwise it does not prompt, and its value is `None`.
11. With `resilient_parsing=True`, no missing-value error is raised; the option's value is `None`.
12. A new public method `Option.required_if_met(ctx)` returns a `bool`:
   - It returns `True` when every condition holds against `ctx.params`, where a missing or unset entry counts as `None`.
   - It returns `False` otherwise.
   - It always returns `False` when `required_if` is not set.

## Interface

```python
class Option(Parameter):
    required_if: dict[str, t.Any] | None

    def __init__(
        self,
        param_decls: cabc.Sequence[str] | None = None,
        ...,                      # existing parameters unchanged
        deprecated: bool | str = False,
        required_if: cabc.Mapping[str, t.Any] | None = None,
        **attrs: t.Any,
    ) -> None: ...

    def required_if_met(self, ctx: Context) -> bool: ...
```

## Examples

These are illustrative only.

```python
@click.command()
@click.option("--host", required_if={"mode": "remote"})
@click.option("--mode", type=click.Choice(["local", "remote"]))
def deploy(host, mode):
    click.echo(f"mode={mode!r} host={host!r}")
```

- `deploy --mode remote` → exit code 2, with output containing
  `Error: Missing option '--host' (required when '--mode' is 'remote').`
- `deploy --host x --mode remote` → `mode='remote' host='x'`
- `deploy --mode local` and `deploy` (no arguments) → `host=None`, exit code 0
- With `prompt=True` on `--host`, `deploy --mode remote` with input `srv\n` prints `Host: srv` and then `mode='remote' host='srv'`. `deploy --mode local` does not prompt.

```python
opt = click.Option(["--host"], required_if={"mode": "remote", "n": 1})
ctx = click.Context(click.Command("c", params=[opt, click.Option(["--mode"])]))
opt.required_if_met(ctx)                 # False
ctx.params.update(mode="remote", n=1)
opt.required_if_met(ctx)                 # True
```

## Constraints

- Existing behaviour and the public API must stay backward compatible. Commands that don't use `required_if` must behave, and process parameters in the same order, as before.
- Do not add dependencies.
- Do not modify existing tests.
- Add a changelog entry under a new "Unreleased" section in `CHANGES.md`. This is optional, but encouraged.

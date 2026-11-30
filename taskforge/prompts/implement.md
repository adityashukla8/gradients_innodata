You are an expert contributor to **${repo_name}**. The repository is checked out in
the current directory at ${base_ref} (commit ${base_commit}). A Python virtualenv
with the project installed in editable mode is at `.venv`.
Run tests with: `${test_cmd} <paths>`

# Feature to implement
Title: ${title}
Axis: ${axis} / ${change_type}
Summary: ${summary}
User story: ${user_story}
Proposed public API: ${public_api}
Behaviour rules:
${behaviours}
Interactions with existing features: ${interactions}

You may refine the design where the proposal is unclear or inconsistent with the
codebase, but keep it a feature of similar scope. Decide every detail precisely
(names, signatures, defaults, error types, exact user-visible messages).

# What to deliver
1. **Implementation** in the library source (${source_dirs}), in the project's own
   style: type hints, docstrings, and a changelog entry in `${changelog}` under a
   new "Unreleased" heading at the top. Keep it backward compatible: existing
   behaviour changes only if the feature is explicitly a behaviour change.
2. **Feature tests** in exactly one new file: `${test_file}`.
   - Start the file with a module docstring that summarises the feature, and
     group tests under comment headers naming the rule each group checks.
   - At least 10 test functions (parametrize where natural); every behaviour rule,
     every default, every error path and every interaction with existing
     features you implemented must be tested.
   - Test observable behaviour through the public API only (as a user of the
     library would), never private helpers or internal data structures, so any
     correct implementation passes.
   - Deterministic and offline: no network, no real terminal/TTY, no sleeps or
     wall-clock timing, no randomness, no dependence on test order.
   - Import new names inside each test function, or use the library's public
     module attribute access, so that each test fails individually (rather than
     the whole file failing to import) when the feature is missing.
   - Only assert exact message text where that text is part of the design you
     chose (it will be written into the requirement document).
   ${behaviour_change_note}
3. Run the **entire** test-suite (`${test_cmd} ${test_paths}`) and make sure
   everything passes. Then temporarily stash your source changes (keep the test
   file), confirm the new tests FAIL without the implementation, and restore it.

Do not modify any other existing test, CI or packaging files. Do not add
dependencies. Do not leave stray files outside the source tree, the changelog and
the test file.

When done, reply with a short summary: the final public interface (exact
signatures/parameters), every behaviour rule you implemented, and any exact
user-visible strings the tests assert.

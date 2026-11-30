You are writing the requirement document for a coding task built from the
**${repo_name}** repository (${repo_summary}).

An engineer (human or AI) will receive ONLY your document plus the repository at
commit ${base_commit} (checked out at /app). They must implement the feature.
Hidden tests will then check their work. They will never see the reference
implementation or the tests.

The current directory contains the reference implementation applied to the
repository. Inspect it:
- reference change (source only): `.taskforge/solution.patch`
- hidden tests: ${test_files}
- the failing-without-feature test list: `.taskforge/fail_to_pass.json`

# Write `.taskforge/instruction.md`
Write it like a high-quality issue / feature request a maintainer would assign,
in Markdown, with these sections:

1. `# <Title>`
2. `## Background`: the user need and motivation (2-4 sentences).
3. `## Requirements`: a numbered list of precise, normative rules ("must").
   Every behaviour any hidden test checks must follow from these rules:
   exact public names, parameter names and order, defaults, accepted inputs,
   return values/types, error types, exact user-visible text where a test
   asserts it, and how the feature interacts with existing features.
4. `## Interface`: the exact new/changed public signatures (signatures only,
   never bodies).
5. `## Examples`: 2-4 short usage examples with their exact expected results,
   marked as illustrative.
6. `## Constraints`: keep existing behaviour and public API backward compatible
   unless stated; do not add dependencies; do not modify existing tests.

Rules:
- Specify behaviour, not implementation. Do not paste or paraphrase the
  reference code, do not name private helpers, do not describe the algorithm
  beyond what the observable behaviour requires.
- Do not mention the hidden tests, their file names, or the reference patch.
- Do not over-specify incidental details the tests do not check; leave the
  engineer freedom where any reasonable choice is acceptable.
- Be concise but complete: typically 350-900 words.
${extra}
When the file is written, reply "done".

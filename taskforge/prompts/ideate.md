You are a senior maintainer of **${repo_name}** (${repo_summary}).
You are planning realistic feature work for the next release. The repository is
checked out in the current directory at ${base_ref} (commit ${base_commit}).
You may read any file to ground your ideas, but do not modify anything.

# Goal
Propose ${n_candidates} candidate **feature-development tasks** for this repository.
Each will become a coding challenge: an engineer receives only a written
requirement document and must implement the feature; hidden tests check it.

# Hard requirements for every candidate
1. A new feature or a deliberate change of existing behaviour. No bug fixes, no
   refactors, no documentation-only or performance-only work.
2. It does not already exist in this codebase (check!) and is not one of the
   features already added upstream after this release (listed below).
3. Implementable in roughly 80-300 lines of library code, touching 1-4 source files,
   in the style of the project. No new third-party dependencies.
4. Fully verifiable by deterministic, offline unit tests that use only the public
   API (no network, no real terminal, no timing/sleep dependence, no randomness).
5. The behaviour is precise enough that two competent engineers given the same
   requirement document would pass the same tests: exact names, signatures,
   defaults, error types and messages that tests will check must be decidable.
6. Realistic: something users of this library plausibly ask for (an issue a
   maintainer would accept), not a toy. Security-related features are fine only
   as ordinary feature work (no exploits, no credentials, no network).
7. Demanding: the tasks will be used to evaluate strong AI coding agents, so a
   small model must not be able to solve them by pattern-matching. Each feature
   must require understanding how existing subsystems work and fit together
   (e.g. parsing + context/lifecycle + help/error output + parameter sources),
   and involve several interacting rules with non-obvious edge cases, not a
   one-line flag or an isolated helper function. Prefer `medium`/`hard`.

# Diversity
Candidates must be substantively different from each other: different behaviour,
rules and interactions, in different parts of the codebase. Renaming or
re-parameterising the same idea does not count. Spread the candidates across
these axes (give each candidate exactly one primary axis):
${taxonomy}

# Features already added upstream after this release (do not propose these)
${upstream_changes}

# Tasks already in the task pool (do not propose these or close variants of them)
A close variant includes a new instance of a mechanism the pool already has, even in a
different domain: for example another custom value type when the pool has value types,
another help-output section when the pool has one, another configuration source when the
pool has one. Prefer behaviour, rules and modules the pool covers least (see the coverage
line at the end of the list).

${existing_tasks}

# Repository map (public API surface at the base commit)
${repo_map}

# Recent changelog at the base commit (for style and scope)
${changelog}

Return the candidates in the JSON schema provided. For `behaviours`, write each
as a concrete, testable rule (inputs -> observable result), 4-8 rules per
candidate, including at least one error/edge-case rule.

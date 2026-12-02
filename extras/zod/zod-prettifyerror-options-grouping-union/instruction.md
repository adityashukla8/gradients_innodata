# Add presentation options to `z.prettifyError()`

## Background

`z.prettifyError(error)` produces one flat list of `✖ message` / `→ at path` lines. For real forms and APIs that output is hard to read. Several issues on the same field repeat the path for each one. Union failures show only `Invalid input` and hide why each option failed. Record and map key/element failures hide their inner issues. A large error prints every issue. Users want an optional second argument that controls the layout. When the argument is omitted, the output must stay exactly as it is today.

## Requirements

1. `prettifyError` must accept an optional second parameter `options` of type `PrettifyErrorOptions`. The type must be exported as a type from `zod` (classic/`zod/v4`), from `zod/mini` and from core. The two exported types must be identical. The interface has exactly these optional members: `groupByPath?: boolean`, `unionErrors?: "collapse" | "expand" | "best"`, `nestedIssues?: boolean`, `maxIssues?: number`, and `mapper?: (issue: StandardSchemaV1.Issue) => string`.
2. **Defaults.** An option that is missing or `undefined` behaves as its default: `groupByPath: false`, `unionErrors: "collapse"`, `nestedIssues: false`, `maxIssues: Infinity`, no mapper. With no options, or with `{}`, the output must match the current output byte for byte. That output sorts issues stably by path length. Each issue prints as `✖ <message>`, followed by `  → at <dotPath>` when its path is non-empty.
3. The function must keep accepting plain StandardSchema failure results: issues with no `code`, and path segments given as `{ key }` objects. Union expansion and nested-issue rendering apply only to issues whose `code` is `invalid_union`, `invalid_key` or `invalid_element`. Any other issue, including one that has an `errors` property but no `code`, renders as an ordinary issue.
4. **Rendering an issue at indentation `pad`.**
   - The first line is `pad + "✖ " + text`. `text` is `mapper(issue)` when a mapper is given, otherwise `issue.message`.
   - Next comes `pad + "  → at " + dotPath`, but only if the issue's full path is non-empty. In `groupByPath` mode, top-level issues never get this line.
   - Any child blocks (rules 6–8) follow. Their header lines use `pad + "  "`. Their child issues render recursively at `pad + "    "`. Inside each child list, issues are sorted stably by the length of their own path.
   - A child issue's full path is the parent's full path followed by the child's own `path`. In `groupByPath` mode, the parent's path is the group's path.
5. **`groupByPath: true`.** Group the top-level issues by path. Two paths belong to the same group when they produce the same dot-path text. Root issues (empty path) form their own group, separate from every non-empty path. Groups appear in first-appearance order, after the length sort.
   - Root-group issues render at pad `""`.
   - Every other group prints a header `→ at <dotPath>` and then renders its issues at pad `"  "`.
6. **`unionErrors`.** In `"collapse"` mode, an `invalid_union` issue shows only its own message. In `"expand"` and `"best"` modes:
   - If the issue has `inclusive === false` and a non-empty `matches` array, first print `  matched options: <i>, <j>`. These are the 1-based option numbers, e.g. a `z.xor` input that matched several options.
   - **`"expand"`:** each branch in `errors` that has at least one issue becomes a block with the header `option <n>:` (1-based), and its issues render beneath it. Empty branches are skipped. Branches whose rendered blocks are textually identical, including mapper output, are folded into one block. That block's header is `options <i>, <j>:` and it sits where the first of those branches would appear. Nested unions expand recursively.
   - **`"best"`:** render only the closest branch, under the header `closest option <n> of <total>:`. `<total>` counts every branch, including empty ones. The closest branch is chosen as follows:
     - Ignore empty branches.
     - Pick the branch with the greatest maximum own (relative) path length among its issues.
     - Break ties by the fewest issues, then by the lowest index.
     If every branch is empty, nothing is printed below the union message. Nested unions apply `"best"` recursively.
7. Any other `unionErrors` value must throw a `TypeError` with the message `unionErrors must be "collapse", "expand" or "best", received <String(value)>`.
8. **`nestedIssues: true`.** For an `invalid_key` or `invalid_element` issue with a non-empty `issues` array, print the header `key issues:` (for `invalid_key`) or `value issues:` (for `invalid_element`), then the nested issues beneath it. This works recursively. It also applies inside expanded or best union branches. It has no effect inside unions in `"collapse"` mode, because the branches are never rendered.
9. **`maxIssues`.** Must be a positive integer or `Infinity`. Any other value (`0`, negative numbers, non-integers, `NaN`, `-Infinity`) must throw a `RangeError` with the message `maxIssues must be a positive integer, received <value>`. The limit applies after sorting and before grouping, and it counts only top-level issues. If `k > 0` issues were omitted, append a final line: `… and 1 more issue` when one was omitted, `… and <k> more issues` otherwise.
10. **`mapper`.** It is called once for each rendered issue, in output order: top-level, branch and nested issues. It receives the original issue object (identity is preserved) and returns the text that replaces the message. It must not be called for issues cut off by `maxIssues` or for union branches that are not rendered in `"best"` mode.
11. Lines are joined with `"\n"` and the output has no trailing newline.

## Interface

```ts
export interface PrettifyErrorOptions {
  groupByPath?: boolean;
  unionErrors?: "collapse" | "expand" | "best";
  nestedIssues?: boolean;
  maxIssues?: number;
  mapper?: (issue: StandardSchemaV1.Issue) => string;
}

export function prettifyError(error: StandardSchemaV1.FailureResult, options?: PrettifyErrorOptions): string;
```

## Examples (illustrative)

```ts
z.prettifyError(z.object({ password: z.string().min(8).regex(/\d/) }).safeParse({ password: "abc" }).error!, { groupByPath: true });
// → at password
//   ✖ Too small: expected string to have >=8 characters
//   ✖ Invalid string: must match pattern /\d/

const s = z.object({ contact: z.union([z.object({ email: z.string() }), z.object({ phone: z.number() })]) });
z.prettifyError(s.safeParse({ contact: { phone: "x" } }).error!, { unionErrors: "expand" });
// ✖ Invalid input
//   → at contact
//   option 1:
//     ✖ Invalid input: expected string, received undefined
//       → at contact.email
//   option 2:
//     ✖ Invalid input: expected number, received string
//       → at contact.phone

z.prettifyError(z.record(z.string().min(3), z.number()).safeParse({ ab: 1 }).error!, { nestedIssues: true });
// ✖ Invalid key in record
//   → at ab
//   key issues:
//     ✖ Too small: expected string to have >=3 characters
//       → at ab

// five issues, two of them root-level
z.prettifyError(err, { maxIssues: 2 });
// ✖ r1
// ✖ r2
// … and 3 more issues
```

## Constraints

- Existing behaviour and the public API must stay backward compatible. Output without options must not change.
- Behaviour must be the same in `zod` and `zod/mini`.
- Do not add dependencies, and do not modify existing tests.

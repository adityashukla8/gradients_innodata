/**
 * `z.prettifyError(error, options?)` presentation options.
 *
 * - `groupByPath: true` prints root issues first as `✖ msg`, then one `→ at <path>` header per distinct path (first-appearance order after the stable path-length sort) with each message beneath as `  ✖ msg`.
 * - `unionErrors: "expand"` renders each `invalid_union` issue's branches beneath it as `  option <n>:` blocks, each nested issue indented two further spaces with its full path; empty branches are skipped and nested unions expand recursively.
 * - `maxIssues: n` prints the first `n` top-level issues followed by `… and <k> more issue(s)`; non-positive or non-integer values throw `RangeError`.
 * - Omitting options (or passing `{}`) keeps the original layout byte-for-byte; plain StandardSchema failure results are accepted.
 * - In `"expand"` mode, branches whose rendered blocks are identical share one `  options <i>, <j>:` header placed where the first of them would be.
 * - `unionErrors: "best"` renders only the closest branch as `  closest option <n> of <total>:` (deepest relative path, then fewest issues, then lowest index); unknown modes throw `TypeError`.
 * - Exclusive unions (`z.xor`) that matched several options print `  matched options: <i>, <j>` in `"expand"` and `"best"` modes.
 * - `nestedIssues: true` renders the nested issues of `invalid_key` / `invalid_element` beneath `  key issues:` / `  value issues:`, recursively and inside expanded union branches.
 * - `mapper(issue)` replaces the printed text of every rendered issue and receives the original issue object; it is not called for truncated issues or unselected `"best"` branches, and folding compares mapped text.
 */
import { expect, expectTypeOf, test } from "vitest";
import * as zm from "zod/mini";
import * as z from "zod/v4";

const issue = (message: string, path: PropertyKey[] = []): z.core.$ZodIssue =>
  ({ code: "custom", message, path, input: undefined }) as z.core.$ZodIssue;

const unionIssue = (path: PropertyKey[], errors: z.core.$ZodIssue[][], message = "Invalid input"): z.core.$ZodIssue =>
  ({ code: "invalid_union", message, path, errors, input: undefined }) as z.core.$ZodIssue;

// ---------------------------------------------------------------------------
// defaults: no options keeps the existing format
// ---------------------------------------------------------------------------

test("default output is unchanged and options are typed", () => {
  const error = new z.ZodError([
    issue("deep", ["a", "b"]),
    issue("root"),
    issue("shallow", ["a"]),
    issue("second root"),
  ]);
  const expected = ["✖ root", "✖ second root", "✖ shallow", "  → at a", "✖ deep", "  → at a.b"].join("\n");
  expect(z.prettifyError(error)).toBe(expected);
  expect(z.prettifyError(error, {})).toBe(expected);
  expect(z.prettifyError(error, { groupByPath: false, unionErrors: "collapse" })).toBe(expected);

  expectTypeOf(z.prettifyError).parameter(1).toEqualTypeOf<z.PrettifyErrorOptions | undefined>();
  expectTypeOf<z.PrettifyErrorOptions>().toEqualTypeOf<{
    groupByPath?: boolean;
    unionErrors?: "collapse" | "expand" | "best";
    nestedIssues?: boolean;
    maxIssues?: number;
    mapper?: (issue: Parameters<typeof z.prettifyError>[0]["issues"][number]) => string;
  }>();
});

test("default collapses unions to their own message", () => {
  const result = z.object({ v: z.union([z.string(), z.number()]) }).safeParse({ v: true });
  expect(z.prettifyError(result.error!)).toBe("✖ Invalid input\n  → at v");
});

// ---------------------------------------------------------------------------
// groupByPath: root issues first, then one header per distinct path
// ---------------------------------------------------------------------------

test("groupByPath groups messages under a single path header", () => {
  const error = new z.ZodError([
    issue("too short", ["name"]),
    issue("bad item", ["tags", 0]),
    issue("root problem"),
    issue("no digits", ["name"]),
    issue("odd key", ["user.name"]),
  ]);
  expect(z.prettifyError(error, { groupByPath: true })).toBe(
    [
      "✖ root problem",
      "→ at name",
      "  ✖ too short",
      "  ✖ no digits",
      '→ at ["user.name"]',
      "  ✖ odd key",
      "→ at tags[0]",
      "  ✖ bad item",
    ].join("\n")
  );
});

test("groupByPath with a real schema and only root issues", () => {
  const schema = z.object({ password: z.string().min(8).regex(/\d/) });
  const result = schema.safeParse({ password: "abc" });
  expect(z.prettifyError(result.error!, { groupByPath: true })).toBe(
    [
      "→ at password",
      "  ✖ Too small: expected string to have >=8 characters",
      "  ✖ Invalid string: must match pattern /\\d/",
    ].join("\n")
  );
  expect(z.prettifyError(new z.ZodError([issue("a"), issue("b")]), { groupByPath: true })).toBe("✖ a\n✖ b");
});

// ---------------------------------------------------------------------------
// unionErrors: "expand" renders each branch beneath the union issue
// ---------------------------------------------------------------------------

test("expand renders branch blocks with full paths for a real union", () => {
  const schema = z.object({
    contact: z.union([z.object({ email: z.string() }), z.object({ phone: z.number() })]),
  });
  const result = schema.safeParse({ contact: { phone: "x" } });
  expect(z.prettifyError(result.error!, { unionErrors: "expand" })).toBe(
    [
      "✖ Invalid input",
      "  → at contact",
      "  option 1:",
      "    ✖ Invalid input: expected string, received undefined",
      "      → at contact.email",
      "  option 2:",
      "    ✖ Invalid input: expected number, received string",
      "      → at contact.phone",
    ].join("\n")
  );
});

test("expand skips empty branches and omits the path line for root nested issues", () => {
  const error = new z.ZodError([unionIssue([], [[], [issue("Expected string")], [issue("Expected number", ["x"])]])]);
  expect(z.prettifyError(error, { unionErrors: "expand" })).toBe(
    [
      "✖ Invalid input",
      "  option 2:",
      "    ✖ Expected string",
      "  option 3:",
      "    ✖ Expected number",
      "      → at x",
    ].join("\n")
  );
  // a union with no branch issues renders just its own message
  expect(z.prettifyError(new z.ZodError([unionIssue(["k"], [[], []])]), { unionErrors: "expand" })).toBe(
    "✖ Invalid input\n  → at k"
  );
});

test("expand recurses into nested unions with deeper indentation and prefixed paths", () => {
  const error = new z.ZodError([
    unionIssue(
      ["parent"],
      [
        [issue("Expected string")],
        [unionIssue(["child"], [[issue("Expected string")], [issue("Expected number", ["leaf"])]])],
      ]
    ),
  ]);
  expect(z.prettifyError(error, { unionErrors: "expand" })).toBe(
    [
      "✖ Invalid input",
      "  → at parent",
      "  option 1:",
      "    ✖ Expected string",
      "      → at parent",
      "  option 2:",
      "    ✖ Invalid input",
      "      → at parent.child",
      "      option 1:",
      "        ✖ Expected string",
      "          → at parent.child",
      "      option 2:",
      "        ✖ Expected number",
      "          → at parent.child.leaf",
    ].join("\n")
  );
});

test("expand combined with groupByPath indents branches under the grouped message", () => {
  const error = new z.ZodError([
    issue("required", ["id"]),
    unionIssue(["id"], [[issue("Expected string")], [issue("Expected number")]]),
    unionIssue([], [[issue("Expected object")]]),
  ]);
  expect(z.prettifyError(error, { groupByPath: true, unionErrors: "expand" })).toBe(
    [
      "✖ Invalid input",
      "  option 1:",
      "    ✖ Expected object",
      "→ at id",
      "  ✖ required",
      "  ✖ Invalid input",
      "    option 1:",
      "      ✖ Expected string",
      "        → at id",
      "    option 2:",
      "      ✖ Expected number",
      "        → at id",
    ].join("\n")
  );
});

// ---------------------------------------------------------------------------
// maxIssues: truncation of top-level issues with a summary line
// ---------------------------------------------------------------------------

test.each([
  [2, ["✖ r1", "✖ r2", "… and 3 more issues"]],
  [4, ["✖ r1", "✖ r2", "✖ a", "  → at a", "✖ b", "  → at b.c", "… and 1 more issue"]],
  [5, ["✖ r1", "✖ r2", "✖ a", "  → at a", "✖ b", "  → at b.c", "✖ d", "  → at d.e.f"]],
  [10, ["✖ r1", "✖ r2", "✖ a", "  → at a", "✖ b", "  → at b.c", "✖ d", "  → at d.e.f"]],
  [Number.POSITIVE_INFINITY, ["✖ r1", "✖ r2", "✖ a", "  → at a", "✖ b", "  → at b.c", "✖ d", "  → at d.e.f"]],
])("maxIssues %s truncates after sorting", (maxIssues, lines) => {
  const error = new z.ZodError([
    issue("d", ["d", "e", "f"]),
    issue("r1"),
    issue("b", ["b", "c"]),
    issue("a", ["a"]),
    issue("r2"),
  ]);
  expect(z.prettifyError(error, { maxIssues })).toBe(lines.join("\n"));
});

test("maxIssues counts only top-level issues and applies before grouping", () => {
  const error = new z.ZodError([
    unionIssue(["u"], [[issue("one"), issue("two")], [issue("three")]]),
    issue("first", ["p"]),
    issue("second", ["p"]),
  ]);
  expect(z.prettifyError(error, { unionErrors: "expand", maxIssues: 1 })).toBe(
    [
      "✖ Invalid input",
      "  → at u",
      "  option 1:",
      "    ✖ one",
      "      → at u",
      "    ✖ two",
      "      → at u",
      "  option 2:",
      "    ✖ three",
      "      → at u",
      "… and 2 more issues",
    ].join("\n")
  );
  expect(z.prettifyError(error, { groupByPath: true, maxIssues: 2 })).toBe(
    ["→ at u", "  ✖ Invalid input", "→ at p", "  ✖ first", "… and 1 more issue"].join("\n")
  );
});

test.each([0, -1, 1.5, Number.NaN, Number.NEGATIVE_INFINITY])("maxIssues %s throws RangeError", (maxIssues) => {
  const error = new z.ZodError([issue("x")]);
  expect(() => z.prettifyError(error, { maxIssues })).toThrow(RangeError);
  expect(() => z.prettifyError(error, { maxIssues })).toThrow(
    `maxIssues must be a positive integer, received ${maxIssues}`
  );
});

// ---------------------------------------------------------------------------
// StandardSchema compatibility: issues without `code`
// ---------------------------------------------------------------------------

test("plain StandardSchema failure results work with every option", () => {
  const failure = {
    issues: [
      { message: "bad nested", path: [{ key: "a" }, { key: 0 }] },
      { message: "looks like a union", path: ["u"], errors: [[{ message: "hidden", path: [] }]] },
      { message: "top" },
      { message: "also bad", path: ["a", 0] },
    ],
  } as Parameters<typeof z.prettifyError>[0];
  expect(z.prettifyError(failure, { groupByPath: true, unionErrors: "expand", maxIssues: 3 })).toBe(
    ["✖ top", "→ at u", "  ✖ looks like a union", "→ at a[0]", "  ✖ bad nested", "… and 1 more issue"].join("\n")
  );
  expect(z.prettifyError(failure, { unionErrors: "expand" })).toBe(
    ["✖ top", "✖ looks like a union", "  → at u", "✖ bad nested", "  → at a[0]", "✖ also bad", "  → at a[0]"].join("\n")
  );
});

test("zod/mini exposes the same options", () => {
  const result = zm.object({ a: zm.union([zm.string(), zm.number()]) }).safeParse({ a: null });
  expect(zm.prettifyError(result.error!, { groupByPath: true, unionErrors: "expand", maxIssues: 1 })).toBe(
    [
      "→ at a",
      "  ✖ Invalid input",
      "    option 1:",
      "      ✖ Invalid input: expected string, received null",
      "        → at a",
      "    option 2:",
      "      ✖ Invalid input: expected number, received null",
      "        → at a",
    ].join("\n")
  );
  expectTypeOf<zm.PrettifyErrorOptions>().toEqualTypeOf<z.PrettifyErrorOptions>();
});

// ---------------------------------------------------------------------------
// unionErrors: "expand" folds branches that render identically
// ---------------------------------------------------------------------------

test("expand folds identical branches under one header in first-appearance order", () => {
  const schema = z.union([z.object({ a: z.string() }), z.object({ a: z.string(), b: z.number().optional() })]);
  expect(z.prettifyError(schema.safeParse({ a: 1 }).error!, { unionErrors: "expand" })).toBe(
    [
      "✖ Invalid input",
      "  options 1, 2:",
      "    ✖ Invalid input: expected string, received number",
      "      → at a",
    ].join("\n")
  );

  // same message at a different path is a different block
  const error = new z.ZodError([
    unionIssue([], [[issue("A", ["k"])], [issue("B")], [issue("A", ["k"])], [issue("A")]]),
  ]);
  expect(z.prettifyError(error, { unionErrors: "expand" })).toBe(
    [
      "✖ Invalid input",
      "  options 1, 3:",
      "    ✖ A",
      "      → at k",
      "  option 2:",
      "    ✖ B",
      "  option 4:",
      "    ✖ A",
    ].join("\n")
  );
});

// ---------------------------------------------------------------------------
// unionErrors: "best" renders only the closest branch
// ---------------------------------------------------------------------------

test("best picks the branch with the deepest path, then the fewest issues", () => {
  const deep = z.union([z.string(), z.object({ user: z.object({ name: z.string() }) })]);
  expect(z.prettifyError(deep.safeParse({ user: { name: 1 } }).error!, { unionErrors: "best" })).toBe(
    [
      "✖ Invalid input",
      "  closest option 2 of 2:",
      "    ✖ Invalid input: expected string, received number",
      "      → at user.name",
    ].join("\n")
  );

  const tagged = z.union([
    z.object({ kind: z.literal("a"), value: z.string() }),
    z.object({ kind: z.literal("b"), count: z.number() }),
  ]);
  expect(z.prettifyError(tagged.safeParse({ kind: "a", value: 1 }).error!, { unionErrors: "best" })).toBe(
    [
      "✖ Invalid input",
      "  closest option 1 of 2:",
      "    ✖ Invalid input: expected string, received number",
      "      → at value",
    ].join("\n")
  );
});

test("best breaks remaining ties by lowest index and skips empty branches", () => {
  const error = new z.ZodError([
    unionIssue(["x"], [[], [issue("a1", ["p"]), issue("a2", ["q"])], [issue("b1", ["p"])], [issue("c1", ["r"])]]),
    unionIssue([], [[], []]),
  ]);
  expect(z.prettifyError(error, { unionErrors: "best" })).toBe(
    ["✖ Invalid input", "✖ Invalid input", "  → at x", "  closest option 3 of 4:", "    ✖ b1", "      → at x.p"].join(
      "\n"
    )
  );
});

test("best recurses into nested unions and never renders unselected branches", () => {
  const error = new z.ZodError([
    unionIssue(
      ["root"],
      [[issue("shallow")], [unionIssue(["inner"], [[issue("deep", ["a", "b"])], [issue("flat")]])]]
    ),
  ]);
  const seen: string[] = [];
  const out = z.prettifyError(error, {
    unionErrors: "best",
    mapper: (iss) => {
      seen.push(iss.message);
      return iss.message;
    },
  });
  expect(out).toBe(
    [
      "✖ Invalid input",
      "  → at root",
      "  closest option 2 of 2:",
      "    ✖ Invalid input",
      "      → at root.inner",
      "      closest option 1 of 2:",
      "        ✖ deep",
      "          → at root.inner.a.b",
    ].join("\n")
  );
  expect(seen).toEqual(["Invalid input", "Invalid input", "deep"]);
});

test("unknown unionErrors modes throw TypeError and undefined means collapse", () => {
  const error = new z.ZodError([unionIssue([], [[issue("hidden")]])]);
  expect(() => z.prettifyError(error, { unionErrors: "all" as any })).toThrow(TypeError);
  expect(() => z.prettifyError(error, { unionErrors: "all" as any })).toThrow(
    'unionErrors must be "collapse", "expand" or "best", received all'
  );
  expect(z.prettifyError(error, { unionErrors: undefined as any })).toBe("✖ Invalid input");
});

// ---------------------------------------------------------------------------
// exclusive unions: matched options are listed outside collapse mode
// ---------------------------------------------------------------------------

test.each(["expand", "best"] as const)("%s lists the options an exclusive union matched", (unionErrors) => {
  const schema = z.object({ v: z.xor([z.string(), z.number(), z.string().min(1)]) });
  const error = schema.safeParse({ v: "hi" }).error!;
  expect(z.prettifyError(error, { unionErrors })).toBe(
    ["✖ Invalid input: more than one option matched", "  → at v", "  matched options: 1, 3"].join("\n")
  );
  expect(z.prettifyError(error)).toBe("✖ Invalid input: more than one option matched\n  → at v");
});

// ---------------------------------------------------------------------------
// nestedIssues: invalid_key / invalid_element children
// ---------------------------------------------------------------------------

test("nestedIssues renders record key issues with the key's full path", () => {
  const error = z.record(z.string().min(3), z.number()).safeParse({ ab: 1 }).error!;
  expect(z.prettifyError(error, { nestedIssues: true })).toBe(
    [
      "✖ Invalid key in record",
      "  → at ab",
      "  key issues:",
      "    ✖ Too small: expected string to have >=3 characters",
      "      → at ab",
    ].join("\n")
  );
  expect(z.prettifyError(error)).toBe("✖ Invalid key in record\n  → at ab");
});

test("nestedIssues renders map key and value issues for non-property keys only", () => {
  const schema = z.object({ m: z.map(z.object({ id: z.number() }), z.object({ name: z.string() })) });
  const error = schema.safeParse({ m: new Map([[{ id: "x" }, { name: 2 }]]) }).error!;
  expect(z.prettifyError(error, { nestedIssues: true })).toBe(
    [
      "✖ Invalid key in map",
      "  → at m",
      "  key issues:",
      "    ✖ Invalid input: expected number, received string",
      "      → at m.id",
      "✖ Invalid value in map",
      "  → at m",
      "  value issues:",
      "    ✖ Invalid input: expected string, received number",
      "      → at m.name",
    ].join("\n")
  );

  // property keys are flattened into the path, so there is nothing nested
  const flat = z.map(z.string(), z.number()).safeParse(new Map([["k", "x"]])).error!;
  expect(z.prettifyError(flat, { nestedIssues: true })).toBe(
    "✖ Invalid input: expected number, received string\n  → at k"
  );
});

test("nestedIssues applies inside expanded union branches and needs the union expanded", () => {
  const schema = z.object({ r: z.union([z.record(z.string().min(3), z.string()), z.string()]) });
  const error = schema.safeParse({ r: { ab: "x" } }).error!;
  expect(z.prettifyError(error, { unionErrors: "expand", nestedIssues: true })).toBe(
    [
      "✖ Invalid input",
      "  → at r",
      "  option 1:",
      "    ✖ Invalid key in record",
      "      → at r.ab",
      "      key issues:",
      "        ✖ Too small: expected string to have >=3 characters",
      "          → at r.ab",
      "  option 2:",
      "    ✖ Invalid input: expected string, received object",
      "      → at r",
    ].join("\n")
  );
  expect(z.prettifyError(error, { unionErrors: "expand" })).not.toContain("key issues:");
  expect(z.prettifyError(error, { nestedIssues: true })).toBe("✖ Invalid input\n  → at r");
});

// ---------------------------------------------------------------------------
// mapper: custom text for every rendered issue
// ---------------------------------------------------------------------------

test("mapper receives the original issue objects for top-level, branch and nested issues", () => {
  const schema = z.object({
    tags: z.record(z.string().min(3), z.string()),
    v: z.union([z.string(), z.number()]),
  });
  const error = schema.safeParse({ tags: { ab: "x" }, v: true }).error!;
  const seen: unknown[] = [];
  const out = z.prettifyError(error, {
    unionErrors: "expand",
    nestedIssues: true,
    groupByPath: true,
    mapper: (iss) => {
      seen.push(iss);
      return `[${(iss as z.core.$ZodIssue).code}] path=${JSON.stringify(iss.path)}`;
    },
  });
  expect(out).toBe(
    [
      "→ at v",
      '  ✖ [invalid_union] path=["v"]',
      "    options 1, 2:",
      "      ✖ [invalid_type] path=[]",
      "        → at v",
      "→ at tags.ab",
      '  ✖ [invalid_key] path=["tags","ab"]',
      "    key issues:",
      "      ✖ [too_small] path=[]",
      "        → at tags.ab",
    ].join("\n")
  );
  const union = error.issues.find((i) => i.code === "invalid_union") as z.core.$ZodIssueInvalidUnion;
  const key = error.issues.find((i) => i.code === "invalid_key") as z.core.$ZodIssueInvalidKey;
  expect(seen).toHaveLength(5);
  expect(seen[0]).toBe(union);
  expect(seen[1]).toBe(union.errors[0]![0]);
  expect(seen[2]).toBe(union.errors[1]![0]);
  expect(seen[3]).toBe(key);
  expect(seen[4]).toBe(key.issues[0]);
});

test("mapper skips truncated issues and its output drives branch folding", () => {
  let calls = 0;
  const counting = (iss: { message: string }) => {
    calls++;
    return iss.message.toUpperCase();
  };
  const error = new z.ZodError([issue("one"), issue("two", ["a"]), issue("three", ["b"])]);
  expect(z.prettifyError(error, { maxIssues: 1, mapper: counting })).toBe("✖ ONE\n… and 2 more issues");
  expect(calls).toBe(1);

  const union = new z.ZodError([unionIssue([], [[issue("x")], [issue("y")]])]);
  expect(z.prettifyError(union, { unionErrors: "expand", mapper: () => "same" })).toBe(
    ["✖ same", "  options 1, 2:", "    ✖ same"].join("\n")
  );

  const standard = { issues: [{ message: "plain", path: [{ key: "a" }] }] };
  expect(z.prettifyError(standard, { mapper: (iss) => `${iss.message}!` })).toBe("✖ plain!\n  → at a");
});

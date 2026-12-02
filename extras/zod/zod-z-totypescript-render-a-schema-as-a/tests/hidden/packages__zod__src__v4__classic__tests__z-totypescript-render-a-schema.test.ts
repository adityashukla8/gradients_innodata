/**
 * `z.toTypeScript(schema, { io?, indent? })` renders the static type a schema describes as a
 * deterministic TypeScript type expression string. `io` (default `"output"`) selects the type after
 * defaults/transforms or the accepted input type; `indent` (default `2`) sets the spaces per nesting
 * level of object literals. Recursive schemas are emitted as `type` alias declarations (named by
 * `.meta({ id })` when present, else `T0`, `T1`, …) on the lines preceding the expression.
 * `aliases: "named"` also hoists every schema carrying an `id` (read from `metadata`, default the
 * global registry); `comments: true` emits JSDoc from `description`/`deprecated`;
 * `unrepresentable: "throw"` turns `unknown` fallbacks into path-annotated errors; and
 * `exactOptional()` renders omittable keys without `| undefined`.
 */
import { expect, expectTypeOf, test } from "vitest";
import * as z from "zod/v4";

// ==================== primitives and leaves ====================

test.each<[string, () => z.ZodType, string]>([
  ["string", () => z.string(), "string"],
  ["number", () => z.number(), "number"],
  ["int", () => z.int(), "number"],
  ["nan", () => z.nan(), "number"],
  ["boolean", () => z.boolean(), "boolean"],
  ["bigint", () => z.bigint(), "bigint"],
  ["symbol", () => z.symbol(), "symbol"],
  ["undefined", () => z.undefined(), "undefined"],
  ["null", () => z.null(), "null"],
  ["void", () => z.void(), "void"],
  ["never", () => z.never(), "never"],
  ["any", () => z.any(), "any"],
  ["unknown", () => z.unknown(), "unknown"],
  ["date", () => z.date(), "Date"],
  ["file", () => z.file(), "File"],
  ["string format", () => z.email(), "string"],
  ["template literal", () => z.templateLiteral(["id-", z.number(), "`${x}"]), "`id-${number}\\`\\${x}`"],
])("leaf %s", (_, make, expected) => {
  expect(z.toTypeScript(make())).toBe(expected);
});

// ==================== unrepresentable schemas render unknown ====================

test("custom, function and bare transform render unknown in both io modes", () => {
  for (const schema of [z.custom<string>(), z.function(), z.transform((v) => v)]) {
    expect(z.toTypeScript(schema)).toBe("unknown");
    expect(z.toTypeScript(schema, { io: "input" })).toBe("unknown");
  }
});

// ==================== literals and enums: quoted unions in declaration order ====================

test("literals and enums", () => {
  expect(z.toTypeScript(z.enum(["a", "b"]))).toBe(`"a" | "b"`);
  expect(z.toTypeScript(z.literal(1n))).toBe("1n");
  expect(z.toTypeScript(z.literal([2, "x", true, null, undefined, -1]))).toBe(`2 | "x" | true | null | undefined | -1`);
  expect(z.toTypeScript(z.literal('q"\n'))).toBe(`"q\\"\\n"`);
  expect(z.toTypeScript(z.literal([]))).toBe("never");
  enum Native {
    A = 0,
    B = "b",
  }
  expect(z.toTypeScript(z.nativeEnum(Native))).toBe(`0 | "b"`);
  expect(z.toTypeScript(z.enum([]))).toBe("never");
});

// ==================== objects: members, optional keys, quoting, catchall ====================

test("object with default 2-space indent and optional key", () => {
  expect(z.toTypeScript(z.object({ a: z.string(), b: z.number().optional() }))).toBe(
    "{\n  a: string;\n  b?: number | undefined;\n}"
  );
  expect(z.toTypeScript(z.object({}))).toBe("{}");
});

test("non-identifier keys are quoted", () => {
  expect(z.toTypeScript(z.object({ "a-b": z.string(), $ok_1: z.number(), "1x": z.null() }))).toBe(
    `{\n  "a-b": string;\n  $ok_1: number;\n  "1x": null;\n}`
  );
});

test("nested objects and indent option", () => {
  const schema = z.object({ a: z.object({ b: z.array(z.object({ c: z.string() })) }) });
  expect(z.toTypeScript(schema)).toBe("{\n  a: {\n    b: {\n      c: string;\n    }[];\n  };\n}");
  expect(z.toTypeScript(schema, { indent: 4 })).toBe(
    "{\n    a: {\n        b: {\n            c: string;\n        }[];\n    };\n}"
  );
  expect(z.toTypeScript(schema, { indent: 0 })).toBe("{\na: {\nb: {\nc: string;\n}[];\n};\n}");
});

test("strict, loose and catchall objects", () => {
  expect(z.toTypeScript(z.strictObject({ a: z.string() }))).toBe("{\n  a: string;\n}");
  expect(z.toTypeScript(z.looseObject({ a: z.string() }))).toBe("{\n  a: string;\n  [key: string]: unknown;\n}");
  expect(z.toTypeScript(z.object({ a: z.string() }).catchall(z.number()))).toBe(
    "{\n  a: string;\n  [key: string]: number;\n}"
  );
});

// ==================== io: defaults, transforms, pipes ====================

test("default is required in output and optional in input", () => {
  expect(z.toTypeScript(z.string().default("x"))).toBe("string");
  expect(z.toTypeScript(z.string().default("x"), { io: "output" })).toBe("string");
  expect(z.toTypeScript(z.string().default("x"), { io: "input" })).toBe("string | undefined");
  expect(z.toTypeScript(z.string().optional().default("x"))).toBe("string");
  expect(z.toTypeScript(z.string().prefault("x"), { io: "input" })).toBe("string | undefined");

  const obj = z.object({ a: z.string().default("x"), b: z.number().optional() });
  expect(z.toTypeScript(obj)).toBe("{\n  a: string;\n  b?: number | undefined;\n}");
  expect(z.toTypeScript(obj, { io: "input" })).toBe("{\n  a?: string | undefined;\n  b?: number | undefined;\n}");
});

test("transforms and pipes follow io", () => {
  expect(z.toTypeScript(z.string().transform(Number))).toBe("unknown");
  expect(z.toTypeScript(z.string().transform(Number), { io: "input" })).toBe("string");
  const piped = z.string().pipe(z.coerce.number());
  expect(z.toTypeScript(piped)).toBe("number");
  expect(z.toTypeScript(piped, { io: "input" })).toBe("string");
  // a transformed or caught key keeps its declared input requiredness
  const obj = z.object({ a: z.string().transform(Number), c: z.string().catch("x") });
  expect(z.toTypeScript(obj, { io: "input" })).toBe("{\n  a: string;\n  c: string;\n}");
});

test("other wrappers: nullable, nonoptional, catch, promise, success", () => {
  expect(z.toTypeScript(z.string().nullable())).toBe("string | null");
  expect(z.toTypeScript(z.string().nullish())).toBe("string | null | undefined");
  expect(z.toTypeScript(z.string().optional().optional())).toBe("string | undefined");
  expect(z.toTypeScript(z.string().optional().nonoptional())).toBe("string");
  expect(z.toTypeScript(z.number().catch(0))).toBe("number");
  expect(z.toTypeScript(z.promise(z.string()))).toBe("Promise<string>");
  expect(z.toTypeScript(z.promise(z.string()), { io: "input" })).toBe("string | Promise<string>");
  expect(z.toTypeScript(z.success(z.string()))).toBe("boolean");
  expect(z.toTypeScript(z.success(z.string()), { io: "input" })).toBe("string");
});

// ==================== arrays, tuples, records, maps, sets, readonly ====================

test("arrays parenthesize compound elements", () => {
  expect(z.toTypeScript(z.array(z.string().or(z.number())))).toBe("(string | number)[]");
  expect(z.toTypeScript(z.array(z.array(z.string())))).toBe("string[][]");
  expect(z.toTypeScript(z.array(z.string().readonly()))).toBe("string[]");
  expect(z.toTypeScript(z.array(z.array(z.string()).readonly()))).toBe("(readonly string[])[]");
  expect(z.toTypeScript(z.array(z.intersection(z.object({}), z.object({}))))).toBe("({} & {})[]");
});

test("tuples with optional items and rest", () => {
  expect(z.toTypeScript(z.tuple([z.string()], z.number()))).toBe("[string, ...number[]]");
  expect(z.toTypeScript(z.tuple([]))).toBe("[]");
  expect(z.toTypeScript(z.tuple([z.string(), z.number().optional()]))).toBe("[string, (number | undefined)?]");
  expect(z.toTypeScript(z.tuple([z.string().default("x")]))).toBe("[string]");
  expect(z.toTypeScript(z.tuple([z.string().default("x")]), { io: "input" })).toBe("[(string | undefined)?]");
  expect(z.toTypeScript(z.tuple([z.string()], z.string().or(z.null())))).toBe("[string, ...(string | null)[]]");
});

test("records, maps and sets", () => {
  expect(z.toTypeScript(z.record(z.string(), z.number()))).toBe("Record<string, number>");
  expect(z.toTypeScript(z.record(z.enum(["a", "b"]), z.boolean()))).toBe(`Record<"a" | "b", boolean>`);
  expect(z.toTypeScript(z.partialRecord(z.enum(["a"]), z.number()))).toBe(`Partial<Record<"a", number>>`);
  expect(z.toTypeScript(z.map(z.string(), z.date()))).toBe("Map<string, Date>");
  expect(z.toTypeScript(z.set(z.bigint()))).toBe("Set<bigint>");
});

test("readonly", () => {
  expect(z.toTypeScript(z.array(z.string()).readonly())).toBe("readonly string[]");
  expect(z.toTypeScript(z.tuple([z.string()]).readonly())).toBe("readonly [string]");
  expect(z.toTypeScript(z.object({ a: z.object({ b: z.string() }) }).readonly())).toBe(
    "{\n  readonly a: {\n    b: string;\n  };\n}"
  );
  expect(z.toTypeScript(z.map(z.string(), z.number()).readonly())).toBe("ReadonlyMap<string, number>");
  expect(z.toTypeScript(z.set(z.string()).readonly())).toBe("ReadonlySet<string>");
  expect(z.toTypeScript(z.record(z.string(), z.number()).readonly())).toBe("Readonly<Record<string, number>>");
  expect(z.toTypeScript(z.array(z.string()).optional().readonly())).toBe("readonly string[] | undefined");
  expect(z.toTypeScript(z.string().readonly())).toBe("string");
});

// ==================== unions and intersections ====================

test("unions flatten and intersections parenthesize unions", () => {
  expect(z.toTypeScript(z.union([z.string(), z.union([z.number(), z.string()]), z.never()]))).toBe("string | number");
  expect(z.toTypeScript(z.xor([z.string(), z.number()]))).toBe("string | number");
  const du = z.discriminatedUnion("k", [z.object({ k: z.literal("a") }), z.object({ k: z.literal("b") })]);
  expect(z.toTypeScript(du)).toBe(`{\n  k: "a";\n} | {\n  k: "b";\n}`);
  expect(z.toTypeScript(z.intersection(z.string().or(z.number()), z.string()))).toBe("(string | number) & string");
});

// ==================== recursive and lazy schemas become named aliases ====================

test("recursive getter schema gets an auto-named alias", () => {
  const Tree = z.object({
    value: z.number(),
    get children(): z.ZodArray<typeof Tree> {
      return z.array(Tree);
    },
  });
  expect(z.toTypeScript(Tree)).toBe("type T0 = {\n  value: number;\n  children: T0[];\n};\nT0");
  expect(z.toTypeScript(z.object({ root: Tree.optional(), other: Tree }))).toBe(
    "type T0 = {\n  value: number;\n  children: T0[];\n};\n{\n  root?: T0 | undefined;\n  other: T0;\n}"
  );
});

test("meta id names the alias and z.lazy recursion is supported", () => {
  const Node: z.ZodType = z.lazy(() => z.object({ next: Node.nullable() })).meta({ id: "Node" });
  expect(z.toTypeScript(Node)).toBe("type Node = {\n  next: Node | null;\n};\nNode");

  // invalid identifiers fall back to auto names
  const Bad: z.ZodType = z.lazy(() => z.array(Bad)).meta({ id: "not valid" });
  expect(z.toTypeScript(Bad)).toBe("type T0 = T0[];\nT0");

  // non-recursive lazy inlines and ignores the id
  expect(z.toTypeScript(z.lazy(() => z.string()).meta({ id: "S" }))).toBe("string");
});

test("mutually recursive schemas alias only the schema the cycle re-enters", () => {
  const A: z.ZodType = z.lazy(() => z.object({ b: B.optional() }));
  const B: z.ZodType = z.lazy(() => z.object({ a: A }));
  expect(z.toTypeScript(z.tuple([A, B]))).toBe(
    "type T0 = {\n  b?: {\n    a: T0;\n  } | undefined;\n};\n[T0, {\n  a: T0;\n}]"
  );
  expect(z.toTypeScript(B)).toBe("type T0 = {\n  a: {\n    b?: T0 | undefined;\n  };\n};\nT0");
});

test("user ids take precedence and auto names skip taken ones", () => {
  const X: z.ZodType = z.lazy(() => z.array(X));
  const Y: z.ZodType = z.lazy(() => z.set(Y)).meta({ id: "T0" });
  const Z: z.ZodType = z.lazy(() => z.array(Z)).meta({ id: "T0" });
  expect(z.toTypeScript(z.tuple([Y, X, Z]))).toBe("type T0 = Set<T0>;\ntype T1 = T1[];\ntype T2 = T2[];\n[T0, T1, T2]");
});

test("recursion respects io", () => {
  const Cat = z.object({
    name: z.string().default("x"),
    get sub() {
      return z.array(Cat).optional();
    },
  });
  expect(z.toTypeScript(Cat, { io: "input" })).toBe(
    "type T0 = {\n  name?: string | undefined;\n  sub?: T0[] | undefined;\n};\nT0"
  );
});

// ==================== determinism and parameter validation ====================

test("output is deterministic across calls", () => {
  const schema = z.object({ a: z.enum(["x", "y"]), b: z.tuple([z.string()], z.number()) });
  expect(z.toTypeScript(schema)).toBe(z.toTypeScript(schema));
});

test("invalid params throw", () => {
  for (const indent of [-1, 1.5, Number.NaN]) {
    expect(() => z.toTypeScript(z.string(), { indent })).toThrow("Invalid indent: expected a non-negative integer");
  }
  expect(() => z.toTypeScript(z.string(), { io: "both" as any })).toThrow('Invalid io: expected "input" or "output"');
});

// ==================== public API surface ====================

test("exported from classic, mini and core with typed params", async () => {
  const mini = await import("zod/v4/mini");
  const core = await import("zod/v4/core");
  expect(mini.toTypeScript(mini.optional(mini.string()))).toBe("string | undefined");
  expect(core.toTypeScript(z.boolean())).toBe("boolean");
  expectTypeOf(z.toTypeScript).returns.toEqualTypeOf<string>();
  expectTypeOf<z.ToTypeScriptParams>().toEqualTypeOf<{
    io?: "input" | "output";
    indent?: number;
    aliases?: "recursive" | "named";
    metadata?: z.core.$ZodRegistry<Record<string, any>>;
    comments?: boolean;
    unrepresentable?: "any" | "throw";
  }>();
});

// ==================== exactOptional: omittable without undefined ====================

test("exactOptional keys and tuple items omit undefined in both io modes", () => {
  const obj = z.object({ a: z.string().exactOptional(), b: z.string().optional().exactOptional() });
  for (const io of ["output", "input"] as const) {
    expect(z.toTypeScript(obj, { io })).toBe("{\n  a?: string;\n  b?: string | undefined;\n}");
  }
  expect(z.toTypeScript(z.tuple([z.number(), z.string().exactOptional()]))).toBe("[number, string?]");
  expect(z.toTypeScript(z.string().exactOptional())).toBe("string");
  expect(z.toTypeScript(z.string().exactOptional().nullable())).toBe("string | null");
});

// ==================== unrepresentable: "throw" reports where the schema sits ====================

test("unrepresentable throw messages carry the path", () => {
  const t = { unrepresentable: "throw" } as const;
  expect(() => z.toTypeScript(z.custom(), t)).toThrow(/^Custom types cannot be represented in TypeScript$/);
  expect(() => z.toTypeScript(z.object({ a: z.array(z.object({ "b-c": z.function() })) }), t)).toThrow(
    /^Function types cannot be represented in TypeScript \(at a\[\*\]\["b-c"\]\)$/
  );
  expect(() => z.toTypeScript(z.tuple([z.string(), z.instanceof(Date)]), t)).toThrow(
    "Custom types cannot be represented in TypeScript (at [1])"
  );
  expect(() => z.toTypeScript(z.record(z.string(), z.map(z.custom(), z.string())), t)).toThrow(
    "Custom types cannot be represented in TypeScript (at [*]<key>)"
  );
  expect(() => z.toTypeScript(z.object({}).catchall(z.custom()), t)).toThrow(
    "Custom types cannot be represented in TypeScript (at [*])"
  );
  // unions and wrappers add no path segment
  expect(() => z.toTypeScript(z.object({ u: z.union([z.string(), z.custom()]).optional() }), t)).toThrow(
    "Custom types cannot be represented in TypeScript (at u)"
  );
  expect(z.toTypeScript(z.object({ a: z.custom() }), { unrepresentable: "any" })).toBe("{\n  a: unknown;\n}");
});

test("transforms only throw on the side of the pipe that is rendered", () => {
  const t = { unrepresentable: "throw" } as const;
  const s = z.object({ n: z.string().transform(Number) });
  expect(z.toTypeScript(s, { ...t, io: "input" })).toBe("{\n  n: string;\n}");
  expect(() => z.toTypeScript(s, t)).toThrow(/^Transforms cannot be represented in TypeScript \(at n\)$/);
  const pre = z.preprocess((v) => v, z.number());
  expect(z.toTypeScript(pre, t)).toBe("number");
  expect(z.toTypeScript(pre, { ...t, io: "input" })).toBe("unknown");
  const codec = z.codec(z.string(), z.number(), { decode: Number, encode: String });
  expect(z.toTypeScript(codec, t)).toBe("number");
  expect(z.toTypeScript(codec, { ...t, io: "input" })).toBe("string");
});

// ==================== aliases: "named" hoists schemas with an id ====================

test("named aliases hoist id-carrying schemas in first-encounter order", () => {
  const Address = z.object({ city: z.string() }).meta({ id: "Address" });
  const Tags = z.array(z.string()).meta({ id: "Tags" });
  const User = z.object({ home: Address, work: Address.optional(), tags: Tags }).meta({ id: "User" });
  expect(z.toTypeScript(z.object({ user: User }), { aliases: "named" })).toBe(
    "type User = {\n  home: Address;\n  work?: Address | undefined;\n  tags: Tags;\n};\ntype Address = {\n  city: string;\n};\ntype Tags = string[];\n{\n  user: User;\n}"
  );
  expect(z.toTypeScript(Tags, { aliases: "named" })).toBe("type Tags = string[];\nTags");
  expect(z.toTypeScript(Tags, { aliases: "recursive" })).toBe("string[]");
  expect(z.toTypeScript(Tags)).toBe("string[]");
});

test("named aliases: ids are not inherited by clones and readonly uses inline", () => {
  const Base = z.string().meta({ id: "Base" });
  expect(z.toTypeScript(z.object({ a: Base.min(1), b: Base.describe("x"), c: Base.optional() }), { aliases: "named" })).toBe(
    "type Base = string;\n{\n  a: string;\n  b: string;\n  c?: Base | undefined;\n}"
  );
  const Point = z.object({ x: z.number() }).meta({ id: "Point" });
  expect(z.toTypeScript(z.object({ a: Point.readonly(), b: Point }), { aliases: "named" })).toBe(
    "type Point = {\n  x: number;\n};\n{\n  a: {\n    readonly x: number;\n  };\n  b: Point;\n}"
  );
});

test("named aliases claim their ids before auto names are assigned", () => {
  const X: z.ZodType = z.lazy(() => z.array(X));
  const Y = z.string().meta({ id: "T0" });
  expect(z.toTypeScript(z.tuple([X, Y]), { aliases: "named" })).toBe("type T1 = T1[];\ntype T0 = string;\n[T1, T0]");
  const Node: z.ZodType = z.lazy(() => z.object({ next: Node.optional() })).meta({ id: "LinkedNode" });
  expect(z.toTypeScript(Node, { aliases: "named" })).toBe(
    "type LinkedNode = {\n  next?: LinkedNode | undefined;\n};\nLinkedNode"
  );
});

test("named aliases reject duplicate and invalid ids", () => {
  const dup = z.object({ a: z.string().meta({ id: "Dup" }), b: z.number().meta({ id: "Dup" }) });
  expect(() => z.toTypeScript(dup, { aliases: "named" })).toThrow(
    'Duplicate schema id "Dup" detected during TypeScript generation'
  );
  expect(z.toTypeScript(dup)).toBe("{\n  a: string;\n  b: number;\n}");
  for (const id of ["my id", "string", "1st"]) {
    expect(() => z.toTypeScript(z.number().meta({ id }), { aliases: "named" })).toThrow(
      `Schema id ${JSON.stringify(id)} is not a valid TypeScript identifier`
    );
  }
  // recursive mode falls back to an auto name for a reserved id
  const R: z.ZodType = z.lazy(() => z.set(R)).meta({ id: "string" });
  expect(z.toTypeScript(R)).toBe("type T0 = Set<T0>;\nT0");
});

test("metadata option replaces the global registry for ids and comments", () => {
  const reg = z.registry<{ id?: string; description?: string }>();
  const Inner = z.object({ v: z.number().describe("global doc") }).meta({ id: "GlobalInner" });
  reg.add(Inner, { id: "LocalInner", description: "local doc" });
  const Outer = z.object({ inner: Inner });
  expect(z.toTypeScript(Outer, { aliases: "named", metadata: reg, comments: true })).toBe(
    "/** local doc */\ntype LocalInner = {\n  v: number;\n};\n{\n  inner: LocalInner;\n}"
  );
  const Rec: z.ZodType = z.lazy(() => z.array(Rec));
  reg.add(Rec, { id: "Rec" });
  expect(z.toTypeScript(Rec, { metadata: reg })).toBe("type Rec = Rec[];\nRec");
  expect(z.toTypeScript(Rec)).toBe("type T0 = T0[];\nT0");
});

// ==================== comments: JSDoc from description and deprecated ====================

test("comments render member JSDoc following metadata inheritance", () => {
  const s = z.object({
    a: z.string().describe("The a"),
    b: z.number().meta({ description: "line1\n\nline2", deprecated: true }),
    c: z.boolean().meta({ deprecated: true }),
    d: z.string().describe("on inner").optional(),
    e: z.string().optional().describe("on wrapper"),
    f: z.string().describe("kept by checks").min(1),
    g: z.string().describe("ends */ here"),
    h: z.string().describe(""),
    n: z.object({ x: z.string().describe("nested") }).readonly(),
  });
  expect(z.toTypeScript(s, { comments: true })).toBe(
    [
      "{",
      "  /** The a */",
      "  a: string;",
      "  /**",
      "   * line1",
      "   *",
      "   * line2",
      "   * @deprecated",
      "   */",
      "  b: number;",
      "  /** @deprecated */",
      "  c: boolean;",
      "  d?: string | undefined;",
      "  /** on wrapper */",
      "  e?: string | undefined;",
      "  /** kept by checks */",
      "  f: string;",
      "  /** ends *\\/ here */",
      "  g: string;",
      "  h: string;",
      "  n: {",
      "    /** nested */",
      "    readonly x: string;",
      "  };",
      "}",
    ].join("\n")
  );
  expect(z.toTypeScript(s)).not.toContain("/**");
  expect(z.toTypeScript(s, { comments: false })).not.toContain("/**");
});

test("comments move to the alias declaration instead of repeating on members", () => {
  const Tree = z
    .object({
      get kids(): z.ZodArray<typeof Tree> {
        return z.array(Tree);
      },
    })
    .meta({ id: "Tree", description: "a tree" });
  const s = z.object({ root: Tree, maybe: Tree.optional().describe("optional tree") });
  expect(z.toTypeScript(s, { comments: true })).toBe(
    "/** a tree */\ntype Tree = {\n  kids: Tree[];\n};\n{\n  root: Tree;\n  /** optional tree */\n  maybe?: Tree | undefined;\n}"
  );
  expect(z.toTypeScript(s, { comments: true, aliases: "named" })).toBe(z.toTypeScript(s, { comments: true }));
});

test("invalid aliases and unrepresentable options throw", () => {
  expect(() => z.toTypeScript(z.string(), { aliases: "all" as any })).toThrow(
    'Invalid aliases: expected "recursive" or "named"'
  );
  expect(() => z.toTypeScript(z.string(), { unrepresentable: "never" as any })).toThrow(
    'Invalid unrepresentable: expected "any" or "throw"'
  );
});

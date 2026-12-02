/**
 * `z.delimited(item, params?)` is a codec from a delimited string to an array: decode splits on `separator` (default `","`), trims each piece (default `trim: true`), rejects empty pieces unless `allowEmpty: true`, and runs every piece through `item` with its index prepended to issue paths; encode runs each element backwards through `item` and joins with the separator verbatim. Also exposed from `zod/mini` as `delimited` / `ZodMiniDelimited`.
 */
import { expect, expectTypeOf, test } from "vitest";
import * as zm from "zod/mini";
import * as z from "zod/v4";

// decoding: defaults (separator ",", trim on)

test("splits on comma and trims pieces by default", () => {
  const schema = z.delimited(z.string());
  expect(schema.parse("a,b,c")).toEqual(["a", "b", "c"]);
  expect(schema.parse("a, b ,c")).toEqual(["a", "b", "c"]);
  expect(schema.parse("  single  ")).toEqual(["single"]);
  expect(schema).toBeInstanceOf(z.ZodDelimited);
  expect(schema.element).toBeInstanceOf(z.ZodString);
});

test("trim: false keeps surrounding whitespace", () => {
  expect(z.delimited(z.string(), { trim: false }).parse("a, b ,c")).toEqual(["a", " b ", "c"]);
});

test("custom separator and per-item transforms", () => {
  expect(z.delimited(z.coerce.number(), { separator: ";" }).parse("1;2")).toEqual([1, 2]);
  expect(z.delimited(z.string(), { separator: " | " }).parse("a | b|c")).toEqual(["a", "b|c"]);
  expect(z.delimited(z.string().toUpperCase()).parse("a,b")).toEqual(["A", "B"]);
});

test("empty separator throws at construction", () => {
  expect(() => z.delimited(z.string(), { separator: "" })).toThrow(
    "z.delimited() separator must be a non-empty string"
  );
});

// static types

test("input is string, output is an array of the item output", () => {
  const schema = z.delimited(z.coerce.number());
  expectTypeOf<z.input<typeof schema>>().toEqualTypeOf<string>();
  expectTypeOf<z.output<typeof schema>>().toEqualTypeOf<number[]>();
  expectTypeOf(schema.element).toEqualTypeOf<z.ZodCoercedNumber<unknown>>();
  expect(schema.parse("4")).toEqual([4]);
});

// empty input and empty pieces

test("empty input decodes to an empty array", () => {
  expect(z.delimited(z.string()).parse("")).toEqual([]);
  expect(z.delimited(z.string()).parse("   ")).toEqual([]);
  expect(z.delimited(z.string(), { trim: false }).parse("")).toEqual([]);
  expect(z.delimited(z.string(), { trim: false }).safeParse(" ").success).toBe(true);
});

test("empty pieces are rejected with too_small at their index by default", () => {
  const schema = z.delimited(z.string());
  const middle = schema.safeParse("a,,b");
  expect(middle.success).toBe(false);
  expect(middle.error!.issues).toEqual([
    {
      code: "too_small",
      origin: "string",
      minimum: 1,
      inclusive: true,
      path: [1],
      message: "Too small: expected string to have >=1 characters",
    },
  ]);
  expect(schema.safeParse("a,").error!.issues.map((i) => [i.code, i.path])).toEqual([["too_small", [1]]]);
  expect(schema.safeParse(",a, ").error!.issues.map((i) => i.path)).toEqual([[0], [2]]);
});

test("allowEmpty: true passes empty pieces to the item", () => {
  expect(z.delimited(z.string(), { allowEmpty: true }).parse("a,,b, ")).toEqual(["a", "", "b", ""]);
  const strict = z.delimited(z.string().min(1, "need a value"), { allowEmpty: true }).safeParse("a,");
  expect(strict.error!.issues.map((i) => [i.message, i.path])).toEqual([["need a value", [1]]]);
});

// item failures

test("item failures are reported at the element index", () => {
  const schema = z.delimited(z.coerce.number().int());
  const result = schema.safeParse("1,x,3");
  expect(result.success).toBe(false);
  expect(result.error!.issues).toHaveLength(1);
  expect(result.error!.issues[0]).toMatchObject({ code: "invalid_type", expected: "number", path: [1] });

  const many = schema.safeParse("1.5,2,y");
  expect(many.error!.issues.map((i) => [i.code, i.path])).toEqual([
    ["invalid_type", [0]],
    ["invalid_type", [2]],
  ]);
});

test("paths nest under an enclosing object key", () => {
  const schema = z.object({ tags: z.delimited(z.enum(["a", "b"])) });
  expect(schema.parse({ tags: "a, b" })).toEqual({ tags: ["a", "b"] });
  expect(schema.safeParse({ tags: "a,c" }).error!.issues[0]!.path).toEqual(["tags", 1]);
  expect(schema.safeParse({ tags: "a," }).error!.issues[0]!.path).toEqual(["tags", 1]);
});

// non-string input

test.each([[["a"]], [5], [null], [undefined]])("non-string input %j fails with invalid_type at the root", (input) => {
  const result = z.delimited(z.string()).safeParse(input);
  expect(result.success).toBe(false);
  expect(result.error!.issues).toHaveLength(1);
  expect(result.error!.issues[0]).toMatchObject({ code: "invalid_type", expected: "string", path: [] });
});

test("custom error applies to invalid_type and empty-piece issues", () => {
  const schema = z.delimited(z.string(), { error: "bad list" });
  expect(schema.safeParse(5).error!.issues[0]!.message).toBe("bad list");
  expect(schema.safeParse("a,,b").error!.issues[0]!.message).toBe("bad list");
  expect(z.delimited(z.string(), "bad list").safeParse(5).error!.issues[0]!.message).toBe("bad list");
});

// encoding

test("encode runs items backwards and joins with the separator verbatim", () => {
  expect(z.delimited(z.coerce.number()).encode([1, 2])).toBe("1,2");
  expect(z.delimited(z.string(), { separator: "; " }).encode(["a", "b"])).toBe("a; b");
  expect(z.delimited(z.string()).encode([])).toBe("");

  const isoDate = z.codec(z.iso.date(), z.date(), {
    decode: (s) => new Date(s),
    encode: (d) => d.toISOString().slice(0, 10),
  });
  const dates = z.delimited(isoDate);
  const decoded = dates.decode("2024-01-02, 2024-03-04");
  expect(decoded.map((d) => d.toISOString())).toEqual(["2024-01-02T00:00:00.000Z", "2024-03-04T00:00:00.000Z"]);
  expect(dates.encode(decoded)).toBe("2024-01-02,2024-03-04");
});

test("encode validates elements and reports their index", () => {
  const schema = z.delimited(z.string().min(2));
  const result = schema.safeEncode(["ab", "c"]);
  expect(result.success).toBe(false);
  expect(result.error!.issues.map((i) => [i.code, i.path])).toEqual([["too_small", [1]]]);
  expect(schema.safeEncode("ab" as any).error!.issues[0]).toMatchObject({ code: "invalid_type", expected: "array" });
});

// array checks

test("array checks apply to the decoded array", () => {
  const schema = z.delimited(z.string()).max(2);
  expect(schema).toBeInstanceOf(z.ZodDelimited);
  const result = schema.safeParse("a,b,c");
  expect(result.error!.issues[0]).toMatchObject({ code: "too_big", origin: "array", maximum: 2, path: [] });
  expect(schema.parse("a,b")).toEqual(["a", "b"]);

  expect(z.delimited(z.string()).min(2).safeParse("a").error!.issues[0]).toMatchObject({
    code: "too_small",
    origin: "array",
  });
  expect(z.delimited(z.string()).nonempty().safeParse("").error!.issues[0]).toMatchObject({
    code: "too_small",
    origin: "array",
    minimum: 1,
  });
  expect(z.delimited(z.string()).length(2).safeParse("a,b,c").success).toBe(false);
  expect(z.delimited(z.string()).length(2).parse("a,b")).toEqual(["a", "b"]);
});

test("array checks also apply to the array being encoded", () => {
  const schema = z.delimited(z.string()).max(1);
  expect(schema.safeEncode(["a", "b"]).error!.issues[0]).toMatchObject({ code: "too_big", origin: "array" });
  expect(schema.encode(["a"])).toBe("a");
});

// async items

test("async item schemas work with parseAsync and throw on sync parse", async () => {
  const item = z.string().refine(async (v) => v !== "bad", "no bad");
  const schema = z.delimited(item);
  await expect(schema.parseAsync("a,b")).resolves.toEqual(["a", "b"]);
  const result = await schema.safeParseAsync("a,bad,bad");
  expect(result.error!.issues.map((i) => [i.message, i.path])).toEqual([
    ["no bad", [1]],
    ["no bad", [2]],
  ]);
  expect(() => schema.parse("a,b")).toThrow(z.core.$ZodAsyncError);
  await expect(schema.encodeAsync(["a", "b"])).resolves.toBe("a,b");
});

// JSON Schema

test("toJSONSchema emits a string for input and an item array for output", () => {
  const schema = z.delimited(z.number()).max(3);
  expect(z.toJSONSchema(schema, { io: "input" })).toEqual({
    $schema: "https://json-schema.org/draft/2020-12/schema",
    type: "string",
  });
  expect(z.toJSONSchema(schema)).toEqual({
    $schema: "https://json-schema.org/draft/2020-12/schema",
    type: "array",
    items: { type: "number" },
    maxItems: 3,
  });
  expect(schema.toJSONSchema({ io: "input" })).toMatchObject({ type: "string" });
});

// zod/mini

test("zod/mini exposes delimited with the same behavior", () => {
  const schema = zm.delimited(zm.coerce.number(), { separator: ";" });
  expect(schema).toBeInstanceOf(zm.ZodMiniDelimited);
  expectTypeOf<zm.output<typeof schema>>().toEqualTypeOf<number[]>();
  expect(zm.parse(schema, "1; 2")).toEqual([1, 2]);
  expect(zm.encode(schema, [1, 2])).toBe("1;2");
  expect(zm.safeParse(schema, "1;;x").error!.issues.map((i) => [i.code, i.path])).toEqual([["too_small", [1]]]);
  expect(zm.parse(schema.check(zm.maxLength(1)), "1")).toEqual([1]);
});

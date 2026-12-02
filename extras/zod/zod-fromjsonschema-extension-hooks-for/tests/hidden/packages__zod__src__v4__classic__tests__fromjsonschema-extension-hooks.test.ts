/**
 * `z.fromJSONSchema` extension hooks: `formats` maps a string `format` name to a handler that builds the base string schema (overriding built-ins, with minLength/maxLength/pattern still layered on top), and `keywords` maps a JSON keyword to a handler that receives the fully converted sub-schema, the keyword value and the JSON sub-schema, and returns the replacement schema. Handled keywords are not copied into metadata; invalid handler results raise a `TypeError`.
 */
import { expect, expectTypeOf, test, vi } from "vitest";
import * as z from "zod/v4";

const lower = () => z.string().lowercase();

// ---- formats: custom format handlers ----

test("custom format handler builds the string schema", () => {
  const schema = z.fromJSONSchema({ type: "string", format: "lower" }, { formats: { lower } });
  expect(schema.safeParse("abc").success).toBe(true);
  expect(schema.safeParse("ABC").success).toBe(false);
  expect(schema.safeParse(1).success).toBe(false);
});

test("format handler receives the JSON sub-schema and only runs for string types", () => {
  const handler = vi.fn((_js: z.core.JSONSchema.JSONSchema) => z.string().startsWith("+"));
  const json = {
    type: "object",
    properties: { phone: { type: "string", format: "phone" }, n: { type: "number", format: "phone" } },
  } as const;
  const schema = z.fromJSONSchema(json, { formats: { phone: handler } });
  expect(handler).toHaveBeenCalledTimes(1);
  expect(handler.mock.calls[0]![0]).toEqual({ type: "string", format: "phone" });
  expect(schema.safeParse({ phone: "+123", n: 1 }).success).toBe(true);
  expect(schema.safeParse({ phone: "123" }).success).toBe(false);
});

test("format handler applies to the string branch of a type array", () => {
  const schema = z.fromJSONSchema({ type: ["string", "null"], format: "lower" }, { formats: { lower } });
  expect(schema.safeParse(null).success).toBe(true);
  expect(schema.safeParse("abc").success).toBe(true);
  expect(schema.safeParse("ABC").success).toBe(false);
});

// ---- formats: built-in override and defaults ----

test("handler for a built-in format replaces the built-in mapping", () => {
  const email = () => z.string().endsWith("@corp");
  const schema = z.fromJSONSchema({ type: "string", format: "email" }, { formats: { email } });
  expect(schema.safeParse("x@corp").success).toBe(true);
  expect(schema.safeParse("x@example.com").success).toBe(false);
});

test("without handlers built-in formats apply and unknown formats are ignored", () => {
  const email = z.fromJSONSchema({ type: "string", format: "email" }, { formats: { other: lower } });
  expect(email.safeParse("x@example.com").success).toBe(true);
  expect(email.safeParse("nope").success).toBe(false);
  const unknown = z.fromJSONSchema({ type: "string", format: "phone" }, { formats: {} });
  expect(unknown.safeParse("anything").success).toBe(true);
});

test("inherited object keys are not treated as handlers", () => {
  const json = { type: "string", format: "toString", constructor: 1 } as any;
  const schema = z.fromJSONSchema(json, { formats: {}, keywords: {} });
  expect(schema.parse("x")).toBe("x");
});

// ---- formats: string constraints layered on top ----

test("minLength, maxLength and pattern apply on top of the format handler", () => {
  const schema = z.fromJSONSchema(
    { type: "string", format: "lower", minLength: 2, maxLength: 4, pattern: "^[A-Za-z]" },
    { formats: { lower: () => z.string().lowercase() } }
  );
  expect(schema.safeParse("abc").success).toBe(true);
  expect(schema.safeParse("ABC").success).toBe(false);
  expect(schema.safeParse("a").success).toBe(false);
  expect(schema.safeParse("abcde").success).toBe(false);
  expect(schema.safeParse("1bc").success).toBe(false);
});

// ---- keywords: handler invocation and result replacement ----

test("keyword handler receives converted schema, value and JSON sub-schema and its result replaces the schema", () => {
  const json = { type: "string", "x-trim": true } as const;
  let seen: unknown[] = [];
  const schema = z.fromJSONSchema(json, {
    keywords: {
      "x-trim": (zodSchema, value, jsonSchema) => {
        seen = [zodSchema.parse("a"), value, jsonSchema];
        return z.preprocess((v) => (typeof v === "string" ? v.trim() : v), zodSchema);
      },
    },
  });
  expect(seen).toEqual(["a", true, json]);
  expect(schema.parse("  hi ")).toBe("hi");
});

test("keyword handlers run after description, default and meta are applied", () => {
  const registry = z.registry<Record<string, unknown>>();
  let inner: z.ZodType | undefined;
  const schema = z.fromJSONSchema(
    { type: "string", description: "desc", default: "d", "x-other": 1, "x-hook": true },
    {
      registry,
      keywords: {
        "x-hook": (s) => {
          inner = s;
          return s;
        },
      },
    }
  );
  expect(inner!.description).toBe("desc");
  expect(inner!.parse(undefined)).toBe("d");
  expect(registry.get(inner!)).toEqual({ "x-other": 1 });
  expect(schema).toBe(inner);
});

test("keyword handlers run in the order keywords appear in the JSON object", () => {
  const order: string[] = [];
  const track = (name: string) => (s: z.ZodType) => {
    order.push(name);
    return s;
  };
  const keywords = { "x-a": track("a"), "x-b": track("b") };
  z.fromJSONSchema({ "x-b": 1, type: "string", "x-a": 1 }, { keywords });
  expect(order).toEqual(["b", "a"]);
  order.length = 0;
  z.fromJSONSchema({ "x-a": 1, "x-b": 1 }, { keywords });
  expect(order).toEqual(["a", "b"]);
});

test("keyword handler can implement a recognized-but-unsupported keyword", () => {
  const schema = z.fromJSONSchema(
    { type: "array", items: { type: "number" }, uniqueItems: true },
    {
      keywords: {
        uniqueItems: (s, value) =>
          value === true ? s.refine((a) => new Set(a as unknown[]).size === (a as unknown[]).length) : s,
      },
    }
  );
  expect(schema.safeParse([1, 2]).success).toBe(true);
  expect(schema.safeParse([1, 1]).success).toBe(false);
});

// ---- keywords: recursion and $ref caching ----

test("keyword handlers apply in nested properties, items and $ref targets", () => {
  const upper = vi.fn((s: z.ZodType) => s.refine((v) => typeof v !== "string" || v === v.toUpperCase()));
  const schema = z.fromJSONSchema(
    {
      type: "object",
      properties: {
        a: { type: "string", "x-upper": true },
        list: { type: "array", items: { type: "string", "x-upper": true } },
        r1: { $ref: "#/$defs/Code" },
        r2: { $ref: "#/$defs/Code" },
      },
      $defs: { Code: { type: "string", "x-upper": true } },
    },
    { keywords: { "x-upper": upper } }
  );
  expect(upper).toHaveBeenCalledTimes(3);
  expect(schema.safeParse({ a: "A", list: ["B"], r1: "C", r2: "D" }).success).toBe(true);
  for (const bad of [{ a: "a" }, { list: ["b"] }, { r1: "c" }, { r2: "d" }]) {
    expect(schema.safeParse(bad).success).toBe(false);
  }
});

test("keyword handler result is used for recursive $ref definitions", () => {
  const seen = vi.fn((s: z.ZodType) => s.refine((v) => !(v && typeof v === "object" && "bad" in v)));
  const schema = z.fromJSONSchema(
    {
      $ref: "#/$defs/Node",
      $defs: { Node: { type: "object", "x-check": true, properties: { child: { $ref: "#/$defs/Node" } } } },
    },
    { keywords: { "x-check": seen } }
  );
  expect(seen).toHaveBeenCalledTimes(1);
  expect(schema.safeParse({ child: { child: {} } }).success).toBe(true);
  expect(schema.safeParse({ child: { child: { bad: 1 } } }).success).toBe(false);
});

// ---- keywords: errors ----

test("errors thrown by handlers propagate unchanged", () => {
  const err = new RangeError("boom");
  expect(() =>
    z.fromJSONSchema(
      { type: "object", properties: { a: { type: "string", "x-foo": 1 } } },
      {
        keywords: {
          "x-foo": () => {
            throw err;
          },
        },
      }
    )
  ).toThrow(err);
  expect(() =>
    z.fromJSONSchema(
      { type: "string", format: "f" },
      {
        formats: {
          f: () => {
            throw err;
          },
        },
      }
    )
  ).toThrow(err);
});

test.each([undefined, null, "str", {}, { _zod: {} }])("keyword handler returning %j throws TypeError", (bad) => {
  const run = () => z.fromJSONSchema({ type: "string", "x-foo": 1 }, { keywords: { "x-foo": () => bad as any } });
  expect(run).toThrow(TypeError);
  expect(run).toThrow('keyword handler for "x-foo" must return a Zod schema');
});

test("format handler returning a non-Zod value throws TypeError", () => {
  const run = () => z.fromJSONSchema({ type: "string", format: "phone" }, { formats: { phone: () => "nope" as any } });
  expect(run).toThrow(TypeError);
  expect(run).toThrow('format handler for "phone" must return a Zod schema');
});

// ---- keywords: metadata copying ----

test("handled keywords are not copied into metadata while unhandled unknown keys still are", () => {
  const registry = z.registry<Record<string, unknown>>();
  const schema = z.fromJSONSchema(
    { type: "string", "x-handled": 1, "x-kept": 2 },
    { registry, keywords: { "x-handled": (s) => s } }
  );
  expect(registry.get(schema)).toEqual({ "x-kept": 2 });
  const noHandlers = z.fromJSONSchema({ type: "string", "x-handled": 1 }, { registry });
  expect(registry.get(noHandlers)).toEqual({ "x-handled": 1 });
});

// ---- public types ----

test("public types are exported and the result is a ZodType", () => {
  const formats: Record<string, z.FormatHandler> = { lower: () => z.string().lowercase() };
  const keywords: Record<string, z.KeywordHandler> = { "x-a": (s) => s.optional() };
  const params: z.FromJSONSchemaParams = { formats, keywords };
  const schema = z.fromJSONSchema({ type: "string", format: "lower", "x-a": 1 }, params);
  expectTypeOf(schema).toEqualTypeOf<z.ZodType>();
  expectTypeOf<Parameters<z.KeywordHandler>>().toEqualTypeOf<[z.ZodType, unknown, z.core.JSONSchema.JSONSchema]>();
  expectTypeOf<ReturnType<z.FormatHandler>>().toEqualTypeOf<z.ZodType>();
  expect(schema.parse(undefined)).toBe(undefined);
  expect(schema.safeParse("ABC").success).toBe(false);
});

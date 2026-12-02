# `z.fromJSONSchema`: extension hooks for custom formats and keywords

## Background

`z.fromJSONSchema()` converts a JSON Schema into a Zod schema, but users can't extend it. Custom string `format` values (for example `"phone"`) are ignored. Vendor keywords (`x-*`) are only copied into metadata. Keywords the converter recognizes but doesn't enforce, such as `uniqueItems`, have no effect. Users need a way to plug in their own handling for string formats and arbitrary keywords during conversion, while keeping the existing behaviour when no handlers are given.

## Requirements

1. `z.fromJSONSchema(schema, params?)` must accept two new optional properties on `params`: `formats?: Record<string, FormatHandler>` and `keywords?: Record<string, KeywordHandler>`. The existing `defaultTarget` and `registry` options keep working as before.
2. Handler lookup must use only the **own** properties of the `formats` / `keywords` objects. Inherited names (for example `"toString"` or `"constructor"`) must never be treated as handlers. Empty objects (`{}`) must behave exactly like omitting the option.

### Formats

3. A format handler is called as `handler(jsonSubSchema)` when a (sub-)schema is converted as a string type and its `format` is a string that has a handler. It receives the JSON sub-schema object containing that `format`. Its return value becomes the base string schema, **replacing** any built-in mapping for that format name (for example, a handler for `"email"` replaces the built-in email validation).
4. Format handlers run only for the string type. A non-string sub-schema with the same `format` (for example `{ type: "number", format: "phone" }`) must not call the handler. When `type` is an array that includes `"string"` (for example `["string", "null"]`), the handler applies to the string branch.
5. `minLength`, `maxLength` and `pattern` on the same sub-schema must still be enforced on top of the schema the format handler returns. `pattern` keeps its existing unanchored semantics.
6. Formats with no handler behave as today: built-in formats map to their built-in validators, and unknown formats are ignored.

### Keywords

7. For every converted JSON (sub-)schema object, and for each own key of that object that has a keyword handler, the handler is called as `handler(zodSchema, value, jsonSubSchema)`:
   - `zodSchema` is the fully converted Zod schema for that sub-schema, with description, default and metadata (registry entry) already applied.
   - `value` is the keyword's value.
   - `jsonSubSchema` is the JSON object containing the keyword.

   The handler's return value replaces the converted schema for that sub-schema.
8. When several handled keywords appear on one sub-schema, their handlers run in the order the keys appear in the JSON object. Each handler receives the previous handler's result.
9. Keyword handlers apply at every nesting level: root, `properties`, `items`, `$ref` targets and so on. They also apply to schemas with no `type`. A handler may target any key, including recognized keywords like `uniqueItems`.
10. A `$ref` definition is converted once and reused. A keyword handler inside a referenced definition runs once per definition, not once per reference, and every reference (including recursive self-references) uses the handler's result.
11. Keys that have a keyword handler must **not** be copied into the schema's metadata. Unknown keys that have no handler must still be copied into metadata as today.

### Errors

12. If a format or keyword handler returns anything that is not a Zod schema (an instance of `ZodType`), for example `undefined`, `null`, a string, `{}` or `{ _zod: {} }`, the conversion must throw a `TypeError` with this exact message:
    - `format handler for "<format name>" must return a Zod schema`
    - `keyword handler for "<keyword>" must return a Zod schema`
13. Errors thrown inside a handler must propagate to the caller of `z.fromJSONSchema` unchanged: same error object, not wrapped.

### Types

14. The return type of `z.fromJSONSchema` remains `ZodType`.
15. `FromJSONSchemaParams`, `FormatHandler` and `KeywordHandler` must be exported as types from the classic `zod` / `zod/v4` entry, so `z.FromJSONSchemaParams`, `z.FormatHandler` and `z.KeywordHandler` work.

## Interface

```ts
export type FormatHandler = (jsonSchema: JSONSchema.JSONSchema) => ZodType;

export type KeywordHandler = (
  zodSchema: ZodType,
  value: unknown,
  jsonSchema: JSONSchema.JSONSchema
) => ZodType;

export interface FromJSONSchemaParams {
  defaultTarget?: "draft-2020-12" | "draft-7" | "draft-4" | "openapi-3.0";
  registry?: $ZodRegistry<any>;
  formats?: Record<string, FormatHandler>;
  keywords?: Record<string, KeywordHandler>;
}

export function fromJSONSchema(
  schema: JSONSchema.JSONSchema | boolean,
  params?: FromJSONSchemaParams
): ZodType;
```

(`JSONSchema` here is `z.core.JSONSchema`.)

## Examples

These examples are illustrative.

```ts
const s = z.fromJSONSchema(
  { type: "string", format: "lower", minLength: 2 },
  { formats: { lower: () => z.string().lowercase() } }
);
s.safeParse("abc").success; // true
s.safeParse("ABC").success; // false (handler)
s.safeParse("a").success;   // false (minLength still applied)
```

```ts
const arr = z.fromJSONSchema(
  { type: "array", items: { type: "number" }, uniqueItems: true },
  {
    keywords: {
      uniqueItems: (s, v) =>
        v === true ? s.refine((a: any) => new Set(a).size === a.length) : s,
    },
  }
);
arr.safeParse([1, 2]).success; // true
arr.safeParse([1, 1]).success; // false
```

```ts
const reg = z.registry<Record<string, unknown>>();
const t = z.fromJSONSchema(
  { type: "string", "x-handled": 1, "x-kept": 2 },
  { registry: reg, keywords: { "x-handled": (s) => s } }
);
reg.get(t); // { "x-kept": 2 }
```

```ts
z.fromJSONSchema(
  { type: "string", "x-foo": 1 },
  { keywords: { "x-foo": () => null as any } }
);
// throws TypeError: keyword handler for "x-foo" must return a Zod schema
```

## Constraints

- Keep existing behaviour and the public API backward compatible. Without `formats` / `keywords`, conversion results must be identical to today's.
- Do not add dependencies.
- Do not modify existing tests. Add tests covering the new behaviour.

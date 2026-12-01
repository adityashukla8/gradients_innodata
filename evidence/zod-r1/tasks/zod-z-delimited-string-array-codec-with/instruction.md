# Add `z.delimited()`: a codec from a delimited string to a typed array

## Background

Query strings, env vars, CSV-ish headers and CLI flags often carry lists as a single delimited string (`"a, b, c"`, `"1;2;3"`). Today users write a hand-rolled `z.codec(z.string(), z.array(...))` with split/trim/join logic and lose good error paths. Zod should ship a built-in bidirectional codec that splits a string into items, validates each item with a given schema (reporting issues at the item's index), and joins them back on encode. It must be available from both `zod` (classic) and `zod/mini`.

## Requirements

1. Classic must export `z.delimited(element, params?)` returning an instance of a new exported class `z.ZodDelimited`. `zod/mini` must export `delimited(element, params?)` returning an instance of a new exported class `ZodMiniDelimited`. Both are codecs (string in, array out) and must work with `parse`/`safeParse`/`decode`/`encode`/`safeEncode` and their async variants in the usual way.
2. `params` may be a string (used as a custom error message) or an object with: `separator?: string` (default `","`), `trim?: boolean` (default `true`), `allowEmpty?: boolean` (default `false`), plus the standard `error` customization option.
3. If `separator` is the empty string, construction must throw an `Error` with message exactly `z.delimited() separator must be a non-empty string`.
4. Static types: `z.input` of the schema is `string`; `z.output` is `Array<z.output<element>>`. The classic instance must expose `.element`, typed as and equal to the element schema passed in.
5. Decoding:
   - Non-string input fails with a single `invalid_type` issue (`expected: "string"`) at path `[]`.
   - If the input (after trimming the whole string, when `trim` is on) is `""`, the result is `[]`.
   - Otherwise the string is split on the separator (literal string match). When `trim` is true each piece has surrounding whitespace removed; when false pieces are kept verbatim (e.g. `" "` with `trim: false` is a valid non-empty piece).
   - When `allowEmpty` is false, every empty piece produces an issue `{ code: "too_small", origin: "string", minimum: 1, inclusive: true, path: [index] }` with the default message `Too small: expected string to have >=1 characters`. If any such issue occurs, decoding fails with only those issues (items are not validated).
   - When `allowEmpty` is true, empty pieces are passed to the element schema like any other piece.
   - Each piece is parsed with the element schema; the element's output (including transforms/coercion) forms the result array. Element issues are reported with the item's index prepended to their path; issues from all failing items are reported. When nested (e.g. inside `z.object`), paths are prefixed accordingly (e.g. `["tags", 1]`).
6. Encoding: the input must be an array (otherwise an `invalid_type` issue with `expected: "array"`); each element is encoded backward through the element schema (so nested codecs are reversed and element validations apply, with issues at the element's index); the results are joined with the separator exactly as given (no added/removed whitespace). `[]` encodes to `""`.
7. Custom error (`"msg"` or `{ error: "msg" }`) must apply to the non-string `invalid_type` issue and to the empty-piece `too_small` issues.
8. Classic `ZodDelimited` must provide array-length methods `.min(n, params?)`, `.max(n, params?)`, `.length(n, params?)`, `.nonempty(params?)` that return a `ZodDelimited` (same type as `this`). These checks apply to the decoded array (issues have `origin: "array"`, path `[]`, e.g. `too_big` with `maximum`) and also to the array being encoded. In mini, `schema.check(zm.maxLength(n))` etc. must work the same way.
9. Async element schemas must work with `parseAsync`/`safeParseAsync`/`encodeAsync`; synchronous `parse` with an async element must throw `z.core.$ZodAsyncError`.
10. JSON Schema: `z.toJSONSchema(schema, { io: "input" })` (and `schema.toJSONSchema({ io: "input" })`) must emit `{ type: "string" }`; the default (output) mode must emit `{ type: "array", items: <element schema> }` plus `minItems`/`maxItems` reflecting any length checks added to the delimited schema.

## Interface

```ts
// zod/v4/core
export interface $ZodDelimitedParams extends TypeParams {
  separator?: string | undefined;
  trim?: boolean | undefined;
  allowEmpty?: boolean | undefined;
}

// classic (zod / zod/v4)
export interface ZodDelimited<T extends core.SomeType = core.$ZodType>
  extends ZodCodec<ZodString, ZodArray<T>> {
  element: T;
  min(minLength: number, params?: string | core.$ZodCheckMinLengthParams): this;
  nonempty(params?: string | core.$ZodCheckMinLengthParams): this;
  max(maxLength: number, params?: string | core.$ZodCheckMaxLengthParams): this;
  length(len: number, params?: string | core.$ZodCheckLengthEqualsParams): this;
}
export const ZodDelimited: core.$constructor<ZodDelimited>;
export function delimited<T extends core.SomeType>(element: T, params?: string | core.$ZodDelimitedParams): ZodDelimited<T>;

// zod/mini
export interface ZodMiniDelimited<T extends SomeType = core.$ZodType>
  extends ZodMiniCodec<ZodMiniString<string>, ZodMiniArray<T>> {}
export const ZodMiniDelimited: core.$constructor<ZodMiniDelimited>;
export function delimited<T extends SomeType>(element: T, params?: string | core.$ZodDelimitedParams): ZodMiniDelimited<T>;
```

## Examples (illustrative)

```ts
z.delimited(z.string()).parse("a, b ,c");                    // ["a", "b", "c"]
z.delimited(z.string(), { trim: false }).parse("a, b ,c");   // ["a", " b ", "c"]
z.delimited(z.coerce.number(), { separator: ";" }).parse("1;2"); // [1, 2]
z.delimited(z.string()).parse("   ");                        // []

z.delimited(z.string()).safeParse("a,,b").error.issues;
// [{ code: "too_small", origin: "string", minimum: 1, inclusive: true, path: [1],
//    message: "Too small: expected string to have >=1 characters" }]

z.delimited(z.string(), { separator: "; " }).encode(["a", "b"]); // "a; b"
z.delimited(z.string()).max(2).safeParse("a,b,c");           // too_big, origin "array", maximum 2

z.toJSONSchema(z.delimited(z.number()).max(3));
// { $schema: "https://json-schema.org/draft/2020-12/schema", type: "array", items: { type: "number" }, maxItems: 3 }
```

## Constraints

- Keep existing behaviour and public API backward compatible.
- Do not add dependencies.
- Do not modify existing tests; add test coverage for the new feature.

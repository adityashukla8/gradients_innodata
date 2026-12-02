# Add `z.toTypeScript()`: render a schema's static type as a TypeScript type string

## Background

Users often need the TypeScript type a Zod schema describes as source text, for example to generate `.d.ts` files, write docs, or send a type to an LLM prompt. Zod can already export JSON Schema (`z.toJSONSchema`), but nothing renders the inferred `z.output` / `z.input` type as TypeScript. Add a deterministic `toTypeScript(schema, params?)` function. It returns a TypeScript type expression, preceded by `type` alias declarations when the schema is recursive or carries named ids.

## Requirements

**API and parameters**

1. `toTypeScript(schema, params?)` must be exported from `zod` / `zod/v4` (classic, as `z.toTypeScript`), from `zod/v4/mini`, and from `zod/v4/core`. The `ToTypeScriptParams` type must be exported from the same places. It returns a `string`. Calling it twice on the same schema must return the same string.
2. Params and their defaults: `io: "output"`, `indent: 2`, `aliases: "recursive"`, `metadata: z.globalRegistry`, `comments: false`, `unrepresentable: "any"`.
3. Invalid params must throw an `Error` with exactly these messages:
   - `indent` is not a non-negative integer (e.g. `-1`, `1.5`, `NaN`): `Invalid indent: expected a non-negative integer`
   - `io` is anything else: `Invalid io: expected "input" or "output"`
   - `aliases` is anything else: `Invalid aliases: expected "recursive" or "named"`
   - `unrepresentable` is anything else: `Invalid unrepresentable: expected "any" or "throw"`

**Leaves**

4. Each schema renders as:
   - `string`, all string formats (e.g. `z.email()`) → `string`
   - `number`, `int`, `nan` → `number`
   - `boolean`, `bigint`, `symbol`, `undefined`, `null`, `void`, `never`, `any`, `unknown` → the keyword of the same name
   - `date` → `Date`
   - `file` → `File`
5. Template literals render as a backtick template. Schema parts become `${T}`. In literal parts, a backslash, a backtick and `${` must each be escaped with a backslash. Example: `z.templateLiteral(["id-", z.number(), "`${x}"])` → ``` `id-${number}\`\${x}` ```.
6. Literals and enums (including native enums) render as a union of their values in declaration order:
   - strings are JSON-quoted, with escapes (`'q"\n'` → `"q\"\n"`)
   - bigints get an `n` suffix
   - numbers, booleans, `null` and `undefined` are written as-is
   - an empty set of values renders as `never`

**Unions and intersections**

7. Unions are written `A | B`. Nested unions are flattened, duplicate members are dropped (the first occurrence wins), and `never` members are dropped. An empty result is `never`. Discriminated unions and `z.xor` render the same way as unions.
8. Intersections are written `L & R`. A side that is a multi-member union is parenthesized: `(string | number) & string`.

**Objects**

9. An object renders as a block: `{`, then one member per line in shape order (`key: T;`), then `}`. Each nesting level is indented by `indent` spaces. An object with no members is `{}`.
10. A key matching `/^[A-Za-z_$][\w$]*$/` is written bare. Any other key is JSON-quoted.
11. A key gets `?` when it is optional in the corresponding `z.output` (for `io: "output"`) or `z.input` (for `io: "input"`) inference:
    - `.default()`/`.prefault()` keys are required in output and optional in input.
    - Transformed or `.catch()` keys keep their declared input requiredness.
12. A catchall adds a final `[key: string]: T;` member: `unknown` for `looseObject`, the catchall type for `.catchall(T)`. Strict objects add no index member.

**Wrappers and io**

13. Wrapper rendering:
    - `.optional()` adds `| undefined`.
    - `.nullable()` adds `| null`, so `.nullish()` gives `T | null | undefined`.
    - `.nonoptional()` removes `undefined`.
    - `.catch()` renders the inner type.
    - `.default()`/`.prefault()` remove `undefined` in output and add `| undefined` in input.
14. `.exactOptional()` makes a key or tuple item omittable without adding `| undefined`, in both io modes. On its own it renders as the inner type. `z.string().optional().exactOptional()` as a key gives `b?: string | undefined`.
15. Pipes render their output side for `io: "output"` and their input side for `io: "input"`. This covers `.pipe`, `.transform`, `z.preprocess` and `z.codec`.
16. `z.promise(T)` renders `Promise<T>` in output and `T | Promise<T>` in input.
17. `z.success(T)` renders `boolean` in output and `T` in input.
18. Lazy schemas render as their inner schema.

**Collections**

19. Arrays render as `T[]`. The element is parenthesized when it is a multi-member union, an intersection, or a readonly array/tuple: `(string | number)[]`, `({} & {})[]`, `(readonly string[])[]`.
20. Tuples render as `[A, B]`. The trailing run of optional items (judged the same way as object keys, per io) gets `?`, and an item is parenthesized when compound: `[string, (number | undefined)?]`. A rest element renders as `...T[]` with the same parenthesization. An empty tuple is `[]`.
21. Other collections:
    - records → `Record<K, V>`
    - `z.partialRecord` → `Partial<Record<K, V>>`
    - maps → `Map<K, V>`
    - sets → `Set<T>`
22. `.readonly()` applies to the schema it wraps and passes through unions and other wrappers:
    - arrays → `readonly T[]`
    - tuples → `readonly [...]`
    - objects → every top-level member gets a `readonly ` prefix (nested objects are unaffected)
    - maps → `ReadonlyMap<K, V>`
    - sets → `ReadonlySet<T>`
    - records → `Readonly<Record<K, V>>`
    - any other schema → unchanged

**Unrepresentable schemas**

23. `z.custom`/`z.instanceof`, `z.function`, and the output side of a transform render as `unknown`. A transform's input side is always `unknown` and never throws.
24. With `unrepresentable: "throw"`, each of these throws an `Error` instead:
    - `Custom types cannot be represented in TypeScript`
    - `Function types cannot be represented in TypeScript`
    - `Transforms cannot be represented in TypeScript`
    
    When the schema is not at the root, the message gets the suffix ` (at <path>)`. The path is built as follows:
    - an identifier key is appended as `key`, or `.key` after an earlier segment
    - a non-identifier key is `["key"]`
    - a tuple item is `[i]`
    - array elements, set values, record/map values, tuple rest and catchall are `[*]`
    - a record/map key is `<key>`
    - unions and wrappers add nothing
    
    Examples: `a[*]["b-c"]`, `[*]<key>`.

**Aliases**

25. Output format: zero or more alias declaration lines `type Name = <body>;`, then the expression. All parts are joined with `\n`.
26. Recursion. When a schema is re-entered while it is being rendered, it must be hoisted to an alias, and its uses render as the alias name. Only the schema the cycle re-enters is aliased. A lazy schema that is not recursive is inlined, even if it has an id.
27. Alias names:
    - A named-mode alias (Req. 28) uses its id.
    - Otherwise a recursive alias uses the schema's `id` from the metadata registry, if that id is a valid identifier, is not reserved, and is not already taken. The reserved words are: `any bigint boolean never null number object string symbol undefined unknown void this typeof keyof infer readonly unique type`.
    - Otherwise the name is the next free `T0`, `T1`, …, skipping names already taken.
    - Declarations appear in the order the aliases were created.
28. `aliases: "named"` also hoists every schema that has its own `id` in the registry, at first encounter. It applies even to the root schema: `type Tags = string[];\nTags`.
    - Ids are not inherited by clones (`.min(1)`, `.describe()`), so those render inline.
    - A use inside `.readonly()` renders inline.
    - Named ids are reserved before any auto names are assigned.
    - Two different schemas with the same id throw `Duplicate schema id "<id>" detected during TypeScript generation`.
    - An id that is not a valid identifier or is reserved throws ``Schema id ${JSON.stringify(id)} is not a valid TypeScript identifier``.
29. `metadata` replaces the global registry for reading `id`, `description` and `deprecated`.

**Comments**

30. With `comments: true`, an object member gets a JSDoc line above it, at the same indentation, built from the field schema's registry metadata. The metadata is read on the field schema itself, with normal registry inheritance, so `.describe("x").min(1)` keeps it but `.describe("x").optional()` does not.
    - The content is the non-empty `description`, plus `@deprecated` when `deprecated === true`.
    - `*/` inside the text is escaped as `*\/`.
    - If there is a single line, write `/** text */`. Otherwise write `/**`, then each line as ` * line` (a bare ` *` for an empty line), then ` */`.
31. With comments enabled, an alias declaration gets its schema's JSDoc on the line before it. A member whose field schema itself is aliased gets no member comment.

## Interface

```ts
export interface ToTypeScriptParams {
  io?: "input" | "output";
  indent?: number;
  aliases?: "recursive" | "named";
  metadata?: $ZodRegistry<Record<string, any>>;
  comments?: boolean;
  unrepresentable?: "any" | "throw";
}
export function toTypeScript(schema: $ZodType, params?: ToTypeScriptParams): string;
```

## Examples (illustrative)

```ts
z.toTypeScript(z.object({ a: z.string().default("x"), b: z.number().optional() }), { io: "input" });
// "{\n  a?: string | undefined;\n  b?: number | undefined;\n}"

const Tree = z.object({ value: z.number(), get children(): z.ZodArray<typeof Tree> { return z.array(Tree); } });
z.toTypeScript(Tree);
// "type T0 = {\n  value: number;\n  children: T0[];\n};\nT0"

const Address = z.object({ city: z.string() }).meta({ id: "Address" });
z.toTypeScript(z.object({ home: Address }), { aliases: "named" });
// "type Address = {\n  city: string;\n};\n{\n  home: Address;\n}"

z.toTypeScript(z.object({ n: z.string().transform(Number) }), { unrepresentable: "throw" });
// throws Error("Transforms cannot be represented in TypeScript (at n)")
```

## Constraints

- Keep existing behaviour and the public API backward compatible.
- Do not add dependencies.
- Do not modify existing tests.
- Add tests for the new function.

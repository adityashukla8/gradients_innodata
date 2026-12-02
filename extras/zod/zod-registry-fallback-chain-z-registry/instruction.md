# Registry fallback chains: `z.registry({ parent })`

## Background

Users often want a registry that adds to metadata held elsewhere, usually `z.globalRegistry`. A typical case is a documentation registry that adds `title`s on top of the `description`s set with `.describe()`/`.meta()`. Today a registry is isolated, so users must copy entries by hand and keep the copies in sync. This feature lets a registry name a **parent** registry that it falls back to on lookups. The parent stays a live view, and writes always go to the child.

## Requirements

1. `z.registry()` (classic and mini) and `new z.core.$ZodRegistry()` must accept an optional params object `{ parent?: $ZodRegistry | undefined }`. With no params, `{}`, or `{ parent: undefined }`, the registry has no parent and behaves exactly as it does today, including keeping stored `undefined` values as they are.
2. Registries must expose a read-only `parent` property: the parent registry, or `undefined`.
3. `registry.setParent(parent)` must replace the parent, and `setParent(undefined)` must detach it. It returns the registry itself.
4. Validation, which applies to both the constructor/`z.registry()` and `setParent`:
   - A value other than `undefined` is accepted only if it is a `$ZodRegistry` instance or something registry-like, so registries from another copy of zod qualify. Registry-like means a non-null, non-function object whose `_idmap` is a `Map` and whose `get` and `has` are functions. Anything else, including `null`, strings, numbers, a plain `Map`, plain objects, and functions with those members, must throw `new TypeError("parent must be a $ZodRegistry")`.
   - If the registry itself appears anywhere in the new parent's chain (following `.parent` links, including through foreign registry-like objects), the call must throw a plain `Error` (not a `TypeError`) with message `"registry parent chain cannot contain a cycle"`. This includes setting a registry as its own parent.
   - When validation fails, the previous parent must stay unchanged.
5. `get(schema)` on a registry with a parent must return a shallow merge:
   - Start with the parent's `get(schema)` result, with its `id` key removed. `id` is never inherited from a parent registry.
   - Overlay this registry's own metadata for the schema, as returned by `getOwn`. Local keys win.
   - Remove every key whose final value is `undefined`. A local `undefined` therefore masks an inherited value.
   - Return `undefined` if no keys are left.
   - Merging is shallow: nested objects are replaced, not deep-merged.
   - Chains of any length resolve nearest-first.
   - The parent is read live: adding to or removing from the parent after the child is created shows up in the child.
6. The existing clone-parent inheritance must work alongside the registry chain. Clone-parent inheritance means metadata inherited from the schema a clone was derived from, e.g. via `.describe()`, `.min()`, or `.optional().unwrap()`; `id` is still not inherited this way. The resulting precedence is: local(child schema) > local(clone parent) > parent registry(child) > parent registry(clone parent). A local `undefined` on the clone parent also masks the parent registry's value for the clone.
7. A new method `getOwn(schema)` must return only this registry's metadata, ignoring `parent`. It still applies clone-parent inheritance within this registry and keeps `undefined` values as stored. It returns `undefined` if nothing is held locally.
8. `has(schema)` must return `true` if this registry holds the schema or if any registry up the chain does. It is `true` even when the merged `get` result is `undefined`, for example when the parent only holds an `id` or every local value is `undefined`.
9. `add`, `remove`, and `clear` must affect only local entries and never touch the parent.
10. `z.toJSONSchema(schema, { metadata: r })` with a parented `r` must emit the merged metadata. Because ids are not inherited, a schema whose `id` exists only in the parent registry must be inlined, not extracted into `$defs`. A local `id` must be extracted as usual. If a local `id` matches an `id` that the parent gives to a different schema, this must not raise a duplicate-id error. Keys masked by `undefined` must not appear in the output.
11. In registry mode, `z.toJSONSchema(registry, params)`:
    - If `registry` has a parent and `params.metadata` is not given, the registry itself (with its chain) must be used as the metadata source.
    - If `params.metadata` is given, it is used as before.
    - A registry without a parent keeps its current behaviour: metadata comes from the global registry.
    - Only the registry's local ids are emitted under `schemas`. Schemas whose id comes only from the parent are inlined.
12. `z.globalRegistry` must support `setParent` too. When it has a parent, classic `.meta()` (getter), `.description`, and `z.toJSONSchema(schema)` must read through the chain.
13. Typing:
    - `z.registry({ parent: p })` with no explicit type arguments must infer `$ZodRegistry<p's Meta, p's Schema>`. For example, `z.registry({ parent: z.globalRegistry })` is `$ZodRegistry<GlobalMeta, $ZodType>`, and a parent of type `$ZodRegistry<{ title: string }, ZodString>` yields the same type, with the same `add` constraints.
    - Explicit type arguments still take priority, e.g. `z.registry<{ x?: number }>({ parent })` is `$ZodRegistry<{ x?: number }, $ZodType>`.
14. A `RegistryParams` type must be exported from `zod` / `zod/v4` (classic), `zod/mini`, and core.

## Interface

```ts
export interface RegistryParams {
  parent?: $ZodRegistry<any, any> | undefined;
}

class $ZodRegistry<Meta, Schema> {
  constructor(params?: RegistryParams);
  readonly parent: $ZodRegistry<any, any> | undefined;
  setParent(parent: $ZodRegistry<any, any> | undefined): this;
  getOwn<S extends Schema>(schema: S): $replace<Meta, S> | undefined;
  // get / has: semantics extended as described above
}

function registry<P extends $ZodRegistry<any, any>>(params: { parent: P }): $ZodRegistry<P["_meta"], P["_schema"]>;
function registry<T extends MetadataType = MetadataType, S extends $ZodType = $ZodType>(params?: RegistryParams): $ZodRegistry<T, S>;
```

## Examples (illustrative)

```ts
const r = z.registry<z.GlobalMeta>({ parent: z.globalRegistry });
const s = z.string().meta({ description: "name", title: "G" });
r.add(s, { title: "T" });
r.get(s);      // { description: "name", title: "T" }
r.getOwn(s);   // { title: "T" }
r.add(s, { description: undefined });
r.get(s);      // { title: "G" }
```

```ts
const base = z.registry<{ id?: string; title?: string }>();
const child = z.registry<{ id?: string; title?: string }>({ parent: base });
const n = z.number();
base.add(n, { id: "Base", title: "T" });
child.get(n);  // { title: "T" }   (id not inherited)
child.has(n);  // true
```

```ts
const a = z.registry();
const b = z.registry({ parent: a });
a.setParent(b);        // throws Error("registry parent chain cannot contain a cycle")
b.setParent({} as any); // throws TypeError("parent must be a $ZodRegistry"); b.parent is still a
```

## Constraints

- Keep existing behaviour and the public API backward compatible. Registries without a parent must behave exactly as before.
- Do not add dependencies.
- Do not modify existing tests.

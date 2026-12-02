/**
 * Registry fallback chain: `z.registry({ parent })` creates a registry that falls back to `parent` for metadata it doesn't hold itself.
 * Entries merge shallowly with local values taking precedence, `id` is never inherited from the parent registry, `getOwn()` ignores the
 * chain, `has()` consults it, local mutation never touches the parent, and `z.toJSONSchema(schema, { metadata })` honours the chain.
 * `setParent()` re-links a registry at runtime and rejects cycles, a local `undefined` masks an inherited value, registry-mode
 * `z.toJSONSchema(registry)` uses a parented registry as its own metadata source, `z.registry({ parent })` infers its types from the
 * parent, and `z.globalRegistry` itself can be given a parent that classic `.meta()` / `.description` read through.
 */
import { expect, expectTypeOf, test } from "vitest";
import * as z from "zod/v4";

// ---- defaults ----

test("registry without params has no parent and behaves as before", () => {
  const r = z.registry<{ title?: string }>();
  expect(r.parent).toBeUndefined();
  expect(z.registry({}).parent).toBeUndefined();
  expect(z.registry({ parent: undefined }).parent).toBeUndefined();
  const s = z.string().describe("global only");
  expect(r.get(s)).toBeUndefined();
  expect(r.has(s)).toBe(false);
  r.add(s, { title: "T" });
  expect(r.get(s)).toEqual({ title: "T" });
});

test("parent is exposed and typed", () => {
  const base = z.registry<{ description?: string }>();
  const r = z.registry<{ title?: string }>({ parent: base });
  expect(r.parent).toBe(base);
  expect(new z.core.$ZodRegistry({ parent: base }).parent).toBe(base);
  const params: z.RegistryParams = { parent: z.globalRegistry };
  expect(z.registry(params).parent).toBe(z.globalRegistry);
  expectTypeOf(r.get(z.string())).toEqualTypeOf<{ title?: string } | undefined>();
});

// ---- fallback lookup and shallow merge ----

test("falls back to parent registry for unregistered schemas", () => {
  const r = z.registry<z.GlobalMeta>({ parent: z.globalRegistry });
  const s = z.string().describe("name");
  expect(r.get(s)).toEqual({ description: "name" });
});

test("local entries merge over parent entries, local wins on conflicts", () => {
  const r = z.registry<z.GlobalMeta>({ parent: z.globalRegistry });
  const s = z.string().meta({ description: "name", examples: ["a"] });
  r.add(s, { title: "T" });
  expect(r.get(s)).toEqual({ description: "name", examples: ["a"], title: "T" });
  r.add(s, { title: "T", description: "local" });
  expect(r.get(s)).toEqual({ description: "local", examples: ["a"], title: "T" });
});

test("merge is shallow", () => {
  type M = { title?: string; extra?: { a?: number; b?: number } };
  const base = z.registry<M>();
  const r = z.registry<M>({ parent: base });
  const s = z.string();
  base.add(s, { title: "base", extra: { a: 1 } });
  r.add(s, { extra: { b: 2 } });
  expect(r.get(s)).toEqual({ title: "base", extra: { b: 2 } });
});

test("chains of more than two registries resolve nearest first", () => {
  const a = z.registry<{ x?: string; y?: string; z?: string }>();
  const b = z.registry<{ x?: string; y?: string; z?: string }>({ parent: a });
  const c = z.registry<{ x?: string; y?: string; z?: string }>({ parent: b });
  const s = z.string();
  a.add(s, { x: "a", y: "a", z: "a" });
  b.add(s, { y: "b", z: "b" });
  c.add(s, { z: "c" });
  expect(c.get(s)).toEqual({ x: "a", y: "b", z: "c" });
  expect(c.has(s)).toBe(true);
});

// ---- getOwn ----

test("getOwn returns only local metadata", () => {
  const r = z.registry<z.GlobalMeta>({ parent: z.globalRegistry });
  const s = z.string().describe("parent desc");
  expect(r.getOwn(s)).toBeUndefined();
  r.add(s, { title: "T" });
  expect(r.getOwn(s)).toEqual({ title: "T" });
  const plain = z.registry<z.GlobalMeta>();
  expect(plain.getOwn(s)).toBeUndefined();
});

// ---- has ----

test("has consults the chain", () => {
  const base = z.registry<{ title?: string }>();
  const r = z.registry<{ title?: string }>({ parent: base });
  const a = z.string();
  const b = z.number();
  const c = z.boolean();
  base.add(a, { title: "A" });
  r.add(b, { title: "B" });
  expect(r.has(a)).toBe(true);
  expect(r.has(b)).toBe(true);
  expect(r.has(c)).toBe(false);
  expect(base.has(b)).toBe(false);
});

// ---- id is never inherited from the parent registry ----

test("parent registry id is not inherited", () => {
  const base = z.registry<{ id?: string; title?: string }>();
  const r = z.registry<{ id?: string; title?: string }>({ parent: base });
  const s = z.string();
  base.add(s, { id: "Base", title: "T" });
  expect(r.get(s)).toEqual({ title: "T" });
  expect(base.get(s)).toEqual({ id: "Base", title: "T" });

  const onlyId = z.number();
  base.add(onlyId, { id: "OnlyId" });
  expect(r.get(onlyId)).toBeUndefined();
  expect(r.has(onlyId)).toBe(true);

  r.add(s, { id: "Local" });
  expect(r.get(s)).toEqual({ id: "Local", title: "T" });
});

// ---- interaction with clone-parent inheritance ----

test("lookup order: local(child) > local(clone parent) > parentRegistry(child) > parentRegistry(clone parent)", () => {
  type M = { a?: string; b?: string; c?: string; d?: string };
  const base = z.registry<M>();
  const r = z.registry<M>({ parent: base });
  const parentSchema = z.string();
  const child = parentSchema.optional().unwrap().min(1);
  expect(child._zod.parent).toBeDefined();
  base.add(parentSchema, { a: "base-parent", b: "base-parent", c: "base-parent", d: "base-parent" });
  base.add(child, { a: "base-child", b: "base-child", c: "base-child" });
  r.add(parentSchema, { a: "local-parent", b: "local-parent" });
  r.add(child, { a: "local-child" });
  expect(r.get(child)).toEqual({ a: "local-child", b: "local-parent", c: "base-child", d: "base-parent" });
  expect(r.getOwn(child)).toEqual({ a: "local-child", b: "local-parent" });
});

test("describe() clones inherit through the chain", () => {
  const r = z.registry<z.GlobalMeta>({ parent: z.globalRegistry });
  const base = z.string();
  r.add(base, { title: "Local" });
  const described = base.describe("global desc");
  expect(r.get(described)).toEqual({ title: "Local", description: "global desc" });
});

// ---- live view and local-only mutation ----

test("parent mutations after creation are reflected", () => {
  const base = z.registry<{ title?: string }>();
  const r = z.registry<{ title?: string }>({ parent: base });
  const s = z.string();
  expect(r.get(s)).toBeUndefined();
  base.add(s, { title: "late" });
  expect(r.get(s)).toEqual({ title: "late" });
  base.remove(s);
  expect(r.get(s)).toBeUndefined();
  expect(r.has(s)).toBe(false);
});

test("clear() and remove() only affect local entries", () => {
  const base = z.registry<{ title?: string; description?: string }>();
  const r = z.registry<{ title?: string; description?: string }>({ parent: base });
  const s = z.string();
  const t = z.number();
  base.add(s, { description: "base" });
  base.add(t, { description: "base-t" });
  r.add(s, { title: "local" });
  r.remove(s);
  expect(r.get(s)).toEqual({ description: "base" });
  expect(base.get(s)).toEqual({ description: "base" });
  r.add(t, { title: "local-t" });
  r.clear();
  expect(r.get(t)).toEqual({ description: "base-t" });
  expect(r.has(t)).toBe(true);
  expect(base.has(t)).toBe(true);
});

// ---- errors ----

test.each([
  ["plain object", {}],
  ["null", null],
  ["string", "registry"],
  ["number", 1],
  ["Map", new Map()],
  ["object missing get", { _idmap: new Map(), has: () => false }],
  ["object missing has", { _idmap: new Map(), get: () => undefined }],
  ["object without _idmap Map", { _idmap: {}, get: () => undefined, has: () => false }],
  ["function with registry members", Object.assign(() => {}, { _idmap: new Map(), get: () => undefined, has: () => false })],
])("non-registry parent (%s) throws TypeError", (_, parent) => {
  expect(() => z.registry({ parent: parent as any })).toThrow(new TypeError("parent must be a $ZodRegistry"));
  expect(() => new z.core.$ZodRegistry({ parent: parent as any })).toThrow(TypeError);
});

test("registry from another zod copy (not instanceof) is accepted as parent", () => {
  const s = z.string();
  const foreign = {
    _map: new WeakMap<object, object>([[s, { id: "Foreign", description: "foreign" }]]),
    _idmap: new Map(),
    get(schema: object) {
      return this._map.get(schema);
    },
    has(schema: object) {
      return this._map.has(schema);
    },
  };
  expect(foreign instanceof z.core.$ZodRegistry).toBe(false);
  const r = z.registry<z.GlobalMeta>({ parent: foreign as any });
  expect(r.parent).toBe(foreign);
  expect(r.get(s)).toEqual({ description: "foreign" });
  expect(r.has(s)).toBe(true);
  expect(r.has(z.number())).toBe(false);
});

// ---- toJSONSchema ----

test("toJSONSchema metadata option emits merged metadata", () => {
  const r = z.registry<z.GlobalMeta>({ parent: z.globalRegistry });
  const s = z.string().describe("name");
  r.add(s, { title: "T" });
  expect(z.toJSONSchema(s, { metadata: r })).toEqual({
    $schema: "https://json-schema.org/draft/2020-12/schema",
    type: "string",
    description: "name",
    title: "T",
  });
});

test("toJSONSchema does not extract parent registry ids as $defs", () => {
  const base = z.registry<z.GlobalMeta>();
  const r = z.registry<z.GlobalMeta>({ parent: base });
  const inner = z.string();
  base.add(inner, { id: "Inner", description: "inner" });
  const outer = z.object({ a: inner });
  expect(z.toJSONSchema(outer, { metadata: base })).toMatchObject({ properties: { a: { $ref: "#/$defs/Inner" } } });
  const out = z.toJSONSchema(outer, { metadata: r }) as any;
  expect(out.$defs).toBeUndefined();
  expect(out.properties.a).toEqual({ type: "string", description: "inner" });

  r.add(inner, { id: "LocalInner" });
  const out2 = z.toJSONSchema(outer, { metadata: r }) as any;
  expect(out2.properties.a).toEqual({ $ref: "#/$defs/LocalInner" });
  expect(out2.$defs.LocalInner).toEqual({ type: "string", description: "inner" });
});

// ---- setParent: runtime re-linking ----

test("setParent attaches, replaces and detaches the parent", () => {
  const a = z.registry<{ title?: string }>();
  const b = z.registry<{ title?: string }>();
  const r = z.registry<{ title?: string }>();
  const s = z.string();
  a.add(s, { title: "a" });
  b.add(s, { title: "b" });
  expect(r.setParent(a)).toBe(r);
  expect(r.parent).toBe(a);
  expect(r.get(s)).toEqual({ title: "a" });
  r.setParent(b);
  expect(r.get(s)).toEqual({ title: "b" });
  r.setParent(undefined);
  expect(r.parent).toBeUndefined();
  expect(r.get(s)).toBeUndefined();
  expect(r.has(s)).toBe(false);
});

test("setParent rejects non-registries and keeps the previous parent", () => {
  const a = z.registry();
  const r = z.registry({ parent: a });
  expect(() => r.setParent({} as any)).toThrow(new TypeError("parent must be a $ZodRegistry"));
  expect(() => r.setParent(null as any)).toThrow(TypeError);
  expect(r.parent).toBe(a);
});

test("setParent rejects cycles anywhere in the chain", () => {
  const a = z.registry();
  const b = z.registry({ parent: a });
  const c = z.registry({ parent: b });
  const msg = "registry parent chain cannot contain a cycle";
  expect(() => a.setParent(a)).toThrow(new Error(msg));
  expect(() => a.setParent(b)).toThrow(msg);
  expect(() => a.setParent(c)).toThrow(msg);
  expect(() => a.setParent(c)).not.toThrow(TypeError);
  expect(a.parent).toBeUndefined();
  expect(() => c.setParent(a)).not.toThrow();
  expect(c.parent).toBe(a);
  const s = z.string();
  expect(c.get(s)).toBeUndefined();
  expect(c.has(s)).toBe(false);
});

test("cycle detection walks through registries from another zod copy", () => {
  const r = z.registry();
  const foreign = { _idmap: new Map(), parent: r, get: () => undefined, has: () => false };
  expect(() => r.setParent(foreign as any)).toThrow("registry parent chain cannot contain a cycle");
  expect(r.parent).toBeUndefined();
});

// ---- local undefined masks inherited values ----

test("a local undefined masks the inherited value and is omitted", () => {
  const r = z.registry<z.GlobalMeta>({ parent: z.globalRegistry });
  const s = z.string().meta({ description: "global", title: "G" });
  r.add(s, { description: undefined });
  expect(r.get(s)).toStrictEqual({ title: "G" });
  r.add(s, { description: undefined, title: undefined });
  expect(r.get(s)).toBeUndefined();
  expect(r.has(s)).toBe(true);
  expect(r.getOwn(s)).toStrictEqual({ description: undefined, title: undefined });
  const out = z.toJSONSchema(s, { metadata: r }) as any;
  expect(Object.keys(out).sort()).toEqual(["$schema", "type"]);
});

test("a masking undefined on the clone parent hides the parent registry's value for the clone", () => {
  type M = { description?: string | undefined; title?: string | undefined };
  const base = z.registry<M>();
  const r = z.registry<M>({ parent: base });
  const parentSchema = z.string();
  const child = parentSchema.min(1);
  base.add(child, { description: "base-child", title: "base-child" });
  r.add(parentSchema, { description: undefined });
  expect(r.get(child)).toStrictEqual({ title: "base-child" });
  r.add(child, { description: "local-child" });
  expect(r.get(child)).toStrictEqual({ title: "base-child", description: "local-child" });
});

test("registries without a parent keep undefined values as stored", () => {
  const r = z.registry<z.GlobalMeta>();
  const s = z.string();
  r.add(s, { description: undefined });
  expect(r.get(s)).toStrictEqual({ description: undefined });
});

// ---- registry-mode toJSONSchema ----

test("toJSONSchema(registry) uses a parented registry as its metadata source", () => {
  const r = z.registry<z.GlobalMeta>({ parent: z.globalRegistry });
  const a = z.string().describe("global a");
  r.add(a, { id: "A", title: "T" });
  expect(z.toJSONSchema(r).schemas.A).toEqual({
    $schema: "https://json-schema.org/draft/2020-12/schema",
    type: "string",
    description: "global a",
    title: "T",
  });
  expect(z.toJSONSchema(r, { metadata: z.registry() }).schemas.A).toEqual({
    $schema: "https://json-schema.org/draft/2020-12/schema",
    type: "string",
  });
});

test("toJSONSchema(registry) without a parent still reads metadata from the global registry", () => {
  const r = z.registry<z.GlobalMeta>();
  const a = z.string().describe("global a");
  r.add(a, { id: "A", title: "T" });
  expect(z.toJSONSchema(r).schemas.A).toEqual({
    $schema: "https://json-schema.org/draft/2020-12/schema",
    type: "string",
    description: "global a",
  });
});

test("toJSONSchema(registry) emits only local ids and inlines schemas whose id comes from the parent", () => {
  const r = z.registry<z.GlobalMeta>({ parent: z.globalRegistry });
  const legacy = z.string().meta({ id: "fallback_chain_Legacy", description: "legacy" });
  const local = z.number();
  r.add(local, { id: "Local" });
  const outer = z.object({ legacy, local });
  r.add(outer, { id: "Outer" });
  const { schemas } = z.toJSONSchema(r) as any;
  expect(Object.keys(schemas).sort()).toEqual(["Local", "Outer"]);
  expect(schemas.Outer.properties).toEqual({
    legacy: { type: "string", description: "legacy" },
    local: { $ref: "Local" },
  });
});

test("a local id shadows the same id on a different schema in the parent without a duplicate-id error", () => {
  const base = z.registry<z.GlobalMeta>();
  const r = z.registry<z.GlobalMeta>({ parent: base });
  const u1 = z.string();
  const u2 = z.number();
  base.add(u1, { id: "User" });
  r.add(u2, { id: "User" });
  const outer = z.object({ u1, u2 });
  expect(() => z.toJSONSchema(outer, { metadata: base })).not.toThrow();
  const out = z.toJSONSchema(outer, { metadata: r }) as any;
  expect(out.properties).toEqual({ u1: { type: "string" }, u2: { $ref: "#/$defs/User" } });
  expect(out.$defs).toEqual({ User: { type: "number" } });
});

// ---- type inference from the parent ----

test("z.registry({ parent }) infers metadata and schema types from the parent", () => {
  const g = z.registry({ parent: z.globalRegistry });
  expectTypeOf(g).toEqualTypeOf<z.core.$ZodRegistry<z.GlobalMeta, z.core.$ZodType>>();
  const base = z.registry<{ title: string }, z.ZodString>();
  const r = z.registry({ parent: base });
  expectTypeOf(r).toEqualTypeOf<z.core.$ZodRegistry<{ title: string }, z.ZodString>>();
  r.add(z.string(), { title: "ok" });
  // @ts-expect-error schema type inherited from parent
  r.add(z.number(), { title: "x" });
  // @ts-expect-error metadata required like the parent's
  r.add(z.string());
  const explicit = z.registry<{ x?: number }>({ parent: base });
  expectTypeOf(explicit).toEqualTypeOf<z.core.$ZodRegistry<{ x?: number }, z.core.$ZodType>>();
  expect(r.parent).toBe(base);
});

// ---- global registry with a parent ----

test("z.globalRegistry can be given a parent that .meta() and .description read through", () => {
  const docs = z.registry<z.GlobalMeta>();
  const s = z.string();
  docs.add(s, { title: "Docs", description: "from docs" });
  try {
    z.globalRegistry.setParent(docs);
    expect(s.description).toBe("from docs");
    expect(s.meta()).toEqual({ title: "Docs", description: "from docs" });
    const d = s.describe("own");
    expect(d.meta()).toEqual({ title: "Docs", description: "own" });
    expect(z.toJSONSchema(s)).toMatchObject({ title: "Docs", description: "from docs" });
  } finally {
    z.globalRegistry.setParent(undefined);
  }
  expect(z.globalRegistry.parent).toBeUndefined();
  expect(s.description).toBeUndefined();
});

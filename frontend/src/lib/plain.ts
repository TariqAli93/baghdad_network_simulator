import { isProxy, isRef, toRaw, unref } from 'vue'

/**
 * A deep plain copy of data for third-party libraries (ECharts): refs unwrapped and reactive proxies replaced by
 * their raw objects at every depth. A reactive proxy deep inside a chart option makes ECharts' own clone call
 * native collection methods on it ("Method Set.prototype.forEach called on incompatible receiver"). Functions
 * (formatters), typed arrays, dates and other non-plain objects are passed through as they are.
 */
export function toPlain<T>(value: T, seen: WeakMap<object, unknown> = new WeakMap()): T {
  let v: unknown = isRef(value) ? unref(value) : value
  if (v === null || typeof v !== 'object') return v as T
  if (isProxy(v)) v = toRaw(v)
  const obj = v as object
  if (seen.has(obj)) return seen.get(obj) as T
  if (Array.isArray(obj)) {
    const out: unknown[] = []
    seen.set(obj, out)
    for (const item of obj) out.push(toPlain(item, seen))
    return out as T
  }
  if (obj instanceof Set) {
    const out = new Set<unknown>()
    seen.set(obj, out)
    for (const item of obj) out.add(toPlain(item, seen))
    return out as T
  }
  if (obj instanceof Map) {
    const out = new Map<unknown, unknown>()
    seen.set(obj, out)
    for (const [k, item] of obj) out.set(k, toPlain(item, seen))
    return out as T
  }
  const proto = Object.getPrototypeOf(obj)
  if (proto !== Object.prototype && proto !== null) return obj as T // typed arrays, dates, class instances
  const out: Record<string, unknown> = {}
  seen.set(obj, out)
  for (const [k, item] of Object.entries(obj)) out[k] = toPlain(item, seen)
  return out as T
}

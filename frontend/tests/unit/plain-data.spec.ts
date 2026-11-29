import { describe, expect, it } from 'vitest'
import { isProxy, reactive, ref } from 'vue'

import { toPlain } from '@/lib/plain'

describe('toPlain (data handed to third-party libraries such as ECharts)', () => {
  it('unwraps refs and reactive proxies at every depth and keeps functions and typed arrays', () => {
    const formatter = (v: number) => `${v} dB`
    const store = reactive({ series: [{ data: [[1, 2]], tags: new Set(['a']) }], label: ref('x') })
    const out = toPlain({ series: store.series, label: store.label, formatter, floats: new Float32Array([1, 2]) }) as Record<string, unknown>
    expect(isProxy(out.series)).toBe(false)
    expect(isProxy((out.series as unknown[])[0])).toBe(false)
    expect(out.label).toBe('x')
    expect(out.formatter).toBe(formatter)
    expect(out.floats).toBeInstanceOf(Float32Array)
    const tags = ((out.series as Record<string, unknown>[])[0]!.tags as Set<string>)
    expect(isProxy(tags)).toBe(false)
    let seen = 0
    Set.prototype.forEach.call(tags, () => seen++) // what ECharts' clone does: fails on a reactive Set
    expect(seen).toBe(1)
  })
})

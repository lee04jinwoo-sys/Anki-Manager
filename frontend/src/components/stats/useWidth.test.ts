import { describe, expect, it } from 'vitest'
import { bindWidthObserver } from './useWidth'

type Callback = (entries: { contentRect: { width: number } }[]) => void

function makeFakeObserver() {
  const instances: {
    observed: unknown[]
    disconnected: boolean
    trigger: (width: number) => void
  }[] = []

  class FakeRO {
    observed: unknown[] = []
    disconnected = false
    private cb: Callback

    constructor(cb: Callback) {
      this.cb = cb
      instances.push(this)
    }
    observe(el: unknown) {
      this.observed.push(el)
    }
    disconnect() {
      this.disconnected = true
    }
    trigger(width: number) {
      if (!this.disconnected) this.cb([{ contentRect: { width } }])
    }
  }

  return { FakeRO, instances }
}

const fakeEl = (rectWidth: number) => ({
  getBoundingClientRect: () => ({ width: rectWidth }),
})

describe('bindWidthObserver', () => {
  it('measures initial width immediately and updates on resize', () => {
    const { FakeRO, instances } = makeFakeObserver()
    const widths: number[] = []
    const cleanup = bindWidthObserver(fakeEl(640), (w) => widths.push(w), FakeRO as never)

    expect(widths).toEqual([640])
    expect(instances).toHaveLength(1)

    instances[0]!.trigger(820.7)
    expect(widths).toEqual([640, 820])

    cleanup()
    expect(instances[0]!.disconnected).toBe(true)
  })

  it('ignores 0px width (unmounted/hidden) and re-measures when remounted on a new node', () => {
    const { FakeRO, instances } = makeFakeObserver()
    const widths: number[] = []

    // 1. Initial mount (chart visible)
    const cleanup1 = bindWidthObserver(fakeEl(700), (w) => widths.push(w), FakeRO as never)
    expect(widths).toEqual([700])

    // 2. Unmount / hide triggers 0px -> must NOT overwrite with 240
    instances[0]!.trigger(0)
    expect(widths).toEqual([700])
    cleanup1()
    expect(instances[0]!.disconnected).toBe(true)

    // 3. Remount on new DOM node after toggling Table -> Chart
    const cleanup2 = bindWidthObserver(fakeEl(715), (w) => widths.push(w), FakeRO as never)
    expect(widths).toEqual([700, 715])
    expect(instances).toHaveLength(2)

    instances[1]!.trigger(900)
    expect(widths).toEqual([700, 715, 900])
    cleanup2()
  })

  it('clamps narrow positive widths to minimum 240px', () => {
    const { FakeRO } = makeFakeObserver()
    const widths: number[] = []
    const cleanup = bindWidthObserver(fakeEl(120), (w) => widths.push(w), FakeRO as never)
    expect(widths).toEqual([240])
    cleanup()
  })
})

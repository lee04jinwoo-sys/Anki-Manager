import { useCallback, useEffect, useState } from 'react'

type Measurable = { getBoundingClientRect: () => { width: number } }
type ResizeObserverLike = { observe: (el: Element) => void; disconnect: () => void }
type ResizeObserverCtor = new (
  cb: (entries: { contentRect: { width: number } }[]) => void,
) => ResizeObserverLike

export function bindWidthObserver(
  node: Measurable,
  onWidth: (width: number) => void,
  ObserverCtor: ResizeObserverCtor = ResizeObserver,
): () => void {
  const report = (raw: number) => {
    if (raw > 0) onWidth(Math.max(240, Math.floor(raw)))
  }
  report(node.getBoundingClientRect().width)
  const ro = new ObserverCtor(([entry]) => {
    if (entry) report(entry.contentRect.width)
  })
  ro.observe(node as unknown as Element)
  return () => ro.disconnect()
}

/** 요소의 현재 너비(px). SVG 차트를 viewBox 늘이기 없이 그리기 위해 쓴다.
 *  callback ref로 표↔차트 전환 등으로 DOM이 언마운트·재마운트돼도 ResizeObserver를 다시 연결한다. */
export function useWidth<T extends HTMLElement>(initial = 480) {
  const [node, setNode] = useState<T | null>(null)
  const [width, setWidth] = useState(initial)

  const ref = useCallback((el: T | null) => {
    setNode(el)
  }, [])

  useEffect(() => {
    if (!node) return
    return bindWidthObserver(node, setWidth)
  }, [node])

  return { ref, width }
}

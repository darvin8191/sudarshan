import { useCallback, useEffect, useInsertionEffect, useRef } from 'react'

/**
 * One more read of a book a moment after a change was sent, when the broker's book shows it
 * (M6.9). None once the page has been left: the timers used to outlive it and read, and set, for a
 * page that was gone.
 */
export function useReadSoon(read: () => unknown, ms: number): () => void {
  const again = useRef(read)
  useInsertionEffect(() => {
    again.current = read
  })
  const timers = useRef(new Set<ReturnType<typeof setTimeout>>())
  const left = useRef(false)
  useEffect(() => {
    const waiting = timers.current
    left.current = false
    return () => {
      left.current = true
      for (const timer of waiting) clearTimeout(timer)
      waiting.clear()
    }
  }, [])
  return useCallback(() => {
    if (left.current) return
    const timer = setTimeout(() => {
      timers.current.delete(timer)
      void again.current()
    }, ms)
    timers.current.add(timer)
  }, [ms])
}

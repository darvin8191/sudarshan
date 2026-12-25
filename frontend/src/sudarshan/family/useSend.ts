// SUDARSHAN v0.27.0: one send at a time for a member's own small writes (their list). The lock is
// a ref, so two taps in one frame send once; the sentence of a refusal is the service's own, or
// the phone's where no answer came.
import { useCallback, useRef, useState } from 'react'
import { FamilyError } from './api'
import type { Say } from './lang'

/** The sentence for a problem, in the member's language. */
export function wordsOf(error: unknown, say: Say): string {
  const known = error instanceof FamilyError ? error : null
  if (!known || known.code === 'unanswered' || known.code === 'unsent') return say('noAnswer')
  return known.message
}

export function useSend(say: Say) {
  const busy = useRef(false)
  const [pending, setPending] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const send = useCallback(
    async <T>(run: () => Promise<T>): Promise<T | undefined> => {
      if (busy.current) return undefined
      busy.current = true
      setPending(true)
      setProblem(null)
      try {
        return await run()
      } catch (error) {
        setProblem(wordsOf(error, say))
        return undefined
      } finally {
        busy.current = false
        setPending(false)
      }
    },
    [say]
  )
  return { send, pending, problem, clear: () => setProblem(null) }
}

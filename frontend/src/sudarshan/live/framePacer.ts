/**
 * Market-data lines handed over once a frame, however many came in it (M11.1, v0.26.0).
 *
 * `useMarketData` draws its screen again for every tick. A row or two bear that; the wide option
 * chain follows 80 legs and more, each tick re-merges the whole chain, and on a phone the ticks
 * then queued behind the drawing. Nothing on a screen moves faster than its frames, so the lines
 * of one frame are drawn together, the newest of each instrument, as the watchlist draws its own
 * (`useFrameLines.ts`). No tick waits longer than the next frame.
 */
import type { SymbolData } from '@/lib/MarketDataManager'

export interface FramePacer {
  add: (key: string, line: SymbolData) => void
  /** Drop what waits: the subscriptions have gone. */
  stop: () => void
}

export function framePacer(draw: (lines: ReadonlyMap<string, SymbolData>) => void): FramePacer {
  let waiting = new Map<string, SymbolData>()
  let frame: number | null = null
  return {
    add(key, line) {
      waiting.set(key, line)
      frame ??= requestAnimationFrame(() => {
        const lines = waiting
        frame = null
        waiting = new Map()
        draw(lines)
      })
    },
    stop() {
      if (frame !== null) cancelAnimationFrame(frame)
      frame = null
      waiting = new Map()
    },
  }
}

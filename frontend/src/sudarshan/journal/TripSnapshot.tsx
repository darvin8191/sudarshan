// SUDARSHAN M14.4: one line above the phone chart when it was opened from a trade ("See on
// chart"): the chart as it is on the screen now, with the trade's marks, the studies and the
// drawings, kept as a picture on that trade. The contract, the candles and the moment are written
// above it, so the picture says what it is a year later. Nothing here can send an order.
import { Check, ImagePlus, LoaderCircle } from 'lucide-react'
import { useState } from 'react'
import { describe } from '@/sudarshan/books/cards/format'
import { istTime } from '@/sudarshan/books/time'
import { dayOfInstant } from '@/sudarshan/portfolio/days'
import { JournalError, problemOf } from './api'
import { dayWords } from './live'
import { type Outgoing, outgoing, PHOTO_WORDS, sendPicture, smaller } from './photos'

/** What this needs of the phone chart. */
export interface PicturedChart {
  /** The chart as drawn now, or null before its first candle. */
  picture(): HTMLCanvasElement | null
}

const STRIP = 46
const INK = '#101828'
const QUIET = '#475467'

/** The chart's picture under a strip with its two lines, at the chart's own sharpness. */
export function captioned(
  chart: HTMLCanvasElement,
  title: string,
  detail: string,
  ratio = window.devicePixelRatio || 1
): HTMLCanvasElement {
  const strip = Math.round(STRIP * ratio)
  const out = document.createElement('canvas')
  out.width = chart.width
  out.height = chart.height + strip
  const pen = out.getContext('2d')
  if (!pen) return chart
  pen.fillStyle = '#ffffff'
  pen.fillRect(0, 0, out.width, out.height)
  pen.textBaseline = 'alphabetic'
  pen.fillStyle = INK
  pen.font = `700 ${Math.round(15 * ratio)}px Barlow, sans-serif`
  pen.fillText(title, Math.round(12 * ratio), Math.round(20 * ratio), out.width)
  pen.fillStyle = QUIET
  pen.font = `500 ${Math.round(12 * ratio)}px Barlow, sans-serif`
  pen.fillText(detail, Math.round(12 * ratio), Math.round(38 * ratio), out.width)
  pen.drawImage(chart, 0, strip)
  return out
}

export function TripSnapshot({
  tripId,
  chart,
  symbol,
  exchange,
  interval,
}: {
  /** The trade the chart was opened from; null draws nothing. */
  tripId: number | null
  chart: PicturedChart | null
  symbol: string
  exchange: string
  /** The candles as the chips name them: "5m". */
  interval: string
}) {
  const [state, setState] = useState<'idle' | 'saving' | 'saved'>('idle')
  const [problem, setProblem] = useState<string | null>(null)
  const [waiting, setWaiting] = useState<Outgoing | null>(null)
  if (tripId === null) return null

  const save = async () => {
    if (state === 'saving') return
    setState('saving')
    setProblem(null)
    try {
      let one = waiting
      if (!one) {
        const drawn = chart?.picture()
        if (!drawn) throw new JournalError({ code: 'refused', message: PHOTO_WORDS.noChart })
        const now = Date.now()
        const named = describe(symbol, exchange)
        const whole = captioned(
          drawn,
          `${named.title} · ${interval}`,
          `${named.detail} · as on ${dayWords(dayOfInstant(now))}, ${istTime(now)} IST`
        )
        one = outgoing('chart', await smaller(whole, whole.width, whole.height))
        setWaiting(one)
      }
      await sendPicture(tripId, one)
      setWaiting(null)
      setState('saved')
    } catch (error) {
      setProblem(problemOf(error).message)
      setState('idle')
    }
  }

  return (
    <div
      data-testid="trip-snapshot"
      className="flex shrink-0 items-center gap-2 border-b bg-card pr-2 pl-3 text-sm"
    >
      <output className="min-w-0 flex-1 py-2 font-medium text-[color:var(--text-secondary)]">
        {problem ??
          (state === 'saved'
            ? 'This chart is on the trade now. Its picture is on the trade’s sheet.'
            : 'Opened from a trade in your journal.')}
      </output>
      <button
        type="button"
        onClick={() => void save()}
        disabled={state === 'saving'}
        className="inline-flex min-h-12 shrink-0 items-center gap-1.5 rounded-[0.75rem] px-3 font-semibold text-[color:var(--brand)] hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60"
      >
        {state === 'saving' ? (
          <LoaderCircle aria-hidden="true" className="size-4 animate-spin" />
        ) : state === 'saved' ? (
          <Check aria-hidden="true" className="size-4" />
        ) : (
          <ImagePlus aria-hidden="true" className="size-4" />
        )}
        {state === 'saving'
          ? 'Saving'
          : waiting
            ? 'Send it again'
            : state === 'saved'
              ? 'Save again'
              : 'Save to this trade'}
      </button>
    </div>
  )
}

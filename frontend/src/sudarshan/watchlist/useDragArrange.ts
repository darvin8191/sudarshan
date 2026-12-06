import {
  type MouseEvent as ReactMouseEvent,
  type PointerEvent as ReactPointerEvent,
  useEffect,
  useLayoutEffect,
  useState,
} from 'react'

/**
 * M8.3 N4.2: a row dragged to its place in edit mode, by its handle (owner decision L3).
 *
 * - The handle alone takes the finger (`touch-action: none` on it, nowhere else), so a swipe that
 *   starts anywhere else on a row scrolls the list as it always did.
 * - Held still for `LIFT_MS`, the row lifts (a 10 ms buzz where the phone has one). A finger that
 *   moves first, or lifts first, does nothing at all: a tap on the handle moves nothing.
 * - The lifted row follows the finger and the rows it passes step aside, so a gap shows where it
 *   will land. Near the visible list's top or bottom (`edgeBand`) the list scrolls, but only once
 *   the finger has moved into that band, or toward that edge past the slop: a row held still
 *   where it lifted, even inside a band, scrolls nothing (v0.20.0 phone review M1). The scroll
 *   starts slow and builds up over `EDGE_RAMP_MS`.
 * - Let go: it lands in the gap, and its new place is handed over once (`onDrop`), never for its
 *   own place. A cancelled touch (`pointercancel`) or Escape puts it back where it was.
 * - While the handle holds the finger its touch moves are taken (`preventDefault`), so the browser
 *   never reads the gesture as a scroll: a row let go while still moving would otherwise leave a
 *   fling running that scrolls nothing, and the browser gives the next tap to stopping a fling
 *   instead of to the button under it, so a tap on Save order just after a drop did nothing
 *   (v0.20.0 phone review L5).
 * - Nothing is redrawn by React while it moves: the rows are shifted on the page directly, and
 *   after a drop they stay where they landed until the list's new order is drawn, so the old
 *   order never shows for a frame in between.
 *
 * The page scrolls as a whole (the app bar stuck to the top, the bottom bar fixed below), so the
 * edges are measured where those bars leave the list in view.
 */
export const LIFT_MS = 250
/** How far a finger may drift during the hold, in CSS pixels, and still be holding still. */
export const SLOP_PX = 8
/** The band at the visible list's top and bottom where a lifted row scrolls it, at its deepest. */
export const EDGE_PX = 64
/** How fast it scrolls with the finger at the very edge, in CSS pixels a frame. */
export const EDGE_SPEED = 16
/** How long the edge scroll takes to build up from a pixel a frame to its full speed. */
export const EDGE_RAMP_MS = 500
/** How long a dropped row waits for its list's new order before it lets go anyway. */
export const SETTLE_MS = 1_500
/**
 * After a drag, the click its own lift-off may make is eaten, never a tap after it: the next press
 * anywhere ends that at once, and so does this much time with no click at all.
 */
export const CLICK_AFTER_MS = 500

/** One slot of the list as drawn when the row lifted, in page coordinates. */
export interface SlotBox {
  top: number
  height: number
  /** A section header: it moves aside like a row, and a row dropped on it goes under it. */
  fixed?: boolean
}

/** Where the list shows through the window, in its own coordinates. */
export interface Band {
  top: number
  bottom: number
}

export interface Scroller {
  y: () => number
  by: (dy: number) => void
}

/**
 * Where the slot `from` lands with its middle at `centre`: its index among the other slots. A
 * row passes another row at that row's middle, and a header at its top edge, so a row dropped
 * on a header goes under it (its section's top).
 */
export function dropIndex(boxes: readonly SlotBox[], from: number, centre: number): number {
  let index = 0
  boxes.forEach((box, i) => {
    if (i === from) return
    if ((box.fixed ? box.top : box.top + box.height / 2) < centre) index += 1
  })
  return index
}

/** How far slot `i` steps aside while slot `from` (of this height) is over index `to`. */
export function shiftOf(i: number, from: number, to: number, height: number): number {
  if (i > from && i <= to) return -height
  if (i < from && i >= to) return height
  return 0
}

/** Where slot `from` sits once it has landed at `to`, from where it was drawn. */
export function landedOffset(boxes: readonly SlotBox[], from: number, to: number): number {
  const own = boxes[from]
  if (to > from) return boxes[to].top + boxes[to].height - (own.top + own.height)
  if (to < from) return boxes[to].top - own.top
  return 0
}

/**
 * How deep each edge band is for the room the list shows through: `EDGE_PX`, or a sixth of the
 * room where that is less, so a phone on its side with Larger text keeps room in the middle to
 * move a row one place (review M1: 64 px bands left under two rows between them).
 */
export function edgeBand(band: Band): number {
  return Math.max(0, Math.min(EDGE_PX, (band.bottom - band.top) / 6))
}

/** How fast the list scrolls with the finger at `y`: up (below 0), down, or not at all. */
export function edgeSpeed(y: number, band: Band, edge = edgeBand(band)): number {
  const near = (depth: number) => Math.max(1, Math.round(EDGE_SPEED * Math.min(1, depth / edge)))
  if (y < band.top + edge) return -near(band.top + edge - y)
  if (y > band.bottom - edge) return near(y - (band.bottom - edge))
  return 0
}

/** The speed `held` ms after the scroll began: a pixel a frame at first, `speed` from EDGE_RAMP_MS. */
export function rampedSpeed(speed: number, held: number): number {
  const share = Number.isFinite(held) ? Math.min(1, Math.max(0, held / EDGE_RAMP_MS)) : 0
  return Math.sign(speed) * Math.max(1, Math.round(Math.abs(speed) * share))
}

/** 1st, 2nd, 3rd, 4th, 11th, 12th, 13th, 21st, ... */
export function ordinal(n: number): string {
  const tens = n % 100
  if (tens >= 11 && tens <= 13) return `${n}th`
  return `${n}${({ 1: 'st', 2: 'nd', 3: 'rd' } as Record<number, string>)[n % 10] ?? 'th'}`
}

/**
 * The part of the window the list shows through: below a bar stuck to the top (the app bar), and
 * above a bar fixed to the bottom (the bottom bar) or the Save bar of a draft (v2).
 */
export function windowBand(): Band {
  const height = window.innerHeight
  let top = 0
  let bottom = height
  for (const bar of document.querySelectorAll<HTMLElement>('nav, [data-save-bar]')) {
    const { position } = getComputedStyle(bar)
    if (position !== 'sticky' && position !== 'fixed') continue
    const box = bar.getBoundingClientRect()
    if (box.height === 0 || box.bottom <= 0 || box.top >= height) continue
    if (box.top + box.height / 2 < height / 2) top = Math.max(top, box.bottom)
    else bottom = Math.min(bottom, box.top)
  }
  return { top, bottom: Math.max(bottom, top + 2 * EDGE_PX) }
}

const WINDOW: Scroller = {
  y: () => window.scrollY,
  by: (dy) => window.scrollBy(0, dy),
}

export interface DragOptions {
  /** Every slot as drawn, top first: the rows, and any fixed slot between them (a header). */
  keys: readonly string[]
  /** The slots that never lift (section headers). */
  fixed?: ReadonlySet<string>
  /**
   * A row let go at a new place: its key and its index among the other slots. Called once a
   * drop, never for its own place. What it answers is said to a screen reader.
   */
  onDrop: (key: string, index: number) => string | undefined
  /** Where the list shows: the window below the app bar and above the bottom bar by default. */
  band?: () => Band
  scroller?: Scroller
}

interface Press {
  key: string
  pointerId: number
  x: number
  y: number
  lastY: number
  timer: ReturnType<typeof setTimeout>
}

interface Lift {
  key: string
  pointerId: number
  from: number
  to: number
  boxes: SlotBox[]
  shifts: number[]
  /** The slots as they were when it lifted: a list that changes under the finger puts it back. */
  slots: string[]
  keys: string
  startY: number
  startScroll: number
  y: number
  /** The list's own top and bottom: the row's middle stays within them, a pixel past at most. */
  top: number
  bottom: number
  band: Band
  /** How deep the edge bands are in this room (`edgeBand`). */
  edge: number
  /** Where the finger was when the row lifted. */
  liftY: number
  /**
   * Whether the top and the bottom band may scroll the list yet: once the finger has been outside
   * that band since the lift, or has moved toward that edge past the slop (review M1).
   */
  free: { up: boolean; down: boolean }
  speed: number
  /** The frame time the scroll began at, for its build-up; null while it is still. */
  rampFrom: number | null
  frame: number | null
}

type Options = Required<Omit<DragOptions, 'fixed'>> & { fixed?: ReadonlySet<string> }

/** The gesture, kept outside React so a move redraws nothing but the rows' own position. */
class Controller {
  opts: Options = { keys: [], onDrop: () => undefined, band: windowBand, scroller: WINDOW }
  private readonly els = new Map<string, HTMLElement>()
  private readonly refs = new Map<string, (el: HTMLElement | null) => void>()
  private readonly handles = new Map<string, HandleProps>()
  private list: HTMLElement | null = null
  private press: Press | null = null
  private lift: Lift | null = null
  private settle: { keys: string; timer: ReturnType<typeof setTimeout> } | null = null
  private unswallow: (() => void) | null = null

  private readonly onLifted: (key: string | null) => void
  private readonly onSaid: (words: string) => void

  constructor(onLifted: (key: string | null) => void, onSaid: (words: string) => void) {
    this.onLifted = onLifted
    this.onSaid = onSaid
  }

  readonly listRef = (el: HTMLElement | null) => {
    this.list = el
  }

  refFor(key: string) {
    let ref = this.refs.get(key)
    if (!ref) {
      ref = (el) => {
        if (el) this.els.set(key, el)
        else this.els.delete(key)
      }
      this.refs.set(key, ref)
    }
    return ref
  }

  handleFor(key: string): HandleProps {
    let props = this.handles.get(key)
    if (!props) {
      props = {
        onPointerDown: (event) => this.down(key, event),
        // A long press raises the phone's own menu; holding the handle is not that.
        onContextMenu: (event) => event.preventDefault(),
      }
      this.handles.set(key, props)
    }
    return props
  }

  /** The list drawn again: settles a drop, and puts a lifted row back if its list changed. */
  keysChanged(keys: string) {
    if (this.settle && this.settle.keys !== keys) this.unsettle()
    if (this.lift && this.lift.keys !== keys) this.putBack()
    const known = new Set(this.opts.keys)
    for (const key of this.refs.keys()) {
      if (known.has(key)) continue
      this.refs.delete(key)
      this.handles.delete(key)
    }
  }

  destroy() {
    if (this.press) this.endPress()
    if (this.lift) this.putBack()
    if (this.settle) this.unsettle()
    this.unswallow?.()
  }

  private down(key: string, event: ReactPointerEvent<HTMLElement>) {
    if (this.press || this.lift || event.button !== 0 || !event.isPrimary) return
    try {
      event.currentTarget.setPointerCapture(event.pointerId)
    } catch {
      // Not captured: the window's listeners below still follow the finger.
    }
    const { clientX: x, clientY: y, pointerId } = event
    this.press = {
      key,
      pointerId,
      x,
      y,
      lastY: y,
      timer: setTimeout(() => this.liftNow(), LIFT_MS),
    }
    window.addEventListener('pointermove', this.move, true)
    window.addEventListener('pointerup', this.up, true)
    window.addEventListener('pointercancel', this.cancel, true)
    window.addEventListener('touchmove', this.hold, { capture: true, passive: false })
  }

  private unlisten() {
    window.removeEventListener('pointermove', this.move, true)
    window.removeEventListener('pointerup', this.up, true)
    window.removeEventListener('pointercancel', this.cancel, true)
    window.removeEventListener('touchmove', this.hold, true)
    window.removeEventListener('keydown', this.key, true)
  }

  /** The finger is the handle's from the press to the drop: no scroll gesture, so no fling (L5). */
  private readonly hold = (event: TouchEvent) => {
    if (event.cancelable) event.preventDefault()
  }

  private endPress() {
    if (!this.press) return
    clearTimeout(this.press.timer)
    this.press = null
    this.unlisten()
  }

  private liftNow() {
    const press = this.press
    if (!press) return
    this.press = null
    const { keys, fixed, scroller } = this.opts
    const from = keys.indexOf(press.key)
    const at = scroller.y()
    const boxes: SlotBox[] = []
    for (const key of keys) {
      const box = this.els.get(key)?.getBoundingClientRect()
      if (!box) break
      boxes.push({ top: box.top + at, height: box.height, fixed: fixed?.has(key) })
    }
    if (from < 0 || fixed?.has(press.key) || boxes.length !== keys.length) {
      this.unlisten()
      return
    }
    const last = boxes[boxes.length - 1]
    const list = this.list?.getBoundingClientRect()
    const band = this.opts.band()
    const edge = edgeBand(band)
    const liftY = press.lastY
    this.lift = {
      key: press.key,
      pointerId: press.pointerId,
      from,
      to: from,
      boxes,
      shifts: boxes.map(() => 0),
      slots: [...keys],
      keys: keys.join(' '),
      startY: press.y,
      startScroll: at,
      y: liftY,
      top: list && list.height > 0 ? list.top + at : boxes[0].top,
      bottom: list && list.height > 0 ? list.bottom + at : last.top + last.height,
      band,
      edge,
      liftY,
      // Lifted inside a band, that band waits for the finger to say it wants to go that way.
      free: { up: liftY >= band.top + edge, down: liftY <= band.bottom - edge },
      speed: 0,
      rampFrom: null,
      frame: null,
    }
    window.addEventListener('keydown', this.key, true)
    try {
      navigator.vibrate?.(10)
    } catch {
      // No buzz on this phone.
    }
    this.onLifted(press.key)
    this.layout()
  }

  private readonly move = (event: PointerEvent) => {
    const press = this.press
    if (press && event.pointerId === press.pointerId) {
      press.lastY = event.clientY
      // It moved first: not a press. The handle took the finger, so nothing scrolls either.
      if (Math.hypot(event.clientX - press.x, event.clientY - press.y) > SLOP_PX) this.endPress()
      return
    }
    const lift = this.lift
    if (!lift || event.pointerId !== lift.pointerId) return
    lift.y = event.clientY
    this.layout()
    this.edge()
  }

  private readonly up = (event: PointerEvent) => {
    if (this.press && event.pointerId === this.press.pointerId) return this.endPress()
    const lift = this.lift
    if (!lift || event.pointerId !== lift.pointerId) return
    lift.y = event.clientY
    this.layout()
    this.drop()
  }

  private readonly cancel = (event: PointerEvent) => {
    if (this.press && event.pointerId === this.press.pointerId) return this.endPress()
    if (this.lift && event.pointerId === this.lift.pointerId) this.putBack()
  }

  private readonly key = (event: KeyboardEvent) => {
    if (event.key !== 'Escape' || !this.lift) return
    event.preventDefault()
    event.stopPropagation()
    this.putBack()
  }

  /** The lifted row under the finger, the gap where it would land, the rows aside. */
  private layout() {
    const lift = this.lift
    if (!lift) return
    const own = lift.boxes[lift.from]
    const middle = own.top + own.height / 2
    const moved = lift.y - lift.startY + this.opts.scroller.y() - lift.startScroll
    const dy = Math.min(Math.max(moved, lift.top - 1 - middle), lift.bottom + 1 - middle)
    lift.to = dropIndex(lift.boxes, lift.from, middle + dy)
    this.paint(lift, (i) => (i === lift.from ? dy : shiftOf(i, lift.from, lift.to, own.height)))
  }

  private paint(lift: Lift, shiftAt: (i: number) => number) {
    lift.boxes.forEach((_, i) => {
      const shift = shiftAt(i)
      if (shift === lift.shifts[i]) return
      lift.shifts[i] = shift
      const el = this.els.get(lift.slots[i])
      if (el) el.style.transform = shift ? `translateY(${shift}px)` : ''
    })
  }

  private clear() {
    for (const el of this.els.values()) el.style.transform = ''
  }

  private edge() {
    const lift = this.lift
    if (!lift) return
    const { y, liftY, band, edge, free } = lift
    // Out of a band, or toward its edge past the slop: from now on that band scrolls.
    if (y >= band.top + edge || liftY - y > SLOP_PX) free.up = true
    if (y <= band.bottom - edge || y - liftY > SLOP_PX) free.down = true
    const speed = edgeSpeed(y, band, edge)
    lift.speed = (speed < 0 && free.up) || (speed > 0 && free.down) ? speed : 0
    if (lift.speed === 0) lift.rampFrom = null
    else if (lift.frame === null) lift.frame = requestAnimationFrame(this.tick)
  }

  private readonly tick = (time: number) => {
    const lift = this.lift
    if (!lift) return
    lift.frame = null
    if (lift.speed === 0) return
    lift.rampFrom ??= time
    const { scroller } = this.opts
    const before = scroller.y()
    scroller.by(rampedSpeed(lift.speed, time - lift.rampFrom))
    if (scroller.y() !== before) this.layout()
    lift.frame = requestAnimationFrame(this.tick)
  }

  private stopEdge(lift: Lift) {
    if (lift.frame !== null) cancelAnimationFrame(lift.frame)
    lift.frame = null
    lift.speed = 0
    lift.rampFrom = null
  }

  private drop() {
    const lift = this.lift
    if (!lift) return
    this.stopEdge(lift)
    this.unlisten()
    this.swallowClick()
    this.lift = null
    this.onLifted(null)
    if (lift.to === lift.from) {
      this.clear()
      return
    }
    // Into the gap, and held there until the list's new order is drawn (or SETTLE_MS goes by).
    const landed = landedOffset(lift.boxes, lift.from, lift.to)
    const height = lift.boxes[lift.from].height
    this.paint(lift, (i) => (i === lift.from ? landed : shiftOf(i, lift.from, lift.to, height)))
    if (this.settle) clearTimeout(this.settle.timer)
    this.settle = { keys: lift.keys, timer: setTimeout(() => this.unsettle(), SETTLE_MS) }
    const words = this.opts.onDrop(lift.key, lift.to)
    if (words) this.onSaid(words)
  }

  private putBack() {
    const lift = this.lift
    if (!lift) return
    this.stopEdge(lift)
    this.unlisten()
    this.swallowClick()
    this.lift = null
    this.clear()
    this.onLifted(null)
  }

  private unsettle() {
    if (!this.settle) return
    clearTimeout(this.settle.timer)
    this.settle = null
    this.clear()
  }

  /**
   * The click a drag can end in lands on nothing (never on a Remove it was let go over); a new
   * press is a tap of its own, and its click goes through.
   */
  private swallowClick() {
    this.unswallow?.()
    const swallow = (event: Event) => {
      event.preventDefault()
      event.stopPropagation()
      done()
    }
    const timer = setTimeout(() => done(), CLICK_AFTER_MS)
    const done = () => {
      clearTimeout(timer)
      window.removeEventListener('click', swallow, true)
      window.removeEventListener('pointerdown', done, true)
      if (this.unswallow === done) this.unswallow = null
    }
    window.addEventListener('click', swallow, true)
    window.addEventListener('pointerdown', done, true)
    this.unswallow = done
  }
}

export interface HandleProps {
  onPointerDown: (event: ReactPointerEvent<HTMLElement>) => void
  onContextMenu: (event: ReactMouseEvent<HTMLElement>) => void
}

export interface DragArrange {
  /** The key of the row that is lifted, while one is. */
  lifted: string | null
  /** What a screen reader is told after the last drop ("RELIANCE moved to 3rd."). */
  said: string
  /** For the list itself (`ul`). */
  listRef: (el: HTMLElement | null) => void
  /** For every slot's element, rows and headers alike. */
  slot: (key: string) => {
    ref: (el: HTMLElement | null) => void
    'data-lifted': 'true' | undefined
  }
  /** For a row's handle. */
  handle: (key: string) => HandleProps
}

export function useDragArrange(options: DragOptions): DragArrange {
  const [lifted, setLifted] = useState<string | null>(null)
  const [said, setSaid] = useState('')
  const [controller] = useState(() => new Controller(setLifted, setSaid))
  controller.opts = {
    band: windowBand,
    scroller: WINDOW,
    ...options,
  }
  const keys = options.keys.join(' ')
  useLayoutEffect(() => controller.keysChanged(keys), [controller, keys])
  useEffect(() => () => controller.destroy(), [controller])
  return {
    lifted,
    said,
    listRef: controller.listRef,
    slot: (key) => ({
      ref: controller.refFor(key),
      'data-lifted': lifted === key ? 'true' : undefined,
    }),
    handle: (key) => controller.handleFor(key),
  }
}

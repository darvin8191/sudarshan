import type { FormEvent } from 'react'

/**
 * A form's own submit, which the keypad's Enter or Go raises (v0.25.0): nothing is sent and the
 * keypad is put away. For a phone sheet whose send is an order or a change of one: that needs a
 * tap on its button, which is `type="button"` so the form has nothing to submit with.
 */
export function keypadDone(event: FormEvent<HTMLFormElement>): void {
  event.preventDefault()
  const focused = document.activeElement
  if (focused instanceof HTMLElement && event.currentTarget.contains(focused)) focused.blur()
}

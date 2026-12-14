import type { FormEvent, KeyboardEvent } from 'react'

const putAway = (form: HTMLFormElement) => {
  const focused = document.activeElement
  if (focused instanceof HTMLElement && form.contains(focused)) focused.blur()
}

/**
 * For a phone sheet whose send is an order or a change of one (v0.25.0): that needs a tap on its
 * button, so the keypad's Enter or Go sends nothing and only puts the keypad away. Spread on the
 * `<form>`; the send button is `type="button"`, so the form has nothing to submit with, and its
 * boxes say `enterKeyHint="done"`. A browser raises no submit for such a form, so Enter is taken
 * at the key; the submit handler stands for anything that raises one all the same.
 */
export const keypadDone = {
  onSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault()
    putAway(event.currentTarget)
  },
  onKeyDown(event: KeyboardEvent<HTMLFormElement>): void {
    if (event.key !== 'Enter' || !(event.target instanceof HTMLInputElement)) return
    event.preventDefault()
    putAway(event.currentTarget)
  },
}

/**
 * The fields of an alert on an index's option chain (M10.2, D9): the way and the level of its
 * put-call ratio; for max pain nothing is chosen. Both say, before saving, how many of the
 * instruments alerts can follow they take. Each control is 48 dp.
 */
import type { MaxPainParams } from '@/api/marketAlerts'
import { Input } from '@/components/ui/input'
import { WarningLine } from '@/sudarshan/books/cards/parts'
import { chainRoom, OPTIONS_FOLLOWED, type PcrForm, RATIO_WORDS, ratioOf } from './chain'
import { BOX, Choices, Field, type KindFieldsProps, marksOf } from './fields'
import { useMarketAlertsState } from './useMarketAlertsState'

export function PcrKind({
  own,
  set,
  errorOf,
  invalid,
  inputId,
  instrument,
}: KindFieldsProps<PcrForm>) {
  const typed = ratioOf(own.level)
  const bad = own.level !== '' && typed === null
  const { errorAt, markAt } = marksOf(
    { level: bad ? RATIO_WORDS : null },
    errorOf,
    invalid,
    inputId
  )
  return (
    <>
      <Choices
        legend="Put-call ratio crosses"
        value={own.direction}
        options={[
          { value: 'above' as const, label: 'Above' },
          { value: 'below' as const, label: 'Below' },
          { value: 'either' as const, label: 'Either way' },
        ]}
        onPick={(direction) => set({ direction }, 'direction')}
        error={errorOf('direction')}
      />
      <Field id={inputId('level')} label="Ratio" after={errorAt('level')}>
        <Input
          id={inputId('level')}
          inputMode="decimal"
          autoComplete="off"
          placeholder="1.20"
          value={own.level}
          onChange={(event) => set({ level: event.target.value }, 'level')}
          className={BOX}
          {...markAt('level')}
        />
      </Field>
      <Room instrument={instrument} />
    </>
  )
}

export function MaxPainKind({ instrument }: KindFieldsProps<MaxPainParams>) {
  return <Room instrument={instrument} />
}

/** "Follows 43 instruments (NIFTY and 42 options). In use now: 57 of 200." */
function Room({ instrument }: Pick<KindFieldsProps<unknown>, 'instrument'>) {
  const { data } = useMarketAlertsState()
  if (!instrument) return null
  const { symbol, exchange } = instrument
  const follows = `Follows ${OPTIONS_FOLLOWED + 1} instruments: ${symbol} and the ${OPTIONS_FOLLOWED} options nearest its money.`
  if (!data) return <Said text={follows} />
  const { instruments, instruments_used: used } = data.limits
  const { adds, fits } = chainRoom(symbol, exchange, data.alerts, data.limits)
  if (adds === 0) {
    return <Said text={`${symbol}’s options are followed already, so it adds no instrument.`} />
  }
  const inUse = `${used} of the ${instruments} that alerts can follow at once are in use`
  if (fits) return <Said text={`${follows} ${inUse}.`} />
  return (
    <WarningLine
      text={`${follows} ${inUse}, so there is no room. Delete alerts you no longer need first.`}
    />
  )
}

function Said({ text }: { text: string }) {
  return <p className="text-sm font-medium text-[color:var(--text-secondary)]">{text}</p>
}

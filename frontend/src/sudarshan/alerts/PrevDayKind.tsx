/**
 * The fields of a previous-day alert (M10.2 type 2b): its high, its low or its close, and for the
 * close the way it is crossed. Each control is 48 dp.
 */
import { Choices, type KindFieldsProps } from './fields'
import type { PrevDayForm } from './prevDay'

export function PrevDayKind({ own, set, errorOf }: KindFieldsProps<PrevDayForm>) {
  return (
    <>
      <Choices
        legend="Previous day’s"
        value={own.what}
        options={[
          { value: 'high' as const, label: 'High broken' },
          { value: 'low' as const, label: 'Low broken' },
          { value: 'close' as const, label: 'Close crossed' },
        ]}
        onPick={(what) => set({ what }, 'what')}
        error={errorOf('what')}
      />
      {own.what === 'close' && (
        <Choices
          legend="Crosses the previous close"
          value={own.direction}
          options={[
            { value: 'above' as const, label: 'Above' },
            { value: 'below' as const, label: 'Below' },
            { value: 'either' as const, label: 'Either way' },
          ]}
          onPick={(direction) => set({ direction }, 'direction')}
          error={errorOf('direction')}
        />
      )}
    </>
  )
}

/** Each module kind's own fields on the form, one line a kind (kinds.ts has the rest of it). */
import type { ComponentType } from 'react'
import { MaxPainKind, PcrKind } from './ChainKinds'
import type { KindFieldsProps } from './fields'
import { IndicatorKind } from './IndicatorKind'
import { IvRankKind } from './IvRankKind'
import type { OwnKind } from './kinds'
import { PositionKind } from './PositionKind'
import { PrevDayKind } from './PrevDayKind'
import { VixRankKind } from './VixRankKind'

/** The registry draws every one the same way; only its own module knows what its fields hold. */
const held = <F,>(fields: ComponentType<KindFieldsProps<F>>) =>
  fields as unknown as ComponentType<KindFieldsProps<unknown>>

export const KIND_FIELDS: Record<OwnKind, ComponentType<KindFieldsProps<unknown>>> = {
  indicator: held(IndicatorKind),
  prev_day: held(PrevDayKind),
  position: held(PositionKind),
  pcr: held(PcrKind),
  max_pain: held(MaxPainKind),
  vix_rank: held(VixRankKind),
  iv_rank: held(IvRankKind),
}

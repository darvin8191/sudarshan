// SUDARSHAN P6 D7a: the query keys of the Family page, in one place so a write can name what it
// made stale.
export const MEMBERS_KEY = ['sudarshan', 'family-owner', 'members'] as const
export const STATE_KEY = ['sudarshan', 'family-owner', 'state'] as const
export const SHARES_KEY = ['sudarshan', 'family-owner', 'shares'] as const
export const AUDIT_KEY = ['sudarshan', 'family-owner', 'audit'] as const
/** The portfolio's side: the tab shares and every member's privacy floor (`shares_list`). */
export const PORTFOLIO_SHARES_KEY = ['sudarshan', 'family-owner', 'portfolio-shares'] as const
/** What the household's total tells one member: under the shares' key, so a share or a privacy that
 *  changed has it worked out again. */
export const totalTellsKey = (memberId: number) =>
  [...PORTFOLIO_SHARES_KEY, 'total-tells', memberId] as const
export const devicesKey = (memberId: number) =>
  ['sudarshan', 'family-owner', 'devices', memberId] as const

// SUDARSHAN v0.28.0 (D33): where the family screens live. On a member's phone they are under
// `/family`; while the owner looks at what one member sees they are under his own Family page. The
// screens write their links as the member's addresses, and this puts them where they are shown.
import { createContext, useContext } from 'react'
import { Link, type LinkProps } from 'react-router'

export const MEMBER_BASE = '/family'

export const FamilyBaseContext = createContext(MEMBER_BASE)

/** A family address where it is shown now: `/family/orders?x=1` as it is, or under the look. */
export const based = (base: string, href: string): string =>
  base === MEMBER_BASE ? href : href.replace(/^\/family(?=[/?]|$)/, base)

/** The member's address of a page shown under `base`: what its title and menu entry go by. */
export const unbased = (base: string, pathname: string): string =>
  pathname === base || pathname.startsWith(`${base}/`)
    ? `${MEMBER_BASE}${pathname.slice(base.length)}`
    : pathname

export function FamilyLink({ to, ...rest }: Omit<LinkProps, 'to'> & { to: string }) {
  return <Link to={based(useContext(FamilyBaseContext), to)} {...rest} />
}

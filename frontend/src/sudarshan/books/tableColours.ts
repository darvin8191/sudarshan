/**
 * The books' wide tables (B8: M6.6, M1.18) colour from the look's tokens, never from a fixed red or
 * green, and never by colour alone. The colours are the shared parts' own since OpenAlgo 2.0.4.4
 * (the badge's buy, sell and status variants, `PnlFigure` in LiveFigures.tsx), mapped to the D
 * look's tokens in theme.css; what is left here is how a money figure is signed.
 */

/** A money figure with its sign: a plus on a gain, the minus the formatter writes on a loss. */
export const signedMoney = (value: number, format: (value: number) => string): string =>
  `${value > 0 ? '+' : ''}${format(value)}`

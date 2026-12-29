import { type ClassValue, clsx } from 'clsx'
import { twMerge } from 'tailwind-merge'
// SUDARSHAN M20.3: rupees grouped the way Display settings ask (Indian unless changed).
import { numberLocale } from '@/sudarshan/dashboard/numberStyle'

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

/** A plain number, signed or not: nothing in it a spreadsheet could run. */
const PLAIN_NUMBER = /^[+-]?\d+(\.\d+)?$/

/**
 * Sanitize a value for CSV export to prevent formula injection.
 * Prefixes dangerous characters (=, +, -, @) with a single quote. A number is
 * left as it is: with the quote a loss is text, and a sum leaves it out.
 */
export function sanitizeCSV(value: string | number | null | undefined): string {
  if (value === null || value === undefined) return ''
  let str = String(value)
  // Prefix dangerous formula characters with a single quote
  if (/^[=+\-@]/.test(str) && typeof value !== 'number' && !PLAIN_NUMBER.test(str)) {
    str = `'${str}`
  }
  // Escape quotes and wrap in quotes if contains comma
  if (str.includes(',') || str.includes('"') || str.includes('\n')) {
    return `"${str.replace(/"/g, '""')}"`
  }
  return str
}

/**
 * Returns a currency formatter bound to the active broker.
 * - deltaexchange, coindcx → USD ($)
 * - all other brokers  → INR (₹)
 */
export function makeFormatCurrency(broker?: string | null): (value: number) => string {
  const isUSD = broker === 'deltaexchange' || broker === 'coindcx'
  return (value: number) =>
    isUSD
      ? new Intl.NumberFormat('en-US', {
          style: 'currency',
          currency: 'USD',
          minimumFractionDigits: 2,
        }).format(value)
      : new Intl.NumberFormat(numberLocale(), {
          style: 'currency',
          currency: 'INR',
          minimumFractionDigits: 2,
        }).format(value)
}

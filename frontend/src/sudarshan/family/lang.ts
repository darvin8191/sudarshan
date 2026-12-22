// SUDARSHAN v0.26.0 (M8.15 and every part the owner switches on): the words of the family's
// newer screens, in English and Gujarati, by the language on the member's own card. One row a
// line: [English, Gujarati]. A test holds every row to both columns, the same `{facts}` in each,
// and no icon in either.
//
// The menu speaks the member's language too. The screens of the first release (the books, the
// shared portfolios, sign-in, Settings) are in English for everyone still; a sentence that came
// from the server is already in the member's language where it has one (words.py, `GU`). Numbers
// are written in the same digits in both, as the bot and the prices write them.
import { useMemo } from 'react'
import { useFamilyMeOptional } from './session'
import type { Language } from './types'

const WORDS = {
  // the menu and the shell
  menuDashboard: ['Dashboard', 'ડેશબોર્ડ'],
  menuPositions: ['Positions', 'પોઝિશન'],
  menuHoldings: ['Holdings', 'હોલ્ડિંગ્સ'],
  menuWatchlist: ['Watchlist', 'વોચલિસ્ટ'],
  menuOrders: ['Orders', 'ઓર્ડર'],
  menuTrades: ['Trades', 'ટ્રેડ'],
  menuPortfolio: ['Portfolio', 'પોર્ટફોલિયો'],
  menuSettings: ['Settings', 'સેટિંગ્સ'],
  menuMore: ['More', 'વધુ'],
  noAnswer: [
    'The family view cannot be reached right now. Check the connection, then try again.',
    'ફેમિલી વ્યૂ સાથે અત્યારે જોડાણ થતું નથી. ઇન્ટરનેટ તપાસો અને ફરી પ્રયાસ કરો.',
  ],
  tryAgain: ['Try again', 'ફરી પ્રયાસ કરો'],
  // the shared lists
  listsLine: ['Lists the account owner shares with you', 'એકાઉન્ટ માલિકે તમારી સાથે શેર કરેલી યાદીઓ'],
  noLists: [
    'No list is shared with you yet. Ask the account owner.',
    'હજી કોઈ યાદી તમારી સાથે શેર કરેલી નથી. એકાઉન્ટ માલિકને પૂછો.',
  ],
  listEmpty: ['This list is empty', 'આ યાદી ખાલી છે'],
  listEmptyHint: [
    'The account owner has not added a symbol.',
    'એકાઉન્ટ માલિકે હજી કોઈ સિમ્બોલ ઉમેર્યો નથી.',
  ],
  listsSpoken: ['Lists shared with you', 'તમારી સાથે શેર કરેલી યાદીઓ'],
  // the member's own list
  ownTitle: ['My list', 'મારી યાદી'],
  ownLine: [
    'Your own list, up to {most} symbols. Names and prices only.',
    'તમારી પોતાની યાદી, {most} સિમ્બોલ સુધી. માત્ર નામ અને ભાવ.',
  ],
  ownAdd: ['Add a symbol', 'સિમ્બોલ ઉમેરો'],
  ownEmpty: ['Your list is empty', 'તમારી યાદી ખાલી છે'],
  ownEmptyHint: [
    'Add a share or an index to follow its price here.',
    'કોઈ શેર કે ઇન્ડેક્સ ઉમેરો, તેનો ભાવ અહીં દેખાશે.',
  ],
  ownFull: [
    'Your list holds {most} symbols. Take one off to add another.',
    'તમારી યાદીમાં {most} સિમ્બોલ છે. બીજો ઉમેરવા એક કાઢી નાખો.',
  ],
  ownRemove: ['Take {symbol} off your list', '{symbol} ને યાદીમાંથી કાઢો'],
  ownRemoved: ['{symbol} was taken off your list.', '{symbol} તમારી યાદીમાંથી કાઢી નાખ્યો.'],
  ownPutBack: ['Put it back', 'પાછો મૂકો'],
  // finding a symbol
  findTitle: ['Add to my list', 'મારી યાદીમાં ઉમેરો'],
  findLine: ['Shares and indices', 'શેર અને ઇન્ડેક્સ'],
  findLabel: ['Company name or symbol', 'કંપનીનું નામ કે સિમ્બોલ'],
  findHint: ['Type at least {least} letters in English.', 'અંગ્રેજીમાં ઓછામાં ઓછા {least} અક્ષર લખો.'],
  findSearching: ['Searching', 'શોધી રહ્યા છીએ'],
  findNone: [
    'No share or index matches that. Check the spelling.',
    'આ નામનો કોઈ શેર કે ઇન્ડેક્સ મળ્યો નહીં. જોડણી તપાસો.',
  ],
  findPick: ['Add {symbol}, {exchange}', '{symbol}, {exchange} ઉમેરો'],
  findOn: ['On your list', 'યાદીમાં છે'],
} as const satisfies Record<string, readonly [string, string]>

export type WordKey = keyof typeof WORDS
export type Facts = Record<string, string | number>
export type Say = (key: WordKey, facts?: Facts) => string

/** Every line, for the test that holds each to both languages. */
export const LINES: Readonly<Record<string, readonly [string, string]>> = WORDS

/** The words in one language; English where the member's is not known. */
export function wording(language: Language | null | undefined): Say {
  const column = language === 'gu' ? 1 : 0
  return (key, facts) => {
    const line: string = WORDS[key][column]
    if (!facts) return line
    return line.replace(/\{(\w+)\}/g, (whole, name: string) =>
      name in facts ? String(facts[name]) : whole
    )
  }
}

/** The words in the signed-in member's language. */
export function useSay(): Say {
  const language = useFamilyMeOptional()?.member.language
  return useMemo(() => wording(language), [language])
}

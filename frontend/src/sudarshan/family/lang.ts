// SUDARSHAN v0.27.0 (M8.15 and every part the owner switches on): the words of the family's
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
  menuChart: ['Chart', 'ચાર્ટ'],
  menuChain: ['Option chain', 'ઓપ્શન ચેઇન'],
  menuScans: ['Scans', 'સ્કેન'],
  menuJournal: ['Journal', 'જર્નલ'],
  menuGoals: ['Goals', 'લક્ષ્ય'],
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
  // the view-only chart
  chartOpen: ['Chart of {symbol}', '{symbol} નો ચાર્ટ'],
  chartIndices: ['Indices', 'ઇન્ડેક્સ'],
  chartSpan: ['Time shown', 'કેટલા સમયનું'],
  chartDay: ['Today', 'આજે'],
  chartMonths: ['6 months', '6 મહિના'],
  chartShape: ['Drawn as', 'દેખાવ'],
  chartLine: ['Line', 'લાઇન'],
  chartCandles: ['Candles', 'કેન્ડલ'],
  chartSpoken: [
    'Price of {symbol}. Use the arrow keys to read a moment.',
    '{symbol} નો ભાવ. કોઈ ક્ષણ વાંચવા એરો કી વાપરો.',
  ],
  chartReading: [
    '{time} · open {open}, high {high}, low {low}, close {close}',
    '{time} · ખૂલ્યો {open}, ઊંચો {high}, નીચો {low}, બંધ {close}',
  ],
  chartOlder: ['Prices of {day}, the last trading day.', '{day} ના ભાવ, છેલ્લો ટ્રેડિંગ દિવસ.'],
  chartSize: ['Each candle is {minutes} min.', 'દરેક કેન્ડલ {minutes} મિનિટની છે.'],
  chartWeekly: ['Each candle is one week.', 'દરેક કેન્ડલ એક અઠવાડિયાની છે.'],
  chartTouch: ['Touch the chart to read a price.', 'ભાવ વાંચવા ચાર્ટ પર આંગળી મૂકો.'],
  chartEmpty: ['No prices to draw yet', 'હજી દોરવા માટે ભાવ નથી'],
  chartEmptyHint: ['The chart fills in as prices arrive.', 'ભાવ આવતા જશે તેમ ચાર્ટ બનતો જશે.'],
  chartHistoryOff: ['Older prices are switched off on the server.', 'જૂના ભાવ સર્વર પર બંધ રાખેલા છે.'],
  chartHistoryDown: ['Older prices could not be read just now.', 'જૂના ભાવ અત્યારે વાંચી શકાયા નહીં.'],
  chartSince: [
    'This chart starts at {time}, when the family view began following this price.',
    'આ ચાર્ટ {time} થી શરૂ થાય છે, જ્યારથી ફેમિલી વ્યૂ આ ભાવ જોઈ રહ્યું છે.',
  ],
  chartFromNow: [
    'This chart fills in from now, as prices arrive.',
    'ભાવ આવતા જશે તેમ આ ચાર્ટ હવેથી બનતો જશે.',
  ],
  chartNoMonths: ['The last six months are not shown.', 'છેલ્લા છ મહિના બતાવ્યા નથી.'],
  chartTable: ['The same prices as a table', 'આ જ ભાવ કોષ્ટકમાં'],
  chartTime: ['From', 'ક્યારથી'],
  chartPrice: ['Last price', 'છેલ્લો ભાવ'],
  // the read-only option chain
  notShared: ['Not shared with you.', 'તમારી સાથે શેર કરેલું નથી.'],
  chainIndices: ['Index', 'ઇન્ડેક્સ'],
  chainExpiries: ['Expiry', 'એક્સપાયરી'],
  chainCaption: [
    'Calls on the left, puts on the right, the strikes nearest {name}.',
    'ડાબે કોલ, જમણે પુટ, {name} ની સૌથી નજીકની સ્ટ્રાઇક.',
  ],
  chainCalls: ['Calls', 'કોલ'],
  chainPuts: ['Puts', 'પુટ'],
  chainStrike: ['Strike', 'સ્ટ્રાઇક'],
  chainPrice: ['Price', 'ભાવ'],
  chainOi: ['OI', 'OI'],
  chainPcr: ['PCR {ratio}, of these {count} strikes', 'PCR {ratio}, આ {count} સ્ટ્રાઇકનો'],
  chainPcrNone: ['PCR not known yet', 'PCR હજી જાણી શકાયો નથી'],
  chainLot: ['Lot of {size}', 'લોટ {size}'],
  chainSinceClose: [
    "The small figure under OI is its change since yesterday's close.",
    'OI ની નીચેનો નાનો આંકડો ગઈકાલના બંધ પછીનો ફેરફાર છે.',
  ],
  chainSince: [
    "The small figure under OI is its change since {time}, when the family view began following it. Yesterday's figures are switched off on the server.",
    'OI ની નીચેનો નાનો આંકડો {time} પછીનો ફેરફાર છે, જ્યારથી ફેમિલી વ્યૂ તેને જોઈ રહ્યું છે. ગઈકાલના આંકડા સર્વર પર બંધ રાખેલા છે.',
  ],
  chainNearest: ['nearest to the index', 'ઇન્ડેક્સની સૌથી નજીક'],
  chainNotLoaded: [
    "Today's contracts are not on the server yet. They come after the account owner's morning login.",
    'આજના કોન્ટ્રાક્ટ હજી સર્વર પર નથી. એકાઉન્ટ માલિકના સવારના લોગિન પછી આવે છે.',
  ],
  chainNoneListed: [
    'No option of this index is trading right now.',
    'આ ઇન્ડેક્સનો કોઈ ઓપ્શન અત્યારે ટ્રેડ થતો નથી.',
  ],
  // the scans the owner shares
  scansLine: [
    'Scans the account owner shares with you. A scan is a list made at a time, not a live one.',
    'એકાઉન્ટ માલિકે શેર કરેલા સ્કેન. સ્કેન એ કોઈ એક સમયે બનેલી યાદી છે, લાઇવ યાદી નહીં.',
  ],
  scansNone: [
    'No scan is shared with you yet. Ask the account owner.',
    'હજી કોઈ સ્કેન તમારી સાથે શેર કરેલું નથી. એકાઉન્ટ માલિકને પૂછો.',
  ],
  scansOff: [
    'The screener is switched off on the server, so there is no result to show.',
    'સર્વર પર સ્ક્રીનર બંધ છે, તેથી બતાવવા માટે કોઈ પરિણામ નથી.',
  ],
  scansDown: [
    'The screener is not answering just now. Try again in a minute.',
    'સ્ક્રીનર અત્યારે જવાબ આપતું નથી. એક મિનિટ પછી ફરી પ્રયાસ કરો.',
  ],
  scanMade: ['Made today at {time}', 'આજે {time} વાગ્યે બનેલું'],
  scanMadeOn: ['Made on {day} at {time}', '{day} ના {time} વાગ્યે બનેલું'],
  scanNever: ['Not run yet', 'હજી ચાલ્યું નથી'],
  scanPaused: ['Paused by the account owner', 'એકાઉન્ટ માલિકે અટકાવ્યું છે'],
  scanFound: ['{count} found', '{count} મળ્યા'],
  scanUnchecked: ['{count} not checked', '{count} તપાસાયા નથી'],
  scanUncheckedTitle: ['Not checked ({count})', 'તપાસાયા નથી ({count})'],
  scanNotMiss: [
    'Not checked is not a miss: the scan had no answer for these.',
    'તપાસાયા નથી એટલે નાપાસ નહીં: આ માટે સ્કેન પાસે જવાબ નહોતો.',
  ],
  scanEmpty: ['Nothing matched at this time', 'આ સમયે કંઈ મળ્યું નહીં'],
  scanThen: ['Then {price}', 'ત્યારે {price}'],
  scanThenUnknown: ['Its price then is not known', 'ત્યારનો ભાવ ખબર નથી'],
  scanShown: ['The first {count} of {total} are shown.', '{total} માંથી પહેલા {count} બતાવ્યા છે.'],
  scanGone: ['This scan is no longer there', 'આ સ્કેન હવે અહીં નથી'],
  scanBack: ['All scans', 'બધા સ્કેન'],
  // the journal and one day's report
  journalLine: [
    'Trades the account owner has closed. No symbol, price or note is shown here.',
    'એકાઉન્ટ માલિકના પૂરા થયેલા ટ્રેડ. સિમ્બોલ, ભાવ કે નોંધ અહીં બતાવતા નથી.',
  ],
  journalPeriod: ['Time shown', 'કેટલા સમયનું'],
  journalToday: ['Today', 'આજે'],
  journalWeek: ['This week', 'આ અઠવાડિયે'],
  journalMonth: ['This month', 'આ મહિને'],
  journalYear: ['Since 1 April', '1 એપ્રિલથી'],
  journalTrades: ['Trades closed', 'પૂરા થયેલા ટ્રેડ'],
  journalShare: ['{percent} won', '{percent} નફામાં'],
  journalWon: ['Won', 'નફામાં'],
  journalLost: ['Lost', 'નુકસાનમાં'],
  journalFlat: ['Flat', 'સરભર'],
  journalNet: ['Net, after charges', 'ચોખ્ખું, ચાર્જ પછી'],
  journalGross: ['Before charges', 'ચાર્જ પહેલાં'],
  journalCharges: ['Charges', 'ચાર્જ'],
  journalEstimated: [
    "The charges are an estimate until the broker's own figures are in.",
    'બ્રોકરના પોતાના આંકડા આવે ત્યાં સુધી ચાર્જ અંદાજિત છે.',
  ],
  journalMissingOne: [
    '1 trade is on an exchange whose charges are not estimated, so none are counted for it.',
    '1 ટ્રેડ એવા એક્સચેન્જ પર છે જેના ચાર્જનો અંદાજ નથી, તેથી તેના ચાર્જ ગણ્યા નથી.',
  ],
  journalMissing: [
    '{count} trades are on an exchange whose charges are not estimated, so none are counted for them.',
    '{count} ટ્રેડ એવા એક્સચેન્જ પર છે જેના ચાર્જનો અંદાજ નથી, તેથી તેમના ચાર્જ ગણ્યા નથી.',
  ],
  journalMissingSome: [
    'Some trades are on an exchange whose charges are not estimated, so none are counted for them.',
    'અમુક ટ્રેડ એવા એક્સચેન્જ પર છે જેના ચાર્જનો અંદાજ નથી, તેથી તેમના ચાર્જ ગણ્યા નથી.',
  ],
  journalDays: ['Day by day', 'દિવસ પ્રમાણે'],
  journalOneTrade: ['1 trade', '1 ટ્રેડ'],
  journalManyTrades: ['{count} trades', '{count} ટ્રેડ'],
  journalDayWon: ['{count} won', '{count} નફામાં'],
  journalReport: ['Report of {day}', '{day} નો અહેવાલ'],
  journalBack: ['All days', 'બધા દિવસ'],
  journalNone: ['No trade was closed in this time', 'આ સમયમાં કોઈ ટ્રેડ પૂરો થયો નથી'],
  journalNoPnl: [
    'Profit and loss is hidden from you, so what won and lost is not shown.',
    'નફો-નુકસાન તમારાથી છુપાવેલું છે, તેથી કેટલા ટ્રેડ નફામાં કે નુકસાનમાં ગયા તે બતાવ્યું નથી.',
  ],
  journalNoOrders: [
    'Orders are hidden from you, so the number of trades is not shown, nor how many won or lost.',
    'ઓર્ડર તમારાથી છુપાવેલા છે, તેથી ટ્રેડની સંખ્યા અને કેટલા નફામાં કે નુકસાનમાં ગયા તે બતાવ્યું નથી.',
  ],
  journalOff: [
    'The journal is switched off on the server, so there is nothing to show.',
    'સર્વર પર જર્નલ બંધ છે, તેથી બતાવવા માટે કંઈ નથી.',
  ],
  journalDown: [
    'The journal is not answering just now. Try again in a minute.',
    'જર્નલ અત્યારે જવાબ આપતું નથી. એક મિનિટ પછી ફરી પ્રયાસ કરો.',
  ],
  countedAt: ['Counted at {time}', '{time} વાગ્યે ગણેલું'],
  // the goals the owner shares
  goalsLine: ['Goals the account owner shares with you.', 'એકાઉન્ટ માલિકે તમારી સાથે શેર કરેલાં લક્ષ્ય.'],
  goalsNone: [
    'No goal is shared with you yet. Ask the account owner.',
    'હજી કોઈ લક્ષ્ય તમારી સાથે શેર કરેલું નથી. એકાઉન્ટ માલિકને પૂછો.',
  ],
  goalsOff: [
    'Goals are switched off on the server, so there is nothing to show.',
    'સર્વર પર લક્ષ્ય બંધ છે, તેથી બતાવવા માટે કંઈ નથી.',
  ],
  goalsDown: [
    'The portfolio is not answering just now. Try again in a minute.',
    'પોર્ટફોલિયો અત્યારે જવાબ આપતો નથી. એક મિનિટ પછી ફરી પ્રયાસ કરો.',
  ],
  goalsNoPnl: [
    'Profit and loss is hidden from you, so how far each goal has come is not shown.',
    'નફો-નુકસાન તમારાથી છુપાવેલું છે, તેથી દરેક લક્ષ્ય કેટલે પહોંચ્યું તે બતાવ્યું નથી.',
  ],
  goalOf: ['{value} of {target}', '{target} માંથી {value}'],
  goalBy: ['By {month}', '{month} સુધીમાં'],
  goalMonths: ['{count} months left', '{count} મહિના બાકી'],
  goalOneMonth: ['1 month left', '1 મહિનો બાકી'],
  goalLastMonth: ['less than a month left', 'એક મહિનાથી ઓછો સમય બાકી'],
  goalPast: ['Its date, {month}, has passed', 'તેની તારીખ, {month}, વીતી ગઈ છે'],
  goalOnTrack: ['On track to reach it by then', 'ત્યાં સુધીમાં પહોંચી જાય તેવી ગતિ છે'],
  goalNeedsMore: [
    'Needs something added every month to reach it by then',
    'ત્યાં સુધીમાં પહોંચવા દર મહિને કંઈક ઉમેરવું પડશે',
  ],
  goalAdd: ['About {amount} to add every month', 'દર મહિને લગભગ {amount} ઉમેરવા પડે'],
  goalProblem: [
    "This goal's figures could not be worked out just now.",
    'આ લક્ષ્યના આંકડા અત્યારે ગણી શકાયા નથી.',
  ],
  goalNoPercent: [
    'How far it has come is not shared with you.',
    'તે કેટલું આગળ વધ્યું છે તે તમારી સાથે શેર કરેલું નથી.',
  ],
  goalPartial: [
    'Part of what this goal counted is no longer there, so it may read low.',
    'આ લક્ષ્યમાં ગણાતો અમુક ભાગ હવે નથી, તેથી તે ઓછું દેખાઈ શકે.',
  ],
  // TRINETRA's reading of the market
  regimeTitle: ['Market reading', 'બજારનું રીડિંગ'],
  regimeBull: ['Bullish', 'તેજી તરફી'],
  regimeBear: ['Bearish', 'મંદી તરફી'],
  regimeNeutral: ['Neutral', 'તટસ્થ'],
  regimeSince: ['since {time}', '{time} થી'],
  regimeNoData: ['No data for this one', 'આના માટે ડેટા નથી'],
  regimeDegraded: ['Read from incomplete data', 'અધૂરા ડેટા પરથી'],
  regimeReadAt: ['Read by TRINETRA at {time}.', 'TRINETRA એ {time} વાગ્યે વાંચેલું.'],
  regimeNotAdvice: ['It is not advice to trade.', 'આ ટ્રેડ કરવાની સલાહ નથી.'],
  regimeStale: [
    'TRINETRA has not published since {time}. This is its last reading, not the market now.',
    'TRINETRA એ {time} પછી કંઈ મોકલ્યું નથી. આ તેનું છેલ્લું રીડિંગ છે, અત્યારનું બજાર નહીં.',
  ],
  regimeStopped: [
    'TRINETRA was stopped at {time}. This is its last reading, not the market now.',
    'TRINETRA {time} વાગ્યે બંધ કરાયું છે. આ તેનું છેલ્લું રીડિંગ છે, અત્યારનું બજાર નહીં.',
  ],
  // the household's net worth, where the owner switched it on (v0.28.0)
  householdTitle: ["The household's net worth", 'પરિવારની ચોખ્ખી સંપત્તિ'],
  householdAt: [
    'What the family owns less its loans, at the close of {day}.',
    '{day} ના બંધ ભાવે પરિવારની સંપત્તિ, લોન બાદ કરીને.',
  ],
  householdNoCash: [
    'The cash in the trading account is not in it.',
    'ટ્રેડિંગ એકાઉન્ટની રોકડ આમાં ગણી નથી.',
  ],
  householdNoPnl: [
    'Profit and loss is hidden from you, so this is hidden too.',
    'નફો-નુકસાન તમારાથી છુપાવેલું છે, તેથી આ પણ છુપાવેલું છે.',
  ],
  householdNone: [
    'There is no closing figure yet. It appears here after a market close.',
    'હજી બંધ ભાવનો આંકડો નથી. બજાર બંધ થયા પછી તે અહીં દેખાશે.',
  ],
  householdOff: [
    'The portfolio is switched off on the server, so there is nothing to show.',
    'સર્વર પર પોર્ટફોલિયો બંધ છે, તેથી બતાવવા માટે કંઈ નથી.',
  ],
  householdReading: ['Reading the figure', 'આંકડો વાંચી રહ્યા છીએ'],
  // the account's funds, for a member they are shown to
  fundsTitle: ['Funds', 'ફંડ'],
  fundsFree: ['Available to trade', 'ટ્રેડ માટે ઉપલબ્ધ'],
  fundsCash: ['Cash', 'રોકડ'],
  fundsPledge: ['Against pledged holdings', 'ગીરવે મૂકેલા હોલ્ડિંગ્સ સામે'],
  fundsUsed: ['Margin in use', 'વપરાતું માર્જિન'],
  fundsRead: ['Read at {time}', '{time} વાગ્યે વાંચેલું'],
  fundsReading: ['Reading the account', 'એકાઉન્ટ વાંચી રહ્યા છીએ'],
  fundsUnread: ['The funds could not be read just now.', 'ફંડ અત્યારે વાંચી શકાયું નથી.'],
  fundsNoPnl: [
    'Profit and loss is hidden from you, and the balance moves with it, so it is hidden too.',
    'નફો-નુકસાન તમારાથી છુપાવેલું છે અને બેલેન્સ તેની સાથે બદલાય છે, તેથી તે પણ છુપાવેલું છે.',
  ],
  chainNoSpot: [
    'Waiting for the price of the index. The strikes appear when it comes.',
    'ઇન્ડેક્સના ભાવની રાહ જોઈએ છીએ. તે આવે એટલે સ્ટ્રાઇક દેખાશે.',
  ],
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

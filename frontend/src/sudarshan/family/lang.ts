// SUDARSHAN v0.27.0 (M8.15 and every part the owner switches on): the words of the family's
// newer screens, in English, Gujarati and Hinglish (v0.29.0), by the language on the member's own
// card. One row a line: [English, Gujarati, Hinglish]. A test holds every row to every column, the
// same `{facts}` in each, and no icon in any.
//
// Hinglish is Hindi in Latin letters as a relative writes it on WhatsApp: "aap", short, "bhav" for
// a price, "phir try karein" for "try again", and the trading words, days and months in English.
// The bot and the service speak it the same way (`bot_words.py`, `words.py`).
//
// The menu speaks the member's language too. The screens of the first release (the books, the
// shared portfolios, sign-in, Settings) are in English for everyone still; a sentence that came
// from the server is already in the member's language where it has one (words.py, `GU` and `HI`).
// Numbers are written in the same digits in each, as the bot and the prices write them.
import { useMemo } from 'react'
import { useFamilyMeOptional } from './session'
import type { Language } from './types'

const WORDS = {
  // the menu and the shell
  menuDashboard: ['Dashboard', 'ડેશબોર્ડ', 'Dashboard'],
  menuPositions: ['Positions', 'પોઝિશન', 'Positions'],
  menuHoldings: ['Holdings', 'હોલ્ડિંગ્સ', 'Holdings'],
  menuWatchlist: ['Watchlist', 'વોચલિસ્ટ', 'Watchlist'],
  menuOrders: ['Orders', 'ઓર્ડર', 'Orders'],
  menuTrades: ['Trades', 'ટ્રેડ', 'Trades'],
  menuPortfolio: ['Portfolio', 'પોર્ટફોલિયો', 'Portfolio'],
  menuChart: ['Chart', 'ચાર્ટ', 'Chart'],
  menuChain: ['Option chain', 'ઓપ્શન ચેઇન', 'Option chain'],
  menuScans: ['Scans', 'સ્કેન', 'Scans'],
  menuJournal: ['Journal', 'જર્નલ', 'Journal'],
  menuGoals: ['Goals', 'લક્ષ્ય', 'Goals'],
  menuSettings: ['Settings', 'સેટિંગ્સ', 'Settings'],
  menuMore: ['More', 'વધુ', 'More'],
  noAnswer: [
    'The family view cannot be reached right now. Check the connection, then try again.',
    'ફેમિલી વ્યૂ સાથે અત્યારે જોડાણ થતું નથી. ઇન્ટરનેટ તપાસો અને ફરી પ્રયાસ કરો.',
    'Family view se abhi connect nahi ho raha. Internet check karke phir try karein.',
  ],
  tryAgain: ['Try again', 'ફરી પ્રયાસ કરો', 'Phir try karein'],
  // the shared lists
  listsLine: [
    'Lists the account owner shares with you',
    'એકાઉન્ટ માલિકે તમારી સાથે શેર કરેલી યાદીઓ',
    'Account owner ki share ki hui lists',
  ],
  noLists: [
    'No list is shared with you yet. Ask the account owner.',
    'હજી કોઈ યાદી તમારી સાથે શેર કરેલી નથી. એકાઉન્ટ માલિકને પૂછો.',
    'Abhi koi list aapke saath share nahi ki gayi. Account owner se pooch lein.',
  ],
  listEmpty: ['This list is empty', 'આ યાદી ખાલી છે', 'Yeh list khaali hai'],
  listEmptyHint: [
    'The account owner has not added a symbol.',
    'એકાઉન્ટ માલિકે હજી કોઈ સિમ્બોલ ઉમેર્યો નથી.',
    'Account owner ne abhi koi symbol add nahi kiya.',
  ],
  listsSpoken: [
    'Lists shared with you',
    'તમારી સાથે શેર કરેલી યાદીઓ',
    'Aapke saath share ki hui lists',
  ],
  // the member's own list
  ownTitle: ['My list', 'મારી યાદી', 'Meri list'],
  ownLine: [
    'Your own list, up to {most} symbols. Names and prices only.',
    'તમારી પોતાની યાદી, {most} સિમ્બોલ સુધી. માત્ર નામ અને ભાવ.',
    'Aapki apni list, {most} symbols tak. Sirf naam aur bhav.',
  ],
  ownAdd: ['Add a symbol', 'સિમ્બોલ ઉમેરો', 'Symbol add karein'],
  ownEmpty: ['Your list is empty', 'તમારી યાદી ખાલી છે', 'Aapki list khaali hai'],
  ownEmptyHint: [
    'Add a share or an index to follow its price here.',
    'કોઈ શેર કે ઇન્ડેક્સ ઉમેરો, તેનો ભાવ અહીં દેખાશે.',
    'Koi share ya index add karein, uska bhav yahan dikhega.',
  ],
  ownFull: [
    'Your list holds {most} symbols. Take one off to add another.',
    'તમારી યાદીમાં {most} સિમ્બોલ છે. બીજો ઉમેરવા એક કાઢી નાખો.',
    'Aapki list mein {most} symbols hain. Naya add karne ke liye ek hata dein.',
  ],
  ownRemove: [
    'Take {symbol} off your list',
    '{symbol} ને યાદીમાંથી કાઢો',
    '{symbol} ko list se hatayein',
  ],
  ownRemoved: [
    '{symbol} was taken off your list.',
    '{symbol} તમારી યાદીમાંથી કાઢી નાખ્યો.',
    '{symbol} aapki list se hat gaya.',
  ],
  ownPutBack: ['Put it back', 'પાછો મૂકો', 'Wapas rakhein'],
  // finding a symbol
  findTitle: ['Add to my list', 'મારી યાદીમાં ઉમેરો', 'Meri list mein add karein'],
  findLine: ['Shares and indices', 'શેર અને ઇન્ડેક્સ', 'Shares aur index'],
  findLabel: ['Company name or symbol', 'કંપનીનું નામ કે સિમ્બોલ', 'Company ka naam ya symbol'],
  findHint: [
    'Type at least {least} letters in English.',
    'અંગ્રેજીમાં ઓછામાં ઓછા {least} અક્ષર લખો.',
    'English mein kam se kam {least} letter likhein.',
  ],
  findSearching: ['Searching', 'શોધી રહ્યા છીએ', 'Dhoondh rahe hain'],
  findNone: [
    'No share or index matches that. Check the spelling.',
    'આ નામનો કોઈ શેર કે ઇન્ડેક્સ મળ્યો નહીં. જોડણી તપાસો.',
    'Is naam ka koi share ya index nahi mila. Spelling check karein.',
  ],
  findPick: [
    'Add {symbol}, {exchange}',
    '{symbol}, {exchange} ઉમેરો',
    '{symbol}, {exchange} add karein',
  ],
  findOn: ['On your list', 'યાદીમાં છે', 'List mein hai'],
  // the view-only chart
  chartOpen: ['Chart of {symbol}', '{symbol} નો ચાર્ટ', '{symbol} ka chart'],
  chartIndices: ['Indices', 'ઇન્ડેક્સ', 'Index'],
  chartSpan: ['Time shown', 'કેટલા સમયનું', 'Kitne time ka'],
  chartDay: ['Today', 'આજે', 'Aaj'],
  chartMonths: ['6 months', '6 મહિના', '6 mahine'],
  chartShape: ['Drawn as', 'દેખાવ', 'Chart ka style'],
  chartLine: ['Line', 'લાઇન', 'Line'],
  chartCandles: ['Candles', 'કેન્ડલ', 'Candles'],
  chartSpoken: [
    'Price of {symbol}. Use the arrow keys to read a moment.',
    '{symbol} નો ભાવ. કોઈ ક્ષણ વાંચવા એરો કી વાપરો.',
    '{symbol} ka bhav. Kisi ek time ka bhav jaanne ke liye arrow keys dabayein.',
  ],
  chartReading: [
    '{time} · open {open}, high {high}, low {low}, close {close}',
    '{time} · ખૂલ્યો {open}, ઊંચો {high}, નીચો {low}, બંધ {close}',
    '{time} · open {open}, high {high}, low {low}, close {close}',
  ],
  chartOlder: [
    'Prices of {day}, the last trading day.',
    '{day} ના ભાવ, છેલ્લો ટ્રેડિંગ દિવસ.',
    'Yeh bhav {day} ke hain, pichhle trading day ke.',
  ],
  chartSize: [
    'Each candle is {minutes} min.',
    'દરેક કેન્ડલ {minutes} મિનિટની છે.',
    'Har candle {minutes} minute ki hai.',
  ],
  chartWeekly: [
    'Each candle is one week.',
    'દરેક કેન્ડલ એક અઠવાડિયાની છે.',
    'Har candle ek hafte ki hai.',
  ],
  chartTouch: [
    'Touch the chart to read a price.',
    'ભાવ વાંચવા ચાર્ટ પર આંગળી મૂકો.',
    'Bhav dekhne ke liye chart par ungli rakhein.',
  ],
  chartEmpty: [
    'No prices to draw yet',
    'હજી દોરવા માટે ભાવ નથી',
    'Chart banane ke liye abhi bhav nahi hain',
  ],
  chartEmptyHint: [
    'The chart fills in as prices arrive.',
    'ભાવ આવતા જશે તેમ ચાર્ટ બનતો જશે.',
    'Jaise jaise bhav aayenge, chart banta jayega.',
  ],
  chartHistoryOff: [
    'Older prices are switched off on the server.',
    'જૂના ભાવ સર્વર પર બંધ રાખેલા છે.',
    'Purane bhav server par band rakhe hain.',
  ],
  chartHistoryDown: [
    'Older prices could not be read just now.',
    'જૂના ભાવ અત્યારે વાંચી શકાયા નહીં.',
    'Purane bhav abhi nahi mil paye.',
  ],
  chartSince: [
    'This chart starts at {time}, when the family view began following this price.',
    'આ ચાર્ટ {time} થી શરૂ થાય છે, જ્યારથી ફેમિલી વ્યૂ આ ભાવ જોઈ રહ્યું છે.',
    'Yeh chart {time} se shuru hota hai, jab se family view ne yeh bhav dekhna shuru kiya.',
  ],
  chartFromNow: [
    'This chart fills in from now, as prices arrive.',
    'ભાવ આવતા જશે તેમ આ ચાર્ટ હવેથી બનતો જશે.',
    'Yeh chart ab se banega, jaise jaise bhav aayenge.',
  ],
  chartNoMonths: [
    'The last six months are not shown.',
    'છેલ્લા છ મહિના બતાવ્યા નથી.',
    'Pichhle 6 mahine nahi dikhaye gaye hain.',
  ],
  chartTable: ['The same prices as a table', 'આ જ ભાવ કોષ્ટકમાં', 'Yahi bhav table mein'],
  chartTime: ['From', 'ક્યારથી', 'Kab se'],
  chartPrice: ['Last price', 'છેલ્લો ભાવ', 'Aakhri bhav'],
  // the read-only option chain
  notShared: [
    'Not shared with you.',
    'તમારી સાથે શેર કરેલું નથી.',
    'Yeh aapke saath share nahi kiya gaya hai.',
  ],
  chainIndices: ['Index', 'ઇન્ડેક્સ', 'Index'],
  chainExpiries: ['Expiry', 'એક્સપાયરી', 'Expiry'],
  chainCaption: [
    'Calls on the left, puts on the right, the strikes nearest {name}.',
    'ડાબે કોલ, જમણે પુટ, {name} ની સૌથી નજીકની સ્ટ્રાઇક.',
    'Left mein calls, right mein puts, {name} ke sabse paas ke strikes.',
  ],
  chainCalls: ['Calls', 'કોલ', 'Calls'],
  chainPuts: ['Puts', 'પુટ', 'Puts'],
  chainStrike: ['Strike', 'સ્ટ્રાઇક', 'Strike'],
  chainPrice: ['Price', 'ભાવ', 'Bhav'],
  chainOi: ['OI', 'OI', 'OI'],
  chainPcr: [
    'PCR {ratio}, of these {count} strikes',
    'PCR {ratio}, આ {count} સ્ટ્રાઇકનો',
    'PCR {ratio}, yahan ke {count} strikes ka',
  ],
  chainPcrNone: ['PCR not known yet', 'PCR હજી જાણી શકાયો નથી', 'PCR abhi pata nahi'],
  chainLot: ['Lot of {size}', 'લોટ {size}', 'Lot {size}'],
  chainSinceClose: [
    "The small figure under OI is its change since yesterday's close.",
    'OI ની નીચેનો નાનો આંકડો ગઈકાલના બંધ પછીનો ફેરફાર છે.',
    'OI ke neeche ka chhota figure kal ke close ke baad ka change hai.',
  ],
  chainSince: [
    "The small figure under OI is its change since {time}, when the family view began following it. Yesterday's figures are switched off on the server.",
    'OI ની નીચેનો નાનો આંકડો {time} પછીનો ફેરફાર છે, જ્યારથી ફેમિલી વ્યૂ તેને જોઈ રહ્યું છે. ગઈકાલના આંકડા સર્વર પર બંધ રાખેલા છે.',
    'OI ke neeche ka chhota figure {time} ke baad ka change hai, jab se family view ne ise dekhna shuru kiya. Kal ke figures server par band rakhe hain.',
  ],
  chainNearest: ['nearest to the index', 'ઇન્ડેક્સની સૌથી નજીક', 'index ke sabse paas'],
  chainNotLoaded: [
    "Today's contracts are not on the server yet. They come after the account owner's morning login.",
    'આજના કોન્ટ્રાક્ટ હજી સર્વર પર નથી. એકાઉન્ટ માલિકના સવારના લોગિન પછી આવે છે.',
    'Aaj ke contracts abhi server par nahi aaye. Account owner ke subah login karne ke baad aate hain.',
  ],
  chainNoneListed: [
    'No option of this index is trading right now.',
    'આ ઇન્ડેક્સનો કોઈ ઓપ્શન અત્યારે ટ્રેડ થતો નથી.',
    'Is index ka koi option abhi trade nahi ho raha.',
  ],
  // the scans the owner shares
  scansLine: [
    'Scans the account owner shares with you. A scan is a list made at a time, not a live one.',
    'એકાઉન્ટ માલિકે શેર કરેલા સ્કેન. સ્કેન એ કોઈ એક સમયે બનેલી યાદી છે, લાઇવ યાદી નહીં.',
    'Account owner ke share kiye hue scans. Scan ek time par bani hui list hai, live list nahi.',
  ],
  scansNone: [
    'No scan is shared with you yet. Ask the account owner.',
    'હજી કોઈ સ્કેન તમારી સાથે શેર કરેલું નથી. એકાઉન્ટ માલિકને પૂછો.',
    'Abhi koi scan aapke saath share nahi kiya gaya. Account owner se pooch lein.',
  ],
  scansOff: [
    'The screener is switched off on the server, so there is no result to show.',
    'સર્વર પર સ્ક્રીનર બંધ છે, તેથી બતાવવા માટે કોઈ પરિણામ નથી.',
    'Screener server par band hai, isliye dikhane ke liye koi result nahi hai.',
  ],
  scansDown: [
    'The screener is not answering just now. Try again in a minute.',
    'સ્ક્રીનર અત્યારે જવાબ આપતું નથી. એક મિનિટ પછી ફરી પ્રયાસ કરો.',
    'Screener abhi jawab nahi de raha. Ek minute baad phir try karein.',
  ],
  scanMade: ['Made today at {time}', 'આજે {time} વાગ્યે બનેલું', 'Aaj {time} baje bana'],
  scanMadeOn: ['Made on {day} at {time}', '{day} ના {time} વાગ્યે બનેલું', '{day} ko {time} baje bana'],
  scanNever: ['Not run yet', 'હજી ચાલ્યું નથી', 'Abhi tak chala nahi'],
  scanPaused: [
    'Paused by the account owner',
    'એકાઉન્ટ માલિકે અટકાવ્યું છે',
    'Account owner ne rok rakha hai',
  ],
  scanFound: ['{count} found', '{count} મળ્યા', '{count} mile'],
  scanUnchecked: ['{count} not checked', '{count} તપાસાયા નથી', '{count} check nahi hue'],
  scanUncheckedTitle: [
    'Not checked ({count})',
    'તપાસાયા નથી ({count})',
    'Check nahi hue ({count})',
  ],
  scanNotMiss: [
    'Not checked is not a miss: the scan had no answer for these.',
    'તપાસાયા નથી એટલે નાપાસ નહીં: આ માટે સ્કેન પાસે જવાબ નહોતો.',
    'Check nahi hue ka matlab fail nahi: inke liye scan ke paas jawab nahi tha.',
  ],
  scanEmpty: ['Nothing matched at this time', 'આ સમયે કંઈ મળ્યું નહીં', 'Us time kuch nahi mila'],
  scanThen: ['Then {price}', 'ત્યારે {price}', 'Us time {price}'],
  scanThenUnknown: [
    'Its price then is not known',
    'ત્યારનો ભાવ ખબર નથી',
    'Us time ka bhav pata nahi',
  ],
  scanShown: [
    'The first {count} of {total} are shown.',
    '{total} માંથી પહેલા {count} બતાવ્યા છે.',
    '{total} mein se pehle {count} dikhaye hain.',
  ],
  scanGone: ['This scan is no longer there', 'આ સ્કેન હવે અહીં નથી', 'Yeh scan ab yahan nahi hai'],
  scanBack: ['All scans', 'બધા સ્કેન', 'Saare scans'],
  // the journal and one day's report
  journalLine: [
    'Trades the account owner has closed. No symbol, price or note is shown here.',
    'એકાઉન્ટ માલિકના પૂરા થયેલા ટ્રેડ. સિમ્બોલ, ભાવ કે નોંધ અહીં બતાવતા નથી.',
    'Account owner ke poore ho chuke trades. Yahan symbol, bhav ya note nahi dikhte.',
  ],
  journalPeriod: ['Time shown', 'કેટલા સમયનું', 'Kitne time ka'],
  journalToday: ['Today', 'આજે', 'Aaj'],
  journalWeek: ['This week', 'આ અઠવાડિયે', 'Is hafte'],
  journalMonth: ['This month', 'આ મહિને', 'Is mahine'],
  journalYear: ['Since 1 April', '1 એપ્રિલથી', '1 April se'],
  journalTrades: ['Trades closed', 'પૂરા થયેલા ટ્રેડ', 'Poore hue trades'],
  journalShare: ['{percent} won', '{percent} નફામાં', '{percent} profit mein'],
  journalWon: ['Won', 'નફામાં', 'Profit mein'],
  journalLost: ['Lost', 'નુકસાનમાં', 'Loss mein'],
  journalFlat: ['Flat', 'સરભર', 'Barabar'],
  journalNet: ['Net, after charges', 'ચોખ્ખું, ચાર્જ પછી', 'Net, charges ke baad'],
  journalGross: ['Before charges', 'ચાર્જ પહેલાં', 'Charges se pehle'],
  journalCharges: ['Charges', 'ચાર્જ', 'Charges'],
  journalEstimated: [
    "The charges are an estimate until the broker's own figures are in.",
    'બ્રોકરના પોતાના આંકડા આવે ત્યાં સુધી ચાર્જ અંદાજિત છે.',
    'Jab tak broker ke apne figures nahi aate, charges andaaze se hain.',
  ],
  journalMissingOne: [
    '1 trade is on an exchange whose charges are not estimated, so none are counted for it.',
    '1 ટ્રેડ એવા એક્સચેન્જ પર છે જેના ચાર્જનો અંદાજ નથી, તેથી તેના ચાર્જ ગણ્યા નથી.',
    '1 trade aise exchange par hai jiske charges ka andaaza nahi hai, isliye uske charges gine nahi hain.',
  ],
  journalMissing: [
    '{count} trades are on an exchange whose charges are not estimated, so none are counted for them.',
    '{count} ટ્રેડ એવા એક્સચેન્જ પર છે જેના ચાર્જનો અંદાજ નથી, તેથી તેમના ચાર્જ ગણ્યા નથી.',
    '{count} trades aise exchange par hain jiske charges ka andaaza nahi hai, isliye unke charges gine nahi hain.',
  ],
  journalMissingSome: [
    'Some trades are on an exchange whose charges are not estimated, so none are counted for them.',
    'અમુક ટ્રેડ એવા એક્સચેન્જ પર છે જેના ચાર્જનો અંદાજ નથી, તેથી તેમના ચાર્જ ગણ્યા નથી.',
    'Kuch trades aise exchange par hain jiske charges ka andaaza nahi hai, isliye unke charges gine nahi hain.',
  ],
  journalDays: ['Day by day', 'દિવસ પ્રમાણે', 'Din ke hisaab se'],
  journalOneTrade: ['1 trade', '1 ટ્રેડ', '1 trade'],
  journalManyTrades: ['{count} trades', '{count} ટ્રેડ', '{count} trades'],
  journalDayWon: ['{count} won', '{count} નફામાં', '{count} profit mein'],
  journalReport: ['Report of {day}', '{day} નો અહેવાલ', '{day} ki report'],
  journalBack: ['All days', 'બધા દિવસ', 'Saare din'],
  journalNone: [
    'No trade was closed in this time',
    'આ સમયમાં કોઈ ટ્રેડ પૂરો થયો નથી',
    'Is dauraan koi trade poora nahi hua',
  ],
  journalNoPnl: [
    'Profit and loss is hidden from you, so what won and lost is not shown.',
    'નફો-નુકસાન તમારાથી છુપાવેલું છે, તેથી કેટલા ટ્રેડ નફામાં કે નુકસાનમાં ગયા તે બતાવ્યું નથી.',
    'P&L aapko dikhaya nahi jaata, isliye yeh bhi nahi dikhta ki kitne trades profit mein rahe aur kitne loss mein.',
  ],
  journalNoOrders: [
    'Orders are hidden from you, so the number of trades is not shown, nor how many won or lost.',
    'ઓર્ડર તમારાથી છુપાવેલા છે, તેથી ટ્રેડની સંખ્યા અને કેટલા નફામાં કે નુકસાનમાં ગયા તે બતાવ્યું નથી.',
    'Orders aapko dikhaye nahi jaate, isliye trades ki ginti nahi dikhti, na yeh ki kitne profit ya loss mein rahe.',
  ],
  journalOff: [
    'The journal is switched off on the server, so there is nothing to show.',
    'સર્વર પર જર્નલ બંધ છે, તેથી બતાવવા માટે કંઈ નથી.',
    'Journal server par band hai, isliye dikhane ke liye kuch nahi hai.',
  ],
  journalDown: [
    'The journal is not answering just now. Try again in a minute.',
    'જર્નલ અત્યારે જવાબ આપતું નથી. એક મિનિટ પછી ફરી પ્રયાસ કરો.',
    'Journal abhi jawab nahi de raha. Ek minute baad phir try karein.',
  ],
  countedAt: ['Counted at {time}', '{time} વાગ્યે ગણેલું', '{time} baje tak ka hisaab'],
  // the goals the owner shares
  goalsLine: [
    'Goals the account owner shares with you.',
    'એકાઉન્ટ માલિકે તમારી સાથે શેર કરેલાં લક્ષ્ય.',
    'Account owner ke share kiye hue goals.',
  ],
  goalsNone: [
    'No goal is shared with you yet. Ask the account owner.',
    'હજી કોઈ લક્ષ્ય તમારી સાથે શેર કરેલું નથી. એકાઉન્ટ માલિકને પૂછો.',
    'Abhi koi goal aapke saath share nahi kiya gaya. Account owner se pooch lein.',
  ],
  goalsOff: [
    'Goals are switched off on the server, so there is nothing to show.',
    'સર્વર પર લક્ષ્ય બંધ છે, તેથી બતાવવા માટે કંઈ નથી.',
    'Goals server par band hain, isliye dikhane ke liye kuch nahi hai.',
  ],
  goalsDown: [
    'The portfolio is not answering just now. Try again in a minute.',
    'પોર્ટફોલિયો અત્યારે જવાબ આપતો નથી. એક મિનિટ પછી ફરી પ્રયાસ કરો.',
    'Portfolio abhi jawab nahi de raha. Ek minute baad phir try karein.',
  ],
  goalsNoPnl: [
    'Profit and loss is hidden from you, so how far each goal has come is not shown.',
    'નફો-નુકસાન તમારાથી છુપાવેલું છે, તેથી દરેક લક્ષ્ય કેટલે પહોંચ્યું તે બતાવ્યું નથી.',
    'P&L aapko dikhaya nahi jaata, isliye yeh bhi nahi dikhta ki kaunsa goal kahan tak pahuncha.',
  ],
  goalOf: ['{value} of {target}', '{target} માંથી {value}', '{target} mein se {value}'],
  goalBy: ['By {month}', '{month} સુધીમાં', '{month} tak'],
  goalMonths: ['{count} months left', '{count} મહિના બાકી', '{count} mahine baaki'],
  goalOneMonth: ['1 month left', '1 મહિનો બાકી', '1 mahina baaki'],
  goalLastMonth: ['less than a month left', 'એક મહિનાથી ઓછો સમય બાકી', 'ek mahine se kam baaki'],
  goalPast: [
    'Its date, {month}, has passed',
    'તેની તારીખ, {month}, વીતી ગઈ છે',
    'Iski date, {month}, nikal gayi hai',
  ],
  goalOnTrack: [
    'On track to reach it by then',
    'ત્યાં સુધીમાં પહોંચી જાય તેવી ગતિ છે',
    'Raftaar theek hai, tab tak poora ho sakta hai',
  ],
  goalNeedsMore: [
    'Needs something added every month to reach it by then',
    'ત્યાં સુધીમાં પહોંચવા દર મહિને કંઈક ઉમેરવું પડશે',
    'Tab tak pahunchne ke liye har mahine kuch aur daalna hoga',
  ],
  goalAdd: [
    'About {amount} to add every month',
    'દર મહિને લગભગ {amount} ઉમેરવા પડે',
    'Har mahine lagbhag {amount} daalne honge',
  ],
  goalProblem: [
    "This goal's figures could not be worked out just now.",
    'આ લક્ષ્યના આંકડા અત્યારે ગણી શકાયા નથી.',
    'Is goal ke figures abhi nahi nikal paye.',
  ],
  goalNoPercent: [
    'How far it has come is not shared with you.',
    'તે કેટલું આગળ વધ્યું છે તે તમારી સાથે શેર કરેલું નથી.',
    'Goal kahan tak pahuncha, yeh aapke saath share nahi kiya gaya hai.',
  ],
  goalPartial: [
    'Part of what this goal counted is no longer there, so it may read low.',
    'આ લક્ષ્યમાં ગણાતો અમુક ભાગ હવે નથી, તેથી તે ઓછું દેખાઈ શકે.',
    'Is goal mein jo gina jaata tha, uska kuch hissa ab nahi hai, isliye figure kam dikh sakta hai.',
  ],
  // TRINETRA's reading of the market
  regimeTitle: ['Market reading', 'બજારનું રીડિંગ', 'Market ki reading'],
  regimeBull: ['Bullish', 'તેજી તરફી', 'Bullish'],
  regimeBear: ['Bearish', 'મંદી તરફી', 'Bearish'],
  regimeNeutral: ['Neutral', 'તટસ્થ', 'Neutral'],
  regimeSince: ['since {time}', '{time} થી', '{time} se'],
  regimeNoData: ['No data for this one', 'આના માટે ડેટા નથી', 'Iska data nahi hai'],
  regimeDegraded: ['Read from incomplete data', 'અધૂરા ડેટા પરથી', 'Adhoore data se'],
  regimeReadAt: [
    'Read by TRINETRA at {time}.',
    'TRINETRA એ {time} વાગ્યે વાંચેલું.',
    'TRINETRA ki {time} baje ki reading.',
  ],
  regimeNotAdvice: [
    'It is not advice to trade.',
    'આ ટ્રેડ કરવાની સલાહ નથી.',
    'Yeh trade karne ki salah nahi hai.',
  ],
  regimeStale: [
    'TRINETRA has not published since {time}. This is its last reading, not the market now.',
    'TRINETRA એ {time} પછી કંઈ મોકલ્યું નથી. આ તેનું છેલ્લું રીડિંગ છે, અત્યારનું બજાર નહીં.',
    'TRINETRA ne {time} ke baad kuch nahi bheja. Yeh uski aakhri reading hai, abhi ka market nahi.',
  ],
  regimeStopped: [
    'TRINETRA was stopped at {time}. This is its last reading, not the market now.',
    'TRINETRA {time} વાગ્યે બંધ કરાયું છે. આ તેનું છેલ્લું રીડિંગ છે, અત્યારનું બજાર નહીં.',
    'TRINETRA {time} baje band kar diya gaya. Yeh uski aakhri reading hai, abhi ka market nahi.',
  ],
  // the household's net worth, where the owner switched it on (v0.28.0)
  householdTitle: ["The household's net worth", 'પરિવારની ચોખ્ખી સંપત્તિ', 'Family ki net worth'],
  householdAt: [
    'What the family owns less its loans, at the close of {day}.',
    '{day} ના બંધ ભાવે પરિવારની સંપત્તિ, લોન બાદ કરીને.',
    'Family ke paas jo kuch hai, usmein se loan ghata kar, {day} ke close par.',
  ],
  householdNoCash: [
    'The cash in the trading account is not in it.',
    'ટ્રેડિંગ એકાઉન્ટની રોકડ આમાં ગણી નથી.',
    'Trading account ka cash ismein nahi hai.',
  ],
  householdNoPnl: [
    'Profit and loss is hidden from you, so this is hidden too.',
    'નફો-નુકસાન તમારાથી છુપાવેલું છે, તેથી આ પણ છુપાવેલું છે.',
    'P&L aapko dikhaya nahi jaata, isliye yeh bhi nahi dikhta.',
  ],
  householdNone: [
    'There is no closing figure yet. It appears here after a market close.',
    'હજી બંધ ભાવનો આંકડો નથી. બજાર બંધ થયા પછી તે અહીં દેખાશે.',
    'Abhi closing ka figure nahi aaya. Market band hone ke baad yahan dikhega.',
  ],
  householdOff: [
    'The portfolio is switched off on the server, so there is nothing to show.',
    'સર્વર પર પોર્ટફોલિયો બંધ છે, તેથી બતાવવા માટે કંઈ નથી.',
    'Portfolio server par band hai, isliye dikhane ke liye kuch nahi hai.',
  ],
  householdReading: ['Reading the figure', 'આંકડો વાંચી રહ્યા છીએ', 'Total dekh rahe hain'],
  // the account's funds, for a member they are shown to
  fundsTitle: ['Funds', 'ફંડ', 'Funds'],
  fundsFree: ['Available to trade', 'ટ્રેડ માટે ઉપલબ્ધ', 'Trade ke liye available'],
  fundsCash: ['Cash', 'રોકડ', 'Cash'],
  fundsPledge: ['Against pledged holdings', 'ગીરવે મૂકેલા હોલ્ડિંગ્સ સામે', 'Pledge ki hui Holdings par'],
  fundsUsed: ['Margin in use', 'વપરાતું માર્જિન', 'Laga hua margin'],
  fundsRead: ['Read at {time}', '{time} વાગ્યે વાંચેલું', '{time} baje ke figures'],
  fundsReading: ['Reading the account', 'એકાઉન્ટ વાંચી રહ્યા છીએ', 'Account dekh rahe hain'],
  fundsUnread: [
    'The funds could not be read just now.',
    'ફંડ અત્યારે વાંચી શકાયું નથી.',
    'Funds abhi nahi mil paye.',
  ],
  fundsNoPnl: [
    'Profit and loss is hidden from you, and the balance moves with it, so it is hidden too.',
    'નફો-નુકસાન તમારાથી છુપાવેલું છે અને બેલેન્સ તેની સાથે બદલાય છે, તેથી તે પણ છુપાવેલું છે.',
    'P&L aapko dikhaya nahi jaata, aur balance uske saath badalta hai, isliye balance bhi nahi dikhta.',
  ],
  chainNoSpot: [
    'Waiting for the price of the index. The strikes appear when it comes.',
    'ઇન્ડેક્સના ભાવની રાહ જોઈએ છીએ. તે આવે એટલે સ્ટ્રાઇક દેખાશે.',
    'Index ke bhav ka intezaar hai. Bhav aate hi strikes dikh jayenge.',
  ],
} as const satisfies Record<string, readonly [string, string, string]>

/** What a member can choose, each language by its own name: Settings and the owner's card. */
export const LANGUAGES: ReadonlyArray<{ value: Language; label: string }> = [
  { value: 'en', label: 'English' },
  { value: 'gu', label: 'ગુજરાતી' },
  { value: 'hi', label: 'Hinglish' },
]

/** The column of each language in a row of `WORDS`. */
const COLUMN: Record<Language, 0 | 1 | 2> = { en: 0, gu: 1, hi: 2 }

export type WordKey = keyof typeof WORDS
export type Facts = Record<string, string | number>
export type Say = (key: WordKey, facts?: Facts) => string

/** Every line, for the test that holds each to every language. */
export const LINES: Readonly<Record<string, readonly [string, string, string]>> = WORDS

/** The words in one language; English where the member's is not known, or not known here: the
 *  server can be a release ahead of a page this phone kept. */
export function wording(language: Language | null | undefined): Say {
  const column = (language && COLUMN[language]) || 0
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

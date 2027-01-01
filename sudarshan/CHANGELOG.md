# सुदर्शन / SUDARSHAN changelog

Releases of the `sudarshan` branch, newest first, written for the owner deciding whether to
publish. The owner publishes each release on GitHub. The server's deploy timer then installs it
outside 08:30-16:00 IST on trading days (09:00-15:45 until v0.3.1), keeps backups, and rolls
back if the app does not come up healthy.

## v0.31.2 (1 Jan 2027)

What the check of the whole project on 31 December found. **The charges estimate was three times too high for
every order sent from SUDARSHAN**, nothing warned before the Upstox read-only token ends, and a few small things
on screen. No new switch, no new way to place an order, and nothing in the order path.

### What changes for you from the day you install it
- **Charges are estimated at ₹10 an order for what SUDARSHAN sends, not ₹30.** Upstox charges ₹10 for an order
  sent through its API on the Plus plan too, with nothing to switch on, up to 31 March 2027 (Upstox's own posts
  say so; its charges page still shows the old last day). SUDARSHAN sends every order that way: from the app,
  Telegram, TradingView, Flow and the strategies. So the order ticket's "Charges est." and every trade's charges
  in the journal were ₹20 and its GST, ₹23.60, too high for each order.
  - **An order you place in the Upstox app, and one Upstox makes from a GTT, keep ₹30:** the offer is for orders
    sent through the API, and Upstox says a GTT order is not one.
  - **From 1 April 2027 the estimate is ₹30 an order again,** unless Upstox extends the offer once more, as
    it has before. When it does, a small release moves the day.
  - **The trades already in the journal are priced again once,** within a minute of the install: a trade's
    charges fall by ₹23.60 for each order of it, and its net rises by the same. Gross figures do not move.
    Reports already made stay as they were made.
  - **Analyze mode's own balance** takes its charges from the Sandbox Charges page, which is yours to set. If
    you typed 30 there in December, 10 is now the figure that matches: Sandbox Charges, F&O Options, "Per
    executed order", 10, Save charges. The install does not touch it.
  - It stays an estimate until the first contract note of an order sent from SUDARSHAN is laid beside it.
- **The Upstox read-only token's last day is on the System page, and you are told before it comes.** Upstox
  makes that token valid for one year. Until now the first word of its end would have been Upstox refusing it,
  with prices and the Portfolio page stopped.
  - **System page, "Upstox read-only token":** the line ends "It is valid until" and the day. The day is read
    from the token on the server; nothing else of the token is read out or shown.
  - **14 days before that day** you are told once, after the market closes, with what a new token takes; **3
    days before,** once more. From the 14th day the line on the System page says "Look at".
  - A new token must be made on a day the market is closed and put on this server and on your other trading
    system the same day: making it ends the old one at once.
  - If the line says the day could not be read from the token, no warning can come. Then keep the day in your
    own calendar, and tell me.
  - Your Claude app's answer about the server names the day too.
- **The scalping page asks nothing the server refuses when it opens.** Until the option chain had answered, it
  asked the price of the index on the options' exchange, where no such symbol is listed. One refused request at
  every opening; with Charts on, a second one for the index's chart. The first prices now come as the chain
  arrives, up to five seconds sooner.
- **The chart on a computer shows no countdown while the market is closed.** In the evening it counted down to
  a candle that would not open. It is back with the first candle of the session.
- **The chart on a computer keeps its marker off the Sell button.** "Market closed", and in market hours
  "Delayed" or "Reconnecting", stood in a row of its own under the chart's figures: on top of the on-chart Sell
  button, and on a contract with a lot line over the quantity box too. A click there landed on the marker and
  did nothing. The marker now stands in the lot line's row, and the buttons are clear.
- **"Keep screen on" stays as you left it.** The chart's switch went off whenever the chart was closed or the
  page loaded again. It is now kept on this phone until you switch it off. With no chart open the screen
  sleeps as usual.
- **The Screener no longer says "Nothing matches" over stocks it could not check.** It says "No match, but 223
  could not be checked", and "Not checked" below gives the reason. A screen switched on during the day can
  need the next trading day's candles first.
- **Order flow:** the mark of an imbalance stands in the corner of its cell, off the figure, and the watermark
  is clear of the name "CVD".
- **The option chain on a computer shows the index's previous close.** Under NIFTY's spot it read "Prev Close:
  0.00": Upstox sends no previous close with an index's quote. It is now read from the day's history, and shows
  "--" for the moment it is not known.
- **No grey bar under four more strips:** Profile's sections, the scalping page's controls, Historify's tabs
  and the Latency page's groups.

### Not in this version, though I had listed it
- **The alert history naming the phone's notification.** I counted it among the small things on screen, and it
  is not one: the service that sends the phone's notifications does not keep what became of each, and with two
  phones each has an answer of its own. It is on your list as an item of its own.

### What the install does this time
- A backup first, as on every install. The journal's record gets one step: it adds no field, it only notes
  which instruments' trades are to be priced again. If the install is undone, that record goes back with it.
- There is nothing to set up after it. Nothing is asked of Upstox for any of this.

## v0.31.1 (31 Dec 2026)

Small mends of what you saw on v0.31.0's first day, and of what your Claude app read over its new connection.
**One matters for a trade: Claude was told the Supertrend the wrong way round.** No new switch, no new way to
place an order, and nothing in the order path.

### What changes for you from the day you install it
- **Claude is told the Supertrend the right way round.** OpenAlgo's tools for AI apps had its sign reversed: with
  NIFTY 330 points above its Supertrend line, Claude was told "down", and a turn up came as "bearish". **Until this
  version is installed, do not go by what Claude says of a Supertrend.** The charts, the Screener and the alerts
  never used those tools.
- **Beta and correlation from Claude are of the moves in percent.** They were worked out in rupees and points, so
  RELIANCE's beta to NIFTY came as 0.06. Of the same tools: support and resistance now give the highest high and
  the lowest low (they came empty), and say for which day the pivot points are.
- **In the evening Claude and Telegram's /server no longer say that the Upstox login is "switched off".** It is
  not looked at while the market is closed, as the System page says.
- **The phone's screen comes on and the page stands still.** Android cuts the app's connection while the screen
  is off. For a second after it came on, the line "Order updates: Reconnecting" pushed the whole page down and
  let it go again. A drop that is mended within three seconds is no longer shown. When it lasts longer, the line
  comes and says how long ago the server was last heard; after ten minutes it had said "1s ago".
- **The first evening alert on MCX brings no "paused" messages any more.** Prices and order alerts rest once the
  day is over. On 31 December an alert on GOLDM opened them again at 19:29, and Telegram told the rest as two
  pauses, "19:16:28 to 19:29:54" and "16:05:00 to 19:29:55". Nothing was missed. A real pause is told as before,
  and so is an order that changed during the rest.
- **A restart of the server's alerts in such an evening** takes up order alerts again at once. They had come back
  up to half a minute later.
- **Setting up the Family view leaves no false alarm.** The set-up put two things right after its first check and
  passed the second, but Telegram still said "The family view stays off". Now the set-up says it on its own
  screen only. A failure that stays is told on Telegram within ten minutes.
- **The Watchlist says "Pre-open" from 09:00 to 09:15.** It said "Market closed" while the Dashboard already had
  the pre-open.
- **In the instrument search, contracts of one name stand by date,** the nearest expiry first.
- **On a new alert, India VIX's rank is called "VIX rank",** and "IV rank" is NIFTY's and BANKNIFTY's own. Both
  were called "IV rank".
- **In the alert history, "App · Not open"** stands in grey when no screen of the app was open. It was "Not sent"
  in red, though Telegram and the phone's notification had gone.
- **No grey bar under the strips you swipe sideways** (the indices, the filters, the tabs).
- **Share on a family invite opens the phone's share sheet.** It did nothing: the app's own server told every
  browser to refuse it. If a phone does not open one, the page says so and points to Copy link.
- **"Keep screen on" on the chart keeps it on.** The same line of the server's refused that too, and the page
  blamed the phone or its battery saver.
- **On a computer the IV chart keeps its size.** It grew with the window, and its figures stood as large as a
  headline. The same holds for the lines of your net worth and of your holdings.

### What the install does this time
- A backup first, as on every install. No record gets a new field. There is nothing to set up after it: the
  Family view and the connection of your Claude app stay as they are.
- TRINETRA runs on a server of its own. The way in for its readings from there comes with this version, shut:
  nothing of it runs until the day you join the two.

## v0.31.0 (31 Dec 2026)

What the list still held, but for the link with TRINETRA and your own Pine scripts, which come later.
**New: alerts on MCX and currency, an Order flow page (delta and footprint), NIFTY's and BANKNIFTY's own IV
rank, and the mutual funds you hold at Upstox.** And mends found when the whole of Live was tried on a copy
of the server. **One of them matters for the server watch: a stop set a second time in a day on the same
contract could close the new position at once.** No new way to place an order; the mends of the server watch
and of the stops are in the order path and have no switch.

### What changes for you from the day you install it
- **The server watch, a second trade in the same contract.** You had bought, the server's stop or target had
  ended, and you bought the same contract again: the new watch read the price the app had kept from the first
  trade, and when that was past the new level it sold at once. A watch is now judged only on a price that
  Upstox has sent since the contract is followed again; it comes within a second or so. When none comes for a
  minute, the watch says that it is not watching, on the page and on Telegram. v0.30.2 still has the fault. It
  acts in Analyze mode only, because the server watch is not on for Live yet.
- **A stop that was reached and has not filled says so.** When the price jumps over a stop's limit, the order
  stays at Upstox as a limit order and closes nothing. The position's card went on saying "Stop 88.00 for 65".
  Once the price has stood past the stop for five seconds it now says "reached, not filled", where the order
  waits, and "Exit, or change the order". Telegram's "Triggered" names the limit and the next step too.
- **A stop that has triggered is still read as a stop,** also when Upstox lists it as a limit order from then
  on. It would have been taken for a second target: "No stop" on the card, and a target left behind after the
  exit would not have been cancelled. When you change it, the change goes to Upstox as the limit order it is by
  then: asked as a stop anew, Upstox may refuse it, since the price is past the trigger. The kill switch's
  counts and the family's card read it as a stop, too.
- **After your own Exit in the app** with a stop still waiting, Telegram said that "a strategy, an alert or a
  script" had closed the position. It counts as yours now. When no record names who closed a position, after
  the kill switch for one, Telegram says that it could not be told.
- **A GTT on Telegram says what it is:** the contract, the side and the quantity, at which trigger, and whether
  it was placed, changed, cancelled, fired or has expired. It was "Order Update" and the time. A Protect that
  you change or remove on the page is told in Live, too.
- **Alerts on MCX and currency contracts,** gold, silver, crude or USDINR for example, from Market alerts, a
  watchlist and the chart. They are watched for that market's whole day: MCX until 23:55 in winter and 23:30 in
  summer, also in the evening of an NSE holiday when MCX is open. The form says until when the contract trades.
  When the evening's prices stop, Telegram says so. An alert on a list now covers its MCX and currency rows,
  too. Not yet: an alert on the profit or loss of an MCX or currency position.
- **Order flow, a new page** (in the menu, and in the chart's settings): in each bar of NIFTY's and BANKNIFTY's
  near futures, whether buyers or sellers pressed harder. "Delta" shows each bar's difference and the day's
  running total, "Footprint" the quantity sold and bought at each price. You can add up to 8 futures, options
  or shares, and the last 10 trading days are kept. It is worked out from the prices Upstox sends, not from
  every single trade; what cannot be told is shown as "Not judged". Off until you switch it on in Features.
  Switched on before 09:15 it has the whole day.
- **NIFTY's and BANKNIFTY's own IV rank,** on the Options page's IV tab, and as an alert ("IV rank above 80").
  It says over how many days it stands and how many of them were worked out from closing prices: once past
  candles and the Screener's evening record are on, the app fills in the past year by itself, on the first
  evening in about 40 minutes. With fewer than 60 days there is no rank, and the alert says from when it can
  be set. India VIX's rank stays as it was.
- **The mutual funds you hold at Upstox** stand in the Upstox tab of Portfolio with units, cost, value and the
  day of the NAV, and count in your net worth. A fund that you have also typed into a tab of your own is
  counted once; when that tab holds other units of it, say so there and both count. The family never sees a
  folio number.
- **Holdings, Positions and GTT read themselves again when something changes at Upstox,** also when you did it
  in Upstox's own app: within about three seconds. When Upstox does not take the longer list of messages, all is as
  before.
- **Watchlist sections and Charts on every device** come switched on, as you have them since 27 December. If you
  switch one off, it stays off.
- **The Family view can now be set up on your server.** Its set-up could not have passed there: the first steps
  of the server had closed the app's folder to every other account. The new account alone is let through, and
  can change nothing in it. Without a Telegram bot for the family, joining leaves that step out.
- **The Claude app's way in** asks the app on the server itself for prices and books: over the public address
  they could not be read. Both address ranges that Claude calls from are let in, and the page Remote MCP shows
  India time.

### What the install does this time
- **A backup first,** as on every install. Two records get new fields: the Screener's (which day's IV was worked
  out) and the Portfolio's (the funds). If the app does not come up healthy, the deploy goes back to v0.30.2 with
  the records as they were.
- **One new small service, `sudarshan-flow`,** for the Order flow page. It follows nothing while the page is
  off, and has no way to place an order.

### After the install
- Double-click `final_setup.bat` on the laptop, after 16:00. It switches on past candles, the Screener and Order
  flow, and sets up the Family view and the Claude app's way in.
- Then on the phone: a GOLDM alert in the evening, the IV tab the next morning, and Order flow after 09:15.
- **What only the first live day can show:** whether Upstox lets the read-only key read your funds, MCX's calendar
  and the expired options, and whether it takes the longer list of messages. Each says so on its page when not,
  and nothing else is touched by it.

## v0.30.2 (31 Dec 2026)

Two mends before the first Live orders. **No new switch and no new way to place an order. One kind of order
that v0.30.1 would have sent is refused from now on: one that would have bought back shares you sold out of
your holdings.**

### What changes for you from the day you install it
- **No order buys back shares you sold out of your holdings.** On the day of such a sale the broker counts them
  as a minus. After you had sold 40, an alert that wants to hold 10 bought 50, and an exit (a Flow, a strategy's
  "flat", a page left open over an update) bought the 40 back. An exit now finds nothing to close. An alert that
  wants to hold the share that day is refused, and Telegram says why: buy by hand if you still want them. From
  the next trading day on it is as before. Analyze mode, the automation and the assistant follow the same rule.
  When a Delivery strategy's exit comes on such a day, nothing is sold and it says so: what the strategy bought
  cannot be told apart from your sale.
- **A Live order from TradingView, a Flow or a script that does not go is told on Telegram.** The refusal went
  back to the program that had sent the order, which seldom shows it: only the Log had it. Telegram now says
  "Order not sent" with what was asked and the reason, and of an order whose answer was lost "Order not
  confirmed" and "Check Orders". Without today's login to Upstox it says that, of an exit and an Exit all too.
  The same refusal again is told once a minute, with how many there were. Not told: a message that is no valid
  order (a field that is missing or wrong); its sender is answered.
- **A basket or a split that Upstox did not answer** no longer says that its orders failed or were rejected.
  They may have gone, so it asks you to check Orders before you send them again.
- **An order for a contract that is not in today's list,** one that has expired or whose name is wrong, is
  refused with those words. It said "An unexpected error occurred".

## v0.30.1 (30 Dec 2026)

Small mends found while v0.30.0 was tried in full on 30 December, most of them in what the app says.
**No new switch, no new way to place an order, and no order is sent that v0.30.0 did not send.**
The chart page of the computer no longer offers Close on shares you sold out of your holdings.

### What changes for you from the day you install it
- **A strategy's order that Upstox refuses in Live is told on Telegram and on the phone.** Only the Log had
  it. When it was an exit, the message names what the strategy still holds, and that it is not sent again:
  close it yourself in Positions. So is an order that got no clear answer, and one that never went because
  the app was not logged in to Upstox.
- **In Analyze mode a refused order is no longer "Order Placed" on Telegram.** It says "Order not sent",
  "Order rejected" or "Order not confirmed", with the reason and the strategy's name. A strategy's order did
  not even say that it was refused.
- **When an earlier alert of a strategy did not arrive,** the note says what became of this one: it said "This
  one was applied: now short" of an order that had been refused.
- **When a strategy turns from one option to the other** and only the exit went, the message says so. When the
  exit was refused, it says first what the strategy still holds.
- **An alert that finds nothing to do is told as that,** in Live and in Analyze mode. When you already hold what
  the alert asks for, nothing is sent, but Telegram said "Smart Order Placed" with the full quantity, each time an
  indicator repeated itself. It now says "Smart order not sent" and why.
- **An order that Upstox answers without giving it a number** is told as "Order not confirmed", with "Check
  Orders". It was told as placed, with "Order ID: None".
- **An index's chart says "Closing value" when that value has come.** NSE goes on sending the last value after
  15:30, and the closing value only once its auction is over: on 30 December NIFTY's chart said "Closing value
  · 15:31" over 25,148.00, and it closed at 25,078.65. Until then it says "Market closed". On the
  computer the words now also stay when you pick another timeframe.
- **Exit all in Live says that the exits were sent, not that the positions are closed.** Telegram said "Position
  Closed. All positions closed successfully" while the orders were still on their way. With nothing open it
  now says "No open positions"; it said that it had closed everything. A contract that you traded a moment ago
  and whose size it cannot work out yet is named, and is not taken for nothing open.
- **Shares sold out of your holdings are called "sold" in every place.** v0.30.0 did that on the Positions page.
  The Dashboard, the Upstox tab of Portfolio, the watchlist, the order ticket, the chart page of the computer,
  Telegram's /positions and the family's app still counted them as held or as a short position. **That chart page
  also offered Close on them in Live, on the position's line, in the right-click menu and in the bottom panel. It
  would have bought the shares back.** After the install, refresh a chart page that was left open.
  Until this version is installed, do not press Close there on shares you sold from your holdings.
- **A sale or a stop for more shares than you hold (CNC)** no longer warns that the extra ones "would open a
  short position", which delivery cannot do: it says that they can only come from your holdings.

## v0.30.0 (30 Dec 2026)

Three mends in what looks after your money, all before the scalping page, Semi-Auto or a sold option goes
Live. **In Live, the app now looks what became of a stop's order after Upstox has taken it.** Upstox can
still reject it a second later, and the position then stood open without a stop. **A basket that waited for
your approval goes only while what it closes is still held.** And **Exit all in Live sends the buy-back of what
you sold before the sale of what you bought.**
And three from the use of the app on 30 Dec. **Live prices come back by themselves** when the screen was off
or the network was gone. **The order ticket on the phone shows its price box without scrolling.** **The switch
from Analyze to Live asks first,** and nothing of the sandbox's stays on the screen after it.
**No new switch, no new page and no new way to place an order. In Analyze mode a stop works as it did.**

### What changes for you from the day you install it
- **The scalping page's stop, target and trail, in Live.** When the price reaches one, its order goes out
  and the stop ends, as before. New: the app then looks in Upstox's order book, after 1, 2, 5 and 10
  seconds and every ten after that.
  - **Filled:** nothing more.
  - **Rejected:** the stop is set again as it was. Telegram and the screen say so at once, with Upstox's
    reason, and the next price past it tries again for what is still open.
  - **Rejected, and you have gone on yourself meanwhile:** you removed the stop or set another, or bought
    the contract again. The old stop is then not set again, so it never closes your next position.
  - **Cancelled,** by you or by the exchange: it is not sent again, so nothing goes beside the way out you
    chose.
  - Whenever the stop is not set again, Telegram says that nothing looks after what you still hold.
  - **Still working after ten seconds:** Telegram says so, and nothing more is sent.
- **A basket in Semi-Auto,** from the Strategy Builder or the Arbitrage page. As it starts to wait, the app
  notes which of its orders close something you hold, and the Action Center says how many. As you approve
  it, the app looks again. If such a position is closed by then, or smaller, or an exit of it is on its way,
  nothing of the basket is sent: it waits on, and the words name the contract. That order used to open a
  position the other way round.
- **When what you hold cannot be read as you place such a basket,** nothing waits, and the app asks you to
  place it again in a moment.
- **Approve all:** baskets that close something go before new entries, the oldest first. An old basket sold
  a new entry of the same contract there. An alert's old stop or limit order for a position such a basket
  has closed, or finds closed, waits on and says so. It used to go to Upstox with nothing left to close.
- **Exit all and the Kill switch, in Live:** the orders that buy back what you sold go out first, then those
  that sell what you bought. They went in the order Upstox lists your positions. With the bought leg of a
  spread sold first, the sold leg stood without its cover for that moment, and Upstox may refuse that sale
  for the margin it then asks. A strategy of the Strategy page and the scalping page's Close all send
  theirs the same way round, in both modes.
- **Live prices after the screen was off, on every page but the charts, which did this already.** A page
  could stand at "Reconnecting · updated 4m ago" until you opened another one: when the phone woke a second
  before its network, the one try that failed was the last. The app now goes on trying, within seconds at
  first and then about once a minute. When you come back to the page, or the network comes back, it tries
  again at once: prices are there within a second, and within about ten when the old connection has died
  without a word. A page left in view finds that out by itself in half a minute.
- **When Upstox does not take the feed,** or OpenAlgo's price service is down, prices come every five
  seconds by another way after a few seconds. The line then says "Delayed", or when the figures were read.
  This took three minutes, or never began.
- **From Analyze to Live asks first.** One tap on the icon beside your initial did it, with a two-second
  message, and the next order went out with real money. Now a box says so and offers "Stay in Analyze" and
  "Switch to Live". Back to Analyze asks nothing. With two devices open, a page that did not know yet that
  the other had gone back to Analyze turned the app Live when you pressed "Switch to Analyze" on it. It
  cannot any more. When the server's answer to a switch is lost, the page asks which mode it is in now.
  Telegram's /mode asks before Live, too, also from the button of an older message.
- **After a switch, only the new mode's figures.** Dashboard, Positions, Orders, Trades, Holdings and the P&L
  tracker went on showing the sandbox's positions, orders and funds under Live until Upstox's were read, and
  for as long as those could not be read: "Could not refresh just now. Showing the last figures." They start
  anew now, and say so when Upstox cannot be read.
- **Every phone and computer with the app open hears of a switch,** also of one made in Telegram: at once, or
  as it connects again. It says so and turns to the new mode. A page kept its old look until it was loaded
  again. When a question, a ticket or a sheet is open on it, it turns after that has closed: an order pressed
  in it was meant for the other mode, so nothing is sent and the page says why, as before. Opened or signed
  in to later, a device you left in Analyze mode says that the app is Live now.
- **One-Click goes off as the app goes Live,** on the charting terminal and on the scalping page. It stayed
  on from practice, so the first press or arrow key after the switch was a real order, days later too. Turn
  it on in Live when you want it there: it is then kept, until you have had it on in Analyze mode again. Once
  off, it stays off until you turn it on, in either mode. After this install it is off once in Live.
- **The order ticket on the phone** shows its price without scrolling, with the browser's bars in sight too.
  The Price box of a target, and a stop's trigger, stood below the edge, so a target could go at the price
  the ticket opened with. For a stop, the trigger now comes first and the limit price after it. Where a
  box still has no room, with larger text or the keyboard open, a small button at the lower edge says
  "Price is below" and takes you to it.
- **The ticket of a stop, a target or a part exit** says "No new margin: this closes what you hold". It
  showed what a new short of that size needs, about 2 lakh rupees for one lot of NIFTY. In Live, a second
  exit beside one that still waits says that Upstox may ask margin for it, and how much. For the bought leg
  of a spread it says that you have also sold NIFTY, and that Upstox may ask more margin for that leg
  without this one. In another product, or on the other exchange, than you hold it in, the ticket shows the
  margin: such an order closes nothing. The Sell of the option chain, of a watchlist row and of the phone's
  chart says it too when you hold the contract. In Live it adds "unless another exit of it still waits": those
  pages do not read your orders.
- **Your own portfolios** (Portfolio, a tab of your own). A share or a fund that is in one of them can be
  added to another one: "already in your list" refused it, also after you had chosen it once and closed the
  sheet. A mutual fund can be chosen from the search and has its NAV at once: every one was refused with
  "Enter a name". "Import a file" stands at the foot of each portfolio, for the next file of a broker that
  gives a year at a time; only an empty portfolio had it. And a file may name shares you have never entered:
  each such row was "not in today's instrument list", so a first tradebook could not come in. When a symbol in
  the file belongs to another company today, the row is refused and says so.
- **After an exit, an order, a cancel or a change in Live, the page reads your book once more** about three
  seconds later, also when Upstox's own message about the fill does not come. With that line silent, a
  position you had closed stood on the Positions page as open for up to 45 seconds.
- **Exit all in Live says "Exit all sent",** and that each position shows as closed once its exit has filled. It
  said "All Open Positions Squared Off" as the orders went, before any of them had filled.
- **Selling shares you own** (Holdings, Sell) needs no margin, and the ticket says so. It showed their whole
  value as "Margin needed".
- **Shares you sold out of your holdings** stand on the Positions page as "SOLD", under "Sold from holdings".
  They stood there as a short position without a stop, were counted as open, and Exit offered to buy them
  back at the market price. Exit all's question promised that too, though in Live it never does it. In
  Analyze mode Exit all did buy them back; it leaves them alone now.
- **In Analyze mode the same delivery (CNC) shares are sold once.** With a stop and a target for them, both
  could fill, and you were then short of shares you never had. The second is now rejected as it comes to
  fill, and says why. When only a part was sold, a stop for the whole still closes the rest.
- **"Modify stop" and "Modify target"** on a position's card have their words inside the button.
- **Quick order:** the Exit of what you hold is in sight as the page opens and as a buy fills. With the
  browser's bars in sight it was under the Buy buttons until you scrolled.
- **On the phone, the last buttons of seven of OpenAlgo's pages** stand clear of the bar at the bottom,
  which covered their lower edge: the scalping page, the Strategy Builder, the new strategy form, Python
  strategies, the sandbox's charges and the two backtesters.
- **Watchlist before 09:00:** NIFTY, BANKNIFTY, SENSEX and INDIA VIX show the last session's change, as the
  shares beside them do. They had a value and no change. The Dashboard's line under its tiles names that
  day, too: "Market closed · change on Tue 29 Dec".
- **Market today, from 09:00 to about 09:10:** "What moves NIFTY 50" says that its shares have not traded yet.
  It said that their prices could not be read, with a Try again that changed nothing.
- **INDIA VIX's own chart, from 09:00 until its first value of the day,** says "Change not available yet".
  It read 0.00%.

### What the install does this time
- **A backup first,** as on every install. If the app does not come up healthy, the deploy rolls back
  to v0.29.3.
- **Nothing else:** no new setting, service, package or step in OpenAlgo's upgrade list (58).

### What you must do
- **Publish when the link comes.** The deploy tool installs it outside 08:30 to 16:00 on a trading
  day, once its build is done (about an hour). Nothing on the server or the laptop.
- **After the install, load the app once more on each device it is open on.** A page from before does not
  ask before Live yet; its "Switch to Live" says "Refresh the page and try again" and changes nothing.

### Checks after the install
1. **The install:** About shows v0.30.0; Telegram said "v0.30.0 installed at ... A backup was taken."
2. **In Analyze mode, a stop on the scalping page:** buy one lot, set a stop just below the price and let it
   be hit. The position closes and the stop's line goes, as in v0.29.3.
3. **In Analyze mode, with the order mode on Semi-Auto:** hold one lot of an option as NRML. In the Strategy
   Builder add that option as a Sell and another one as a Buy, then Execute. The Action Center says "One of
   its orders closes what you held". Exit the lot in Positions, then approve the basket: it says that the
   contract is no longer held, and still waits. Reject it there.
4. **In Analyze mode, on a position's card, "Target":** the Price box is in sight as the ticket opens, and the
   margin line says "No new margin: this closes what you hold". Close the ticket with Cancel.
5. **The icon beside your initial, in Analyze mode:** it asks "Switch to Live?". Press "Stay in Analyze".
   Telegram's /mode asks the same after "Switch to Live": press "Stay in Analyze" there, too.
6. **On the phone, in market hours:** with Positions open, switch the screen off for two minutes and on
   again. The line at the top says "Real-time" again within a few seconds.

### Still to check, or not covered
- **A stop's order in Live has only been tried against a stand-in for Upstox.** Your first small Live test
  is the first real one: read what Telegram says of it.
- **Exit all's new order in Live** has only been tried against a stand-in, too. The orders are the ones it
  sent before; only their turn is new. Whether Upstox then asks less margin is seen only in Live. When a
  buy-back is refused, the bought leg is still sold, as before.
- **There is no switch for these.** A stop sends nothing that it did not send before, and only while the
  position is still open. Say so if you want one.
- **The family's pages** try again by themselves, too. They do not find out by themselves that a connection
  has died without a word: opening the page again does.
- **Restarted in the seconds in which a stop's order is out,** the app does not look after it. The order's
  own message on Telegram still says what became of it.
- **A basket or an options order from TradingView, a script or Flow** goes as it came, as before.
- **Approve all with an old single close whose position is gone** (since v0.29.0): a new entry of the same
  contract goes, but its stop waits on and says so. Approve that stop by itself, or reject the old close
  first. An old basket does not do this.

## v0.29.3 (30 Dec 2026)

Small mends on top of v0.29.2, all found on 29 December on your phone and your laptop. **A day's closing
value stands in its last candle on every chart.** Upstox's ranked lists open in the Watchlist. A
TradingView list brings your options and futures too. And a loss is a number in the CSV files, so a sum
counts it.
**No new switch, no new way to place an order, and no order is sent that v0.29.2 did not send.**

### What changes for you from the day you install it
- **Charts: the closing value is in the day's last candle.** Upstox's history gives an index, and a
  share with futures, candles after 15:30: one at 15 minutes, two at 5, nine at 1. So the day's close
  stood in two candles, and an average or an RSI moved with them. They are folded into the last candle
  now, on every chart and in a backtest, as the screener and the alerts do already. NIFTY's 15-minute
  chart of 29 December ends with one candle that closes at 25,274.85.
- **An option's chart says its name:** "NIFTY 25,250 CE", with the expiry and the exchange below it. The
  code was cut short there. A long name takes two lines.
- **"Closing value"** stands above an index's chart all evening. Opened after 15:45 it said "Market
  closed", though the price was the closing value.
- **The line under the CE and PE of an index's chart** gives the time of the options' last trade, not
  of the moment you opened the page.
- **Watchlist, All lists: Upstox's rankings open** (Top traded, OI gainers, Price gainers, IV gainers
  and the others). Every one said that it could not be read. They need the day's Upstox login.
- **Import from TradingView reads options and dated futures,** the futures of FINNIFTY, MIDCPNIFTY and
  NIFTYNXT50, and SENSEX, BANKEX and SENSEX50 on BSE. A contract that has expired says so. Until now
  only NIFTY's and BANKNIFTY's rolling futures came in.
- **The export writes the same names.** A dated future stays that month's future on TradingView; it was
  written as the rolling one, which moves on by itself.
- **CSV files of Positions, Holdings, Orders, Trades and GTT:** a loss is a number. It had a ' in front,
  so Excel took it for text and left it out of a sum. The same for a share that fell in a screener's
  file.
- **A closed position on a wide screen has no percentage.** It read "+0.00%" in green beside a loss.
- **Historify, Added:** the right day. In the evening it said the next one. The times on that page have
  the day first.
- **A market alert's form offers NSE and BSE only** when you search the instrument, and no ÷ − + × keys.
- **Phone notifications: "Possible spam".** Chrome judges each message on the phone and folds the ones it
  is unsure of. The page says what to tap: Show notifications, then Always allow. So does the family's
  page.

### What the install does this time
- **A backup first,** as on every install. If the app does not come up healthy, the deploy rolls back
  to v0.29.2.
- **Nothing else:** no new setting, service, package or step in OpenAlgo's upgrade list (58).

### What you must do
- **Publish when the link comes.** The deploy tool installs it outside 08:30 to 16:00 on a trading
  day, once its build is done (about an hour). Nothing on the server or the laptop.
- **On your phone, once:** when Chrome says "Possible spam", tap Show notifications, then Always allow.
  Leave Unsubscribe alone: it turns the app's notifications off.

### Checks after the install
1. **The install:** About shows v0.29.3; Telegram said "v0.29.3 installed at ... A backup was taken."
2. **NIFTY's chart at 5 minutes, after 15:45 on a trading day:** the last candle is the one of 15:25,
   it closes at the closing value above the chart, and the line there says "Closing value".
3. **Watchlist, All lists, "Index options · OI gainers":** rows with a figure each, and "Ranked by
   Upstox" with its age. Then "IV gainers": compare one IV with the option chain's.
4. **Your TradingView list:** TradingView, the list's menu, Export list; then Watchlist, its menu,
   Import from TradingView. The page says what came in, what has expired and what is not Indian.
5. **Positions, Export:** the sum of the P&L column in Excel equals the total on the page.

### For your own programs
- **`added_at` in `/historify/api/watchlist`** is the server's own time as `2026-12-29T20:05:11`. It was
  that time as "Tue, 29 Dec 2026 20:05:11 GMT".
- **`/api/v1/history` is as it was:** the candles after 15:30 are still in its answers, as Upstox gives
  them. Only the app's own charts and backtests fold them.

### Still to check, or not covered
- **TradingView ends the day at the last trade of 15:29,** and draws nothing after it. So its last candle
  of an index differs from this one by the closing value: NIFTY's of 29 December closes there at
  25,223.30. Zerodha's Kite puts the closing value in, as here. Say so if you want it TradingView's way.
- **The rankings were mended from Upstox's own documents.** Its first answers on your server will show the
  unit of the traded value and of the premium, and whether an IV comes as a percentage.
- **Whether Chrome calls a message spam is Chrome's own decision.** The page tells you the way out; it
  cannot prevent it.
- **A future or an option of a share on BSE** is left out of a TradingView list, both ways: TradingView
  names it by a code of BSE's own.

## v0.29.2 (29 Dec 2026)

Five mends on top of v0.29.1, all found on your phone on 28 and 29 December. **The price in the order
ticket can be erased, and what you type next is the price.** INDIA VIX no longer reads 0.00% before
09:15. A code tells you which entry of your authenticator app to keep. And Telegram and Market today
say one thing in one way.
**No new switch and no new way to place an order.**

### What changes for you from the day you install it
- **The order ticket's price can be erased.** In v0.29.1 and before, the last price came back as its
  last digit went, and what you typed stood behind it: 5 read 189.055, an order at 189.05. An erased
  box stays empty now, and Place is off until you type. From an empty box the plus and minus start at
  the last price; the minus stops at one tick.
- **So can its quantity.** A 1 came back there: 25 shares became 125. In Shares on an option 130
  became 6,500, one hundred lots of NIFTY.
- **The same in the other boxes that give an order its size:** the chart's quantity, the scalping
  page's shares, a basket's lots, the strategy builder, the strategy wizard's legs and Flow. **An
  empty size sends nothing there either:** its button is off, or a message says why. It stood for 1,
  and in Flow's split order for 100 and 50.
- **Flow, Smart Order: a Position Size of -65 stays -65.** Typed over another number it lost its minus
  and stood for 65 long. If one of your workflows holds a short position, look at that box once.
- **Orders, on a wide screen:** Modify Order is off while the quantity or the price is empty.
- **Profile, TOTP: "Check an entry".** More than one SUDARSHAN entry in your authenticator app? Type
  the code one of them shows, and the page says whether it is from the key in use. It changes nothing.
- **INDIA VIX before 09:15** shows the change of the last session, and the line under the tiles names
  its day. NSE works it out only from 09:15 on, and until then it read 0.00%. In the first minutes
  after 09:15 it may show no change at all, until its first own level.
- **Market today: the points FII moved** are the difference of the two figures you see. The card said
  "23.7% long" and "+0.2 from 23.4%".
- **Telegram says an option in words in every order message:** "NIFTY 29 DEC 25300 CE", where some
  said "NIFTY29DEC2625300CE". Quick order's Exit half is named "Quick order", not "Scalping", there
  and in the journal.

### What the install does this time
- **A backup first,** as on every install. If the app does not come up healthy, the deploy rolls back
  to v0.29.1.
- **Nothing else:** no new setting, service, package or step in OpenAlgo's upgrade list (58).

### What you must do
- **Publish when the link comes.** The deploy tool installs it outside 08:30 to 16:00 on a trading
  day, once its build is done (about an hour). Nothing on the server or the laptop.
- **Until it is installed,** count in Lots in the order ticket, and read the line above Place before
  you press it: it says the quantity and the price that go out.

### Checks after the install
1. **The install:** About shows v0.29.2; Telegram said "v0.29.2 installed at ... A backup was taken."
2. **The ticket, in Analyze mode:** choose Limit and erase the price with the backspace key until the
   box is empty: it stays empty and Place is off. Type another price; the line above Place says it.
   Close the ticket.
3. **Your authenticator app:** Profile, TOTP, Check an entry, with the code of each SUDARSHAN entry.
   Keep the one the page says is from the key in use. One named Family view is a family member's.
4. **On the next trading day between 09:00 and 09:15:** INDIA VIX shows a change, and the line under
   the tiles says of which day.
5. **After the next Exit half in Quick order, in Analyze mode:** Telegram names it "Quick order" and
   says the option in words.

### For your own programs
- **A program that reads the Telegram messages** finds a future or an option in words in every order
  message: smart, split, basket, options, modify, close-position and refused ones too. A share keeps
  its symbol. The API's answers are as they were.

### Still to check, or not covered
- **INDIA VIX's first minutes** are first seen on the next trading morning. The tests run on frames
  made after your screenshots of 29 December.
- **Quick order in Live stays your separate choice.**

## v0.29.1 (28 Dec 2026)

Five mends on top of v0.29.0, four of them found on your phone on 28 December. **Quick order's limit
now follows the price.** Market today shows the FII and DII figures of every new day. The key of your
login codes can be changed in the app. The nightly backup is complete again. And the tests no longer
stop a release from 30 December on.
**No new switch, no new way to place an order, and nothing is sent that v0.29.0 did not send.**

### What changes for you from the day you install it
- **Quick order: the limit on the Buy buttons moves with the ask,** tick by tick. In v0.29.0 it was
  the ask of the option chain, read once a minute, plus your step: a call went from 90 to 95.90 while
  its button said "limit 89.20". Such an order waits instead of filling when the price rises, and
  pays up to its limit when it falls. A strike you picked keeps moving when the index has left it far
  behind. **Do not use Quick order in Live on v0.29.0.**
- **A price that is not current says so.** When prices paused for more than ten seconds, come without
  an ask, or come more than ten seconds late over a weak connection, the button says from when its
  price is, and a press asks first, whatever "Ask before each order" is set to.
- **The option chain's IV and Greeks,** the forward, the expected move and the skew move with the bid
  and ask of each tick. They waited for the same read. So did the straddle and the strike sheet of a
  far strike. Bid and Ask in the order ticket and in a price alert's form move too.
- **Market today: FII and DII of the last session,** cash and futures and options, from the evening
  of its own day, and "By month" from April on. It stood on 30 November for all of December.
- **Profile, TOTP: "Key of your login codes".** "Make a new key" takes your password and the code of
  now, gives the new key to your authenticator app, and uses it once its first code was right. Until
  then the old key works. The new entry has its day and time in its name, so you can tell it from the
  old one. Telegram tells you of the change.
- **That key is not on the page by itself any more.** It is shown for your password only, and as text
  or QR code on one more tap; Telegram tells you that it was. Never send a picture of it to anybody.
- **"Last TOTP verification"** shows the right time. It was 5:30 hours early.
- **No more "The nightly backup is incomplete: ring/sudarshan-update/ could not be saved".** Nothing
  of yours was missing. `server_update.bat` had left a folder on the server on 27 December, with its
  own notes and open to root alone, and the backup took it for a service's. It passes that one over
  now. A service's folder it cannot read is told as before.

### What the install does this time
- **A backup first,** as on every install. If the app does not come up healthy, the deploy rolls back
  to v0.29.0.
- **Nothing else:** no new setting, service, package or step in OpenAlgo's upgrade list (58).

### What you must do
- **Publish when the link comes.** The deploy tool installs it outside 08:30 to 16:00 on a trading
  day, once its build is done (about an hour).
- **Then make a new key** for your login codes (check 2). Nothing on the server.

### Checks after the install
1. **The install:** About shows v0.29.1; Telegram said "v0.29.1 installed at ... A backup was taken."
2. **The key:** Profile, TOTP, Make a new key; add it to your authenticator app; its first code; "The
   new key is in use". Delete the old entry, not the one with today's day and time in its name. The
   next sign-in takes a code of the new one.
3. **Quick order in Analyze mode, in market hours:** watch a Buy button for a minute. The limit moves
   with the price above it and stays your step over the ask. Buy one lot and exit it.
4. **Market today after 18:00 of a trading day:** FII and DII name that day (Upstox may bring them
   later in the evening), and "By month" begins with last month. Its November should be close to the
   sum the page showed for November: FII +1,35,884 and DII -57,760 crore.
5. **The option chain, in market hours:** the IV of the strike at the money moves between two reads.
6. **The backup:** after the next 16:30 no message calls it incomplete.

### For your own programs
- **A Quote or Depth tick of Upstox has four new fields:** `bid_price`, `bid_size`, `ask_price` and
  `ask_size`, 0 while nobody quotes that side. An index has none, and after a reconnect to Upstox
  there is none until the first tick with a book.
- **`GET /auth/profile-data` no longer carries the key of the login codes:** `totp_secret` and
  `qr_code` are null.

### Still to check, or not covered
- **Upstox's own ticks through the new code** are first seen in market hours. The tests run on frames
  of Upstox's own format, made here.
- **Quick order in Live stays your separate choice,** after check 3.
- **How Upstox answers for a day whose FII and DII figures are not out** is not known yet. Whatever
  it is, the last ones stay on the page.
- **If the app with the old key is lost,** "Get the key" on a phone or computer that is still signed
  in gives the old key to the new app. If none is signed in, use `login_key.bat` on the laptop.
- What v0.29.0's notes say under "Still to check" stands.

### Reviews
- **Every change was read by someone who had not built it,** and what that found is mended, each with
  a test that fails without its mend. The serious one: a strike picked in Quick order and left seven
  strikes or more behind by the index still had the ask of the last read on its button. The others:
  a price could be called current by the time of another one or when it came late, the key's page
  could name the wrong entry after a lost answer or a code that had just run out, and an old bid and
  ask could go out as new after Upstox reconnected.

## v0.29.0 (27 Dec 2026)

Stops that are not lost, closes that never open, and a screener that is ready at the first candle,
on top of v0.28.0. A stop, a target or a trail of the scalping terminal now stays until its close is
out, and you are told when it could not go. In Semi-Auto an "Exit part", a Stop, a Target or a Sell
that you approve late closes only what you still hold. The screener's 15, 30 and 60-minute lines
work from the first candle of the day, and it takes the NIFTY 100, 200 and 500 lists from a file you
give it. A family member can read the family view's words in Hinglish. OpenAlgo stays at 2.0.4.4.
**This release brings no new way to place an order. Installed and left alone it sends one thing that
v0.28.0 could lose: the close of a stop, a target or a trail that you set in the scalping terminal
and that was hit.** The one new switch for orders is off.

### What changes for you from the day you install it
- **A stop, a target or a trail of the scalping terminal is no longer lost.** Until now it was
  dropped without a word when it was hit at a moment at which Upstox's positions could not be read,
  in Auto and in Live too, and for a position bought a moment ago that Upstox did not list yet. Now
  it stays set and tries again, sized on what the books then say. It ends when its close is out,
  when that close waits for your approval, or when nothing is held.
- **You are told when a stop's close did not go,** on Telegram and on any open page, once for each
  hit and cause: which contract, why, that the position is still open, and what to do. And once more
  when it has gone out after all.
- **If you get out by hand in the Upstox app while a stop is trying, use a market order.** If you
  want to keep the position, take the stop off in the terminal: it does not forget any more.
- **A stop never acts on a position of the other side.** If you turned the position meanwhile, it
  sends nothing, ends, and tells you.
- **In Semi-Auto, an order of the app's own that closes a position stays a close:** "Exit part",
  Stop, Target, a Sell typed in the ticket, "Close half" in the chart terminal, and Protect.
  Approved late it closes only what you still hold, and with nothing held it sends nothing and says
  so. Until now it went at its own size and could open a position the other way.
- **The Action Center says on each row what an approval will do.**
- **In Semi-Auto you are told as soon as a scalping stop is hit** and its close waits for you, and
  the terminal says so beside its stops beforehand.
- **A large close that Upstox refuses in every part** gives Upstox's reason, and Exit works at once.
  It said "not confirmed" and held other exits back for up to 150 seconds.
- **Funds that could not be read are never shown as ₹0.00.** From midnight to 5:30, when Upstox's
  funds service is closed, the Dashboard, the Telegram and WhatsApp answers and the assistant say
  that. A flow stops at its Funds or Fund Check node in those hours instead of judging by zero.
- **One broken card of the Dashboard** says so with Try again, and the other cards stay. Until now
  the whole page went. On the Journal and Reports pages Try again now really asks anew.
- **Logs, Admin and the other pages of the menu** say in plain words what they are for. On the
  smallest phone names on the Family page are whole, and in the family view's option chain price and
  strike stand apart.

### On by itself, and what stays behind a switch
- **On by itself after the install:** all of the points above.
- **New, off: `SUDARSHAN_SCALP_STOP_AT_ONCE`** (off, sandbox, on). In Semi-Auto the close of a
  scalping stop, target or trail that is hit then goes at once, as your own Exit does, instead of
  waiting for your approval. "sandbox" does so in Analyze mode only. It changes nothing in Auto and
  no other order. It is changed on the server only, by the lines in v0.27.0's notes ("To change one
  of the four") with this name.
- **Inside the screener, which is off until you switch it on:** the 15-minute candles (they also need
  `SUDARSHAN_FEED_REST`), the NIFTY lists, and opening a drafted screen.
- **Inside the family view, which is off until you set it up:** Hinglish.
- **As before:** automation is Sandbox only; the risk guard checks Analyze-mode orders only; every
  other switch stays as you have it.

### Stops of the scalping terminal (on by itself)
- **How often it tries:** every 3 seconds for half a minute, then every 10, and every 30 after five
  minutes, so that your own Exit always has its share of Upstox's reads. When an exit is asked for on
  that position it tries every 3 seconds again.
- **Never two closes for one position:** each try takes the same claim as Exit does and is sized on
  what is held then. After a try whose answer never came it waits until Upstox's order list shows
  what became of it.
- **A close in parts** of which one was refused or lost no longer ends the stop: what is left is
  still watched.
- **Selling a part of a position in the terminal keeps the stop of the rest.** With a stop for every
  entry switched on, the part's order used to put a stop for the other side in its place.
- **A stop hit in the first seconds after its entry** waits for Upstox's books to show that entry,
  instead of ending as one for nothing held.
- **Stops on contracts that have expired** are not watched any more.
- **The price feed is asked again** until it has the stop's contract, also after a restart or a
  switch of the mode. When nothing has watched a stop for about a minute in market hours, you are
  told once.

### Orders that wait in the Action Center (on by itself)
- **The server decides when you press Place,** from what is held at that moment, whether an order
  closes. If your positions could not be read then, the page says so, and approved such an order goes
  only if it closes what you hold.
- **A stop or a target you approve while another exit of the position is on its way** is not dropped:
  it waits on and says so. Approve it again and it is placed for what is left.
- **Approve all** sends the orders on one contract in the order in which each can fill: none turns a
  position, and none is left resting for a position that the same press closed.
- **Orders from outside** (TradingView, scripts, other programs) go exactly as before.

### The screener (off until you switch it on)
- **15, 30 and 60-minute lines are ready at the day's first candle,** for shares and indices: the
  screener keeps the 15-minute candles of the last 90 sessions and reads the new ones in the evening.
  The ready-made screens "15-min EMA cross" and "Supertrend turn with volume, hourly confirmed" can
  be used.
- **NIFTY 100, 200 and 500:** download the list from the index's own page and give the file to the
  Screener page. It shows what it found and what it did not, and keeps the list when you agree. It
  says when the list is over 200 days old, or older than the one it has. A screen on these lists is
  checked once a day, after the close. "Volume spike" works once the NIFTY 500 list is there, and the
  watchlist offers the list too. SUDARSHAN never fetches it.
- **A screen that Claude drafts for you** opens in the rule builder from a link, or from a paste.
  Nothing is saved until you press Save.
- **A refusal that names a number,** such as "EMA 500 needs ...", is shown again.

### Hinglish in the family view (off until you set the family view up)
- **A third language for a member,** beside English and Gujarati: the family bot, the notifications,
  the menu and the newer screens, in Hindi written in English letters. You choose it on the member's
  card, they in their Settings, or with `/language hi` in the bot. The first screens of the family
  view, the names in the menu and trading words stay in English.

### What the install does this time
- **A backup first,** as on every install. If the app does not come up healthy, the deploy rolls back
  to v0.28.0.
- **One new setting, written as off.** No new service and no new step in OpenAlgo's upgrade list
  (58). The screener's own file gains one step (9), room for the 15-minute candles.
- **Packages:** none new. `orjson`, which the app stopped using in v0.28.0, is taken off the server
  now.
- **Upstox, once the screener's 15-minute candles are on:** about 1,300 requests on the first evening,
  spread over an hour and a half, then one for each share an evening; and one read of prices after
  16:05 for a list. They have their own share and never make an order wait.

### What you must do
- **Publish when the link comes.** The deploy tool installs it outside 08:30 to 16:00 on a trading
  day, once its build is done (about an hour).
- **Nothing on the server.**

### Checks after the install
Orders in Analyze mode only, each once, by your own hand, in market hours.

1. **The install:** About shows v0.29.0; Telegram said "v0.29.0 installed at ... A backup was taken."
2. **A stop approved late:** Semi-Auto on, one lot held. Put a Stop on it from Positions (it waits),
   then Exit (it goes at once), then approve the stop: nothing is sent, and the page says why.
3. **A stop for more than is left:** two lots held, a Stop for both (it waits), Exit one lot, approve:
   the stop is placed for one.
4. **Approve all** with a Close from the scalping terminal and a Stop of the same contract waiting:
   the position is closed, not turned, and no order is left resting.
5. **A scalping stop in Semi-Auto:** set one close to the price and let it hit. Telegram and the page
   say that its close waits; the Action Center holds it.
6. **A scalping stop in Auto:** the same; the close goes, and Positions shows nothing held.
7. **The new switch, if you want it:** `SUDARSHAN_SCALP_STOP_AT_ONCE` on "sandbox", and check 5 again:
   the close goes at once.
8. **Funds,** after midnight: the Dashboard and `/funds` on Telegram say that Upstox's funds service
   is closed.
9. **With the screener and `SUDARSHAN_FEED_REST` on:** the next evenings its health page counts the
   sessions up to 90; then "15-min EMA cross" is judged at 09:30. Compare one match with
   TradingView.
10. **With the NIFTY 500 file given:** add "Volume spike" and resume it. The first evening reads the
    days; the check after 16:05 of the next session judges nearly all of the 500.
11. **With the family view on:** set one member to Hinglish, and let a relative read the bot's
    `/help` and a test notification. Nobody who speaks it at home has read these lines yet.

### What is refused now that used to be accepted
- **An approved order of the app's own that closes, when nothing is held** or the position is held the
  other way.
- **An approved order that was placed while your positions could not be read** and that would open a
  position: it waits on. Reject it, and place it again if you mean to open one.
- **A scalping stop's close in a mode other than the one it was set in:** it sends nothing and stays
  set.

### Still to check, or not covered
- **Nothing in this release has run on your server.** Every send in its tests is a stand-in; prices,
  order books and Upstox's answers were simulated.
- **A close that Upstox accepts and rejects a moment later** still ends the stop. The order alert
  tells you of the rejection; nothing watches the position then.
- **After five minutes of tries that failed,** a stop notices a new broker login or the end of what
  was in its way up to 30 seconds late.
- **While the app is in Analyze mode, stops set in Live are watched by nobody,** as before. They are
  watched again when you switch back.
- **The app's own Exit,** pressed in the seconds in which Upstox does not list an order you have just
  approved, does not know of that order. As before; look at Positions first.
- **Baskets and options orders** that wait are not compared with what you hold. If you get out before
  you approve one, reject it.
- **Only Upstox's first live answers can show:** whether a holding's quantity falls on the day you
  sell (the size of Protect rests on it); how the closing auction stands in the 15-minute candles;
  whether today's candles are there in the evening; whether the previous close is still yesterday's
  at 16:05. What v0.28.0's notes left to the first live answers stands too.
- **A share first followed in the middle of the day** has no morning in its 15, 30 and 60-minute
  lines; they say that they are warming up.
- **Lines on 1, 2, 3, 5, 10 and 20-minute candles** still start afresh each morning, and futures and
  options have no earlier minute candles.
- **A screen on NIFTY 100, 200 or 500** is not checked during the day.
- **Not in this release:** Live automation; the guard on Live orders; Protect in Live; NIFTY's own IV
  rank, which needs a year of stored history.

### Decisions taken by default (say the word and they change)
- **A stop's close that Upstox refuses is tried again** for as long as the stop is set.
- **An order of the app's own that v0.28.0 left waiting** goes only if it closes what you hold. Place
  an entry again.
- **A Sell of shares from Holdings** stays a plain order.
- **A stop or a target whose books cannot be read at the approval** waits on; a market close is one
  attempt, as in v0.28.0.
- **The screener asks Upstox** at most 500 times in half an hour for past candles.
- **A NIFTY list** must have nearly the number of shares its name says and hold nine in ten of the
  NIFTY 50. Its date is the file's own; you can change it.
- **Standing:** Cancel all's switch stays off until your own Live check and your word.

### Reviews
- **Every part was read by someone who had not built it.** The reviews of the screener and of the
  orders said: fix first. Their points are mended, each with a test that fails without the mend.
- **The orders:** an approved stop for the rest of a position was dropped when the exit before it was
  a moment late at Upstox; a stop could stand as set while the price feed had not taken its contract;
  and a stop that kept trying would have used up the reads that your own Exit needs.
- **The screener:** one short session in the past days, such as Muhurat, left the longer lines nearly
  without them; a share first followed at 11:00 could be told a cross of the morning hours late; and
  one refused answer for NIFTY held back the evening's reading of every share.
- **The order path was read once more with everything put together,** by a third reader, and that
  found the worst one: with a stop set and no broker login, over a weekend for example, the app lost
  an open file with every new try for the price feed, about sixty an hour, and would in time have
  stopped answering. It also found the stop of the rest, above. Both are mended.
- **None of the three found a way** in which a stop or an approval sends a second close or turns a
  position.
- **The upgrade was rehearsed offline** on a filled copy of v0.28.0: no step failed, a second run
  changed nothing, and the app then started without an error in both ways it can run.
- **That everything ships off was tried, not only read:** each new address was asked once, each order
  feature answered that it is off, and an exit, a cancel, a change, Exit all and Cancel all named for
  the other mode were each refused with nothing sent.

## v0.28.0 (26 Dec 2026)

More to read, and an order path that says what it does, on top of v0.27.0. To read: **Market
today** (what FIIs and DIIs did, and what moves NIFTY), 30 levels of market depth, the **net
worth** of the whole family, the family view as each member sees it, and new alerts: on a
position's profit or loss, the put-call ratio, max pain and India VIX's rank. For your orders: an
order goes in the mode that stands on your screen, Live or Analyze, or not at all; Exit in Analyze
mode no longer waits in the Action Center; and a close you approve late closes only what you still
hold. OpenAlgo stays at 2.0.4.4. **This release brings no new way to place an order, and installed
and left alone it sends, changes, cancels and converts nothing that v0.27.0 did not. What changes
at once on the orders you already use stands first, below.** The one part that touches an order by
itself, the server watch and your GTTs, stays behind the watch's own switch, which is off.

### What changes for you from the day you install it
- **An order goes in the mode you see, or not at all.** Live and Analyze can be switched on
  another device while a screen still shows the old one. Until now an exit could then go to the
  Sandbox and read as sent, or a practice order could go to Upstox. Now nothing is sent, and the
  screen says it: "The app was switched to Live meanwhile. Nothing was sent." It then shows the
  mode the app is in.
- **Exit in Analyze mode goes at once with Semi-Auto on,** as it does in Live. Until now it waited
  in the Action Center while the phone said "Exit sent".
- **An order that waits for your approval says so,** on every screen, and is never called sent or
  placed.
- **A waiting order of the app's own keeps the mode it was made in.** Approved while the app is in
  the other mode it sends nothing and waits on, and the page says why. An alert's order names no
  mode: as before, it goes in the mode the app is in when you approve it.
- **A close from the scalping terminal that you approve later** closes only what you still hold,
  and with nothing held it sends nothing. You need not reject it by hand any more.
- **A Buy from the scalping terminal that waits for your approval gets no stop yet.** With a stop or
  a target for every entry switched on, the terminal used to keep a stop for a position that was
  not there. Now it says so. Nothing sets one when you approve either: set them on the position
  then.
- **The x on a position in the chart terminal (/trading)** is the app's own Exit now, sized by the
  server. It was a plain market order of the size drawn there.
- **Market today** is a new page (menu, Analyse), with a small card on the Dashboard.
- **Net worth** is a new view in Portfolio.
- **30 levels:** the market depth sheet, from a watchlist row or the phone chart, has "5 levels"
  and "30 levels".
- **"See what they see"** on a member's sheet (Family) opens the family view as that member has it.
- **A page that could not be read says so, with Try again.** Some forty pages of OpenAlgo's said
  "nothing yet", 0 or an empty box then. API key is one of them: it now says not to make a new key.
- **The Telegram bot says Orders and Trades,** like the app. `/orders` and `/trades` answer, and
  the old commands still work.
- **NIFTY 50 and NIFTY Bank are the lists of today again,** in the screener and the watchlists too;
  ours were out of date. In a saved NIFTY 50 screen the shares that left the index (Hero MotoCorp,
  IndusInd Bank, Wipro, and Tata Motors under its old symbol) show as "left" once, at the first run
  after the install.
- **Small things:** a share's chart opened before 09:15 ends on yesterday's closing price; the chart
  terminal's toolbar fits a 1280 px laptop; more buttons and switches are big enough for a thumb; a
  page that breaks says what to do next.

### On by itself, and what stays behind a switch
- **On by itself after the install:** all of the points above.
- **Inside "Market alerts", which is off until you switch it on:** the new alerts.
- **Off for each member until you switch it on:** the household's net worth in the family view.
- **Inside the server watch (`SUDARSHAN_BRACKET`), which is off:** a GTT of yours that waits on the
  same contract.
- **As before:** automation is Sandbox only; the risk guard checks Analyze-mode orders only; the
  four switches for orders of v0.27.0, Cancel all's switch, market alerts, the screener, Watchlists
  v2, charts across devices, the family view, phone notifications, the assistant and the TRINETRA
  view stay as you have them.

### The mode of an order (on by itself)
- **Every order, exit, cancel and change the app's own pages send names the mode on the screen,**
  and the server refuses it when it is about to go the other way: the order ticket, Exit from
  Positions, the Dashboard, the watchlist and the charts, Exit all, Cancel, Cancel all, Modify,
  Quick order, the scalping terminal, baskets, splits and options orders.
- **After such a refusal** the screen turns to the other mode and sends nothing for a second and a
  half, exits included, so that the second tap of a fast finger is not an order in a mode you did
  not mean.
- **An order ticket, a basket or a spread you had filled in before the switch** is never sent in the
  other mode, also when the phone was asleep meanwhile. It says that the app was switched, and
  closes.
- **An order in several parts** is asked again for each part: a switch in the middle stops the
  rest.
- **Orders from outside** (TradingView, scripts, other programs) name no mode and go exactly as
  before.

### The Action Center (on by itself)
- **It names the mode** beside a waiting order of the app's own (an alert's has none), and an
  approval pressed on a page that shows the other mode approves nothing.
- **It says what an approval did:** why nothing was placed, that only two of a basket's three went,
  or that it is not confirmed and to look at Orders before you approve or place it again. In the
  Approved list such an order says "Nothing sent" or "Not confirmed". A basket or a spread of which
  only a part went says how many and why, never "failed" and never in green.
- **A scalping close is sized when you approve it.** "Approved. Only 65 of the 130 was still held,
  so 65 went out." or "Approved, but nothing was sent. ... is no longer held as MIS." It never
  closes more than you hold, and never while another exit of the position is on its way.
- **Approve all** sends the closes before new entries. Another waiting order that sells the same
  position goes before its close, so that the close finds only what is left; one inside a waiting
  basket does not, so approve such a basket by itself.

### Market today (on by itself; it only reads)
- **FII and DII, cash:** what each bought and sold in the last published session, net; the last ten
  sessions; and month by month since April 2026.
- **FII in futures and options:** the contracts they hold long and short at the day's end, and how
  the long share moved. It shows what they hold, not what will happen. These figures usually come
  an hour or two after the cash ones; a kind that is a day behind shows its own day.
- **What moves NIFTY,** in real time while the page is open: the points each heavy share gives or
  takes, and how many of the index's shares are up and down. NIFTY Bank is one tap away. The
  weights are NSE Indices' of 30 Nov 2026, so the points are close, not exact, and the page says
  of which day they are.
- **Where it comes from:** Upstox, with your morning login, about once a session, from 18:00 of its
  day. Nothing is asked of NSE.

### 30 levels of market depth (on by itself)
- **For NSE shares and NSE futures and options,** with your Upstox Plus: the quantity bid and
  offered in the 30 levels, which of the two is larger, and a bar behind each quantity, on every
  tick.
- **Only while that sheet is open** are 30 levels streamed. Every other screen keeps five, also on
  your other devices.

### Net worth (on by itself with Portfolio)
- **The whole family, one member, or yours alone:** what is owned less the loans, by kind and by
  member, with what it was made of and a line over time. Shares move with their prices; each other
  part says of which day its value is.
- **Not counted, and said on the page:** archived tabs, a loan that stands on no tab, futures and
  options you typed into a tab, open positions, and shares bought with margin (MTF). Margin from
  pledged shares is never counted, because it is not yours.

### The family view: what they see, and the household's total
- **"See what they see":** the member's own screens with your band above them, "You are only
  looking. Nothing can be changed, and prices are as last read." It signs nobody in, does not move
  their phone, and writes one line in the audit record. Their settings and the option chain are
  left out, and the page says so.
- **The household's net worth for a member** is one more switch under "Also show them": one figure
  on their Portfolio page, at the last close, never what it is made of. Before you switch it on the
  page names what that member could work out from it, for example the worth of a tab you have not
  shared. With their profit and loss hidden they see no total; with their funds hidden your trading
  account's cash is left out of it.
- **A holding with no buying price** says so in the family view. It said "Avg 0.00".

### New alerts (inside Market alerts, off)
- **The button "Alert on profit or loss" is on every open position's sheet** from the install on.
  While market alerts are off it opens the Alerts page, which says so.
- **On one open position:** at a profit or a loss of the amount you choose, from the position's own
  sheet ("Alert on profit or loss") or from the Alerts page. The figure is the one on the Positions
  page. The alert ends when the position is closed, turned or converted, and one on a delivery buy
  when the shares move to your holdings. If the position was closed and no order update came, the
  alert ends and tells you.
- **On an index's put-call ratio, and on its max pain** when it moves to another strike and stays
  there for three minutes: of the 21 strikes nearest the money of the nearest expiry, for NIFTY,
  BANKNIFTY, FINNIFTY, MIDCPNIFTY, SENSEX and BANKEX. A ratio already past your level at the open,
  or when the strikes move with the index, is not told; the card says so.
- **On India VIX's rank or percentile** in its last year.
- **On every option of a list:** its delta, or its IV once `SUDARSHAN_FEED_IV_UNIT` is set.
- **When an alert cannot be checked** its card says why, and the Alerts page counts such alerts.
  After five minutes of that in market hours you get one message, and one more when it is checked
  again. This holds for every market alert.

### The server watch and your GTTs (off)
- **Until now a GTT of yours was neither seen nor cancelled** when the server closed the position,
  and could open a new one weeks later. Now the sheet names it, and the server cancels it before
  its exit, as it does your resting stop. While a GTT still waits, nothing is sent. If the list of
  GTTs cannot be read, the exit goes and the message says to look for one.
- **A GTT for delivery is never touched,** nor one for more than you hold, on the other side, or
  not placed by you.

### What the install does this time
- **A backup first,** as on every install. If the app does not come up healthy, the deploy rolls
  back to v0.27.0.
- **No new service, no new setting and no new step in OpenAlgo's upgrade list** (58). The market
  alerts' own file gains one step (4) when market alerts are switched on; it only adds room for
  new data.
- **Packages:** `orjson` has holes nobody has mended yet, so the app does not use it any more. The
  server takes its copy out at the install after this one. axios, kaleido and choreographer are
  raised.
- **Upstox:** the FII and DII figures, about once a session; and one more subscription while Market
  today or a sheet with 30 levels is open.

### What you must do
- **Publish when the link comes.** The deploy tool installs it outside 08:30 to 16:00 on a trading
  day, once its build is done (about an hour).
- **Once, for the bot's menu:** send BotFather the list of commands again (`sudarshan/README.md`,
  "The Telegram bot's name and picture", step 5).
- **Nothing on the server.**

### Checks after the install
Orders in Analyze mode only, each once, by your own hand, in market hours.

1. **The install:** About shows v0.28.0; Telegram said "v0.28.0 installed at ... A backup was
   taken."
2. **Exit in Analyze mode with Semi-Auto on:** buy one lot (it waits: approve it in the Action
   Center), then Exit, and with another lot Exit all. Each goes at once, and nothing new stands in
   the Action Center. Cancel and Modify of a resting order the same.
3. **Two phones:** both on Positions with one lot held in Analyze. Switch the mode on one, then
   press Exit on the other: it says that the app was switched and that nothing was sent, and then
   shows the new mode. Switch back to Analyze.
4. **A waiting order and the mode:** with Semi-Auto on place an order in Analyze (it waits), switch
   to Live and approve it: nothing is sent and it still waits. Switch back to Analyze and approve
   it: it goes.
5. **A close approved late:** hold two lots in the scalping terminal in Semi-Auto and press Close
   (it waits). In Positions use "Exit part" for one lot: it waits too. Approve that first, then the
   close: only the other lot goes, and the page says so. Then Close again with a lot held, Exit it
   from Positions (it goes at once), and approve the close: nothing is sent.
6. **Market today,** after 18:00 on a trading day: the figures are those of
   upstox.com/fii-dii-data; index options show calls and puts apart; "By month" names the right
   months. In the session: the index's move is the one on the Dashboard.
7. **30 levels:** a NIFTY option in the watchlist, its sheet, "30 levels": 30 rows within a second
   or two. The same contract's chart on another device keeps ticking, also after you close the
   sheet.
8. **Net worth:** the total against what you know; with a position open, "held as margin" and
   "profit not settled yet" against the Upstox app.
9. **"See what they see"** beside that member's own phone: the same screens and figures.
10. **With market alerts on:** an alert on an open position names "Read at ..." with the figure of
    the Positions page, and one fire comes at that figure; one on NIFTY's put-call ratio shows a
    ratio on its card. With an alert on a Live position, switch to Analyze for six minutes: one
    message says that it is not checked, and one more, about a minute after you switch back, that it
    is again.
11. **The server watch, only if you use it, in Live, one lot:** a GTT of yours on the same
    contract, placed in the Upstox app far from the price: the sheet names it, and when the
    server's level comes, Orders shows it cancelled before the exit.

### What is refused now that used to be accepted
- **An order of the app's own pages in the mode the app is no longer in.**
- **An approval of the app's own order made in the other mode;** it waits on.
- **An approved scalping close with nothing held,** or while another exit of it is on its way.
- **Any order press in the second and a half** after the app said that the mode was switched. The
  kill switch is not held back.

### Still to check, or not covered
- **Nothing in this release has run on your server.** Every send in its tests is a stand-in;
  prices, order books and Upstox's answers were simulated.
- **Only Upstox's first live answers can show:** whether DII's figures come in rupees or in crore
  (the page tells them apart by their size); how calls and puts are named; how soon a day appears;
  whether its "available" cash is already less the margin in use.
- **In Semi-Auto a scalping stop stands down once its close waits for you:** OpenAlgo does it so.
  Until you approve, nothing protects that position. The Exit in Positions goes at once.
- **Other orders that close wait in Semi-Auto as plain orders at their own size:** "Exit part",
  Stop and Target on a position, a Sell from the order ticket, and "Close half" in the chart
  terminal (/trading). If you get out before you approve one, reject it: approved then, it opens a
  position the other way. Older than this release.
- **A scalping close above the exchange's freeze quantity** whose every part Upstox refuses reads
  "not confirmed", and other exits of it are held for up to 150 seconds. Older than this release.
- **Shares still arriving (T1)** are counted in Performance and Risk, and not in Net worth. The
  first live read decides which is right.
- **A position alert** can still fire for up to 15 seconds after the position was closed, when the
  order update of that close was lost.
- **An alert on an option chain:** in a quiet index (BANKEX, FINNIFTY) an option can send nothing
  for ten minutes, and the card then says "Not checking".
- **The x on a position in the chart terminal** asks nothing, as before. On shares you sold from
  your Holdings today it buys them back, as Exit in Positions does after its question.
- **NIFTY's and BANKNIFTY's own IV rank** needs a year of stored history and is not here yet.
- **Said late:** the server watch's own messages also come on Telegram only. v0.27.0's notes
  named only TRINETRA's and the kill switch's.
- **Not in this release:** 15-minute screens and the NIFTY 100, 200 and 500 lists; Live automation;
  the guard on Live orders; Protect in Live.

### Decisions taken by default (say the word and they change)
- **The household's total** is the last full close, not the figure of the moment, and is off for
  every member.
- **An approval is one attempt:** a close that found nothing to close ends as "Nothing sent" and
  does not wait again.
- **Approve all** sends closes before entries, an order that sells the same position before its
  close, and otherwise keeps the order it had.
- **A Buy that waits** in the scalping terminal has no stop or target, also after you approve it,
  until you set one on the position.
- **A GTT for delivery** is never cancelled by the server.
- **The chain alerts** look at the 21 strikes nearest the money, as the screener does, not at the
  whole chain.
- **Standing:** Cancel all's switch stays off until your own Live check and your word.

### Reviews
- **Every part was read by someone who had not built it,** and each review said: fix first. Their
  points are mended, each with a test that fails without the mend, but for two older ones that stand
  under "Still to check": orders that close and wait as plain orders, and a scalping close above the
  freeze quantity.
- **The orders were read twice.** The first review found that an approved close could be answered
  from a refusal two seconds old and end while the position was still held. The second found that
  after a refused order the same button could send it again at once, now in the other mode; that an
  approval with no answer read as failed; that Approve all could buy and then sell the same
  contract; and that an order from the chart terminal whose answer was lost said to try again. Of
  the server watch it found two faults about a GTT that sells while it is being cancelled.
- **The whole order path was read once more** with everything put together, **and that review said:
  fix first,** for two. Approve all sent a close before an alert's sell of the same contract, and the
  sell then opened a short. And a Buy that waited lost its stop without a word. Both are mended, with
  an older one: a ticket filled in for Analyze, on a phone that slept while the app was switched to
  Live, was sent as a real order. It found nothing that sends, changes or cancels an order by itself
  that v0.27.0 did not.
- **Market today:** it read the past days of 51 shares so fast that an order from the same phone
  could have waited seconds, and it named the wrong day when one kind of figure was late.
- **30 levels:** the install could have taken out packages the app still needs. Now only what a
  release names by its name goes, and a rollback puts it back.
- **Net worth:** a tab that could not be worked out still had its loan subtracted.
  **"See what they see":** it could say "Real-time" where the member has closing prices. No way into
  it was found for anybody but you.
- **The new alerts:** a position alert could fire after the position was closed, when the order
  update was lost; and an alert that could not be checked said so on its card only.
- **The upgrade was rehearsed offline** on a filled copy of v0.27.0: no step failed, a second run
  changed nothing, and the app then started without an error in both ways it can run.
- **That everything ships off was tried, not only read:** each new address was asked once, each
  order feature answered that it is off, and an exit, a cancel, a change, Exit all and Cancel all
  named for the other mode were each refused with nothing sent.

## v0.27.0 (27 Dec 2026)

New ways to handle a position, and more to read, on top of v0.26.0. For your orders: an order left
behind when its position closes is cancelled by itself; all the legs picked on the option chain go
from one question; an Intraday position becomes NRML or Delivery; **Quick order** buys index
options at the money from one phone screen and exits them; and the server can keep a stop, a
target and a trail. To read: the family view's newer screens, Telegram's messages on your own
phone, your trading read by Claude on your phone, and the days before today in the screener. One
page turns features on and off from the phone, and the small phone points v0.26.0's notes left for
this release are done. OpenAlgo stays at 2.0.4.4. **On the way to an order: every new way ships
switched off. Installed and left alone, this release by itself sends, changes, cancels and
converts nothing that v0.26.0 did not, in Analyze mode or in Live. Each new way starts only when
you switch it on, by a switch of its own. Two things change at once on the orders you already use.
A future or an option you traded today that Upstox's positions leave out is no longer sized by a
guess: its Exit is held back. And in Semi-Auto mode a close that waits for your approval no longer
holds back the position's other exits.**

### What changes for you from the day you install it
- **A contract Upstox's positions leave out is named, not exited by a guess.** When a future or an
  option you traded today is still missing from Upstox's positions 150 seconds after a fill, Exit
  and Exit all send nothing for it and say so: look at it in the Upstox app. Shares on NSE and BSE
  are never treated so. This is the cure v0.26.0's notes promised.
- **A close that waits for your approval holds nothing back.** In Semi-Auto mode in Live, a close
  from the scalping terminal waits in the Action Center. Until now every other exit of that
  position was refused meanwhile, for 150 seconds or longer; now Exit and Exit all go at once. If
  you close the position that way, reject the waiting close: approved later, it goes at its old
  size and can open a position the other way.
- **Removing one AI app ends its access at once.** Revoke beside an app (Admin, Remote MCP) stops
  that app at its next question, and your other apps keep their access. The kill switch now ends
  the assistant's access too while the risk guard checks Analyze-mode orders only.
- **A button under Telegram's messages** opens the app on the page the message is about ("Open
  Orders", "Open Positions", "Open Reports"). It is there when the server's own address setting is
  the https address you open the app at; without that, the messages are as they were.
- **A page opened while you are logged out opens after the login,** through the login code and the
  Upstox login too. It used to end on the dashboard.
- **Orders and Trades are the one name of their pages.** The menu said "Orderbook" and
  "Tradebook", the browser's tab "Order Book" and "Trade Book".
- **A page that could not be read says so in plain words.** Automation, Risk, System, Features and
  Auto login keep their title then, with "Try again" and a way back; Connected devices has "Try
  again" too. OpenAlgo's own pages say what to do next, for example "OpenAlgo is not answering
  just now. It may be starting again: try again in a minute." When a change got no answer they say
  that it may have been done, and to look at Orders before you do it again. The Agent page says
  what it is, and that SUDARSHAN does not need it.
- **On a small phone with Larger text,** a question keeps its title and its answers in sight, and
  an index's name is whole on its tile. Three indices go by the short name of their contracts
  there: FINNIFTY, MIDCPNIFTY and NIFTYNXT50.
- **Words:** the menu has three new entries: "Quick order (off)" under Trade, "Phone
  notifications" and "Features" under System. The question before a logout says that phone
  notifications keep arriving. Sector Rotation and Portfolio Analyzer call the source of their
  prices Upstox or Historify. The System page and /server say "server check" for what looks at the
  server every 2 minutes, because "Server watch" is now the stop the server keeps. An order
  another program sends under the name of one of SUDARSHAN's own screens goes as asked and is
  listed with "(outside sender)" after that name.

### On by itself, and what stays behind a switch
- **On by itself after the install:** all of the points above.
- **Four switches for orders, changed on the server only.** Each is `off`, `sandbox` (Analyze mode
  only, on the Sandbox's own orders and positions) or `on` (Live too):
  - `SUDARSHAN_LEFTOVER_CANCEL`: an order left behind is cancelled by itself;
  - `SUDARSHAN_LEGS_TOGETHER`: all the picked legs from one question;
  - `SUDARSHAN_CONVERT_POSITION`: Convert to NRML or Delivery;
  - `SUDARSHAN_BRACKET`: the server watch, a stop, a target and a trail the server keeps.
- **To change one of the four,** run these lines on the server outside 08:30 to 16:00 on a trading
  day, with its name and the value you want in the second line, then reload the app. The third
  line shows what is set now, and later installs keep it:

  ```
  APP=$(sudo sed -n "s/^[[:space:]]*APP_DIR=//p" /etc/sudarshan/deploy.env | tail -n1 | tr -d "\"'")
  NAME=SUDARSHAN_LEFTOVER_CANCEL; TO=sandbox
  sudo sed -i "s/^$NAME=.*/$NAME='$TO'/" "$APP/.env"; sudo grep "^$NAME=" "$APP/.env"
  sudo systemctl restart openalgo sudarshan-bracket
  ```

- **Quick order** is turned on on the phone, for that phone only: menu, "Quick order (off)", then
  "Turn on for Analyze mode". Live is a second choice in its settings ("Analyze and Live").
- **Phone notifications:** `SUDARSHAN_PUSH`, on the Features page or on the server; then menu,
  Phone notifications, "Turn on" on the phone, then each kind of message.
- **The family view:** its own steps, in their order (`sudarshan/family/README.md`, "Switching the
  family view on"); then each newer screen for one member at a time, under "Also show them".
- **The assistant:** the six steps in `sudarshan/assistant/README.md`, "Switching it on".
- **The days before today** have no switch of their own: they work while the screener is on and
  SUDARSHAN may ask Upstox for past candles ("Past candles from Upstox" on the Features page).
- **The Features page's own buttons** come after four commands on the server, once.
- **The wise order for anything that touches an order:**
  1. Analyze mode first, until you have seen each of its checks below.
  2. Then one lot in Live, one feature at a time, with the Upstox app open beside it, and not on
     an expiry day.
  3. In Live, neither the kill switch nor your limits hold any of these yet, as with every Live
     order today: the risk guard checks Analyze-mode orders only.
  4. Begin with the order left behind, because it only cancels. Then Quick order, then the legs.
     The server watch comes last, because it closes a position with nobody tapping. Convert stays
     at `sandbox` for now; its part below says why.
- **A stop resting at Upstox is the safer one.** It works while this server, its internet, the
  price feed or the Upstox login is down; the server's stop does not. Use the position's own Stop
  for the loss you must not exceed, and the server for the target and the trail.
- **As before:** automation is Sandbox only; the risk guard checks Analyze-mode orders only;
  Protect is in Analyze mode only; Cancel all's switch, market alerts, the screener, Watchlists
  v2, charts across devices and the TRINETRA view stay off.

### Exit, Exit all and a contract Upstox leaves out (on by itself)
- **Why:** Upstox's positions can answer without the row of a contract. 65 carried from yesterday
  and 65 sold today then read as "short 65" from today's orders alone, and Exit all would have
  bought 65.
- **Now** today's orders size such a contract only while each of its fills is at most 150 seconds
  old, so a position opened a moment ago still closes at once. After that nothing is sent for it,
  and the answer names it: "... has orders filled today, but Upstox's positions do not list it, so
  SUDARSHAN cannot tell how much of it you hold, and Exit all sent nothing for it. Look at
  Positions in the Upstox app, and close it there if it is still held."
- **Exit all closes the rest,** and never says that everything is closed while one is named.
- **The same rule** holds for an exit alert (size 0), an order that reduces or turns a position,
  and a scalping or strategy close. An order that only adds goes as before. So will an Automation
  entry, once Automation may send in Live, when today's orders of the contract add up to nothing
  held. Telegram and the phone's card about an order left working say nothing of such a contract,
  where they could have called it closed or short.

### An order left behind is cancelled by itself (off)
- **What it does:** a stop and a target set by hand are two orders. When one fills and closes the
  position, the other is cancelled within a few seconds and Telegram says so: "Target filled; your
  stop on NIFTY 29 DEC 25900 CE was cancelled (SELL 65, trigger ₹88.00)."
- **Only when all of this is so:** Upstox's own positions show nothing held of the contract; your
  own stop or target closed it, no more than 3 minutes before; and the order left is yours too,
  placed while that position was open, not changed after the close, and for no more than you held.
  When Upstox's positions are late it looks once more a minute later; if they still do not show
  it, the order is only told.
- **Anything else is left alone,** and in Live Telegram says why ("Not cancelled for you: ..."): a
  position you closed at market yourself, a strategy's or an alert's order, a GTT's, two stops
  that add up to more than you held, an order you placed or changed after the close, Semi-Auto
  mode.
- **It never places, changes or closes anything.** A cancel Upstox refuses is not tried again:
  Telegram says to cancel the order yourself.

### All the picked legs from one question (off)
- **What it does:** pick 2 to 4 legs on the option chain and open Payoff. Under "Trade the legs"
  stands "Place all 2 legs together". One question shows each leg in the order it goes, at market
  or with a limit price each, its product, the margin for the set, and what happens if one leg
  does not go.
- **Bought legs go first.** No sold leg goes until every bought one has filled; for that it waits
  10 seconds at most.
- **It stops at the first leg that is refused, not confirmed or not filled.** Nothing after it is
  sent, nothing before it is undone, and what filled is shown with its Exit.
- **Refused whole, with nothing sent:** in Semi-Auto mode, while an exit of one of the contracts
  is on its way, and when the app has gone to the other mode; in Analyze mode also by the kill
  switch and your limits. The same legs again within two minutes are asked about first ("This
  places them a second time.").
- **An Exit tapped while a leg of that contract is being sent** is refused with a sentence. The
  two never go together. A leg that only adds, by Upstox's own books, holds no exit back once it
  is sent, not even while it rests at its limit.

### Convert to NRML or Delivery (off)
- **What it does:** an Intraday position's sheet on the phone gets "Convert to NRML" (a future or
  an option, bought or sold) or "Convert to Delivery" (shares you bought), for all of it or a part
  in whole lots. The sheet shows the margin it needs beside what it needs now, and names a stop or
  a target that stays in MIS: that order does not follow, so cancel it and place a new one.
- **It says "Converted" only** once the positions show it and today's orders add up with them.
  Until then SUDARSHAN sends no exit of that contract, and says to exit it in the Upstox app if an
  Exit is still refused after a minute.
- **It refuses** while an exit of the position is on its way, and for a contract also held the
  other way in NRML; in Analyze mode also while the kill switch is on, because a converted
  position stays open overnight. Commodity and currency are not offered, and nothing is turned
  back to Intraday from here.
- **Keep it at `sandbox` for now.** The address and the fields of Upstox's call are those of its
  own documentation. How its positions look after a conversion is written nowhere, and a few more
  points are still to be compared (`sudarshan/books/LEGS.md`, part 3).

### Quick order (off)
- **What it is:** one phone screen for NIFTY, BANKNIFTY and SENSEX options: the strikes at the
  money, what you hold with its Exit, and two Buy buttons under the thumb, one for the call and
  one for the put. It never sells to open.
- **Each order asks first,** starts at 1 lot and goes as a limit: the ask plus 0.50, or another
  step you pick. A market order is offered on expiries within 35 days. One order is 20 lots at
  most, and never more than the exchange takes in one.
- **"One press sends"** can be chosen. It lasts for that day and that mode only, and Exit all
  always asks. A press still asks when the price is not current, when an earlier buy was never
  confirmed, and when the strike changed under your finger, also on a slow phone.
- **One press is one order.** With no answer in 8 seconds it says "Not sure if it was placed", and
  Buy waits until Orders shows the order, 150 seconds at most. Nothing is sent again by itself. A
  cancelled buy says "Cancelled, nothing bought" only when that is known, else "Cancelled. Check
  what is held."
- **If the app is switched between Live and Analyze as you press,** nothing is sent and it says
  so: "The app was switched to Live meanwhile. Nothing was sent."
- **With "Analyze mode only", Live offers your held options' Exit:** no Buy and no Exit half.
- **Exit half** is not sent when less is held than its button showed: "This position has changed,
  so nothing was sent. Look at it again, then press." In Live with Semi-Auto mode on it is not
  sent either, and says why: "Semi-Auto is on: this exit would only wait for your approval in the
  Action Center, so it was not sent. Use Exit to close the whole position now, or switch to Auto,
  then press again."

### The server watch (off): a stop, a target and a trail the server keeps
- **What it does:** on an open position's sheet, "Set stop, target or trail". The server then
  judges every price, and when a level is reached it closes the whole position at market. It never
  opens one and never sells more than you hold. Futures, options and shares of NSE and BSE, 40
  positions at most. A trail only ever tightens.
- **The sheet gives the warning too:** "A stop order resting at Upstox is safer. Use the
  position's own Stop button for the loss you must not exceed, and the server for a target or a
  trail."
- **Your own stop or target beside it:** when the server's level is reached, it first cancels your
  own order resting at Upstox, then exits. It cancels only when its exit may go now. While an
  earlier order of the position has not ended (Telegram says so after 30 seconds), or another
  order already closes all of it, it sends nothing and your order stays. If it cannot cancel, it
  sends nothing and tells you. It cancels only an order you placed yourself, for no more than you
  hold; never a strategy's, an alert's or a GTT.
- **It says when it is not watching.** "The server is watching." always stands with the last price
  and its time. When the price feed or the login fails, the sheet says so at once and Telegram
  after 20 seconds, with what to do instead; it also says when one contract's prices have stopped
  coming. If the watching itself stops, the sheet says so at once and the server check tells you
  on Telegram, about 4 minutes later.
- **An exit Upstox refuses** is told with its reason and tried again after 5, 10, 20 and 40
  seconds, then each minute, while the price is still past the level. An exit with no answer is
  never repeated: it waits until your orders show what became of it.
- **A position you bought again after the server's exit is not sold,** and Telegram says that the
  server is not watching it.
- **In Semi-Auto mode too** the server's exit goes at once. It never waits for a tap.
- **It goes on the next day** for a future or an option you carry. It ends by itself when you
  close, turn or convert the position, when the contract stops trading, and at the close for
  shares bought that day for delivery.

### The family view's newer screens (the view itself is off)
- **"Also show them"** on a member's card has one switch for each, off for every member and for
  that member alone: a list of their own (10 shares or indices), price charts, an index's option
  chain, your saved scans, the journal and a day's report, your goals, TRINETRA's market reading.
  A member you show funds to gets a Funds card.
- **Never on any of them:** a way to order; your orders, positions or levels on a chart; a symbol,
  a price or a note of your trades; a scan's conditions; TRINETRA's scores or reasons.
- **Money is a second switch.** The journal starts with counts only ("With the money"). A goal
  shared without its amounts ("With the amounts") shows whether it is on track, not how far it has
  come. With a member's Orders hidden, the journal shows them no count of trades of any kind.
- **A part you switch off** stops on their open screen within seconds. One member's phone can no
  longer slow or block another's.
- **The Family page tells you** when a switch or a member's privacy has not reached OpenAlgo, and
  what to do: switch it off, then on again, or press Save.
- **TRINETRA's own words** reach a member only when they are plain words of a market reading;
  otherwise the card says which way it leans.
- **Language:** the menu and the newer screens are in English or Gujarati, by the member's card.

### Telegram's messages on your own phone (off)
- **What comes:** fills and rejections, market alerts, screener results, automation, server and
  login problems, reports. Each kind is off until you turn it on. A tap opens its page in the app;
  it never exits or cancels anything.
- **Telegram stays as it is, and stays the sure channel.** A phone that is offline or saving
  battery can show a notification late, or not at all. One that is too old is dropped: after 5
  minutes for a market alert or a screener result, 30 for a fill, 12 hours for a report.
- **"Hide details" is on from the start.** A fill reads "Order filled", a market alert only
  "Market alert", a screener result only "Screener", each with "Tap to see it in SUDARSHAN." No
  instrument, quantity or price is on the phone until you open the app.
- **Up to five phones and computers.** Remove, beside a phone in the list, stops it. Logging out
  does not.

### The assistant: ask Claude about your trading (off)
- **What it does:** you connect SUDARSHAN to the Claude app and ask in Gujarati, Hindi or English
  about your trades and days, the portfolio, an alert and why it came, your screens, TRINETRA's
  readings, or whether everything is running. Each answer says when its figures were read.
- **It only reads.** That connection has no tool that places, changes or cancels an order, changes
  a setting or sends a message. It can draft a screen from your sentence; nothing is saved.
- **Know this first:** what Claude reads becomes part of that chat in your Claude account. You can
  keep it out of some areas ("Let it see less" in its README).
- **Ending it:** "Disconnect the assistant" on the System page ends every app, Revoke ends one.
  The kill switch, a logout and a new password end them all. Nothing comes back by itself.
- **While it is on,** a market alert on Telegram ends with a short number such as #482, to ask
  about. Members' names are taken out of every answer; while the family view is not answering, a
  tab you named is called "a portfolio tab".

### The days before today in the screener (off)
- **What it does, once on:** from 16:10 each evening, and from 06:30 to 08:30 for what is still
  missing, the server reads the daily candles of the indices, every F&O stock and the shares your
  screens look at (300 at most). It keeps the last 620 sessions and puts them before today's
  candle.
- **What a screen can then say:** a 200-day average, day and week candles, the high, low and close
  of yesterday, last week and last month, the 52-week high and low, average turnover.
- **The After entry tab** shows how entries moved after 1, 2, 3 and 5 sessions, with NIFTY 50 over
  the same time.
- **What it does not judge:** after a split, a bonus or a missing day a share reads "Not checked"
  with the reason, until its earlier days agree with today's prices. Futures and options have no
  past days.
- **The option chains** of NIFTY and BANKNIFTY are kept once a day after the close. No screen
  shows them yet.

### Features on and off from the phone
- **Menu, Features:** a card for each of 15 features that only read or tell: market alerts, the
  screener, the journal, the family view, phone notifications and ten more. It asks for your
  account password each time, and every change comes on Telegram.
- **Its buttons come after four commands on the server,** about five minutes, once. Read them at
  GitHub (`sudarshan/switches/README.md`, "Installing it, once"): the app never shows one. Later
  releases keep that part up to date by themselves. Until then the page only shows what is on, and
  says "This server cannot change settings from the phone yet".
- **Nothing that places, changes or cancels an order, or guards one,** can be changed there. The
  page lists those with their state under "Changed on the server".
- **From 08:30 to 15:45 on a trading day** nothing can be turned on, and what would restart the
  app or the price feed cannot be turned off.
- **A change that does not come up** is put back by itself. One that was stopped half way is
  finished by itself, after the market's close if the app or the price feed must restart for it.
  Telegram tells you of both.

### What the install does this time
- **A backup first,** as on every install. If the app does not come up healthy, the deploy rolls
  back to v0.26.0.
- **Two new services,** running and switched off: the server watch (port 5587) and phone
  notifications (port 5589). Both answer on the server itself only. Each takes about 75 MB of
  memory and can never take more than 192 MB. The limit for all of SUDARSHAN's services together
  stays 2.5 GB.
- **Four lines in OpenAlgo's settings file,** all `off` (the four names above), and one new file,
  `/etc/sudarshan/push.env`, with `SUDARSHAN_PUSH='off'`. A value you chose yourself is never
  changed.
- **No new step in OpenAlgo's upgrade list** (58, as in v0.26.0). The screener's own file gains
  one step (8, the days before today) and the family's one (3, a member's own list): both only add
  room for new data and change nothing that is there. The two new services make their own files
  only once they are switched on.
- **Upstox:** no new connection, and with everything off no new request. **Packages:** none new.

### Order paths
- **Nothing new sends, changes or cancels an order until you switch it on,** and each has its
  Analyze-mode check below.
- **No second way to Upstox:** the legs, Quick order, the server's exit and each cancel go through
  the senders the app already has. One call to Upstox is new, Convert's.
- **On the orders you already use, two things changed,** both above: an exit of a contract Upstox
  leaves out is held back, and a close that waits for your approval holds no other exit back.
  Neither sends anything by itself.
- **Unchanged:** automation sends to the Sandbox only, the risk guard checks Analyze-mode orders
  only, and with its switch off Live Cancel all sends what it sent before.

### What you must do
- **Publish when the link comes,** v0.26.0 first if it is not installed yet. The deploy tool
  installs it outside 08:30 to 16:00 on a trading day, once its build is done (about an hour).
  Published on Sunday 27 Dec, Mon 28 Dec is its first trading day.
- **Nothing on the server,** until you want to switch something on.
- **For the Features page's buttons:** its four commands, once, read at GitHub
  (`sudarshan/switches/README.md`, "Installing it, once").
- **Before the family view is switched on:** open the card of each member you added before this
  release and press Save once, so that OpenAlgo notes what their privacy hides. Until you do, the
  card says: "OpenAlgo has not noted these choices yet, so the journal and the goals show this
  member no figures. Save to send them."

### Checks after the install
Orders in Analyze mode only, each once, by your own hand.

With nothing switched on:
1. **The install:** About shows v0.27.0; Telegram said "v0.27.0 installed at ... A backup was
   taken."; order alerts work as before. On the System page, Phone notifications reads "Answering.
   Phone notifications are switched off." The server watch has no line there while it is off.
2. **The orders you already use:** in Analyze mode buy one lot and Exit it from its sheet; then
   buy two contracts and use Exit all (it closes everything open in the Sandbox, a strategy's
   too). One question each time, and one exit for each position in Orders.
3. **The button:** a Telegram message that comes after the install has one ("Open Orders" under a
   fill), and it opens that page. The next morning, tap one before you log in: the same page opens
   after the login. If a small browser opens inside Telegram, turn off In-App Browser in
   Telegram's chat settings.
4. **The menu:** Orders and Trades have those names. "Quick order (off)" says what the screen is
   and buys nothing. Features shows what is on, and what is changed on the server only. The
   question before a logout has the line about phone notifications; press Cancel.

For each order feature you want, at `sandbox` first, in market hours, with the order mode at Auto
and not Semi-Auto (the longer lists are in `sudarshan/books/LEGS.md` and
`sudarshan/bracket/README.md`):

5. **An order left behind:** buy one lot of an option; on its sheet set Stop below the price and
   Target a little above it. When the target fills, Orders shows the stop cancelled and Telegram
   says "Sandbox: target filled; your stop on ... was cancelled". Then once more with Exit in
   place of the target: the stop stays, and the card at the top of Orders names it. Cancel it
   there.
6. **The legs:** pick a call to buy and a higher one to sell, open Payoff, "Place all 2 legs
   together". The bought leg is first; both read "Filled at ...", and Positions shows both. Then
   two other legs with Limit, the bought one priced far below: after about ten seconds it says
   that no sold leg was sent, and Orders shows one order waiting. Cancel it there.
7. **Convert:** two lots of an option in MIS with a stop for both; "Convert to NRML" for one lot.
   The stop is named as staying, and Positions shows one lot in MIS and one in NRML. Convert the
   other, cancel the old stop, then Exit: it closes in NRML.
8. **Quick order:** "Turn on for Analyze mode", then buy two lots: the question names the
   contract, the quantity and the limit. Exit half: one lot is left, with its Exit. Exit it. Tap
   Buy twice fast: one question, and nothing goes until you answer it. In Live the screen says
   that it buys in Analyze mode only for now.
9. **The server watch,** one lot, one thing after the other:
   - a stop a little under the price: "The server is watching."; when the price gets there
     Telegram says "Sandbox: Server watch: stop reached", then "closed", and Orders shows one
     exit;
   - your own Stop on the position and a server target a little over the price: Telegram says
     "your order was cancelled", then "target reached", then "closed"; Orders shows your stop
     cancelled and one exit, and nothing is left working;
   - a trail of 5 points: the stop on the sheet follows the price up and never comes back down;
   - one more lot bought by hand: the sheet covers both. Then Exit the position yourself: Telegram
     says that it was closed elsewhere and that the server sent nothing.

For each reading feature you want:

10. **The Features page:** the fourth command prints eight lines that begin with PASS. A line that
    begins with FAIL says what to do, or which file to have looked at; the command itself changes
    nothing. Then turn "Analyze mode orders on Telegram" on and off again, outside 08:30 to 15:45
    on a trading day: two messages on Telegram.
11. **Phone notifications:** "Turn on", then "Send a test": it shows on the phone, and the page
    says when. With "Fills and rejections" on, the next fill shows as "Order filled", with no
    figure.
12. **The assistant:** ask "What is open now?" and hold the answer against Positions. Then press
    Revoke beside the app and ask again: it is refused. With a second app connected, that one
    still answers.
13. **The family view:** with a test member on a second phone, switch on Price charts and open one
    there; switch it off: its prices stop within seconds.
14. **The days before today:** the morning after both switches are on, a screen with a 200-day
    average no longer reads "Not checked", and the figure agrees with a chart.

### Live checks, only for what you switch on
One feature at a time, one lot, the Upstox app open beside it.
- **For everyone, a look only:** after your next round trip in a future or an option, does
  Positions, here and in the Upstox app, still list the closed contract an hour later, at 0? If it
  is gone, say so in the next work session: Exit all then names each such contract for the rest of
  the day, though nothing is held.
- **An order left behind at `on`:** a stop and a target at Upstox. When one fills, the other is
  cancelled in the Upstox app too, and Telegram says so.
- **Quick order at "Analyze and Live":** leave "Ask first" on. One buy, one Exit: one order each
  in the Upstox app.
- **The legs at `on`:** one set of two legs: the bought leg is filled before the sold one is sent.
- **The server watch at `on`:** only after every part of check 9, with Telegram reaching your
  phone, and with your own stop resting at Upstox. At the first exit Orders shows your stop
  cancelled before the server's order, one exit, nothing left working, and the position flat.
- **Convert:** not yet. When its open points are settled, one lot: if the answer says that the
  positions do not add up with today's orders, exit that contract in the Upstox app that day and
  say so.

### What is refused now that used to be accepted
- **An exit, an Exit all, an exit alert or an order that reduces or turns a position,** for a
  future or an option that Upstox's positions still leave out 150 seconds after a fill.
- **With the assistant on:** a tool of OpenAlgo's that SUDARSHAN has not named, and any question
  after the kill switch.

### Still to check, or not covered
- **Nothing in this release has run on your server.** Every send in its tests is a stand-in;
  prices, order books and Upstox's answers were simulated.
- **Only a live session can show:** how fast Upstox cancels your own stop before the server's
  exit; whether its positions keep a contract closed earlier in the day; how they look after a
  conversion; Upstox's real words in the new refusals.
- **Only a real phone can show:** Quick order under a thumb in sunlight, a notification while the
  phone sleeps, and what Telegram opens from its button.
- **The first 150 seconds:** a contract carried from an earlier day, sold today and left out by
  Upstox can still read as a short until 150 seconds after the sale. After an Exit all in Live
  that soon, look at your positions in the Upstox app.
- **The server watch:**
  - a GTT that has not triggered is neither seen nor cancelled: cancel it yourself after the
    server's exit, or it can open a new position;
  - after your own stop was cancelled the exit can still be refused. The position then has
    neither, and Telegram says so with what to do;
  - an exit whose answer named no order is settled by what you hold then;
  - a best price made while the service was down is not known to the trail, and one odd trade in a
    thin option can reach a stop, as it can at the exchange;
  - it shows on the phone's sheet, card and chart, not in the wide Positions table;
  - after a restore from the nightly backup, look at the sheet of each position you hold: the
    watches are those of that night.
- **Convert:** while a converted contract is held back, a restart of the app forgets that. Look at
  Positions before you exit it.
- **The legs:** a restart of the server in the middle sends no further leg. The screen says that
  the set is not confirmed; Orders has every leg that went.
- **Quick order:**
  - a strike you come back to can show its ask of a moment ago until its next price; a limit buy
    then goes at that ask plus the step;
  - in the Sandbox, an Exit pressed while an earlier half has not filled can leave a position the
    other way;
  - on a phone whose clock runs slow, a like order from another screen can be taken for your
    unanswered buy. It then says "An order like it is in Orders", never that you bought.
- **Phone notifications** travel through Google's service, which sees that a message went and
  when, not what it says. TRINETRA's own messages and the kill switch's report come on Telegram
  only.
- **The family view:** the list of plain words has not been held against TRINETRA's real labels
  yet.
- **The assistant** cannot tell a name you typed in a trade's note from any other word: leave
  names out of notes.
- **The days before today:** a bonus of less than about one share for three, in a share no screen
  was following that day, can go unseen. A screen that checks after the close measures its entries
  from that day's close, which could no longer be bought. Dividends are not added back.
- **Older than this release, and still so:** with Semi-Auto on, an Exit in Analyze mode waits for
  your approval like any other order. And a close from the scalping terminal that you approve
  later goes at the size it had when you pressed it, though less may be held by then: reject it
  and use Exit.
- **OpenAlgo's own pages:** the sentences we know of are in plain words now; one we have not met
  is shown as OpenAlgo wrote it. Its Telegram commands and Flow's blocks keep their own names for
  Orders and Trades.
- **Not in this release:** Live automation; the guard on Live orders; Protect in Live.

### Decisions taken by default (say the word and they change)
- **An order left behind:** when you close a position at market yourself, your stop is told and
  not cancelled. Two stops for more than you held are both left.
- **The legs** go at market unless you pick Limit, and a set is refused whole in Semi-Auto mode.
- **Convert:** a stop or a target in MIS stays and is named. In Semi-Auto mode it goes at once: it
  is your own tap, and no order.
- **Quick order** is off on every phone and asks each time. "One press sends" ends with the day.
- **The server watch** closes the whole position at market, and cancels your own order at Upstox
  first. Shares bought for delivery are watched only on the day you buy them.
- **"Hide details" also hides what you watch:** a market alert or a screener result names nothing
  on the phone.
- **The family:** a goal without its amounts does not say how far it has come, because beside the
  value of your portfolio that would give the target away.
- **The assistant** may read all nine areas once you connect it, unless you name fewer.
- **The Features page** asks for the password each time and turns nothing on from 08:30 to 15:45
  on a trading day.
- **The days before today:** 620 sessions of 300 instruments at most, no futures and no options.
- **Standing:** Cancel all's switch stays off until your own Live check and your word.

### Reviews
- **The review of the legs, the order left behind and Convert said: fix first,** for three things.
  A contract missing from Upstox's positions read as "nothing held", so the stop of a position
  still open could have been cancelled. After a conversion the position could be counted twice,
  and exits were let go at once. And the address of Upstox's call was not confirmed; it is the one
  its documentation names. All are settled, with the small points: an alert that names itself
  after a screen is not taken for you, and a leg holds its position while it is sent.
- **The review of Quick order said: fix first,** for four: a buy cancelled after a part had filled
  read "nothing bought"; "Analyze mode only" still sent a real Exit half in Live; a buy decided in
  one mode could go in the other when the app was switched in that second; and on a slow phone a
  press could buy the strike that had just moved under it. All are fixed, with its small points.
- **The review of the server watch said: fix first,** for five: it could judge a price from before
  a pause of the price feed; a watch you removed could come back; your own stop for a part held
  back the exit of the whole; your own stop left resting beside the server's exit could have
  opened a short; and it said that it was watching over a price an hour old. All are fixed. The
  fourth is why your own order is now cancelled first.
- **The review of the family view said: fix first,** before the view is switched on: a part
  switched off went on on an open screen, and one member's phone could use up what another's
  needs. Both are fixed, with its six small points, the count of trades among them.
- **The review of phone notifications said: land,** with small points, fixed since: "Hide details"
  now hides what you watch too. **Of the assistant it said: fix first,** for one: Revoke now takes
  effect at once.
- **The security review of the Features page's part on the server said: fix first,** for two: a
  change that was cut off could be finished in market hours, and a slow answer could leave one
  unfinished and untold. Both are fixed, with its five small points and one its builder found.
  Looked at again, the answer was: install it, yes. It found no way from that page to an order.
- **The review of the days before today said: fix first,** with nothing that stops the release: a
  pause of more than ten days, a failed download of the contract list, one previous close that did
  not match, or a special session could each have cost a share its past days. All four are fixed.
- **The whole order path was read once more** with everything put together, **and that review
  said: fix first,** for two. The server could cancel your own stop and only then find its exit
  held back by an earlier order; now it asks that first, and your stop stays. And in Semi-Auto
  mode in Live, Exit half went to the Action Center and held every other exit of the position
  back, the server's too; now it is refused in words. Both are fixed, with the small points: a leg
  that only adds holds no exit back, and an order the server once tried to cancel can still be
  cancelled later as one left behind.
- **The upgrade was rehearsed offline** on a filled copy, both ways: from v0.25.1 over v0.26.0 to
  this release, and from v0.25.1 straight to it. No step failed, both ways end the same with
  everything kept, and a second run changed nothing.
- **That everything ships off was tried, not only read:** in a throwaway copy of the app with
  nothing switched on, each new way was asked once, and each answered that it is off.

## v0.26.0 (25 Dec 2026)

OpenAlgo 2.0.4.4 under SUDARSHAN (it was 2.0.3.6), and nine pieces of SUDARSHAN's own on top of
v0.25.1: what a cancel, an exit and a change of an order say and do, the risk guard's reading of
an exit and Live's own limits, TradingView alerts outside market hours and the step before Live,
the last session's close on every chart, futures and options in your own portfolio tabs with
Excel import and equity ETFs in the tax paper, the journal's result for a contract held to expiry
and pictures on a trade, new kinds of market alert, new screener conditions and times, the 2027
holidays, and a login by hand that stays. OpenAlgo's own pages come redrawn, inside SUDARSHAN's
frame and light look. **On the way to an order: no new order path is on. Automation still sends to
the Sandbox only, and now sends nothing while its exchange is closed; the risk guard still checks
Analyze-mode orders only; Cancel all's switch stays off; market alerts and the screener stay
switched off. One thing is new on every order: when OpenAlgo cannot read whether your account
needs an approval for orders, the order is refused and nothing is sent. Nothing is sent until you
press Place, Modify order or confirm.**

### What changes for you from the day you install it
- **A position's row on the dashboard opens its own sheet:** Stop, Target, Exit, Exit part, Add,
  its working orders and its chart. It is the Positions page's sheet, with the same question
  before an exit and the same "Exit sent" until the position shows closed.
- **A cancel or a change that is refused says why:** Upstox's own reason without its code, then
  what to do ("Not cancelled: ..." with "It may have filled or ended already. Your orders are
  being read again: if this one still works, cancel it again."). In Live, an order's page and the
  server's notice are one toast where they were two, and the scalping terminal's F7 says what it
  cancelled.
- **A Modify form follows its order.** When the order changes while the form is open, on this
  screen, in another tab or on another device, the boxes you did not type in take the new figures
  and the form says "This order changed while this was open. It is now ... Check the boxes before
  you send." A change sent from another device holds the order here too until the book shows it.
- **The phone's Exit all reads your orders as its question opens** (Live), as the laptop's Close
  All did, and says it is reading; "This closes nothing" is said only from that read.
- **A ticket opens only from a tap.** The browser's Forward or Back no longer brings back a
  ticket with the product and words of an earlier tap (the phone chart, the option pages, the
  Watchlist, the Screener's rows).
- **Words:** the line beside Place names a contract in words; the cards and sheets group the
  strike ("NIFTY 25,900 CE"); an empty Order Book or Trade Book says so whatever filter is set;
  the Order Book sorts and exports a market order by its average price; /analyzer names the order
  a cancel was for in words; the /trading dock writes a refusal's reason whole.
- **The last session's close on every chart:** a chart of an index opened in the pre-open or
  during the next day closes yesterday's last candle at the closing value, and the marker names
  that value with its day and time. /trading and its computed charts now do the same.
- **The dashboard's index tiles keep the last session's change** after the close and before the
  open, INDIA VIX included, and the line under them names the day. A watchlist row's change is
  measured from the close before the session of its price, so it no longer reads 0.00% in the
  evening.
- **Small things on the phone:** the chart's timeframe row fits a 320 px phone; the build-up
  board's rows keep still near a finger; the wide option chain draws once a frame and only the
  strikes that moved.
- **Settings > Risk shows two sets of limits:** the daily loss limit, the price band and the
  order size each show the Sandbox's numbers and, under them, "Live: not set yet". Live's are
  empty until you fill them in; an empty one holds no order and is never the Sandbox's number.
- **Automation, in the Sandbox as before:** an alert that arrives while its exchange is closed
  sends nothing; "Before Live" is a step you can read now; a strategy you no longer use can be
  deleted; a stock's future, a dated future and BSE's index futures can be traded by their chart's
  name.
- **Your own portfolio tabs take futures and options,** as a class of their own beside the
  shares; an import takes an Excel workbook, and the transactions TradingView and Trendlyne
  export; the Risk view opens on everything, the Upstox account included; an ETF's sale can be
  tagged "Equity ETF (taxed like shares)" and is then worked out in the tax paper; a share whose
  ISIN changed in a split can be joined to its old purchases from the Calendar.
- **The journal finishes a contract held to its expiry** with its settlement value, takes the
  opening price of a position from before the journal, keeps up to 4 pictures on a trade, and
  draws a strategy's name in Gujarati or Hindi in a report's PDF.
- **2027's trading holidays are in:** ten weekdays, from 26 January to 29 October.
- **A login by hand through Select Broker stays:** a phone or laptop left open could end the
  Upstox login just made. And when Upstox does not answer the login, the page says so after 15
  seconds, where it stayed blank for two minutes.
- **OpenAlgo's own pages look different** (the wide books, the tools, Profile, Select Broker):
  redrawn by OpenAlgo, shown in SUDARSHAN's light look under SUDARSHAN's app bar and bottom bar.
  The profile menu has two new entries, Agent and Connected devices. The phone's cards are as
  they were.

### On by itself, and what stays behind a switch
- **On by itself after the install:** everything under "What changes for you" above (the
  portfolio, the tax paper, the Calendar and Risk, the journal and its reports ship switched on,
  and a switch you set to off stays off); the 2027 holidays; the order-mode refusal; OpenAlgo's
  redrawn pages.
- **Automation stays "Sandbox only".** Every strategy's orders go to the Sandbox whatever the
  app's mode, and Live cannot be chosen. What is new works there: the market hours, "Before Live"
  (to read), Delete, the new chart names.
- **The risk guard stays on Analyze-mode orders only.** Its new reading of an exit under the kill
  switch or on a locked day, and Live's own limits, hold a Live order only once a later release
  moves the guard to Live. Before that release, fill in Live's three limits on Settings > Risk.
- **Cancel all, one cancel for each working order, stays off** (the switch of v0.25.0). With it
  off, Live Cancel all sends what it sent before.
- **Market alerts stay switched off,** and so do their new kinds: EMA and RSI, the previous day's
  high, low and close, list alerts on volume, open interest and the previous day.
- **The screener stays switched off,** and so do its new conditions, its new times and the F&O
  breadth line.
- **Watchlists v2, charts across devices and the TRINETRA view stay off.** The regime a trade was
  opened in is kept and shown only while the TRINETRA view is on.
- **From OpenAlgo, off until you choose:** device sign-in, "Allow devices to trade", the copy of
  the laptop chart kept for devices, the check for a newer OpenAlgo, and the Agent's clock while
  no agent is set up. The assistant can still never be given an order tool.

### Orders, exits and changes
- **One toast for one thing in Live.** A sell from Holdings showed the server's notice in a
  refusal's style beside the page's own "Order placed: sell 10 SBIN at market"; an exit showed
  two. Each is one toast now, in the page's words.
- **A refusal with no reason blames nobody:** "Not cancelled: it was refused and no reason was
  given." A request that could not be sent says to check your connection, and that the order
  still stands.
- **Modify forms** (the wide Orders dialog, the /trading dock and the phone's sheet): a form
  opened before a change kept the old figures, and sending an edit of one box put the others
  back. They now follow the book; a first change's late answer closes only the form it came from.
- **The held marks** of the Watchlist and the chains read your positions again every 45 seconds
  while the market is open, so a contract bought outside SUDARSHAN with the order stream down
  gets its line and its product without a reconnect.
- **In Analyze mode:** the basket row asks for a limit price only when one is needed; a Delivery
  sale refused for want of shares says how many are left and what to do.
- **A holding with no buying price** (an IPO allotment, a bonus, a transfer) is shown with "no
  buying price" and left out of the P&L, where one such row emptied the whole Upstox tab.

### The risk guard (it checks Analyze-mode orders only on your server)
- **Is it an exit?** Under the kill switch or on a locked day an order goes only when it closes
  a position. The guard now reads that from Upstox's positions, order and trade lists together:
  a position the positions list does not show yet can still be closed, one already sold is not
  sold again, and buying back shares sold from holdings is not taken for a short's cover. What
  stays in doubt is refused with a sentence that says what Upstox did not show, what can be done
  now, and to use the Upstox app for an urgent exit.
- **Live's own limits:** filling one in the first time needs no phrase; loosening it does, as
  before. A Live switch is not saved as on while one of its numbers is missing, and the page says
  which. The burst brake, the confirm phrase and AI access stay one setting for both.
- **The kill switch reaches its Exit all sooner when Upstox is slow:** its cancels share a time
  where each could wait two minutes. With Upstox answering it takes a few seconds; with Upstox
  silent, a little over a minute. For an urgent exit while Upstox is slow, use the Upstox app.
- **Cancel all with its switch on** (it ships off) sends one cancel for each order, all within
  about half a minute, and names the orders it had no time for as still open.
- **A program that keeps sending refused orders** can no longer use up the reads an exit needs,
  and an exit that cannot be read in time is told at once where it waited.
- **The risk history is kept through its financial year and the whole year after it** (it was 90
  days), so the year's records pack holds the whole year. Of refused orders it keeps the newest
  50,000 lines; the kill switch's and the settings' lines are never dropped.
- `sudarshan/guard/README.md` lists every case, and what can still go wrong.

### TradingView automation (Sandbox only)
- **Nothing is sent while the exchange is closed:** a holiday, a weekend, or outside its hours
  (NSE and BSE shares to 15:30, their futures and options to 15:45, a special session in its own
  window). The hours are OpenAlgo's market calendar. An alert that would open, add or turn is
  refused; the first of each closed time is told on Telegram and none counts towards the day's
  most alerts.
- **An exit alert in a closed market is not sent either, and never sent later by itself.** It is
  told on Telegram each time, and the strategy's card says what is still held and that you have
  to close it, until an alert is applied or the position is gone.
- **"Before Live"** is the step in front of Set to Live (Stop or Start, Where its orders go). It
  shows how the strategy did in the Sandbox (orders, market days, exits, alerts that sent
  nothing, the journal's result under its name), what is still missing for a sound decision
  (fewer than 3 market days with an order, no exit alert seen, the risk guard's stage, whether
  the fence around the alert links is in place, an order mode that could not be read) and what
  its orders will be once Live. It informs and holds nothing back; Live itself stays closed on
  your server.
- **Delete:** Edit, then "Delete this strategy", and one question. Its link stops at once (remove
  its alert in TradingView too); its log stays under "Deleted strategies" and its trades stay in
  the journal. It is refused while a contract it traded today or came into the day with shows
  a position, while an entry or an exit of today could still fill, or while that cannot be read.
  Delivery shares it bought earlier are holdings, which no alert sells: they do not hold the
  delete back, and the answer and Telegram name them and say that they stay. A name deleted
  today can be used again from tomorrow.
- **A Delivery exit alert after the day of the purchase** found no open position and was lost
  with nothing said. Its line and Telegram now say how many shares are in Holdings and that
  nothing was sold: sell them yourself from Holdings.
- **Chart names:** a stock's future (`NSE:RELIANCE1!`), any NSE index's future, one month's
  future (`NSE:NIFTYZ2026`) and BSE's index futures (`BSE:BSX1!` is SENSEX). A dated chart never
  moves on to another month. A BSE stock's future and a BSE option's chart are refused when you
  save, with what to choose instead. A stock's future on NSE is no longer refused as "not in
  today's contract list" on the days BSE's expiry was the month's last. A name such as
  `NSE:RELIANCE12!` is refused, with the two endings that are futures.

### Your own portfolio tabs and the tax paper
- **Futures and options:** the "Futures and options" card of a tab, "Add an F&O trade". A record
  only: it sends no order. Whole lots of an NSE or BSE contract, bought or sold; what an entry
  opens or closes is paired first in, first out, as the tax paper pairs it. After the expiry what
  is still open waits for the settlement price you confirm (0 for an option that expired
  worthless, never assumed; an option's price above half its strike is refused as a slip). F&O
  is not in the tab's value, return, export or Risk view; in the
  tax paper it is non-speculative business income. Commodity and currency contracts are refused.
- **Excel import:** an `.xlsx` workbook goes through the same preview as a CSV; its first sheet
  with something in it is read, and the answer names the sheet. An `.xls`, a workbook with a
  password, a damaged one and one that unfolds past the size a CSV may have are refused in
  words. A file with no day or no price is a list of holdings and is refused: a purchase is
  never dated or priced for you. Where no date of a file tells which number is the day
  (03/04/2026), the import sheet asks ("Dates in the file") and nothing is guessed.
- **Risk with the Upstox account:** the view answers one tab, the Upstox tab, or everything
  together. An own tab is taken for another account, so its shares are added to those at Upstox;
  where a tab only lists your Upstox shares again, turn on "This tab lists my Upstox shares too:
  count them once" for that tab. The report names the shares both hold and how they are
  counted. It reads nothing new from Upstox, and says since when it counts and what is left out.
- **Equity ETFs:** an ETF's sale stays listed and not computed until you tag it. Tagged, it is
  worked out like a share (12 months, the share rates, the one yearly exemption), marked in the
  paper for your CA to confirm. A gold, silver, liquid, bond or overseas ETF is never offered the
  tag.
- **A share whose ISIN changed in a split:** the Calendar offers to join the new share to its old
  purchases where a split Upstox lists explains it and the units agree. Your answer can be
  changed or taken back.

### The journal and its reports
- **A contract held to its expiry gets its result.** From 7 December an index contract settles
  on the last half hour's prices (15:00 to 15:30), so the journal's value is an average of what
  the price feed recorded then and is marked "estimated" on the trade, the Day report, the
  statement and the CSV. A value you type in the trade's "Settlement" box comes first and is
  never replaced; one more than three times off the contract's level is refused as a slip. The
  Day report of an expiry day has a line "Held to expiry: ...". An option that is worth
  something at its expiry carries the holder's securities transaction tax, as an estimate of the
  tax alone; Upstox's own charges for it show once they are read. A contract that expired before
  this install gets its result too.
- **A position from before the journal:** type what a unit was opened at and the day, once, and
  its result counts (without that opening's charges, and the sheet says so).
- **Pictures:** "Add a picture" on a trade's sheet, up to 4, a photo or a screenshot from the
  phone; SUDARSHAN's own chart opened from the trade has "Save to this trade". Each is made
  smaller and drawn again as a plain picture, so nothing else the file carried (where it was
  taken, which phone) is kept. 100 MB in all; they are in the journal's file, so every backup
  holds them. A picture you remove is written over in the file, not only unlisted.
- **Names in Gujarati and Hindi** are drawn in their own letters in the monthly statement and
  the Tax pack, where they were "?????". Where the server cannot join the letters, the name is
  spelled in Latin letters and the report says why at its end.
- **With the TRINETRA view on** (it is off): each trade keeps TRINETRA's regime at its entry, the
  sheet says it, and the analytics split the results by it.

### Market alerts (switched off): what the switch now brings
- **EMA and RSI:** the price crossing an EMA, an EMA crossing a longer one, or the RSI crossing a
  level, on 5, 15 or 60-minute candles or the day's, judged only when the candle closes. Until
  enough candles are there the card says "Waiting for enough candles" and nothing fires.
- **The previous day's high, low and close:** a break of the high or the low, or a crossing of
  the close, once a day unless you pick another frequency. An open beyond the level is told; one
  broken before the alert was set is not told until the price has been back inside.
- **List alerts of six kinds:** a % move, a day high or low break, a VWAP cross, a volume spike,
  open interest and the previous day. Rows a kind has no figure for are left out and counted
  ("Indices have no traded volume and are left out: 2."). On Telegram the first symbol comes at
  once and those that follow within 5 minutes as one message, or each as it fires.
- **After a split or a bonus** a price alert on a share set before it stops itself and its card
  says why, with one line on Telegram a share.
- **MCX and currency** are refused when the alert is set, with the reason: the price feed closes
  at 15:55 while those markets still trade.

### The screener (switched off): what the switch now brings
- **Greeks:** conditions on an option's delta, gamma, theta and vega, as Upstox sends them, on a
  strike or on the at-the-money call or put of NIFTY, BANKNIFTY or the row's own underlying.
- **Open interest** since yesterday's close, since the open, or over the last 15, 30 or 60
  minutes; summed over the calls or puts around the at-the-money strike; rollover to next month
  in the last 5 sessions before the monthly expiry; today's open interest ranked among the stored
  days (it needs 20).
- **Unusual option activity** on a strike, with a ready-made screen for NIFTY, and **F&O
  breadth** (the share of F&O stocks above VWAP, above yesterday's close, or in long or short
  build-up) as a condition and as one line on the Screener page.
- **When a screen checks:** candles of 1, 2, 3, 5, 10, 15, 20, 30, 60, 120 or 240 minutes, or
  once a day at market open (09:16), at market close, or after the close. A short last candle is
  judged as it is and marked.
- What cannot be judged says "Not checked" with the reason, never a figure from another moment.

### The server's own jobs
- **Holidays:** the ten days are in the server's day file (the deploy's gate, auto-login, the
  feed, the alerts, the backups) and in OpenAlgo's market calendar (the sandbox's sessions, the
  chart's hours, automation). A day you typed on the Holidays page is left as you wrote it, and
  the other days still arrive; a day you take out afterwards stays out.
  January's monthly contracts expire on Monday 25 January, since Tuesday is Republic Day.
- **A notice that was written stays written:** each line is put on the disk before the writer
  goes on, and two jobs that share a notice file take turns, so an install's or a rollback's
  notice survives a power cut.
- **The price feed's reads** now carry each service's own key, as its writes did. The deploy
  makes the two new keys by itself.
- **One record of a logout of every device** where SUDARSHAN and OpenAlgo each kept one; no
  ended session is let back in.

### OpenAlgo 2.0.4.4: what you may notice
- **An order mode that cannot be read refuses the order.** OpenAlgo used to take the account for
  Auto and send. Now: "OpenAlgo could not read whether this account needs your approval for
  orders, so nothing was sent. Try again in a moment." Nothing reached Upstox, so sending again
  is safe. On SUDARSHAN's screens it reads as a refusal, never as "not confirmed", so an exit is
  not held after it and a scalping stop tries again on its next price.
- **MCX and currency options take their at-the-money strike from the future of their own
  month,** where the soonest future was used: the option chain's spot and ATM, the Scalping
  ladder, the straddle and volatility tools. NIFTY, BANKNIFTY and stock options are as before.
- **Options figures:** one stale price at the money no longer sets every IV and Greek, on the
  phone's chain too; on a stock contract's expiry day time value ends at 15:30; a put-call ratio
  with no call open interest reads as a dash; a depth ladder no longer blinks empty between
  frames.
- **Telegram's bot knows /pair, /unpair, /new, /stop and /bots.** They belong to the Agent's
  bots; your own commands are as they were, and you need none of the new ones.
- **The Agent page** (profile menu) is OpenAlgo's chat with AI models and bots. SUDARSHAN does
  not use it: nothing runs until you set an agent up, and its screens say Sandbox.
- **Connected devices** (profile menu) is OpenAlgo's sign-in for its phone and TV apps: off.
- **What SUDARSHAN keeps of its own:** the light look only (no dark look, no accent picker), its
  app bar, bottom bar and phone cards, Upstox as the one broker, and its own installer (OpenAlgo's
  "newer release" badge and message are off).
- OpenAlgo's own notes: `docs/CHANGELOG.md`, 2.0.3.7 to 2.0.4.4.

### What the install does this time
- **A backup first,** as on every install: the databases, the settings file and the screens'
  build. If the app does not come up healthy, the deploy rolls back to v0.25.1.
- **13 new steps in OpenAlgo's upgrade list** (58 in all): 12 of OpenAlgo's own (the Agent's
  tables, device sign-in, chart sync, the F&O close, the "OpenAlgo updates" alert group) and
  SUDARSHAN's 2027 holidays. Three earlier steps do more: the two logout records become one, the
  automation's file gains columns for the closed market and for a deleted strategy, and the risk
  file gains Live's empty limits. OpenAlgo's were run twice on a filled copy by the merge's
  review; the others were each tried on a file as v0.25.1 leaves it.
- **Each service adds to its own file at its first start:** the journal four steps (9 to 12:
  settlement values, pictures, the regime at entry, and a list of positions to pair once more)
  and the portfolio three (6 to 8: the ETF tags, F&O, the joined ISINs). The journal then pairs
  again, once, the positions opened before it, so each holds what its fills say.
- **Settings:** nothing new is written to `.env`. Every switch stays as it is.
- **Packages:** OpenAlgo's updated ones come with the install. No new service and no new timer.
- **Upstox:** no new connection. On an expiry day the journal asks the price feed to follow the
  underlying of each contract it holds.
- **The price feed's keys:** the reads go on working during the install, and take the keys
  within ten minutes of it by themselves.

### Order paths
- **Nothing new can send an order in Live.** Automation is Sandbox only, the risk guard checks
  Analyze-mode orders only, and Cancel all's switch is off: with it off, Live Cancel all sends
  what v0.25.1 sent.
- **The order-mode refusal** (above) stands in front of every order, change and cancel. It can
  only refuse, and SUDARSHAN reads it as a refusal: an exit is not held after it as one that
  "may have gone".
- **Automation sends less, never more:** nothing while the exchange is closed, entry or exit.
  An evening alert that used to reach the Sandbox now sends nothing; Check says what it would do
  in market hours.
- **New ways in to what you already use, and no other:** the dashboard row's sheet (the Positions
  page's own Stop, Target, Exit, Exit part and Add). Each has an Analyze-mode check below.
- **Reads, not sends:** the phone's Exit all question reads the order book as it opens; what
  Exit all sends is unchanged. A Modify form follows the book; what Modify sends is the boxes as
  you see them.
- **In Analyze mode** the guard reads a net Delivery sale of shares as a sale from holdings, not
  as a short, so buying them back under the kill switch is refused as a new position.

### What you must do
- **Publish when the link comes.** The deploy tool installs it outside 08:30 to 16:00 on a
  trading day, once its build is done (about an hour). Published this weekend, Mon 28
  Dec is its first trading day.
- **Nothing on the server.** No switch to turn on.
- **When you have a quiet moment: Settings > Risk, Live's three limits.** They hold nothing yet;
  they must be filled in before a later release lets the guard check Live.
- **In TradingView:** when you delete a strategy, remove its alert there too.

### Checks after the install
Orders in Analyze mode only, each once, by your own hand.
1. **The install:** About shows v0.26.0; Telegram said "v0.26.0 installed at ... A backup was
   taken."; order alerts work as before. Ten minutes later, in market hours, the Watchlist and
   your own portfolio tabs still show prices moving.
2. **Holidays:** Admin > Holidays, year 2027, shows ten days, 26 January first and 29 October
   last.
3. **OpenAlgo's pages:** the laptop's Order Book, Positions, Holdings and Tools open in the
   light look under SUDARSHAN's bar, with no dark page and no theme switch. The profile menu
   shows Agent and Connected devices; under Admin > Device sign-in, both switches ("Device
   sign-in" and "Allow devices to trade") are off.
4. **Analyze mode, the dashboard:** buy one lot; tap its row on the dashboard: the sheet opens
   with Stop, Target, Exit, Exit part and Add. Exit: one question, then "Exit sent" on the row
   until it shows closed. Back closes the sheet before it leaves the dashboard.
5. **Analyze mode, a Modify form that follows:** a resting limit order; open Modify on the
   laptop; change its price from the phone. The laptop's form says "This order changed while
   this was open. It is now ..." and shows the new price. Send one change of quantity: the price
   stays the new one.
6. **Analyze mode, words:** the ticket's last line beside Place names an option in words with
   its date ("NIFTY 25,900 CE"), and so do the Journal's list and a trade's sheet; /analyzer
   names the order a cancel was for; an empty Order Book with a filter set says it is empty.
7. **Live, a look only, with a position open:** Positions > Exit all: the question says it is
   reading your orders, then what it would close. Close the question; send nothing.
8. **Settings > Risk:** the daily loss limit, the price band and the order size each show the
   Sandbox's numbers and "Live: not set yet". Fill Live's in if you are ready: the first time
   asks for no phrase.
9. **Automation, in the evening or on a holiday:** send one alert of a Sandbox strategy from
   TradingView (or paste it into Check): nothing is sent, Telegram says the market is closed,
   and the day's count of alerts does not move. In market hours the same alert goes to the
   Sandbox as before. Open "Before Live" on a strategy: its Sandbox record and what is missing;
   the button for Live stays shut with the server's reason.
10. **Automation, Delete (a Sandbox strategy you no longer use):** with a position open it is
    refused and names the position. With nothing open: Edit > Delete this strategy > confirm: it
    is under "Deleted strategies" with its log, its link no longer answers, and its name is
    refused for a new strategy until tomorrow. If it bought Delivery shares earlier, the answer
    names them and says they stay in Holdings.
11. **The chart next morning, 09:00 to 09:15:** NIFTY 50 on 5 minutes, on the phone and on
    /trading: yesterday's last candle closes at the close the dashboard's tile shows, and the
    marker names the closing value with its day. The index tiles show yesterday's change and
    name the day; no watchlist row reads 0.00% for a share that moved.
12. **An own portfolio tab:** "Futures and options" > "Add an F&O trade": pick a NIFTY option,
    one lot bought: the card shows it open with a price in market hours, and the tab's value does
    not change. Delete the entry if it was only a try.
13. **Import:** an Excel file of your trades: the preview shows the rows and names the sheet;
    confirm only if they are right. A real TradingView or Trendlyne export, if you have one: say
    what the preview shows, and whether it asked which number is the day.
14. **The tax view:** an ETF you sold offers "Equity ETF (taxed like shares)"; tagged, its sale
    shows "Equity ETF, by your tag"; a gold ETF is not offered the tag. Risk opens on everything,
    says since when the Upstox account counts, and for a tab that holds a share Upstox holds too
    offers "This tab lists my Upstox shares too: count them once", off.
15. **The journal:** a trade's sheet > "Add a picture": it shows in place; a fifth is refused
    with "This trade has its 4 pictures. Remove one to add another." A contract you held to
    expiry shows its "Settlement" part; after the next expiry day you carry a contract through,
    the Day report has its "Held to expiry" line.
16. **A report's PDF** with a strategy named in Gujarati: the name is in Gujarati letters, or in
    Latin letters with the reason at the report's end.
17. **A login by hand,** the next time you make one with another device left open: you stay
    logged in to Upstox.

### What is refused now that used to be accepted
- **Any order, change or cancel while OpenAlgo cannot read the order mode:** refused with its
  sentence; send it again.
- **An automation alert while its exchange is closed,** an exit too: it went to the Sandbox
  before.
- **A BSE stock's future and a BSE option by their chart's name,** and a name such as
  `NSE:RELIANCE12!`, when the strategy is saved; a new strategy under a name deleted today.
- **A Live limit switched on with one of its numbers missing** (Settings > Risk).
- **Under the kill switch or on a locked day, in Analyze mode:** buying back shares sold from
  holdings; an exit of a position that may have been converted between Intraday and Delivery
  until Upstox lists it (the refusal names what can be closed now).
- **In your own tabs:** an F&O entry on MCX or currency; an option's settlement above half its
  strike; an `.xls` file, a workbook with a password, a file of holdings with no day or price,
  and a file whose dates cannot be told apart until you say which number is the day.
- **A fifth picture on a trade,** and a typed settlement value more than three times off the
  contract's level.
- **A ticket brought back by the browser's Forward or Back:** it is closed, never drawn.

### Still to check, or not covered
- **Nothing in this release has run on your server,** and OpenAlgo 2.0.4.4 has not run there
  either. Every send in its tests is a stand-in, and prices and order books were simulated.
- **Only a live session can show:** Upstox's real refusal words in the new toasts; one toast
  for a Live sell and a Live exit; F7's words in Live; the closing value on /trading against the
  Upstox app; the guard's reading of Upstox's three lists (what Upstox shows after a conversion,
  and whether its trade list is ever behind its order list), which is why the guard stays on
  Analyze-mode orders.
- **Only a real phone can show:** OpenAlgo's redrawn pages at 360 px in sunlight; the dashboard
  row's sheet under a thumb; the Risk page's two sets of limits with Larger text.
- **Automation's chart names:** no real TradingView alert has confirmed any of them yet, BSE's
  codes least of all; send one from each new chart in the Sandbox first. An alert stamped up to 5
  seconds ahead of the open is taken as inside it, and in the Sandbox it can fill at the last
  session's price.
- **The settlement value from 7 December is an estimate** from the price feed's half hour, and
  the rule itself was read from reports of SEBI's circular, not from every word of it: check one
  expiry against Upstox's contract note, the exercise charge too.
- **Exit all and a contract Upstox leaves out** (older than this release): if Upstox's
  positions list leaves out a contract that was carried from an earlier day and sold today, Exit
  all could read today's sale as a short. v0.27.0 brings the cure. Until then, after an Exit all
  in Live, look at your positions in the Upstox app.
- **With Semi-Auto on** (older than this release), an Exit in Analyze mode waits for your
  approval like any other order.
- **Risk across accounts:** the report cannot know by itself whether an own tab is a second
  account or your Upstox shares listed again; it adds them until you say so for that tab.
- **TradingView's and Trendlyne's files** were matched from their documented columns; no real
  download was at hand.
- **Names in a PDF:** whether your server draws Gujarati letters or spells the name in Latin
  letters is seen in the first report. A drawn name cannot be searched for in the PDF.
- **Market alerts and the screener:** everything new there is off and has run only in tests. An
  EMA can differ from a TradingView chart by a few hundredths of a percent; a future's or an
  option's own alert is not stopped after a split.
- **Holidays:** the Muhurat session of 29 October has no hours yet, so that day is closed all
  day until a later release brings them; MCX has published no 2027 list, so MCX keeps its usual
  hours on every day.
- **The risk guard's known limits** are in `sudarshan/guard/README.md`, "What can still go
  wrong": two exits that rest together (a stop and a target) can both fill; an exit from the
  Upstox app and one from SUDARSHAN in the same second; a position in a product the app cannot
  name closes only from the Upstox app.
- **OpenAlgo's own new pages** (Agent, Connected devices, its strategy and tools pages) are
  OpenAlgo's work, shown in SUDARSHAN's look. The phone review found them speaking to a
  developer in places ("Check the backend logs"), a button under 48 dp on the Agent page, and
  no "Try again" on Connected devices: for v0.27.0.
- **Small things on the phone, for v0.27.0:** a failed read drops the page's title on
  Automation, Risk and System; the menu says "Tradebook" where the page says "Trades", and
  "Order Book" where the tab says "Orders"; an index tile's name is cut at 320 px.
- **Not in this release:** Live automation; the guard on Live orders; bracket and trailing
  orders, converting a position, phone scalping, push to the phone, the family's new screens
  (they are for v0.27.0).

### Decisions taken by default (say the word and they change)
- **An exit alert in a closed market is told, never kept for the open.** Sent at the open it
  would close a position hours after its alert with nobody asked.
- **An empty Live limit holds nothing** and is never the Sandbox's number: the page says "Live:
  not set yet" until you fill it in.
- **"Before Live" informs and holds nothing back:** only what the server refuses is refused.
- **F&O in your own tabs stays out of the tab's value, return and Risk,** as a class of its own.
- **A share in an own tab is added to those at Upstox** in Risk; counting a tab's shares once is
  your choice, tab by tab, off until you turn it on.
- **Delivery shares do not hold a strategy's delete back:** they are named and stay.
- **An ETF is never tagged for you:** nothing in its ISIN tells an equity ETF from a gold one.
- **An unknown settlement value is asked for, never guessed** from a last price.
- **Pictures:** 4 a trade, 100 MB in all.
- **29 October 2027 is closed all day** until NSE announces the Muhurat hours.
- **From OpenAlgo, off:** device sign-in and "Allow devices to trade" (two switches, two
  decisions), the chart copy for devices, the update check, the Agent's clock.
- **Standing:** Cancel all's switch stays off until your own Live check and your word.

### Reviews
- **The review of the OpenAlgo merge said: land.** It had found two faults first, both fixed
  before: the morning auto-login's Upstox session would have been ended by your first sign-in of
  the day, and automation called a function OpenAlgo had removed. Its small points are fixed too:
  the auto-login writes its login record with its token, and the choices OpenAlgo had made for
  you (the Agent's clock, the chart copy, "Allow devices to trade") are off. It checked the 189
  files both sides changed, the order path, the migrations twice on a filled copy and that an old
  settings file still starts.
- **The review of the risk guard said: fix first,** for one thing on the way to an order: with
  Upstox's order list unread, an order filled in several trades was read by its largest trade
  alone, so a position sold as 60 and 40 read as 40 still held and a second sale of 40 could go
  under the kill switch. Fixed, with both cases added to the guard's table, as are its small
  points (the kill switch's time said honestly, a carried short named among what can go wrong,
  the history's limit).
- **The review of automation said: fix first,** for two gaps in Delete: an exit accepted but not
  filled let a strategy go while its position was open, and Delivery shares that had become
  holdings were left without a word. Both are fixed as written above, with its small points
  (`NSE:RELIANCE12!`, "Before Live" and an unread order mode, a year the calendar has no hours
  for, a name reused on the day of its delete).
- **The review of the portfolio and the journal said: fix first,** for three things: a contract
  that expired before the upgrade never got a result; a small Excel file could unfold to
  hundreds of megabytes and stop the portfolio's service; and Risk counted a share once where a
  tab is a second account. All are fixed, as are its small points (an option's settlement at
  the index's level, a position from before the journal paired short, a guessed brokerage for an
  exercise, a date read day first with no question, a removed picture left readable in the
  file).
- **The review of the server, alerts and the screener said: fix first,** for two: one holiday
  typed by hand under the list's own name kept the other nine days of 2027 out, and the open
  interest rank's first days could take a far month's figure for the nearest future's. Both are
  fixed, with the previous day's name after a session the calendar does not list.
- **The phone review of the whole release said: land.** It had the Portfolio page sliding
  sideways on a small phone with Larger text fixed on the line, and two wordings since ("Once
  Live" in front of what goes to Upstox, the strike grouped in the Journal); its other small
  points are under Still to check, for v0.27.0.
- **The upgrade from v0.25.1 was rehearsed offline,** on a copy, before the link went out.

## v0.25.1 (21 Dec 2026)

v0.25.0 with one test changed, and nothing else: no screen, order path, switch or service works
differently from v0.25.0. **v0.25.0 itself was never installed.** Its release build ran every test,
and one failed: the check that the screener's loop stays free while the After entry tab works out
a busy screen saw the loop stand still once for 156 ms, against its limit of 50 ms. The build
turned the release into a pre-release without its files, as it is made to, so the deploy tool,
which installs only the latest release, kept v0.24.0.

The stall did not come back. Twenty windows measured afterwards on the same kind of build machine,
ten of them inside the build's own run of every test, stood still 22 ms at most, and its disk
synced in under a millisecond. What caused the one stall is not known, and that stays open. The
check now measures three windows and judges the middle one. A hold of the screener's own that
comes back in most windows still fails it: the code before the v0.18.0 fix fails it in every
window (the loop stood still about 1.5 s), and so does a read held 80 ms on every slice. What
this gives up: a stall in only one window of three passes, whether the machine or the screener
caused it, so the test then leaves a warning with each window's figures in the build's log. Two
new tests show both sides.

**It includes everything in v0.25.0: read its notes below. Its checks apply as written, except
that About shows v0.25.1 (check 1). It installs itself tonight once its build is done (about 30
to 40 minutes); published before about 07:30, it still installs before 08:30, and Tue 22 Dec
stays its first trading day.** The v0.25.0 pre-release stays on GitHub without its files; the
deploy tool installs only the latest release, so it never installs it.

## v0.25.0 (21 Dec 2026)

The phone's own option chain by itself, a held contract's product on every ticket, the close and
the next morning on the chart, an honest Cancel all and the sandbox's day orders, on top of
v0.24.0; OpenAlgo stays at 2.0.3.6. On a phone, Tools > Option Chain opens the phone's chain, and
the wide table is one tap away and scrolls sideways. A contract you hold opens its ticket in the
product that holds it from every sheet, the wide option chain and /trading, and /trading reads your
positions again on every visit before it says so. An index chart closes its last candle at NSE's
closing value, also when it is opened that evening or the next morning, and a contract that stopped
on its expiry day has its Buy and Sell off. The Day report is corrected at 22:00 when a later fill
changes its figures. Cancel all says which orders it left working, and in Analyze mode it takes a
stop waiting for its trigger, while the sandbox now ends a day order at its market's close as
Upstox does. Many messages and toasts are in a trader's words, once each. Also in it: the server's
jobs made safe at a stop, a restart and a power cut, and the fixes from two reviews in two parts,
a review of the held-product lane and a resource audit. **On the way to an order: a ticket from
the wide option chain or the chain beside the /trading charts opens in the one ticket rule's
product (the product that holds the contract, else the one you last picked for its segment, else
Intraday), where it opened NRML, and a share's ticket on an untouched /trading chart opens in
Delivery; Live Cancel all sends exactly what v0.24.0 sent unless you turn on its new switch, which
is off; and in Analyze mode the sandbox ends day orders at the close. Nothing is sent until you
press Place, Modify order or confirm.**

### What changes for you from the day you install it
- **On the phone, Tools > Option Chain opens the phone's chain,** as does any link to the option
  chain, the phone upright or on its side. "Open the wide option chain" at its foot opens the wide
  table, which now scrolls sideways with every column readable; there a row's tap opens a sheet
  with the strike's call and put, each with Buy and Sell. The laptop keeps the wide table.
- **A contract you hold opens its ticket in the product that holds it** from every sheet: a
  watchlist row, a strike row, the chain's leg sheet, the options under an index chart, the chart's
  own Buy and Sell, a screener row, the build-up board, Trade the legs, the wide option chain, the
  option chain beside the /trading charts and a /trading chart. The sheet or the ticket says so:
  "You hold CE +65 (NRML): its ticket opens in NRML." Each time a sheet opens it reads your
  positions again, and until it has it says "Your positions are still being read, so check the
  product in the ticket."
- **A fresh order from the wide option chain or the chain beside the /trading charts opens in
  Intraday (MIS),** or in the product you last picked for its segment on this device, where it
  opened NRML. On a /trading chart whose product switch you never touched, a share's ticket opens
  in Delivery (CNC) and says "The toolbar's MIS is what One-Click sends." One-Click is unchanged.
- **One change of a working order at a time, on every screen:** the chart line sheet's Modify, a
  slid order line, the wide Modify Order dialog and the /trading Orders tab now wait while a change
  is on its way, as the phone's Modify sheet did. A change that gets no answer is given up after
  45 seconds, as a cancel is, and the order can be changed again 150 seconds after the tap, or
  once it shows the change (it waited as long as the request lasted, five minutes or more). The
  wait holds on this phone or laptop and in this tab only. On the phone, Enter or Go on the keypad
  only puts the keypad away; Modify order sends.
- **The close on the chart:** after 15:30 an index chart says "Market closed", then "Closing value
  · 15:44"; the day's last candle closes at NSE's closing value on every timeframe, also on a chart
  opened that evening or the next morning; an index's change is in points ("+88.00"). On an expiry
  day a contract that stopped at 15:30 has its Buy and Sell off with a line saying so.
- **Before the open:** from 09:00 to 09:15 the dashboard and the chart of an NSE or BSE index or
  share say "Pre-open · opens 09:15" (F&O has no pre-open, so a P&L card of options says "Market
  closed"); the options under an index chart say "Last session's prices · opens 09:15" until
  today's trades come; after the close the index tiles keep the day's change, INDIA VIX included.
- **Cancel all says what it left working:** only the orders a cancel was sent for show "Cancel
  sent"; an order Upstox's own Cancel all leaves working keeps its own Cancel, and the message,
  which now stays 12 seconds (on a phone at the foot of the screen), says how many were left.
  Telegram says the same.
- **Analyze mode:** Cancel all also cancels a stop waiting for its trigger; an order still working
  at its market's close ends there with its margin back; the margin a working order holds stays
  held until it fills or ends.
- **The wide Order Book** (laptop): a stop waiting for its trigger reads "waiting for trigger" with
  its own Cancel and Modify; a cancelled or rejected order says why under its status; a market
  order's price reads "Market", with "Avg ₹103.15" under it once it filled.
- **Words:** Analyze-mode toasts say what happened ("Sandbox: stop placed, sell 130 NIFTY 25,900
  CE · 15 Dec if the price falls to 82.50, limit 81.65"); order alerts, Telegram's "Order Placed"
  and the sheets name a contract in words; a refusal shows once and never with an error code.
- **The Day report is corrected at 22:00** when a fill recorded after the 16:05 check changes its
  figures, and goes to Telegram once more, as a correction.
- **On a small phone with Larger text:** the chain's picked legs fold to one line, the Modify
  sheet's waiting line is on screen as it opens, an order's sheet shows its whole name, and the
  Positions total card stacks Kill switch and Exit all clear of its words.

### The phone opens the phone chain by itself
- **Tools > Option Chain,** a watchlist row's "Option chain" and any link to the option chain open
  the phone's chain on a phone-width screen, upright or on its side, on the underlying the link
  names; Back returns to where you were. It is decided once, as the page opens.
- **The wide table on purpose:** "Open the wide option chain" at the foot of the phone chain opens
  it, and it stays on a reload. Below 1280 px each column keeps its width and the table scrolls
  sideways in its own box, where it drew 17 columns over each other. In the underlying sheet, "MCX
  options: open the wide option chain" opens it on MCX.
- **A row's sheet on a touch screen:** the wide table's tiny hover-only B and S are gone on a phone
  or tablet. A row's tap (its strike is a 48 dp button) opens a sheet with the strike's call and
  put in words ("Strike 25,900", "NIFTY 25,900 CE · 17 Nov"), each with Buy and Sell, which open
  the page's own ticket by the rule below. With a mouse the table is as before.
- **The rest of the wide table on a phone is upstream's:** controls under 48 dp, headings that
  scroll away with the rows, and rows that can take seconds to draw while ticks come for every
  leg. The phone chain is the page for the phone.
- **An expiry that has passed** is never opened (an old link, the last one remembered): the
  options screen opens the first live expiry and the address says which.

### A held contract's product on every ticket, and /trading's read on every visit
- **One rule, everywhere:** an order on something already held uses its product, as the chain's
  strike sheet did in v0.24.0. A contract held in one product opens its ticket in it, and the sheet
  or the ticket says so. Held in two products (MIS and NRML), the ticket opens in the usual product
  and the line names both, "so check the product". Until your positions are first read: "Your
  positions are still being read, so check the product in the ticket." A product picked on a
  sheet's own picker stands, and the line says it would open a new position in that product.
- **Read without a timer:** when the screen opens, each time a sheet opens, after an order event,
  on a reconnect and on return; a Place that went, or may have gone, is read back 2.5 seconds
  later. A sheet opened a second time (a screener row, the build-up board, the options under an
  index chart, Trade the legs, the chain left and come back to) had kept what its first opening
  read and said nothing, so Sell could open Intraday on a contract bought in NRML since (the
  held-product review, below).
- **A contract you do not hold** opens and sends as before on SUDARSHAN's own sheets. On the wide
  option chain and /trading a fresh order now takes the ticket rule (Order paths, below).
- **/trading reads its books on every visit:** the dock reads positions, orders and trades again
  whenever /trading opens and on a switch between Live and Analyze; until it has, a ticket says to
  check the product, and its Orders tab keeps a change you sent elsewhere held. It had trusted an
  earlier visit's book within the minute: a contract bought in NRML on another page, then sold
  from /trading, opened an Intraday ticket (the phone review's H1, below).
- **The margin line above "Trade the legs"** prices a leg you hold in the product its ticket
  opens with.
- **Unchanged:** the wide Holdings page's tickets (Delivery by rule), and GTT, the scalping
  terminal and One-Click, which are not tickets.

### The close and the next morning on the chart
- **The closing value:** NSE sends an index's closing value after 15:30. It now closes the day's
  last candle on every timeframe (the 15:25 candle on 5 minutes), also on a chart opened later that
  evening, the next morning before 09:00, a weekend or a holiday, even when Upstox's history ends at
  the 15:29 value. Nothing changes a day's candles after 15:45, no candle opens after 15:30, and
  from the next pre-open nothing changes the earlier day. The marker says "Market closed", then
  "Closing value · 15:44", never "Real-time", and no longer flips between them.
- **Why the candle stayed at 15:29:** the price proxy hands an index's chart the frames of the
  index's quote, where an index's day count is 0, and the chart read that 0 as a closing auction
  that moves no candle. The tests reproduce your 14 Dec numbers (the close stayed 25,885.85).
- **Expiry day:** once a contract stops trading at 15:30, its chart's Buy and Sell are off with
  "Stopped trading at 15:30 (expiry). Pick a later expiry.", its price says "Last price before its
  stop" and its OI "not available".
- **An index moves in points:** "+88.00 (+0.34%)", no rupee sign; shares, futures and options keep
  rupees.

### The Day report's 22:00 correction
- **At 22:00 the day's figures are worked out again** from every fill the journal has recorded.
  When they differ from the 15:50 report, the Day report is corrected. That happens when a fill was
  recorded after the 16:05 close check: an evening MCX trade, a cash trade Upstox listed late, or
  one found by Check now or after a restart. Its title says "corrected at 22:04" and its last line
  says how many fills were recorded after the close check.
- **Telegram:** a Day report already sent goes once more, as the correction, never twice for the
  same one. If that cannot be handed over that night, the next night's 22:00 run sends it.
- **The 16:05 check** now counts in the report's trade line the trades it pairs (it kept the 15:45
  count, such as "No trades today" beside a closed trade). Its own corrections still send nothing.
- **A figure that moves without a fill** (an order's label settling after 16:05, the charges plan
  changed in the evening) also corrects and resends the report, saying "the figures above are
  worked out again from the fills the journal holds now".

### Cancel all, Live and sandbox
- **Live, as shipped (switch off): Cancel all sends Upstox exactly what v0.24.0 sent,** a cancel
  for each order Upstox shows as "open" or "trigger pending". What changes is what it says. An
  order the order book shows working that got no cancel (an after-market order, or one being placed
  or changed at that moment) keeps its own Cancel, and only the orders a cancel went for show
  "Cancel sent". The message: "1 working order was not included. Cancel it on its own in Orders, or
  wait a moment if it was placed, changed or cancelled just now."; with nothing cancelled, "No order
  was cancelled." and the same. Telegram: "Cancel all did not cancel every order", "Not included:
  1 working order". When some went and one was refused, the ones that went stay "Cancel sent" until
  Orders shows them cancelled (every row was let go before).
- **The new switch `SUDARSHAN_CANCEL_ALL_EVERY_OPEN`, off:** turned on, Live Cancel all sends one
  cancel for every order the order book shows working, through the same paced single cancel, and
  gives Upstox's reason for each it refuses ("Reason: ..."). Each cancel waits up to 120 seconds
  when Upstox does not answer, so a hung Upstox can hold one Cancel all that long for each order
  (13 orders: 26 minutes). Only "on" turns it on, it is read on every Cancel all, and no release
  writes it.
- **Every screen:** with nothing working, "No working orders to cancel." on every screen, on
  Telegram and in the kill switch's report. A warning or a refusal stays 12 seconds; on a phone it
  rises from the foot of the screen, so Cancel all stays in view, and covers the bottom bar until
  it goes (its X closes it). /trading's Cancel all now says what it left working, as Orders does.
  One message per Cancel all (Analyze mode showed two, in green even when nothing was cancelled).
- **Analyze mode:** Cancel all also cancels a stop waiting for its trigger, and its margin comes
  back (the sandbox's list asked for "trigger_pending", which no order carries). The kill switch's
  sandbox step now cancels the stops its preview counted; one it could not cancel marks the step
  "Needs a look": "2 sandbox orders cancelled; 1 could not be cancelled. Check the sandbox's orders
  for it."

### The sandbox ends day orders at the close
- **Analyze mode, as Upstox ends a day order:** an order still working (open, or a stop waiting for
  its trigger) ends at its market's close on the day it was placed: cash 15:30, F&O 15:45 (an index
  contract on its expiry day 15:30), currency 17:00 and MCX 23:55, with holidays and special
  sessions from the market calendar, within a minute (the sandbox's square-off sweep runs each
  minute in Analyze mode). Its margin comes back and nothing is charged. Its sheet and its alert,
  the laptop's Order Book and /trading (after a refresh) say "Ended at the close: a day order does
  not carry to the next session." Before, an NRML or delivery order kept working overnight and on
  later days, unseen in Orders and out of Cancel all's reach.
- **An order placed after its market has closed,** or on a weekend or holiday, ends at 03:00, when
  Orders stops showing it: the sandbox has no after-market orders, so place it again when the
  market opens. A screen open then says "Ended at 03:00: it was placed while the market was closed
  ..."; in the morning it is simply gone.
- **Orders left working from earlier sessions** end once: at the next login, when Analyze mode
  starts, or within a minute while Analyze mode is on.
- **A working order's margin stays held** until it fills or ends. Before, any fill freed what every
  other working order held, so available funds read too high, and cancelling such an order could
  then be refused and leave it working. An account's margin is set right once before its orders
  end.
- **Left as they are:** GTTs (not orders) and crypto orders. MIS orders are still cancelled by the
  sandbox's square-off at its own earlier time.

### Words and toasts
- **Analyze mode:** "Sandbox: order placed, buy 130 NIFTY 25,900 CE · 15 Dec at market", "Sandbox:
  stop placed, sell 130 ... if the price falls to 82.50, limit 81.65", "Sandbox: stop changed ...",
  "Sandbox: order cancelled", and an Exit "Sandbox: exit placed, sell 130 ..." (it read "BUY Order
  Placed ... Qty: 0"). A change, a cancel and an Exit show one toast, not two. A TradingView exit
  alert that finds no position says the sandbox's "No open position found. Not placing exit order."
  (it said an exit was placed), and a split order with no part placed shows in red with the reason.
  The sandbox's own refusals are sentences ("This order has already filled, so nothing was changed.
  The fill is in the Trade Book.").
- **Live:** a change reads "Change sent: sell 130 NIFTY 25,900 CE · 15 Dec, limit 102.00" (it read
  "Order modified: <order id>") and an Exit "Exit sent: sell 130 NIFTY 25,900 CE · 15 Dec". The
  placed toast is unchanged.
- **Everywhere:** order alerts name a contract in words ("Filled · BUY 65 NIFTY 25,900 CE · 27
  Oct"); Telegram's "Order Placed" gives an option or a future in words ("NIFTY 22 DEC 25950 CE"; a
  share keeps its symbol); a refused order shows its reason once, never an error code or "Request
  failed with status code ..."; Holdings' Buy more and Sell say "Order placed: sell 10 SBIN at
  market"; the GTT tab says "GTT cancelled: BUY 10 SBIN when the price reaches 800.00. It will not
  fire." and "GTT changed: ..."; the basket says "Nothing was sent: enter a limit price for NIFTY
  25,000 CE · 28 Aug, or choose MKT."
- **Screens:** the wide Positions page with nothing open says "No open positions" and "Your open
  positions show here."; the wide Order Book's "Not confirmed" note no longer pushes Cancel and
  Modify off the table.

### The server's own jobs
- **The Position line on Telegram** is not sent while a contract is long in one product and short
  in another, before the fill or after it (it had said "New position ..., you are now short 65" of
  a short held all along). Past 2,000 orders filled (or in doubt) in one day these lines stop until
  the next day rather than risk a wrong one; `/health` says so (`leftover_desk.lines_off_today`)
  and shows the line's lane (`telegram_positions`).
- **At a restart** a check of your books still running after a fill finishes first, so its "Order
  left working" warning and its Position line are sent within the order alerts' 5 seconds, or the
  server's log says they were not.
- **Reports:** a report or a day's P&L message that a restart cut off before it reached Telegram
  (possible before v0.24.0) is found once at start, marked "Not sent" with its reason on the
  Reports page, and told in one Telegram message, which never names a report that did go. Report
  announcements and the server's own notices are written to the disk before they count as made
  (all but the deploy tool's own notices, which come later): a power cut can no longer lose one,
  or leave a report marked as sent that never went. After a release is rolled back, or the server
  restored from a backup, the next report reaches Telegram; it may arrive twice.
- **Logs:** a fault in the order alerts' own checks, or a price frame that cannot be judged, is
  logged with its details, at most one line of each kind every 5 minutes; a look the journal
  retries every minute logs its cause once in 10 minutes.
- **Family view:** a notice for you (a lockout, a new phone, an invite used, a phone whose alerts
  keep failing) is written off the service's own loop, and one still waiting when the service
  stops is written before it stops.
- **OpenAlgo's login catch-up** releases the database connections it opens.

### What the install does this time
- **Journal schema step 8:** with the trade journal on, sudarshan-journal adds three empty columns
  to `journal.db` at its first start after the install (the deploy's log names step 8 as pending
  just before). Nothing to answer for and nothing to fill in; it was run on a v0.24.0 journal with
  rows in it, opened a second time, and forced back to step 7 and run again.
- **Nothing else for you to answer for:** nothing written to `.env`, no migration of OpenAlgo's
  databases, no new service, timer, package or settings file, and no new connection to Upstox.
  Every switch stays as it is; the new `SUDARSHAN_CANCEL_ALL_EVERY_OPEN` is not written, which is
  off.
- **A few more reads of what you already have:** the Watchlist page and the wide option chain read
  your positions when they open; /trading reads its three books on every visit and on each switch
  between Live and Analyze; an index chart reads them once its options strip shows; a screener
  row's and the build-up board's sheet while open; a payoff of picked legs once when it opens (it
  read none before). The instrument facts the phone chart already asks the server for now carry
  the last session's closing window. None on a timer.

### Order paths
- **What Place sends for the same ticket is unchanged:** the ticket's golden bodies, unchanged
  since v0.24.0, are what it sends now for the same ticket. What changed is the product three
  upstream screens open a fresh order's ticket in, and so `product` in its body. The wide option
  chain (B and S, and the row sheet on a touch screen) and the chain beside the /trading charts
  sent NRML; they now open with the ticket rule: the product you last picked for the segment on
  this device, else Intraday (MIS). A /trading chart with One-Click off keeps a product picked
  with the pane's switch; on a pane never switched it opens with the ticket rule, which leaves a
  contract as before unless you picked NRML on this device, and opens a share in Delivery (CNC)
  where it was Intraday. Every other field is as before. **One-Click orders are unchanged:** they
  send the pane's product.
- **A contract you hold opens in the product that holds it** on every ticket named above, and you
  can still change the product in the ticket before Place. A Sell there closes the holding, where
  an Intraday ticket would have opened a short beside it.
- **Live Cancel all with its switch off, as shipped, sends Upstox byte for byte what v0.24.0
  sent,** checked against v0.24.0's own module over 44 order books with the pacing; only its answer
  says more. Turned on, it sends one cancel for each order the order book shows working (Cancel
  all, above).
- **Analyze mode only, and nothing reaches Upstox:** the sandbox's Cancel all takes a stop waiting
  for its trigger; the sandbox ends day orders at their close (or 03:00) through its own cancel,
  with a reason, the margin released in the same step; and its margin check counts what working
  orders hold. A cancel's update carries only its own reason: a fix lane found every sandbox
  cancel's update saying "Margin released: ..." (a slip of this release, fixed before it shipped).
- **New ways in to what you already use, and no other:** the wide chain's row sheet (its Buy and
  Sell open the page's own ticket); the wide Order Book's Cancel (it asks first, then the page's own
  cancel) and Modify (the page's own dialog, held as above) on a stop waiting for its trigger; and
  the phone chain's link to the wide table. Each has an Analyze-mode check below.
- **One change of an order at a time** on every screen (above): what Modify sends is as before;
  its request now gives up after 45 seconds with no answer, as a cancel's does, reads "not
  confirmed" and is held as a change with no answer; nothing is sent again.
- **Nothing is sent without Place, Modify order or a confirm:** the keypad's Enter or Go never
  sends on the phone, and a sheet or a ticket takes no tap for half a second after it opens (on the
  new row sheet, a hurried Sell and Place sent nothing in a browser check).

### What you must do
- **Publish from 15:30 today, Mon 21 Dec, once v0.24.0 has run today's session with no fault.**
  The deploy tool installs v0.25.0 after 16:00, once its build is done (about 30 to 40 minutes).
  **Tue 22 Dec is its first trading day.** If v0.24.0 showed a fault today, do not publish.
- **Nothing on the server.** There is no switch to turn on, and every switch stays as it is. Keep
  `SUDARSHAN_CANCEL_ALL_EVERY_OPEN` off until you have seen check 13 in Live; to turn it on, ask a
  work session (a release line in `sudarshan/ops/deploy/openalgo-env.conf`, and OpenAlgo restarted
  outside market hours).

### Checks after the install
Orders in Analyze mode only, except check 13; each goes to the Sandbox once.
1. **The install:** About shows v0.25.0, and order alerts work as before. On the server (read
   only), `curl -s 127.0.0.1:5586/health | python3 -m json.tool` shows `jobs.unsent` ended (the
   journal on), and `curl -s 127.0.0.1:5582/health | python3 -m json.tool` shows
   `telegram_positions` and `leftover_desk.lines_off_today` false. A "Reports not sent" message
   comes once only if a report was left unsent before v0.24.0 (most likely there is none).
2. **The phone's chain:** Tools > Option Chain opens the phone's chain, also on its side, and Back
   returns to Tools. Its foot link "Open the wide option chain": the table scrolls sideways with
   every column readable, and stays on a reload. The underlying sheet's "MCX options" link opens
   the wide table on MCX.
3. **Analyze mode, the wide table's row sheet on the phone:** tap a row: "Strike 25,900", its legs
   in words; Buy on a call you do not hold opens MIS (or your last pick for F&O) with no held
   line; Place once.
4. **Analyze mode, a contract held in NRML:** first open the strip sheet under NIFTY's chart (or a
   screener or build-up row) for an option you do not hold, and close it. Buy one lot of that
   option in NRML. Then its watchlist row's sheet, the chain's strike and leg sheets, the strip
   under NIFTY's chart, its own chart, the wide table's row sheet, Trade the legs (its margin line
   shows a figure) and a screener or build-up row where it is listed each say "You hold ... (NRML):
   its ticket opens in NRML.", and Sell opens NRML; the sheet you opened first says "Your
   positions are still being read, ..." for a moment before that line, never MIS with no line.
   Close each ticket without Place, then Place once from the watchlist row's sheet.
5. **Laptop, Analyze mode, the wide chain and /trading:** a leg you do not hold opens MIS from
   /optionchain's B and from the /trading chain panel; a share's /trading chart with One-Click off,
   its pane never switched, opens CNC with "... The toolbar's MIS is what One-Click sends."; an
   option's pane switched to NRML opens NRML. Place once. Then buy a call in NRML on /optionchain,
   go back to /trading within a minute and Sell it at once: "Your positions are still being read,
   so check the product in the ticket.", then NRML with "You hold ..."; close it without Place.
6. **Analyze mode, one change at a time:** the phone's Modify of a working stop-limit says "Change
   the trigger, price or quantity first." under Quantity; Go on the keypad sends nothing; Modify
   order once: "Change sent: ...". The chart line sheet's Modify (closed and opened again), a slid
   order line, the laptop's Modify Order pressed three times and /trading's Orders tab each send
   one change and hold a second until the book shows the first.
7. **Laptop, Analyze mode, a stop waiting for its trigger:** the Order Book reads "waiting for
   trigger" with its own Cancel and Modify; Modify its trigger once, then Cancel it (it asks
   first), both from its row.
8. **Analyze mode, Cancel all:** a resting limit order and a waiting stop; the phone's Orders >
   Cancel all (2): both CANCELLED, one toast "2 orders cancelled.", then "Nothing is open to
   cancel."; /trading's Cancel all with nothing working: "No working orders to cancel." (neutral).
9. **Analyze mode, the toasts:** a market buy: "Sandbox: order placed, ..." then "Sandbox · Filled ·
   BUY 65 NIFTY 25,900 CE · ..."; a Stop, its Modify, its Cancel and an Exit: one toast each
   ("Sandbox: stop placed ...", "Sandbox: stop changed ...", "Sandbox: order cancelled" with no
   "Margin released", "Sandbox: exit placed, sell ..."); Telegram's "Order Placed" names the option
   in words; Holdings' Buy more: one toast; a sandbox GTT changed, then cancelled: "GTT changed in
   the sandbox: ..." and "GTT cancelled in the sandbox: ... It will not fire."
10. **Analyze mode, the day end (Tue 22 Dec):** an NRML buy limit on an option far below its price
    and an SL-M stop on an NRML position, Analyze mode left on. Within a minute after 15:45 (15:30
    for an index contract expiring that day) both are CANCELLED, and the phone's sheet, the alert,
    the laptop's Order Book and /trading after a refresh say "Ended at the close: a day order does
    not carry to the next session."; used margin is down by the order's block, with no trade and no
    charge; the position stays. On Wed 23 Dec nothing from Tuesday is working, and a Delivery
    limit buy of a share placed after 15:30 on Tuesday is gone.
11. **Analyze mode, a working order's margin:** a resting limit order, then a market order on
    another contract that fills: used margin still holds the resting order's block, and cancelling
    that order gives it back.
12. **The chart at the close (Tue 22 Dec, 15:25 to 15:46):** NIFTY 50 on 5 minutes, left open:
    "Market closed", then "Closing value · 15:4x", never "Real-time"; the 15:25 candle closes at
    the dashboard's NIFTY 50 close, and none follows; the change is in points with no rupee sign.
    The same on the chart opened afresh after 15:45. On an expiry day after 15:30, the expiring
    contract's chart has Buy and Sell off, "Stopped trading at 15:30 (expiry). Pick a later
    expiry." and "Last price before its stop".
13. **Live, Cancel all as shipped (your own order, only if you want to see it now):** outside market
    hours, an after-market order you do not mind cancelling (one share of a cheap stock, a limit far
    below the market), then Orders > Cancel all. Either a yellow message for about 12 seconds (at
    the foot of a phone), "No order was cancelled. 1 working order was not included. ...", with the
    row OPEN and its own Cancel and Telegram's "Cancel all did not cancel every order"; or "1 order
    cancelled." and the row CANCELLED. Cancel it from its row if it is still there.
14. **The next morning (Wed 23 Dec), 08:45 to 09:15:** NIFTY 50 on 5 minutes: the last candle closes
    at Tuesday's close as the tile and the Upstox app show it, and the marker says "Market closed";
    the options under it are greyed with "Last session's prices · opens 09:15". From 09:00 the
    chart and the dashboard say "Pre-open · opens 09:15" (a P&L card of options only: "Market
    closed"); after 09:15 Tuesday's candles are unchanged. Every index tile, INDIA VIX included,
    shows its day's change after the close and before the open.
15. **The Day report, on a day with a fill after 16:05** (an MCX trade, a cash trade Upstox listed
    late, one found by Check now): about 22:00 it reads "corrected at 22:0x", ends "1 more fill was
    recorded after the close check; the figures above count it.", and comes on Telegram once more.
    With no such fill nothing changes.
16. **A phone of 320 to 360 px with Larger text:** two legs picked fold to one line ("2 legs",
    Chart, Payoff, Clear), and "2 legs" shows and folds the chips; an order's sheet shows its whole
    name; on Positions, Kill switch and Exit all sit clear of "Total P&L", and TalkBack reads "Total
    P&L", the count and the total first.
17. **Laptop:** /positions with nothing open says "No open positions"; /orderbook after a market
    order filled says "Market" with "Avg ₹..." under it. In Live, with one position and its stop
    working, the Positions page's Close All question reads your orders as it opens, then has Close
    All off and "Close": press Close.
18. **After a few days without a restart (read only):** `ls /proc/$(systemctl show -p MainPID
    --value <unit>)/fd | wc -l` for sudarshan-alerts, sudarshan-journal and sudarshan-family reads
    the same on day 1 and day 5; after a 15:45 close in Analyze mode, `ls -l /proc/$(pgrep -f
    "gunicorn.*app:app" | tail -1)/fd | grep -c sandbox.db` stays at 0 to 3.

### What is refused now that used to be accepted
- **A second change of a working order** from the chart line sheet's Modify, a slid order line, the
  wide Modify Order dialog or /trading's Orders tab while a change is on its way, until the book
  shows it: each sent one change per press before.
- **A change sent with the keypad's Enter or Go** on the phone's Modify sheet or the chart line
  sheet's form: it only puts the keypad away.
- **The wide Positions page's Close All in Live** when the order book read as its question opens
  shows an order working to close every position: it is off (it sent Exit all, which the server
  refused with its sentence). While that read is on its way, or if it fails, Close All is offered
  and sends as before; in Analyze mode it is never off.
- **Near the close,** a Place from the wide option chain or the chain beside the /trading charts
  with the ticket left on its new Intraday product meets the MIS cut-off (the sandbox refuses MIS
  after 15:15, and Upstox has its own), where the NRML ticket went: pick NRML in the ticket.
- **Analyze mode:** a working sandbox order no longer outlives its session (it ends at its close,
  or at 03:00 when placed while the market was closed), and the sandbox keeps no after-market
  order; with working orders, available funds no longer read too high, so an order the old figure
  allowed can be refused for margin.
- **Past 2,000 orders filled in a day,** the Position line on Telegram stops until the next day.

### Still to check, or not covered
- **Nothing in this release has run on your server.** Every send in its tests is a stand-in, and
  prices and order books were simulated.
- **Only a real phone can show:** the folded picked bar, the Modify sheet's line and the total card
  at 320 to 360 px with Larger text in sunlight; the phone on its side with a real browser's bars;
  the yellow Cancel all message read in its 12 seconds; the new row sheet under a thumb with the
  keyboard clear of Place.
- **Only a live session can show:** the closing value's timing at 15:30 to 15:45 (the cause was
  found in the proxy's code, not yet seen live) and the next morning's last candle against the
  Upstox app; Upstox's real refusal words with Cancel all's switch on, and which of the statuses it
  leaves settle by themselves within moments.
- **The charts:** /trading and the combo chart do not take the last session's closing value; a
  chart opened during the pre-open keeps history's 15:29 value; the next morning's marker says
  "Market closed", not the closing value's time; a watchlist row can still show 0.00% when Upstox's
  previous close equals the level.
- **Cancel all:** a single row's Cancel that Upstox refuses still says "Failed to cancel order";
  Live Exit on a position still shows two toasts; the scalping terminal's F7 says nothing in Live
  when it worked; on a laptop the message sits in its corner and its lower edge touches Cancel All
  (both stay pressable).
- **The sandbox:** the 03:00 sentence is seen only on a screen open then, and Telegram's sandbox
  cancel line gives no reason; the closing auction and after-market orders are not modelled; in the
  minute between a close and the sweep (and at Analyze start before its catch-up) an order past its
  day could still fill if a tick crossed its price (NSE and F&O send none after their close); a
  margin check between a fill's two steps can free that fill's margin (upstream code, older than
  this release); the strategy module, Flow and scalping see a resting sandbox order end at the
  close as an ordinary cancel, not tried end to end.
- **/trading:** the toolbar's switch still shows MIS on a pane never switched while a share's ticket
  opens CNC (the words say which; decision below); every visit and mode switch reads three books,
  and the dock's first open reads each twice; the dock's Live Modify still says "Order modified:
  <order id>", and a first change's late answer closes whatever Modify form is open (upstream's
  flow).
- **Held products and the hold on a change:** on a laptop the browser's Forward reopens a chart's
  ticket as it was decided at its first tap; the hold on a change is per phone or laptop and per
  tab, so a change sent from the phone does not hold the laptop's Modify; the held marks on the
  Watchlist and the chain have no timer, so with the order stream down a contract bought outside
  SUDARSHAN gets its line only after a return or a reconnect; the phone's Exit all still decides
  whether it closes anything on the order book its cards last read (as in v0.24.0), so after a
  stop cancelled outside SUDARSHAN with no push it can say "This closes nothing" until the next
  read (a position's own Exit works).
- **Words not everywhere yet:** the line beside Place still names the contract by its code;
  /analyzer shows "OrderID:"; the laptop's Order Book and Trade Book say "No ... match your
  filters" for an empty book with a filter set; the Order Book sorts and exports a sandbox market
  order by its stored price; the basket row's own alert and a CNC sell refused for want of shares
  keep their words; the phone order sheet keeps the strike ungrouped ("NIFTY 25900 CE"); the dock
  cuts a reason at 220 px (the whole on hover).
- **The server:** the deploy tool's own notices are still appended without a sync; two processes
  compacting one notice file at once could lose a line (each has one writer on your server); a look
  for an order left working that is due at a stop is not made, as before; a part fill still gets a
  Position line only with the look a full fill or a part cancel starts, and a fill told during a
  restart's re-sync says nothing.
- **Not in this release:** cancelling an order left working by itself; Live automation and Protect
  in Live.

### Decisions taken by default (say the word and they change)
- **The Enter or Go key never sends** an order change on the phone (the Modify sheet and the chart
  line sheet's form): Modify order does. One line per sheet turns it back.
- **The share pane's ticket on /trading, words only:** on a pane whose switch you never touched, a
  share's ticket opens in CNC by the ticket rule and says "The toolbar's MIS is what One-Click
  sends." One-Click and the switch are left as they are; making the switch show the ticket's
  product, or changing what One-Click sends, is an order-path change for a switch of its own.
- **The picked legs' bar below 360 px with Larger text** folds to one line and stays on screen with
  the chain's bar, which gives room for five rows but not five whole rows wherever the list rests.
  The other ways: open the chain with whole rows under the bars, let the folded line scroll away
  (Chart, Payoff and Clear leave the screen), or fold it at 320 px whatever the text size.
- **The family Holdings line keeps its old words,** "Holdings from 10:41:05 · refresh on every order
  and every 45 s", though holdings are read again only after a Delivery (CNC) fill and every 5
  minutes. Choose its words and it changes.
- **`SUDARSHAN_CANCEL_ALL_EVERY_OPEN` stays off** until your own Live check (check 13) and your
  word.
- **One wording for a waiting stop?** The laptop's Order Book says "waiting for trigger" and the
  phone's chip "TRIGGER PENDING". Say which, and both change.
- **The Cancel all warning on a phone rises from the foot for 12 seconds,** clear of the Cancel all
  button, and covers the bottom bar and the lowest cards meanwhile (its X or a swipe closes it).
- **Standing from v0.24.0:** an order on something you hold opens in its product, now on every
  ticket; working orders are not marked in the chain.

### Reviews
- **The server review, part 1, said: publish yes,** with one middling point and five small ones in
  the server lane's new code: the journal's look for unsent reports could call a report "not sent"
  as its line was being written; after a rollback a report could take the line of one the rollback
  undid and never be sent; a Position line queued during a stop's grace was lost unsaid; a price
  frame fault was logged without its details; the family service wrote its notices on its own
  loop; and four wordings. All six are fixed, each with a test that fails on the code before.
- **The phone review, part 1, said: publish no, not yet,** for one thing on the way to an order:
  back on /trading within a minute of buying in NRML elsewhere, a ticket opened in Intraday with
  no line, because the dock trusted the book of its earlier visit. Fixed, with its five middling
  points (holds let go on a book not read on the visit; an Analyze exit alert from flat said an
  exit was placed; the MCX link brought back the phone chain; the phone on its side drew the wide
  table's columns over each other; a share's /trading ticket opened CNC while the toolbar said MIS,
  now said in words, your decision above) and its seven small ones.
- **The server review, part 2, said: publish yes,** with one middling point: the 22:00 correction
  decided from what its own read found new, so a fill the journal had recorded itself after 16:05
  never corrected the day. Fixed to decide from the figures, as are four of its five small points
  (a correction left due on one night was never sent on a later one; the 03:00 end named a close the
  order never saw; the kill switch's sandbox step said every order was cancelled when one was
  refused; "No open orders" beside "No working orders"); the fifth, a margin check between a fill's
  two steps, is upstream code and stays. Its fix lane also found and fixed a slip the review
  missed: every sandbox cancel's update said "Margin released: ..." where its reason belonged.
- **The phone review, part 2, said: publish yes,** with three middling points (Cancel all's warning
  left the screen in 3 seconds; /trading's Cancel all said nothing when it left orders working; the
  laptop's Order Book gave a waiting stop no Cancel and no Modify) and eight small ones. All are
  fixed but two kept as they are: the wide table's headings scroll away on a phone, and the dock
  reads each book twice on a visit's first open.
- **A resource audit** of the server side found no leak and no growth without a bound; its two small
  points (a family notice queued at a stop could be lost; OpenAlgo's login catch-up held its
  database connections until the next clean-up) are fixed, and its third, the 120 seconds per
  cancel with the switch on, is written above.
- **A verifier then checked the release head: publish yes.** The reviewers' probes ran again. The
  server's pass but two kept as they are by design: part 1's rollback probe looks for the line id
  the fix replaced, and the next report's own line is there; part 2's evening-order probe expects
  the order to stay open, and it now ends at 03:00 with its own sentence. The phone's pass in a
  browser on a production build at 360 x 800, 320 x 640 with Larger text, 768 x 1024 and 1366 x
  768: back on /trading a ticket waits for this visit's read, and nothing is sent; /trading's Cancel
  all says what it left, and its Orders tab gives the day end's reason; Cancel all's warning is
  still there four seconds on, at a phone's foot; the laptop's waiting stop has its Cancel and
  Modify; on the row sheet a hurried Sell and Place sent nothing, a held leg opened NRML with its
  line and one not held MIS. Part 1's own probes of the wide chain at phone sizes and of /trading's
  share pane fail only on what the fixes changed (the hover buttons are gone on a touch screen;
  their fixtures had no answer for the ticket's own reads), and what they measured was right. Live
  Cancel all with its switch off sent byte for byte what v0.24.0's module sends over 44 order
  books, and its golden vectors pass; the ticket's golden bodies, unchanged since v0.24.0, pass;
  journal schema step 8 ran on a v0.24.0 journal with rows in it, again, and forced back to step
  7. A sweep of the 18,990 added lines found no server address (only the guard tests' refused
  1.1.1.1), no account detail, key or name, no icon, none of the words kept off the screens, no
  dark style and no colour outside the tokens. The suites pass: 19,321 tests of the services in
  four parts (four deploy-tool tests fail on this machine exactly as they do on v0.24.0's code,
  and pass in CI), the gthread suite's 1,506, upstream's order tests (1,247) and eventlet tests
  (37, none skipped), the listed upstream tests (1,103) and 10,790 screen tests in 751 files;
  the type check, Biome's lint and ruff are clean. Besides this stanza and v0.25.0 in the release
  column of eight STATUS rows, it changed one thing, found by its CI run: the TRINETRA view's
  service now closes its database before it lets go of it at a stop. A notice it was telling as
  the stop came (a stale spell, say) had its line in the notice file, but the service's note of
  what it had told was lost; a restart told nothing twice (the line's id was already there), and
  one test met that moment now that the line is synced to the disk first. A test holds the
  service at that moment.
- **The held-product review then said: publish no, not yet.** The held-product lane of 14 Dec
  (SUDARSHAN's own sheets, the modify hold, Enter and the wide Close All) came before both review
  ranges, so it had a review of its own on the release head, which found one thing on the way to
  an order: a sheet opened a second time (a screener row, the build-up board, the options under an
  index chart, Trade the legs, the chain left and come back to) trusted the positions of its first
  opening and said nothing, so Sell opened Intraday on a contract bought in NRML since. That is
  fixed, as are its middling point (a change with no answer held the order for as long as the
  request lived, not 150 seconds) and one of its four small ones (the wide Close All decided on an
  order book up to 45 seconds old), each with a test that fails on the code before. Three small
  points are kept and written under Still to check (the laptop browser's Forward, the hold per
  phone or laptop and tab, and the held marks' lack of a timer), with the phone's Exit all, which
  is as in v0.24.0. Its probes then ran again on the fixes, and it said publish yes: a sheet
  opened again says it is reading until its own read lands, and a read still on its way when the
  sheet closed is dropped; a change with no answer reads "not confirmed" at 45 seconds, is still
  held at 146 seconds and is let go at 152; Close All in Live decides on the read made as its
  question opens, stays on while that read is on its way or failed, and Analyze mode makes no
  extra read.

## v0.24.0 (14 Dec 2026)

The books, the chart and the chain, the screens' states and their words, on top of v0.23.0;
OpenAlgo stays at 2.0.3.6. Modify on the phone is a sheet made for the thumb, and a position's
Modify stop opens it where you are; Orders puts the working orders first; the questions before
Exit, Cancel and Exit all say what they leave behind; the Positions header is shorter. The chart's
switches are in one sheet, an index chart leads to its chain, its future and a strike's sheet, and
the chain keeps the spot and the expiry on screen and marks the legs you hold. Screens say when the
prices never connected and when Upstox is not logged in, a New alert saves from where you are, and
the order ticket has minus and plus on the quantity and names a contract in words. Telegram says
what a fill left of the position, and the Day report gives the net after its estimate of charges.
Also in it: the server's jobs keep running after a failed read, the fixes from two reviews and from
a rehearsal of the switch-on steps, and those steps corrected in the READMEs. **No new order code:
every new button opens the order ticket you already use or the Orders page's own modify, and
nothing is sent until you press Place, Modify order or confirm.** No switch is added and none
changes.

### What changes for you from the day you install it
- **Modify on the phone is a sheet** (Orders, an order's card, Modify): the order in words, the
  last price with its state, the trigger, the price and the quantity each with minus and plus by
  one tick or one lot, what the change would make or lose against your average, and one Modify
  order button at the foot. A wide screen keeps the dialog (Modify, below).
- **Modify stop from a position:** on Positions and on a position's line on the phone chart,
  Modify stop (or Modify target) for the one order that covers the position opens that order's
  sheet right there. With two or more covering orders it still links to Orders.
- **Orders on the phone shows the working orders first** under "Working (2)", the rest under "Done
  today", and each working stop or limit says how far the last price is from it: "Last price
  ₹30.00 (25.4%) above the SELL trigger". A count not read yet is a dash, never 0.
- **The questions before Exit, Cancel and Exit all say what they leave,** on Positions, Orders and
  a chart line: "Your stop for 65 (trigger 88.00) stays working. Cancel it in Orders after."; "This
  is the only stop on your +65 NIFTY 25900 CE: once it is cancelled, the position has no stop.";
  Exit all names what it closes, in Live which positions it leaves open because an order is
  working to close them, and that working orders are not cancelled. On the phone, an Exit all that
  would close nothing says only that, and its button is off.
- **The Positions header is two rows:** the title with the price line under it, Export and Refresh
  as icons beside it, and the total beside Exit all, so the first position sits higher (153 px
  under the title at 360 x 800, from 216; 168 px with a long price line).
- **The phone chart's switches are in one sheet,** "Chart settings", behind the last button of the
  tools row; only Buy and Sell stay under the chart, so the chart is taller (444 px for a share at
  360 x 800, from 352).
- **An index chart has no Buy and Sell.** Two links take their place: its option chain and its
  nearest future's chart. A chip of the options strip under it opens that strike's sheet over the
  chart, whose Buy and Sell open the usual ticket; Back closes the sheet onto the chart.
- **The chain keeps a bar under the app bar as it scrolls:** the spot with its change, the expiry
  with the days left ("17 Nov · 1d"), the price line ("Real-time" only while ticks come) and CALL,
  STRIKE and PUT over their columns.
- **A leg you hold is marked in the chain** ("+65 LONG", "−65 SHORT"), and the Buy and Sell of its
  strike's sheet open the ticket in the product that holds it, the sheet saying so (A leg you
  hold, below).
- **When the prices never connected,** after 10 seconds the screens say "Not connected to prices ·
  figures read 10:30:05" and grey the figures, where they said "Connecting" for ever: the
  dashboard, Positions, Orders, Holdings, the watchlist, the chart's marker and the screener's
  cards. "Connecting" is said in the first 10 seconds only; after a drop it is "Reconnecting" with
  the age, as before.
- **Without today's Upstox login** each screen says what it cannot show ("Upstox is not logged in
  today, so your positions cannot be read.") and has its own Reconnect, beside Auto login.
- **New alert:** Save and Cancel stay at the form's foot; How often, Wait, Ends, Send to and Note
  fold under "More choices", which says what is set; and the level starts empty with the last price
  as its hint, from the Alerts page and from a symbol alike, so you type the level.
- **The Screener opens on Screens** while its dashboard has no widget. **Reports** show today's
  report first, the pack builds under one "Build a pack" row at the foot, and days as "Mon 7 Dec".
  **Today's P&L** keeps its title on one line beside the price line.
- **The order ticket, wherever it opens:** minus and plus either side of the quantity (one lot on a
  contract, one share in cash, never below one), and a contract titled in words over its code
  ("NIFTY 25,900 CE · 8 Dec"). The line beside Place keeps the code. What Place sends is unchanged.
- **Telegram, Live fills only:** after a fill's own message, a line saying what it left:
  "Position closed: NIFTY 21 OCT 25900 CE.", "New position: ..., you now hold 65.", "Position
  larger" or "Position smaller", "Position turned short: ..., you are now short 65." Order alerts
  are on by default, so it starts with the install (The Position line, below).
- **The Day report's net line** ends with the figure after the estimated charges: "Net +₹3,712.50
  (before charges, est. ₹486.20) · net after est. charges +₹3,226.30". With your positions not
  read at the close, that last figure is left out.
- **Family members,** once the family view is on: a member shown orders sees each position card's
  stop ("Stop ₹88.00 for 65", "No stop"), and Positions, Orders, Trades and the dashboard say "Read
  at 10:29:55. It updates when an order changes."
- **The Market alerts page, switched off on the server,** says your alerts and their history are
  kept.

### Modify on the phone
- **Where it opens:** a working order's card in Orders, a position's sheet (Modify stop, Modify
  target) and a position's line on the phone chart. Each sends the Orders page's own modify, with
  the body the wide dialog sends for the same edit, once however it is tapped; the sheet takes no
  tap for its first half second. Modify order stays off until a figure changes, and while one
  cannot be sent (a quantity off the lot, a stop-limit's price on the wrong side of its trigger). A
  trigger the last price has already reached is said: the stop would trigger at once.
- **A change on its way holds Modify for that order:** it is noted before anything is sent, and
  every Modify sheet of the order sends nothing meanwhile, also one closed and opened again, or
  after a reload. The card and the position's stop line say "A change for this order is on its
  way". A refusal lets go at once and keeps the sheet open with Upstox's words, without the code.
  After an answer the order is held until a book read shows it changed, ended or gone: at most 15
  seconds after an answer the app could not confirm, 150 seconds from the tap when none came
  ("Change not confirmed: ..."). Nothing is sent again by itself.
- **Not held this way:** the chart line's own Modify form, dragging an order's line on the chart,
  and the wide dialog (a phone turned on its side). Check Orders before changing the same order
  from there while a change is on its way.

### A leg you hold, in the chain
- **The marks** come from your positions, read when the chain is drawn, after an order event, on a
  reconnect and when you come back to the page, never on a timer. In Analyze mode they are the
  sandbox's positions. A leg held in two products is marked with each product.
- **Buy and Sell on a leg held in one product open the ticket in that product,** and the strike's
  sheet says so: "You hold CE +65 (NRML): its ticket opens in NRML." Upstox keeps products apart:
  an Intraday sale against an NRML long would open an Intraday short beside it, bought back at the
  close, and leave the long overnight. A leg held in two products says both and opens in the usual
  product ("so check the product"); with your positions unread the sheet says to check the product
  in the ticket. A Place from the chain reads the marks again 2.5 seconds later.
- **A leg you do not hold opens and sends exactly as before.**
- **Not on the other sheets:** a leg's own sheet (its button on the strike's sheet), the strike
  sheet over an index chart and the watchlist's sheets open a held leg's ticket in the usual
  product (Intraday until you pick another on this phone; a leg's own sheet and the watchlist's
  show it under "The ticket opens with") and say nothing of the holding. There, pick the product
  the leg is held in before Place, or close the leg from Positions.

### The Position line on Telegram
- **Said only when the books show exactly the fills told that day:** a fill the books have not
  taken yet gets one more look, and otherwise nothing is said. Never in Analyze mode, never a money
  figure, never for a delivery holding on NSE or BSE, nor while one product is long and another
  short. A look that read the books takes what they show as known, so a fill the service did not
  hear can no longer make a later line say "Position turned" of a position that never turned.
- **A lane of its own:** at most 4 such messages a minute (lines waiting together go in one), none
  while order alerts wait, so a fill's own message waits at most one gap behind them. A line that
  finds no slot within 60 seconds is dropped. Beside an "Order left working" notice of the same
  look it rides in that message, as before.

### The server's own jobs (from the check of v0.23.0's server parts)
- **The journal's day watch, ticks and claims jobs keep running** after a failed read of
  `journal.db` and try again on their own minute; a failed read never drops the journal's claim on
  the instruments it follows at the price feed.
- **A report's announcement and its line for the Telegram desk are written together,** so a stop
  between the two can no longer leave a level or a report marked as told and never sent.
- **The close check works the day's charges estimate out again** when it finds a fill the day
  missed, so the Day report it rewrites counts it.
- **The leftover desk keeps at most 200 instruments in care.** In a burst past that, a fill on one
  more instrument is not looked at for an order left working, and the journal says so: check Orders
  yourself then.
- **The levels' messages in the report archive are kept 400 days,** as the day's minutes are.

### What the install does this time
- **Nothing for you to answer for:** no migration, no new service, timer, package or settings file,
  no setting of OpenAlgo's changes, and no new connection to Upstox.
- **A few more reads on what you already have:** the chain reads your positions also while a
  strike's sheet or its ticket is open over another tab, and once more after a Place from it; the
  strike sheet over an index chart follows its two legs on the price connection you have while it
  is open; and a family member's Positions screen reads the orders too, when the member is shown
  orders.

### Order paths
- **No order is placed, cancelled, modified or exited by new code.** Place, Cancel, Modify, smart
  orders, Exit and Exit all, the risk layer, the one-exit-at-a-time guard, the scalping closes and
  the strategy module are untouched, and no server file of an order path changed. The server's new
  parts (the Position line, the net after charges, the family's orders) only read the books.
- **New ways in to what you already use, and no other:** the phone's Modify sheet, from Orders, a
  position's sheet and a position's chart line, to the Orders page's own modify; the strike sheet
  over an index chart to the order ticket; and the chain's Buy and Sell on a leg you hold to the
  order ticket, opened in the held product. Each has an Analyze-mode check below.
- **The ticket's minus and plus** change only the quantity box: the bodies the ticket's tests wrote
  down before the steps existed are what it sends after them. The questions before Exit, Cancel
  and Exit all say more and send what they sent before.

### What you must do
- **Publish from 15:30 today, Mon 14 Dec, once v0.23.0 has run today's session with no fault**
  (it was installed this morning, and today is its first trading day: watch its order alerts, the
  "Order left working" line, the day's P&L line and Stop and Target from a position). The deploy
  tool installs v0.24.0 after 16:00, once its build is done (about 30 to 40 minutes). **Tue 15 Dec
  is its first trading day.** If v0.23.0 showed a fault today, do not publish.
- **Nothing on the server.** There is no switch to turn on, and every switch stays as it is.

### Switching a feature on, if you do: the corrected steps
- **Market alerts** (`sudarshan/alerts/README.md`, "Switching market alerts on"), outside market
  hours: the evening of the install, or before 09:15 on Tue 15 Dec or a later trading day. The
  evening replay check now runs with `--all` (without it an alert that fired once and stopped is
  left out; a day's-volume alert never appears there); the IV unit has its own step (read the
  raw IV the feed holds for an option, add the `SUDARSHAN_FEED_IV_UNIT` line the step gives to
  `/etc/sudarshan/alerts.env`, restart, and `/health` names the unit); the evening sandbox check
  places a Delivery (CNC) limit order (the sandbox refuses Intraday after 15:15); and the health
  step is piped through `python3 -m json.tool`.
- **The screener and its closing record** (`sudarshan/screener/README.md`, "Switching it on"):
  before 09:00 on a trading day that is not an expiry day, so this week Wed 16 Dec or Fri 18 Dec
  (Tue 15 is NIFTY's expiry, Thu 17 SENSEX's). The README gives the lines to paste (they change the
  screener's switch alone; the record's stays as it is), runs the checks as `sudo -u sudarshan`,
  and says schema 7. A start after 09:15 is not lost: each screen's first candles read Not checked,
  and the evening compare now prints those runs as explained instead of failing. The screener now
  follows a change to the holiday and extra-day files within 30 seconds, without a restart.
- **The family view** (`sudarshan/family/README.md`, "Switching the family view on"): its steps in
  order, outside market hours the first time. A phone that never signed in is now told "This phone
  is not signed in to the family view. Sign in, or open the invite link the account owner sent
  you." (it read "You were signed out on this device."), and your Family bot card says what to do
  when its token is missing or refused, where it named a file in the repository.

### Checks after the install
Orders in Analyze mode only; each goes to the Sandbox once.
1. **The install:** About shows v0.24.0, and order alerts work as before.
2. **Analyze mode, Modify on the phone:** Orders shows the working orders first. A working LIMIT
   order's card, Modify: the sheet. One tick up on the price, Modify order once: the card says
   "Change sent" until the book shows the new price. The same once on an SL order's trigger.
3. **Analyze mode, Modify stop:** Positions, a position with one stop, its sheet, Modify stop: the
   same sheet over the position; one tick on the trigger, Modify order once. Then the phone chart,
   the position's line, Modify stop: the same, once.
4. **Analyze mode, Exit with a stop working** (place one with Stop first where needed): the
   question says the stop stays working; Exit once. The card at the top names the stop: Cancel it
   once from there.
5. **Analyze mode, the only stop:** Orders, the only stop on a position you hold, Cancel order: "...
   once it is cancelled, the position has no stop."; Cancel once.
6. **Analyze mode, Exit all** with two positions, one of them with a stop: it names both and says
   the stop is left working and no working order is cancelled; Exit all once.
7. **Analyze mode, the index chart:** NIFTY's chart: Option chain and the future's link under it,
   no Buy or Sell. Tap the call's chip: the strike's sheet over the chart. Buy CE: the ticket is
   titled "NIFTY ... CE · ..." over its code; plus twice (3 lots), minus once (2 lots); Place once.
8. **Analyze mode, a leg you hold:** Options, Chain: buy one lot of a strike you do not hold, with
   the ticket's product set to NRML; once it fills, its cell reads "+65 LONG" and its sheet "You
   hold CE +65 (NRML): its ticket opens in NRML." Sell CE: the ticket opens in NRML; Place once. A
   few seconds later the mark is gone.
9. **The chain scrolled:** the bar with the spot, the expiry and CALL, STRIKE and PUT stays under
   the app bar. **The phone chart:** the tools row's last button opens "Chart settings".
10. **New alert,** from a watchlist row's sheet: the level box is empty with the last price as its
    hint, Save and Cancel are at the foot, and "More choices" says what is set. Save one.
11. **Reports:** today's report at the top, "Build a pack" at the foot.
12. **Before a morning login** (a day the auto-login has not run yet): Positions says "Upstox is
    not logged in today, so your positions cannot be read." with Reconnect, which opens the broker
    page.
13. **The first Live fills (Tue 15 Dec):** each fill's own message on Telegram comes at once, and a
    separate "Position ..." line saying what it left follows within a few seconds. At the close the
    Day report's net line ends "· net after est. charges ...".
14. **The family view, only once it is on:** a member shown orders sees each position's stop line
    and "Read at ...".

### What is refused now that used to be accepted
- **No order the server took before is refused now.**
- **A second change of an order while one is on its way,** from any Modify sheet, also one closed
  and opened again or after a reload, until the first is answered and the book shows it (at most 15
  seconds after an answer not confirmed, 150 seconds from the tap with none).
- **Exit all on the phone when it would close nothing** (in Live, every position has an order
  working on its closing side): its button is off. Before, it was offered and the server left every
  position out.
- **A New alert with its level box left empty:** the level is no longer typed in from the price, so
  Save asks you to type it.
- **A fill on a 201st instrument** while the leftover desk has 200 in care gets no look for an
  order left working (above).

### Still to check, or not covered
- **Nothing in this release has run on your server.** Every send in its tests is a stand-in, and
  prices were simulated.
- **Only a real Android phone can show:** the screens waking ("Reconnecting" within a second or
  two, never "Not connected"); the keyboard in the Modify sheet at 320 px, and whether its Go key in
  the sheet's last box sends the change as Modify order does (it submits the sheet, after the same
  checks); the chain's bar under a thumb; and the 12 px held marks in sunlight.
- **The held product is the chain's strike sheet's only:** a leg's own sheet, the strike sheet
  over an index chart and the watchlist's sheets still open a held leg's ticket in the usual
  product, as in v0.23.0 (above).
- **An order from the strike sheet over an index chart** carries the chart's strategy name,
  `chart-trading`, as the chart's own Buy and Sell do, so the journal files it with the chart's
  trades; from the chain it is `Options`, as before.
- **The Position line:** a part fill gets a line only with the look a full fill or a part cancel
  starts; a fill told during a restart's re-sync, before the books were read, says nothing; a line
  still waiting when the service stops is not sent; a long in one product and a short in another
  can read "New position" where "Position turned" would fit (the quantity is true); past 2,000
  fills in a day the oldest are forgotten; and its lane is not on `/health`.
- **Family:** a member's stop line can trail an order by about 10 seconds.
- **Words not everywhere yet:** the line beside Place still names the contract by its code; at
  320 px with Larger text the Modify sheet's "Change the quantity, the price or the trigger first."
  sits under its foot until scrolled; with two legs picked at 320 x 640 with Larger text, three
  whole chain rows show.
- **The wide Positions page's Close All,** when every position has an order working on its closing
  side, still sends Exit all, which the server refuses with its sentence.
- **Not in this release:** cancelling an order left working by itself; Live automation and Protect
  in Live.

### Decisions taken by default (say the word and they change)
- **The chain's Buy and Sell on a leg you hold open in the held product,** by the rule that an order
  on something already held uses its product. If you would rather they always open as new orders
  in the usual product, say so; the sheet would still name the product held.
- **The family Holdings line keeps its old words,** "Holdings from 10:41:05 · refresh on every
  order and every 45 s", though holdings are read again only after a Delivery (CNC) fill and every
  5 minutes. Choose its words and it changes.
- **The design's other defaults stand as built:** working orders are not marked in the chain, the
  position cards keep their size, and dragging an order's line on the chart stays off until you
  turn it on. The ticket's minus and plus and its contract words are one change on their own, so a
  fault in them can be taken out alone.

### Reviews
- **The phone review said: publish no, not yet,** for one thing on the way to an order: in the
  chain, Sell on a leg held in NRML opened an Intraday ticket, which would have opened an Intraday
  short beside the long instead of closing it, and the mark was not read again after Place. Fixed,
  with a test that fails on the code before, as are its two middling points (a Modify sheet closed
  and opened again could send a second change while the first had no answer; a long price line put
  the Positions header back on three rows) and six of its seven small ones, with its test fixture
  of the server's market hours. The seventh is listed above.
- **The server review said: publish yes,** with four middling points, all in the new lines: the
  Position line could invent a position the fills never made after a fill the service did not
  hear; it spent the order alerts' Telegram minute, so a later fill's own message could wait up to
  10 seconds; a family member's stop line could lag 45 to 52 seconds; and the close check kept the
  close's charges estimate after finding a missed fill. All four are fixed, each with a test that
  fails on the code before, and three of its five small points; of the other two, one is listed
  above and one (how a fault in noting fills is logged) waits for a later release. It found nothing
  touching an order path.
- **A rehearsal of the switch-on steps** on a stand-in server found market alerts ready, the
  screener ready if switched on before 09:15, and the family view ready for what can be rehearsed
  off your server. Its eleven points on the READMEs and the words are done (above).
- **A verifier then checked the fix round: publish yes.** Each fixed point was read in the code
  and its own tests run again: the server's four (28 cases, in files of 342 tests that pass), the
  phone's three with the store of sends and the ticket's golden bodies (346 screen tests), and 32
  phone cases on a production build at 360 x 800 and 320 x 640 with Larger text: the held NRML leg
  sends NRML and a leg not held sends exactly the body it sent before; a change closed and opened
  again, or reloaded, sends one modify; the header keeps two rows with either long line. Every new
  way in was read to the handler it calls: no added line calls an order, and no order file
  changed. A sweep of the 12,386 added lines found no server address, account detail, key or name,
  no icon, none of the words kept off the screens, no dark style, no colour outside the tokens and
  no target under 48 dp. The family's refusal suites (1,030 tests) and 2,165 screen tests around
  the ways in pass. Besides this stanza and the release column of five STATUS rows, it changed
  one thing: the alerts README now says what the Position line is and its lane's pace, held to
  the code's numbers by a test.

## v0.23.0 (14 Dec 2026)

Protecting and closing a position from the phone, on top of v0.22.0; OpenAlgo stays at 2.0.3.6.
Stop, Target and Exit part on a position; a card and one Telegram line when a closing order is
left working with no position behind it; the payoff of what you hold or pick, with Trade the legs;
today's P&L path with loss, profit and gave-back levels; and the at-the-money call and put under an
index chart. Also in it: the fixes from two reviews and from the check after them. **No new order
code: every new button opens the order ticket you already use, or the Orders page's own Cancel,
and nothing is sent until you press Place or confirm.** No switch is added and none changes, but
several things are on from the day of the install (below).

### What changes for you from the day you install it
- **A position's sheet has Stop, Target and Exit part** beside Exit and Add, on Positions and on a
  position's line on the phone chart. Each opens the usual order ticket filled in for that
  position, and sends nothing until you press Place (Stop, Target and Exit part, below).
- **Each position's card says what protects it:** "Stop ₹88.00 for 65 · Target ₹132.00 for 65",
  "Stop ₹88.00 covers 65 of 130", or "No stop". Positions now reads your order book beside your
  positions for it, and Orders your positions beside its orders: on open, after an order event,
  a reconnect and a return, never on a timer.
- **A closing order left working is named** on a card at the top of Positions and Orders, with its
  Cancel, and once on Telegram after the fill (Orders left working, below). Order alerts are on
  by default, so the Telegram line starts with the install. Nothing is cancelled for you.
- **Positions of one underlying sit together** under a header with their count, their P&L added
  up, and Payoff when one of them is an option or a future. A single position has no header.
  Underlyings that hold a derivative now come first, so the cards can sit in a new order.
- **Options, the chain's picked legs:** each is a chip that says its side and lots ("Buy 1 x
  25,900 CE"); a tap sets Buy or Sell and one to five lots. Payoff sits beside Chart together.
  The bar stays under the app bar when the chain scrolls.
- **The dashboard's P&L card** (Live) has a small line of today's path, with the day's best and
  worst and their times, worked out from your own fills before charges. Upstox's own figure stays
  the total above it.
- **Reports, Settings has "Day's P&L levels":** a loss, a profit and a gave-back level, each told
  once a day on Telegram. **None is set until you type one.**
- **An index's chart (and an index future's) shows the at-the-money call and put** of the nearest
  expiry under its price. It is on by default on each phone; "Options under an index chart" under
  the chart turns it off there.
- **On a short screen** (640 px tall, or 800 px with Larger text) the switches under the phone
  chart, "Move orders by dragging" among them, are in the Chart style button's sheet, now titled
  "Chart style and settings", so the chart keeps its height.
- **Every order ticket, wherever it opens:** a Place that got no answer now says "No answer came
  for this order: it may still have reached Upstox. Check Orders before placing it again." where
  it said "timeout exceeded", and an answer the app cannot confirm says the order is not
  confirmed. A refusal still reads as a refusal, in Upstox's words. What a ticket sends is
  unchanged.
- **A cancel from Orders or from the chart's line sheet** now says "Cancel sent. The order shows
  as cancelled once Orders has it." where it showed the order's number.

### Stop, Target and Exit part from a position
- **Where each ticket starts:** the closing side, the position's own product, and what you hold
  less what working orders of that kind already cover, in whole lots. A stop starts 20% from your
  average on an option and 1% on a future or a share (or the distance you last used for that kind
  of instrument): a stop-limit on an option, its limit 1% past the trigger and at least 50 paise
  past it, and SL-M on a future or a share. A target starts the same distance the other way. Exit
  part is a LIMIT at the last price for one lot. Every box can be changed before Place; on an
  option's stop the limit follows the trigger until you touch the price box.
- **Under the ticket, one line says what the order would make or lose** against your average, from
  the boxes as they stand: "At ₹88.00 this closes 65 for about ₹1,430 less than you paid". For a
  short it says "than you received" and then "a loss" or "a profit". An order for more than you
  hold says the rest would open a position the other way.
- **A position covered in full offers "Modify stop"** (a link to that order in Orders), never a
  second stop. While the order book has not been read, Stop and Target stay shut with a sentence
  and Try again. None of the three is offered while an exit of the position is on its way.
- **After Place,** the button reads "Stop sent" (or "Target sent") and the order book is read at
  once and again 2 seconds later, so the card moves to the new stop even when order updates are
  not arriving. If the book has not shown the order 15 seconds after the answer, Stop opens again
  with "The stop sent at 10:42 is not in your orders yet. Check Orders before placing another."
- **If Place got no answer,** the ticket closes and the sheet says "Stop not confirmed: it may have
  reached Upstox. Check Orders before placing another."; Stop stays held for 150 seconds from the
  tap. Nothing is sent again by itself.
- **Exit part with one lot held** says first that its ticket is for all of it.

### Orders left working
- **What is named:** an order on the closing side that was working before a fill left the position
  flat or turned it ("NIFTY 25900 CE is closed, but your SELL stop for 65 (trigger ₹88.00) is still
  working. If it triggers it opens a new short position."); one that would add to the position a
  larger fill left; and stops or limit orders that add up to more than you hold. An order you
  placed after the last fill is never named, and a sale from your holdings is not read as a short.
- **On the phone:** a card at the top of Positions and Orders, with Cancel order beside each order.
  It is the Orders page's own cancel: asked first, sent once however it is tapped, and "Cancel
  sent" until Orders shows the order final. In Analyze mode the card names the sandbox's orders.
- **On Telegram, Live orders only, once:** after the fill's own message, "Order left working: ...
  Cancel it in Orders." (or "More than you hold: ..."). It is looked at after a fill, never on a
  timer, so a second stop placed by mistake is told at the next fill on that instrument.
- **No switch of its own:** it rides order alerts. Nothing is ever cancelled for you.

### The payoff on the phone
- **Two ways in:** Payoff on the chain's picked legs (from one leg up), with each leg's side and
  lots; and Payoff on a Positions group, for what you hold of that underlying.
- **What it shows:** the break-evens, the most it can make and lose ("not limited" where there is
  no end), the result if the underlying stays where it is, and a line at expiry with a dashed
  estimate for today: profit above a zero line, loss below it, hatched and labelled. A finger on
  the line reads one price without scrolling the page. Prices come from ticks; a leg with no tick
  for 15 seconds greys today's line and is named; without an IV it says why.
- **Margin for all legs together,** from the app's calculator, read once for the whole list ("not
  read", never ₹0, when it cannot be read). It holds nothing back.
- **Trade the legs,** under picked legs only, opens the usual ticket for one leg at a time, bought
  legs first, each sent only by its own Place. A ticket closed without Place reads "Skipped: no
  order sent". A Place that got no answer reads "Not confirmed: check Orders before placing this
  leg again", and the next leg waits until you tap "I have checked Orders: go on". A second run of
  the same legs says which were placed already and when. "End run" ends a run.

### Today's P&L and its levels
- **The journal now keeps today's P&L by the minute,** from your Live fills and the prices it
  already follows, before charges. A position carried from an earlier day counts from its previous
  close, so the figure is the day's own move. It is the journal's figure, never Upstox's.
- **A level is judged only on a fresh figure:** every open position has a price from today's
  session and, while its market is open, one the price feed sent or vouched for in the last 60
  seconds. At the open a carried position waits for its first tick of the day, so no level speaks
  on the last session's prices; the card says it is waiting meanwhile.
- **Each level speaks once a day on Telegram** ("Today's P&L reached +₹800.00 (your profit level)
  at 11:42:07 ..."), again that day only if you move it further out. A message that could not be
  handed over is tried again, also after a restart. It can arrive about 20 seconds after the tick.
- **The Day report** gains a line: "Day's path:" with the best, the worst and the minutes below
  zero.

### The options under an index chart
- **Under the price of an index's chart** (or an index future's): the at-the-money call and put of
  the nearest expiry still trading, each with its price and signed change, and the expiry between
  them. A tap opens that strike's sheet on the Options page, whose Buy and Sell open the usual
  ticket.
- **It follows the money:** once the index is a tenth of a step past the middle to the next
  strike, it moves there and says "ATM moved to 25,950 at 11:02" for a minute. A leg with no tick
  for 15 seconds greys, with a clock; a shut market says "Market closed · last 15:30".
- **No new connection to Upstox:** two reads (the expiries and the chain) when the chart opens,
  then the two legs as two more instruments on the price connection you already have (three on a
  future's chart), let go when you leave. Turned off, it reads and follows nothing.

### What the install does this time
- **The journal adds two tables to its own file** (`journal.db` step 7) when it starts, keeping
  every trade; the deploy log shows the step pending (`sudarshan.journal.migrate --status`) just
  before. If the install rolls itself back, the file is put back as it was. Going back to v0.22.0
  by hand later would keep the journal off, saying "Your trade journal was written by a newer
  release", until v0.23.0 is installed again.
- **Nothing else for you to answer for:** no new service, timer, package or settings file, no
  setting of OpenAlgo's changes, and no new connection to Upstox.

### Order paths
- **No order is placed, cancelled, modified or exited by new code.** Place, Cancel, Modify, smart
  orders, Exit and Exit all, the risk layer, the one-exit-at-a-time guard, the scalping closes and
  the strategy module are untouched. The server's new parts (the day's P&L and the leftover
  notice) only read the books.
- **New ways in to what you already use, and no other:** Stop, Target and Exit part, on a
  position's sheet and on its chart line, to the order ticket; Trade the legs to the order ticket,
  one leg per tap, with the sides and lots the payoff's legs were given; the strip's chips to the
  strike's sheet, whose Buy and Sell open the order ticket; and the card's Cancel order to the
  Orders page's cancel. Each has an Analyze-mode check below.
- **The ticket itself** now tells the screen that opened it when Place is pressed and how a
  failure stands, takes its first boxes from a position, and words a Place that may have gone
  through as not confirmed. What Place sends is unchanged (Reviews, below).

### What you must do
- **Published early on Mon 14 Dec, before the market opened.** v0.22.0 had run four trading days
  (8 to 11 Dec) with no fault seen, the auto-login worked each morning and the health monitor showed
  no warning. The deploy tool installs it outside 08:30-16:00, after a build of about 40 minutes,
  so it goes in before 08:30 when the build is done by then, and otherwise after 16:00. Its first
  trading day is the first session after the install.
- **Nothing on the server.** There is no switch to turn on, and every switch stays as it is. A
  level speaks only once you type it in Reports, Settings.

### Checks after the install
Orders in Analyze mode only; each goes to the Sandbox once.
1. **The install:** order alerts work as before. Optional, on the server:
   `curl -s http://127.0.0.1:5586/health` shows `day_watch` ("no live trade today" until your
   first Live trade), and `curl -s http://127.0.0.1:5582/health` shows `leftover_desk`.
2. **Analyze mode, Stop:** Positions, a position with no stop, its sheet, Stop: the ticket opens on
   the closing side in the position's product, with the line under it. Place once. The button
   reads "Stop sent", then the card reads "Stop ₹... for ..." and the sheet offers "Modify stop",
   not Stop.
3. **Analyze mode, Target:** the same, once.
4. **Analyze mode, Exit part:** on a position of two lots or more, a LIMIT for one lot; place it
   once. On a one-lot position the sheet says first that the ticket is for all of it.
5. **Analyze mode, the chart line:** on the phone chart, a position's line, Stop: the same ticket;
   place it once.
6. **Analyze mode, the payoff's legs:** Options, Chain, pick two strikes; tap one chip and set Sell
   and 2 lots; Payoff shows both legs as set, with the margin for both.
7. **Analyze mode, Trade the legs:** the first ticket is the bought leg; place it once. The second
   opens as SELL for 2 lots; close it without Place: "Skipped: no order sent". End run, then Trade
   the legs again: it says the first leg was placed and when.
8. **Analyze mode, the strip:** NIFTY's chart, tap the call: the strike's sheet; Buy, place once.
9. **Analyze mode, an order left working:** a position with its stop (check 2); Exit the position.
   The card names the stop with Cancel order, and Telegram says nothing in Analyze mode. Cancel it
   once: it asks first, then reads "Cancel sent".
10. **Positions with two NIFTY positions:** the header with their count and Payoff, which opens the
    payoff of what you hold. **The chain scrolled with two legs picked:** both chips stay under the
    app bar and open their sheet. **NIFTY's chart with Larger text:** tall enough to read, with
    its switches in the Chart style sheet.
11. **The first trading morning with a carried position:** the dashboard's day line says it is
    waiting until each carried contract's first tick, and no level message comes at 09:15. Then
    compare the journal's day figure for it with Upstox's day figure: they should be close. If
    they are far apart, clear your levels until that is fixed (Still to check, below).
12. **Reports, Settings:** type a small loss level (100, say): one Telegram message when the day
    reaches it, with the time, and no repeat. At the close the Day report has its "Day's path:"
    line.
13. **The first Live session with a stop and a target on one position:** when one fills, Telegram
    shows the fill, then one "Order left working" line naming the other, and the card says the
    same; cancel it yourself in Orders. On the server, `curl -s http://127.0.0.1:5582/health`:
    under `leftover_desk`, `looks` rises with fills and `not_checked` stays 0. If `not_checked`
    rises with every fill, Upstox's positions are not passing the day's bought and sold
    quantities through, and no such line can be sent until that is fixed.
14. **A sale from holdings while a BUY limit for the same share rests:** no "More than you hold"
    line and no card.

### What is refused now that used to be accepted
- **Nothing that worked before.**
- **A second stop or target** on a position already covered in full is not offered: Modify stop,
  in Orders, changes the one that works.
- **Stop and Target wait** while the order book is unread, and none of the three is offered while
  an exit is on its way.
- **Trade the legs** does not offer the next leg after one that is not confirmed until you say you
  have checked Orders.
- **On the levels card:** a level under ₹1, a share outside 1 to 99, and gave back with only one of
  its two boxes filled.

### Still to check, or not covered
- **Nothing in this release has run on your server.** Every send in its tests is a stand-in, and
  prices were simulated.
- **Not seen on real data:** whether the feed's previous close on an option in expiry week is the
  last session's close (a carried position's day figure rests on it: check 11); whether Upstox's
  positions carry the day's bought and sold quantities through to the notice (check 13); and
  whether an order's time in the book is when it was placed (a fill found only after a pause or a
  restart is dated by it, so an order placed close to it can be named or missed wrongly).
- **The leftover notice:** looked at only after a fill, never when an order is placed; a restart
  within 2 seconds of a fill (60 for its second look) loses that one notice; a part fill whose rest
  Upstox rejected can read "not checked" until the positions catch up. Telegram names the contract
  with its expiry ("NIFTY 21 OCT 25900 CE"), the card without it.
- **"Stop sent"** holds until the book shows the order, at most 15 seconds after the answer (150
  seconds from the tap when none came); after that the sheet says for 10 minutes that the stop is
  not in your orders yet, then nothing. Exit part, and tickets from every other screen, are not
  held this way: after a "not confirmed" toast, check Orders before pressing Place again.
- **Today's figure:** your Live fills only, before charges; a position the journal did not see
  opened is not in it, and with more than 50 open trades it stays incomplete and no level speaks.
- **The payoff:** today's line only when every option has an IV; a quantity that is not whole lots
  is left out, and says so.
- **Only a real Android phone can show:** the picked bar under the app bar while Chrome's address
  bar shows and hides; a finger on the payoff line without the page scrolling; the strip's chips
  under a thumb; a ticket at 320 px with the keyboard up, its line and Place in view; the phone's
  Back from a leg ticket and from a position's ticket; "Stop sent" after the phone wakes; and the
  small lines in sunlight.
- **The desktop trading terminal's own Cancel** (OpenAlgo's /trading dock) still names the order's
  number in its toast.
- **Not in this release:** cancelling an order left working by itself; Live automation and Protect
  in Live.

### Reviews
- **The phone review said: publish no, not yet,** for three things on the way to an order. Trade
  the legs read a Place that got no answer as "Skipped: no order sent" and offered the next leg;
  after Place from Stop or Target the order book was not read while order updates were not
  arriving, so "No stop" stayed and a second stop could be sent; and the picked legs' bar sat
  under the app bar, hiding the chips that say Buy or Sell and the lots. All three are fixed, each
  with a test that fails on the code before, as are its three middling points (the index chart 82
  px tall on a small phone with Larger text, the picked bar taking 241 px of 640, and Trade the
  legs forgetting what it placed) and its eight small ones.
- **The server review said: publish no, not as it stands,** for two faults in today's P&L: at the
  open a carried position's price from the last session counted as fresh, so a false "profit
  level reached" and a false best could come at 09:16; and a tick kept from an earlier session
  could set today's previous close, a wrong figure all day. Both are fixed, with its three
  middling points: a test that failed about every second run, a sale from holdings read as a
  short (a false "More than you hold"), and a level whose message could not be handed over that
  was never sent. Five of its seven small points are fixed and two are listed above. It found
  nothing touching an order path.
- **A verifier then checked the fix round: publish yes.** Each fixed point was read in the code
  and its own tests run again. The tests of the server's two faults and of the lost level
  message fail on the code before the fix (8 of 9; the ninth pins what did not change); the
  flaky test passed 20 runs of 20; the phone's three points and the chart's height were run on a
  production build at the review's sizes (12 cases). The ticket's own tests from v0.22.0, run
  against this ticket, pass but for one that now also expects how a failure stands: what Place
  sends is unchanged. Every new way in was read to the ticket or handler it opens, and the
  server's new parts to the books they read. A sweep of every added line found no server
  address, account detail, key or name, none of the words kept off the screens, no dark style,
  no colour outside the tokens and no target under 48 dp. It fixed one small thing: two code
  marks in the ticket's imports had slid onto the wrong lines. All pass on this release (5,107
  server tests and 1,278 screen tests on the files touched, and 12 phone cases on that build).

## v0.22.0 (7 Dec 2026)

New screens and alert kinds, on top of v0.21.0; OpenAlgo stays at 2.0.3.6. An F&O build-up board in
Options; market alerts on open interest and build-up, an option's IV, an option's delta, and volume
spikes in two ways; moving a working order by sliding its label on the phone chart; setting the
class and sector of a holding; a value line in Performance; and night hours for TRINETRA's
messages. **Everything that needs a switch ships switched off, and the install turns nothing on.**
Also in it: the fixes from two reviews and from the check after them. One thing changed near an
order: how the answer to a modify is read (Order paths, below). It includes everything in v0.21.0.
**Published on 7 Dec 2026 with v0.20.0 and v0.21.0 inside it: neither went out on its own. Read
their stanzas below as well; their checks and switch-on steps apply as written. It installs
outside 08:30-16:00 on a trading day.**

### What changes for you from the day you install it
- **Options has a Build-up board.** Tap Build-up on the chain's header. It lists the nearest
  future of every F&O stock and index with its price change and open interest, moving with ticks,
  and each row's More button opens the row's sheet. For the futures it names no state yet: it
  says the last session's open interest was not recorded (The build-up board, below).
- **The same by strike, with states from the first day:** "NIFTY strikes" (or BANKNIFTY, SENSEX)
  marks each call and put Long build-up, Short build-up, Short covering or Long unwinding, in
  words with two arrows, against the last session's open interest as the option chain gives it.
- **Modifying an order, from Orders and from the chart's line sheet:** if the answer is lost or
  cannot be confirmed, the app now says the change is not confirmed and to check the order in
  Orders, where it used to say "Failed to modify order" although Upstox may have taken it. The
  form closes onto the order book. A refusal by Upstox still reads as a refusal, in Upstox's
  words. Nothing is sent a second time by itself.
- **Portfolio, Upstox, Allocation:** tap a holding to set its class and sector; the bars update
  at once. It is your own classification: nothing goes to Upstox.
- **Portfolio, Upstox, Performance:** a line of your holdings' value at each day's close against
  what you put in, with the value at the first and the last close under it. These are closing
  records, not real-time.
- **An option's sheet on the Options screen** shows the whole strike and CE or PE in its title on
  a small phone with Larger text (it was cut), and has "Alert on OI, IV or delta", which opens the
  alert form on that option. The form saves only once market alerts are on.
- **Under the phone chart there is a new switch, "Move orders by dragging", and it is off.**
- **Nothing is switched on by the install**, and nothing changes in what an order sends.

### The build-up board
- **What it shows without any switch:** about 215 futures (at most 250; it says so if more exist)
  with price change and open interest from ticks, and the by-strike view with its states.
- **States for the futures need the day's closing record.** The record now also keeps the closing
  open interest of the nearest future of every F&O stock and index (about 210 more instruments,
  followed from 15:10 to about 15:51 each trading day). It runs whenever the screener is on; with
  the screener off, set `SUDARSHAN_SCREENER_RECORD='on'` in `/etc/sudarshan/screener.env` and
  `sudo systemctl restart sudarshan-screener`, outside market hours
  (`sudarshan/screener/README.md`, "The day's closing record").
- **From the second session after that,** each future reads Long build-up, Short build-up, Short
  covering or Long unwinding, in words and arrows, and the board says which session's close it
  measures from: "yesterday's record" only when that was yesterday, otherwise the day by name
  ("Fri 4 Dec"). The first session after the switch has nothing to measure from.
- **It never measures from an older day.** If a session was not recorded, the board names the
  missing day and shows prices and open interest only. A future with no figure in the record says
  so.
- **If the feed's limit of 700 instruments cannot hold all the record's futures,** the journal and
  the screener's health page say how many were left out and name the first five.
- **Around the close:** the board counts no states until a price or an open interest figure has
  come, and says they come with the next session. From the close of an expiry day it says how
  many futures moved to the next contract and why they show no change until the next close.
  During the morning's instrument download it says the list is not ready, instead of showing
  that nothing was recorded.

### Market alerts: five more kinds (inside the market alerts switch, which stays off)
- **Open interest, on a future or an option:** up or down by a percent, or one of the four
  build-up states. Every message says what the change was counted from and when: the last figure
  of the session before, named by its day unless it was yesterday, or today's first figure.
- **An option's IV against a level you type.** IV alerts stay off until the server is told which
  unit Upstox's IV comes in: read one option's IV on a trading day, then set
  `SUDARSHAN_FEED_IV_UNIT` to `fraction` (0.185) or `percent` (18.5) in
  `/etc/sudarshan/alerts.env` and restart the alert service. Until then the form shows IV off
  with the reason, and nothing guesses the unit.
- **An option's delta against a level,** typed without its sign (a put's -0.30 is typed 0.30),
  from 0.05 to 0.95. A figure outside that is refused as you type.
- **Volume spike, last minutes:** the volume of the last 1, 5, 15 or 30 minutes against the usual
  for that long today, alerting at 3 times it or the multiple you type, with an optional least
  volume. It needs seven windows of the session first, and its card says "Warming up until" with
  the time; it warms up again after a restart of the alert service, so volume traded during a
  pause is never counted as a spike.
- **Volume spike, day's volume:** once a day when the day's volume reaches 1.5 times its 20-day
  average, or the multiple you type. The average is read on your server each trading day from
  09:05; until it is read the card says "Waiting for the 20-day average" and nothing fires. A
  read that fails is tried again in 5 minutes, and one odd row in a share's history no longer
  stops every market alert.
- **An index has no traded volume,** so a volume alert on NIFTY or SENSEX is refused with "Use its
  future".
- **On the form:** every choice is a full-size button (IV was narrow on a small phone), and each
  wrong field of a volume alert is marked, not only the last one.
- **To use them:** market alerts on, as v0.21.0's stanza and `sudarshan/alerts/README.md`,
  "Switching market alerts on", say. Open interest, delta and volume alerts then work at once; IV
  waits for its unit.

### Moving a working order on the phone chart (off until you turn it on)
- **Turn on "Move orders by dragging" under the chart,** on each phone you want it on. Then press
  a working order's label for a quarter of a second and slide it. A shorter tap opens the line's
  sheet as before.
- **It always asks first.** Lifting the finger opens "Move BUY 65 LIMIT from ... to ...?" with
  Modify order and Put back. Put back, the X, and the phone's Back send nothing and the line
  returns. Modify order sends once however it is tapped. In Analyze mode it says the order is the
  Sandbox's.
- **Sliding a stop-limit's trigger takes its limit along** at the same distance.
- **It refuses with a sentence, sending nothing,** when the order has filled, is no longer open,
  has a cancel on its way, or changed while you were moving it.
- **After you confirm,** the label says "Moving to ... · sent" and cannot be slid again until the
  order book shows the new price. If the book still shows the old price after two reads or 15
  seconds, the line goes back and the app says so.
- **If the answer to the modify is lost,** the label says "To ... · not confirmed" and stays so,
  not movable, until the order book shows the new price or the order final: up to 15 seconds, or
  150 seconds when no answer came at all. Then the line goes back with a sentence telling you to
  check Orders. Nothing is sent again by itself.
- **It is a new way in to the existing modify, not new order code:** what is sent is exactly what
  Modify on the Orders page sends.

### Night hours for TRINETRA's messages (none unless you set them)
- **One line in the alert service's settings,** such as `SUDARSHAN_ALERTS_NIGHT_HOURS=22:30-07:00`
  in `/etc/sudarshan/alerts.env`, then a restart of the alert service outside 08:30 to 16:05 on a
  trading day. A message TRINETRA marks as able to wait is then held to the end of the night.
- **Never held:** act alerts, order alerts and sign-in notices. A change that may not wait goes at
  once even when an earlier one of the same reading is waiting for the morning.
- **A value that cannot be read means no night hours,** and the health page says why; it never
  stops the alert service.

### What the install does this time
- **Nothing you have to answer for:** no new service, timer, package or settings file, and no
  setting of OpenAlgo's changes.
- **Only if market alerts are already on:** the alert service adds one column to its own alert
  database when it starts, keeping every alert. After that, going back to v0.21.0 would keep
  market alerts off (order alerts carry on) until v0.22.0 is installed again.

### Order paths
- **No order is placed, cancelled or exited by new code.** Place, cancel, smart orders, Exit and
  Exit all, the risk layer, the one-exit-at-a-time guard, the scalping closes and the strategy
  module are untouched.
- **One change, in how a modify's answer is read.** On the phone, the modify shared by the Orders
  page, the chart's line sheet and the drag now reads a lost or unconfirmed answer as "not
  confirmed", as Exit and Cancel already do; it reads the order book again and never sends again
  by itself. On the server, the Upstox modify now answers "not confirmed" when
  Upstox's own answer was lost (a timeout, a dropped connection, a fault at Upstox), as the
  cancel already did. Before, it answered that as a refusal in the failure's own words, so the
  app could call a change that had gone through refused. What is sent to Upstox for a modify is
  unchanged, and a real refusal by Upstox is still a refusal.
- **Two new ways in to what you already use, and no other:** the drag (to the existing modify)
  and a Build-up row's sheet, whose Buy and Sell open the existing order ticket. Each has an
  Analyze-mode check below, with Modify from Orders and from the line sheet.

### What you must do
- **Publish it once; it brings v0.20.0 and v0.21.0 with it.** The trading day between releases was
  waived on 7 Dec 2026, so the three go in one install. The deploy tool installs it outside
  08:30-16:00 on a trading day, after a build of about 40 minutes, and the next trading day is the
  first for all three: their first-day checks are below and in their own stanzas.
- **Nothing on the server for the install itself.** Each switch is yours, when you choose, one at
  a time, and none on the day of the install.

### Checks after the install
Orders in Analyze mode only; each goes to the Sandbox once.
1. **The install:** order alerts work as before, and the Market alerts and Screener pages say
   what they said before it. Optional, on the server: `curl -s http://127.0.0.1:5582/health`
   reads "No night hours: TRINETRA's messages are sent at any hour."
2. **Build-up, in market hours:** Options, Build-up: futures with prices and open interest
   moving, "Real-time", the sentence that the last session's open interest was not recorded, and
   no state on any future. "NIFTY strikes": states in words with two arrows, counts in the chips.
   On a Monday it never says "yesterday".
3. **Analyze mode, a Build-up row:** More on one row, then Buy: the usual ticket opens; place it
   once.
4. **Analyze mode, the drag:** turn on "Move orders by dragging". Move a LIMIT order's label and
   tap Modify order: one modify in the Sandbox, the label reads "Moving to ... · sent" and
   settles at the new price. Move an SL-M trigger. Move an SL order's trigger and see its limit
   follow. Slide a label and tap Put back, and once use the phone's Back: nothing is sent.
5. **Analyze mode, the two older ways:** Modify one order from Orders, and one from the chart's
   line sheet. Both close onto the order book as before.
6. **On the real phone, the drag** (only the phone can show it): the label stays under the finger
   for the whole slide, with no page scroll, pull-to-refresh, text selection or browser menu
   during the press.
7. **If a modify ever times out** (it cannot be staged on purpose): the toast must say "not
   confirmed" or "No answer came", never "Failed to modify order"; on the chart the label must say
   "not confirmed" and not be movable until Orders shows the order.
8. **Portfolio, Upstox:** Allocation, tap a holding: the sheet is titled with its symbol; set a
   class and sector, Save, and the bars move. Performance: the value line, with the two "Value
   at the close of ..." figures under it.
9. **Options, a strike, a leg's sheet, with Larger text:** the title shows the whole strike and CE
   or PE, and "Alert on OI, IV or delta" opens the alert form.
10. **Once market alerts are on:** a new alert on a NIFTY option offers Open interest, IV (off,
    with its reason) and Delta; a delta of 1.5 is refused as typed; on a stock, Volume opens at 5
    minutes, 3 times; on NIFTY itself Volume is off with "Use its future". On the first trading
    day: read one option's IV and set the unit; an open interest alert's Telegram line names
    what it counted from; compare one fired volume line with a broker chart (the 5-minute volume
    and the 20-day average); check that a future and an option leave "Waiting for the day's
    volume from Upstox"; and after 09:05 the journal has no line saying the earlier sessions'
    volume could not be read.
11. **Once the day's record is on:** after the first close, `curl -s 127.0.0.1:5584/health` shows
    the record with nothing left out (or names "F&O futures" with a count and the first five).
    The next trading morning the board says which record it measures from and the futures carry
    states; compare the closing open interest of three stock futures with a broker app.
12. **Night hours, only if you set them:** the health page reads "Night hours 22:30 to 07:00:
    TRINETRA's messages that can wait are sent at 07:00."; a message marked as able to wait at
    23:00 arrives at 07:00; an act alert and an order alert arrive at once.
13. **On the next expiry day after 15:30:** the board says how many futures moved to the next
    contract. After a close with nothing from the feed, the chips show no numbers and the line
    "They come with the next session".

### What is refused now that used to be accepted
- **Nothing that worked before.** A modify whose answer is lost is no longer called failed, which
  is a change of words, not a refusal.
- **A program of yours that modifies orders through the API** is now told "not confirmed", as an
  error, where it was told a refusal with the failure's own text, when Upstox's answer was lost.
- **Inside market alerts (off):** an IV alert until its unit is set; a delta outside 0.05 to
  0.95; a volume alert on an index; and a 60-minute volume window, which is shown off with its
  reason (a session is too short for it).
- **The drag** refuses an order that has filled, closed, is being cancelled or has changed.
- **Classifying a holding** is refused, with a sentence, for a share not in the day's list of NSE
  and BSE shares, or one already in your own list under another ISIN.

### Still to check, or not covered
- **Nothing in this release has run on your server.** Every send in its tests is a stand-in, and
  prices were simulated.
- **Not seen on real data:** the unit of the feed's IV; whether Upstox sends open interest for
  stock futures all session, and how often; whether it sends a last frame after the close (if
  not, the board shows dashes then and says so); that a stock, a future and an option each carry
  a day volume from the open; and how many nearest futures the instrument list holds.
- **Only a real Android phone can show:** that the label stays under the finger during a slide;
  Back by gesture from the move question; a long press on a board row opening its sheet and not
  the browser's menu; the board staying smooth with about 215 futures; the Sector field's
  suggestions and the keyboard on the alert form.
- **The drag:** one move waits at a time. A stop-limit's two lines closer than a finger's width
  slide as the trigger; zoom, or use the sheet's Modify, to move the limit alone. On its side the
  phone hides the switch, so it is changed upright. Not verified: Upstox accepting a
  trigger-only change on a part-filled stop-limit. GTT orders are not among the chart's lines.
  After a modify that got no answer the label can stay unmovable for up to 150 seconds.
- **The desktop trading terminal's own Modify** (OpenAlgo's /trading dock) still words a lost
  answer its own way; it now shows the server's "not confirmed" sentence for it.
- **The build-up board:** the first session after the record is switched on has no states. If
  the record was already on before this release, stock futures read "no figure" for one session.
  The closing open interest is the feed's last figure at about 15:50, not the exchange's
  published one. Rows are sorted by open interest change, so a row can move under a finger. The
  header takes much of a small screen. By strike shows the nearest expiry only.
- **Volume alerts:** fewer than 20 sessions of history use what exists (at least 5) and the
  message says the real count; under 5 there is no average. A day volume of 0 is read as not yet
  sent, so a contract warms up from its first trade. The evening replay check cannot judge a
  day's-volume alert. Volume, IV, delta and open interest are not offered for list alerts.
- **Open interest alerts** count from the alert service's own last figure near the close, not the
  exchange's published one.
- **Night hours:** a message taken seconds before the night starts goes inside it; past 200
  waiting messages the oldest are not sent. Whether TRINETRA's nightly items are marked as able
  to wait was not seen live.
- **Phone, left for later:** the chart's timeframe row runs past the edge at 320 px; the "Order
  modified" toast still shows the order's number.
- **Not in this release:** Live automation and Protect in Live.

### Reviews
- **The server review said: publish yes,** with everything new behind a switch that is off or
  unset. Its two middling points are fixed, each with a test that fails on the code before: one
  odd history row could have stopped every market alert, and a TRINETRA change that may not wait
  could have been held to the morning. Of its eight small points seven are fixed or said where
  you will read them, and one is partly fixed (after an expiry day's close the board says why
  futures have no figure; it does not keep the expired contract until midnight).
- **The phone review said: publish yes,** with the drag safe in every case it could stage. Its
  seven middling points are fixed: the modify that said "Failed", the cut option title, the
  narrow IV button, "Yesterday's" on a Monday, chips counting 0, the cut "Moving to" label and
  the cut classify title. Four of its small points are fixed and three are listed above.
- **A verifier then checked the fix round: publish yes.** Each fixed point was read in the code
  and has its test; the tests of the three points nearest an order or a switch fail on the code
  before the fix. Reading every caller of the modify, it found two more things and fixed them,
  each with a test that fails on the code before: the server's answer to a modify whose Upstox
  answer was lost (Order paths, above), and a line left drawn at the new price when a modify was
  refused after its question had been closed. All pass on this release (1,566 server tests and
  1,962 screen tests on the files touched). Over the whole release: no code that places, cancels
  or exits changed; every switch ships off or unset; the only code added inside OpenAlgo is one
  read route for the board and the modify's answer; the alert database's one new column is added
  safely on a new, an old and an already-updated file; and a sweep of every added line found no
  server address, account detail, key or name.

## v0.21.0 (in v0.22.0, 7 Dec 2026)

Switch-on readiness, on top of v0.20.0; OpenAlgo stays at 2.0.3.6. Market alerts, the screener and
the family view were each rehearsed end to end on a test setup with simulated prices, and what the
rehearsals found is fixed: **each is ready to switch on with this release, and all three still
ship switched off.** The screener must not be switched on with v0.20.0. Also in it: a first tap
after a swipe on a chart now works, Watchlists v2's Save order after a drag saves, full-size
buttons on the pages v0.20.0 listed as short, a security review of SUDARSHAN's own server parts
with its fixes, and the fixes from two reviews. No order code changed. It includes everything in
v0.20.0. **Not published on its own: it went out inside v0.22.0 on 7 Dec 2026.**

### What changes for you from the day you install it
- **A tap right after a quick swipe on a chart works the first time,** on the phone chart, the
  combination chart, the Straddle tab's chart, the Journal's equity chart and a Portfolio tab's
  value chart. Before, the first tap after a swipe often did nothing.
- **Watchlists v2, Reorder or remove:** a tap on Save order right after dropping a row saves, and
  Save order no longer moves as the row lands.
- **Combination chart and Straddle tab:** if the market hours could not be read at first, new
  candles open on the minute again once they arrive, in about 5 minutes instead of eight and a
  half, with no reload.
- **Options, Chain tab:** calls and puts can be picked for a chart with a keyboard or a screen
  reader, using the Pick button after each side. It sits under that side's figures and reads
  "Picked" once pressed. A finger never sees it: press and hold picks, as before.
- **Full-size touch targets:** Broker Configuration's two questions (Cancel, End session and save,
  Sign out and forget); every control on Select Broker, where Active is now dark green on light
  green with a tick; Sandbox Charges' "Charge sandbox trades" switch, its three links and two
  tabs; the Sign out question's two answers, which also ignore a double tap; and every entry of
  the avatar menu on a phone.
- **The menu says "Market alerts"** where it said "Alerts", so it is not mistaken for Order
  alerts; the page is headed the same and its heading stays on one line on a narrow phone.
- **No "Docs" entry in the menus and no Documentation link on Select Broker:** both opened
  OpenAlgo's website, not help for this app.
- **Nothing changes in what your orders send** (Order paths, below), and the install switches
  nothing on.

### Market alerts: ready to switch on
- **Rehearsed end to end:** price, % move, day high and low, VWAP, time and list alerts each reached
  Telegram once and the open app, with order alerts still arriving first beside them. Cash and
  index alerts stop at 15:30, F&O alerts check until 15:45, and after a restart of the alert
  service nothing is told twice. Volume alerts are not built yet: the form does not offer them.
- **The server now keeps the alert service's settings file,** `/etc/sudarshan/alerts.env`, made by
  the install with market alerts off. A later release never changes a value you set there.
- **To switch on:** one line changed in that file and a restart of the alert service, outside
  08:30 to 16:05 on a trading day (the restart stops order alerts for a few seconds). The lines
  to paste, what the page should then say and the first trading day's checks are in
  `sudarshan/alerts/README.md`, "Switching market alerts on". To go back, the same lines with
  `'off'`; your alerts and their history are kept.
- **Also fixed:** a delivery now records how many times Telegram was tried.

### The screener: ready for your two checks, and not with v0.20.0
- **Two faults that would have spoiled the first day are fixed.** Each stock is now checked
  against its own moving averages, RSI and other indicators; before, every stock after the first
  in a check was compared with the first stock's figures, and after a gap in prices a whole check
  could fail. And NIFTY 100, NIFTY 200 and NIFTY 500 are no longer offered as places to look
  until their lists ship; before, one screen on any of them stopped every screen from being
  checked.
- **IV rank and IV percentile now compare like with like:** today's figure is read on the monthly
  expiry, the one the stored days are of. Such a screen follows six more option contracts for
  each index, inside its instrument limit.
- **A screen checked after the close** reads PCR, max pain, ATM IV and the straddle as they stood
  at the close; before, it always said "Not checked: no option price yet". A special session
  (Muhurat, a weekend session) is checked on its own timings.
- **Smaller fixes:** the instrument limit holds at save even when an old screen sits on a list
  this release does not ship; the Edit tab opens a screen that holds a single condition made
  outside the page (it said "Something went wrong"); opening the Screener page at a candle close
  no longer waits for every screen's check, and the screener no longer pauses at each minute
  close while it saves that minute's bars.
- **The replay check** now covers opening-range screens, the 16:05 checks and "OI since
  yesterday", and prints as "explained" what a recording cannot know: a row you pinned or removed,
  a pause in prices, a member carried from an earlier day.
- **The compare's strict day is the first untouched day.** A screen in its first day, which you
  have not pinned, removed or paused, is compared in full: who entered and who left. From the
  second day nearly every screen has carried members, and a difference in who entered or left is
  then "explained" as long as the number matched agrees. So run the compare on the evening of the
  first day, before you pin or remove anything in the new screen's list if you can, and treat that
  result as the real check; later days check counts.
- **To switch on,** on this release or a later one: first the replay check on any recorded day
  with the screener still off (`sudarshan/screener/README.md`, "The replay check", second
  block); then, before 09:00 on a trading day that is not an expiry day,
  `SUDARSHAN_SCREENER='on'` in `/etc/sudarshan/screener.env` and `sudo systemctl restart
  sudarshan-screener` ("Switch and settings" in the same file). Leave
  `SUDARSHAN_SCREENER_RECORD` as it is: the day's closing record runs whenever the screener is on.
  Switch market alerts on first if you want the screener's Telegram line. The live session's
  checks are below.

### The family view: ready to switch on
- **Two faults a member would have met first are fixed.** The Portfolio screen shows the shared
  Upstox tab with its real value and gain (it showed "Hidden" and ₹0.00), and a figure that is
  not sent reads "Hidden" or "Not known yet", never 0. A member who has just joined goes on to
  the next steps (home screen, notifications, Telegram) instead of reading that the invite link
  had expired.
- **On your Family page:** the service card says "Off" cleanly while the view is off; a member
  with no invite yet reads "Invited · no open link"; and the Shares tab waits for the members
  before it names a share.
- **Rehearsed:** your set-up path as the README gives it, a member's first sign-in, and five days
  of use, at two phone sizes. A signed-in member tried every address of the app: none let them
  place, change or cancel anything, read what was not shared, or reach your Upstox login. Hiding
  P&L, stopping a share, signing a phone out and removing a member each showed on the member's
  open screen within the times the README gives.
- **To switch on,** one evening outside market hours, with a second phone for a test member:
  `sudarshan/family/README.md`, "Switching the family view on", steps 1 to 7. Its step 2 is the
  one-time set-up in `sudarshan/README.md`, "The family view's one-time set-up"; do not go on
  without `PASS.` at its end. To go back, step 5's line with `v=off`; members, shares and privacy
  are kept. The same README now says how to restore the family's data from the nightly backup.

### Security review
- **A release whose checksum file is missing or does not match is not installed.** The server
  waits and tries again on its next run. On a mismatch it tells you once on Telegram, changes
  nothing, and leaves no empty backup folder behind (ten failed runs could have pushed real
  backups out). Only the app's own pages are taken out of a release's download.
- **This release is itself installed by v0.20.0's install tool.** The tool updates itself during
  an install and is used from the next one, so the checksum wait, the pages-only extraction and
  the Telegram line protect releases from the one after this on, not this one.
- **The links between SUDARSHAN's own services on your server** refuse anything sent from a web
  page, the family's included, and auto-login's one-time codes can never be accepted twice.
- **The portfolio's link to the price feed** keeps its key on the server even if a proxy is ever
  set for outside connections.
- **If you use the AI assistant's nginx lines,** copy the new file (below): a visitor can no
  longer give the app a made-up address to get round its ban list.
- **No server address, account detail or name is in the public repository:** the review swept
  it, this release's verifier swept every line the release adds, and some older comments were
  reworded in general terms.

### What the install does this time
- **It makes `/etc/sudarshan/alerts.env`** with `SUDARSHAN_MARKET_ALERTS='off'`; the log says
  "ring: made /etc/sudarshan/alerts.env". If the file is there, a line of yours stays as it is.
- **Nothing else:** no migration, no new service, timer or package, and no setting of OpenAlgo's
  changes. The nginx file for the AI assistant changes only when you copy it.

### Order paths
- **No order code changed** from v0.20.0: place, modify, cancel, smart orders, Exit and Exit all,
  the risk layer, the one-exit-at-a-time guard, the scalping closes, the strategy module and the
  Upstox order files. The one Upstox file touched has a reworded comment.
- **No new way in to an order either.** The chart change is a touch listener; Buy on the phone
  chart opens the same ticket. The Pick button picks legs for a chart.
- **When you switch the screener on,** its results rows open the order ticket you already use:
  one Analyze-mode Buy and one Sell from a results row are in the checks below.

### What you must do
- **Publish it after v0.20.0 has run one full trading day with no fault, from 15:30 that day.**
  If v0.20.0 goes out on Tuesday 8 Dec, that is Wednesday 9 Dec at the earliest; any later
  trading day from 15:30 is as good. It installs after 16:00, and the next trading day is its
  first.
- **Nothing on the server for the install itself.** Each switch-on is yours, when you choose, one
  at a time, and none on the day of the install.
- **Only if the AI assistant's nginx lines are installed:** copy
  `sudarshan/ops/nginx/sudarshan-mcp.conf` again (`sudarshan/README.md`, "nginx lines for the AI
  assistant", step 1), then `sudo nginx -t` and reload nginx.

### Checks after the install
Orders in Analyze mode only; each goes to the Sandbox once.
1. **The install:** its log says "ring: made /etc/sudarshan/alerts.env" and order alerts work as
   before. The Market alerts page still says market alerts are switched off on the server, the
   Screener page that the screener is switched off, and the Family page "switched off" (or "not
   set up") with no "undefined" on its service card. Optional, on the server: `curl -s
   127.0.0.1:5584/health` shows the release, the screener not enabled and the record "off".
2. **Next morning** (08:35): the auto-login's Telegram notice says ok. With the app open, order
   alerts and a TRINETRA page update still arrive, and the Portfolio page's values move with the
   market.
3. **On the real phone, the tap after a swipe** (only the phone can confirm it; the test browser's
   touch is emulated): pan the phone chart briskly, let go while it moves and tap a timeframe chip
   or Buy at once (then close the ticket): it presses the first time. The same on a combination
   chart, the Straddle tab's chart, the Journal's equity chart and a Portfolio tab's value chart
   (this last one had no browser check at all). Say if a thumb landing on the equity or value
   chart stops the page from scrolling in a way that is in your way.
4. **Watchlists v2, if you have it on:** in Reorder or remove, drag a row, let go briskly and tap
   Save order at once. It saves.
5. **Buttons on the phone, at plain text:** Sandbox Charges' switch toggles from a tap near its
   top and bottom edge, and its three links and two tabs from a tap near theirs. Select Broker:
   Active reads clearly outdoors; tap Sign out twice quickly: the question stays open, and Cancel
   closes it. Broker Configuration: the two questions' buttons are easy to hit (never confirm
   Save or Forget for Upstox). The avatar menu: every entry is a full-height row, with no Docs
   entry there or in the menu sheet; "Market alerts" opens the page headed so.
6. **Options, Chain tab, with a keyboard or TalkBack:** Tab (or swipe) to a Pick button and press
   it: it sits under the price and reads "Picked". Pick two, then Chart together. Say if the row
   growing while the button has focus, or two more stops in each row under TalkBack, is in the
   way.
7. **Options, Straddle tab, in market hours:** a new candle opens on the minute even with no
   tick.
8. **The day you switch market alerts on,** and its first trading day: the README's checks. In
   short: Send a test reaches Telegram and the open app; one alert each on a cash stock, an index
   and a future arrives once in both and shows in History; a time alert at 09:20 arrives at
   09:20; place one order in Analyze mode and see that order alerts still arrive; F&O cards keep
   checking until 15:45; note whether NIFTY still sends a value after 15:30. In the evening the
   replay check prints the same alerts as History.
9. **The day you switch the screener on:** health shows it running with all six jobs. Before
   09:15, Library, VWAP reclaim with a new watchlist, resume it. The line under the header says
   "Real-time · next check HH:MM" while ticks arrive. Between 11:00 and 12:00 compare one
   5-minute check with TradingView for two matches and two non-matches (5-minute VWAP, 20-candle
   volume average); nothing can match before about 10:55. Pin one row of the new watchlist and
   remove one: both stay as you left them. **In Analyze mode,** one Buy and one Sell from a
   results row. After 16:20 run the compare (`--from-db --compare`): "all match" passes, lines
   starting `explained:` are allowed, any `DIFFERENT:` line is a fault to send back. Run it again
   after the second day.
10. **The family set-up evening:** the README's steps, each with what you should see. On the
    member's phone: every page carries the FAMILY · VIEW ONLY badge with its lock; Portfolio
    shows Upstox with a value, never ₹0.00; Send a test brings a real notification; the server's
    address without `/family` shows the refusal page. With their Positions open, hide P&L for
    them (it reads "Hidden" within a minute) and sign their phone out (their screen goes to the
    sign-in page at once). The next trading morning, a real fill of yours shows on their
    Positions within a few seconds: an Analyze-mode order does not show there.

### What is refused now that used to be accepted
- **In the screener (off):** a screen on NIFTY 100, 200 or 500, when it is saved, previewed or
  resumed, with a sentence saying this release does not carry that list.
- **From the release after this one:** a release with no checksum file is not installed until it
  has one.
- **A request to one of SUDARSHAN's internal links that comes from a web page.** Nothing you use
  sends one.
- Nothing else that worked before is refused.

### Still to check, or not covered
- **Nothing in this release has run on your server,** and the rehearsals used simulated prices, a
  stand-in for Upstox and no real Telegram. Not seen on real data: the feed's IV unit, whether
  ticks continue past 15:45, the NIFTY lists against the exchange's own, and a real phone's touch.
- **Family, only the set-up evening can prove:** the family account's separation and firewall
  (the one-time set-up needs the real server), a real notification on a phone, the real family
  bot, and the alert service's own nudge that puts a fill on a member's screen.
- **Market alerts:** volume alerts are not built. A Telegram fault of about 8 seconds marks an
  alert "Not sent" after 3 tries (the app's toast and History still have it). History can count a
  screen closed up to about 85 seconds ago among "open screens". A list alert does not fit a list
  of more than 200 symbols.
- **Screener:** NIFTY 100, 200 and 500 wait for their lists. The build-up presets say "Not
  checked: no record of yesterday's open interest yet" on the first day and work from the next.
  The compare is strict only as said above. Before the first switch-on, the replay check cannot
  judge option lines (no option prices were recorded). Two short waits remain inside the screener,
  about a second once at 16:15 among them; no price is lost.
- **Deploy:** a release with no checksum file waits without a Telegram line; only a mismatch is
  told.
- **Family, small:** after a share is stopped, Holdings can show its kept figures a few seconds
  longer than Positions, inside the README's minute. Stop on a share asks no question. Only the
  Portfolio screen has a phone-size check in CI. A journal screen for a member and a family
  /trading are not built.
- **Security, left for a decision:** TradingView sends every customer's alerts from the same few
  addresses, so someone else's alerts aimed at your server could use up the allowance your own
  alert links share with them for a minute; if a proxy is ever set for OpenAlgo, set it to leave
  the server's own address alone; the price feed's list of followed instruments (no quantities)
  can be read by any account on the server.
- **Phone:** the Pick button's layout was checked at 360 px, not at 320 px with Larger text. Four
  speed checks of the chart and Options pages failed on a busy test machine and are skipped in
  CI; they were not compared with v0.20.0 on a quiet one. Other pages of OpenAlgo's still link to
  its documentation site.
- **Not in this release:** Live automation and Protect in Live.

### Reviews
- **The server review said: publish yes,** with no order path changed. It built a release as the
  build makes one and installed it with this release's tool and with v0.20.0's, proved the
  checksum wait and the rollback, and checked that the alerts' settings file is never overwritten
  across ten starting files. Of its six small points, four are fixed (the empty backup folder
  and the missing Telegram line, the instrument limit beside a screen on a missing list, and two
  tidy-ups in the screener's price job); the other two are the two notes above on the install
  tool and the compare's strict day.
- **The phone review said: publish yes,** with no new order path. It swiped and tapped each chart
  as a thumb does (every tap pressed) and found seven small points, all fixed: the Sandbox
  Charges switch four pixels short, the editor offering the three missing lists while loading,
  the slow retry of the market hours, the Pick button covering the price, and three sets of short
  buttons carried from earlier releases.
- **The security review** found nothing serious: two middling points (a release installed without
  its checksum; auto-login's one-time codes) and four small ones, all fixed, each with a test that
  fails on the code before it.
- **A verifier then checked the fix round and the family changes, which no reviewer had read:
  publish yes.** Each of the eleven fixed points was read in the code and has its test; the server
  tests and the family's that should fail on the code before the fix do (seven cases), and all
  pass on this release (2,149
  server tests and 584 screen tests on the files touched). In the family changes it found no way
  for a member to reach a write, an order, your Upstox login or anything not shared: the server
  still decides what each member is sent, the pages only show it, and the one server change makes
  the family's internal link refuse a web page. The check of every address of the app against a
  member's sign-in passed (928 cases). Over the whole release: no order file changed, every switch
  ships off, the only code added inside OpenAlgo is a refusal and a small in-memory list, there is
  no change to any database's layout, and a sweep of every added line found no server address,
  account detail, key or name. It changed no code.

## v0.20.0 (in v0.22.0, 7 Dec 2026)

SUDARSHAN's own work on top of v0.19.0, with one round of fixes from each review; OpenAlgo stays
at 2.0.3.6. What you will notice: **option combinations on the full phone chart** (a straddle,
strangle, spread, ratio or calendar as one live line); **drag to reorder** in today's watchlist;
**India VIX in context** on the IV tab; **Select Broker lists Upstox alone**; **a sentence that
names the cause** when Upstox turns an account's segments off; and fixes on Order alerts, Broker
Configuration, Sandbox Charges and the family Portfolio. Auto-login is fixed: a phone or laptop
still on yesterday's sign-in can no longer undo the morning's login. The screener can now work
out index and option figures, and SUDARSHAN can keep a record of each day's close; both ship
switched off. The reviews found no order path changed. It includes everything in v0.19.0.
**Not published on its own: it went out inside v0.22.0 on 7 Dec 2026, before Monday 7 Dec's new
timings and the Upstox login could be checked on v0.19.0, as this note had asked. Those checks are
now first-day checks of v0.22.0.**

### What changes for you from the day you install it
- **Option combination charts.** From the Options page, a straddle, strangle, spread, ratio or
  calendar of up to four legs opens on the full phone chart as one line, its candles opening on
  the exchange's clock. It is a chart only: each leg's chip opens that leg's strike sheet.
- **Drag to reorder** in Reorder or remove: hold a row's grip at its left for a moment and drag
  it to its place. The order is saved when you let go; Move up, Move down and Remove stay.
- **The IV tab** gains a card above the smile: India VIX now, where it stands in its last year,
  and the underlying's realised volatility beside ATM IV.
- **Select Broker lists Upstox alone,** so no other broker's card can be tapped by mistake.
- **If Upstox turns an account's trading segments off,** the Auto login page, Telegram and Select
  Broker now say so and what to do, instead of pointing at the TOTP key and PIN.
- **A phone or laptop still on yesterday's sign-in can no longer undo the morning's Upstox
  login,** whichever opens first. v0.19.0's advice to sign in on the phone before the laptop is
  no longer needed.
- **Your other devices are told in SUDARSHAN's name** why the broker session ended and what to do
  next, when new broker keys are saved or a broker is forgotten.
- **Order alerts, Broker Configuration, Sandbox Charges and the family Portfolio** fit a phone and
  are easier to tap and read; Profile's Broker tab shows the logged-in broker in a clearer chip.
- **The phone chart's open interest change** shows the last session's change on a weekend, a
  holiday or before the open (it showed none), and says "since the previous session".
- **/trading:** on a typed interval such as 25 m, a study treats a bar as finished by the
  server's clock, the clock the candles open on.
- **Nothing changes in what your orders send** (Order paths, below). The install changes one
  setting in OpenAlgo's `.env` (`VALID_BROKERS`) and adds one, switched off, to the screener's.

### Option combination charts on the full phone chart
- **Three ways in,** all on the Options page: the Straddle tab's "Open on full chart"; the Chain
  tab, where pressing and holding a call or a put picks it (four at most) and "Chart together"
  opens them; and a leg's sheet, "Chart with the other side", which opens that strike's straddle.
  A tap on a strike still opens its sheet.
- **What opens from the screen:** legs of one expiry, each bought once: a straddle, a strangle or
  up to four bought legs. A spread, a ratio or a calendar opens from its address
  (`/chart?legs=...`); there is no side or ratio switch on the screen yet.
- **One line, live:** the net premium of the legs (sold legs count against it; with every leg
  sold, "Premium of the sold legs"), with its change on the day, moving with every tick of any
  leg. Candles open on the exchange's clock, read from the prices' own time stamps (the phone's
  clock only until the first price arrives).
- **"Real-time" only while every leg ticks.** A leg that goes quiet is named ("No tick from
  25,900 PE for 13s.", beside "Stale" and the age); a leg that has not ticked yet reads "Waiting
  for prices". After the close it says "Market closed" with the next open, never "Real-time". If
  the market hours cannot be read when it opens, it tries again while it stays open.
- **Studies:** the combination's VWAP since the open and an EMA 20, both off until you pick them,
  and kept on this phone once picked.
- **On its side,** the controls fold into one strip, which names a quiet leg as the upright screen
  does. On a small phone with Larger text, the chart keeps at least 12rem and the page scrolls to
  show the rest: swipe on the legs or the buttons, not on the chart.
- **Not tradable:** the screen says "Not tradable: this chart adds up the legs' prices. Trade the
  legs from their sheet." Each leg's chip opens its strike sheet on the Options page (a future's
  opens its phone chart), with the order ticket you already use.
- **The Straddle tab's own chart** now opens its candles on the exchange's clock too.

### Watchlist: drag a row to its place
- **In Reorder or remove** (List options), each row has a grip at its left. Hold it for a quarter
  of a second (a short buzz where the phone has one) and drag the row; the rows it passes step
  aside. Let go and it lands there, and the whole order is saved once. A tap on the grip moves
  nothing, and a swipe anywhere else on a row still scrolls the list.
- **Near the top or bottom of the screen,** the list scrolls only once you take the row into the
  edge, and it starts slowly. A row lifted near an edge and held still stays where it is. The
  phone review found that such a row set the list scrolling at once and was saved several places
  away; that is fixed, and on a phone on its side with Larger text a row moved one place lands one
  place away.
- **If the new order cannot be saved,** the list says "Could not save the new order" and puts the
  row back. A cancelled touch, or Escape, puts it back too.
- **Move up, Move down and Remove** work as before. With Larger text on a narrow phone, a row with
  a long name puts its buttons on a second line, so the name is never cut. /trading's watchlist
  shows the same order. Outside Reorder or remove, nothing about the list changes.

### The IV tab: India VIX in context, and the daily record's line
- **A card above the smile** shows India VIX now, from the page's own price connection, with its
  change on the day (a sign and an arrow); where it stands in its last 252 closes (percentile,
  rank, the year's low and high); and the underlying's 20-session realised volatility beside ATM
  IV. "VIX is real-time." shows only while VIX ticks; after the close it says the figure is
  today's close. On BANKNIFTY and shares the card says India VIX is NIFTY's, there as context.
- **The year's figures come from daily closes,** read at most once a day on each phone when the
  tab opens, never on a timer. Under 60 sessions nothing is placed; under 200 the count is said.
- **A line for NIFTY's and BANKNIFTY's own IV percentile** waits for SUDARSHAN's daily record
  (below). While the record is off, as it ships, it reads "SUDARSHAN's daily record is off, so
  NIFTY's own IV percentile is not kept. India VIX above stands in for it." Once the record runs,
  it counts the sessions recorded, and from 20 it gives the record's IV and where it stands.

### Signing in: auto-login, an account with its segments off, Select Broker
- **Auto-login, fixed.** When a device still on yesterday's sign-in makes its first request after
  the 03:00 rollover, SUDARSHAN ends yesterday's Upstox login and signs that device out. If that
  landed at the moment of the morning login, it could clear the new login's record, and the next
  such device then ended the login, at any time of day (v0.19.0's Still to check). That step now
  asks again whether a login was made since the rollover, and ends and clears as one step under
  the lock the login is stored under; auto-login writes its record again under the same lock if
  it was cleared. Whichever lands first, the new login keeps its record. Auto-login's times
  (08:35, then 08:45 and 08:55) and its Telegram notice are as before.
- **If Upstox turns an account's trading segments off** (it does so after 24 months with no trade,
  under SEBI's rule, or when a segment is turned off with Upstox's kill switch), Upstox refuses
  every login, automatic or by hand. Auto-login now pauses with its own sentence on the Auto login
  page and on Telegram: "Upstox reports no active trading segment on this account. This happens
  when an account has had no trade for 24 months (SEBI's rule), or when a segment was turned off
  with Upstox's kill switch. Reactivate it in the Upstox app (Trading segments, or Reactivate
  account), then save the PIN again on the Auto login page." Telegram adds "Logging in by hand is
  refused too until the account is active again." Before, it said "Upstox refused the login.
  Check the TOTP key and PIN in the Upstox app". Saving the PIN again ends the pause; until then
  a reminder comes each trading morning.
- **A login by hand from Select Broker** for such an account shows the same cause on the Upstox
  card, ending "then log in again". Every other failed login keeps "The broker login did not
  complete. Try again."
- **Select Broker lists Upstox alone.** The install sets `VALID_BROKERS` to `upstox` in OpenAlgo's
  `.env` when the line holds one of the lists OpenAlgo shipped (or is missing); a list you wrote
  yourself stays. Nothing SUDARSHAN runs uses another broker.
- **Your other devices' notice,** when new broker keys are saved or a broker is forgotten or
  switched, names SUDARSHAN, the cause and the next step, for example "SUDARSHAN ended its Upstox
  session because new Upstox keys were saved. Sign in again, then log in to Upstox to use them."
  It used to say "OpenAlgo was logged out of Upstox ...".

### Order alerts, Broker Configuration, Sandbox Charges and the family Portfolio
- **Order alerts** is headed so. Its boxes, switches, Send test and set-up link are 48 dp, a tap
  beside a box ticks it, and the Ready badge is dark green on light green (Not ready and Needs
  setup in the gold pair), readable outdoors.
- **Broker Configuration** carries the SUDARSHAN lockup and speaks as SUDARSHAN: its banners and
  hints, the Forget question and the end-session question ("OpenAlgo Desktop" keeps its name).
  Save, Forget this broker, the key boxes, the redirect box, Log in, Use automatic and the back
  link are 48 dp. A redirect hint shows only for a broker that has one.
- **Profile's Broker tab** shows the logged-in broker in the LIVE chip's colours.
- **Sandbox Charges** fits a phone with no sideways scroll: the tabs wrap, the cost report shows
  one figure a row on a narrow screen, and the plan's boxes, Save and Reset are 48 dp. Strike
  Profile, Sector Rotation and the calculator are unchanged.
- **The family Portfolio:** a portfolio shared with limited detail, past the tab row's edge, no
  longer makes the page wider than the phone or hides its bottom bar.

### The screener's index and option figures, and the day's closing record (both off)
- **Leave the screener off with this release.** A full rehearsal after this release was frozen
  found two faults, fixed in v0.21.0: every stock after the first in a run was judged on the
  first stock's moving averages, RSI and other indicators, and one screen on NIFTY 100, 200 or 500
  stopped every screen from being checked. Switch the screener, and the day's closing record, on
  from v0.21.0, following its steps.
- **The screener** (still off) can now work out index and option figures in its live checks and
  in the replay check: relative strength against NIFTY 50 or NIFTY BANK, PCR, max pain, ATM IV,
  IV change, the ATM straddle and India VIX. Until now such lines always said "Not checked". It
  follows the index and the option strikes a line needs inside its instrument limit; a screen that
  would pass the limit is refused when you save it, with the count.
- **Also in the screener:** a busy screen's After entry tab says today's entries are measured
  after 16:15, instead of "try again in a minute"; opening its Dashboard no longer holds up its
  other work; a past run's list under History shows long names whole.
- **The day's closing record** (`SUDARSHAN_SCREENER_RECORD`, off). Once on, SUDARSHAN keeps, for
  NIFTY and BANKNIFTY, the ATM IV of the monthly expiry and of the nearest one, the ATM straddle,
  and PCR and max pain of the 21 strikes nearest the money, five minutes before the cash close
  (15:25), with India VIX's close; and the open interest of the futures and options the screener
  follows, five minutes after the F&O close (15:50 from 7 Dec). That open interest is the last
  figure Upstox's feed delivered, not the exchange's published one. An instant the service was
  not running at stays empty, and its health says so; a holiday writes nothing. It keeps 600 days
  of IV and the newest 120 sessions of open interest.
- **What the record feeds:** after one recorded session, "OI since yesterday's close" and the Long
  build-up, Short build-up and Short covering presets work; IV rank, IV percentile, India VIX rank
  and the IV extremes preset need 20 sessions and say how many are recorded so far. On the IV
  tab, the line above counts them.
- **While it runs,** from 15:10 to a minute after the open interest instant, the screener follows
  about 100 more instruments at the feed, inside its share of the feed. Its writes no longer hold
  up the screener's other work, and if the screens' limit is ever raised so high that some of the
  record's instruments do not fit, its journal and health say which, and by how much to lower the
  limit.

### What the install does this time
- **The install tool is the one v0.15.0 brought,** as since v0.16.0. No new service, timer, nginx
  change or package: `requirements-nginx.txt`, `sudarshan/requirements.txt` and the screens'
  packages are unchanged.
- **One setting changes in OpenAlgo's `.env`:** `VALID_BROKERS` becomes `upstox` (above). The
  deploy log says "settings: set VALID_BROKERS='upstox' in place of a default an earlier release
  shipped", or "settings: added VALID_BROKERS='upstox'" if the line was missing. "settings:
  VALID_BROKERS left alone: the owner chose its value" means a list of yours, or one older than
  8 Oct 2026, stays, and Select Broker keeps every broker in it: tell the next work session.
- **One setting is added to the screener's own file,** `/etc/sudarshan/screener.env`: "settings:
  added SUDARSHAN_SCREENER_RECORD='off'". A value already there stays.
- **The screener's database gets step 7** from `migrate_all.py`: the record's columns and an index,
  with nothing in it changed. If the screener was never switched on, the log says "[SKIP] no file:
  the screener has not been switched on; its service makes the file"; otherwise "[OK] step 7: the
  day's closing record ...". No other migration is new.
- **Rehearsed** (server review): on a set built as v0.19.0 leaves your server, with a screener file
  written and filled by v0.19.0's code, the new migration changed only that file and kept every
  row, and a second run found it up to date. The fix round added the index to the same step and
  tested it on a filled copy.
- **If the install rolls back,** it puts back the code, the screens, `.env` (so `VALID_BROKERS`
  too) and the copies of the databases it took before the migrations, the screener's file
  included. Going back to v0.19.0 by hand without those copies leaves the screener off with its
  sentence and the file untouched, until v0.20.0 is installed again.

### Order paths
- **No order code changed** from v0.19.0: place, modify, cancel, smart orders, Exit and Exit all,
  the risk layer, the one-exit-at-a-time guard, the scalping closes, the strategy module and the
  Upstox order files. The phone's order ticket sends the same requests (53 recorded cases).
- **The combination chart is a new way in, not an order path:** a leg's chip opens the Options
  page's strike sheet, and Buy or Sell there opens the order ticket you already use. The phone
  review placed one through it in a test browser and caught the same request as from the Options
  page. One Analyze-mode Buy that way is in the checks below.
- **The auto-login fix and the account's sentence** touch signing in only. Upstox's token exchange
  now tells one refusal apart; nothing else in the Upstox files changed.

### What ships switched off, and how you would switch each on
Nothing below changes anything until you switch it on, and none of it is promised for a date.
- **The day's closing record** (`SUDARSHAN_SCREENER_RECORD`). Leave it off: a later release turns
  it on, with the change its IV rank needs (today's ATM IV taken from the monthly expiry the
  record keeps, so like is ranked with like). It also runs whenever the screener is on. To switch
  it on by hand: `SUDARSHAN_SCREENER_RECORD='on'` in `/etc/sudarshan/screener.env`, then `sudo
  systemctl restart sudarshan-screener`, and tell the next work session; its checks are not in
  these notes.
- **The screener** (`SUDARSHAN_SCREENER`): v0.6.0's notes give the steps. With it on, the index and
  option lines above work and the record is kept.
- **Watchlists v2** (`SUDARSHAN_WATCHLISTS_V2`): this release adds the drag in its edit mode, OI
  change and the 52-week high and low in its rows (read once a day for each row), and All lists
  asking you to pick favourites until one is pinned. A later release switches it on after you say
  so.
- **Market alerts, the TRINETRA view, charts across devices, a reversal judged on fills and the
  family view:** unchanged; v0.18.0's and v0.16.0's notes give the steps.

### What you must do
- **Publish it on Tuesday 8 Dec or later,** once v0.19.0 has run Monday 7 Dec's new timings with
  no fault (from that day the F&O close is 15:45, auto-login's market hours end then, and order
  alerts stay connected until 16:05) and About shows v0.19.0.
- **Publish it from 15:30.** The deploy tool still installs only after 16:00 on a trading day, and
  a build takes about 40 minutes (v0.18.0's and v0.19.0's did), so a release published from 15:30
  installs after 16:05, once order alerts have closed for the day. Published on Tuesday,
  **Wednesday 9 Dec is its first trading day.**
- **Your Upstox login must be working first:** the auto-login's Telegram notice that morning says
  ok. If it says auto-login failed or is paused, put that right first (its sentence says how) and
  publish only after a notice says ok.
- **Nothing on the server.** The two settings above are written by the install.

### Checks after the install
Orders in analyzer mode only; each goes to the Sandbox once.
1. **First morning** (08:35): the auto-login's Telegram notice says ok. Open SUDARSHAN on the
   phone, then on the laptop, each still on yesterday's sign-in: each asks for the password, and
   after signing in no Upstox login is asked for. After 09:15 prices read "Real-time". Security,
   Active sessions lists "SUDARSHAN auto-login (Upstox TOTP)". Optional, on the server:
   `sudo journalctl -u sudarshan-autologin --since today` ends with "finished: ok".
2. **The install:** its log shows `VALID_BROKERS` set (or added) and the screener step "[SKIP] no
   file" (or "[OK] step 7"); Select Broker shows the Upstox card alone. Optional, on the server:
   `curl -s localhost:5584/health` shows the screener not enabled, the record "off" and its store
   "closed", and the feed holds no instruments for the screener.
3. **Combination chart,** in market hours: Options, NIFTY, Straddle tab, "Open on full chart". The
   line equals call plus put in the Upstox app at one moment; "Real-time" while both legs tick; a
   candle opens on the minute. Turn VWAP and EMA 20 on, close and reopen the app: still on. On
   the Chain tab, press and hold a call and a put, then "Chart together"; on a leg's sheet, "CE:
   chart, alert, depth", then "Chart with the other side". Held on its side, a leg that stops
   ticking (a far strike) is named in the strip. With Larger text and four legs the chart keeps a
   readable height and the page scrolls. After 15:30: "Market closed" with the next open, never
   "Real-time".
4. **Analyze mode only:** on a combination chart, tap a leg's chip, then Buy on its strike sheet,
   and place one order through the ticket. It shows in the sandbox order book, and nothing reaches
   Upstox.
5. **Watchlist,** Reorder or remove: drag a row two or three places from the middle of the screen,
   tap Done and reload: the order holds, and /trading's watchlist shows it. Scroll so that a row
   sits right under the app bar, hold its grip still for a second and let go: nothing moves and
   nothing is saved; the same with the last row above the bottom bar. Drag a row from the middle
   to the bottom edge and hold: the list scrolls, slowly at first, and the row lands where you let
   go. On its side with Larger text, drag a row one place down: it lands one place down. A swipe
   on a row's name scrolls the list.
6. **IV tab on NIFTY,** in market hours: India VIX and its change (a sign and an arrow) equal the
   Upstox app's; "VIX is real-time." only while it ticks; the year's low and high against a
   one-year India VIX chart; the record's line says the record is off. On BANKNIFTY the card says
   India VIX is there as context.
7. **Phone chart** of a NIFTY option before the next open: the open interest change equals the
   last session's in the Upstox app, not 0.
8. **Pages, outside market hours:** Order alerts is headed so, a tap beside a box ticks it, and
   Send test reaches Telegram. Broker Configuration carries the lockup and the Upstox line ends
   with SUDARSHAN; a tap near the edge of a key box, of Forget this broker (then Cancel) and of the
   back link works. Never confirm Save or Forget for Upstox. Profile's Broker tab names Upstox in a
   green chip. Sandbox Charges in Analyze mode: no sideways scroll, and your plan (F&O Options
   Rs 30 per executed order, from v0.19.0) is still there.
9. **/trading on the laptop at 1366 px:** the toolbar row fits.

### What is refused now that used to be accepted
- **A login to any broker but Upstox:** Select Broker no longer offers one (`VALID_BROKERS`).
- **In the screener (off):** a screen whose index or option lines take it past its instrument
  limit, when it is saved, resumed or edited.
- Nothing else that worked before is refused.

### Still to check, or not modelled
- **Nothing in this release has run on your server.** The combination chart, the drag and the IV
  card were checked in a test browser with simulated prices and emulated touch, not on a phone.
- **Not seen in a live session yet:** that Upstox's quote frames carry each option leg's running
  volume (only the combination VWAP's forming point uses it); that a combination's four legs stay
  inside the screens' shared price connection with the Options page closed; one history read
  returning a year of India VIX closes, and India VIX's frame carrying the previous close; Upstox's
  daily candles carrying open interest (the phone chart's change); the feed's IV unit; for the
  record, the last open interest frame against the exchange's published figure, whether India
  VIX's ticks end at 15:30, and whether the contract list's month-end expiry is the monthly
  contract in December and January.
- **Watchlists v2's first Save order straight after a drag** can be lost with Larger text and
  Compact rows (phone review L5; a tap a second later saves). It depends on timing and was seen
  only in a test browser; v2 ships off.
- **The combination chart's candles** read the market hours once when it opens: if that read
  fails, the words come back with the retry, but no candle opens on the minute without a tick
  until the chart is opened again. The retry also waits for the shared calendar's own 5-minute
  pause after a failure.
- **Broker Configuration's two questions** (End session and save, Sign out and forget) have 36 px
  buttons.
- **A login by hand from Select Broker** still records its session after its token, as OpenAlgo
  writes it; this release narrows that window without closing it. Auto-login is not affected.
- **IV rank compares unlike expiries** until the change above: the record keeps the monthly
  expiry's ATM IV, while the screener's live ATM IV is the nearest expiry's. Nothing is ranked
  before 20 recorded sessions, and the record ships off.
- **`VALID_BROKERS`** replaces OpenAlgo's lists from 8 Oct 2026 on; an older list is left alone
  (the log line above).
- **The record's other small reads** still wait on the screener's loop, up to about 40 ms.
- **OpenAlgo's Upstox token exchange** sets no time limit of its own.
- **A screener file stepped to 7 by a test build** before the fix round lacks the index; there is
  none on your server.
- **Two records of each logout** are still kept (decision D6); moving SUDARSHAN's onto OpenAlgo's
  waits for a later release.
- **From v0.19.0, not fixed yet:** Select Broker's 32 px buttons, its Active badge's contrast and
  Documentation opening OpenAlgo's site; Strike Profile and Sector Rotation laid out for a wide
  screen; /trading's toolbar scrolls at 1280 px; Sandbox Charges' "Charge sandbox trades" switch is
  44 x 24 (its words toggle it); the portfolio value chart has no browser check, the mark sits over
  the drawdown pane's corner, and the equity chart's first date can be cut at the left edge.
- **Not in this release:** Live automation and Protect in Live.

### Reviews
- **The server review said: publish yes.** No order path changed, and family privacy holds: the
  record's new route refuses a family viewer. It checked the auto-login fix under each of the
  three ways the app runs, with a probe of its own for two stale sign-ins around auto-login, and
  rehearsed the upgrade from a set shaped as v0.19.0 leaves it, twice, with the rollback. Its
  three small points were all about the record, which ships off: its writes held the screener's
  other work up to a third of a second once a day; its instruments could be cut in silence if the
  screens' limit were raised; and its health said "off" without the reason. All three are fixed.
- **The phone review said: publish yes,** with no new order path: a leg's chip opens the existing
  strike sheet, and the order it sent matched one from the Options page. Its middle point was the
  drag: a row held near the top or bottom of the screen set the list scrolling at once and was
  saved where it landed, and on its side with Larger text a one-place move landed three places
  away (fixed). Of its seven small points, six are fixed: the combination chart's height on a
  small phone, its strip on its side not naming a quiet leg, Broker Configuration's small
  targets, the OpenAlgo notice on other devices, two phone checks that assumed normal text, and
  the combination chart's check that gave it no market hours (the screen now reads them again
  after a failure). The seventh, Watchlists v2's first Save after a drag, waits for v2.
- **Two fix rounds** fixed those ten points and added the two field items, the sentence for an
  account with its segments off (both logins) and `VALID_BROKERS`, each with tests that fail on
  the code before the fix. Both rounds' CI runs passed all nine jobs; in each, the phone checks'
  job ran a second time after the machine's package mirror failed while installing the browser,
  before any check ran.
- **A verifier then checked both fix rounds: publish yes.** All twelve items are closed, each
  checked with a test or a run of its own: the new tests that should fail on the code before the
  fix do (25 server cases and 10 screen cases), the guards and controls pass on both, and all pass
  on this release. No order path changed: the rounds touch no order file and add no order call,
  and the ticket's golden test passes 53 of 53. It probed what the drag's tests did not cover, a
  row held still at the bottom of the screen: nothing scrolled, and taken toward the edge the list
  scrolled slowly at first. It ran every phone check once as CI does: 194 passed, 4 skipped and 2
  failed, both while its machine was busy, with the page still loading after 5 seconds; that file
  then passed 14 of 14 alone. The changed and new checks passed with Larger text and Compact rows
  (26 of 26) and with international grouping, where one waited past 5 seconds for a sheet that
  opened just after and then passed 8 of 8, twice. The STATUS row both rounds wrote to holds both
  notes whole. Its one small point is for the next release: some code comments and status notes
  are worded more specifically than this repository's rules ask, and will be reworded.

## v0.19.0 (1 Dec 2026)

The catch-up with OpenAlgo 2.0.3.6, its release of 26 Nov 2026 (v0.18.0 carried 2.0.2.8), and one
round of fixes on top. What you will notice: **sandbox fills now pay brokerage and statutory
charges**, on by default, with one setting for you to make; **signing in is stricter**: an Upstox
login in the browser completes only if SUDARSHAN started it, and a password reset works once and
lapses; **open screens reconnect for a moment** whenever the Upstox login changes, at 08:35 for
example; **new pages**: Order alerts, Broker Configuration, a rebuilt Select Broker, Sandbox
Charges with its calculator, Strike Profile and Sector Rotation; and **the Journal's and a
portfolio tab's charts** are drawn by the new chart engine, every chart with SUDARSHAN's mark.
Auto-login works as before, with one fix. The reviews found SUDARSHAN's own order code unchanged;
two OpenAlgo changes reach order paths, and both were checked neutral for you (below). It includes
everything in v0.18.0. **Publish it on Tuesday 1 Dec from 15:30, once v0.18.0's first session has
ended with no fault: it installs after 16:00, and Wednesday 2 Dec is its first trading day.**

### What changes for you from the day you install it
- **Analyze mode now pays charges.** Every sandbox fill pays brokerage and statutory charges, taken
  from the sandbox's available balance; P&L stays before charges. The one setting to make is below.
- **A manual Upstox login starts from Select Broker** (Login with Upstox). A saved Upstox sign-in
  link, an old tab or a login left for more than ten minutes no longer completes: start it again
  from the page.
- **A password reset works once,** within 15 minutes for a reset by TOTP and an hour for one by
  email. A reset started before the install has to be started again.
- **A logout or a password change on the laptop signs the phone out** at its next tap, and a copied
  sign-in that never reached the Upstox login stops working after a logout.
- **At 08:35, and whenever you log in to Upstox by hand or log out,** open screens show
  "Reconnecting" for a moment and come back by themselves: OpenAlgo now closes every screen's price
  connection when the Upstox login changes. Before the open nothing is lost; in market hours a fill
  in that moment is still told on Telegram, a moment later.
- **Order alerts** is a new page in the profile menu (`/alerts`). Your market alerts stay under
  Alerts (`/market-alerts`).
- **The Journal's equity chart and a portfolio tab's value chart** hold still under the thumb, and
  every chart carries SUDARSHAN's corner mark, which opens nothing when tapped.
- **New pages from OpenAlgo:** Strike Profile, Sector Rotation, Sandbox Charges and its brokerage
  calculator, Broker Configuration, a rebuilt Select Broker and a Broker tab on Profile. Most are
  laid out for a wide screen (Still to check).
- **/trading:** Pivot Points and Elliott waves, redrawn icons, and any minute interval you type
  (25 m, say), its candles opening from the session open on the server's clock.
- **Nothing changes in what your orders send** (Order paths, below), and no setting changes on the
  server.

### Sandbox (Analyze mode): brokerage and statutory charges
- **Every sandbox fill pays charges:** brokerage on the plan set on the Sandbox Charges page
  (`/sandbox/commissions`), and the statutory ones (STT or CTT, exchange charges, SEBI fee, stamp
  duty and GST), rounded as a contract note is.
- **They come out of the available balance** as each order fills. So in Analyze mode "available"
  is no longer capital plus P&L less margin, and it can go below zero: the order has filled, and
  the charge is owed.
- **P&L stays before charges** everywhere. No SUDARSHAN figure includes them: the risk layer's daily
  figure, Goals and the Journal read P&L before charges, as before, and the Journal keeps its own
  estimate of each sandbox trip's charges. The charges have their own totals on the Sandbox Charges
  page, with a report by segment and by trade. Trades made before the install are not charged.
- **Charges are on after the install, and the default plan is not yours.** The defaults: Rs 20 for
  each executed options order, and for futures, intraday and delivery the lower of Rs 20 or 0.03%,
  0.1% and 2.5% of the trade value. The Journal prices the same trips at your Upstox Plus plan,
  Rs 30 for each executed order.
- **Decided default (D1): keep the charges on, and set options brokerage to Rs 30.** On the Sandbox
  Charges page, in Brokerage plan, type 30 under "Per executed order" on the F&O Options row, then
  tap Save charges. It applies from the next trade. Change another segment only if you trade it in
  Analyze mode, to what your Upstox plan charges there.
- **Measured** (server review, one NIFTY option round trip: 1 lot of 65 bought at 100 and sold at
  110, intraday, Rs 650 gross): the default plan charges Rs 63.95; with options brokerage at Rs 30,
  Rs 87.55; the Journal's estimate for the same trip is Rs 87.48 (a contract note rounds STT and
  stamp duty to the rupee, the Journal to the paisa).
- **To switch them off,** turn off "Charge sandbox trades" on the same page; sandbox results then
  look better than the same trades would in Live. The page's Reset to defaults, and a reset of the
  sandbox on Sandbox Config, put the default plan back and switch charges on.
- **A brokerage calculator** is at `/sandbox/calculator`.

### Signing in: Upstox, passwords and auto-login
- **An Upstox login in the browser completes only if SUDARSHAN started it:** from Select Broker,
  once, within ten minutes. An answer no login started is refused before Upstox's code is used:
  "This broker login was not started from SUDARSHAN, or it took longer than 10 minutes. Start the
  broker login again from this page." Upstox postbacks stay refused, as since v0.5.2.
- **A password reset works once and lapses:** 15 minutes by TOTP, an hour by email.
- **A logout, a password change and a reset end your other devices' sign-ins.** Each is recorded
  twice in this release (SUDARSHAN's record and OpenAlgo's), and either record signs a device out. A
  logout also ends the Upstox login; a password change and a reset leave it in place, as before.
- **Auto-login works as before:** 08:35, then 08:45 and 08:55 if needed, and its Telegram notice. It
  now stores the token through OpenAlgo's new login commit. **Fixed:** a phone that opened
  SUDARSHAN with yesterday's sign-in at the moment of the morning login could undo the new Upstox
  login while Telegram said it had worked; auto-login now records its login before it stores the
  token. A rarer case of the same kind remains (Still to check).
- **When the Upstox login changes, open screens reconnect** (above). SUDARSHAN's alerts service
  connects again within about 2 seconds and reads the order book again, so a fill in that moment is
  still told.

### Broker Configuration and Select Broker
- **Select Broker** (`/broker`) is OpenAlgo's rebuilt page: a card per broker with Login with
  Upstox (Open Dashboard while its session is open), Configure and Edit keys. It fits a phone, with
  Sign out always in view, and its messages say SUDARSHAN.
- **Broker Configuration** (`/broker/config`) keeps keys for each broker, with one broker logged in
  at a time. Your Upstox keys are in the server's `.env` and stay there (decision D5): auto-login
  reads them there, and the page writes new Upstox keys into `.env` when you save them.
- **"End session and save"** is asked when you save new keys for Upstox while logged in to it. It
  writes the new keys and ends the Upstox session at once, on every device (this browser stays
  signed in); strategy exits wait for the next Upstox login, which uses the new keys. Use it only
  outside market hours, with keys Upstox has issued to you.
- **"Sign out and forget"** is asked under Forget this broker. While the Upstox keys are in `.env`,
  the server refuses it for Upstox ("Your Upstox keys are in the .env file. Remove the broker lines
  there to forget them.") and nothing ends. Never use it for Upstox all the same.
- **Both questions ignore taps for half a second after they open,** so a double tap on Save cannot
  confirm by accident.

### Order alerts, charts and the rest of OpenAlgo 2.0.3.6
- **Order alerts** (profile menu, `/alerts`): where SUDARSHAN tells you about your orders
  (Telegram, WhatsApp, Slack, Discord) and which orders each channel hears. Telegram stays on for
  every order, as before, and a refused exit ("nothing was sent") is still told there.
- **The Journal's equity chart and a portfolio tab's value chart** moved to the new chart engine, as
  OpenAlgo dropped the old one. A thumb that lands on them while you scroll moves nothing, one day
  shows as a dot, a few days spread across the card, and the Journal's two panes are named Equity
  and Drawdown, the drawdown with its own scale.
- **Every chart carries SUDARSHAN's corner mark,** and a tap on it opens nothing (OpenAlgo's mark
  opened its website). Three small OpenAlgo charts carry no mark at all, as decided: the backtest
  panel, the health monitor's tiles and the chart test page.
- **The P&L Tracker, Straddle and IV charts** use OpenAlgo's new chart code; the P&L Tracker keeps
  its live MTM, and the straddle pages keep every P&L figure signed.
- **Also from OpenAlgo:** the Strike Profile (GEX and DEX by strike and expiry) and Sector Rotation
  tools; OpenScript studies read any minute timeframe, and intraday reads start at the session open
  (such studies redraw); the Latency Monitor shows orders apart from data calls; /trading's
  watchlist shows the price change; scheduled Flow workflows keep running when the database is
  busy; holidays you added yourself are kept by upgrades. Freeze limits are unchanged (NIFTY 1800,
  BANKNIFTY 900, FINNIFTY 1800, MIDCPNIFTY 2800, NIFTYNXT50 600, or your own values).
- **Upstox's live feed keeps SUDARSHAN's own adapter** (OpenAlgo's rewrite is not taken); a feed
  mode whose instruments have all moved no longer counts against Upstox's limit per connection.
- **The rest** is in OpenAlgo's own changelog, `docs/CHANGELOG.md` in the repository, entries
  2.0.2.9 to 2.0.3.6. Five OpenAlgo changes after 2.0.3.6 are not taken; none is a security fix or
  touches Upstox.

### What the install does this time
- **The install tool is the one v0.15.0 brought,** as for v0.16.0 to v0.18.0. No new timer, service,
  nginx change or setting; your `.env` is left as it is.
- **Python packages,** from `requirements-nginx.txt`, which the install uses (`sudarshan/
  requirements.txt` is unchanged): the openalgo SDK 2.0.5 to 2.4.1, openscript 0.8.1 to 0.9.0,
  litellm 1.104.0 to 1.110.1, mcp 1.28.1 to 1.30.0, pydantic 2.13.4 to 2.14.3 (pydantic-core
  2.46.4 to 2.50.4), dnspython 2.9.0 to 2.9.2, joserfc 1.7.4 to 1.7.7, tornado 6.6 to 6.6.1 and
  setuptools 83.0.0 to 84.1.0; new: aiohttp 3.14.5 and soupsieve 4.1. Kept: fpdf2 2.9.0, fonttools
  4.63.0, Pillow 13.0.0, gunicorn below 26 and eventlet 0.41.2. CI installs the same pins on a Linux
  machine with your server's kind of processor.
- **The screens are built with** openalgo-charts 2.7.5 (was 2.6.4) and openalgo-script 0.9.0 (was
  0.8.1); lightweight-charts is gone.
- **New migrations,** run by the install as always: `migrate_muhurat_2026.py` (NCO's Muhurat row),
  `migrate_broker_keys.py` (saved broker keys, sign-out records, broker logins under way),
  `migrate_alert_channels.py` (Order alerts), `migrate_password_reset_grants.py` (single-use
  resets) and `migrate_sandbox_charges.py` (ten charge columns, and 21 settings with charges on).
  The last three are required: if one fails, the install rolls back. Changed:
  `migrate_strategy_module.py` adds a run's broker account (left empty for Upstox), and
  `migrate_market_holidays.py` is OpenAlgo's rewrite, which keeps the holidays you added.
- **Rehearsed on a copy built as your server is** (server review): v0.18.0's code made and migrated
  the databases (40 of 40) and filled them as you use them; the new migrations ran twice (45 of 45
  each time) and kept your holidays, freeze limits, sessions, logout record and sandbox funds; the
  new release then ran with a simulated Upstox.
- **If the install rolls back,** it puts back the code, the screens and the copies of the databases
  it took first. The rehearsal also ran v0.18.0's code on the migrated databases themselves: it read
  and wrote them (9 of 9 checks), and its own auto-login completed.

### Order paths
- **SUDARSHAN's own order code is unchanged** from v0.18.0: place, modify, cancel, smart orders,
  Exit and Exit all, the risk layer, the one-exit-at-a-time guard, the scalping closes and the
  Upstox order files (a few comment lines aside). The phone's order ticket sends the same requests
  (53 recorded cases).
- **The strategy module now records the broker a Live run trades on** (OpenAlgo's broker binding).
  SUDARSHAN logs in to Upstox only, so a run's orders and exits go as before; they would be
  refused, with a sentence and the run kept managed, only while OpenAlgo was logged in to another
  broker. A run open across the install keeps Upstox.
- **Upstox GTT orders with a MARKET leg** take their market protection from OpenAlgo's revised table
  (`utils/mpp_slab.py`). Checked: the same protection in all 66 cases of option, future, share and
  index. Only a share whose symbol ends in CE or PE, when the contract list does not name it, is now
  read as a share instead of an option, which is right.
- **The order ticket's one change** (OpenAlgo's) applies only to /trading's chart, which passes its
  own route.

### What ships switched off
Unchanged from v0.18.0: Watchlists v2, market alerts (with Time alerts), the screener, the TRINETRA
view, charts across devices, a reversal judged on fills and the family view. v0.18.0's and
v0.16.0's notes give the steps.

### What you must do
- **Publish it on Tuesday 1 Dec, from 15:30, once v0.18.0's first session has ended,** and only if
  About shows v0.18.0 and Tuesday showed no fault. It installs after 16:00 (within about ten minutes
  of 16:00, or of its build finishing if published later), and **Wednesday 2 Dec is its first
  trading day.**
- **If Tuesday is missed, publish by Wednesday 2 Dec at the latest.** The F&O close moves to 15:45
  on Monday 7 Dec, and this release should have two sessions before that. Otherwise publish from
  Tuesday 8 Dec, not on Thursday 3 or Friday 4 Dec.
- **Wednesday 2 Dec, from 08:35, the first-morning check:** the auto-login's Telegram notice
  arrives, and signing in on the phone with the password goes straight to the dashboard. Do that
  sign-in soon after the notice, before opening SUDARSHAN on the laptop (Still to check). If the
  notice says it failed, or the phone asks for the Upstox login, log in by hand from Select Broker
  (Login with Upstox) before 09:15, never from a saved Upstox link, and tell the next work session.
- **Once, on the Sandbox Charges page:** 30 under "Per executed order" on the F&O Options row, then
  Save charges (D1).
- **Nothing on the server.** No setting is added or changed.

### Checks after the install
Orders in analyzer mode only; each goes to the Sandbox once.
1. **First morning** (above), and: the Auto login page shows the 08:35 run ok; open screens may show
   "Reconnecting" for a moment then; after 09:15 prices read "Real-time" on the phone and on
   /trading. Optional, on the server: `sudo journalctl -u sudarshan-autologin --since today` shows
   "OpenAlgo stored the new Upstox login" and ends with "finished: ok (ok)".
2. **Once, after the close, signing in and out:** log out on the laptop: the phone is signed out
   at its next tap, and the Upstox login ends with the logout. On the phone, sign in with the
   password and open Select Broker: no sideways scroll, Sign out in view; tap Login with Upstox:
   it completes and comes back to the Dashboard. Then sign in on the laptop and change the
   password: the phone is signed out again at its next tap, and the Upstox login stays.
3. **Order alerts:** Telegram shows Ready, and Send test reaches Telegram. One Analyze-mode order
   from the phone raises its Telegram alert, and so does a refused exit ("nothing was sent").
4. **Sandbox Charges,** after setting the plan: one Analyze-mode NIFTY option round trip shows its
   charges in the page's report, and its Journal trip shows about the same charges.
5. **Charts on the phone:** in Journal, Analytics, put a thumb on the equity chart and drag up: the
   line and its scale stay; Today (or Month on the 1st) shows a dot; Equity and Drawdown are named,
   and SUDARSHAN's mark is in the corner. A portfolio tab's value chart stays the same under the
   same drag. P&L Tracker, Straddle and IV Chart: SUDARSHAN's mark, a tap on it opens nothing, and
   the straddle's P&L figures are signed.
6. **Data pages:** Holidays keeps the holidays you added; Freeze limits shows NIFTY 1800, BANKNIFTY
   900, FINNIFTY 1800, MIDCPNIFTY 2800 and NIFTYNXT50 600 (or your own values).
7. **One Analyze-mode session** through place, modify, cancel, smart orders, Exit and Exit all,
   scalping Close and Close all, a strategy batch run and a signal run, GTT, and the kill switch on,
   exit and off. On the phone, held on its side, cancel one open sandbox order from the wide Order
   Book: it asks, sends once and shows "Cancel sent". Upright, Repeat a cancelled order: the ticket
   opens with its figures; place it once. Turn Protect on for one sandbox position and off again:
   one change each time.
8. **/trading on the laptop, in Analyze mode:** pick 25 m: candles open at 09:15, 09:40, 10:05 and
   on; "Real-time" shows only while ticks arrive; the toolbar fits a 1366 px screen.
9. **Profile:** Display still offers Larger text, Compact rows and grouping; the Broker tab names
   Upstox as logged in.
10. **First Live session:** read only; compare positions, orders and funds with the Upstox app.

### What is refused now that used to be accepted
- **An Upstox login in the browser that SUDARSHAN did not start:** a saved Upstox link, an old tab,
  a login left for more than ten minutes or one already used (the sentence above).
- **A password reset** used a second time, or after 15 minutes (TOTP) or an hour (email), and one
  started before the install.
- **A copy of a sign-in cookie** that never reached the Upstox login, after a logout; and such a
  sign-in, at the 03:00 rollover.
- **Forgetting Upstox's keys** on Broker Configuration while they are in `.env` (a new page).
- **A Live strategy run's orders while OpenAlgo is logged in to another broker,** and a login to
  another broker while a Live run is open; neither happens while you trade on Upstox alone.
- Nothing else that worked before is refused. A downgrade by hand to v0.18.0 is not refused either:
  v0.18.0's code ran on the migrated databases in the rehearsal.

### Still to check, or not modelled
- **Nothing in this release has run on your server.** Auto-login with your real TOTP key was
  rehearsed against a simulated Upstox only: Wednesday's first-morning check is its first real run.
- **A rarer morning case remains** (verifier, V1). If the phone opens SUDARSHAN with yesterday's
  sign-in within milliseconds of the morning login, the new Upstox login can be left without its
  login record. The 08:45 and 08:55 runs then skip it (it works), and the next device still on
  yesterday's sign-in, the laptop say, ends it, at any time of the day. A sign-in on any device
  after 08:35 closes it, which is why the first-morning check signs in on the phone first. The next
  release fixes it at its cause.
- **A narrower case of the same kind** (fix round): a request on yesterday's sign-in whose check
  lands just before auto-login's record and whose ending lands just after its token still ends the
  new login. And a manual Upstox login from Select Broker records its session after the token, as
  OpenAlgo writes it, so it keeps the window auto-login had.
- **The chart engine's own browser checks** (14, in the openalgo-charts repository) were not run.
  /trading and the phone chart are covered by SUDARSHAN's tests and phone checks.
- **Two records of each logout** are kept for this release (decision D6); the next release moves
  SUDARSHAN's onto OpenAlgo's.
- **From the phone review, not fixed yet:** Order alerts' boxes for each kind of order are 16 px,
  and the page is headed "Alerts", like market alerts (L2); Strike Profile, Sector Rotation and the
  Sandbox Charges pages are laid out for a wide screen, and Strike Profile's Auto refresh, off
  unless you turn it on, reads prices every 60 s (L5); Broker Configuration does not carry
  SUDARSHAN's name, and its broker banners say OpenAlgo (L6); the Broker tab's "logged in" badge is
  white on green, hard to read in sunlight (L7); /trading's toolbar fits a 1366 px screen with 9 px
  to spare in Analyze mode, and scrolls at 1280 px (L8); on a derived interval such as 25 m, a
  study's higher-timeframe value is taken as final by the browser's clock (L9). Also on Select
  Broker: 32 px buttons, the Active badge's contrast, and Documentation opening OpenAlgo's site.
- **The charts' fix:** the portfolio value chart is checked by unit tests, not in a browser; the
  mark sits over the drawdown pane's lower left; the equity chart's first date can be cut at the
  left edge.
- **The check that every chart carries the mark** catches a chart made with options but no mark,
  not one made with no options at all (verifier, V2). Every chart today carries it.
- **Not taken from OpenAlgo:** its changes to the Upstox adapter (a decision for later), and the
  five changes after 2.0.3.6.
- **Not in this release:** Live automation and Protect in Live.

### Reviews
- **The server review said: publish yes.** Family privacy holds: every new OpenAlgo route is
  classified and refuses a family viewer, and `/alerts` shows a family phone nothing. It marked
  order paths as changed for the two OpenAlgo changes above, both checked neutral; SUDARSHAN's own
  order code is unchanged. It rehearsed the upgrade on databases built by v0.18.0, with a simulated
  Upstox: migrations, auto-login, two devices, a logout, a manual login and the rollback. Its five
  small points: auto-login stored its token before its login record (fixed); the sandbox's default
  plan differs from the Journal's (decision D1); the GTT protection table (neutral, above); screens
  reconnect at each login change (above); and about 1,100 OpenAlgo tests for the parts SUDARSHAN
  shares ran in no CI job (now one does).
- **The phone review said: publish yes,** with no new order path: the ticket sends the same 53
  recorded requests. Its middle point: the Journal's and a portfolio tab's charts slid under the
  thumb, drew nothing for one day and crowded a few days into a corner (fixed). Of its ten small
  points the fix round fixed four: Select Broker's sideways scroll and words (L1), Broker
  Configuration's two questions taking a tap in their first half second (L3), OpenAlgo's mark and
  link on its charts (L4), and a phone check that measured before the fonts arrived (L10). The rest
  are under Still to check.
- **The fix round** fixed those seven points, each with a test that fails on the old code, and
  added a CI job that runs 1,100 OpenAlgo tests for sign-in, sessions, order alerts and sandbox
  charges. All nine CI jobs passed.
- **A verifier then checked the fix round: publish yes.** All seven are closed, each checked with a
  test or a run of its own. No order path changed: the round touches no order file, and the
  ticket's golden test passes 53 of 53. It ran the phone checks as CI does: 153 passed, 4 skipped
  and none failed; the changed and new ones passed again with Larger text and Compact rows, and
  with international grouping (32 of 32 each). The new CI job runs all 33 files on its list (1,100
  tests) and fails when one of them fails. It found three points, none on an order path. The
  middle one was fixed before this release was published: OpenAlgo closes every screen's price
  connection at a login change, the browser reports that close as a clean one, and the app's
  shared price connection came back only after an unclean one, so a screen left open across 08:35
  would have stayed on "Reconnecting" until reloaded. It now connects again after such a close,
  and a test that fails on the old code proves it. The two small points go to the next release:
  the rarer morning case under Still to check, proved with a probe (a request on yesterday's
  sign-in cleared the morning login's record just after its token, and the next such request ended
  the login; the order before the fix kept the record), and the gap in the check that every chart
  carries the mark.

## v0.18.0 (30 Nov 2026)

Four groups of changes, and none of them sends an order of a new kind. **Upstox's read-only
token:** when Upstox stops accepting it, the screen you are on, and the night's corporate-actions
read, now say so, instead of saying the rest of the Upstox tab is fine. **Small fixes you
meet at once:** Repeat's warning for a passed stop has its own words in Analyze and in Live, a long
option name wraps on a narrow phone instead of being cut, a note's Save that gets no answer says
"not confirmed", and the watchlist reads its prices again at every open and close. **Watchlists
v2** is ready for you to try: the one point that held it back is fixed, and you can turn it on
yourself with one setting on the server; the release leaves it off. **Two new things behind
switches that stay off:** Time alerts in market alerts, and an After entry tab on each screen of
the screener, which adds one table to the screener's file. No setting is added. The reviews found
no order path changed: only the words of Repeat's warning changed, never what Place sends. It
includes everything in v0.17.0. **Publish it today, Monday 30 Nov: it installs after 16:00.**

### What changes for you from the day you install it
- **Upstox tab: if Upstox stops accepting SUDARSHAN's read-only token while you are on Funds,**
  Funds now says the token was not accepted, and the System page says so too, at once. The same
  holds for MTF, the day's orders and trades, and the History, Trades and P&L reports (below).
- **Portfolio, Calendar: if the token stops being accepted in the evening,** the night's
  corporate-actions read now says so, and the System page too, instead of saying the Upstox tab was
  fine (below).
- **Repeat's warning for a passed stop fits the mode you are in.** In Analyze: "The last price
  268.40 has already passed the trigger 270.00: in the sandbox this stop would fill at once." In
  Live it no longer says the stop would fill at once: "... Upstox may refuse such a stop or fill it
  at once. To close a position now, use Market or Limit." What Place sends is unchanged.
- **A note's Save inside an open symbol sheet that gets no answer** (a weak connection) says "Note
  not confirmed: No answer came from OpenAlgo. Close the symbol and open it again to see whether it
  was saved: what you typed is kept." It may have been saved, so it no longer only says to try
  again, and what you typed stays in the field.
- **Watchlist on a narrow phone with "Larger text":** a long option name such as BANKNIFTY 58500 PE
  wraps onto a second line instead of being cut, and the price stays whole.
- **The watchlist reads its prices again at every market open and close,** also on a page left
  open from before the open. Before, that read could be missed for the whole day. With Watchlists
  v2 off every row ticks, so this showed only with v2 on: the rows of a long list outside the part
  being followed kept their figures from before the open.
- **The install changes no setting and starts no new service** (below).

### What the install does this time
- **The install tool is the one v0.15.0 brought,** as for v0.16.0 and v0.17.0. This release brings
  no newer tool, no new setting, no new timer, no new service, no new package and no nginx change.
- **It adds one table to the screener's file** (screener.db, step 6: each entry a screen makes,
  with its price at the check, for the After entry tab), with a note of when counting began, and
  changes nothing else in it; nothing is filled in from before. While the screener has never been
  switched on there is no such file, and the install's log says "[SKIP] no file". If the install
  cannot open the file, the screener's own service brings it up to date when it next starts with
  the screener on. Neither is a failure.
- **If the install rolls back,** it puts back the copies it took first, the screener's file among
  them, so v0.17.0 finds everything as it left it.
- **Market alerts' file is not changed:** a Time alert is kept as the other kinds are.
- **Nothing needs a line on the server.** Trying Watchlists v2 is your own choice (below).

### Upstox's read-only token: what is said, and what each check reads
- **A refusal first met on Funds, MTF, the day's orders or trades, or a report** may be Upstox
  refusing the token itself. Before choosing its words, SUDARSHAN now finds out by reading your
  holdings once, unless the Upstox tab has just read your holdings or positions.
  - Upstox refuses that read too: the screen says the token was not accepted, the System page's
    token line says so, and every part of the tab pauses, as for a refusal at holdings or positions
    (v0.17.0's notes). Before, Funds said the rest of the tab was not affected until you opened
    Holdings or Positions.
  - Upstox answers it: the screen says that read alone was refused ("...; the rest of the Upstox
    tab is not affected."), as v0.17.0 brought.
  - It cannot tell (Upstox does not answer, or reads are held back for Upstox's limits): the screen
    says only that the read was refused ("Upstox did not let SUDARSHAN's read-only token read your
    funds."), with nothing about the rest of the tab, until a later read tells.
- **A read Upstox does not allow** (Funds, say) is still asked again after 15 minutes in market
  hours, then at 08:00 each trading day. Each of those tries now also reads your holdings once,
  unless the Upstox tab has just read them, so a token that stopped in between is said at that try,
  not only once you open Holdings or Positions. On the Funds view alone that is one holdings read
  at the refusal, one 15 minutes later, then one at 08:00 each trading day. Nothing more is read
  while everything works.
- **The night's corporate-actions read** now finds out the same way whether a refusal of the list
  is Upstox refusing the token. It reads your holdings at most once a night for this, never by day,
  and a normal night reads nothing extra. Refused: the Calendar's note on the night and the System
  page say the token was not accepted. Answered: the note says only the list was refused, as
  before. Not known: it says the list was refused, with nothing about the Upstox tab.
- **Each of these holdings reads** goes through the same allowance as the tab's own reads, far
  inside what Upstox permits.

### Watchlists v2: its fixes, and how to try it now
- **Fixed in this release,** all behind its switch, which ships off:
  - **Pinning a built-in list** such as NIFTY 50 among your favourites, or opening one whose tab
    sits past the edge of the strip, made the whole page wider than the phone, and every sheet
    opened partly off the screen. The page now fits and sheets open fully. This was the one point
    that kept v2 from being tried (the readiness run, under Reviews).
  - **With figures picked,** a long option name such as BANKNIFTY 58500 PE wraps onto a second line
    on a narrow phone with Larger text, and the figures make room. A row that follows the money
    shows its whole name too ("NIFTY 25,900 CE").
  - **A list of your own** ticks up to 250 prices, its follow rows' contracts and their
    underlyings counted in. Only what is past 250 says "not real-time"; before, once its rows and
    its follow rows' contracts passed 250, everything outside a window of 120 rows did.
  - **The read at the open and the close** (above) also reaches the rows of a long list outside the
    part being followed.
- **You can try it now, with one setting on the server, which you change yourself.** This release
  does not switch it on, and the fixes above are not in v0.17.0, so wait until About shows v0.18.0.
  Run these lines on the server outside 08:30-16:00 on a trading day (the restart drops every
  screen's prices for a moment):

  ```
  APP=$(sudo sed -n "s/^[[:space:]]*APP_DIR=//p" /etc/sudarshan/deploy.env | tail -n1 | tr -d "\"'")
  sudo grep -n '^SUDARSHAN_WATCHLISTS_V2=' "$APP/.env"     # shows 'off'
  sudo sed -i "s/^SUDARSHAN_WATCHLISTS_V2=.*/SUDARSHAN_WATCHLISTS_V2='on'/" "$APP/.env"
  sudo systemctl restart openalgo
  ```

  `openalgo` is OpenAlgo's service on a standard install; yours is named on the SERVICE line of
  `/etc/sudarshan/deploy.env`. Later installs keep the `on` you set.
- **To go back,** run the same lines with `'off'` in place of `'on'`: the watchlist page is
  v0.6.0's again, with every list, those made with v2 included. Switched on again, your sections,
  follow rows, flags, notes and figures are back. While it is off, a list deleted on the old page
  or on /trading loses its sections and rows, a symbol removed loses its section, and a list alert
  (market alerts) keeps its last members until v2 is on again.
- **Switching on moves, copies and migrates nothing.** Your first seven lists show as tabs and the
  rest under All lists, each with the same symbols in the same order, and nothing is written until
  you change something. Arrange writes its order back to OpenAlgo's list, so /trading (and the
  family view, once on) shows that order, without sections; Make a copy and the TradingView import
  make real OpenAlgo lists.
- **The try-out,** with orders in analyzer mode only:
  1. Open Watchlist: your first seven lists are tabs and the rest are under All lists. Each list
     has the same symbols in the same order as before, and /trading shows the same.
  2. In a list's menu, View: tick Day high and Volume. Two figures show beside each price and
     move; turned on its side the phone shows up to six. With Larger text on (Profile > Display), a
     BANKNIFTY option row still shows its whole name, on two lines if needed.
  3. New section, then Reorder or remove: move two symbols into the section and one up. Go to the
     Dashboard and come back: the moves are still there. Tap Save order: /trading shows that order.
  4. Add, NIFTY, Pick a strike, then a far weekly tab and "Add as one row" at the ATM. The row
     shows the strike and its date and reads "Fixed strike"; its sheet says "stays on this date"
     and shows OI, IV, the Greeks and the straddle.
  5. Add, NIFTY, Add ATM row. Its strike is the option chain's ATM or the one beside it, its name
     shows whole ("NIFTY 25,900 CE"), and when NIFTY moves it says "Moved from ...".
  6. In All lists, pin NIFTY 50 as a seventh favourite and tap one of its rows: the page stays as
     wide as the phone, the sheet opens fully on screen, and its BUY opens the ticket on that share
     (Cancel). This checks the fix that held v2 back. After the morning login, open a ranking: its
     rows' sheets open fully too, and it says "Ranked by Upstox" and its age.
  7. Tap Buy CE in the strike row's sheet, and BUY and SELL in INFY's sheet. Each ticket shows
     exactly that symbol and lot. Cancel, or place one sandbox order each.
  8. Flag INFY "Breakout", type a note and Save. The row shows the flag and a note mark, and Flags
     shows "Breakout · 1".
- **A later release switches it on for good, after you say so.** Tell the next work session how the
  try-out went; until then the release's own setting stays `off`, and only your `on` turns it on.

### Time alerts, once market alerts are on
- **A new kind of alert, Time.** At a time you pick, on trading days or on the instrument's expiry
  days (for a contract, its own expiry day), SUDARSHAN sends the last price with the time of that
  trade, the change on the day and today's high and low, on Telegram and in the app: "25,901.20 at
  09:19:59, up 0.10% on the day · today's high 25,940.10, low 25,812.35". How often: Once a day or
  Once. It has no condition on the price, and nothing is sent on a holiday.
- **The time falls inside the session:** "Pick a time between 09:16 and 15:29." for shares and
  indices; futures and options up to 15:39, and 15:44 from 7 Dec 2026.
- **Expiry days come from the contract list on the server,** read when market alerts start and
  after 09:00 each day, and again every 5 minutes if that read fails. Use 14:45 on expiry days as an
  expiry-day reminder: a new expiry-day alert starts with the note "Check positions that expire
  today", because alerts do not read your positions, and the note goes again if you switch back to
  trading days without changing it. An index with no futures or options (NIFTYIT, say) is refused
  expiry days ("... Pick trading days."); one saved before the day's list was read says on its
  card, with a warning mark, "No expiry day for NIFTYIT in the contract list, so it is never sent.
  Edit it and pick Trading days."
- **The card says when it is next sent** ("Next: Tue 14:45") and moves on by itself on an open
  Alerts page: as soon as the alert is sent, when it could not be sent, and at midnight. For Once,
  the form's preview says "today" while today's time is still ahead: "Sends once, at 14:45 today,
  or on the next trading day if today is not one".
- **A time missed while market alerts were not running** is sent up to 5 minutes late and says so
  ("sent at 14:47, 2 min late"); after that it is not sent, and the card says "Not sent at 14:45:
  market alerts were not running then". On a special session day a time outside that day's session
  is not sent, and the card says so. An alert set or changed after today's time waits for the next
  day.
- **Every figure says the time of its trade.** When the price feed is down at the time, the alert
  still comes, with "prices not shown" and why; a stock in its closing auction shows its last trade
  with its time.
- **It asks Upstox for nothing extra:** prices from market alerts' own share of the price stream,
  expiry days from the contract list. A list cannot take a Time alert.
- **The Alerts page on a narrow phone with Larger text:** the Active, Stopped and History tabs wrap
  onto two rows instead of making the page scroll sideways, and an alert card's long name wraps.

### The screener, once you switch it on
- **A new tab on each screen, After entry:** how the screen's own entries moved after they
  entered, after 1, 3, 5 and 10 of its candles and to the day's close, over the last 10, 30 or 100
  sessions: how many rose, fell or did not move, the average, the median and the middle half, and
  how many could not be measured, and why.
- **It is not a backtest, and says so:** moves are measured from the price at the screen's check,
  before charges and slippage, from the screener's own prices. "Worked out at 14:02 on Wed 25 Nov
  from the screener's own prices." says when; the tab reads again 2 s after the screen's own run,
  never on a timer. An index's entry price is in points.
- **Entries are counted from this release on.** Nothing is rebuilt from before, and the tab says
  when counting began. A match that waited for room in the list is not counted, and entries made
  under a screen's earlier conditions are left out unless you turn on "Show earlier entries too".
- **Few entries say so:** under 10 measured, a horizon shows counts only ("6 measured: too few to
  work out a rate."); from 10 to 29 it says "Few entries: a rough guide only."
- **Today's figures count only candles that have closed;** the rest read "not yet". The day's
  figures are kept after 16:15. A horizon the screener was not watching throughout (a pause of more
  than 10 s between the check and that horizon) is left out, counted as "while the screener was not
  watching" (a decision for you, under Still to check).
- **A screen that checks once a day after the close** says its entries need the next days' prices,
  which come in a later release.
- **Working out this tab never holds up the screener's other screens.** On a busy screen (roughly a
  thousand of today's entries or more) the tab may say "This took too long to work out. Try again
  in a minute." all day; the day's entries are measured after 16:15, and the tab answers then.
- **The results say when the ex-dates behind a "days to ex-date" line were read:** "Ex-dates last
  read from Upstox at 23:52 on Sun 29 Nov.", or "Ex-dates were not available at this check, so no
  share was checked on them."
- **On a narrow phone with Larger text** a screen's tabs wrap onto a second row, and a result's long
  name wraps beside its prices (a past run's full list under History can still cut a long name).
- **Switching it on** follows v0.6.0's notes: the replay check after a close, then one live session.

### What ships switched off, and how you would switch each on
Nothing below changes anything until you switch it on, and none of it is promised for a date.
- **Watchlists v2** (`SUDARSHAN_WATCHLISTS_V2`): ready for your try-out (above); a later release
  switches it on after you say so.
- **Market alerts** (`SUDARSHAN_MARKET_ALERTS`), now with Time alerts: v0.4.0's notes give the step
  (`SUDARSHAN_MARKET_ALERTS=on` in `/etc/sudarshan/alerts.env`, then restart `sudarshan-alerts`).
  If you have switched them on already, the Time kind is in the Alerts form from the install.
- **The screener** (`SUDARSHAN_SCREENER`): v0.6.0's notes give the steps.
- **The TRINETRA view, charts across devices, a reversal judged on fills and the family view:**
  unchanged from v0.17.0; v0.16.0's notes give the steps.

### What you must do
- **Publish it today, Monday 30 Nov, at any time.** The server never installs between 08:30 and
  16:00 on a trading day: a release published in market hours waits, and installs within about ten
  minutes after 16:00 (published later, within about ten minutes of its build finishing). Tuesday
  1 Dec is then its first trading day. If About does not show v0.18.0 by Tuesday morning, the
  install did not finish (the server's Telegram notice says why): tell the next work session.
- **Tuesday 1 Dec is also NIFTY's weekly expiry,** the day v0.17.0's expiry-morning check was
  written for. It applies to this release as written there, and is repeated below.
- **v0.19.0, the catch-up with OpenAlgo's newer releases, follows a trading day later,** so
  Tuesday's session is this release's alone: a fault met on Tuesday comes from this release or an
  earlier one, never from the catch-up.
- **Nothing on the server.** No setting is added or changed. Trying Watchlists v2 is your choice,
  not one of this release's checks.
- **Once after the install, on the phone and the laptop.** The orders below are placed in analyzer
  mode only, and each goes to the Sandbox once.
  - Repeat in Analyze, on the phone held upright, in Orders: place a SELL SL-M for 1 share of SBIN
    (MIS) with its trigger a little below the last price, so it rests, then cancel it. Open its
    Repeat and move the trigger a little above the last price: the line above Place says "... in
    the sandbox this stop would fill at once." Place it once: one order goes, and the Sandbox fills
    it at once. Square that position off, or leave it to the auto square-off.
  - Repeat in Live, only if Upstox's own order book today holds a cancelled or rejected SL or SL-M:
    in Live, open its Repeat and move the trigger past the last price (above it for a sell, below it
    for a buy). The line says Upstox may refuse such a stop, and "To close a position now, use
    Market or Limit." Press Cancel; never place it.
  - One more sandbox order, from a watchlist row's Buy (1 share, Market), to see that the ticket
    sends as before. Square it off, or leave it to the auto square-off.
  - With Larger text on (Profile > Display), on the narrowest phone at hand: a list holding a
    BANKNIFTY option shows its whole name, wrapped if needed, and its whole price.
  - Upstox tab, Funds, then the System page: Funds reads as usual and the token line says "Accepted
    ...". Nothing changes while the token works. Optional, on the server, this prints nothing:
    `sudo journalctl -u sudarshan-portfolio --since today | grep -i refused`
    If it prints a line, send it to the next work session; the lines carry no token or key.
  - Optional, a note with no answer: turn on aeroplane mode, type a note in a symbol's sheet and tap
    Save. It says "Note not confirmed: ...". Turn the network back on, then close the symbol and
    open it again: the note is there.
  - Optional, on the server, the install's lines for the screener:
    `sudo journalctl -u sudarshan-deploy --since yesterday | grep -i screener`
    They end with "[OK] SUDARSHAN Screener (entries and how they moved) - Completed", after a
    "[SKIP]" line (no file while the screener has never been on). A "[SKIP]" is not a failure.
- **Tuesday 1 Dec, NIFTY's weekly expiry: v0.17.0's check, with this release's open read.** This
  evening, put one NIFTY 1 Dec strike in a list that also holds a share or an index (and, if you
  like, in a second list on its own).
  - Between 08:35 and 09:00, while the morning login loads the day's contract list, the mixed list
    never says "Expired on 1 Dec 2026"; it may say "Prices could not be refreshed just now.", and
    Try again after about 09:00 fills it. The list on its own may say "Expired on 1 Dec 2026" for up
    to two minutes, then shows the price by itself. The contract's phone chart says "Today's
    contract list is not ready", then opens by itself, never "Expired".
  - Keep the Watchlist open, with no reload, from before 09:15 to about 09:20. After 09:15 the
    strike ticks and says "Real-time", and each row's change is measured from the previous close.
  - If any of this differs, note the time for the next work session.
- **Later, once each.**
  - The morning after the first night (the read runs after 23:45): the Calendar shows no note that
    Upstox's list could not be read, and the token line still says "Accepted ...". Optional, on the
    server, this shows no line saying Upstox refused the read-only token:
    `sudo journalctl -u sudarshan-portfolio --since yesterday | grep -i "corporate actions"`
  - The first time you place a Repeat of a passed stop in Live for real (never just to test): note
    whether Upstox refused it or filled it, and tell the next work session, so the Live words can
    name it.
  - Watchlists v2: the try-out above, whenever you choose.
  - Only if you have switched the family view on: open Portfolio once on a family member's phone.
    If a shared portfolio with limited detail has its tab past the right edge of the tab row and
    the page scrolls sideways, that is the known fault under Still to check.
  - Once market alerts are on: a 09:20 NIFTY Time alert's high and low match the first 5-minute
    candle on a broker's chart. 14:45 on NIFTY's expiry days shows "Next:" with the right day, and
    its Telegram line says ", expiry day" with the trade's own time. Keep the Alerts page open
    across a Time alert's time: within seconds the card says the next day's time and "Fired once
    today". Set at 10:00, 14:45 Once previews "today, or on the next trading day if today is not
    one". NIFTYIT on Expiry days is refused. A restart of `sudarshan-alerts` about 2 minutes after a
    time sends it late ("sent at ..., 2 min late"), and one more than 5 minutes after leaves "Not
    sent at ..." on the card. With Larger text the Alerts tabs fit, wrapping, and nothing scrolls
    sideways.
  - Once the screener is on: before any entry, a screen's After entry tab says "No entries yet in
    the last 30 sessions." and when entries are kept from. An entry's "+1" matches the chart (the
    close of the candle after the check against the row's price), and later horizons read "not
    yet". After 16:15 the screener's journal says "worked out the exits of N of today's entries",
    and the next morning yesterday's moves are still shown. Keep a busy screen's After entry tab
    open in market hours: the other screens' runs and alerts keep coming on time, and
    `curl -s localhost:5584/health` on the server answers at once (the tab itself may say "Try
    again in a minute", as above). A days-to-ex-date screen shows "Ex-dates last read from Upstox
    at ... on ..." under its run line.

### What is refused now that used to be accepted
- **A downgrade by hand** to v0.17.0 or older. Once the screener has run with this release, that
  release finds the screener's file in its new layout, keeps the screener off and says "Your
  screens were saved by a newer SUDARSHAN release. The screener stays off until that release is
  installed again; nothing was changed." A Time alert saved with this release is left out there,
  with a line in its log, while the other alerts keep running. The install's own rollback never
  meets either, because it puts back the copies it took first.
- Nothing else that worked before is refused by this release.

### Still to check, or not modelled
- **Nothing in this release has run on your server.** It was checked against a simulated Upstox,
  the Sandbox in a throwaway copy, and a test browser at phone sizes; Watchlists v2 ran switched on
  only in such a copy.
- **The points v0.17.0's notes left open stay open, apart from the six fixed here:** the Funds view
  meeting a refused token first, Repeat's warning in Live, the watchlist's read at the open with
  Watchlists v2 on, a plain row's long option name at 320 px with Larger text, the screener's
  ex-date read time on the results, and the open sheet's note Save that gets no answer.
- **Whether Upstox refuses a stop whose trigger is already passed is still not known.** The Live
  words do not guess; your first real use answers it (above).
- **The Orders, Positions and Holdings cards** still make the read at the open or the close only at
  their next change, as before.
- **A trade history or P&L report kept from an earlier read** keeps the note written then, so a "not
  affected" note from before the token stopped stays until that report is read again, as before.
- **A read of a share's corporate actions that you ask for after 23:45** can use up the night's one
  holdings read; a refusal of the night's list after that says only that the list was refused,
  unless the token is already known refused.
- **Watchlists v2, for the try-out.** Not yet checked against real Upstox data: Smartlist's answer
  (a ranking that cannot be read says so), an index stream's day high and low, the unit of OI, IV,
  each row's open after 09:15 and the mobile data figures use. Not yet checked either: the ATM row
  against the option chain's, its roll at the close of an expiry day, the server's memory after a
  day with v2 on, and two devices on 250-row lists past 10 minutes. Copying or importing 250
  symbols into an existing list took about 1.4 s in the test copy. The TradingView import leaves
  out index futures other than NIFTY and BANKNIFTY, and BSE F&O, until one real export is seen.
  All lists says "Seven favourites at most. Remove one first." while the seven tabs are only its
  own suggestion. A flag tap that gets no answer still says "... Check the connection, then try
  again." (the flag is read again afterwards).
- **Time alerts.** The evening replay check judges them on trading days only, not on expiry days.
  After a restart of market alerts, an instrument that has neither traded nor changed its quotes
  since leaves its time alert unsent, and its card says it could not be sent within 5 minutes. A
  restart during a stock's closing auction takes the reading from the auction's own figures, timed
  to the minute. Not yet checked on your server: that its clock is exact (an alert is judged 5 s
  after its time), and that the contract list names each underlying as the alert does.
- **The screener's After entry tab.** Moves over more than one day, all of a screen that checks
  after the close included, come in a later release. Not yet known: how many entries a day your
  screens make, and whether the service is running at 16:15 (a start or midnight measures a day it
  missed). On a busy screen the tab's "Try again in a minute" (above) cannot succeed before 16:15;
  the next release fixes it. A past run's full list under History still cuts a long name on a
  narrow phone with Larger text. The ex-dates line names the latest night's read, while a share in
  the weekly rotation may have been read up to a week before.
- **The screener's Dashboard,** when it opens, still holds the whole screener while it works out its
  cards: about 0.15 s on the heaviest test dashboard, and at most its 1.5 s limit. The next release
  fixes it, before the screener is switched on.
- **The family view (from before this release):** when a shared portfolio with limited detail has
  its tab past the right edge of the tab row, the family Portfolio page can be wider than the phone
  and its bottom bar can sit below the screen. Nothing can be ordered from it. The next release
  fixes it.
- **A decision for you, before the screener is switched on:** any pause of more than 10 s between a
  screen's check and a horizon marks that horizon "while the screener was not watching", so a
  morning feed drop also loses the close of that morning's earlier entries. No figure is shown
  wrong; fewer are shown. The server review advises keeping it so for now and loosening it in a
  later release with its own tests; two weeks of the screener will show how many horizons it
  leaves out.
- **Not in this release:** Live automation, Protect in Live, and the catch-up with OpenAlgo's newer
  releases (v0.19.0, next).

### Reviews
- **The server review said: publish yes,** with no order path changed and family privacy holding:
  the one new route (the After entry tab's) refuses every caller but you. Its middle point: on a
  busy screen, each read of the After entry tab stopped the whole screener for about 1.5 s, and its
  one-second limit did not stop the work. The server fix round moved that work off the screener's
  own loop (the longest stall at 2,000 of the day's entries went from about 1.5 s to 0.02 s) and
  made it stop at its limit. Its two small points: the token sentence said holdings were read once
  in all, where each try reads them once (these notes and the STATUS row now say so), and the Time
  form's preview for Once (fixed in the phone round).
- **The phone review said: publish yes,** with no new order path: Place sends the same 26 recorded
  requests as v0.17.0, in Analyze and in Live. Its six small points were all fixed in the phone fix
  round: a Time alert's card kept "Next: 14:45" after 14:45 while the page stayed open; the Once
  preview said "the next trading day"; the card of an alert that can never be sent looked like
  waiting; with Watchlists v2's figures a long option name was still cut; the Alerts page scrolled
  sideways at 320 px with Larger text and cut long names (from before this release); and After
  entry's line named no day.
- **A read-only run with Watchlists v2 switched on** (a throwaway copy, a simulated Upstox) found it
  not ready for one point: a built-in list's tab past the strip's edge widened the page and sheets
  opened off screen. The phone fix round fixed it, with the run's two small points (a follow row's
  name cut, an own list with follow rows followed 120 rows at a time). Everything else it ran
  worked, and the family view stayed refused to every v2 route.
- **Both fix rounds passed every check** (all eight CI jobs), and each code fix came with a test
  that fails on the old code.
- **A verifier then checked both fix rounds against the reviews: publish yes.** Every finding of
  both reviews is closed, and so are the readiness run's blocker and the two small points taken
  with it, each checked with a test or a run of its own. No order path changed: the Repeat golden
  test passes 53 of 53. It ran the phone checks three times, with each setting, and all three gave
  147 passed, 4 skipped and none failed; 5,536 server tests passed (the screener, market alerts and
  the family view). Its three small points are on no order path and none is a regression; they go
  to the next release and are written above until then: the family view's
  Portfolio page can grow wider than the phone when a tab with limited detail sits past the edge of
  the tab row (there before this release); on a busy screen the After entry tab can say "Try again
  in a minute" all day; and the screener Dashboard's full read still holds the screener while it
  works, about 0.15 s in its heaviest test.

## v0.17.0 (24 Nov 2026)

Five groups of changes, and none of them sends an order of a new kind. **What the test day
found:** on Monday 23 Nov a work session used the installed v0.15.0 for a whole trading day in
analyzer mode, and the five things it found are fixed here: an expired option in a watchlist, an
expired contract on the phone chart, the laptop's Order Book cancelling without asking, Repeat
opening a LIMIT order's ticket as MARKET, and Protect's message. **Upstox's read-only token:** a
read Upstox refuses now pauses only itself, and SUDARSHAN asks Upstox again by itself. **The
Calendar** can show your watchlists' shares beside your holdings, once Watchlists v2 is on.
**Watchlists v2** gains figures beside the price, Arrange moves that are kept, and strike rows
that stay on their expiry, all behind its switch, which stays off. **The screener** (still off)
gains two lines: days to an ex-date and days to an expiry. No switch changes and no setting is
added. The reviews found no order path changed: what changed is what a ticket shows before you
press Place, and the question before a cancel, never what is sent. It includes everything in
v0.16.0. **Publish only once v0.16.0 has installed, which About shows; the evening of Wednesday
25 Nov is fine.**

### What changes for you from the day you install it
- **Watchlist: a row for an expired contract says "Expired on 3 Nov 2026"** in place of its price
  and is never read again, so the list no longer says "Prices could not be refreshed" every minute
  because of it. Tap the row: it asks before it removes it ("Keep it" or "Remove").
- **Phone chart: an expired contract says so** ("Expired on 17 Nov 2026") instead of "No price
  yet" and "Try again". It offers the same strike and side on the nearest expiry, the index or
  share, or the nearest future, and it is no longer reopened as your last chart.
- **Order Book on the laptop, and on the phone held sideways: Cancel and Cancel All ask first,**
  in the phone's words, and send once however often they are tapped. Until the book shows the
  order cancelled, its row says "Cancel sent" and its Modify button is grey.
- **Repeat opens the ticket as the order was:** a LIMIT at 10.05 repeats as a LIMIT at 10.05, a
  stop with its trigger. If the price has already passed a stop's trigger, a line above Place says
  so ("The trigger 270.00 is already above the last price 268.40: this stop would fill at once.").
  Nothing is sent until you press Place.
- **Protect's message says what it will do:** "Protect set: SBIN sells 10 in the sandbox if the
  price falls to 770.00.", then "Protect changed: ..." and "Protect removed in the sandbox: ...",
  never "Order Placed". Any other GTT says it was set and waits for its price.
- **Upstox tab: a read Upstox refuses pauses alone,** in its own words, and SUDARSHAN asks again
  by itself (below).
- **Portfolio, Calendar: "Show the events of" Holdings, Watchlists or All.** While Watchlists v2 is
  off, as shipped, Watchlists says "Watchlists v2 is switched off on this server, so the calendar
  shows the events of what you hold only." A share you no longer hold, have not traded, keep in no
  tab and do not watch no longer appears.
- **Historify's own list of symbols to download is now called the Download list** ("List" on the
  phone), so it is not taken for your watchlists.
- **A note saved as you close a symbol's sheet that got no answer** (a weak connection) says "Note
  not confirmed", not "Note not saved", because it may have been saved. Open the symbol to see:
  what you typed is kept there.
- **On an expiry morning,** while the morning login loads the day's contract list (about 08:35 to
  09:00), a contract that expires that day is no longer marked expired for the rest of the day, in
  a list or on the phone chart (below).
- **On a phone narrower than 360 px with "Larger text",** the order ticket's title shows only the
  side and the symbol, so the price type and product fit on the first screen. With "Larger text"
  on any phone, the bid and ask take two lines at most and a long option symbol breaks between its
  parts (BANKNIFTY30DEC26 over 58500PE). At 360 px or wider the title still reads "Place Order -
  BUY SBIN".
- **The install changes no setting and starts no new service** (below).

### What the install does this time
- **The install tool is the one v0.15.0 brought,** as for v0.16.0. This release brings no newer
  tool, no new setting, no new timer, no new service and no nginx change.
- **It upgrades the Watchlists v2 record to its new layout** (for strike rows that stay on one
  expiry), keeping every list and row in its order, whether or not Watchlists v2 is on. If the
  install rolls back, it puts back the copy it took first, so v0.16.0 finds the record as it left
  it.
- **Nothing needs a line on the server.**

### Upstox's read-only token: what pauses, and when SUDARSHAN asks again
- **A refusal when your holdings or positions are read** is Upstox refusing the token itself, as
  before: every part of the Upstox tab pauses in the "did not accept" words, the System page's
  token line says so, and Telegram tells you. The tab now says it once, for every part, in one
  refresh; before, the same refresh could also say that the rest of the tab was not affected.
- **SUDARSHAN then asks Upstox again by itself** with one holdings read: every 15 minutes in market
  hours (09:15 to 15:30 on trading days), and at 08:00 and 15:45 on trading days, never sooner than
  15 minutes after the last refusal and never more than four times an hour. A refusal after 15:30
  is asked again at 08:00 on the next trading day. When Upstox accepts it again, the tab comes back
  by itself and Telegram says "Upstox accepts SUDARSHAN's read-only token (the Analytics Token)
  again". Look in My Apps as the first message said; do not create a new token before you have
  looked.
- **A refusal of one other kind of read only** (funds, MTF, the day's orders or trades, a report,
  an order's history) pauses that read alone, in its own words, which never say the token was
  refused: "Upstox did not let SUDARSHAN's read-only token read your funds; the rest of the Upstox
  tab is not affected." Holdings, positions and the closing record keep working, and the closing
  record keeps its funds figure when only another read was refused. This replaces v0.16.0's note
  that funds, MTF, the reports and Performance pause together.
- **Such a read is asked again by whatever reads it next, once its time has come:** 15 minutes
  later in market hours, so a passing fault clears itself; if Upstox refuses it again, once a day
  at 08:00 on trading days. Its sentence says when, with the day ("... SUDARSHAN asks Upstox again
  after 08:00 on Tue 1 Dec.").
- **The token line no longer says "Accepted"** when your positions were refused and your holdings
  answered a moment before.
- **The corporate actions read keeps no pause of its own:** a refused list ends that night's read,
  and the next night asks again.

### The Calendar and your watchlists
- **With Watchlists v2 on,** the Calendar shows dividends, bonuses, splits and rights issues for
  the shares on your watchlists as well as what you hold, each marked Watchlist with an eye icon.
  Choose Holdings, Watchlists or All (the default).
- **The line under the choice says when the lists were last read** ("Watchlists as of 25 Nov,
  23:50 · 18 shares"). Before their first read, while Watchlists v2 is off, or after a night that
  could not read them, it says that instead of showing an empty list.
- **Your watchlist shares are read once a night with your holdings,** after 23:45, inside the same
  Upstox allowance (the same 150 reads a night), so nothing extra is asked of Upstox. Shares only,
  and after everything you hold, have traded or keep in a tab, so a long watchlist takes a few
  nights to come round.

### Watchlists v2, once you switch it on
- **Figures beside the price:** Day high, Day low, Today's open, Previous close, Volume, OI, ATP and
  IV. Pick up to six in a list's View sheet. With the phone upright the first two show where a row
  has room beside its name and price (fewer with "Larger text" or a long name); turned on its side,
  up to six. They move with every tick and turn grey with the row when prices stop. A long option
  name is always shown whole: the figures give way, and the line under the tabs says how many show
  ("Figures: up to 2 of 6"). A row asks Upstox for the fuller price stream only while a figure it
  draws needs it.
- **Arrange:** moves you have not saved are kept when you switch screens and come back the same
  day. A list changed on another screen drops them, with a sentence that says so.
- **Strike rows that stay on their expiry:** a strike row added from the strike picker stays on the
  expiry you picked, on any tab ("Stays on 1 Dec"), and its detail says "stays on this date". When
  that expiry ends, the row stops, says so and shows no price. You can still choose the nearest or
  next expiry instead.
- **Turning it on is still a later release's job,** after you say so (v0.9.0's notes).

### The screener, once you switch it on
- **Two new lines:** "Days to ex-date" (any corporate action, or a dividend, bonus, split or rights
  issue) and "Days to expiry" for futures and options. Both count trading sessions on the exchange's
  calendar, skipping weekends and holidays.
- **Ex-dates come from the portfolio's nightly read,** so a share the portfolio does not read shows
  "Not checked", never "no". The screener reads them when it starts and after 08:05 each day; a
  failed read keeps the last one for 3 days at most, and after an unexpected error the line keeps
  working while its status says it failed.
- **The replay check starts again.** Before this release it stopped with an error before reading
  the recording.
- **Switching it on** follows v0.6.0's notes: the replay check after a close, then one live session.

### Expiry mornings and expired contracts
- **One rule, in a list and on the phone chart:** a future or option has expired once its expiry
  day is behind today in India, or on that day once Upstox's contract list no longer lists it. Both
  use the same words, so they call a contract expired on the same day.
- **During the morning login** (about 08:35 to 09:00), while the server loads the day's contract
  list again, it refuses price reads for a minute or two. The watchlist no longer marks a contract
  that expires that day as expired for the day. In a list that also holds a share or an index it
  never says "Expired"; the list may say "Prices could not be refreshed just now.": tap Try again
  once the login has finished, or wait for the open. A list of nothing but that day's contracts
  may show "Expired" for a minute or two, then shows the price by itself. The phone chart says
  "Today's contract list is not ready" and opens the chart by itself once it is, never "Expired"
  or "Try again".
- **An expired contract's row is never read or followed again,** also while its sheet is open.

### What ships switched off, and how you would switch each on
Nothing below changes anything until you switch it on, and none of it is promised for a date.
- **Watchlists v2** (`SUDARSHAN_WATCHLISTS_V2`): a later release switches it on, after you say so.
- **The screener** (`SUDARSHAN_SCREENER`): v0.6.0's notes give the steps.
- **The TRINETRA view, charts across devices, a reversal judged on fills, the family view and market
  alerts:** unchanged from v0.16.0, whose notes give the steps.

### What you must do
- **Publish once v0.16.0 has installed.** v0.16.0 was published on Wednesday 25 Nov at 08:52 and
  installed after 16:00 that day. This release can follow the same evening, once About shows
  v0.16.0: it installs within about ten minutes, and Thursday 26 Nov is the first trading day of
  both. v0.16.0 has no trading day of its own, so a fault on Thursday may come from either release;
  both were reviewed and verified, and this one changes no order path. If About still shows
  v0.15.0, v0.16.0's install did not finish: do not publish, and tell the next work session.
- **Nothing on the server.** No setting is added or changed.
- **Once after the install, on the phone and the laptop.** The orders below are placed in analyzer
  mode only, and each goes to the Sandbox once.
  - Watchlist: in a list that still holds an expired option, its row says "Expired on" and its day
    in place of a price, and in market hours no "Prices could not be refreshed" notice comes for
    five minutes. Tap the row: it asks whether to remove it from the list; "Keep it" closes the
    sheet.
  - Phone chart: open the chart of an expired option (the chart page reopens the last one you
    opened). It says "Expired on" and its day, with the offers and no "Try again". Tap the
    nearest-expiry offer, then open the chart page again: it opens the new contract.
  - Order Book on the laptop, or on the phone held sideways: place two far-away sandbox LIMIT
    orders. A row's Cancel asks "Cancel this order? ... in the sandbox"; "Keep order" sends nothing;
    "Cancel order" sends one, and until the book shows it cancelled the row says "Cancel sent" and
    its Modify button is grey (the Sandbox answers fast, so this may show only for a moment). Cancel
    All asks with the count and sends once.
  - Orders on the phone: Repeat a resting sandbox BUY LIMIT. The ticket reads LIMIT at the same
    price, and so does the line beside Place; place it once. Then open, and do not place, a Repeat
    of a cancelled SELL SL-M whose trigger is above the price now: the line "The trigger ... is
    already above the last price ...: this stop would fill at once." shows above the order line.
    Close it with Cancel.
  - Holdings, on one holding in the sandbox: set, change and remove a Protect. Each gives one
    message, in Protect's words ("Protect set: ...", "Protect changed: ...", "Protect removed in the
    sandbox: ..."), never "Order Placed".
  - Portfolio, Calendar: Holdings shows the same rows as before; Watchlists says Watchlists v2 is
    switched off on this server; All shows your holdings' events. With "Larger text" on, the three
    buttons are whole and long names wrap between words.
  - With "Larger text" on: open Buy on INFY from the watchlist. Bid sits on one line and Ask on the
    next, each whole; a BANKNIFTY option's ticket breaks its symbol between its parts. Close it with
    Cancel; nothing is placed.
  - Historify on the phone: the tab reads "List" and the page says Download list.
  - Upstox tab, then the System page: funds and MTF read normally, with no "did not let" sentence,
    and the token line says "Accepted ...".
- **Later, once each.**
  - Tuesday 1 Dec, the next NIFTY weekly expiry. The evening before, put one NIFTY 1 Dec strike in
    a list that also holds a share or an index (and, if you like, in a second list on its own).
    Between 08:35 and 09:00, while the login loads the contract list: the mixed list never says
    "Expired on 1 Dec 2026"; it may say "Prices could not be refreshed just now.", and Try again
    after about 09:00 fills it. The list on its own may say "Expired on 1 Dec 2026" for up to two
    minutes, then shows the price by itself. The contract's phone chart says "Today's contract list
    is not ready", then opens, never "Expired". After 09:15 it ticks and says "Real-time". If any
    of this differs, note the time for the next work session.
  - Only if a part of the Upstox tab ever says "Upstox did not let SUDARSHAN's read-only token read
    ...": the sentence ends with when SUDARSHAN asks again. Open the tab after that time: the part
    reads again by itself if Upstox allows it.
  - Only if the System page ever says the token was not accepted: in market hours it is asked again
    within 15 minutes, and when Upstox accepts it, Telegram says so and the tab comes back by
    itself.
  - Optional, on the server, any evening after a trading day:
    `sudo journalctl -u sudarshan-portfolio -n 2000 --no-pager | grep "Analytics Token probe"`, as
    in v0.16.0's notes. Send the lines to the next work session; they carry no token or key.
  - Once Watchlists v2 is on: in a list's View sheet pick Day high and Volume, then four more;
    upright two show, on its side up to six, and a seventh is refused in words; the figures move
    with ticks and turn grey when prices stop. Arrange a list, leave by the bottom bar and come
    back: the moves are back. On a far weekly tab, the strike picker's Add as one row says "Stays
    on" and the date. After the first night (23:45), the Calendar says "Watchlists as of ..." with
    the number of shares; compare one announced dividend's ex-date with the exchange's
    announcement.
  - Only when you switch the screener on: a screen on a watchlist with "Days to ex-date at most 5"
    shows counts for shares the portfolio reads and "Not checked" for any other; on an expiry day,
    "Days to expiry = 0" over F&O futures lists the contracts expiring that day.

### What is refused now that used to be accepted
- **Cancel and Cancel All on the laptop's Order Book** (and on the phone held sideways) no longer
  send at the first tap: they ask first. A second Cancel of an order whose cancel is on its way is
  refused with a sentence, and its Modify button is grey until the book shows it cancelled.
- **A watchlist row of an expired contract** no longer opens the symbol's sheet (chart, depth, Buy
  and Sell), which had no data for it; its tap asks whether to remove the row.
- **The phone chart** builds no chart for an expired contract, and asks Upstox for no history,
  quotes or depth of it.
- **A downgrade by hand** to v0.16.0 or older would find the Watchlists v2 record in its new layout
  and refuse it. The install's own rollback never meets this, because it puts back the copy it took
  first.
- Nothing else that worked before is refused by this release.

### Still to check, or not modelled
- **Nothing in this release has run on your server.** The test day ran v0.15.0 there; the fixes for
  what it found were checked against a simulated Upstox and the Sandbox in a throwaway copy, and in
  a test browser at phone sizes, not yet on your phone.
- **Whether Upstox lets this token read the day's orders and trades is still not known.** The
  optional journal line above answers it.
- **A read refused alone is asked again only when something reads it after its time:** with the
  Upstox tab closed and no evening read due, nothing is asked. The pauses are kept in memory, so a
  restart (an install) forgets them and asks at the next read.
- **If the Upstox tab's Funds view is the first to meet a refused token,** it may say only funds
  were refused ("the rest of the Upstox tab is not affected") while the System page still says
  "Accepted". Open Holdings or Positions to see whether the token itself was refused. The next
  release asks Upstox once before choosing the words.
- **The token's retry follows the cash session** (09:15 to 15:30, with 08:00 and 15:45); the evening
  commodity hours are not used.
- **Repeat's warning for a passed stop says what the Sandbox does** (it fills at once), in Live
  too. In Live, Upstox may refuse such a stop instead, and the position would then stay open with
  no stop until you see the rejection, which the book and Telegram show at once: to close a
  position at once, use Market or Limit. The next release gives Live its own words. On a 320 px
  phone with "Larger text" the warning takes four lines, and the ticket's first screen then shows
  only the side and the top of the quantity; the rest scrolls.
- **A share or an index that the server refuses as not listed** (not a contract) still brings the
  refresh notice, as before: its cause is not known, so no words are guessed for it.
- **A contract Upstox truly drops on its own expiry day** is asked again every two minutes, only
  while the page is on screen, until its exchange closes, which is read as noon in India: a special
  evening session on an expiry day would stop the asks early. The chart's "not ready" state reads
  again for 10 minutes and then says "Not in today's contract list".
- **The chart's offer of "the index"** knows NIFTY, BANKNIFTY, FINNIFTY, MIDCPNIFTY, NIFTYNXT50,
  SENSEX, BANKEX and SENSEX50; an option on another index is offered its underlying as a share
  until it is added.
- **On the laptop's Order Book,** a row has Cancel and Modify only while its order is open
  (OpenAlgo's own rule): a stop still waiting for its trigger has no Cancel there, so cancel it from
  the phone's Orders cards.
- **A plain watchlist row on a 320 px phone with "Larger text"** still cuts a long BANKNIFTY
  option's name, as it did before this release.
- **Watchlists v2 figures:** how much more mobile data the fuller price stream uses is not measured,
  and whether an index's stream carries its day's high and low, and the unit of OI, are not yet
  checked against Upstox.
- **With Watchlists v2 on, the list's read at the open or the close can be missed** for the rest of
  the session (how often is not measured). The rows of a long list outside the part being followed
  then keep their figures from before the open, grey with their time, until you scroll to them or
  open the page again. With Watchlists v2 off every row is followed, so nothing shows. The next
  release fixes it.
- **The Calendar's watchlist rows:** the first night must still confirm Upstox's date format and
  that coming events are listed, as for the Calendar's first release. The screener's ex-date line
  shows its read time only in its health check, not on the results.
- **Results dates** ("results declared within N days") are not built: Upstox's corporate actions do
  not list them, and there is no other free source.
- **A GTT placed from outside** (TradingView, a script) in Live shows no message, as before.
- **Inside an open symbol sheet,** a Save that gets no answer still says "No answer came from
  OpenAlgo. Check the connection, then try again."
- **A goal can be archived but not deleted,** the test day's last point, left as it is.
- **Not in this release:** Live automation, Protect in Live, and the catch-up with OpenAlgo's newer
  releases.

### Reviews
- **The server review said: publish yes,** with no order path changed and family privacy holding.
  Its two middle points: when Upstox refused the token, one refresh of the Upstox tab could show two
  sentences that contradict each other; and a read refused alone stayed paused until the token
  changed or the service restarted. The server fix round made both, added the 08:00 and 15:45
  tries, kept the screener's ex-date job going after an error, added Repeat's warning for a passed
  stop, and corrected two comments.
- **The phone review said: publish yes,** with no new order path. Its two middle points: Watchlists
  v2's figures could cut a long option name; and during the morning login a contract that expires
  that day could be called "Expired" and never read again. The phone fix round made both, and its
  seven smaller layout and wording points.
- **A verifier then checked both fix rounds against the reviews: publish yes.** Every finding is
  fixed and no order path changed: it sent the same orders through the old and the new order
  ticket, at both text sizes and both groupings, Repeats of a passed stop included, and all 80
  matched; it ran the phone checks three times, with each setting. It found nothing that holds the
  release. Its three small points go to the next release and are written above until then:
  Repeat's warning in Live, the Funds view meeting a refused token first, and the watchlist's read
  at the open with Watchlists v2 on. The last is also why one work-session check sometimes failed;
  the fix belongs in the page, not in the check.

## v0.16.0 (23 Nov 2026)

Four things, and none of them sends an order. **Your records and the server's own checks:** the
System page and the server watch show whether Upstox accepts SUDARSHAN's read-only token (the
Analytics Token), judged only at SUDARSHAN's own reads of your Upstox holdings and positions;
Reports builds a Records pack for each financial year; market alerts that fired are kept through
their financial year; and the server watch now checks the TRINETRA reader too. **The Upstox tab
gains Allocation and Performance,** both read-only. **Display settings gain three switches,** each
off until you turn it on: international number grouping, Compact rows and Larger text. **And small
fixes,** among them each Automation strategy's P&L on its card. No switch changes: the TRINETRA
view, charts across devices and the reversal judged on fills still ship off, and no setting is
added. The reviews found no order path changed and no new entry point. It includes everything in
v0.15.0. **Publish only after v0.15.0 has installed and run one trading day: Monday 23 Nov after
the close, or later (Tuesday 24 Nov is a market holiday, Prakash Gurpurb).**

### What changes for you from the day you install it
- **System page, under Market day: "Upstox read-only token (Analytics Token)".** Until SUDARSHAN
  next reads your Upstox holdings or positions it says "Not checked yet"; open the Upstox tab, or
  wait for the next trading day's close, and it says "Accepted by Upstox when your holdings or
  positions were last read", with the date and time. Under Services, "TRINETRA reader" says
  "Answering. The TRINETRA view is switched off."
- **Reports: "Build the records pack now",** and from 4 April each year a Records pack in the
  archive.
- **Alerts, History keeps market alerts that fired for longer** (below).
- **Portfolio, Upstox tab: Allocation and Performance,** beside Holdings, Positions, Funds and
  History. Family members see neither.
- **Profile, Display: "International number grouping", "Compact rows" and "Larger text",** all
  off. Each is kept on the device you set it on.
- **Automation: a strategy that holds a position shows it on its card,** with its P&L.
- **A note you type in a symbol's sheet is saved when you close the sheet,** with "Note saved".
- **The install changes no setting and starts no new service,** and nothing needs a line on the
  server. The install tool v0.15.0 brought makes it, so a few small things differ from v0.15.0's
  install (below).

### What the install does this time
v0.15.0 was installed by the older install tool, v0.6.0's. The tool v0.15.0 brought has run on the
server every ten minutes since, and it is the one that installs this release. This release brings
no newer tool, no new setting, no new timer and no nginx change. Against v0.15.0's install:
- **The family view's service is put in place.** It starts only once the family view's one-time
  set-up has passed its check (`sudarshan/README.md`, "The family view's one-time set-up"), and the
  view stays switched off either way. If v0.15.0's install told you on Telegram "A background
  service in v0.15.0 was not installed: the family service", this ends it: the older tool's safety
  check did not know the family view's own account. Nothing for you to do.
- **If the nginx lines that fence the alert links are not on the server,** the install's message on
  Telegram also says "The alert links on this server can still be reached from any address, not
  only from TradingView. Nothing stopped working." v0.15.0's install could not look. The steps are
  in `sudarshan/README.md` under "The fence around the alert links"; do them before your first
  Automation strategy, as v0.14.0's notes said.
- **The install also checks that the journal and the TRINETRA reader answer after their restart,**
  as it did already for the price feed, the alerts, the portfolio and the screener, and notes it in
  its own log if one does not within 30 seconds. Nothing is sent for that.
- **Nothing needs `sudo sudarshan-deploy --redeploy`** or any other line on the server.

### The read-only token, the Records pack and what is kept
- **The token line is judged only at SUDARSHAN's own reads of your Upstox holdings and
  positions,** the reads this token is known to make: the Upstox tab, the family view and the
  closing record after each trading day's close. Every such read checks it; no call to Upstox is
  added for it.
- **If Upstox refuses it,** you are told on Telegram at once, and the System page line says the
  same: open the Upstox developer page (My Apps) and see whether the token is still there and
  active. **Do not create a new token before you have looked:** a new one ends the old one for
  everything else that uses it, your other trading system included. When Upstox accepts it again,
  you are told that too.
- **If Upstox refuses one of this token's other reads** (the day's orders or trades), the Upstox
  tab keeps showing your holdings and positions, and the token line is not changed by it.
- **The Records pack** is one zip for a financial year, built on 4 April before 08:00, just after
  the Tax pack and under the same switch: a first page (`00-read-first.pdf`) saying what is in it
  and what to add from Upstox and your bank, the Tax pack, your trades, every order request with
  its answer (never your API key), the risk history, the market alerts that fired and the server's
  notices. Download it from Reports, or build it at any time with "Build the records pack now". It
  is never sent to Telegram.
- **Its order list (`orders.csv`) holds order requests and their answers only:** not the app's
  reads of your books, and not your switches between Live and analyzer mode.
- **The risk history in it covers the last 90 days only,** because that is all the risk layer keeps
  today.
- **If a store the pack reads cannot be read on 4 April,** the pack is still built by 15:30 with
  what could be read, so that day's 16:30 backup, the year's archive, always holds one; its first
  page names what is missing.
- **Market alerts that fired are kept through their financial year and the April after it,** never
  less than the 100 days kept before.
- **The server watch now checks the TRINETRA reader.** While the TRINETRA view is switched off it
  shows as answering, and you are not told if it stops. Once the view is on, a reader that does not
  answer for about 4 minutes is told on Telegram.
- **The README has one table of what SUDARSHAN keeps, and for how long** ("What is kept, and for
  how long").

### The Upstox tab: Allocation and Performance
- **Allocation:** your Upstox holdings by class and by sector, as bars that move with prices. Its
  line says "Real-time" only while ticks arrive; otherwise "Waiting for prices", "Market closed" or
  how old the prices are. A share takes the class and sector you gave it in one of your own tabs;
  one without them is in "Not classified" or "No sector set", with a sentence. SUDARSHAN never
  guesses them.
- **Performance:** "Holdings value now" at the top moves with prices. Below it, marked "Closing
  record": the value counted, "Net money put in", the gain so far, the yearly return (XIRR) once a
  year of money is behind it, the time-weighted return (TWR), and the same money on the same days
  in NIFTY 50 and NIFTY 500. They come from Upstox's share trades of the last three financial years
  and a closing record, so they are as of a close, and say so ("At the close of ..., not
  real-time").
- **"Not counted":** a share you hold with no purchase in that trade history (bought before it, or
  received without a trade) is listed with its quantity and value and left out of the return,
  never taken as bought for nothing.
- **Not in these figures:** dividends, brokerage, taxes and F&O.
- **Upstox is asked nothing new for Allocation.** Performance reads a year of trades only when it
  is due, within the limits the Trades view keeps. The index lines need index history from before
  your first trade; it is collected a little each day, and until then they say so.

### Display: number grouping, Compact rows and Larger text
- **"International number grouping"** shows figures as 1,234,567.89, with M and B in short
  figures, instead of the Indian 12,34,567.89 with L and Cr. The row shows a sample figure in the
  grouping now chosen. Indian stays the default. Messages the server writes (alerts, Telegram),
  the watchlist and chart on the Trading page, and some figures on the Tools pages keep the Indian
  way, and the row says so.
- **"Compact rows":** watchlist rows and the cards in Positions, Orders, Holdings and Trades take
  less height, so more fit on the screen. Every button stays finger-sized.
- **"Larger text":** text and figures one size larger everywhere in the app, and the buttons grow
  with them. The top bar keeps its size, so the name and the mode stay whole.
- **Each is kept on that device only,** never on the server.

### Small fixes
- **Automation: a strategy that holds a position shows it on its card** ("Long 65", say) with its
  P&L moving with every tick and "Real-time" while ticks arrive, or "Read at" and the time when
  they do not. A Sandbox strategy's comes from the Sandbox, a Live one's from Upstox's positions,
  read for at most 4 seconds; Stop, Start and edits answer at once. When the book cannot be read,
  the card says so.
- **A note you type in a symbol's sheet is saved when you close the sheet,** with a short "Note
  saved". An empty or unchanged note saves nothing. One over 500 characters is not saved, and the
  sentence says to open the symbol and type a shorter one.
- **A family member who may not see quantities** now sees each open position as open, marked LONG
  with a plus sign or SHORT with a minus sign, still with no quantity. Before, every position read
  as closed for such a member. This shows once the family view is switched on.
- **The week in review** (Sunday 18:00) takes NIFTY 50's close from the price feed when the
  portfolio missed recording it. A week whose last close is missing from both now leaves the index
  out, instead of measuring to an earlier day.
- **For the work sessions, nothing for you:** SUDARSHAN's checks now open every phone and tablet
  screen that has a browser test, upright and on its side, so a screen a later change breaks fails
  there first; two tests whose written dates had passed (17 and 20 Nov) now run on their own
  clocks; the feature status table was tidied.
- **Also for the work sessions:** the checks can now run the backend and frontend tests on a clock
  1, 7, 30 and 100 days ahead, to catch tests that depend on the date before they fail; that nightly
  run starts only once GitHub's default branch is `sudarshan` (it is `main` today), which is your
  choice.

### What ships switched off, and how you would switch each on
Nothing below changes anything until you switch it on, and none of it is promised for a date.
- **The TRINETRA view** (`SUDARSHAN_SIGNALS`). v0.15.0's notes said not to switch it on until the
  server watch checks the TRINETRA reader; this release adds that check (above). The steps are in
  `sudarshan/README.md` under "The TRINETRA view" and "The letterbox's one-time set-up";
  TRINETRA's operators have a step of their own. If you switch it on, tell the next work session
  first: the checks for the view's first day are not in these notes.
- **Charts across devices** (`SUDARSHAN_CHARTS_SYNC`), unchanged from v0.15.0, whose notes give the
  steps: the app's setting, one nginx line and a restart of OpenAlgo.
- **A reversal back, judged on fills** (`SUDARSHAN_REVERSAL_FROM_FILLS`), still not written, which
  means off. Leave it so until the first Live day's check in v0.15.0's notes has told you how late
  Upstox's positions run.
- **Market alerts** are on or off as you set them in the alerts' own settings on the server; this
  release does not touch that. The family view stays off (above).

### What you must do
- **Publish after the close.** Published on Monday 23 Nov after 15:30, it installs after 16:00
  that day. Published on Tuesday 24 Nov, a market holiday, it installs at the deploy timer's next
  run (every ten minutes) after the release's build has finished, if the server's holiday list has
  that day; if it does not, the install waits until 16:00. Either way, Wednesday 25 Nov is its first
  trading day.
- **Nothing on the server.** No setting is added or changed. Leave `SUDARSHAN_SIGNALS`,
  `SUDARSHAN_CHARTS_SYNC` and `SUDARSHAN_REVERSAL_FROM_FILLS` as shipped, unless you choose the
  TRINETRA view as above.
- **If Telegram reminds you about the alert links after the install,** nothing stopped working;
  install the nginx lines before your first Automation strategy (above).
- **Once after the install, on the phone.** Only the order ticket check places an order, in
  analyzer mode.
  - System page: "Upstox read-only token (Analytics Token)" says "Not checked yet". Open the
    Upstox tab once, until your holdings show; the line then says "Accepted by Upstox when your
    holdings or positions were last read", with that time. If it ever says "Not accepted", do not
    create a new token: look on the Upstox developer page first, as its sentence says, and tell
    the next work session.
  - System page, Services: "TRINETRA reader" says "Answering. The TRINETRA view is switched off."
  - Reports: tap "Build the records pack now", then download the pack. `00-read-first.pdf` lists
    the files; `orders.csv` has this year's orders, no API key and no line for a switch between
    Live and analyzer mode; `risk-history.csv` starts about 90 days back.
  - Upstox tab, Allocation: the Class bars, and the Sector bars, each add up to the holdings value.
    In market hours they move; after the close the line says "Market closed".
  - Upstox tab, Performance: "Not counted" lists only shares you bought before the trade history
    begins, or received without a trade.
  - Profile, Display: turn on "International number grouping": the row's sample and the
    dashboard's figures change from the Indian grouping (12,34,567.89) to the international
    (1,234,567.89). Turn it off again.
  - Profile, Display: turn on "Compact rows" and "Larger text"; open the watchlist and Positions,
    upright and on its side: nothing scrolls sideways and every button is easy to tap, and the top
    bar shows the name in both scripts and the mode chip whole. Then set them as you like.
  - In analyzer mode, on a trading day, with "Larger text" on: open Buy on a NIFTY option. The
    title shows the whole symbol, "Total qty" is whole, Lots and Shares sit inside the ticket, and
    the line beside Place shows the whole order. Place once: it goes to the Sandbox, once. This is
    the one order this release asks for, because the ticket's layout changed; what it sends did
    not.
  - Watchlist: type a note in a symbol's sheet and close it with Back: "Note saved" shows, the row
    gets its note mark, and the note is there when you open the sheet again.
  - Automation, in analyzer mode, with a Sandbox strategy holding a position: in market hours the
    card's P&L moves with ticks, says "Real-time" and matches Positions for that contract; after the
    close it says "Read at" and a time. Tap Stop, then "Stop new entries": the sheet closes at once
    and the card keeps its P&L line. Start the strategy again.
- **Later, once each.**
  - The first Sunday's week in review: the "Against NIFTY 50" line as before. If it is missing,
    tell the next work session: that week can be built again after Monday 09:15, from the feed.
  - The day after you buy shares for delivery: compare that share on the Upstox tab with the
    Upstox app. If the tab counts more shares than the app holds, tell the next work session.
  - Once the family view is on: a member with quantities hidden sees LONG or SHORT on each open
    position, and no quantity.
  - 4 April 2027, after 07:10: Reports shows the Tax pack and the Records pack for 2026-27, both
    built that morning.
  - Optional, on the server, any evening after a trading day:
    `sudo journalctl -u sudarshan-portfolio -n 2000 --no-pager | grep "Analytics Token probe"`.
    Send the lines to the next work session: they say whether Upstox lets this token read the
    day's orders and trades (below). They carry no token or key.

### What is refused now that used to be accepted
- **A report's file larger than about 6 MB, on Download** (in practice only a very large Records
  pack; a usual one is 1 to 2 MB): it is refused at once, saying it is larger than the Reports page
  can download and that it is in the server's backups, to be copied from the server. Before, such
  a file was read whole and then answered "try the download again later". A Records pack that
  large says the same in its text on the Reports page.
- Nothing else that worked before is refused by this release.

### Still to check, or not modelled
- **Nothing in this release has run on your server.** The builders ran each part against a
  simulated Upstox and the Sandbox in a throwaway copy; the reviewers opened the phone screens in a
  test browser at phone sizes. Nobody has used it on a real phone yet.
- **The token line's first verdict** comes at the first read after the install: when you open the
  Upstox tab, or else after Wednesday's close (Tuesday is a holiday).
- **Whether Upstox lets this token read the day's orders and trades is still not known.** If
  Upstox refuses this token one of its reads other than holdings and positions (the day's trades,
  which the journal reads every evening, or Upstox's reports or corporate actions), the Upstox tab
  keeps showing your holdings and positions, but its funds, MTF, reports and Performance pause until
  the token is changed or the next release installs, and they say "Upstox did not accept
  SUDARSHAN's read-only token" while the System page still says it is accepted; the closing records
  then lose their funds figure. v0.15.0 paused the whole Upstox tab in that case, so this is no
  worse. If you see that sentence while the System page says the token is accepted, do not create a
  new token; tell the next work session. The next release pauses only the read that was refused.
- **A Records pack built while one of its stores could not be read** says so only on its first
  page; nothing is sent on Telegram. The pack is not announced either: you find it in Reports.
- **Upstox tab:** whether Upstox's holdings already count the shares bought the day before is not
  verified. The tab adds the shares still settling to the ones held, so if Upstox counts them as
  held already, the day after a delivery purchase they are counted twice (the check above). A class
  or sector can be given only where a holding is added to one of your own tabs, so a share held
  only at Upstox stays "Not classified" for now. Shares that left without a trade (an off-market
  transfer, a buyback, a merger) are valued at what is still held, said in words; their money is
  not in the return.
- **Grouping:** the server's messages, the Trading page's watchlist and chart, and some Tools
  figures keep the Indian way, as the Display row says.
- **On a 320 px phone with "Larger text",** the order ticket's first screen holds only the side and
  the quantity; scroll to reach the price type, the product and the price. The line beside Place
  always shows the whole order.
- **A note kept after a refused save** waits in its sheet for the rest of the visit; a reload of the
  page drops it.
- **After the phone wakes,** a connection that is still signed in can show figures as updated
  without saying "Reconnecting" until the old connection closes. That was so before this release
  too.
- **Compact rows** changes only the watchlist rows and the books' cards. A few small buttons from
  OpenAlgo (the Profile page's tabs, the wide Positions and Holdings pages' buttons) are under
  finger size at either setting, as they were before.
- **The Automation card's Live side** has not met a real Upstox book: Live automation is not
  allowed yet.
- **Week in review:** on Sunday the feed's last close is the day before the week's last, so a close
  the portfolio missed leaves the index out until the week is built again after Monday's open.
- **A note** emptied and closed is not removed; use Save to clear it.
- **Not in this release:** Live automation and Protect in Live.

### Reviews
- **The server review said: publish yes, after one fix,** with no order path changed and family
  privacy holding. The fix: the token line could have called a working token refused, judging it
  from reads Upstox may not allow this token at all. The server fix round made it, cut the
  Automation page's wait on Upstox (it could have waited up to two minutes, Stop included), and
  closed three smaller points in the Records pack and one in a test.
- **The phone review said: publish yes, after two fixes,** both only with Larger text on, with no
  new order path. The phone fix round made both and closed the review's eight smaller points
  (below); what an order sends did not change.
- **A verifier then checked both fix rounds against the reviews: publish yes.** Every finding is
  fixed and no order path changed. It sent the same orders through the old and the new order
  ticket, at both text sizes and both groupings, and every order matched; it ran the phone checks
  three times with the settings stored before the page loads. It found nothing that holds the
  release. Its points (the paused reads above, a refused holdings read that nothing asks again
  until the token changes, and two smaller wording and layout points) go to the next release.

### The phone fix round
- **With "Larger text" on, the top bar keeps its usual size.** The name in both scripts and the Live
  or Analyze chip stay whole on every phone, also with the kill switch on, and a phone held sideways
  no longer scrolls sideways.
- **The order ticket shows every figure and button whole** on narrow phones and with "Larger text":
  the title wraps the whole symbol, "Total qty", Lots and Shares stay inside the ticket, and bid and
  ask each take half the quote row. What an order sends is unchanged.
- **International grouping now also covers the dock under the Trading page's chart** and the
  ticket's quantities and sizes.
- **Open interest at the edge of a unit reads "1.00 M" or "1.00 Cr",** not "1,000 k" or "100.0 L".
- **A note that could not be saved after you closed a symbol's sheet is no longer lost.** A message
  says why ("Note not saved:" and the reason), and the note waits in the sheet when you open the
  symbol again.
- **On the Automation page, a strategy's P&L turns grey when its prices stop during market hours,**
  as on Positions; after the close it keeps its colour, with "Read at".
- **Allocation bars and the position and holding cards no longer cut a name or a price.**
- Two phone checks that sometimes failed in the work session, after the phone wakes, now wait for
  the old connection to close; the screen itself is unchanged.

## v0.15.0 (16 Nov 2026)

Four things. **Live closes are sized more carefully:** the scalping terminal's Close, Close all and
auto-exit, and the strategy module's exits, are now checked against Upstox's orders as well as its
positions before they are sent, so a close can no longer go out a second time and reverse a
position while Upstox's positions run late. The price of that care: when Upstox does not answer in
time, no close is sent, and you are told. **This release switches Goals and the full exports on**
(`SUDARSHAN_PORTFOLIO_GOALS` is set to `on`): they read and work figures out, and place no order.
**Two small additions are on:** a charges estimate in the order ticket, and a trade's buys and
sells marked on the phone chart. **Two larger parts ship switched off:** the TRINETRA view
(`SUDARSHAN_SIGNALS` is set to `off`) and charts across devices (`SUDARSHAN_CHARTS_SYNC` is set to
`off`). A third switch, `SUDARSHAN_REVERSAL_FROM_FILLS`, is not written at all, which means off.
No new order code is on: the two new entry points open the order ticket you already use. It
includes everything in v0.14.0. **Publish only after v0.14.0 has installed and run one trading
day.**

### What changes for you from the day you install it
- **Portfolio gains Goals, and "Export this tab" offers every view.** Goals is empty ("No goal
  yet") until you add one. Export now offers holdings, entries, performance, allocation and income
  of one of your own tabs, as CSV or PDF. Family members see no goal and cannot export.
- **The order ticket shows "Charges est. Rs x"** under the margin line, with the parts on a tap.
  It is always an estimate.
- **"See on chart" on a trade in the Journal** opens the phone chart with the trade's buys
  tagged B and its sells tagged S, and the tags follow new fills while the chart is open.
- **The trading terminal opens your saved layout at once,** even on a slow line.
- **A new menu entry, TRINETRA, under Analyse.** The page says "The TRINETRA view is switched
  off." The Dashboard and the NIFTY chart look as before.
- **Two new bot commands in your own chat: `/server` and `/trinetra`.** `/server` says what the
  server's health checks last saw. `/trinetra` answers "The TRINETRA view is switched off." Neither
  changes anything, and neither answers in a group or in a family member's chat.
- **In Live, a scalping close or a strategy exit can now be held back,** with a sentence that says
  why (below). In analyzer mode the scalping terminal and the strategy module's sandbox runs work
  exactly as before.
- **A Live strategy exit that is held back reaches you on Telegram** (below). This needs your bot
  started and your account linked, as the order alerts do.
- **The kill switch's Exit all names every position it left open** ("Still open: NIFTY 25900
  CE. ...") and never reads as a success over one.
- **The install** adds the three settings lines below, starts a small idle service for the
  TRINETRA view (`sudarshan-signals`, which reads nothing while the view is off), moves the
  screener's own file one step, and makes an empty file for chart documents. The copy the install
  takes first is the rollback.
- **The screener stays switched off, as it is.** Its changes in this release (below) show once
  you switch it on.

### Live closes and exits: what is checked now
- **Which closes:** in Live, the scalping terminal's Close, Close all and the trailing stop's
  auto-exit, and every exit of a strategy run (stop loss, target, trailing stop, square-off, an
  exit alert). The app's own Exit and Exit all already worked this way.
- **If an earlier exit has already filled** and Upstox's positions do not show it yet, the close
  is not sent and says so: "Upstox's orders show ... is already closed ..., so no exit was sent."
  Before this release such a close could go a second time and leave you holding the other side.
- **If only part of the position is still held,** only that part is closed. Never more than was
  asked.
- **If a market order is still working on the closing side,** the close is not sent, and the
  sentence names the working order.
- **If Upstox does not send its orders or positions in time,** or the figures do not add up, no
  close is sent. On the scalping terminal the sentence is on screen (the auto-exit's is in the
  terminal's log) and says to close from the Upstox app or try again in a minute. Where SUDARSHAN
  keeps trying that exit itself (a strategy run's Stop, Close leg or exit alert, and a scalping
  close when a stop loss or target is set on that position), the sentence says to close in the
  Upstox app with a market order and never to leave a limit order waiting there.
- **For a strategy run, you are told on Telegram.** The first time an exit is held because the
  position size could not be confirmed: "Exit NOT sent (Live)", with the strategy, the leg, the
  instrument and what made the exit due. SUDARSHAN keeps trying. While it lasts you are told
  again ("Exit still NOT sent (Live), 3 min now"): every minute for the first 5 minutes, every 5
  minutes until 30, then every 15. You are told once when the exit goes ("Exit sent (Live) ...
  Check Orders for its fill."), even after a gap in the price feed. Each message says: if you
  want out now, close it in the Upstox app with a market order, and SUDARSHAN then sends nothing;
  do not leave a limit order waiting there, because SUDARSHAN's exit can still go and both would
  fill. The run's Events tab shows the hold once, in red.
- **If Upstox shows no position for a leg the run still lists as open,** you are told that once:
  no exit was sent and none is needed. The run cannot close such a leg; check Positions in the
  Upstox app, then close the run from its page.
- **A hold that is only a wait for another exit** (one being placed, an earlier one not seen
  ended, a market order working on the closing side) is one line in the Events tab and no
  Telegram message.
- **A TradingView order to a size your positions already show:** when today's fills say the
  position is a different size, it now answers "Upstox's positions do not show your latest fills
  in ... yet ... it was not sent", where it used to say no action was needed. Nothing more is sent
  than before. When Upstox's order list is slow this answer can come up to 4 seconds later, and a
  following alert for the same symbol waits behind it.

### What Goals and Export do
- **A goal** is a target, a date and the tabs that count towards it, or an amount you type. Each
  card shows how far along it is and what to add at each month's end, rounded up to the rupee, at
  the return you assume (10% a year unless you set another). It says "On track without adding
  more" when what is there already grows to the target.
- **A goal on tabs moves with prices** and says "Real-time" while ticks arrive, "Market closed"
  after the close. A goal that counts only holdings with no live price (gold, a plot) says it does
  not move during the day. A goal with a typed amount says it does not move with prices.
- **A goal past its date** says so and what is still to be added; choose a new date to see a
  monthly amount again. Within its last month it says "less than a month left".
- **If a tab a goal counts is deleted,** the card says so and the tab counts as nothing until you
  untick it in the goal. An archived tab still counts.
- **Export:** always the whole tab, as of that minute. In the PDF every gain or loss has its sign
  and the word PROFIT, LOSS or FLAT; a holding with no price yet reads "no price".
- **The entries CSV reads back** through Import into a tab of the same portfolio, now also for
  gold, property, deposits and other holdings you named yourself. It holds entries only: the list
  of holdings, the values you typed for them, loans and drafts are not in the file.
- **Correction to v0.5.0,** which said "Export gives a CSV that reads back to the same entries":
  until this release that held for listed shares and funds only.

### The charges line and the trade marks
- **"Charges est. Rs x"** is read when the ticket opens and again shortly after you change the
  order. It comes from the journal's rate card, with brokerage taken as Rs 30 an executed order.
  Upstox's contract note has the actual charges. "not read" means the journal did not answer, not
  zero; "not estimated for this exchange" means the card has no rate for it. The line changes
  nothing the ticket sends.
- **The marks** are small tags, B in blue under a buy's candle and S in red over a sell's, on
  1-minute, 5-minute or daily candles chosen by the trade's length. They stay the same size
  whatever the zoom. Tap a tag to see the fill's time, quantity and price; the entry price is
  written on the chart only where the candles are wide enough.
- **The marks follow fills.** Exit or add from that chart and the new tag appears within a few
  seconds, without leaving the chart. They are read again when an order of that instrument
  changes, when the app's connection comes back and when you return to the page; a mark that came
  due while the phone was locked appears when you come back, and a steady stream of order
  changes delays a new mark by about 10 seconds at most. If that read fails, the chart keeps its
  marks and says "Marks as of" with the time.
- **A fill is shown on its own candle only.** Until that candle has loaded the chart says "1 fill
  is outside the loaded candles." and lays the tag when the candle opens. A trade older than the
  loaded history is shown on daily candles with a sentence.
- **Opening the same instrument without a trade** shows no tags and your usual timeframe.

### What ships switched off, and how you would switch each on
Nothing below changes anything until you switch it on, and none of it is promised for a date.
- **The TRINETRA view** (`SUDARSHAN_SIGNALS`). Once on, TRINETRA hands its readings over by
  writing small files into a folder only SUDARSHAN reads; SUDARSHAN never opens anything of
  TRINETRA's. The page then shows the readings for NIFTY and BANKNIFTY with their age, a Why in
  English, Hinglish or Gujarati, a timeline and a Performance tab; changes reach your bot; the
  08:45 brief gains two lines. **Do not switch it on with this release:** the server watch does not
  check the TRINETRA reader yet, so if it stopped nothing would tell you. A later release adds
  that. The steps, for then, are in `sudarshan/README.md` under "The TRINETRA view" and "The
  letterbox's one-time set-up"; TRINETRA's operators have a step of their own.
- **Charts across devices** (`SUDARSHAN_CHARTS_SYNC`). Once on, your phone chart's drawings and
  indicators and the trading terminal's saved layouts are kept on your server, so every phone and
  browser you sign in on shows the same ones; each device keeps working on its own copy while it
  is offline. To switch it on: set the line to `on` in the app's settings ("OpenAlgo settings that
  ship with a release" in `sudarshan/README.md` says how a value of yours is kept), add
  `client_max_body_size 6m;` for the charts address in SUDARSHAN's own nginx site, test and reload
  nginx, and restart OpenAlgo. Without the nginx line a large set of layouts is refused and the
  device keeps its copy and says so. What it stores is described in `sudarshan/charts/README.md`.
  If a drawing was changed on two devices at once, the chart shows the newer copy and says so,
  with "Use this phone's copy"; that phone's copy is kept through a reload until you use it or
  dismiss the note. The trading terminal says which layout was kept until you dismiss it.
- **A reversal back, judged on fills** (`SUDARSHAN_REVERSAL_FROM_FILLS`). With it on, a
  TradingView order that reduces or crosses the position your fills show is sent while Upstox's
  positions still run late, under the same one-at-a-time checks as every reversal. It sends an
  order that is not sent today, so leave it unset until the first Live day's check below has told
  you how late the positions run. No README section names it yet: ask the next work session to
  set it with you.

### The screener, once you switch it on
- An option-strikes screen follows the index through the day: its strikes are placed again at
  09:16 and whenever the index nears the edge of the strikes being watched.
- A screen that looks at one of your watchlists picks up what you add or remove at its next check.
- "Not checked" on a screen's results opens to groups: how many instruments, why, and which. Not
  checked is never counted as a miss.
- "Download CSV" under any check's results.
- The Dashboard's Screener card shows how many screener alerts you have not looked at and on
  which screen. Opening the screen clears them.

### What you must do
- **Nothing when you publish.** The install adds `SUDARSHAN_PORTFOLIO_GOALS='on'`,
  `SUDARSHAN_SIGNALS='off'` and `SUDARSHAN_CHARTS_SYNC='off'` to the app's settings. A value of
  your own for any of them is kept: set goals to `off` and it stays off through later releases.
- **Leave `SUDARSHAN_SIGNALS`, `SUDARSHAN_CHARTS_SYNC` and `SUDARSHAN_REVERSAL_FROM_FILLS` as
  shipped.**
- **Once, in Telegram:** send BotFather the command list again, so `/server` and `/trinetra` show
  in the bot's menu. The list is in `sudarshan/README.md` under "The Telegram bot's name and
  picture", step 5.
- **Once, check the bot is started and your account linked:** `/killswitch` answers with its
  status. The held-exit message uses the same path. If the bot is stopped, the Events tab's line
  is the only notice of a held exit.
- **In analyzer mode, once each.** Nothing here reaches Upstox, and each of the first three
  should look exactly as it did before this release.
  - Scalping terminal: buy one lot of a NIFTY option, tap Close, then Close again and Close all.
    The first closes it; the next two say there is nothing to close.
  - Strategy module, a sandbox run with one leg: let its stop fire or close the leg from the
    page, then stop the run, tapping Stop twice quickly. One exit, the run stops, no "Exit NOT
    sent" line in Events and no Telegram message about a held exit.
  - Kill switch with Exit all ticked while one sandbox position is open, then resume. The same
    report as before.
  - Phone chart, BUY: the ticket shows "Charges est. Rs x" under the margin line. Change the
    quantity: "updating", then a new figure. Open the parts. Place once: one order goes to the
    sandbox, as before.
  - Journal, an open trade, "See on chart": a blue B tag under the entry candle. Tap it: the
    sheet shows the time, Bought, the quantity and the price.
  - From that chart, exit the position with the usual SELL ticket. Within about five seconds a
    red S tag appears on the exit candle without leaving the chart. It is the ticket you already
    use, not a new order action.
  - Open the same instrument from the watchlist: no tags, and your usual timeframe.
- **Goals and Export, once each.** No order is involved.
  - Add a goal on a tab with listed shares, in market hours: the bar and the amount move with
    prices and the card says "Real-time"; after 15:30 it says "Market closed". Tap the pencil,
    change the date, save. Leave the view open five minutes: the phone stays cool.
  - One goal by hand: target, months and return into any SIP calculator set to month-end
    payments. The amount must match to the rupee, rounded up.
  - Type a target with extra zeros, above Rs 1,000 crore: it is refused with a sentence.
  - Export Holdings as PDF: Value, Cost and Unrealised gain equal the tab's screen at that
    minute. Export Performance as CSV into a spreadsheet: Gujarati reads, numbers are numbers, a
    loss is negative.
  - Export Entries of a tab holding gold, and import the file into a new empty tab of the same
    portfolio: every row is new.
  - On a family member's phone: no Goals, no Export.
- **TRINETRA, as shipped:** Menu, Analyse, TRINETRA says "The TRINETRA view is switched off." If
  it says the reader is not answering, tell the next work session. Leave the app for a minute
  and return: still that page, and nothing changes. `/trinetra` in your own chat says the same,
  and the next 08:45 brief has no TRINETRA line.
- **Charts, as shipped:** draw a line on the phone chart, leave and come back: it is there. The
  trading terminal opens its saved layout at once, and Workspaces says "in this browser".
- **On the first Live day, at one lot.** These are the paths this release changes.
  - Exit a position from the app, then tap Close for it on the scalping terminal while the
    terminal still shows it. You should see "Upstox's orders show ... is already closed ..., so no
    exit was sent", and Positions stays flat.
  - Note how long the scalping terminal keeps showing the closed position. That is how late
    Upstox's positions run, and it decides the reversal switch above.
  - If you run a Live strategy that day and a stop fires: one exit in Orders, and no "Exit NOT
    sent" message. If such a message does come, close the position in the Upstox app with a
    market order and tell the next work session what the message said.

### What is refused now that used to be accepted
- **In Live, a scalping close or a strategy exit** when Upstox's orders show nothing left to
  close, when a market order still works on the closing side, or when the size cannot be
  confirmed. Each with its sentence; nothing is sent.
- **A TradingView order to a size your positions already show, while today's fills say
  otherwise:** it is answered as not sent, with the sentence above, where it used to be answered
  as needing no action. If your alerts' sender treats a refusal as a failure, you will see it
  there.
- **A goal's target above Rs 1,000 crore,** when you save.
- **In an import:** two holdings of one name, by name. A holding you named like a listed symbol
  is read by its name only on a row with no exchange and no ISIN, and is refused there with a
  sentence if the symbol is a listed one.
- **Once the screener is on:** a screen that would take the screener past the 320 instruments it
  can follow is refused when you save it Active, resume it or change its list, and the sentence
  says how far over. A ready-made screen added past the limit is added Paused, with the reason.

### Still to check, or not modelled
- **Nothing in this release has run on your server or in Live.** The builders ran the order paths
  against a simulated Upstox whose positions run 60 seconds late, and the sandbox in a throwaway
  copy. The first Live day's checks above are the first real run.
- **Reviews.** The server review said: publish yes, after one fix (a held Live strategy stop was
  told only in the Events tab, on every tick). The server fix round closed that, cleared two
  faults in the TRINETRA reader's folder handling, and quieted the notice for a leg the account
  no longer holds. The phone review said: publish yes, goals on yes, with no blocker. The phone
  fix round closed all eleven of its findings: the trade marks (they now follow fills, sit on
  their own candles and are readable tags), the terminal's wait before it restored a layout, and
  four faults in the two parts that ship off. A second review checked both fix rounds and said:
  publish yes, after one change of words (the held-exit message sent you to the Upstox app
  without saying that a limit order left there could fill beside SUDARSHAN's own exit). Two more
  small fix rounds made that change, gave the same warning to every other sentence that sends you
  to the app while SUDARSHAN keeps trying, slowed the reminders and closed seven smaller points;
  those two rounds have no review of their own. Goals had a review that
  said do not switch on (the Goals view redrew without end and a tap then failed), a fix round,
  and a re-check that said yes; the one import fault the re-check found was fixed after it and has
  no review of its own.
- **A new check on every change.** Upstream's own tests for the strategy module, the scalping
  terminal and the Upstox order code now run on every SUDARSHAN check, along with the tests that
  prove the app stays responsive under the default web server. Nothing for you to do.
- **A held strategy exit that lasts** still writes one order row about every 2 seconds in the
  run's order list while SUDARSHAN keeps trying: about 11,000 rows in a full session for one leg.
- **Several legs held at once** send one Telegram message each.
- **When a message says to close in the Upstox app, use a market order there.** SUDARSHAN sees a
  market close and then sends nothing; a limit order resting there is not counted as an exit on
  its way. Only the words warn you of this today; counting such an order is a later change.
- **A run whose leg the account no longer holds** (two runs on opposite sides of one contract in
  one product, a close made in the Upstox app, an exit made smaller) keeps that leg open and can
  never close it. The account is right; the run is wrong. Close such a run from its page.
- **A scalping close within 2 seconds of a "nothing left to close" answer** for the same contract
  and side gets the same answer without a new read, even if a new entry filled in between. Wait
  and tap again.
- **A plain entry order repeated while Upstox's positions run late,** sent from outside the
  Automation page (an alert that carries your API key, a script), still goes twice.
- **Charges:** an estimate only. Brokerage is taken as Rs 30 an order until you confirm your
  plan's rate; the depository charge and some smaller rows are not on the rate card; the card's
  rates are still to be verified against a contract note.
- **Trade marks:** an open trade's chart opens on its entry; if the entry is more than about 20
  candles back, the newest candle, where an exit lands, is off screen until you scroll. In
  analyzer mode, a resting order that the sandbox fills later may show its tag only when you
  return to the app or open the chart again.
- **Charts across devices** has not been run in a browser with the switch on beyond the
  conflict note itself: a phone's set-aside copy surviving a reload is covered by unit tests
  only.
- **Goals:** a goal counts a tab's value before its loans. The assumed return is yours, not a
  forecast, and payments are taken at month ends. The percentage is cut, not rounded: 23.19% shows
  as 23.1%, and 100% appears only when the target is reached. Months are whole at a month end: 31
  December to 30 June is 6 months.
- **Export:** a fresh server does not get your typed holdings from the entries file; add them
  first under the same names. The PDF lists month-end values and the 400 newest entries; the CSV
  has all. A tab named only in Gujarati or Hindi is headed "Tab" and its number in the PDF. The
  Upstox tab has no export here; use Reports.
- **The screener's changes have not run on your server,** because the screener has never been
  switched on there.
- **Not in this release:** Live automation and Protect in Live.

## v0.14.0 (16 Nov 2026)

Two things. **Automation, in the Sandbox only:** a TradingView strategy's alerts reach SUDARSHAN
through a link of its own, with no API key in TradingView, and each alert becomes at most one order
(`SUDARSHAN_AUTOMATION` is set to `sandbox`). Every strategy trades in the Sandbox, whatever mode
the app is in, and Live cannot be chosen. **Live automation waits for a later release,** after the
release that moves the risk guard to Live orders and after its drill. With it comes **Protect**, one
sell order on a holding, **in the Sandbox only** (`SUDARSHAN_GTT_PROTECT` is set to `sandbox`).
**And this release switches the Calendar, dividends and Risk on**
(`SUDARSHAN_PORTFOLIO_INSIGHTS` is set to `on`): they read and work figures out, and a bonus or
split changes your tax lots only when you confirm it. Goals and the PDF exports stay off. It
includes everything in v0.13.0. **Publish only after v0.13.0 has installed and run one trading
day.**

### What changes for you from the day you install it
- **A new menu entry, Automation, under Automate.** It is empty until you make a strategy. Nothing
  changes for the TradingView alerts you run today: an alert that carries your API key works as
  before. The TradingView page now points strategies to Automation.
- **Portfolio gains Calendar and Risk, and the Tax view's Dividends card comes on.** Calendar and
  Dividends are empty until the first read, that night after 23:45. Until then the Calendar says
  when that read is.
- **Protect appears on a holding's sheet in Analyze mode,** and nowhere in Live.
- **Until the nginx lines below are installed,** Telegram reminds you once per release that the
  alert links can be reached from any address. It is a reminder: it never stops an install.
- **A stock option or stock future in its expiry week** says, in the order ticket and on the
  position's card, that it is settled by delivery if held to expiry. An index contract never does.
- **The wide Trades, Positions, Holdings and GTT tables** use the phone cards' colours, each with a
  word, a sign or an arrow.
- **A GTT change that the Sandbox refuses** now shows its reason. Before, it read "not confirmed".
- **The install makes Automation's own file** and adds three lines to the app's settings (below).

### What Automation does, in the Sandbox
- **A link per strategy.** The alert message carries no secret; the link is the secret, and the
  server keeps only a fingerprint of it. Keep a link as private as a password. "New link" ends the
  old one.
- **Every alert says where the strategy should be after it** (long, short or flat). The same alert
  delivered twice is handled once. An alert older than the newest one applied is not applied. A
  late alert (30 seconds, yours to set per strategy) that would open, add or reverse is not sent; a
  late exit still goes.
- **The size is yours:** fixed lots or shares, or the chart's own position size times your
  multiplier, up to your cap, always in whole lots.
- **A strategy can trade options, and then it only buys.** A long alert buys a call, a short alert
  buys a put, a flat alert sells what was bought. You choose the expiry (nearest, next, this month)
  and the strike (at the money, or 1 to 10 strikes in or out). Turning the other way is two orders:
  the held option's sale first, and the new one only if that sale was placed. Placed is not filled:
  the log says to check both in Orders. On expiry day an intraday entry takes the expiring contract
  and says "expires today"; a carry strategy takes the next expiry from the morning.
- **A strategy only closes what it opened.** A flat alert while it holds nothing sends nothing, so
  it never closes a position you opened yourself. An exit goes to the contract that was entered.
- **An intraday strategy starts each day holding nothing.** Its first alert of the day says that
  yesterday's position was closed before the session ended, and an option strategy then picks
  today's strike. The page never shows yesterday's intraday position as held.
- **One switch per strategy:** Start; Stop, where its exit alerts still go; and Stop everything.
  `/auto` on Telegram lists, stops and starts a strategy from your own chat.
- **If an order went and SUDARSHAN could not record the result,** you are told at once on Telegram.
  The next alert reads the strategy's position again before anything is sent. While that cannot be
  read, no new entry is sent and an exit still goes; you are told again each further day.
- **The page:** a card per strategy with what it holds and its last alert; a Log; a Check sheet
  that says what a pasted alert message would send, and sends nothing; a line when an Active
  strategy has had no alert for 3 trading days; and "Other automation on this server", which lists
  a running Python script. The alert log keeps 90 days.
- **TradingView's own addresses are never put on the ban list by the app's automatic bans.** A ban
  you set by hand still works, and the page says when one is in the way.
- **Built for Live, and doing nothing yet:** a Live strategy's new entry is sized from what Upstox's
  orders show was filled, not only from its positions list, which can run up to a minute late.

### What Protect does, in Analyze mode
- **On a holding's sheet: "sell these shares if the price falls to X"** (or rises to X). One GTT,
  for shares held for delivery, one per holding, never on futures or options. In this release it
  always goes to the Sandbox, whatever mode the app is in when it arrives.
- **The side you confirm is the side that is placed.** If the price has already reached your price,
  Protect is not placed and says why. It takes a price at least 0.5% from the last price.
- **It places a limit order at your price when the price is reached,** so in a fast fall it may not
  fill. Change and Remove are on the same sheet; Sell on a protected holding asks about the Protect
  first; the kill switch cancels it with every other GTT.

### What the Calendar, Dividends and Risk do
- **Calendar:** dividends, bonus issues, splits and rights issues of your shares, 90 days back and
  180 ahead, read from Upstox every night after 23:45, never in market hours. After a night Upstox
  refused, it says so and when SUDARSHAN tries again. Rights issues are only listed.
- **To confirm:** a bonus or split never changes your lots by itself. It is asked about only where
  you held the share on its day, with your quantity and a button for the other way round. One you
  already decided is never asked again, however Upstox lists it later.
- **Confirmed:** every bonus and split you confirmed for the Upstox account is listed under
  Confirmed in the Calendar, whatever its date and even when Upstox no longer lists it. "Change
  what I confirmed" there offers the same choices To confirm did.
- **Check:** every night the tax lots are compared with your Upstox holdings. Where the lots would
  agree with your holdings if a bonus or split were read the other way round, SUDARSHAN offers that
  as one tap. It never offers to remove one unless the same event was applied twice (two applied
  bonuses or splits of one share, at the same ratio, within 60 days of each other). Where holdings
  still show the quantity from before a bonus or split, it says Upstox may not have credited the
  new shares yet, and offers nothing. A Check row whose reading neither way agrees, or that names
  one you left out, leads to Confirmed. The Check card now says: confirm a bonus or split in the
  Calendar; do not add a purchase for it.
- **Dividends (in Tax):** the amount expected on what you held the day before the ex-date.
  "Credited" is only what you confirm from your bank. A dividend from before SUDARSHAN kept your
  closing record (October 2026) is listed under "Not counted", in no total, until you confirm it.
  A company likely to deduct tax (over Rs 10,000 from it in the year) is flagged, with about how
  much.
- **Risk:** largest fall, volatility, Sharpe, Sortino, Calmar, concentration (15% a holding, 35% a
  sector, yours to change), overlap between tabs and an emergency-fund check, on your own tabs. The
  concentration bars move with prices, and a bar never reads across your limit.
- **The tax paper** now names bonuses and splits you have not confirmed, says one still to come is
  coming, and names shares in its notes.
- **A share Upstox will not list events for** no longer makes the night read as failed. It is
  retried each night after the others; its events stay missing until Upstox answers.
- **Family members see none of this.**

### What you must do
- **Nothing when you publish.** The install adds `SUDARSHAN_AUTOMATION='sandbox'`,
  `SUDARSHAN_GTT_PROTECT='sandbox'` and `SUDARSHAN_PORTFOLIO_INSIGHTS='on'` to the app's settings. A
  value of your own for any of them is kept: set one to `off` and it stays off through later
  releases.
- **Once, on the server, before your first strategy.** Outside market hours, in this order; stop at
  the first step that does not show what it should. The lines to paste are in `sudarshan/README.md`
  under "The fence around the alert links" and "Automation: TradingView alerts".
  1. **The nginx lines that fence the alert links:** two files to copy, one include line in
     SUDARSHAN's own site, then `sudo nginx -t && sudo systemctl reload nginx`. You should see
     "test is successful"; and from a phone browser, your address followed by
     `/strategy/webhook/x` shows nginx's plain "404 Not Found". From then on only TradingView's
     four sender addresses reach an alert link.
  2. **The presence check:** after each install the deploy looks for those lines by itself. You
     should see no more reminder on Telegram from the next release on.
  3. **`TRUST_PROXY_HEADERS` on, with its three header-clearing lines,** as the README gives them,
     and only with step 1 done. Without it the app sees every alert as coming from the server
     itself and refuses it; the Automation page says so when that has happened.
  4. **Order mode Auto.** Automation does not use Semi-Auto and says so.
- **A link per strategy.** Automation, New strategy: it starts in the Sandbox, Stopped. Copy its
  message and its link. Paste the message into Check with sample values and read what it would
  send. In TradingView, on the strategy's chart: add an alert on the strategy, order fills only,
  the message as copied, the link as the webhook address. Then Start. Use the message exactly as
  the page gives it.
- **Do not make a new API key yet.** One new key, once, comes with the Live release.
- **In Analyze mode, once each.** Nothing here reaches Upstox.
  - One real alert arrives, and its sender in the log is one of TradingView's four, never the
    server itself.
  - A future strategy: long (one sandbox order, the card shows Long 65); the same alert again
    ("already handled", no second order); flat (closes); flat again with a new time ("holds no
    position of its own. Nothing to send."); long, then short one second later (one reversal,
    short 65).
  - Your own position is left alone: with the strategy holding nothing, buy the same contract by
    hand in the Sandbox and send a flat alert. Nothing is sent and your position stays.
  - The order mode: with a strategy Active, switch to Semi-Auto and send a long alert. It is
    refused with its sentence and nothing is in the Action Center. Switch back to Auto.
  - A wrong time: one flat alert with its time set a day ahead says the time is ahead of the
    server's clock; a normal long alert after it is applied.
  - The switch: Stop with a position held, then a flat alert closes it. Stop everything: an alert
    is ignored and said once. New link: the old link stops working.
  - The kill switch on: a long alert is refused with its sentence and a flat alert closes. Off
    again. `/auto` on Telegram lists and stops a strategy.
  - An option strategy, intraday, across two days. Day 1: long buys the call; a short alert sells
    the call, then buys the put, and the line says both were placed. Leave the put into the close.
    Day 2: the first long alert says yesterday's position was closed and buys today's call, one
    order.
  - An option strategy on an expiry Tuesday: an entry at 10:00 says "expires today"; an entry in
    the last 15 minutes is refused (from 15:25 until 6 Dec; from 15:15 on Tue 8 Dec); an entry
    after the stop buys next week's contract.
  - Scaled size: scale in, reach the cap (refused with its sentence), a part lot (refused), scale
    out, reverse, exit.
  - Protect (Holdings; buy for delivery in the Sandbox a day earlier): set at 2% below, and the
    card says Protected; Change; Remove; set again; a second one is refused; Sell asks about the
    Protect. Then type a price below the last price, open the question and wait for the price to
    fall through it before you tap: Protect is not placed and says why. Kill switch on: the Protect
    is cancelled and counted.
  - A stock option's ticket in its expiry week shows the delivery line and a NIFTY option's does
    not. Trades, Positions, Holdings and the GTT tab on a wide screen.
- **One TradingView strategy end to end,** on a 1-minute chart, for at least three sessions (one an
  expiry day if it trades options): each evening every fill in TradingView's list has its line in
  the strategy's Log. Read every line that is not "sent" or "nothing to send", and note how late
  the alerts arrive.
- **The night the release installs, and the next morning:**
  - that evening the Calendar says when its first read is;
  - the morning after, the Calendar is not empty and lists events to come. If it says the night
    failed, read why; tell the next work session if it fails a second night;
  - tell the next work session to read the night's note in the portfolio's log: how many shares
    were read, and how many "not read";
  - one bonus or split you remember, under To confirm: its sentence must give the quantity the
    Upstox app shows today. If it does not, tap the other way round;
  - each share on the Check card against the Upstox app. For a recent split, look whether the
    Upstox app shows the share under a new ISIN (see "not modelled" below);
  - under Confirmed, on one you confirmed that day whose date is more than 90 days old: "Change
    what I confirmed", then "Keep it as it is";
  - one dividend you received: quantity times rupees a share against your bank entry;
  - one company above Rs 10,000: the tax deducted against Form 26AS;
  - Risk says it covers your own tabs. Set your monthly expenses there for the emergency-fund line.

### What is refused now that used to be accepted
- **Once the nginx lines are installed:** any sender other than TradingView's four addresses to
  the strategy module's and Flow's webhook addresses, and Chartink's webhook for everyone. An alert
  larger than 8 KiB, and more than 2 a second from one address. If you send alerts to those
  addresses from anywhere else, they stop.
- **A second decision on a bonus or split already applied,** with a sentence saying it would count
  it twice. Change it under Confirmed instead.
- **A GTT whose strategy name is "Protect"** is taken as a Protect and goes to the Sandbox in this
  release. Do not use that name for a GTT of your own.
- **Of the new parts, each with its sentence:** a flat alert while the strategy holds nothing; a
  late alert that would open; an alert dated more than 5 seconds ahead of the server's clock; a
  size that is not whole lots or is above your cap; a new option in a contract's last 15 minutes;
  a second strategy on the same contract and product; a strategy on a commodity; Live for a
  strategy; an alert while the order mode is Semi-Auto; a second Protect on a holding; a Protect
  whose price is already reached.

### Still to check, or not modelled
- **Nothing of Automation or Protect has been seen in a browser or run on your server.** The
  builders ran them against the Sandbox in a throwaway copy. An intraday option strategy could not
  be run there; your two-day check above is its first run.
- **Reviews.** Automation and Protect had a review, a fix round and a second review, which said:
  publish at the Sandbox stage, yes. The five small fixes made after it have no review of their
  own. The Calendar, Dividends and Risk had a review, a second review and a re-check; the last
  correction (the Confirmed section) has no review of its own.
- **Automation does not check market hours.** An alert on a Saturday or after the close is sent to
  the Sandbox.
- **An order the exchange rejects after Upstox accepted it is not noticed by the strategy.** If an
  exit is rejected, close the position yourself: a later flat alert sends nothing for it. The order
  alert tells you.
- **A missed alert is not replayed,** a held position is never rolled to the next contract, every
  automation order is a market order, and a strategy never sells an option it does not hold.
- **While a strategy holds a position, your own trades in the same contract and product are part
  of it:** its next alert will "correct" them. And after an order whose result was lost, the
  strategy reads the account: a position you opened by hand in that contract and product is then
  taken as its own, and its exit closes it. Use another product, or do not trade that contract by
  hand.
- **A stock's future, and BSE derivatives, are not known by their chart name yet:** such a strategy
  names its underlying. An intraday position is taken as closed at the first alert of a later day,
  not at a clock time.
- **If the result of an order was never recorded and your positions stay unreadable for 16 hours,**
  the alert is closed as not confirmed and you are told: check Positions yourself.
- **A strategy cannot be deleted** (50 at most). The alert log is trimmed only when you open the
  Automation page.
- **The Sandbox fills a market order at once and its positions never lag,** so this rehearsal
  cannot show how late Upstox's positions run. That is checked on the first Live day, at one lot.
- **Protect:** Remove follows the app's mode at the moment it is sent, so remove a Protect in
  Analyze mode, where it was set. A GTT that fires at Upstox is not seen by the risk guard, which
  is why Protect is for delivery shares only.
- **Not modelled in the Calendar and the Check:** a split that gives the share a new ISIN (the usual
  face-value split) cannot be joined to the old ISIN yet. The Check card keeps the old ISIN with
  lots and no holding, and a sale under the new ISIN has no purchase record and is left out of the
  totals: give your CA the original purchase date and cost. A ratio Upstox corrects after you
  confirmed is not offered again. A relisted dividend with a corrected amount could count twice if
  you had confirmed the old line. A consolidation that leaves part of a share is flagged with no
  fix. Shares bought on margin (MTF) may show as differing. Whether the 15:55 closing record
  includes that day's trades is not verified.
- **Not modelled in Risk and Dividends:** the Upstox portfolio is not in Risk; a holding with a
  typed value counts as unchanged between entries, so such a tab looks steadier; a fund counts as
  one holding; results dates and watchlist shares are not in the Calendar; a split's leftover part
  of a share stays in the lots. Risk figures need 60 trading days, and Sharpe, Sortino and Calmar a
  year.
- **Not in this release:** Live automation, Protect in Live, goals and the PDF exports.

## v0.13.0 (16 Nov 2026)

A large release in four parts: the tax working paper with Upstox's own charges; new phone screens
(the option chain and its Straddle, chart tools, lines and drawings, a fuller dashboard, the order
ticket at phone size); a server that watches itself, tests its own backups and shows its state on a
System page; and an AI assistant locked to read-only before it is ever used. **This release
switches the tax working paper on** (`SUDARSHAN_TAX` is set to `on`): it only reads and works
figures out, and cannot place, change or cancel an order. Two later parts of the same work ship
**switched off**: corporate actions, the calendar, dividends and risk
(`SUDARSHAN_PORTFOLIO_INSIGHTS`), and goals with the new exports (`SUDARSHAN_PORTFOLIO_GOALS`). The
AI assistant stays off. No new order code is added: every new way to an order opens the order
ticket you already use, or makes the Positions and Orders pages' own calls. It includes everything
in v0.12.0. **Publish only after v0.12.0 has installed and run one trading day.**

### What changes for you from the day you install it
- **Portfolio, Tax (new, on).** A working paper for a financial year, to verify with your CA:
  capital gains on listed shares, F&O and intraday income, losses carried forward, and Upstox's
  charges. **Inputs** takes what Upstox cannot know: 31 Jan 2018 prices, purchases from before
  Upstox's records, buyback tenders, your reading of four rules the law leaves open, and "Not for
  tax" for an account of your own tabs. Each shows what it changes before you save.
- **A Check card in the Tax view.** The paper compares its tax lots with your Upstox holdings and
  names any share whose quantities differ, with both figures and the day compared; that share's
  sales are marked "to check" in the paper, its CSV and the Tax pack. If the company gave a bonus or
  split its shares since you bought, do nothing: that is confirmed in the Calendar in a later
  release. Add a purchase under Tax, Inputs only for shares you bought before the years SUDARSHAN
  has read, or moved in from another account; the card names the first day read and which earlier
  years to read first. It shows only on the paper of the member who owns the Upstox account, and a
  day whose 15:55 record could not read the holdings is never used. While the check waits for
  Upstox's trades or for a closing record, the paper's first note says so.
- **The paper counts no dividends yet, and says so.** Until a later release reads them from Upstox,
  the paper, its CSV and the Tax pack tell you to take the year's dividends from your bank
  statements or Form 26AS, in place of an empty section that would read as none received.
- **Portfolio views that follow the switches still off.** Calendar, Risk and Goals are not shown
  at all. The Dividends card in the Tax view says it is switched off. "Export this tab" opens and
  offers the entries as CSV only, and says the other views and the PDF are switched off. A value of
  your own for either switch in the app's settings file is kept.
- **Charges become Upstox's own figures.** About two nights after a trading day a trade's charges
  read "actual", with "Show the parts" for brokerage, STT, GST and the rest, and its net follows.
  The journal reads them at 22:00 and works back through earlier days a few each night. The Tax
  view's "Estimate against actual" compares the two by month and marks a month that differs by more
  than 5%. The Tax pack now prints the working paper. The year's pack is built on 1 April and
  again by itself on 4 April at 07:00, once March's charges are in; if the paper cannot be read
  then, it keeps the pack it has and tries again. Any other pack in the archive does not change.
- **Options (new, Menu, under Trade).** The option chain for NIFTY, BANKNIFTY, SENSEX and F&O
  stocks on the phone: Chain, OI, IV and Straddle tabs, moving with ticks for 20 strikes either side
  of the money; far strikes show the time of their figures. Tap a call or a put for the strike
  sheet (the side you tapped first), and Buy or Sell through the usual ticket. Each leg has a sheet
  of its own with its chart, an alert, depth and "Add to watchlist". The Straddle tab shows call
  plus put, the day's change, the break-evens, a chart of the premium, "Follow ATM" (off until you
  turn it on) and "Trade the legs". The chart's top bar, the Dashboard's expiry chip and a strike
  row in a watchlist each open the chain.
- **The phone chart.** Every Upstox timeframe, with up to six pinned; candles, hollow candles, bars,
  line and Heikin Ashi; indicators (three at a time) with a settings sheet each; best bid and ask
  with five levels and open interest; with the phone on its side, one strip of controls. Your open
  position, working orders and price alerts on the instrument are drawn as lines with labels, the
  position's P&L moving with every tick: tap a label to Exit or Add, Modify or Cancel, Edit or
  Delete. Hold the chart for "Buy at" and "Sell at" that price. Draw a level, trend line, ray,
  rectangle, Fib retracement, note or ruler; drawings are kept for each instrument on that phone.
- **The Dashboard.** A status row: the market's session in words (tap it for each exchange's hours),
  an expiry chip for an index expiry today or on the next trading day, and a chip when the Upstox
  login has lapsed or the master contract is not ready. With the login lapsed the page still reads
  and offers Reconnect, in place of the whole-page "session expired". The P&L card lists up to five
  open positions and says when the broker was read. The index strip shows NIFTY 50, NIFTY BANK,
  INDIA VIX and SENSEX; choose one to six in Profile, Display. An "Alerts today" card; Shortcuts and
  a System list in place of Quick Access. The menu lists every page under Trade, Analyse, Automate
  and System, and on a phone Trading opens the phone chart.
- **The order ticket at phone size.** Side, quantity, order type, product, price and trigger come
  first, and the whole order is said in one line beside Place ("SELL 1 SBIN · LIMIT 803.00 · CNC"),
  so the price is on screen when you press it. That line is the order as sent: the price on the
  instrument's tick, and "on BSE" when it goes to BSE. One order is sent however quickly Place is
  pressed. Buttons and pickers are full thumb size; Buy is blue and Sell red-orange, each with its
  word. New in it: a margin line ("Margin needed · available")
  and a folded "Size by risk" that works out the quantity from a sum to risk and a stop.
- **Orders on the phone.** GTTs as cards with Modify and Cancel. Repeat on an order, which opens the
  ticket in that order's own product. Export on Orders, Trades, Positions and Holdings. Trades
  grouped by order. Upstox's rejection words without the error code.
- **System (new, Menu, System).** The server's state in one list, each line with a word and what to
  do: every service, the Upstox login and price feed, disk, memory, the security certificate,
  backups, the last restore test, the safety settings, AI connections and Telegram links.
  "Disconnect the assistant" on it ends every AI connection at once.
- **The server watches itself.** Every 2 minutes, and it tells you on Telegram once when something
  stops and once when it is back: a SUDARSHAN service not answering, no Upstox login by 08:58, order
  updates or the price feed stopped, the instrument list not refreshed by 09:00, the disk under 5
  GB, the certificate under 48 hours. Warnings (disk under 15 GB, low memory, a safety setting not
  as it should be) wait for the close. If the server cannot check SUDARSHAN's own certificate for
  two days you are told once, with the line to add. You are told at once when an AI connection is
  approved or a Telegram account is linked to or unlinked from your bot. It only reads: it never
  restarts or changes anything. One summary every Sunday from 18:00, and a diary of every server
  notice kept 8 years.
- **Backups test themselves.** On the first Sunday of each month at 11:00 the newest backup is read
  back, every database and the vault opened, and the result sent to Telegram; nothing is restored
  over live files. One backup a year, the first made from 08:00 on 4 April (normally that day's
  16:30 backup), is kept 8 years with the year's rebuilt Tax pack and March's charges in it. If its
  offsite upload fails it is sent again each night, and the System page says so until it has gone.
  An install on a day without trading runs one extra restore test, with its message.
- **The AI assistant, locked to read-only.** It stays off. If you ever turn Remote MCP on, no tool
  that places, changes or cancels an order exists, the right to trade is never offered, and an AI
  app waits for your approval. With settings that would allow orders the app starts without the
  assistant and its log says why. A logout, a password change, "Revoke all MCP tokens" and
  Disconnect end its access at once, not after 15 minutes.
- **An order whose answer from Upstox is lost** is said as "may have been placed: check the order
  book", never as failed. On the phone, an exit or a cancel answered by anything but the app itself
  (the web server's page during a restart, say) reads "no answer came" and keeps its hold. One
  stopped by the app's own limit on requests says "Too many tries. Wait a moment, then try again."
- **Smaller things.** In Analyze mode the top bar no longer makes the page wider than the phone,
  and SUDARSHAN is never cut short. /trading opens each candle on time after a sleep, and a new pane
  of a grid opens on the chart you were on. With the screen off, the watchlist, the books and the
  dashboard ask Upstox for nothing and read once when you return. Messages at the top of the screen
  have a bigger close button. While the app restarts, the family app shows "SUDARSHAN is
  restarting" and comes back by itself. Each sandbox order gets its own id, and a failed one leaves
  no margin blocked. The journal's and the portfolio's own files move one step at their first
  start; the copy the install takes first is the rollback.

### What you must do
- **Nothing when you publish.** The install adds `SUDARSHAN_TAX='on'` and the assistant's three
  safety settings to the app's settings, and installs the watch's and the restore test's timers.
  To switch the tax paper off, set `SUDARSHAN_TAX` to `off` there and restart `sudarshan-portfolio`
  and `sudarshan-journal`; it then stays off through later releases.
- **Once, on the server, in this order.** Outside market hours; stop at the first step that does
  not show what it should. The lines to paste are in `sudarshan/README.md` under the heading named
  in each step.
  1. **The watch's check** ("Watching the server"): from the app folder, `sudo -u sudarshan
     .venv/bin/python -m sudarshan.ops.watch --check`. You should see 26 lines, one per check, each
     `fine`, `warning`, `failing`, `unread` or `off`. The line `certificate site` must say `set`
     with your app's address, and `certificate` must say `fine`; if it says `unknown`, add the one
     line the README names to `/etc/sudarshan/watch.env`. Until this is right the certificate is not
     checked (the System page then reads "Not being checked"). Then stop the screener (`sudo
     systemctl stop sudarshan-screener`), wait for the Telegram message, start it again and wait for
     the second. Open Menu, System: "Nothing needs you." or a count, and "looked at" within the last
     2 minutes. If it says the watch has not reported after ten minutes, tell the next work session.
  2. **The restore test, by hand** ("The restore drill"): from the app folder,
     `sudo -u sudarshan .venv/bin/python -m sudarshan.ops.drill` (on a trading day, after the close,
     add the newest file under `/var/lib/sudarshan-backup/archive/`). You should see one line,
     `restore drill: passed (...)`, ending either "the vault opens with the archive's own keys" or
     "the vault holds nothing sealed yet, so no record was opened"; the same on Telegram; and
     "Passed today." on the System page within 2 minutes. If it said nothing sealed, run it again
     after saving your Upstox sign-in details on the Auto login page. `FAILED:` names the cause.
  3. **The bucket's delete rules, before 4 April** ("Setting up the offsite copy", step 3): in the
     OCI console add the object name filter, Include by prefix, `sudarshan-backup-` to both rules.
     You should see the filter on both rules. Without it the year's backup is deleted after about
     60 days like a nightly copy.
  4. **The timers:** `systemctl list-timers 'sudarshan-*'` lists `sudarshan-watch.timer` (every 2
     minutes) and `sudarshan-drill.timer` (next on the first Sunday of the month, 11:00).
  5. **An outside heartbeat, if you want one** ("The outside heartbeat", 7 steps, about ten
     minutes): an outside service tells you when the whole server or OpenAlgo is silent, which
     nothing on the server can. You make the account yourself. You should see its check up within 2
     minutes, and the watch's check ending with the heartbeat line saying `set`.
  6. **The restart page's nginx lines** ("The restart page"): first the README's one look for
     `proxy_intercept_errors`, which must print nothing or only `off` (with it on, the app's own
     "may have been placed" sentence would be replaced by the restart page; the phone still holds
     the exit). Then one file to copy and one include line in SUDARSHAN's own site, then
     `sudo nginx -t` and `sudo systemctl reload nginx`. The page is inside the lines, so no page
     file can go missing and "restarting" can never read as "not found". You should see, at the
     next install, any page say it is restarting and become the app by itself.
  7. **The assistant's nginx lines, only if you decide to use it** ("nginx lines for the AI
     assistant"), before you turn Remote MCP on: two files, one include line, test, reload, then
     the check, whose every line starts `ok`. Until then skip this.
  8. **The bot's name and picture** ("The Telegram bot's name and picture"): five steps in
     BotFather. The bot then reads सुदर्शन · SUDARSHAN with its picture and a command menu.
  9. **The kill switch, once, in Analyze mode:** with one small sandbox order working, switch it
     on. The order is cancelled, its report lists each step with none failed and says it acted for
     the sandbox only, and it names no step for the assistant (while the risk guard checks the
     sandbox only it leaves the assistant alone; Disconnect is the tool). Switch it off again.
- **In Analyze mode, each new way to an order, once.** Never in Live for these checks.
  - Chart, upright: hold a candle, "Sell at"; the ticket shows Limit at that price without
    scrolling and the same order beside Place; place it. Chart on its side: "Buy at"; the line
    beside Place reads the held price; place it.
  - Chart, a position's line: tap its label, Exit (it asks, then reads "Exit sent"), then Add. A
    working order's line: Modify, then Cancel.
  - Options, Chain: tap a call, Buy CE from the strike sheet. From the strike sheet open "PE:
    chart, alert, depth" and SELL from the leg's sheet; "Add to watchlist" there.
  - Options, Straddle: "Trade the legs", the put, Sell PE.
  - Orders: Repeat on an NRML order while your usual F&O product is MIS; the ticket opens on NRML.
    A GTT card: Modify, then Cancel.
  - Any ticket: the margin line changes with the quantity; "Size by risk" sets a quantity. Open a
    ticket from the chart, reload the page: no ticket comes back.
  - A share's ticket from "Sell at": type a price with three decimals (803.127); the line beside
    Place reads the tick's price (803.15). Pick BSE under Exchange: the line says "on BSE". Press
    Place twice quickly: Orders shows one order, on BSE at 803.15.
- **In market hours, with no order:**
  - lock the phone 10 minutes on Options and on a 1m chart; each is back to "Real-time" within a
    second or two, and the new candle opens within a second of the minute;
  - OI, PCR and the straddle against the Upstox app at one moment; a SENSEX chain at your phone's
    width; a position line's P&L against Positions;
  - the OI tab: if it keeps saying "Open interest as of" a time, OI is a one-minute figure, not
    tick by tick: tell the next work session;
  - 15 minutes on the Chain tab, and three indicators on a 1m NIFTY chart: does the phone warm or
    lag, does a candle open late.
- **The tax paper.** Open Portfolio, Tax: it opens. If you sold a gold or liquid ETF, a REIT or a
  gold bond this year it is under "Not computed here" by name with its sale value, and no share is;
  tell the next work session of any share listed there. Build the Tax pack once and compare its
  capital gains, F&O figures and charges with Upstox's own tax P&L. Two nights after a trading day,
  add up "Show the parts" over one day's trades against that day's contract notes. If every trade
  still says "est." after a week, Upstox does not give charges by day: say so.
  - If a Check card shows: compare each share it names with the Upstox app, and recall whether it
    had a bonus or split since you bought. Add nothing for those. Another family member's paper
    has no Check card.
  - "Sales outside this paper": a share you entered by hand without its ISIN reads "Add its ISIN in
    the tab to have it computed."; an ETF reads "ETF units are not computed in this release."
  - The dividends note is in the CSV and the Tax pack. Journal, Reports, Settings shows the Tax
    pack as "1 April 07:00, and again 4 April 07:00".
  - Early December: "Estimate against actual" says November is not compared, and no November trade
    reads "actual, for the month".
  - 4 April 2027: Reports shows the year's Tax pack built that morning, and the System page names
    that day's backup as the year's. **Give your CA that pack,** from Reports: the copy sent on
    Telegram on 1 April has estimates for the charges of the year's last days.

### What is refused now that used to be accepted
- **A sale of anything in the share market that is not a company's equity share** is no longer
  worked out as a share: ETF units (equity ETFs too), REIT and InvIT units, gold bonds, bonds,
  debentures, and anything without an ISIN. Each is listed with its name and sale value under "Not
  computed here", gets no exemption and no share rate, and is counted under "Other" in the journal.
  Upstox's charges for those trades are taken off nothing.
- **A month's charges from Upstox are not shared out over a month the journal does not cover
  whole** (its first month, or one with a day it was down). Those trades keep the estimate and say
  why, and the month reads "not compared". November is such a month.
- **An order ticket restored with the page** (a reload, the phone bringing the app back) is closed.
  A ticket opens only from a tap.
- **The assistant with settings that would allow orders** is not started. **A consent given to an
  AI app in the minute before its access was ended** can no longer be used.
- **Every logout now also disconnects the assistant** (a logout here signs out everywhere).
- **A mail server whose certificate does not check out** is refused before the login is sent. No
  mail server is set up unless you set one.
- **Of the new parts:** "Not for tax" on the Upstox account (it always counts from Upstox's
  reports), an export of the Upstox tab's figures, a fourth indicator on the phone chart and a
  seventh index on the Dashboard are each refused with a sentence.

### Still to check, or not modelled
- **Nothing here has been seen on a real phone or run on your server.** The screens were measured
  in a test browser at 360 x 800 and 800 x 360. Those browser tests are run by hand and are not
  part of the automatic checks that run on every change.
- **This release had a second review and a re-check.** The second review found every serious
  finding of the first reviews fixed, except the hidden-page reading below, which is your decision.
  A further review of the later tax fixes asked for the Check card's advice to be corrected before
  publishing; that is done, as said above, and its re-check says: publish, yes.
- **Equity ETFs are "not computed" in the tax paper,** index ETFs included, because nothing yet
  tells one from a gold or liquid ETF reliably. Bringing them in needs your decision (a dated list
  you keep, or a tag). A share entered by hand in a tab without its ISIN is not computed either:
  add the ISIN. The rule for what is a share was not checked against Upstox's live list.
- **A bonus or split does not reach the tax lots in this release;** it will once you confirm it in
  the Calendar, in a later one. Until then such a share can show on the Check card, and its sales
  read "to check". A split that gave the share a new ISIN shows as two entries (the old one with
  lots and no holding, the new one held with no purchase record). Shares bought on margin (MTF) may
  show as differing. The Tax view says a difference twice, on the card and in the first note.
- **The tax paper is a working paper, not a filing.** Several readings of the rules are marked
  for your CA (among them the 31 Jan 2018 price after a later split, how charges are spread, and the
  order losses are set off). Debt funds, unlisted shares and foreign assets are not in it. A
  transfer between accounts is not followed. A "Not for tax" change is recorded in the server's log
  only. A sum over about Rs 1 crore is cut with "..." in the Tax pack's PDF.
- **How Upstox answers charges for a single day is not verified.** If it answers none, the walk
  back through earlier days nearly stops and the month's figures take over from the 3rd of the
  next month. A month that becomes whole only later (a missed day rebuilt afterwards) is not
  shared out then; its trades keep the estimate. Exercise STT is never applied: how Upstox records
  an exercise is unseen.
- **The year's Tax pack rebuilt on 4 April is not sent to Telegram again;** take it from Reports.
  If the journal is down all of 4 April, the pack is rebuilt within three days, after that day's
  backup: keep a fresh Tax pack with the year's papers then.
- **The Chain tab's cost is judged on your phone,** not by a test: the test machine's measure of
  sustained load was not stable, so only the per-moment limits are tested.
- **While the price feed is down, a hidden page still reads quotes every 5 seconds.** It is kept
  on purpose: the scalping page's trailing stop is worked out on those prices, and stopping them
  would change when its automatic exit can fire. /trading's own 4-second fallback and the wide
  option tools' timers also run hidden.
- **With the phone on its side the ticket's fields still need a scroll;** the line beside Place
  carries the order there. The Options screen shows no chain row on its first screen sideways.
- **On the phone chart:** price tags of lines half a rupee apart overlap at the right edge; "Exit
  sent" is faint in sunlight; the line sheet (not a ticket) comes back after a reload, still
  asking before an exit; a locked drawing is unlocked only with all the others; an alert that
  belongs to a list draws no line; drawings do not follow you to another device.
- **The chain's premium no longer shows the last tick's direction:** the only arrow is the day's
  change. The straddle chart is a line, and opens its candles by the phone's clock. MCX options
  are not offered. "Option chain" on a chart is offered for an index or a contract, not a share.
- **The chart reads the position and order books when it opens, after each order event and every
  45 seconds.** Worth a look against Upstox's request limits on a busy day.
- **The kill switch leaves the assistant alone while the risk guard checks the sandbox only.**
  Until the guard covers Live, use Disconnect on the System page.
- **What the watch cannot tell you:** OpenAlgo or the whole server down (only the outside heartbeat
  can); the Analytics Token's daily check. A certificate it cannot check is told once, after two
  days, and not again while the line stays missing. Once in a while its look can make a timed
  install wait one more run, ten minutes.
- **The restore test proves a backup reads back, not that a new server boots from it.** It never
  touches the bucket or your private key: that is your own test, once a quarter (README).
- **The year's backup:** a server down for the three months from 4 April gets none for that year.
  One made while the offsite copy was not set up, or sent by a command of your own, is not sent
  again.
- **The assistant's nginx limit is 2 requests a second.** If the assistant says requests were
  refused once you use it, the limit is too low. The monthly security check on GitHub has not run
  yet; run it once by hand after this release is on the main line and see that its log shows counts
  only.
- **The restart page says "back within a minute" however long the app is down,** and nginx's lines
  cover the web server's two gateway errors only.
- **An exit or cancel stopped by the app's own login or security check** is read as refused (it
  never left); any other page in front of it is held as "no answer" for up to 150 seconds before
  it can be sent again.
- **Not in this release:** corporate actions, the calendar, dividends from Upstox, risk, goals and
  the PDF exports (built, switched off); the assistant's own tools; a records pack for the year;
  charts and drawings across devices.

## v0.12.0 (15 Nov 2026)

The family layer: a view-only family app for the phone, a family Telegram bot, notifications on the
family's phones, and a Family page where you add members and decide what each one sees. **All of it
ships switched off** (`SUDARSHAN_FAMILY` is off): installing this release shows no family member
anything, and nothing you trade with changes. It stays off until you do the switch-on steps below
yourself, on the server. It includes everything in v0.11.0. **Publish it only after v0.11.0 has
installed and run one trading day.**

### What changes for you from the day you install it
- **Nothing a family member can see.** There are no members, no invites and no shares, and the
  family address (`/family`) only says that the view is not set up or is switched off.
- **A new menu entry, Family, after Risk.** It opens and says the family view is not set up (or is
  switched off). You can look at it; nothing on it works until the steps below are done.
- **A new service, `sudarshan-family`, is installed.** It does not start until the one-time family
  set-up has passed its check. If you ran that set-up after v0.10.0, it starts with this install,
  switched off: it opens no data of its own, runs no job and answers every family request "switched
  off". It runs as its own account, which can read none of your secrets, and nothing in it can
  place, change or cancel an order.
- **Risk page:** the confirm phrase shows as dots, with a Show button; a wrong phrase appears in
  History at once; the daily limit's lock warning goes when its save is answered; and the page is
  right the moment you come back to its tab or the phone wakes.
- **A refused order's message is the server's own sentence,** with the symbol on a second line when
  the sentence does not name it (so a refused TradingView alert says which order it was). A refused
  basket says its sentence too, and a basket that may have gone says "not confirmed" and to check
  Orders first.
- **An order request with a missing or wrong API key** (an alert still carrying an old key, say) is
  refused as before, and now leaves no row in your order log and shows nothing in Analyze mode.
  Requests with your key, and every order made inside the app, are logged as before.
- **The deploy tool can check the family view's nginx lines.** It says nothing until those files are
  installed. After that it asks nginx to test its configuration only when one of SUDARSHAN's own
  nginx files has changed, not at every ten-minute run; `sudo sudarshan-deploy --nginx-check` tests
  whenever you run it.

### What the family view does, once you switch it on
- **A member's app:** its own address (`/family/`), installable from Chrome, with a "FAMILY · VIEW
  ONLY" badge and lock on every screen. Dashboard, Positions, Holdings and Watchlist, and behind
  More: Orders, Trades, Portfolio and Settings. There is no order button anywhere. Prices and P&L
  move tick by tick, and each screen says "Real-time", "Reconnecting" with the age of the figures,
  or "Market closed". A figure you hide reads "Hidden", never a blank or 0. A book you did not share
  reads "Not shared with you", and one that could not be read says so, on Orders and Trades too:
  neither is ever shown as an empty account.
- **Signing in:** a sign-in name, a password of 12 characters or more and a 6-digit code from a code
  app. A phone stays signed in for 30 days (14 without use); a member can use 3 phones. If you pause
  or remove a member, or their sign-in runs out, their phone says why on its sign-in screen.
- **Your Family page:** up to 4 members, as a viewer or a child (a child starts with everything
  hidden). An invite link you send yourself, which works once, for two hours, and shows when it was
  first opened. Pause, resume, unlock a locked sign-in, reset a sign-in, remove, sign a phone out.
  Shared watchlists and portfolio tabs, the record of everything done, and the state of the service
  and the bot.
- **What decides what a member sees** (four switches per member, and two kinds of share):
  - positions and holdings: sharing the Upstox tab with them, on the Family page, Shares, "Portfolio
    tabs" (view or restricted, with an end date if you want one). The Portfolio page itself has no
    share control;
  - orders and trades, and funds: that share, and the member's Orders and Funds switches;
  - the figures inside them: the member's P&L and Quantities switches (P&L can be shown only with
    quantities);
  - watchlists: each list's share, on the Family page, Shares. You choose who first; the switches
    appear after that. Sharing with every member is a deliberate step: choose "Every member", then
    tap the switch itself;
  - your other portfolio tabs: each tab's share, in the same "Portfolio tabs" section.
- **Book shares are gone.** An earlier build had a separate share for each book (positions,
  holdings and so on). It decided nothing, so the Family page no longer offers it and the server
  refuses one. The Shares tab says what does decide it, as above, and leads to both places.
- **P&L hidden, quantities shown:** the overall P&L, every rupee figure and every cost price are
  hidden. A member can still work out a day's change and a holding's value from the quantity and the
  price, by one multiplication. Hide quantities to hide those too; the member's sheet says so under
  the switch.
- **A share you remove, let end or change to restricted stops showing within about a minute,** at
  any hour, on the member's phone, in the family bot and in the daily summary. A member's own
  switches act at once.
- **While the server cannot confirm what a member is shared** (the portfolio service is restarting,
  say), their screen answers within a few seconds and says "What is shared with you could not be
  checked just now" over the last figures, with their time; they are never shown as current. After
  ten minutes without an answer the figures are put away, the screen says so, and they come back
  when the server answers again. A member sees less in that time, never more.
- **How old a price is, is never hidden.** In a shared portfolio tab each holding says so ("Value
  from 1 Oct · 45 days old"), and an old price is marked, also for a member who is shown no
  figures. This settles the point v0.10.0 left open: the age line no longer travels with quantities.
- **The family bot** (optional, a second Telegram bot of its own): the market, positions, holdings,
  orders and shared portfolios, each under the member's privacy, in English or Gujarati. Any other
  message is answered "This bot only shows information. It cannot place, change or cancel an order."
  A member links their chat from Settings; groups are never answered.
- **Notifications on a member's phone,** turned on by the member, phone by phone (on a phone two
  members use, each has their own switch): a notice of a sign-in from a new phone or a locked
  sign-in, and a short summary of the day 25 minutes after the last close (16:05; 16:10 from 7 Dec).
  Quiet hours are 21:00 to 08:00 unless the member changes them.
- **Signing in and joining are limited to 12 tries a minute for everyone together,** and 5 a minute
  from one connection, so that nobody outside can make the server do password work without end. The
  price: heavy outside traffic can make sign-in and join answer "Too many tries" for as long as it
  lasts. A member already signed in is not affected.

### What you must do
- **Nothing when you publish.** The install changes no setting of the app.
- **To switch the family view on, when you want it.** Do the steps in order, outside market hours,
  and stop at the first one that does not show what it should. The lines to paste and the detail are
  in `sudarshan/family/README.md`, under "Switching the family view on".
  1. **The one-time family set-up, as root** (one pasted line; skip it if you ran it after v0.10.0).
     You should see `PASS.` It makes the family's settings file with the switch off, whether you run
     it before or after this install; if it could not, the deploy's next run does, within ten
     minutes. The Family page then says the view is switched off.
  2. **The nginx lines:** copy the three files (one pasted line), add the one include line to the
     SUDARSHAN site, record which site file that is, test and reload nginx, then run
     `sudo sudarshan-deploy --nginx-check`. You should see, last, `nginx: PASS. The family view's
     nginx lines are installed, loaded and this release's.`
  3. **The family bot's token** (optional; the view works without it): make the bot with BotFather
     and save its token with the small file in the README. The Family bot card reads "Polling"
     within a minute.
  4. **The switch:** paste the one switch line (it starts `v=on`). You should see `The family view
     is switched on.`; the last word is read back from what it wrote. It restarts the family and
     alerts services and nothing else, and a later release never moves the switch back.
  5. **On the Family page,** which now shows the service on and its check passed: add a member and
     choose what their privacy hides. Then on its Shares tab, under "Portfolio tabs", share the
     Upstox tab with them, and under Watchlists choose who and share any lists.
  6. **Send the invite link yourself.** It works once, for two hours.
  7. **Check on a test member's phone:** the member joins and sees only what you shared; the
     server's address without `/family` shows a page saying that part is for the account owner; a
     fill appears on the family positions within a few seconds; orders and trades match your own
     Orders page; a list you stop sharing leaves the screen; the Upstox tab's share, once removed,
     reads "Not shared with you" within about a minute.
- **Run it for a few days with test members before you invite the family.** Make one viewer and one
  child, use them on a spare phone or in a second browser on your own, and try each switch and each
  share both ways. The checks under "Still to check" below are best done in those days.
- **If you try it in the same browser you trade in:** both work while you are signed in to both.
  Your own sign-in ends at 03:30 and the family one does not, so next morning your own pages show
  the "for the account owner" page: in the family view open Settings, sign this phone out, then
  sign in as usual. A second browser avoids this.
- **To switch it off again:** the same switch line with `v=off` in place of `v=on`. You should see
  `The family view is switched off.` Every family screen then says so, and members, shares and
  privacy are kept.

### What is refused now that used to be accepted
- **A book share,** as said above, with a sentence saying where the real controls are.
- **A request, without your sign-in, to the app's own addresses that hand its screens the API key
  and the WebSocket settings.** Your screens are signed in, so they see no change.
- **A call to the Telegram webhook that cannot be checked.** Your bot does not use the webhook.
- **The old `/test_chart` address** is removed; it led to no page.

### Still to check, or not modelled
- **Nothing of the family view has been seen on a real phone.** The installed app's look (whether an
  address bar shows on the Dashboard), notifications arriving on a locked phone, the app working
  under a real Chrome, the screen reader's reading order and the "Open in code app" button on the
  join screen were checked in tests or by reading only. A small phone's top bar was measured at 320,
  360 and 412 px in a test browser. The Risk page's changes were not run in a browser either.
- **A removed share takes up to a minute to stop showing,** not seconds. If the portfolio service is
  not answering at that moment, the member's screen keeps its last figures, marked as not checked,
  for up to ten minutes, as said above.
- **A shared portfolio tab's own page can wait about 24 seconds** if the portfolio service accepts
  the request and then does not answer. The book screens answer within a few seconds.
- **With large text on a small phone** the badge is shown whole on a second row and the top bar
  grows tall. That was measured in a test browser, not on a phone.
- **When the server restarts,** an installed family app can show the web server's bare error page
  instead of its own "try again" page.
- **Removing a member leaves their tab shares and privacy choice in the portfolio's records.** The
  member has no sign-in and a member's number is never given again, so only a break-in into the
  family service could ask with them.
- **A family phone that once opened your own sign-in page** sees that sign-in page, not the "for
  the account owner" page, when it strays outside `/family`. It gets no further; clearing the site's
  data in Chrome on that phone puts it right.
- **If the family service is down at the moment an invite link is opened,** the web server's error
  log can name the link. A link works once, for two hours.
- **If nginx's own test failed when SUDARSHAN's nginx files last changed,** the deploy log says so
  once and keeps that note until one of those files changes, even after you repair the cause
  elsewhere. `sudo sudarshan-deploy --nginx-check` says what holds now.
- **If the family service itself were broken into,** it could see what members may see and no more,
  and could reach the app's sign-in page as any stranger on the internet can; never an order, your
  API key, your Upstox token or your saved secrets. The README's "What this does not cover" says the
  rest.
- **Not in this release:** members' own watchlists, a chart for members, notifications on your own
  phone, and the tools.

## v0.11.0 (14 Nov 2026)

The trade journal and its reports: a Journal page with every trade paired from your fills, its
analytics and your playbooks, and a Reports page with the Morning brief, Day report, Week in review,
Monthly statement and Tax pack, each also sent to your Telegram. **This release switches the journal
on** (`SUDARSHAN_JOURNAL` is set to `on`). It ships on because it only reads: it cannot place, change
or cancel an order, and nothing you trade with changes. It includes everything in v0.10.0. **Publish
it only after v0.10.0 has installed and run one trading day.**

### What changes for you from the day you install it
- **A new service, `sudarshan-journal`, starts with the install and is on.** It reads your fills
  through the portfolio service, prices from the price feed and OpenAlgo's own records, and reaches
  nothing off the server. It keeps its own file, `journal.db`, in `/var/lib/sudarshan-journal/`;
  from the next install on, the deploy backs it up and puts it back on a rollback.
- **Two new menu entries, Journal and Reports.** The menu now reads Watchlist, Screener, Portfolio,
  Journal, Reports, then Holdings.
- **A fill becomes a trade in the Journal a few seconds after its Telegram alert.** A check after
  the close (16:05) adds any fill that was missed. Every night at 22:00 the journal reads the day
  once more, and rebuilds from Upstox's trade history any of the last 3 trading days it did not
  check itself. On the first night that is the 3 trading days before the install: their trades
  appear under the strategy "Trade history", without times.
- **New Telegram messages:** a Morning brief 30 minutes before the open (08:45), a Day report 5
  minutes after the F&O close (15:45; 15:50 from 7 Dec), a Week in review on Sunday at 18:00 with
  its chart as a picture, a Monthly statement on the 1st at 07:00 with a PDF, and a Tax pack on 1
  April and whenever you ask for one. They take turns with order and market alerts: a report never
  goes while one of those waits. If the install runs after a report's time on a trading day, that
  day's report can arrive late, the same evening.
- **Positions the journal did not see from start to end are listed apart, never guessed.** Shares
  or F&O positions you held before it started read "Opened before the journal"; a contract you let
  expire reads "Ended at expiry"; a share trade you no longer hold reads "Closing not seen". They
  sit under "Not in the figures" on the Trades list (one line with its count; tap to open), carry no
  P&L, and are left out of every figure. Each report says how many it left out. Upstox's own report
  has them. A sale of shares you hold is never shown as a short.
- **Charges and net figures are estimates,** marked "est.": Rs 30 an order plus the statutory
  charges. An order shared by two trades (a reversal) pays its brokerage once, split between them.
- **A chart, an order ticket or the scalping page left open overnight picks up the new day by
  itself** when the date changes in India, or when the phone wakes after midnight: an expiring
  contract's chart stops at its own time instead of drawing flat candles, and the scalping page
  reads the day's expiry list again.
- **Screener:** while a screen's 15:30 check waits for closing prices (from 7 Dec), its "next
  check" shows when it will really run. A screen no longer waits for the closing price of an auction
  stock the screener cannot follow (past its 320-instrument limit).

### What the journal and the reports do
- **Trades:** open trades first, their P&L moving with every tick ("Real-time" only while ticks
  arrive), then closed trades by whole days. The Sandbox switch shows Analyze-mode trades, never
  mixed with real ones.
- **A trade's sheet:** its fills, averages, gross, charges, net, how long it was held, its worst
  and best point, and how fast its first entry order was answered. A reversal's fill reads "65 of
  130" and says where the rest went. Below that, your own part: strategy, playbook and its
  checklist, risk in rupees, mistake tags, mood and notes. The sheet asks before it closes with
  changes you have not saved, and keeps them in that browser tab for up to a week.
- **Analytics:** net, win rate, profit factor, expectancy, average R, max drawdown, the equity
  curve, a calendar, best hours, hold times, results by strategy and by tag, expiry days against
  other days, and what charges took.
- **Playbooks:** your setups, each with its checks and how it has done.
- **Reports, Archive:** every report, whether it reached Telegram (and why not, if it did not),
  Open to read it, Download for its file, Download CSV on a Monthly statement, "Build the FY pack
  now" and "Build this month's statement now". A statement you build early is sent again, whole,
  on its day. A Week in review, Monthly statement or Tax pack missed because the journal was down
  is built at its next start, within 3 days.
- **Reports, Settings:** a switch for each report, the times as the server says them, and your
  trading capital.
- **The Tax pack is a working paper for your CA,** not a filing. Shares bought and sold the same
  day are listed as that; the 12-month line goes by calendar dates; a position sold in parts is
  booked sale by sale, each in its own year; and it has a block, "What this paper leaves out".

### What you must do
- **Nothing when you publish.** The deploy installs the service and adds `SUDARSHAN_JOURNAL='on'`
  to the app's settings. No other setting changes.
- **Under Reports, Settings, type your trading capital and save.** Until then the percentage
  figures ask you to set it.
- **To switch the journal off:** set `SUDARSHAN_JOURNAL` to `off` in the app's settings file and
  restart `sudarshan-journal`. It then stays off through later releases, and no report is sent.
  Deleting the line instead brings `on` back at the next install.
- **On the first trading day after it installs.** Do not place a real order for these checks; look
  at them when you next trade. The two that need an order are done in Analyze mode.
  - The Journal page opens. After your first real fill, the trade appears within a few seconds with
    Upstox's time and price, and the line beside "Open" says "Real-time".
  - In Analyze mode, one small round trip: it appears as one trade under the Sandbox switch, and
    not among your real trades.
  - In Analyze mode, one reversal (for example SELL 130 against a long of 65): the first trade's
    sheet reads "65 of 130" on the shared fill.
  - When you next sell part of a share you already hold: it reads "Opened before the journal",
    never SHORT under Open. Note the holding's quantity in the Upstox app just before and just after
    the sale, and tell the next work session (Upstox's holdings on the day of a sale are not yet
    checked).
  - Type a note on a trade and tap outside the sheet: it asks before closing.
  - Analytics, "By strategy": the Net column shows each rupee figure whole.
  - At 15:45 the Day report arrives; its realised figure matches the Upstox app (delivery sales are
    not in it). Its row under Reports says Sent, and Open shows its text.
  - After 16:05, an option that expired that day reads "Ended at expiry".
- **On the first night, after 22:00, and the next morning:**
  - each trade of the 3 trading days before the install appears once under "Trade history", never
    twice;
  - a share you shorted and covered on one of those days is one closed SHORT, not an open LONG;
  - no share you still hold has moved to "Closing not seen". If one has, and the shares are pledged
    or held under MTF, tell the next work session;
  - "Not in the figures" is one line with a count, and a tap opens it.
- **Later:** on Sunday at 18:00 the Week in review arrives with its picture; on 1 Dec, Download and
  Download CSV on the Monthly statement each give a file that opens.

### What is refused now that used to be accepted
- Nothing that was accepted before. Of the new parts: a report file goes to Telegram only as a PDF,
  CSV or PNG of at most 10 MB, and a download that cannot be the file shows a sentence and saves
  nothing.

### Still to check, or not modelled
- **Results of positions opened before the journal, and of contracts that ended at expiry, are not
  worked out.** They stay out of the figures; settlement values come in a later release.
- **A rebuilt day that mixes an intraday short and a delivery purchase of the same share, in unequal
  quantities,** is taken as delivery whole and can show a long larger than you hold. Check that
  share against the Upstox app; the nightly count ends it if you hold fewer.
- **"Closing not seen" covers shares only and runs at 22:00.** After the journal has been off for
  more than 3 trading days, a share trade whose sale it missed reads as open until the first 22:00
  after it is back; a share you trade every day is never counted; a reverse split or a transfer out
  ends the trade the same way. An F&O trade whose closing was missed ends at its expiry, and one
  closed in part meanwhile can pair a later order wrongly. How Upstox's holdings count pledged or
  MTF shares is not verified.
- **Upstox's trade history may name a trade differently from its trades of the day.** If it does, a
  day partly recorded live is doubled by the nightly rebuild; that is the first-night check above.
- **If the portfolio service does not answer when an F&O position is first seen,** a sale against
  an overnight long can read as a short until the journal asks again.
- **Charges:** every rate is still to be verified against Upstox's page. Upstox's lower brokerage
  on small share orders and the DP charge on delivery sales are not modelled; BSE, currency and
  commodity trades say "not estimated". The comparison with Upstox's own charges is the next release.
- **Tax pack:** it matches purchases to sales inside one journal trade, so shares sold out and
  bought back the same day are listed as a delivery sale and a new holding, where a broker's
  statement nets the day first; totals agree over time, the heading and year of a part can differ.
  Dividends and the list of trades are not in it (the Monthly statements list the trades).
- **For your CA:** shares bought on 29 February and sold on 1 March of the next year are listed as
  held over 12 months. Whether that one day counts is for the CA (the next such date is in 2028).
- **If the journal is stopped in the instant between marking a report as announced and writing its
  line for Telegram,** that report's message is not sent; the report is still on the Reports page. In
  three other narrow moments a report can arrive twice.
- **The Day report's realised figure leaves delivery sales out,** as the daily loss limit does.
- **Notes are saved only by Save.** Unsaved changes are kept in that browser tab only; an app the
  phone closed and started afresh has lost them. Back from a sheet opened by a link leaves the page
  without asking (the changes come back when the trade is opened again).
- **An open trade's sheet shows no moving P&L** (its card does), and past 100 open trades the rest
  read "Not priced".
- **Reports are in English;** a name typed in Gujarati prints as question marks in a PDF. A report
  you build yourself goes to Telegram at once, also in market hours. Report files are kept with no
  limit. With an empty holidays file, a holiday still gets a Morning brief and a Day report.
- **A list of more than a few hundred closed trades is slow to scroll back through.** The
  best-hours table in Analytics scrolls sideways when trades fall outside 9:00 to 15:00.
- **The new pages have no test under the opt-in worker** (the default worker's tests cover them),
  and the family's view of the journal is not in this release.

## v0.10.0 (14 Nov 2026)

Groundwork for the family view and the trade journal, which come in the next releases. Nothing you
trade with or look at changes. It includes everything in v0.9.0. **Publish it only after v0.9.0 has
installed and run one trading day.**

### What changes for you from the day you install it
- **Nothing on your screens.** Orders, the risk rules, charts, alerts, the screener, the watchlists
  and the portfolio work as in v0.9.0.
- **The price feed knows its clients.** At the deploy's next run, about ten minutes after the
  install, six key files appear together in `/etc/sudarshan/feed-clients/`, one for each SUDARSHAN
  service that asks the feed for prices. From then on the feed changes what it follows for a service
  only when that service shows its own key, so one service can no longer drop another's prices.
  Everything keeps running while this happens. A service that cannot read its key keeps the prices
  it already follows and says the feed did not take its new ones; no screen says "Real-time"
  without ticks.
- **The portfolio checks the Upstox Analytics Token once a day,** at its first start that day (three
  reads), so a lapsed token is said early.
- **Server notices on Telegram take turns with order and market alerts.** During a burst of market
  alerts a server notice waits a minute at most.
- **The portfolio's database gains two empty tables** (for tabs you may later share with family),
  made when the service starts; a rollback puts the old file back.
- **The price feed's state folder can be read only by the SUDARSHAN account and its group,** as the
  other services' folders already are.

### What you must do
- **Nothing when you publish.**
- **For the family view, when you want it** (it comes in a later release, switched off): run the
  one-time set-up from your SSH session, as written in `sudarshan/README.md` under "The family view's
  one-time set-up". It makes the family account, its own folder of keys and its own firewall rules,
  then checks that the account cannot read any of your secrets, and ends with `PASS.` Nothing else on
  the server changes, nothing runs for the family until that release arrives and you turn it on, and
  running it again is safe. Put ` --dry-run` after it to see first what it would do.

### What is refused now that used to be accepted
- **A request that changes what the price feed follows, without a service's key,** once the key
  files exist. Only SUDARSHAN's own services make such requests; the `curl` examples in
  `sudarshan/feed/README.md` now need the key's header.

### Still to check, or not modelled
- **The family and journal parts in this release do nothing yet:** the portfolio's reads for family
  members (a member sees only what the tabs shared with them reach, never another member's name or
  account), the family check and the family notices stay switched off until their own releases.
- **Upstox's orders and trades answers,** which the family view and the journal will read, were
  built from Upstox's documented fields, not from a captured answer. They are compared with the live
  book on the first session that uses them.
- **In the family view, a member not shown quantities would also miss the line saying how old the
  figures are** (that line travels with the quantities). This is settled before the family view is
  turned on.
- **If the alerts service cannot show the feed its key,** its log says "The price feed is not
  answering", which is not the cause. The prices it already follows keep coming.
- **If the server runs out of open files while the feed lists its key folder,** the feed reads the
  folder as empty and accepts requests without a key until its next listing.

## v0.9.0 (14 Nov 2026)

The new watchlists: sections inside a list, rows that follow an index's ATM option or its
current-month future by themselves, built-in lists, rankings from Upstox, favourite tabs, flags and
notes, a line with what you hold, copy and move between lists, TradingView import and export, and
alerts on a whole list. **All of it ships switched off** (`SUDARSHAN_WATCHLISTS_V2` is off): until a
later release turns it on, the watchlist page on the phone and the lists on /trading work exactly
as in v0.8.1, and nothing you trade with changes. It includes everything in v0.8.1. **Publish it
only after v0.8.1 has installed and run one trading day.**

### What changes for you from the day you install it
- **Nothing you can see.** The watchlist page, /trading's lists, the Holdings page and market alerts
  read as they do in v0.8.1.
- **Upstox holdings carry each row's ISIN inside the app** (the new watchlists match a holding to
  its NSE or BSE row by it). Nothing shows it yet, and every reader of the holdings was checked:
  none changes what it shows or decides.
- **A new file, `db/sudarshan_watchlists.db`.** The deploy creates it, backs it up with the app's
  database before each install and puts it back on a rollback. While the switch is off, the only
  write to it comes when a list is deleted or cleared (on /trading or the phone): that list's
  sections and layout there are cleared with it.
- **Market alerts' own database gains a table for alerts on a list** when the service starts, and the
  service reads it once a minute during market hours (there are none while the switch is off). It
  makes no call to the app or to Upstox for this. A rollback puts the old file back.
- **The release's build takes longer**, because the tests have grown: allow about 40 minutes after
  you tap Publish before its files are attached. The server installs it after that, outside market
  hours as before.

### What the new watchlists do, once they are turned on
- **Sections** inside a list (up to 20), each with one of five marks (a colour with its shape and
  name, never colour alone); a folded section stays folded on that phone. Edit mode saves a new order
  in one go; a symbol can be moved to a section, or copied or moved to another list.
- **Rows that follow:** an index's ATM option, ATM+2 and so on or a fixed strike, as one contract or
  as a strike row (CE, strike and PE in one row), or its current-month future. They roll by themselves
  at the close of expiry day and say "Rolled to ..." for a minute. Up to 20 in a list. Buy and Sell
  in their sheets open the usual order ticket on the contract the row shows.
- **Built-in lists:** Indices, NIFTY 50, NIFTY BANK, F&O stocks and Index futures, locked, with Make a
  copy. NIFTY 100, 200 and 500 and ten sector lists appear once their files are put on the server
  (`/etc/sudarshan/universes/`).
- **Rankings from Upstox** (gainers, losers, most active and Upstox's other categories, for index,
  stock and commodity futures and options): 20 rows, 50 on request, marked "Ranked by Upstox" with
  the ranking's age, never "Real-time". Pull down on a ranking to read it again.
- **Seven favourite tabs** (your first seven lists until you pin your own), **five flags** (Watch,
  Breakout, Results, Long term, Avoid; you can rename them) and **notes** of up to 500 characters on a
  symbol. Flags and notes are yours alone: the family view will never show them.
- **Sort** per list, high first or A to Z, with the change measured from the previous close or from
  today's open, saved on the server so the phone and a tablet agree.
- **"Show what I hold"** per list, off by default: each row adds the quantity you hold and your net
  position. While it is on, the page reads Holdings and Positions when it opens, after an order, on a
  reconnect and every 45 s while a market is open, as the Holdings page does.
- **Symbol search** that understands expiry words, strikes, ATM, ISIN and futures, with a suggestion
  for a typo.
- **TradingView:** export a list to the text TradingView imports (sections kept), and import a
  TradingView export into your lists (a file longer than 250 symbols is split).
- **Alerts on a list** (market alerts must be on too): one alert watches every symbol of a list or a
  section, follows the list's changes at once, and sends several firings close together as one
  Telegram message.
- **A change on any device reaches the phone within a second,** /trading's panel included.
- **Limits:** 50 lists, 250 symbols in a list, 20 sections. A list longer than 250 rows follows the 120
  rows around where you are scrolled; a row the page is not following shows its last price in grey
  with its time, never as current.

### What you must do
- **Nothing when you publish.** The deploy creates the watchlists file and adds
  `SUDARSHAN_WATCHLISTS_V2='off'` to the app's settings. No other setting changes.
- **On the first trading day after it installs,** open Holdings on the phone and on the web: the same
  rows, quantities and P&L as before. That is the check your rules ask for when a field is added to
  a broker's book; the ISIN itself is checked against Upstox's raw answer in the tests.
- **Turning it on is a later release's job,** after you say so. On the first day it is on, check:
  - a ranking opens with rows and an age that moves, and says how many contracts it left out, if any
    (Upstox's real answer has not been seen yet);
  - a symbol added on /trading appears on the phone within a second;
  - an ATM row's strike matches the option chain page's ATM, and on the next NIFTY expiry day the ATM
    and future rows roll at the close;
  - a quote read after 09:15 gives each row its open (change from today's open shows a dash until
    then);
  - two devices each on a 250-row list stay connected past 10 minutes;
  - pull down on a ranking: it reads again, and Chrome does not reload the page;
  - in Analyze mode, one Buy from a follow row's sheet and one from a ranking's sheet open the
    ticket on the right contract (your rules ask for one use of each new way into the ticket);
  - export one watchlist from TradingView and hand the file to the next work session, so the forms
    of index futures and BSE contracts can be checked (until then they are left out of export and
    import, with a sentence saying so).

### What is refused now that used to be accepted
- Nothing, while the switch is off.

### Still to check, or not modelled
- **Upstox's rankings are built from its documentation.** If its real answer has another shape, a
  ranking says it could not be read; it never shows an empty or wrong list as current.
- **TradingView's forms for index futures other than NIFTY and BANKNIFTY, and for BSE futures and
  options, are not checked yet,** so those rows are left out of an export and an import with a
  sentence naming them, until one real TradingView export confirms the forms.
- **A strike row added from a dated expiry tab follows the nearest expiry, not that date.** The form
  says so and says when it moves; a row that stays on one dated expiry needs a database step in a
  later release.
- **A note you are typing is lost if the symbol's sheet closes before Save** (Back, a tap outside,
  Buy). Your choice for a later release: save it when the sheet closes, or ask first.
- **Moves not saved in edit mode:** every way off the list asks first ("Save the new order?"), except
  leaving the page with the bottom bar, which drops them.
- **A section's menu has no Export yet;** export works from the list's menu.
- **Copying or importing 250 symbols into an existing list takes about 2 s** (measured on a test
  machine; the aim was under 1 s). The page stays usable meanwhile; it is to be measured on the
  server before turning it on, with the app's memory after a trading day with the switch on.
- **On a special-session expiry day** (none is announced), a follow row on an index contract rolls at
  the session's end rather than at the index's 15:30 stop, and the built-in Index futures list rolls
  its BSE futures at NSE's close for that day.

## v0.8.1 (13 Nov 2026)

The market's timings change on **Monday 7 Dec 2026** (SEBI's circular of 15 Oct 2026, NSE's of
6 Nov 2026): F&O trades to 15:45, an expiring index contract stops at 15:30 on its expiry day, and
a stock with derivatives closes by auction from 15:30 to 15:40. SUDARSHAN switches to them that
morning by itself. Before 7 Dec the hours stay as they are. Two things change from the day you
install it: what you see once an expiring contract stops at 15:40 on its expiry day (the second
item below), and a screen's 15:30 check that waits for an auction price that has not come is not
marked late and keeps the screen's later checks behind it (the fourth). It includes everything in
v0.8.0. **Publish it only after v0.8.0 has installed and run one trading day, and no later than
Friday 4 Dec**, so it is installed before the Monday it is for.

### What changes for you on 7 Dec 2026
- **F&O runs to 15:45 everywhere:** the charts on the phone and on /trading (the 15:40 five-minute
  candle opens on time, the last hourly candle closes at 15:45), the market status (the one Python
  strategies read too), Flow, and the daily loss limit's F&O session. A Python strategy keeps its
  own stop time: one saved with the 15:40 it was filled in with still stops at 15:40.
  To run it to the close, set Stop Time (IST) to 15:45 on its Edit Schedule page. A Flow Time
  Window with its own End Time keeps it the same way. Saved strategies are not changed.
- **An expiring index contract stops at 15:30 on its expiry day** (NIFTY, BANKNIFTY, SENSEX,
  NIFTYFPI and the others; a stock contract trades to 15:45). Its chart opens no candle after
  15:30 and its countdown ends at 15:30; the chart's marker and the order ticket say "Stopped
  trading at 15:30", never "Stale". The scalping terminal moves to the next expiry by itself at
  15:30 and says so ("The 08DEC26 expiry stopped trading at 15:30. Now showing 15DEC26."). Until
  6 Dec every expiring contract stops at 15:40, and from the day you install this the same happens
  then: the chart's marker and the order ticket say "Stopped trading at 15:40" where they said
  "Market closed", the scalping terminal moves on and says so, and Analyze mode refuses the
  contract's orders (see below).
- **Analyze mode settles an expiring index contract** at 15:30 on its expiry day, and a stock
  contract at 15:45. Until 6 Dec every expiring contract settles at 15:40. Your MIS square-off time
  does not change. An index contract is told from the master contract, so NIFTYFPI's and BSE's
  Focused IT's contracts settle at 15:30 too.
- **A stock with derivatives** trades to 15:30, then closes by auction. It shows "Closing auction ·
  price at about 15:40" until its price comes, and alerts wait for it until 15:45 at the latest (a
  price stamped a moment after 15:40 still counts). A screen holding such stocks (F&O stocks, a
  NIFTY list, a watchlist with one) makes its 15:30 check when their prices are all in, at about
  15:40, and at 15:45:05 at the latest. The check is on time, not marked late, and a watchlist
  screen's later checks (15:35 and 15:40 on a short timeframe) wait for it and come after it, in
  order. Before 7 Dec the same wait ends at 15:35:05 when a price has not come by 15:30:05, with
  the same rules. On the charts its auction price becomes the close of the day's last candle (the
  15:29 minute, the 15:25 five-minute candle, the 15:15 hourly candle), on every timeframe, and
  never opens a candle after 15:30.
- **An index's closing value**, if NSE sends it after 15:30 with the auction's prices, is taken
  until 15:45 as the day's last value: price and % move alerts judge it, the screener's index
  candles and the charts close at it. Whether or not it comes, a price or % move alert on an index
  at candle close judges the day's last candle (the one ending at 15:30) at 15:45:05, and a screen
  of indices makes its 15:30 check at 15:45:05 (on time, not marked late). **That is after F&O
  closes at 15:45, so that day such an alert or check cannot be acted on in F&O**; until 6 Dec it
  came at 15:30:05, with 10 minutes of F&O left. A screen with no index among its instruments, a
  watchlist screen included, does not wait for it. A watchlist screen that holds an index and F&O
  contracts makes its later checks after its 15:30 check, so at 15:45:05, after F&O closes (on a
  1-minute screen that is every check from 15:31 to 15:44); keep the index in a screen of its own
  to keep those checks on time.
- **A stock without derivatives** closes at 15:30 with no auction and keeps its usual close.
- **Auto-login** may log in until 15:45. Test now is refused from 09:00 to 15:45 while Upstox is
  connected, and the page names the day's hours.
- **Longer windows around the close:** the price feed stays connected until 15:55 and reconnects a
  stalled feed until 15:45; order alerts stay connected until 16:05; the nightly backup and
  history downloads wait until 16:05, and the portfolio's index history for the benchmarks now
  waits for them instead of failing the day.
- **The Upstox tab's closing record** is taken at 16:00 and marked "Taken late" after 16:30. The
  history names each record's time.
- **A day high or low alert on F&O** may start watching up to 15:44.
- **OpenAlgo's timings page** shows NFO and BFO at 15:40 with "15:45 from 7 Dec 2026" under it. A
  close you set yourself is never changed.

### What you must do
- **Nothing when you publish:** no setting changes and no database change.
- **Place your exits on an expiring index contract before 15:30 on its expiry day.** From Tue
  8 Dec an expiring NIFTY, BANKNIFTY or SENSEX contract cannot be traded after 15:30 on its expiry
  day. Check any exit you set for after 15:30: a strategy's exit time, a Python strategy's stop
  time, a Flow time window, an NRML position you meant to close near the old 15:40. From 15:30 the
  scalping terminal shows the next expiry by itself and says so, and its Close cannot close a
  position in the expiring contract either.
- **If you set your own NFO or BFO close** on the timings page, it stays as you set it on every
  date. Set it back to 15:40 to let it follow by itself, or to 15:45.
- **If you set your own window** in `SUDARSHAN_FEED_WINDOW`, `SUDARSHAN_ALERTS_WINDOW` or
  `SUDARSHAN_AUTOLOGIN_WINDOW`, it keeps its end, unless it ends at the usual time (15:50, 16:00
  and 15:40): that end moves 5 minutes later from 7 Dec, as the usual windows do.
- **On the morning of Mon 7 Dec, check:** the Auto login page says "from 09:00 to 15:45"; the
  timings page shows NFO today as 09:15-15:45; the feed's health shows hours 08:58-15:55.
- **That afternoon, check:** after 15:40 a NIFTY future's phone chart still forms candles (the 15:40
  candle opens); after about 15:40 RELIANCE's 15:25 five-minute candle closes at its auction price;
  from 15:30 to 15:45, NIFTY 50's and SENSEX's prices on their phone charts: whether they stay at
  their 15:29 value, change once at about 15:40 (the closing value), or keep changing (see "Still
  to check" below). Note which, for the next release.
- **Left to the server session that evening:** whether the portfolio's index history for the
  benchmarks ran after 16:05. Nothing on the phone shows it; the session reads
  `sudo journalctl -u sudarshan-portfolio -n 200 --no-pager`, where the day's line after 16:05 says
  "index history ok" (or "skipped" with nothing to fetch), never "failed".
- **On Tue 8 Dec (NIFTY expiry), check,** on charts and a scalping page opened that day: after 15:30
  the expiring NIFTY contract's chart opens no candle and says "Stopped trading at 15:30", the
  scalping terminal shows the next expiry and a notice saying so, and an Analyze order on the
  contract is refused; its Analyze position settles at 15:30.

### What is refused now that used to be accepted
- **In Analyze mode, an order on an expiring contract after its stop on its expiry day** (15:40
  until 6 Dec; from 7 Dec 15:30 for an index contract, 15:45 for a stock contract) is refused with
  "This contract stopped trading at 15:30 on its expiry day; the exchange would refuse it." (the
  contract's own stop in place of 15:30). It used to fill at the last price.

### Still to check, or not modelled
- **On 7 Dec after 15:30**, a stock without derivatives shows its close at 15:30 and no auction
  line. Which stocks close by auction comes from reports of NSE's circulars of 6 Nov 2026 (stocks
  with derivatives on any exchange); NSE's own text was not read.
- **An index's closing value after 15:30 is not confirmed.** Whether NSE sends NIFTY 50's and
  SENSEX's closing value with the auction's prices is to be seen on 7 Dec (the afternoon check
  above). If nothing comes, nothing changes, apart from the index alerts at candle close and the
  screens of indices being judged at 15:45:05.
- **Every index value from 15:30 to 15:45 counts as the closing value.** If NSE sends values during
  the auction (as it does in the pre-open), each one is judged as it comes: a price alert can fire
  on one that is not the close, and the day's last candle on the charts and in the screener takes
  its high or low (one at 26,100 at 15:31 and the close at 26,020 at 15:40 leave the 15:25
  five-minute candle with a high of 26,100 and a close of 26,020). If the 7 Dec check shows values
  during the auction, only the last one should count; that needs a fix.
- **Upstox's intraday history after 7 Dec is not seen yet.** If it gives the auction's price a
  candle of its own after 15:30, that candle shows on a chart loaded later; the live chart puts the
  price in the day's last candle. An hourly candle from 15:15 (and a 30-minute one) spans the close
  and takes a later trade, as it always has.
- **BSE's Focused IT index contracts** are told from the master in Analyze mode, the charts and the
  scalping terminal. Market alerts and the screener know index contracts by name (NIFTYFPI added),
  so a market alert on a Focused IT contract runs to 15:45 on its expiry day.
- **A stock is told from an index by the master contract**: an F&O name the master does not list
  as a cash stock reads as an index's. A stock whose F&O and cash names differ for a while (during
  a rename, say) would stop at 15:30 on its expiry day in Analyze mode, on the charts and in the
  scalping terminal. The app's log names every such name once a day (FOCIT, BSE's Focused IT, is
  expected there), so the server session can spot one.
- **The charts and the order ticket ask the server for an instrument's own hours when they open**;
  if the server cannot answer, they keep the exchange's hours, as before.
- **A chart, order ticket or scalping page left open from the previous day keeps that day's hours
  until you reload it.** On an expiry day such a chart does not know its contract stops at 15:30:
  it opens flat candles after 15:30 and says "Stale", and such a scalping page stays on the
  expiring contract. Reload them, or open them again, each morning.
- **While a 15:30 check waits** (for an auction price or an index's closing value), the Screener
  page's "next check" line can name the next trading day, or a 15:35 or 15:40 check that will only
  come after the waiting one. The checks themselves run in order; only the line is wrong.
- **A stock with derivatives that the screener does not follow** (past its limit of 320
  instruments) never gets an auction price there, so a screen holding one waits to 15:45:05 every
  day, and its later checks with it. Keep such screens smaller than the limit.
- **Deploy gate:** installs are still kept out only until 16:00, as your rules say. From 7 Dec an
  install between 16:01 and 16:05 can restart the order alerts while they are connected; they read
  the order book again afterwards.
- **Option greeks, IV and the straddle and gamma charts** assume NFO and BFO options expire at
  15:30. That is right for index options from 7 Dec and 15 minutes early for stock options on their
  expiry day.

## v0.8.0 (13 Nov 2026)

A logout on one device now signs out every device, the nightly backup can keep an encrypted copy
in your own Oracle storage bucket, and five fixes to the Risk page from the sandbox test of the
daily loss lock. It includes everything in v0.7.0. **Publish it only after v0.7.0 has installed and
run one trading day.** Nothing you trade with changes: orders, the risk rules themselves, the price
feed and API-key calls work as before.

### What changes for you
- **A logout ends every device's session.** A logout, a password change or a password reset on one
  device signs every other device out at its next page, read or reconnect, a phone that was asleep
  at the time included. Before, the other devices stayed signed in until 03:00.
- **A second device's login never signs the first one out** and never touches the price feed, as
  before. TradingView, Amibroker and the strategy host place orders with the API key, and none of
  this changes it: a logout or a password change does not change the API key (after a lost phone,
  see What you must do).
- **The app forgets the API key at every sign-out.** The copy the app keeps in the browser is
  removed as soon as a screen learns that its session has ended (a logout, a read the server
  refuses, a live connection refused after a logout elsewhere), before it goes to the login page.
  Before, it stayed until the next page load.
- **A logout that could not sign the other devices out says so.** If the server could not record
  the time, a logout from the menu at the top right, a password change or a reset tells you,
  instead of "Logged out successfully"; log in and log out once more from that menu. The Sign out
  buttons on a few other pages (Playground, Historify, the Flow editor, the broker sign-in page and
  the error page) do not say it yet. A password change or reset also keeps the
  auto-login's entry in Active Sessions, so an old session's next page no longer ends the Upstox
  login the change kept.
- **Old rows leave Active Sessions.** Rows of sessions the 03:00 expiry had already ended (the two
  October rows) go at the next login, or when the Security screen opens.
- **An offsite copy of the nightly backup, off until you set it up.** After each good backup the
  server encrypts a copy to your own certificate and uploads it to one Oracle Object Storage bucket
  of yours, which keeps every version. The private key stays on your laptop and on one offline
  copy, so a server that is taken over cannot read the copies. It can still upload new ones, junk
  or forged, even under the name of a copy already there: the bucket then keeps the earlier copy
  as a previous version, and a restore takes a copy by the time Oracle shows it was uploaded, from
  before anything suspicious happened, so it ignores them. Your bucket's two lifecycle rules (30
  days, then 30 more for a copy that is no longer the newest) are the only thing that deletes.
- **What the bucket costs.** It holds about 60 nights of copies. Oracle's Always Free allowance is
  20 GB; on a Pay As You Go account storage past it is billed, so set a budget alert and look at
  the bucket's size after the first weeks (README, "What it costs").
- **Told on Telegram when it matters:** "Tonight's offsite backup did not upload: (the reason). The
  local backup is fine." once a day per cause, after three tries for a busy or unreachable bucket;
  and a reminder every day from 15 days before the upload link's expiry date. That date is the
  one the console shows, and the last copy goes the day before it, because the console's expiry
  has a time of day. A refusal names the next step (a new upload link, or the set-up again). A
  good night is one journal line, no message.
- **The Risk page, from the sandbox test of the daily loss lock:**
  - every box that asks for the confirm phrase now says "Type your confirm phrase. It is STOP unless
    you changed it.", with its own reason beside it;
  - a forgotten phrase can be set back to STOP on the server (the command is in `sudarshan/README.md`,
    "The risk layer's confirm phrase, if it is forgotten", and under What you must do). It works at
    the next try, with no restart, and the phrase card says so. Every reset writes the History line
    "The confirm phrase was set back to the default on the server." and tells you on Telegram: "The
    confirm phrase was set back to the default on the server at (the time). If this was not you,
    change it in Settings > Risk and check who can reach the server.";
  - a wrong phrase is now written in History, from the app or Telegram, for a settings change and
    for turning the kill switch on or off: "A wrong confirm phrase was refused when asked to ..."
    with what was asked and how many tries in a row (one line, counted up), never what was typed;
    a box left empty is asked for again, not recorded;
  - after saving a daily limit at or below the day's loss, the warning "saving locks new orders until
    tomorrow" no longer stays on the card; the day card's chip says the rest;
  - in Analyze mode a refused order's message reads "NIFTY17NOV2625200CE: Daily loss limit reached:
    ...", without the word "Error".

### What you must do
- Nothing when you publish. The install adds one small table for the logout time.
- **If a phone is lost, or you change your password because a session may have been copied:**
  also open API Key in the profile menu, choose Regenerate, and put the new key into your
  TradingView alerts (and Amibroker and your strategies, if you use them). A logout or a password
  change does not change the API key, every signed-in screen could read it, and orders sent with
  it go out from the server's own address. Alerts that still carry the old key are refused from
  then on. The steps are in `sudarshan/README.md`, "Signing out every device, and a lost phone".
- **If you forget the confirm phrase:** on the server, run
  `cd /opt/sudarshan/apps/openalgo && sudo -u sudarshan .venv/bin/python -m sudarshan.guard.phrase --reset`,
  then set a new phrase in Settings > Risk. History and Telegram show every reset. A reset you did
  not make means someone can run commands on the server: change the phrase and have the server
  looked at.
- Once after the install, after the close: put the phone to sleep, log out on the laptop, then wake
  the phone. It should show the login page. Log in again on both (a logout also ends the Upstox
  login, as it always has). The two October rows should be gone from Active Sessions.
- When you want the offsite copy: the 12 steps in `sudarshan/README.md`, "Setting up the offsite
  copy": the Oracle console (a bucket with versioning on, two lifecycle rules, a budget alert), a
  key pair made on the laptop, and one `.bat`. The `.bat` sends only the public certificate, shows
  its fingerprint on the laptop and again on the server, and saves nothing until you type yes; then
  it asks for the link's expiry date and, in a hidden prompt, the upload link. On the server, root
  only makes the empty settings file; the settings are written by the job's own user, and no
  program from the app folder runs as root. The next morning, look for one file in the bucket.

### What is refused now that used to be accepted
- A device signed in before a logout, a password change or a password reset elsewhere is sent to the
  login page at its next page, read or reconnect.
- The offsite set-up refuses a private key (only the public certificate goes to the server), a
  certificate the nightly encryption cannot use, a run as root, and a settings file it did not
  make; each says what to do instead.

### Not in this release yet
- **The offsite copy has not met a real bucket yet**: the first night after your console steps is
  its first run, and one trial restore into a scratch folder is still to be done. The versioning
  and lifecycle steps follow Oracle's documentation; when you look for the first copy, check that
  the bucket's Object versioning reads Enabled.
- **The logout check on the phone** above is the first check of that change on the real server.
- The open points listed under v0.7.0 remain.

## v0.7.0 (12 Nov 2026)

Screener dashboards: a Dashboard tab of cards you choose, six more ready-made screens, and fixes to
how the screener reads the day's open, high, low and first minutes. It includes everything in
v0.6.1. **Publish it only after v0.6.1 has installed and run one trading day. The screener is
still switched off: publishing this release changes nothing you trade with or see, and none of the
changes below shows until you switch it on (v0.6.0, "What you must do").**

### What changes for you, once the screener is on
- **The Dashboard tab on the Screener page**, shown first. Each card is one of your screens:
  - a table card: its top 10 rows with LTP, % change and two values you pick;
  - a count card: how many instruments pass now, and how that moved through the day's runs.
  Add, arrange and remove cards and set each one up; a change made on one phone shows on your
  other phones at once. Three columns from 1,200 px wide.
- **Each card says what it is waiting for**: its own next check, "Real-time" only while its prices
  tick (a count card never says it), the feed or the Upstox login when either is down, and the
  close after the close. A card whose screen feeds a watchlist names that list.
- **Six more ready-made screens**, each saying in its description how it differs from the scan it
  was modelled on.
- **Day lines are judged on the forming day candle** at its minute closes, so a screen of daily
  lines can match during the session instead of only after the close.
- **The day's open, high and low are the exchange's**, from the day candle the feed carries, not
  the first price the screener happened to see. When that candle is missing the instrument reads
  "Not checked" and names which of the three is missing.
- **A screen made or resumed during the session runs once at once** on the latest closed candle.
  After an upgrade or a restart the first run lands on the latest closed candle, marked late when
  the restart delayed it.
- **Two open points of v0.6.0 are fixed:**
  - an instrument first followed after the open reads its day as not checked, instead of judging
    its open, high, low and gap from that moment;
  - an instrument followed again the same day starts its volume from then, so its next candle is
    no false volume spike, and its gap reads not checked.
- **Restarts:** an instrument let go before a restart keeps its gap from the moment it was let go,
  and a restart during the morning contract download keeps that wait out of the first candle.
- **The 09:15 candle's volume.** When the screener starts before the open and a cash stock hears no
  pre-open price, it takes the stock's first trade as the baseline, so the pre-open auction's
  volume is not counted into the 09:15 candle. Options and futures, which have no pre-open session,
  count their first minute whole.
- **The dashboard reads less:** a card reads only its own screen's runs, and the page reads the
  dashboard once, not twice, after it opens or the phone wakes.

### What you must do
- Nothing when you publish. The screener stays off.
- On the first session with the screener on: add one table card and one count card, and check the
  09:15 candle's volume of two or three liquid option strikes against Upstox's 1-minute candles.

### What is refused now that used to be accepted
- Nothing existing changes. On the Dashboard tab, Add a card stays off until the dashboard has been
  read, so it never answers "changed on another screen" when nothing changed.

### Not in this release yet
- **A frame costs about 30 ms on a mid-range phone with 20 cards while prices stream**, about 30
  frames a second; no price is lost or held past the next frame. Planned: rebuild a card only when
  its own figures change.
- **The cash pre-open baseline has not met a live session yet**: it is checked on the first session
  with the screener on.
- **History before today** still waits for the feed's request governor, as in v0.6.0; a card for a
  screen that needs it says it waits for the history download.
- The other open points listed under v0.6.0 remain.

## v0.6.1 (9 Nov 2026)

Fixes from the sandbox checks of 9 Nov: the order ticket's buttons always in view, an exit from
the Positions table that asks first, cancel messages that say who cancelled, the kill switch's
report and History, the Strategy Builder's feed chip, and the daily loss limit's sandbox figure,
which now moves with the price. It includes everything in v0.6.0. **Publish it only after v0.6.0
has installed and run one trading day.**

### What changes for you
- **The order ticket fits a short window.** On a laptop window of about 650 px the ticket's body
  scrolls and Place and Cancel stay in view.
- **An exit from the Positions table asks first:** "Exit NIFTY 27 OCT 25900 CE: sell 130 at
  market?" with an Exit button. It sends once however it is tapped, and the message says what was
  sent ("Exit sent: sell 130 NIFTY 27 OCT 25900 CE"), not the old "BUY Order Placed ... Qty: 0" for
  closing a long.
- **Who cancelled an order.** "Cancelled by the kill switch." appears only for an order the kill
  switch's own report lists. Any other cancel you did not make on this screen says "Cancelled in
  the sandbox, not from this screen." or "Cancelled at Upstox, not from this screen." While the
  kill switch is running, its cancel messages come with its report (at most 60 s later).
- **The kill switch's report** says the sandbox's Exit all in a sentence: "The sandbox's Exit all
  closed 1 position.", with "could not close N" or "found no open positions to close" when that is
  what happened.
- **Risk History** shows an activation at the same time as the card, and says whether it came from
  Telegram or the app.
- **The Strategy Builder's feed chip** says "Real-time", "Reconnecting", "Delayed · updated 12s
  ago" or "Loading", never "Live" (LIVE is only the trading mode), and it shows on a phone too.
- **The daily loss limit's sandbox figure** is worked out at the moment it is read, from the
  sandbox's positions and prices with the sandbox's own arithmetic (a feed price at most 5 s old,
  as on Positions; Upstox's quote answers kept for 1 s). The Risk card now moves with the price and
  matches Positions, and a part exit is never counted twice. Before, the card and the limit read a
  stored figure that moved only while some screen had the sandbox positions open, so they could
  judge an old loss. An exit never waits for this figure: only an order that adds risk reads it.

### What you must do
- Nothing to set. At the first sandbox session after it installs, open Risk with a sandbox
  position open and see the day's figure move with the price and match Positions.

### What is refused now that used to be accepted
- **New sandbox orders pause when today's sandbox figure cannot be worked out**, while the daily
  loss limit is on: an open position with no feed price for 5 s and Upstox's quote refused, busy or
  slower than 4 s. The order answers "New orders are paused: today's P&L could not be read from the
  sandbox, so the daily loss limit cannot be checked. ...", and the banner, chip and card say
  "today's P&L cannot be read · new orders paused, exits go" until a price comes. Before, the order
  was judged on the last stored figure, however old. Exits, cancels, resting stops, Exit all and
  the kill switch still go.
  - An order that both closes and opens (a reversal from TradingView or the ticket) sends only its
    closing part meanwhile, as it does on a locked day.
  - A basket that adds risk is refused whole, as on a locked day; a basket of exits only goes.
  - A sandbox GTT whose order triggers meanwhile is rejected and Telegram says it will not fire
    again: place it again once prices are back.

### Not in this release yet
- The Live stage of the risk guard is unchanged and still not switched on for Live orders. When it
  is, the phone's 60 s wait for the kill switch's report may end before a Live report arrives, and
  a cancel it made then reads "Cancelled at Upstox, not from this screen."
- Under the default worker, Upstox's own wait after "too many requests" can still use up the 4 s
  quote read (the price band's quote read has the same limit).
- Today's booked P&L is still the sandbox funds row's, reset by the sandbox's daily job.
- An expired contract the sandbox has not settled yet is valued at the price its settlement will
  use (its last stored price), not at a market price.
- There is still no screen to create a GTT order.

## v0.6.0 (8 Nov 2026)

The screener: your own screens over F&O stocks, futures, indices, option strikes or a watchlist,
checked at every candle close, ranked, fed into a watchlist and told on Telegram. The portfolio
gains loans on a tab, notes on prices, yield on cost, a dashboard card, and the Upstox trade
history and P&L. It includes everything in v0.5.2, which was not published on its own, so
v0.5.2's steps come with this install (the first bullet under "What you must do"). **The screener
ships switched off: publishing this release changes nothing you trade with, and nothing is
screened until you switch it on after the two checks below.**

### What changes for you
- **The Screener page (menu: Screener), switched off by this release.** While it is off the page
  says nothing is being screened because the screener is switched off on the server, the
  dashboard card is not drawn, and the service opens no database and follows no instrument at the
  price feed (when it starts, it only asks the feed to let go of any it followed before). The
  screener itself never places an order; Buy and Sell on a results row open the usual order
  ticket.
- **What it does once you switch it on:**
  - A screen is a set of conditions in plain words (price, indicators, price action, the opening
    range, VWAP, candle patterns, open interest and option figures) over a universe: F&O stocks,
    stock or index futures, indices, NIFTY 50 or NIFTY BANK, option strikes around the money, or
    one of your watchlists.
  - It is checked 5 s after every close of its candle (1 minute up to a day) or once after the
    close, from the price feed's ticks, for up to 320 instruments followed tick by tick. An
    instrument it cannot judge says why ("Not checked: ...") and never counts as a miss.
  - Matches are ranked as the screen says and can be added to a watchlist: a new
    "Screener: <name>" list or one of yours. Each row says when it came in, how long it has been
    there, whether it is missing and when it left; a row you remove stays out ("Removed by you"),
    your own items are never touched, and you can pin a row.
  - A run worth telling sends one Telegram line through market alerts, with a toast whose View
    opens the screen, under the rules you set for each screen: fewest matches, once per stock a
    day, skip empty checks, pause after the first, a cap. **Market alerts must be switched on for
    it: they ship off, and with them off the run says "No alert sent: ..." and nothing reaches
    Telegram.**
  - Results move as each run arrives, and their prices with every tick (the first 100 rows). The
    History tab rewinds any run of the last 100 days to its whole match set.
  - The Library has nine ready-made screens. Two can be used now: ORB breakout and VWAP reclaim.
    Six say what they wait for (history before today, or the daily store of open interest and
    implied volatility); Delivery spike needs the daily delivery file.
  - The dashboard gets a "Screener today" card beside Holdings.
- **The ring services share one slice**, whether the screener is on or off: together they keep the
  CPU share they had before and use at most 2.5 GB of memory (slowed from 2 GB); each service
  keeps its own smaller limits.
- **The deploy** installs `sudarshan-screener` and writes `SUDARSHAN_SCREENER='off'` into
  `/etc/sudarshan/screener.env` only when the file has no value. It never writes `on` and never
  changes a value you set.

- **Portfolio:**
  - **Loans belong to a tab.** A tab with a loan shows net worth: what you hold less what you owe.
    Loans entered before this release appear under "Loans not on a tab" on the Summary, each with
    "Move to a tab".
  - **Notes on prices.** A widget in Customize lists every price you keep by hand, with its date. A
    fund NAV you type stands on its own day and gives way to a newer AMFI NAV.
  - **Yield on cost:** the income of the last 12 months on the shares that received it, divided by
    what those shares cost; and income by financial year.
  - **The dashboard card**, off until you switch it on, on each phone: the Upstox account and up to
    4 pinned tabs. When Upstox is slow the card shows "reading"; an account it could not read shows
    "Not read" with the time of the last good read, never Rs 0.00.
  - **Trades and P&L on the Upstox tab:** the trade history of three financial years and the
    trade-wise P&L with every charge listed. A charge Upstox does not give reads "not given", never
    0. A year counts as final only when it was read in full on or after 3 April; "Read again"
    re-reads any year, still inside SUDARSHAN's own reading budget (when it is spent it says so and
    keeps the figures it had). A year with more trades than one read holds (10,000 in a segment) is
    read again in steps, each from the page the last one stopped at, and the note says so. The
    steps go on at the nightly read, when you open the year, or when you tap Read again, and the
    figures shown stay the last complete read until the last step is in.

### What you must do
- **v0.5.2's steps, with this install** (v0.5.2 itself was not published; its section below says
  what each fix does):
  - on the Telegram page (OpenAlgo, Telegram Bot), remove any linked chat that is not your own;
  - send /link again only if you regenerated the API key since you linked;
  - if your risk confirm phrase is still the shipped one, set your own on the Risk page;
  - after the install, Freeze Quantities shows NIFTY 1800 and BANKNIFTY 900. If it does not, the
    install rolled back (the server's Telegram notice says so): keep single NIFTY orders within
    27 lots and BANKNIFTY within 30, and tell me.
- **Nothing else when you publish.** The screener stays off.
- **Before switching it on, the replay check on a recorded day, with the screener still off.** After
  a trading day's close, run the commands under "The replay check" in
  `sudarshan/screener/README.md`, the part for the first switch-on. It passes when it prints a line
  for each 5-minute close and ends with "N runs replayed from ...".
- **Then one live session, on a non-expiry trading day** (about 20 minutes on the phone):
  - before 09:15, set `SUDARSHAN_SCREENER='on'` in `/etc/sudarshan/screener.env` and run
    `systemctl restart sudarshan-screener`; the Screener page no longer says it is switched off;
  - make VWAP reclaim from the Library with a new watchlist, and resume it (a ready-made screen
    starts paused), **also before 09:15**: an instrument followed from the moment you make a
    screen counts its volume from then, but its day's open, high, low and the gap are taken from
    that moment too, so a screen made at 10:00 judges them from 10:00;
  - switch market alerts on first if you want the Telegram line to arrive;
  - between 11:00 and 12:00, compare one 5-minute run with TradingView for two matches and two
    non-matches: the 5-minute VWAP and the 20-candle volume average. Nothing can match before
    about 10:55, when the average has its 20 candles. (The plan named 15-min EMA cross, which waits
    for history in this release.)
  - the phone watchlist shows the new list with its Auto tag and "New" chips; remove one row by hand
    and see it stay out ("Removed by you" on the screen's membership);
  - one Analyzer-mode Buy and Sell from a results row;
  - after the close, the replay check with `--from-db --compare` (the README's first command) ends
    with "all match", and the 1-minute bars of five instruments match Upstox's intraday candles.
- **Keep it on only when both checks are clean.** To switch it off, set `'off'` and restart: it then
  lets go of its instruments at the price feed.
- **Run the compare again after the second day on.** The faults the release review found showed
  from day 2 (yesterday's bars counted as today's, members not carried over); the fixes are tested
  across midnight but have not yet met a real second day.

- **Check the Upstox tab's Trades and P&L once against Upstox's own P&L report** for the last
  financial year: the totals and the charges. If every year shows "partial" with a count note,
  tell me: Upstox counts trades differently from what was built.

### What is refused now that used to be accepted
- Nothing existing changes. New, on the Screener page: a 13th screen checking during the day
  (made, resumed or edited), more than 6 previews or 60 changes a minute, and every screener
  request from a family (view-only) session, reads included.

### Not in this release yet
- Portfolio: the TDS flag on dividends, the PDF export and family sharing of tabs.
- **History before today and the daily stores** (open interest, implied volatility, India VIX) wait
  for the feed's request governor, which ships off. Until you turn it on, a screen that needs more
  candles than one day gives says so ("Not checked: needs 151 candles of 15 minutes; a day gives
  25, ..."), the six ready-made screens above cannot be used, and the option chain is not
  snapshotted after the close.
- **Open points from the review:**
  - an option window is not moved during the day, and a watchlist universe is read again only when
    a screen changes or the universes are rebuilt;
  - a screen that would pass 320 instruments is not refused when saved: the instruments past the
    limit read "Not checked: past the 320 instruments the screener can follow tick by tick";
  - every instrument that is not checked is still stored at every run (values 7 days, the run 100);
  - a stock in a digest that never reached Telegram still counts as told for that day;
  - after a screen moves to another watchlist, the items it added to the old list stay there;
  - a plain `systemctl stop` keeps the screener's instruments at the feed for the restart, as
    market alerts do: switch it off, or remove it, to let them go;
  - a screen paused and resumed during the day, or an instrument that leaves the screener's list
    and comes back, counts the volume traded meanwhile into its first candle after it comes back,
    so that candle can look like a volume spike. The screener ships off and this is fixed before
    it is switched on; until then, make and resume screens before 09:15;
  - the day's open, high, low and gap of an instrument first followed during the session start at
    that moment, so a screen made at 10:00 judges them from 10:00.

## v0.5.2 (14 Nov 2026)

A small security release on top of v0.5.1: NSE's freeze limits from 2 November, three security
fixes from OpenAlgo (the Telegram bot's /link, old logins on the market data helper pages, forged
order postbacks), and the kill switch's Telegram command checking the same link. It includes
everything in v0.5.1, and through it v0.5.0 and v0.4.1. **It is a security release, so by your
choice it may be published before v0.5.1 has run a trading day. v0.5.1's checks still apply: its
phone check after this install, and its first Live trading day's checks on Monday 16 Nov.**

### What changes for you
- **NSE's freeze limits from 2 November are set on install, and stay set.** NIFTY 1,800 (27 lots
  of 65), BANKNIFTY 900 (30 lots of 30), FINNIFTY 1,800, MIDCPNIFTY 2,800, NIFTYNXT50 600 and
  NIFTYFPI 8,500. v0.5.1 still had October's (NIFTY 3,510, BANKNIFTY 1,440), and every install put
  them back, a value typed in on the Freeze Quantities page included. Now:
  - the scalping terminal's Close, Close all and auto-exit split a NIFTY close above 27 lots
    (BANKNIFTY above 30) into orders the exchange accepts, where one order of 28 to 54 NIFTY lots
    (31 to 48 BANKNIFTY) was rejected and left the position open;
  - /trading refuses an order above the limit on screen, naming the limit, where the exchange
    rejected it after it was sent;
  - a limit you set yourself that NSE never published (1,755 for NIFTY, say) is kept, on this
    install and every later one.
- **The Telegram bot's /link checks the key on this server.** /link used to ask the server typed
  in the command whether the key was good, so anyone who found the bot could link a chat through a
  server of their own. That chat could then switch you between Live and Analyze (in Analyze your
  next orders go to the sandbox and report success) and stop your Python strategies. Now /link
  takes only this server's API key, checked before anything is sent anywhere. /mode, /stoppython,
  their buttons, "Close all + Stop strategies" and /killswitch check the chat's key again each
  time: a chat whose key is not this server's API key now is asked to link again, and nothing
  happens.
- **Old logins cannot read the market data helper pages.** The pages that give the app's screens
  your API key and the market data settings took any cookie with your user name in it, even one
  from before the 03:00 logout, and from midnight to 03:00 a login of any age passed every check.
  Now a login from before the most recent 03:00 is refused everywhere, at any hour; these pages
  answer it as signed out and end nothing. Your ordinary day is unchanged: a login after 03:00
  holds until the next 03:00, past midnight included.
- **Forged order postbacks are refused.** Anyone who could reach the server could post a made-up
  Upstox fill to its postback address. It went out as a live order update, which the strategy
  module applies to its orders and which can start a Flow workflow that places orders. Every
  Upstox postback is now refused before it is read. SUDARSHAN never used them: your order updates
  come through Upstox's order stream, which OpenAlgo opens itself at login, so order alerts, the
  books and the strategy module are unchanged.

### What you must do
- **Publish it** (the link is in your task list). On a Saturday the deploy timer installs it at
  once.
- **On the Telegram page (OpenAlgo, Telegram Bot), remove any linked chat that is not your own.**
  A chat a stranger linked before this release can no longer act on the server, but it stays in
  the list until you remove it, and while it is there your order alerts can go to it instead of
  you.
- **Send /link again only if you regenerated the API key since you linked.** Until you do, /mode,
  /stoppython and /killswitch ask you to link again. A chat linked with your current key needs
  nothing.
- **If your risk confirm phrase is still the shipped one, set your own on the Risk page.** The
  shipped phrase is in this public repository. Only you type the phrase, and once the guard checks
  Live, /killswitch exit with it cancels your orders and exits every position.
- **Check after the install (1 minute):** Freeze Quantities shows NIFTY 1800 and BANKNIFTY 900.
  If it does not, the install rolled back (the database goes back as it was, and the server's
  Telegram notice says it rolled back), so keep single NIFTY orders within 27 lots and BANKNIFTY
  within 30 until it is installed, and tell me. In Analyze mode, a 30-lot
  NIFTY scalping Close goes as 27 lots and 3.
- **Publish a release prepared before this one only once its notes say it includes v0.5.2.** One
  that does not puts the October limits back when it installs.

### What is refused now that used to be accepted
- **Telegram /link with a key that is not this server's API key**, before anything is sent.
- **/mode, /stoppython, their buttons, "Close all + Stop strategies" and /killswitch** from a chat
  whose stored key is not this server's API key now: asked to link again, nothing done.
- **A login from before the most recent 03:00**, between midnight and 03:00 as at any other hour:
  the market data helper pages answer it as signed out, the app's live connection refuses it, and
  any other page sends it to the login page.
- **Every Upstox order postback** (and Dhan's, Fyers', Angel One's and AliceBlue's): refused before
  it is read. Zerodha's, which carry a signature, are still checked and accepted.
- **An order above the freeze limit from /trading**: refused on screen, naming the limit. The
  exchange refused these anyway.
- Everything else goes as before. Your TradingView alerts, scripts and API calls use the API key
  and are not affected.

### Not in this release yet
- **The order ticket, Exit, Exit all, TradingView, scripts and the strategy module do not split at
  the freeze limit.** Each sends one order, so closing a NIFTY position over 27 lots (BANKNIFTY over
  30) that way is refused by Upstox, as it has been since 2 November. Close it in parts, or keep
  positions within those sizes.
- **A device signed out from another device, or a copied cookie, still counts as signed in until
  03:00**, as in v0.5.1, so it can still read the market data helper pages until then.
- **Between midnight and 03:00, a login refused for being old signs every device out.** A browser
  that still holds a login from before the previous 03:00 and opens a page in that window now ends
  the session on all your devices and the day's Upstox login in SUDARSHAN, up to three hours before
  the usual 03:00, where v0.5.1 let that old login in. Markets are closed then and Upstox's login
  ends at 03:30 anyway; the next morning's login is as usual.
- Everything under v0.5.1's "Not in this release yet" still stands.

## v0.5.1 (8 Nov 2026)

Live exits close what Upstox's positions do not show yet, reversals and the scalping and strategy
exits keep to the one-at-a-time rule, a close Upstox did not answer is said and held as not
confirmed, the risk guard gets the fixes it needs before it can check Live, and order updates
now reach only your own signed-in screens. It includes
everything in v0.5.0 and v0.4.1. **Publish it only after v0.4.1 has installed and run one trading
day on its own: Wednesday 11 Nov after the close, or later (Tuesday 10 Nov is a market holiday).
v0.5.0 is not published on its own: this release carries it to the server.**

### What changes for you
- **Order updates reach only your own signed-in screens.** The app's live connection used to send
  every order event (symbol, side, order id, product) to anyone who opened it, signed in or not.
  It now refuses a connection without your session, and sends order and alert events only to
  screens that passed that check. A refused or dropped connection is tried again after a short
  pause; while it is not connected the screen says "Order updates · Reconnecting" and never shows
  old updates as current. A screen left open past 03:00 goes to the login page by itself.
- **A logout on another device ends this one cleanly.** After you log out on the laptop, the phone
  says "You have been logged out from another device" and shows the login form within a few
  seconds, and stays on it after a reload of that page, where it used to bounce between the login
  page and the dashboard. It makes at most one automatic trip to the login page a minute, so it
  cannot bounce; a screen that learns within that minute that the session has ended shows "Order
  updates · Sign in again to get them" with a button.
- **Exit all closes a position Upstox's positions do not show yet.** A position bought seconds ago
  is in Upstox's order list before its positions list. Exit all used to name it and leave it to
  you; it now exits it from its fills (the contract, product and size from the order rows),
  through the same one-at-a-time rule and time limit as every other position. When one of those
  cannot be worked out, it is named as not closed, never counted as closed.
- **A product traded today that Upstox lists only in another product is still named, not sent.**
  A conversion in the Upstox app (Intraday to Delivery, say) whose new row is not shown yet cannot
  be told from a fresh position, and an exit sent in the old product would open the opposite one.
  Exit all says so and asks you to check Positions.
- **Exit all never says "squared off" over a position it could not see.** An order Upstox shows
  complete with no filled quantity is unknown, not 0: its position is named as not sized, where
  Exit all used to miss it. When Upstox's order list does not come in time and the positions show
  nothing open (closed positions at 0, or a sale from holdings), it says the order list was not
  checked. A reversal whose resting order still works is named, not passed over as flat.
- **A sale from holdings is left alone**, whether Upstox lists it or not and whether the order list
  came or not: never bought back, never named as a position to close. An F&O Delivery (NRML) short
  is still a position.
- **TradingView reversals and part exits** (a smart order to another size that reduces or reverses
  the position) now hold the position while they are placed, and the hold stays until Upstox's
  order list shows the order ended. A repeated reversal is refused while the first is being
  placed, is not yet seen ended, or a market order works on the side that closes the position, so
  it can no longer go beside a first one that part-filled and rests. Exit all leaves the position
  to it meanwhile. The refusal says this order was not sent and what to check before sending it
  again. One sent after the first is seen complete goes, sized from today's fills.
- **The scalping terminal and the strategy module keep to the one-at-a-time rule in Live**: the
  terminal's Close, Close all and trailing stop auto-exit, and the strategy module's exits (basket
  and signal). A close is refused while another exit of the position is being placed or an earlier
  one still works at Upstox, and the next exit from any surface waits for it. The order list is
  read only while an earlier exit is held, with the session the terminal's own order uses.
- **A close Upstox does not answer reads "not confirmed".** When Upstox times out on a scalping
  close, the terminal says "This exit is not confirmed: it may have gone through. Check Orders
  before sending it again." instead of the raw error. Close all leads with "No scalping close is
  confirmed." or "Closed N of M scalping positions." and names each position; "No scalping
  position was closed" only when every close was refused, and never "success" over a refusal.
  Such a close (the strategy module's too) holds the position for 150 s, then for as long as
  Upstox shows a market order working on its closing side or its order list cannot be read, up to
  16 h: both size the next close from Upstox's positions, which can show the first fill a minute
  late. The refusal says the
  earlier exit is not confirmed, and to close from the Upstox app only if that exit is not in
  Orders.
- **The strategy module records a held exit as a hold** ("held, to be sent again", at warn) on
  both the basket and the signal path, not as a rejection; the leg stays managed and the next
  tick, the pending stop or the next exit signal sends it.
- **The risk guard, still Analyze mode only.** These are the fixes Live waits for, and act only
  once the guard checks Live:
  - the gate judges an exit on the order list its caller has just read (one read for all of Exit
    all's exits), and only inside that call;
  - it reads a position Upstox's positions do not list yet from the day's fills, so the kill
    switch lets its exit go; but a product of an instrument listed in another product is read as
    the positions show it (it may be a conversion), so an order there is judged on the positions
    alone;
  - a market exit's claim lasts while Upstox shows the order working, never past 16 h; an
    entry's or a resting order's claim ends 150 s after its answer, as before;
  - with Upstox's order list unreadable and Exit all asked, the kill switch cancels nothing and
    sends nothing, so your stop-loss orders keep working, and looks for the order list again 2 s
    later; an Exit all that sent nothing because the order list did not come is tried once more;
    when the switch did cancel stops and Exit all then left a position with nothing working (not
    sized, out of time, or a position Upstox does not list that it could not size or that may be
    a conversion), it says that position is open with its stop-loss order cancelled and points to
    the Upstox app;
  - its words never deny a cancel that went before, and a cancel that may have reached Upstox
    reads "not confirmed";
  - when Upstox's positions cannot be read, the day's loss figure comes from a read at most 15 s
    old, not 150 s;
  - Upstox's answer that no order is open counts as nothing to cancel only when it is the whole
    answer;
  - a smart order to size 0 from flat is judged as sending nothing, as the order path sends;
  - an order Upstox shows with no filled quantity that has filled nothing (rejected, or waiting
    for validation or its trigger) no longer stops every exit.

### What you must do
- **Publish it** (the link is in your task list) on Wednesday 11 Nov after the close or later, once
  v0.4.1 has run a trading day. It brings v0.5.0 with it, so v0.5.0's checks apply as well.
- **Check on your phone after the install (2 minutes, after the close):** with the app open on the
  phone, log out on the laptop. The phone shows "You have been logged out from another device" and
  the login form within a few seconds, with no flicker, and is still on the form after a reload.
  Sign in again: the laptop's logout signs Upstox out too, so this includes the Upstox login; live
  order updates then come back without a reload. Then lock the phone for two minutes and unlock
  it: "Reconnecting" briefly, then live again.
- **After a scalping close says "not confirmed", check Orders before closing again.** SUDARSHAN
  holds that position for 150 s, and longer while a market order of yours works on its closing
  side or Upstox's order list cannot be read. To close it sooner, use the Upstox app, and only if
  the first exit is not in Orders.
- **On the first Live trading day, check and tell me:**
  1. how soon Upstox's order list shows an order just placed (it sets how often a repeated
     reversal, or Exit all over a fresh reversal, says "not confirmed");
  2. whether a market order with price protection part-fills and rests at Upstox, and for how long;
  3. one scalping close of a contract within 150 s of an app Exit of it: it should go once Orders
     shows the first one complete; and what the terminal says when Upstox is slow;
  4. Positions before and after converting one lot, and whether a closed position at 0 stays
     listed;
  5. whether Upstox's positions list a sale from holdings;
  6. which order statuses Upstox sends with no filled quantity, and that a part-filled order never
     shows as rejected;
  7. Upstox's answer to Cancel all when no order is open;
  8. how far Upstox's positions lag a fill (it sets the window in the last point under "Not in
     this release yet");
  9. MCX, for when the guard checks Live: its claim on a market exit sent in the evening is kept
     into the next morning, which costs one order list read then; the next morning's first MCX
     order should go as usual.

### What is refused now that used to be accepted
- **The app's live connection without your session**: refused, and a screen whose session has
  ended is sent to the login page. Your TradingView alerts, scripts and API calls are not
  affected: they use the API key, not this connection.
- **Live, Exit all** with the order list not in time and nothing open in the positions: it says
  the order list was not checked, where it used to answer "squared off". Nothing is sent either
  way.
- **Live, a TradingView reversal or part exit** while an exit or a reversal of the position is
  being placed, or is not yet seen ended in the order list: refused, with the reason. (One while a
  market order works on the closing side was refused already.)
- **Live, the scalping terminal's Close, Close all and auto-exit, and the strategy module's
  exits:** refused while another exit of the position is being placed or still works at Upstox,
  and for at least 150 s after one of theirs that Upstox did not answer. The trailing stop tries
  again every 3 s, the strategy module on its next tick.
- Everything else goes as before, and the sandbox is left alone on every surface. Newly sent: an
  Exit all of a position Upstox's positions do not list yet, sized from its fills.

### Not in this release yet
- **The guard still checks Analyze mode only.** Live waits for sessions S1 and S2 and the first
  Live day's checks above.
- **The scalping terminal and the strategy module still size their exits from their own books.**
  Once Upstox shows an earlier exit complete, the hold ends, and a close sent before Upstox's
  positions show that fill can close the position a second time. A close Upstox did not answer is
  held 150 s for this reason; one it answered is not.
- **The strategy module's log records an exit Upstox did not answer as rejected**, with the
  failure's own words; it is held and sent again as above.
- **Once the guard checks Live, a position Upstox does not list and that cannot be sized reads as
  flat**, so under the kill switch its exit is refused as opening; Exit all names it, and you
  close it from the Upstox app. The same holds for a product that may be a conversion.
- **The kill switch's stop warning does not count a position whose exit Upstox itself refused.**
- **A reversal back inside the positions' lag:** long 65, reversed to -65, reversed back to +65
  while Upstox's positions still show +65: the order reads as nothing to do and the account stays
  at -65. It was like this before; check 8 above sets how wide the window is.
- **Plain TradingView order alerts** are still not judged as exits, as in v0.4.1.
- **A logout on one device does not end a device that is not open at the time** (a phone locked
  for more than a minute counts), or one with a request still on its way: that device stays signed
  in until 03:00 unless it lands on the login page. Ending every session at once needs a separate
  change to how sessions end.
- **Two devices on the same home Wi-Fi:** the later sign-in replaces the session record of the
  device that signed in first, so that device keeps working but is asked to sign in again if it
  lands on the login page (for example from the home page's Login button).

## v0.5.0 (6 Nov 2026)

The Portfolio page: your Upstox account read-only, and portfolios you keep yourself. It includes
everything in v0.4.1. **It is not published on its own: v0.5.1 carries it to the server.**

### What changes for you
- **The Portfolio page, switched on by this release.** It never places or changes an order, and it
  reads Upstox only, with the read-only token. You can turn it off with `SUDARSHAN_PORTFOLIO` set to
  `off` in OpenAlgo's `.env`; later releases leave your value alone.
- **The Upstox tab:** holdings, positions, MTF positions and funds, read when you open the tab,
  after each order and on a slow re-sync while the market is open, and shown with how old they are. Funds cannot be read from midnight to 05:30; the tab says so
  instead of showing an error.
- **Your own tabs:** shares, ETFs, mutual funds, gold, deposits, anything with a value. Every figure
  comes from your entries and prices; nothing is typed in as a total. Buys, sells, dividends,
  interest, fees, transfers, splits, bonus shares and rights. Sales use FIFO for each account and
  asset. A tab shows value, invested, gain, today, XIRR, time-weighted return, allocation by class,
  sector, cap size, account, member and tag, filters, saved views and a layout of your own.
- **Import and export:** a generic CSV or a Zerodha tradebook, up to 900 KB and 5,000 rows. You see a
  preview first, then add the rows, and you can undo the whole import. The same file twice adds nothing.
  Export gives a CSV that reads back to the same entries.
- **Prices:** live from the feed for what you hold (the 200 most valuable holdings; the rest at their
  last closing record), mutual funds from AMFI's nightly list, and anything else at the value you
  entered, with a note when it is old.
- **History of the Upstox tab:** a closing record is taken 15 minutes after the close and settled the
  next morning. A part Upstox did not answer for is shown as not known, never as 0.

### What you must do
- **Publish v0.5.1, not this one:** v0.5.1 carries this release with it.
- **Check on your phone after the first trading day:**
  - the Upstox tab against the Upstox app: quantities, average prices, P&L, T1 quantity and the
    haircut;
  - one custom tab against your own FIFO arithmetic, with a buy, a part sale and a dividend;
  - an import of your own Zerodha tradebook: if its first row is not recognised, tell me the header
    row; then undo it, and import the same file again;
  - the next morning's history point for the Upstox tab;
  - the funds window: open the tab after midnight and read the sentence.
- **After the first night, check that mutual-fund prices arrived.** AMFI's file layout is read as
  documented and has not been fetched yet.

### What is refused now that used to be accepted
- Nothing existing changes. New: an import over 900 KB or 5,000 rows is refused with a sentence that
  says to split it; an entry that would sell more than is held is refused with the date it fails.

### Not in this release yet
- **The index history for the benchmark** and **fallback quotes** wait for the feed's request governor,
  which ships off. Until you turn it on, the benchmark fills day by day from the closing record and an
  unpriced holding is counted at its cost, with a note.
- **Open points from the review:**
  - the morning check of each holding's identity follows a symbol that another company reuses;
  - a candle never replaces a close already stored, and both indexes share one limit of 30 requests a
    run;
  - liabilities without a tab are not shown;
  - the PDF export, the dividend forecast and family sharing are not built.
- **The dashboard card** replaces the Holdings card one release later (your decision P5).

## v0.4.1 (4 Nov 2026)

Live exits that Upstox's order book decides, sized from today's fills; a smart order to size 0
that never opens a position; Telegram for Cancel all in Analyze mode; phone session fixes. It
includes everything in v0.4.0. **Publish it on Monday 9 Nov or later: never on Saturday 7 or
Sunday 8 Nov (Muhurat).**

### What changes for you
- **Live: one exit at a time for each position, until Upstox's order book shows it done.** After
  an exit is sent (a card, a sheet, Exit all or a TradingView exit), a second exit of the same
  position is refused while Upstox's order book shows the first one working. The message names
  that order and says to cancel or modify it in Orders. The hold ends when the book shows the
  order complete, cancelled or rejected, not after a fixed time. When the book cannot be read, it
  lasts up to 150 s and says the first exit is not confirmed.
- **Live exit sizes come from today's fills as well as the positions.** Upstox's positions can lag
  a fill by up to a minute. Every exit now reads the positions and then the order list, and
  corrects each size by the fills the positions have not shown yet. A position converted in the
  Upstox app (Intraday to Delivery, say) is exited in the product that now holds it.
- **A smart order to position size 0 never opens a position, in Live and in Analyze mode.** When
  the position is already flat, nothing is sent, the answer is "No open position found. Not
  placing exit order." and, in Live, Telegram tells you. If your own exit is still working at
  Upstox, the answer names that order instead, because it can still fill. This covers
  TradingView's own exit arriving after you exited by hand or a stop flattened the position, and
  the exit of an entry that never filled. TradingView's strategy alerts carry the size after the
  order, so their entries are never size 0. An exit sent for a product that holds nothing while
  another product does (TradingView set to Intraday, the position in Delivery) also sends nothing,
  and says where the position is.
- **A smart order that reduces or reverses a position is sized from the corrected figure**, so a
  lagging positions row can no longer make it sell more than you hold, and it waits while a market
  order on the closing side is still working, so a repeated reversal alert cannot double it. One
  that only adds is sized as before, without reading the order list.
- **A single exit waits while a market order on the closing side is working**, even one placed
  from the Upstox app or before a restart. A resting stop loss or target (SL, SL-M, LIMIT) does not
  block it. Exit all leaves such a position out and names the order.
- **Exit all** reads the positions and then the order list once, never waits, and lists every
  position it left out with the reason. A part-filled exit that was cancelled is sized from the
  order list, and the sending budget covers the wait at the 5-a-second pacer. A position traded
  seconds ago that Upstox's positions do not show yet is named as not closed, and the answer never
  says all positions were squared off while one is left.
- **Every exit message is a sentence.** Anything that may have reached Upstox reads "not
  confirmed", never a raw error, and Upstox's own refusal is shown without its error code.
- **Telegram tells you about Cancel all in Analyze mode**, like a single cancel. It used to stay
  silent (the v0.3.3 Analyze step).
- **Phone sessions:**
  - a session check asked before a logout no longer lands after it;
  - a check that finds no API key clears the saved one, so the screen says so;
  - a ready screen checks the session again when the phone wakes or the feed signs in again;
  - the broker TOTP login syncs the session before the first screen.
- **The Alerts page's disabled New button** reads in sunlight.
- **The risk guard, still Analyze mode only:** with Upstox's order book unreadable, the kill switch
  cancels without it and sends no market exit; a second exit waits while the first market exit is
  working; an exit nobody judged is judged by the last positions read; its history file upgrades
  cleanly from an older one.
- **A release build tries GitHub three times before it gives up.** v0.4.0's first build passed
  every test, but one GitHub error at the last step left it unmarked as the latest release, so
  the server did not install it until the build was run again.

### What you must do
- **Publish it** on Monday 9 Nov or later (the link is in your task list). The server installs it
  outside 08:30-16:00 by itself. If v0.4.0 is not installed yet, its steps (the backup check,
  sessions S1 and S2) apply as well.
- **When an exit says Upstox did not send your orders in time, close that position from the Upstox
  app** or try again in a minute. SUDARSHAN no longer guesses a size.
- **If any alert, script or Flow of yours sends position size 0 to open a position, change it to
  send the size after the order** (65 for a long, -65 for a short). TradingView strategy alerts
  made on the TradingView page already do. Flow's Smart Order node used to say "0=use quantity";
  it now says that 0 closes the position. A size-0 order is now only ever an exit.

### What is refused now that used to be accepted
- **Live, every exit SUDARSHAN sizes** (cards, sheets, Exit all, and TradingView smart orders that
  reduce or reverse a position):
  - when Upstox's order list does not come within 4 s (5 s for Exit all), nothing is sent, and
    Exit all sends nothing at all;
  - when the positions and the order list do not add up, nothing is sent for that position. Just
    after a conversion, with a fill the positions do not show yet, this lasts until they do;
  - a second exit of a position while the first is working at Upstox;
  - a single exit while a market order on the closing side is working.
- **Live and Analyze mode, smart orders to position size 0:**
  - from flat, whatever their side or quantity: nothing is sent. It used to be placed as a new
    order;
  - while an exit of that position is being sent or held: refused with the reason.
- **Live, a smart order that reduces or reverses** while a market order on the closing side is
  still working: refused with the reason.
- Smart orders that only add, and every order with a size other than 0 that finds nothing working,
  go as before.

### Not in this release yet
- **The guard still checks Analyze mode only.** Live waits for sessions S1 and S2 and four kill
  switch fixes found in this release's review.
- **Plain TradingView order alerts** (an ordinary order, not a smart order) are not judged as
  exits: a plain SELL after you exited by hand still opens a short. Keep the caution in your task
  list for those.
- **The scalping terminal's closes and the strategy module's exits** are not covered by the
  one-at-a-time rule.
- **Not measured yet, on the first Live trading day:** how long Upstox's order list takes to
  answer; how Upstox shows a market exit resting at its protected price (the market-order wait
  depends on it reading MARKET); the rows Upstox shows after a conversion; MCX quantities.
- **A late TradingView exit that sent nothing is logged as a failed order** in OpenAlgo's API log,
  as an exit with nothing open always was; nothing was sent.
- **Exit all does not close a position Upstox's positions do not show yet**; it names it, and you
  close it from the Upstox app or tap Exit all again a minute later.
- **Two identical reversal alerts in the same second can still both go.** The wait starts once
  Upstox's order list shows the first one working.
- **An offsite copy of the backups**, and the feed's REST governor, stay as in v0.4.0.

## v0.4.0 (4 Nov 2026)

The risk guard, tried in the sandbox first; market alerts, built and switched off; nightly
backups, server notices and a safer install. It includes everything in v0.3.4. **Publish it by
Friday 6 Nov or from Monday 9 Nov: never on Saturday 7 or Sunday 8 Nov (Muhurat).**

### What changes for you
- **Live orders: Upstox order calls are paced at 5 a second (OpenAlgo's own figure was 8).**
  Upstox allows 10, and 5 leaves room for a burst that arrives unevenly. An Exit all of 10
  positions takes about 2 s, of 20 about 4 s. Nothing else about Live orders changes in this
  release.
- **The risk guard, Settings > Risk, for Analyze mode only.** It brings:
  - the kill switch, with Exit all;
  - a daily loss limit (delivery is not counted);
  - a price band, a size limit and a burst brake;
  - a history of everything it refused.
  This release checks sandbox orders only: Live orders are not checked, and in this stage the
  switch leaves the agent and remote MCP access alone. While the switch is on, a
  chip shows in the app bar and a line on the order ticket. Telegram `/killswitch on`, `exit` or
  `off`, with your phrase, works in your own chat only. Saving a daily limit at or below today's
  loss asks for a second tap.
- **Telegram tells you about refused orders that came from outside the app** (TradingView,
  scripts, Flow, the strategy module), merged per symbol and reason per minute.
- **Market alerts are in this release, switched off.** Once turned on, they alert you on
  Telegram and in the app on a price, a % move, the day's high or low, VWAP, bid or ask, or a
  candle close. You set them from the new Alerts page (profile menu), the Watchlist or the phone
  chart. Until then nothing of them runs. Turning them on is a server step:
  `SUDARSHAN_MARKET_ALERTS=on` in `/etc/sudarshan/alerts.env`, then restart `sudarshan-alerts`.
- **A phone you have logged out stops getting your alerts.** Logging out, changing or resetting
  the password, and the 03:00 expiry now cut off every phone still connected to them; it gets
  them again only after a new login.
- **Nightly backups on the server**, at 16:30 and 22:30 IST, never in market hours. They cover
  OpenAlgo's, SUDARSHAN's and the ring's databases, the sealed vault, `/etc/sudarshan` and the
  `.env`. Each archive is read back before it counts, and 30 daily and 12 monthly are kept within
  10 GB. They stay on the server for now.
- **Server notices on Telegram:** a release installed, rolled back or waiting for its window, and
  a nightly backup that failed, was partial or is overdue.
- **A safer install.** v0.3.3 and v0.3.4 let root write, during an install or a rollback, through
  a link that a program running as the app's own user could have planted. That needed such a
  program on the server first. The install and the rollback now never write by path in a folder
  that user can change, and a rollback restores the code, every database, the `.env` and the
  ring's databases.
- **The feed** shows the closing-auction phase and Upstox's one-minute candle, ready for the
  alerts and the screener. Its health answer names the installed release, and tick recordings
  keep 7 days at up to 1,024 MB a day. Its REST governor is built and switched off.
- **Auto-login on a special trading day** follows that day's own hours. On Muhurat, Sunday
  8 Nov, 14:05-15:40, Test now works in the morning, and the scheduled run counts only the
  session as market time.
- **The Alerts page** says which of the four states it is in, like the Watchlist: checking, Upstox
  not logged in today, no API key, or ready.

### What you must do
- **Publish it** (the link is in your task list). The server installs it outside 08:30-16:00 by
  itself.
- **Once, before the first backup night:** on the server, from the app folder, run
  `sudo -u sudarshan .venv/bin/python -m sudarshan.ops.backup --check`. It should print no
  `cannot be read:` and no `not taken:` line; if it does, send the lines.
- **On a trading day, try the guard in Analyze mode.** Run session S1 (the kill switch) and
  session S2 (the size limit, the band, the daily limit and a basket). The steps are in your task
  list. The guard checks Live orders only after both sessions pass and two fixes found in this
  release's review are in (v0.4.1).

### What is refused now that used to be accepted
- **In Analyze mode only:**
  - new orders while the kill switch is on, or after the day's loss limit is reached;
  - orders over the size limit, priced far from the market, or past the burst brake;
  - a basket, multi-leg or split order that is not allowed whole (it goes whole or not at all);
  - the part of a reversal beyond its exit (only the exit is sent);
  - with the switch on or the day locked and the positions unreadable, an order that cannot be
    told from an exit (the answer says to use the Upstox app).
  TradingView, scripts and Flow get a refusal that gives the reason.
- **Live:** nothing is refused. Orders wait their turn at 5 a second.
- **In a market alert's level:** `1e3`, `1_000`, `+5`, and digits typed in Devanagari or Gujarati.

### Not in this release yet
- **The guard does not check Live orders yet.** That needs sessions S1 and S2, and two fixes
  found in this release's review:
  - a second exit sent while the first market exit is still working;
  - Exit all sized from an old positions book after a part-filled exit was cancelled.
- **What the guard does not see:**
  - GTTs that trigger at Upstox, and orders already resting at the exchange, are not checked when
    they fill.
  - The daily figure is gross, before charges, and up to 5 s old. Upstox's positions book itself
    can lag about a minute.
  - Upstox's own apps bypass the guard.
- **Exits the one-at-a-time rule does not cover yet:** the scalping terminal's closes and the
  strategy module's exits.
- **An offsite copy of the backups.** It needs your keys; the proposal is OCI Object Storage with
  rclone crypt.
- **The feed's REST governor** stays off until its live check.

## v0.3.4 (4 Nov 2026)

Prices straight after a login inside the app, and every price screen says why it has none. It
includes everything in v0.3.3. **Publish nothing on Saturday 7 or Sunday 8 Nov.**

### What changes for you
- **After a login inside the app, prices come at once.** A phone that was logged in before 03:00 is
  logged out on its first visit of the day (OpenAlgo's daily rule; the Upstox login that auto-login
  made stays). Logging in again inside the app used to leave the Watchlist, the phone chart, the
  Dashboard and the cards without the API key until the page was reloaded, and the Watchlist said
  "Prices and search need an API key". Now the login loads the API key, the Upstox state and the
  broker's features at once, for the password and the TOTP login alike, and so does Test now on the
  Auto login page.
- **Every price screen says why it has no prices.** The Watchlist, the phone chart, the Dashboard
  and the Holdings, Orders, Positions and Trades cards show one of these:
  - nothing alarming while the login is still being checked;
  - "Upstox is not logged in today, so there are no prices. Log in again with Test now on the Auto
    login page, or Reconnect on the Dashboard.", with both links, when today's Upstox login is
    missing;
  - "Prices and search need an API key." with its link, only when there really is no API key.
- **The phone chart says "The chart could not start." with Try again** when its stream could not be
  set up. It used to blame the API key.

### What you must do
- **Publish it** (the link is in your task list). The server installs it outside 08:30-16:00 by
  itself.
- **The next morning,** open the app on the phone, log in if it asks, and check that the Watchlist
  shows prices without a reload. Nothing else to check.

### What is refused now that used to be accepted
- Nothing.

### Not in this release yet
- A phone logged in before 03:00 is still logged out on its first visit of the day; that is
  OpenAlgo's daily rule, and Upstox stays logged in.
- The risk guards, market alerts and the ops work come in v0.4.0.

## v0.3.3 (28 Oct 2026)

An Exit all that never closes a position twice, and the phone and Telegram fixes from the
Analyze-mode check on 27 Oct. It includes everything in v0.3.2. **Publish it by Friday 6 Nov, and
publish nothing on Saturday 7 or Sunday 8 Nov.**

### What changes for you
- **Exit all closes what it can at once and says what it left.** It reads Upstox's positions and
  orders once, then sends every exit together, except for a position that is busy:
  - an exit for it is being placed, or was sent (or may have been) in the last 15 seconds, from any
    screen, a TradingView alert, a script, Flow or an earlier Exit all; or
  - an order on its closing side is still working at Upstox, such as a stop-loss or a target.
    Exit all leaves that position and names the order, for example "NIFTY 25900 CE has a SELL 65
    order (order ending 4821, placed 10:42:20) working to close it, so no exit was sent for it.
    Cancel it in Orders, then exit." An order that covers part of the position holds back the
    whole exit, and the sentence says so.
  - Each position left out gets its own sentence, on the phone and on Telegram (Telegram names at
    most 10, then a count). If Upstox's order book cannot be read, or does not answer in time
    (about 5 seconds), Exit all goes ahead and says it could not check for working orders.
  - Exit all no longer waits for another exit to finish.
- **On the phone, each position settles by its own outcome.** A position whose exit was sent stays
  held until Positions shows it closed, or until 15 seconds after its own order has ended, when
  Exit is offered again with what is known; one that was left out lets go at once and shows why
  for a minute.
- **One position's exit is refused while that position is busy,** with the same kind of sentence:
  the card's Exit, the wide table's Close, and an exit sent as a smart order to position size 0
  (TradingView, scripts). An order that opens or adds to a position is never refused.
- **Flow's "Close Positions" with a symbol closes only that position.** It closed every open
  position in live.
- **Telegram says what was sent.**
  - An exit reads "Exit sent" over "RELIANCE (NSE, CNC), sell 1 to close" and its order id. It used
    to say "Action: BUY, Quantity: 0".
  - "Exit not sent" or "Exit not confirmed" comes with the reason, and "No exit sent" when nothing
    was open.
  - A smart order from TradingView or a script that the exit protection refused now gets a "Smart
    order not sent" alert with the reason. It used to be silent.
  - A Cancel all that could not read the orders says why.
- **Nothing held, nothing waiting.** With no open position, the screens no longer show "Waiting
  for prices".
- **Exit all and Cancel all look unavailable when there is nothing to do,** and say why when
  tapped: "Nothing is open to exit.", "Nothing is open to cancel.", "Reading the order book." or
  "The order book could not be read just now."
- **Analyze mode's own errors read as the app's sentences,** for example when the sandbox's
  database is busy: "not confirmed" when the order may have been saved, a refusal when nothing was
  sent.

### What you must do
- **Publish by Friday 6 Nov** (the link is in your task list). The server installs it outside
  08:30-16:00 by itself.
- **After it installs, one Analyze-mode session on the phone** (about 10 minutes, during market
  hours). It also finishes v0.3.1's checks:
  1. Take two positions and Exit one from its card: the card says "Exit sent", and Exit all is
     unavailable (it says why when tapped) until Positions shows that one closed. Then Exit all
     closes the other. Analyze mode fills at once and keeps no notes, so the "already on its way"
     protection shows only in Live; it is proven on a real server worker in the tests.
  2. Add 1 to a position: the ticket opens with the position's own product.
  3. Place a LIMIT buy far below the price, change its price with Modify on the Orders card, then
     Cancel it. Place another far LIMIT and use Cancel all.
  4. On Telegram, the exit reads "sell ... to close".
  5. Buy more on a holding. In Analyze mode a holding appears the day after a CNC buy, so buy one
     share on the day before.

### What is refused now
- An exit for one position while that position is busy: the card's Exit, the table's Close, and a
  smart order to position size 0 from TradingView or a script. It answers 409 with the sentence
  and sends nothing.
- Exit all no longer exits a busy position or one with a working order on its closing side; it
  reports it instead.
- **What API callers get:**
  - Live `closeposition` answers carry a new `positions` list. Each position is either sent (with
    its order ids), not confirmed, or not sent (with the reason). Analyze-mode answers have none.
  - A refused smart order to position size 0 answers 409 with the sentence.

### Not in this release yet
- **A scale-out is not checked as an exit.** A smart order to a smaller non-zero size, for
  example from TradingView, is treated as an entry. It is neither checked nor noted as an exit,
  as in v0.3.2.
- **A single exit does not read Upstox's order book.** After a part-filled exit, a second phone
  or a TradingView alert more than 15 seconds later can send an exit for the rest while the first
  is still working.
- **A single exit leaves your own stop-loss or target working**, as Upstox's own exit does.
  Cancel that order in Orders after you exit.
- **A short entry sent right after an Exit all** can be sized from Upstox's lagging book
  (upstream behaviour).
- **Not covered by this protection:** the scalping terminal's close buttons and the strategy
  module's exits.
- **A GTT stop is not seen by Exit all.** Upstox keeps GTT orders out of its order book until they
  trigger, so Exit all neither sees nor skips them, and a GTT stop can later fill against a closed
  position. Cancel GTTs (Orders, GTT tab) before or after Exit all.
- **A slow Upstox or a full order limiter** (500 orders in a minute or 2,000 in 30 minutes) can
  make an Exit all outlast the phone's hold. The server still refuses an overlapping exit.
- **While Exit all reads the order book**, another read from Upstox at that moment (a quote, a
  screen's re-sync, a smart order's positions read) can fail and is refused safely; orders go
  through a separate connection and are not affected.
- **A smart order whose answer never came back** (a TradingView or script exit that may have gone
  through) is still not told on Telegram; check Orders.
- **"Already on its way (sent ...)"** can name an exit that, a moment later, found nothing to close;
  the sentence's "exit it again only if it is still open" is the cue.
- **Telegram lists at most 10 positions** an Exit all left out; when more were left out, open
  Positions and Orders to see which ones need a working order cancelled.

## v0.3.2 (27 Oct 2026)

Muhurat trading on Sunday 8 Nov, and SUDARSHAN's own times moved to the F&O close at 15:40. It
includes everything in v0.3.1. **Publish it by Friday 6 Nov, and publish nothing on Saturday 7
or Sunday 8 Nov.**

### What changes for you
- **Muhurat, Sunday 8 Nov 2026.** SUDARSHAN treats that afternoon as a trading session, as the
  exchanges announced it: pre-open 14:05, trading 14:20 to 15:30 for shares, to 15:40 for F&O
  (NSE circulars 149/2026 and 142/2026), MCX 14:20 to 15:30.
  - The server learns the date by itself. This release carries the line, and the first run after
    the install adds it to the server's calendar. Nothing to type on the server.
  - That day: auto-login logs in at 08:35 as on any trading day, the price feed connects at 14:03
    and stays until 15:50, order alerts on Telegram run from 13:50 to 16:00, and the screens show
    the market open (not "Market closed") during the session.
  - No release installs on that Sunday at any hour.
- **F&O closes at 15:40 every day (NSE, since 3 Aug 2026).** SUDARSHAN's own times follow it:
  - The price feed stays until 15:50 (it closed at 15:40), and reconnects by itself if prices
    stop between 09:15 and 15:40.
  - Test now on the Auto login page is refused until 15:40, so it never replaces your login while
    F&O trades. A scheduled auto-login never replaces a working login before 15:40 either.
- **Releases install outside 08:30-16:00 on trading days** (it was 09:00-15:45). A release you
  publish during the day installs after 16:00; one published before 08:30 installs before the
  morning's logins and alerts start.
- **Calmer order-alert notices.** "Order alerts paused ..." no longer comes before the market
  opens (the one on 27 Oct at 08:45 came from v0.3.1's install). A pause during the session is
  still told; when the order book cannot be read, SUDARSHAN keeps trying for about 3 minutes and
  then tells you to open Orders in the app. The day's last pause is caught up after 16:00 too.
- **A mistyped time window in a server setting** now costs a warning in the log and the usual
  hours, never a service that does not start.

### What you must do
- **Publish by Friday 6 Nov** (the link is in your task list). The server installs it outside
  trading hours by itself.
- **After it installs**, paste the v0.3.2 check from your task list into the "SUDARSHAN server"
  session. It changes nothing; it confirms the Muhurat line reached the server's calendar and
  that the services run.

### What is refused now
- An install between 08:30 and 09:00 or between 15:45 and 16:00 on a trading day, and all day on
  8 Nov.
- Test now on the Auto login page between 15:30 and 15:40.

### Not in this release yet
- **The Exit all and phone-screen fixes found on 27 Oct** move to the next release, v0.3.3: an
  Exit all that never closes a position twice when it follows another exit within seconds, the
  Exit message on Telegram ("Action: BUY, Quantity: 0" for a sell), "Waiting for prices" with
  nothing open, and Exit all and Cancel all that look tappable with nothing to exit or cancel.
  Until then, after an exit, wait until Positions shows it closed before you tap Exit all.
- **A message when a release installs.** For now the v0.3.2 check in the server session confirms
  it.
- **An evening special session** (none is planned) would still allow Test now during it:
  auto-login's guard reads the clock, not that day's own hours.
- **MCX's Muhurat hours** come from a published summary of MCX's circular; MCX's own page could
  not be read.
- **Holidays changed on OpenAlgo's admin Holidays page** go back to the built-in list at the next
  install, as they always have.
- **The feed may reconnect once at 09:15** if Upstox sends nothing in the minutes before the
  open. It did not happen on 27 Oct (no reconnects all day).

## v0.3.1 (21 Oct 2026)

Phone cards for the books, and exits and cancels that cannot go twice. It includes everything in
v0.3.0, so it can be installed straight over v0.2.x.

### What changes for you
- **Phone cards for Positions, Orders, Holdings and Trades.** On a phone each row is a card, with
  the price and P&L always in view and no sideways scrolling. A wider screen keeps the table.
  - Positions: total P&L at the top, with booked and open when Upstox's figures add up (a
    position carried from an earlier day shows its total only), and Exit all. Tap a position for
    Exit, Add (with the position's own product), Chart and today's details. Closed positions sit
    below with what they booked.
  - Orders: filter by Open, Executed, Rejected or Cancelled. A fill or rejection that Upstox
    pushes shows on its card at once, with the filled quantity, the average price and Upstox's
    reason. Modify and Cancel from the order, and Cancel all. Cancelling a part-filled order
    names what is left.
  - Holdings: current value, invested, overall P&L and today's change. Buy more starts at one
    share and Sell at the whole holding, both as Delivery (CNC). Turning the phone keeps the
    ticket and what you typed.
  - Trades: each fill as a card; tap it for the chart.
  - The phone's Back button closes the open question or sheet first. Reopening the app never
    brings back a question you did not just ask for.
- **An exit or a cancel cannot go twice.**
  - Exit, Exit all, Cancel and Cancel all ask first, and send once however they are tapped.
  - After you confirm, the card says "Exit sent" and Exit waits until Upstox's book shows the
    position closed. A part close keeps it waiting and says what is left ("Exit sent · 65 of 130
    left"). While its own exit order is open, the card says "Exit order open · check Orders".
  - If no answer comes back, the card says "No answer yet: it may still be going through" and
    Exit waits up to 2½ minutes, or until the book shows what happened. If Upstox answered but
    the app could not confirm the order, it says "Not confirmed: check Orders before sending
    again" and waits 15 seconds.
  - When Exit is offered again after a wait, the question says what is known about the first
    exit: when it was sent, how much filled, or that it was rejected or cancelled.
  - The server also refuses a second exit for a position, from any screen or phone, while the
    first is still being placed.
  - Every Exit all takes its turn, whether it comes from the phone, TradingView, Telegram's
    /closeall, a script or a Flow: while one is being placed, another is refused with "Exit
    all is still being placed. Wait for it, then check Orders." and Telegram tells you. A
    single exit from the phone waits the same way while an Exit all runs.
  - The wide Positions table's Close and Close all wait the same way.
- **Exit all and Cancel all say what really happened.** "All Open Positions Squared Off" appears
  only when every position got an exit order. Otherwise you see how many were sent, refused
  (with the first reason) or not confirmed, in red or amber, and the cards stay held. If
  Upstox's positions or orders could not be read, it says nothing was sent.
- **Taps on something that just opened are ignored.** A sheet, a question or an order ticket
  ignores taps for half a second after it opens, and its buttons look dimmed meanwhile, so a
  double tap never presses a button that appeared under your finger. Escape still closes.
- **Upstox's own rejection reason** shows in the order book, on the cards, on the trading screen
  and in order alerts found after a pause. A rejection Upstox gives no reason for says so,
  instead of "rejected".
- **No raw errors for orders.** An order, exit or cancel that may have reached Upstox is never
  shown as failed or as error text: it says it is not confirmed and to check Orders.
- **Telegram says what really happened.** A failed or partial Exit all arrives as "Exit all did
  not close every position" with the reason, a Cancel all with nothing open as "No open orders
  to cancel", and a partial one as "Cancel all did not cancel every order". "Position Closed"
  and "All Orders Cancelled" now mean exactly that. /closeall replies show the app's sentence
  instead of "HTTP 424: ...".

### What you must do
- **Analyze-mode check of the new buttons.** With Analyze mode on, on the phone:
  - place one order each from a position's Add and a holding's Buy more, then cancel them from
    the Orders cards;
  - exit one sandbox position from its card, and use Exit all with two sandbox positions.

  If v0.3.0's checks (watchlist sheet and phone chart orders) were not done yet, do them in the
  same session.

### What is refused now
- A second Exit for a position while the first is being placed or has not shown in the book:
  up to 2½ minutes with no answer, 15 seconds after an unconfirmed answer, and while its own
  exit order is open. A second Cancel of one order, the same way.
- A tap in the first half second after a sheet, a question or an order ticket opens.
- A second Exit all, from any surface, while one is being placed. While any Exit all runs (a
  few seconds, or minutes when Upstox is slow) no other exit from the app, TradingView,
  Telegram or a script goes through; the Upstox app still works.
- **What API callers (TradingView, scripts, Flow) now get:**
  - `closeposition`: a failed positions read answers 424 "Nothing was sent" (it said 200 "No
    Open Positions Found"); a partial result answers 400, 429 or 502 with the counts (it said
    200 "squared off"); an Exit all while another exit is being placed answers 409 with the
    sentence. Success is unchanged.
  - `cancelallorder`: an unreadable order book answers 424; failures answer 400 or 502 with the
    counts.
  - `cancelorder`: a timeout or an Upstox server error answers 502 "not confirmed" (it was 400
    with the error text).

### Not in this release yet
- **Filled quantity after a reload.** Upstox's order book, as OpenAlgo reads it, does not carry
  the filled quantity or the average price yet; adding them first needs the strategy module's
  order status to keep a part fill's price. Until then a part fill shows from Upstox's live
  update, and after a reload a working order shows its quantity alone. A stop order shows
  TRIGGER PENDING once Upstox's live update has said so, and OPEN after a reload until the next
  update.
- **An Exit all that nobody is watching can be refused.** An Exit all from a TradingView alert,
  a script or a Flow that arrives in the second the phone is placing a single exit gets 409,
  and nothing sends it again: the other positions stay open. Telegram tells you ("Exit all did
  not close every position"). The next release makes it wait for that exit instead.
- **Telegram's alert for a Cancel all that could not read the order book** does not yet say
  why.
- **Other exits not yet held against an Exit all:** single-position orders from TradingView or
  scripts, the strategy module's own exits, the scalping terminal's close buttons, and Flow's
  order nodes.
- **The trading screen's own Close** and the wide order table's Cancel do not show the held state
  yet (the server still refuses an overlapping exit). Modify after a timeout still reads as
  refused.
- **Holds belong to one browser tab.** Another tab or phone is stopped only by the server, and
  only while the first exit is still being placed.
- **Not yet seen on the live Upstox account:** Upstox's rejection reasons and position details
  (booked, open, today's buys and sells, carried quantity) in its books.

## v0.3.0 (21 Oct 2026)

Everything moves with the live feed, the way Kite, Dhan, Upstox and Fyers do. This release
includes everything in v0.2.1, so you can skip v0.2.1.

### What changes for you
- **Watchlist, first on the phone.**
  - The bottom bar is now Watchlist, Dashboard, Orders, Positions. Tradebook is in the menu.
  - Your watchlists from the trading screen show as tabs.
  - Prices move with every tick. The last move shows as a green up or red down arrow, and the
    day's change is shown in rupees and percent.
  - You can make, rename and delete lists, add symbols by search, and move or remove them.
  - Tap a symbol to buy or sell it, open its chart or option chain, or watch live market depth.
    The phone's Back button closes what is open before it leaves the page.
- **Order ticket product.** Every order ticket (watchlist and chart) opens with the product you
  last picked for that segment on this phone. Until you pick one it opens with Intraday (MIS) for
  F&O, commodity and currency, and Delivery (CNC) for shares. You can still change it in the
  ticket for one order.
- **Live charts.** On the trading screen and on the new phone chart:
  - The candle moves with every tick, and a new candle opens on time by the exchange's clock,
    even if your phone's clock is wrong.
  - Day, week and month candles are live. Volume comes from the day's total.
  - A quiet market shows one flat candle at the end.
  - On an hourly chart the last candle says "Closes 15:30".
  - The phone chart opens from the menu (Chart), or by tapping a symbol in Watchlist,
    Positions, Orders, Holdings or Trades, or an index tile on the dashboard.
  - Hold a finger on a candle to read it. Buy and Sell are on the same screen. "Keep screen on"
    stops the phone sleeping while you watch.
- **Positions, Holdings, Orders, Trades, Scalping and PnL Tracker are live.**
  - They change the moment Upstox reports a fill, part fill, rejection or cancel, with a short
    message and a soft sound. You can mute the sound under Profile > Display.
  - Prices and P&L move with every tick. P&L starts from Upstox's own figure, so profit you
    have already booked stays in it.
  - A page you are not looking at asks Upstox nothing until you come back.
- **Order alerts on Telegram.**
  - You get a message for a fill, a part fill (how many of how many), a rejection with the
    broker's words, a cancellation and a stop order's trigger, once each.
  - After any pause (a restart or an update) the order book is checked again. Anything missed is
    sent, marked "(found after a pause in order alerts)".
  - They run on trading days from 08:45 to 16:00, and are on by default.
- **Status words on every live screen:**
  - "Real-time" while prices arrive.
  - "Stale · updated Ns ago" when they stop during market hours.
  - "Reconnecting" while the connection is down.
  - "Delayed" while prices are fetched without the live connection.
  - "Market closed" after the close.

  Old figures are greyed and never shown as current. The green LIVE chip at the top still
  means your orders go to Upstox, not the sandbox.
- **Complete live data from Upstox.** Volume, previous close, open interest, IV and greeks now
  arrive with each tick, so change and % change use the previous close. On Upstox they read
  about 0% before. Option chain OI and volume no longer wait 30 seconds.
- **Phone wake and weak networks.**
  - The Upstox price connection is kept for 5 minutes after your last screen closes, so prices
    come back at once when the phone wakes.
  - A slow phone gets the newest prices instead of a backlog, and never delays your other
    screens.
- **Fewer Upstox calls.** A burst of 20 fills costs about 72 calls instead of about 149.

### What you must do
- **Server settings: nothing by hand.** The update sets the 5-minute connection hold and
  limits live prices to one Upstox connection. It does not overwrite a value you set yourself.
  - If v0.2.1 was skipped, these two settings take effect from the update after this one.
  - Until then the connection still stays open during market hours, because Telegram alerts
    keep it in use.
- **Sound.** Tap the screen once after opening the app, so the order sound can play.
- **Analyze-mode check.** Place one order from the watchlist sheet and one from the phone chart,
  then cancel them, to check the two new ways into the order ticket.

### What is refused now
- A screen that has taken nothing for 10 seconds while the server was free is disconnected. It
  reconnects by itself with fresh prices.
- Prices are no longer re-read on a timer while the live feed works.

### Not in this release yet
- **Phone cards.** Positions, Orders, Holdings and Trades still use the wide table on a phone.
  Cards like the broker apps come next.
- **Live tools.** The option tools (OI tracker, GEX, IV smile, straddle) are not live yet.
- **Watchlist extras.** Built-in preset lists (NIFTY 50 and others), drag to reorder, and groups.
- **Product in the ticket.** A product changed inside the order ticket is not remembered; only
  the watchlist sheet's choice is.
- **Not yet seen on the live Upstox feed.** The first trading session after this update is the
  live check for:
  - the new tick fields;
  - the price-only switch when depth closes;
  - the 09:15 candle;
  - part fills on Telegram;
  - how far Upstox's order book lags its push.

## v0.2.1 (20 Oct 2026)

### What changes for you
- **Auto login takes the Upstox QR code.** Upstox shows TOTP setup only as a QR code. On the Auto
  login page you can now paste the whole text your phone camera copies from that QR code (it
  starts with otpauth://), or the key if Upstox shows one. Only the key inside is saved.
- **Upstox's own steps.** The help card on that page gives the steps from Upstox's help pages,
  in English and Gujarati.
- **Settings arrive with an update.** When a later update needs one of OpenAlgo's settings
  changed, the update makes the change itself, so you never edit the server's settings file. A
  value you chose yourself is never overwritten. The old file is kept with that update's backup
  and put back if the update rolls back. This takes effect from the update after this one; the
  next one (v0.3.0) uses it to keep the Upstox price connection through a phone screen-off.

### What is refused now
- QR code text for a non-standard code (not 6 digits every 30 seconds) is refused, because the
  server could not produce the right codes from it.

## v0.2.0 (20 Oct 2026)

### What changes for you
- **New look (design "D"), light theme only.**
  - Colours: peacock blue (#0E5A73) and gold (#E3A21A).
  - App icon: still the "सु" letter, now on peacock with a gold ring.
  - Name: सुदर्शन is drawn with the same letters as the icon.
  - Fonts: Barlow for text, Khand for headings and large figures.
  - Gains are green with an up arrow and a plus sign. Losses are red with a down arrow and a minus sign.
- **Dashboard, live.** It shows:
  - today's P&L (realised plus unrealised). The unrealised part moves with every price tick of
    your open positions. It is checked against Upstox's own figures whenever an order is placed,
    fills or is rejected, and every 45 seconds while the market is open;
  - funds available, and how much margin is in use, updated with those checks;
  - NIFTY 50, NIFTY BANK and INDIA VIX, moving tick by tick;
  - a holdings summary.

  "Real-time" beside the figures means prices are arriving. (The green LIVE chip at the top is
  different: it means orders go to Upstox, not to the sandbox.) If prices stop for 10 seconds
  while the market is open, it says "Stale" and how long ago the last update came, and the
  figures that should be moving turn grey (an index also gets a clock mark). After the close it
  says "Market closed". When the phone wakes up, or the price feed drops, the app reconnects by
  itself and says "Reconnecting" with the age of the figures until prices arrive again; it never
  says "Real-time" in that time. If reconnecting takes a while, prices are fetched every few
  seconds until the feed is back. All figures come from your account; nothing is sample data.
- **Login page.** New layout. If Chrome has saved your password, it can fill it in after your
  fingerprint: Chrome, then Settings, then Google Password Manager, then "Verify it's you to
  autofill passwords".
- **Auto login (optional, off until you switch it on).** Find it in the profile menu under Auto login.
  - Save your Upstox TOTP key and PIN once. They are stored encrypted on the server and never shown again.
  - On trading days the server then gets the Upstox token for you at about 08:35, and Telegram
    tells you whether it worked.
  - **Test now** shows the result immediately. It is refused from 09:00 to 15:30 while you are
    already connected, because it replaces the day's login.
- **Home-screen icon.** Your existing shortcut keeps its old icon. For the new one, remove the
  shortcut and add it again from Chrome (menu, then Add to Home screen). It still opens in Chrome.

### What is refused now
- After any rejected sign-in (wrong PIN or TOTP key), auto login pauses until you save the key or
  PIN again, so a wrong PIN is never retried by itself. Test now is refused while it is paused.
- Between 09:15 and 15:30, auto login signs in only when there is no working login (the stored
  one has expired, or you logged out). It never replaces a working session. When Upstox cannot
  confirm either way, it does not sign in and tells you.
- Updates are not installed at any time on a special trading day (a weekend or holiday session
  such as Muhurat trading) once that date is in the server's extra trading days list.

### Not in this release yet
- Watchlists, the screener and alerts. Their screens are designed and come next.
- The holdings summary on the dashboard is read when the page opens, not tick by tick yet.
- Positions, Tradebook and the other inner pages still use the older green and red shades.
- The login page does not show whether NSE is open, because that needs data that only exists
  after login.
- Passkey fingerprint login needs a domain name. On the IP address, Chrome's password manager
  with fingerprint is used instead.
- The auto-login TOTP endpoint and its error codes have not yet been seen live. The first
  **Test now** is the live check.

## v0.1.0 (20 Oct 2026)
- `sudarshan-feed`: one Upstox market-data connection (Analytics Token) that all SUDARSHAN
  services share. It opens at 08:58 and closes at 15:40 IST on trading days. There is no visible
  change in the app yet.

## v0.0.1 (20 Oct 2026)
- First release through the new pipeline. GitHub builds the app; the server installs it outside
  market hours with database backups and an automatic rollback.

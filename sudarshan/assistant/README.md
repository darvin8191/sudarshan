# The assistant: asking Claude about SUDARSHAN (M17)

You can connect SUDARSHAN to the Claude app on your phone and ask it about your own trading in
your own words, in Gujarati, Hindi or English: "How did my week go?", "Why did this alert come?",
"Which of my shares pulled the portfolio down today?" Claude asks SUDARSHAN, SUDARSHAN answers
with figures, and Claude tells you.

It **only reads**. It is **switched off** until you turn it on, and it is for you alone.

## What it can see

| ask about | it reads | try |
|---|---|---|
| Prices | quotes, depth, candles, option chains, indicators | "Where is NIFTY against its 50-day average?" |
| Today's books | orders, trades, positions, holdings, funds | "What is open now, and what is it making?" |
| The journal | trades, one trade in full with your note, a day, the statistics, the reports | "Review my trades of last week. What did I repeat?" |
| The portfolio | each tab's holdings, value, gain, returns and risk | "Is any one share too large in my Long term tab?" |
| The risk layer | the kill switch, today's lock, your limits, what it did | "Was any order stopped today, and why?" |
| Alerts | what is set, what fired, one alert in full | "Explain #482" |
| The screener | your screens, their conditions, what matches; it can also draft a new one | "What came into Breakouts today?" |
| TRINETRA | its published readings and what changed | "What does TRINETRA say of BANKNIFTY?" |
| The server | which checks are fine and which need you, and the day your Upstox read-only token is valid until | "Is everything running?" |

Every answer says when its figures were read. A figure that is not known is left out, never shown
as 0. Long lists stop at 25 lines and say how many more there are. When a service is switched off,
the answer says so in one sentence.

**Two useful ones.** "Read me this morning's brief in Gujarati" retells the morning brief in the
language you ask for. And while the assistant is on, every market alert on Telegram ends with a
short number, such as `#482`: send that number, or the whole line, and ask why it came.

**A screen from a sentence.** "Draft a screen: F&O stocks above VWAP with twice their usual volume"
gives you the screen in words, checked by the screener itself, and a link. Tap the link: the
Screener page opens with the draft filled in, condition by condition. Read it through, change what
you like, and press Save if you want it; until then nothing is saved and nothing runs. If Claude
gives no link (SUDARSHAN has no address a phone can open), or the link was copied badly, copy the
draft itself, open Screener, New, Paste a draft.

## What it can never do

- Place, change or cancel an order, close a position or switch between Live and Analyze.
- Change a setting, an alert, a screen, a watchlist or a journal note.
- Send a message, on Telegram or anywhere.

This does not rest on Claude behaving well. The tools for these things are not there: OpenAlgo's
order tools are not started, the right to trade is never offered, and SUDARSHAN keeps its own list
of the tools that may run and refuses every other. Each of the three holds if the other two fail,
and no setting opens any of them.

## What is never in an answer

Keys, tokens, passwords, account numbers, and the names of your family
members (a tab called "Gold for ..." is read out as "Gold for a family member"). If you write a
name in a trade's note that SUDARSHAN does not know as a member's, it cannot tell it from any
other word: leave such names out of your notes. SUDARSHAN knows the names you entered in the
portfolio and in the family view. While one of these is on but not answering, your notes are left
out of the answers and a portfolio tab you named yourself is read out only as "a portfolio tab"
(its figures are still given), and the answer says so.

The server's address is in no answer either, but for one: the link that opens a draft on your own
Screener page. Claude has that address already, from when you connected it. The draft stands at the
end of the link, after a `#`, which your browser never sends to anyone, the server included.

**What you should know first.** What Claude reads becomes part of that chat in your Claude
account, like anything you type there. If you would rather keep some of it to yourself, see "Let
it see less" below, or do not switch it on.

SUDARSHAN keeps a line for each question: when, which app, which tool and whether it was
answered, never the question or the answer. The year's records pack lists them
(`assistant-calls.csv`).

## Switching it on (once, about ten minutes)

Do this outside market hours: it needs one restart of SUDARSHAN.

1. **The server's front door.** Install the nginx lines for the assistant, as the main README
   says ("nginx lines for the AI assistant"). They let only Claude's own addresses in.
2. **Turn it on.** In SUDARSHAN open Menu, Admin, Remote MCP. Switch it on, type the app's address
   as you open it in the browser, and save. Leave the approval switch on and the trading switch
   off. Then restart SUDARSHAN, as that page says.
3. **Copy the address.** Open Menu, System. The AI assistant card now says it is switched on,
   read-only, and shows an address that ends in `/mcp`. Press Copy.
4. **Add it in Claude.** On an Android phone: Claude's Settings, Connectors, then +. On a
   computer: claude.ai, Plugins, Add, "Add custom connector". Name it SUDARSHAN and paste the
   address. Leave everything else empty.
5. **Approve it.** The first time, Claude is told to wait for you. Open Menu, Admin, Remote MCP in
   SUDARSHAN and press Approve beside Claude. Approve only an app you have just added yourself.
   Approve is asked once for each app name and sign-in address, not at every connect: an app that
   comes again under a name and address you approved (and have not revoked) does not wait there
   again. Step 6 is the one that is asked every time.
6. **Connect.** Back in Claude, press Connect. SUDARSHAN's own page opens and lists what Claude
   will be able to read. Check that the address it goes to is Claude's, then press Allow. This
   page is yours alone and nothing is read until you press Allow on it, so it is the check to
   make each time. If it ever opens when you did not just press Connect yourself, close it.

The System page now says which app is connected and when it last read something. In Claude, turn
SUDARSHAN on in a chat (the + menu, Connectors) and ask.

**If it connects but cannot read your books or prices,** look at `MCP_LOOPBACK_URL` in OpenAlgo's
`.env`: it is where the assistant finds the app on the server itself, `http://127.0.0.1:5000` as the
release sets it. Without that line it asks the app's public address, which a server need not be able
to reach from inside.

**If it does not connect,** the usual cause is that the server cannot be reached from outside:
press Disconnect on the System page and check step 1 with the command that section gives. Nothing
of your trading depends on it. If it never works, leave it off; "From a laptop instead" in the
main README is the other way.

## Ending it

**At once, from SUDARSHAN:** Menu, System, Disconnect the assistant. Every sign-in is ended and
every pass already given is refused at its next question, not some minutes later. These end it
too: the kill switch (at every stage of the risk guard), logging out, and changing your password.
Nothing brings it back by itself: you connect and approve again.

**One app only:** Menu, Admin, Remote MCP, Revoke beside it. That app is refused at its next
question, and any other app you connected keeps working. If you add the same app again it is a
new one: it is asked of you again (Approve, unless another approved app has its name and address,
and always Allow), and the pass it held before stays refused.

**In Claude:** open the connector's three-dot menu and choose Disconnect or Remove. Do this as
well when you are done with it for good.

**For good:** Menu, Admin, Remote MCP, switch it off, then restart SUDARSHAN.

## Let it see less

To keep the assistant out of some areas, name the ones it may read in OpenAlgo's `.env` and
restart SUDARSHAN:

```
SUDARSHAN_ASSISTANT_READS = 'market,alerts,screener,trinetra,server'
```

The words are `market`, `books`, `journal`, `portfolio`, `risk`, `alerts`, `screener`, `trinetra`
and `server`. Without the line it may read all nine. The line can only take areas away; no word
in it adds a way to trade. The page you approve on, and the System page, list what is left.

The kill switch ends the assistant's access unless you have turned that off yourself in the risk
settings (`revoke_mcp`, on by default).

## For whoever changes it

| file | what it holds |
|---|---|
| `locks.py` | the first lock: remote MCP does not start with settings that would allow orders |
| `policy.py` | the second and third: only the scopes that read, and the list of every tool that may run |
| `consent.py` | the page on which the owner allows an app, his alone |
| `cutoff.py` | ending access at once |
| `link.py` | who is connected and when it last read, for the System page |
| `calls.py` | a line a question, kept for the year's records pack |
| `tools.py` | how a tool is made, answered and registered; OpenAlgo's long tables cut to size |
| `answer.py`, `fmt.py`, `days.py` | the one shape of an answer, figures with units, days in words |
| `ring.py` | the sealed client to the services: a short list of reads, nothing else is ever sent |
| `scrub.py` | the net under every answer |
| `shortid.py` | the `#482` at the end of an alert's Telegram line |
| `journal.py`, `portfolio.py`, `risk.py`, `alerts.py`, `screener.py`, `trinetra.py`, `server.py` | the tools, a module an area |
| `drafts.py`, `draftlink.py`, `screenwords.py` | a draft of a screen, the link that opens it on the Screener page, and a screen's conditions in words |

To add a tool: write it in its area's module with `@tool("Area: what it does")`, name it in
`policy.TOOLS`, and if it asks a service for something new, name that op in `ring.SERVICES`. The
tests refuse a tool that is not on the list, a name that sounds like a change, an op that is not a
read in the service's own contract, and an argument with no explanation. A tool that a new release
of OpenAlgo brings fails `test_assistant_policy.py` until somebody has read it and either listed
it or left it out by name.

Tests: `sudarshan/assistant/tests/`.

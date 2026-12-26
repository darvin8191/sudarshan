# sudarshan-family (P6, M2.6, M2.7): the family view's service

Family members see the account owner's books, view only. They never hold an order-capable
credential, and nothing in this service can place, change or cancel an order. It is the one ring
service that takes input from people other than the owner (sign-ins, phones, Telegram chats), so it
runs as its own account and can read none of the owner's secrets.

Status: on this branch (`feat/family-a`): the contract (F0), the store (F1), the accounts (F3), the
service and its unit (F2), the viewer API for sign-in and the member's own account (F4), and the
owner's notices, the store's nightly copy and the audit op (F11). On `feat/family-t2`: the family
bot (F8), Web Push, quiet hours, the day's summary and the outbox (F10; "Channels" below). The
data plane and the WebSocket dialect are other lanes; their routes answer "not ready" until they land.
`sudarshan/STATUS.md` has one row per feature. The service ships switched off
(`SUDARSHAN_FAMILY=off`).

```
Family phone (Chrome, PWA)
  data   /family/api/*  -> nginx -> sudarshan-family 127.0.0.1:5585   (session cookie, CSRF header)
  ticks  /family/ws     -> nginx -> sudarshan-family                  (cookie at the handshake)
OpenAlgo's owner bridge -> POST 127.0.0.1:5585/v1/admin/<op>          (sealed, principal owner)
sudarshan-alerts        -> POST 127.0.0.1:5585/v1/nudge               (sealed: "orders changed")
the deploy, the owner   -> GET  127.0.0.1:5585/health                 (counts and states only)
```

## The service

| | |
|---|---|
| unit | `sudarshan-family.service` (`ops/systemd/`), started only once `/etc/sudarshan-family/provisioned` exists |
| account | `sudarshan-family`: no login shell, no home, not in the group `sudarshan` |
| port | 5585 on 127.0.0.1, one listener for everything above (no second port, never another port) |
| switch | `SUDARSHAN_FAMILY` in `/etc/sudarshan-family/family.env`, off by default ("Switching the family view on", below) |
| contract | `contract.py`; its twin on the phone `frontend/src/sudarshan/family/types.ts` (`python -m sudarshan.family.gentypes`) |
| privacy table | `privacy_fields.json`: what each of the four categories hides (one table for every reader) |

## Its files

| path | what | who writes it |
|---|---|---|
| `/etc/sudarshan-family/` | root:sudarshan-family 750, files 640: read only by this service | the deploy's provision step |
| `seal-admin.key`, `seal-nudge.key`, `seal-internal.key`, `seal-portfolio-family.key`, `seal-journal-family.key` | the derived seal keys (urlsafe base64, 32 bytes each): the service never derives a key itself | provision (from `python -m sudarshan.family.derive`, run as `sudarshan`) |
| `store.key` | 32 random bytes (standard base64): the key of the secrets at rest in the store | provision, once |
| `vapid_private.pem`, `vapid_public.txt` | the Web Push key pair | provision, once |
| `telegram_bot_token` | the family bot's token (one line, as BotFather shows it): read again when the file changes | the owner, once (Channels, below); the deploy never writes it |
| `feed-token` | this service's token for the price feed's write calls | provision |
| `nse_holidays.txt`, `nse_extra_trading_days.txt` | copies of the exchange's day files | provision, when they change |
| `family.env` | the settings, read as the unit's environment | the deploy makes it from `ops/deploy/family-env.conf` (the switch, off); every value in it is the owner's from then on |
| `provisioned` | written only after `python -m sudarshan.family.check` passed as this account | provision |
| `/var/lib/sudarshan-family/family.db` | the store (folder 700, file 600) | this service only |
| `/var/lib/sudarshan-family-export/` | sudarshan-family:sudarshan 2750: what the ring may read | this service |
| `.../events.jsonl` | notices for the owner (0640), worded and sent by `sudarshan-alerts` | this service |
| `.../family-copy.db` | the store's copy for the nightly backup (0640), at 16:20 and 22:20 | this service |

The one-time set-up that makes the account, the folders and the firewall allow-list is
`ops/family/bootstrap.sh`; `sudarshan/README.md` says how the owner runs it.

## Backing up and restoring the family data

What is kept, and where:

- **Before each install**, the deploy tool copies `family.db` as the family account, and a
  rollback puts it back with the release. It copies `/etc/sudarshan-family` too, and a rollback
  never puts that back (as for the vault).
- **Every night**, the backup takes the copy this service leaves in its export folder,
  `family-copy.db` (made at 16:20 and 22:20, and at a start that missed one), as
  `ring/sudarshan-family-export/family-copy.db`. The backup's account cannot read the family's own
  folder or `/etc/sudarshan-family`, so the family's keys are not in the nightly archive. The
  restore drill opens the copy and refuses one newer than the installed release.

**Restoring the store from an archive** (the archive unpacked as `sudarshan/README.md`,
"Restoring", says; the copy does not go back into the export folder, where nothing reads it):

```sh
sudo systemctl stop sudarshan-family
sudo rm -f /var/lib/sudarshan-family/family.db-wal /var/lib/sudarshan-family/family.db-shm
sudo install -o sudarshan-family -g sudarshan-family -m 600 <unpacked folder>/ring/sudarshan-family-export/family-copy.db /var/lib/sudarshan-family/family.db
sudo systemctl start sudarshan-family
```

Then `curl -s 127.0.0.1:5585/health` shows `"store":"open"` and the Family page lists your
members. The store is as it was at the copy's time, so:

- a member who joined after it joins again (a new invite);
- **a member you removed, or a phone you signed out, after it is back**: remove them again on the
  Family page before anything else.

**On a new server**, do the same after the family set-up. The set-up makes a new storage key and
a new Web Push key pair, and what the old key sealed does not open with the new one: members'
phones stay signed in, but a sign-in needs a new invite (Reset sign-in on the member's card),
each member links Telegram again in Settings, and each phone turns notifications on again there.

## Switching the family view on (the owner's steps, in order)

The release installs with the view switched off: no family member can see anything until every
step below is done. Do them outside market hours the first time. Each step says what you should
see; stop at the first one that does not.

1. **The release is installed.** The Family page in your own menu opens and says the family view
   is not set up (or is switched off). Nothing else is needed for the install itself.
2. **The one-time family set-up**, if this server has not had it: "Running the set-up" in
   `sudarshan/README.md` (one pasted line, as root). You should see `PASS.` at the end. The set-up
   makes `/etc/sudarshan-family/family.env` (root: sudarshan-family, mode 640) holding
   `SUDARSHAN_FAMILY='off'`, from the list this release ships
   (`sudarshan/ops/deploy/family-env.conf`), and says `family: written in /etc/sudarshan-family: family.env` when it did.
   If it could not (GitHub not answering), the deploy tool makes the file at its next run: that
   step runs on every run, every ten minutes, also when there is nothing to install, and never
   changes a value you chose. The service then starts and answers "switched off".
3. **The nginx lines**: "Installing the nginx lines" below, steps 1 to 7. You should see
   `nginx: PASS. The family view's nginx lines are installed, loaded and this release's.`
4. **The family bot's token** (optional; the view works without it): "The family bot" below,
   "The owner's steps, once".
5. **The switch.** Paste this line in the SSH session. It sets `SUDARSHAN_FAMILY=on` in the family
   view's own settings file and in the alerts' (`/etc/sudarshan/alerts.env`, so a fill on your side
   reaches a family screen at once), keeps both files closed to other accounts, and restarts those
   two services and nothing else:

   ```sh
   sudo bash -c 'set -e; v=on; f=/etc/sudarshan-family/family.env; a=/etc/sudarshan/alerts.env; case "$v" in on|off) ;; *) echo "v must be on or off. Nothing was changed."; exit 1 ;; esac; test -f "$f" || { echo "There is no $f yet: run sudo sudarshan-deploy once (it makes the file after the set-up of step 2), then run this again. Nothing was changed."; exit 1; }; test -e "$a" || install -m 640 -o root -g sudarshan /dev/null "$a"; for x in "$f" "$a"; do sed -i "/^[[:space:]]*SUDARSHAN_FAMILY[[:space:]]*=/d" "$x"; test -z "$(tail -c 1 "$x")" || echo >> "$x"; echo "SUDARSHAN_FAMILY=$v" >> "$x"; grep -qx "SUDARSHAN_FAMILY=$v" "$x" || { echo "The switch could not be written in $x. Nothing was restarted."; exit 1; }; done; chown root:sudarshan-family "$f"; chmod 640 "$f"; systemctl restart sudarshan-family sudarshan-alerts; echo "The family view is switched $(sed -n "s/^SUDARSHAN_FAMILY=//p" "$f")."'
   ```

   You should see `The family view is switched on.` The last word is read back from the file, so
   it is what was written. A setting that was the last line of either file with no line end after
   it keeps its own line and its value. A later release never moves the switch back: a value you
   chose in either file stays.
6. **The Family page** now shows the service on and its check passed. Add a member and choose
   what their privacy hides. Then, on the Family page's Shares tab: under "Portfolio tabs" share
   the Upstox tab with them, and under the watchlists share any lists. Send the invite link
   yourself: it works once, for two hours.
7. **First-day checks.** A test member on your own phone joins and sees only what you shared; the
   server's address without `/family` shows the refusal page on that phone; a fill appears on the
   family positions within a few seconds; a list you stop sharing leaves the member's screen; and
   the deploy log has no line starting `WARNING: family`.

To switch it off again, run the line of step 5 with `v=off` in place of `v=on` (it appears once,
near the start of the line). You should see `The family view is switched off.` Every family
screen then reads that the view is switched off, and members, shares and privacy are kept as
they are.

### What decides what a member sees

| what | where you set it | enforced by |
|---|---|---|
| positions and holdings | the Upstox tab's share: the Family page, Shares tab, "Portfolio tabs" (view or restricted, with an optional end) | the portfolio service |
| orders and trades | that share, and the member's Orders switch | the portfolio service, and again here |
| funds | that share, and the member's Funds switch | the portfolio service, and again here |
| figures inside them (P&L, quantities) | the member's P&L and Quantities switches | the portfolio service, and again here |
| watchlists | the list's share, on the Family page | OpenAlgo's own note of shared lists |
| your other portfolio tabs | each tab's share, in the same "Portfolio tabs" section | the portfolio service |
| everything under "Also show them" on the member's card | that switch, for that member alone (next section) | OpenAlgo's own note of the switch, and again here |
| the figures of the journal and the goals | the member's P&L and Orders switches, with that part's own switch | OpenAlgo's own note of the member's privacy, and again here |

- There is no separate share for a single book: a "book share" decided nothing, so the service
  refuses one ("Which books a member can open is set by sharing the Upstox tab under Portfolio
  tabs on the Family page, and by that member's Orders and Funds switches.") and the Family page
  no longer offers it.
- A share you remove, let expire or make restricted stops showing within a minute, at any hour:
  the family service asks the portfolio what each member is shared before it serves a figure it
  kept, once a minute at most, and drops what it kept when that changed.
- While the portfolio does not answer that question, a page waits three seconds for it, not the
  twelve a read may take, and says "What is shared with you could not be checked just now."
  over the figures it kept, with their time: they are never shown as current. After ten minutes
  without an answer the kept figures are put away and the screen says so; they come back when
  the portfolio answers again. A member sees less in that time, never more.
- How old a holding's price is (`fresh`: "Value from 1 Oct · 45 days old") is hidden by no
  privacy category: it carries no amount and no quantity, and a member who is shown no figures
  still has to know a number's age.
- Which way a position faces (`side`: long, short or closed, on the portfolio's position rows) is
  hidden by no privacy category either: a member without quantities sees "+ LONG" or "− SHORT",
  a word and a sign, and no quantity.
- P&L hidden puts the overall P&L out of reach, with every rupee figure and cost price. What
  it cannot hide beside a quantity: "With quantities shown, a member can still work out a day's
  change and a holding's value from the quantity and the price. Hide quantities to hide those
  too." (the privacy table's `pnl_hidden_note`, for the Family page to show under the switch).
- Signing in and joining are limited for everyone together (12 a minute) as well as for each
  connection (5 a minute), so that nobody can make the server do password work without end. The
  price: three connections trying 4 times a minute each can keep sign-in and join answering "Too
  many tries" for as long as they keep at it. A member already signed in is not affected (a
  session lasts 30 days), and nginx's error log names the addresses.

### What you switch on for one member ("Also show them", v0.27.0)

Every part below is **off for every member** until you turn it on: Family page, tap the member,
"Also show them". A switch works at once (there is no Save), is for that member alone (never a role,
never everyone), and takes the part off their phone within seconds when you turn it off.

| part | what the member gets | what it never carries |
|---|---|---|
| A list of their own | up to 10 shares or indices they choose, on their Watchlist screen: names and prices | futures, options, quantities, alerts; anything of yours |
| Price charts | a line or candles of today, or of the last six months, for a symbol they already see: an index, a row of the books, of a shared list, of their own list | your orders, positions, levels, drawings or indicators; any other symbol ("Not shared with you", whether it exists or not) |
| Scans (one switch a saved scan, up to 10) | the scan's name, where it looks, what its last check found and when, the price then and now, what was not checked and why | its conditions, the figures they worked out, its target list, its alerts; edit or run |
| Option chains (one switch an index: NIFTY, BANKNIFTY, FINNIFTY, MIDCPNIFTY, SENSEX) | the 15 strikes nearest the index for each expiry still trading: price and its change, open interest and its change, the put-call ratio of those strikes | Buy, Sell, a basket, greeks; any other index or stock; your positions |
| Journal and day report | how many trades you closed today, this week, this month or since 1 April, how many won, lost or came out even, the share that won, and the same for one day; with a second switch, "With the money", your net and charges and each day's net | a symbol, a price, a quantity, a note, a tag, a playbook, a strategy, an open trade, the text of your own day report; any count of trades while their Orders are hidden |
| Goals (one switch a goal, up to 10) | the goal's name, by when and the months left, whether it is on track; with a second switch, "With the amounts", how far it has come, what it holds now, its target and what to add every month | how far it has come without the amounts; which tabs it counts, the assumed return, an archived goal, a goal you add later |
| The household's net worth (v0.28.0) | one card on their Portfolio page: what the family owns less its loans, at the last close that has every part, with the day | what it is made of, by name or amount; the figure of the moment, an earlier day, a line; anything while their profit and loss is hidden; the trading account's cash while their funds are |
| TRINETRA's market reading | one card on their Dashboard: which way TRINETRA leans on NIFTY and BANKNIFTY, since when, and when it was read; its own short words too, while they are words of a market reading and nothing else | its score, confidence, levels, inputs, reasons, alerts and its other readings; a label with a number or a name in it; anything at all while the TRINETRA view is switched off |

**Funds** is not in this list: it is the Funds switch on the member's card, off for everyone by
default. For a member who is shown funds the Dashboard now has a Funds card: what is free to trade,
the cash and the pledge behind it, and the margin in use. Its amounts are hidden while their profit
and loss is, because the balance moves with it.

How it is kept safe, the same for every part:

- **A scan is a list made at a time.** The phone says when on every one ("Made today at 10:30"),
  shows each symbol's price then beside its price now, and keeps "Not checked" with its reason:
  a scan that could not judge a stock says so, it never counts as a miss. OpenAlgo asks the
  screener for it as your own Screener page does (`publish/ring.py`, reads only, each named one
  by one) and cuts the answer down; the family process has no key to the screener. With the
  screener switched off the phone says that in words.
- **The journal starts without money.** Its switch gives counts only; "With the money" under it is a
  second tap, and works only while that member's profit and loss is shown. The member's own switches
  come on top: with their profit and loss hidden there is no money and no won, lost or share. With
  their orders hidden there is nothing the number of trades can be worked out from: not the
  number, not won, lost and even (they add up to it), not a day's count, not how many trades have
  no charges counted; the share that won stays, as a whole percent. Each is said in words and
  never drawn as 0, and your Journal line on the member's card says it while their Orders are
  hidden. OpenAlgo asks the journal (op `analytics`, live trades only) and leaves the money out
  of the answer unless its own note says it may go; this service checks its own row and drops it
  again.
- **Each figure is masked twice, by one rule.** `partmask.py` says what a member's P&L and Orders
  choices and the switch's level leave of the journal and of a goal. OpenAlgo's publisher applies
  it before the answer is sealed, on OpenAlgo's own note of the switch and of that member's
  privacy (kept in your vault as you save a member; `blueprints/sudarshan_family.py`, 5.); this
  service applies it again on its own rows. A member OpenAlgo has no privacy note for is shown no
  figure of the journal or the goals, and their card on the Family page says so and offers Save.
- **A goal moves with the portfolio, so it is hidden with the profit and loss.** A member whose
  profit and loss is hidden sees a shared goal's name, date and months left, and in words that the
  rest is not shown (`goals.py`). How far a goal has come is given only "With the amounts": a
  member who is shown your portfolio's value could work the target out from the two, so without
  the amounts they see whether it is on track and not how far (the goal's line on the member's
  card says this). With the amounts it is given to one decimal place: more would tell a day's
  move. A goal you add later is shared with nobody by itself.
- **The household's total is a close, and you are told what it gives away.** A total less what a
  member sees is the worth of what they do not see. What their privacy hides can never be worked
  out from it: with their profit and loss hidden there is no total, and with their funds hidden the
  cash in the trading account is taken out of it before it leaves OpenAlgo, and the card says so
  (`partmask.household`, applied by both halves; `test_family_household.py` gives the same answer
  whatever the hidden figure is). What you have simply not shared can be: under the switch the
  Family page names the parts that member is not shown, and the loans on a tab they are shown (their
  page has what it holds, not what is owed on it), and says they can work those out, one to the
  rupee, several together. Which parts they see is the portfolio's answer, by the rule their own
  requests go by. It is the last close and not the figure now, so that nothing they are
  not shown moves in front of them beside the prices they are.
- **TRINETRA's reading says when it was read and that it is not advice.** Once TRINETRA has stopped
  publishing the card says so and loses its colour; with nothing to say there is no card
  (`regime.py`). SUDARSHAN reads it from its own TRINETRA view (`publish/regime.py`), never from
  TRINETRA. TRINETRA's short label is free text where it is written, so it is passed on only
  when every word of it is a known word of a market reading (`REGIME_LABEL_WORDS` in
  `contract.py`: "Trending up", "Range bound"); a label with a number, a symbol or any other
  word is left out by both halves, and the card then says which way the reading leans. To let a
  new word through, add it to that list.
- **The option chain never uses your daily token.** Your own chain page reads Upstox on your
  sign-in; the family's names come from today's contract list (OpenAlgo's part `chain`) and its
  figures from the price feed, on the read-only Analytics Token (`chain.py`). A chain on a phone
  takes 30 of the family's 100 symbols on the feed while it is open. The change in open interest
  counts from yesterday's close where the request governor is on, and otherwise from the first
  open interest seen that day, and the phone says which.
- **Two halves must agree, for every part.** OpenAlgo's bridge notes the switch when the service
  confirms it, in your vault, and answers a part only on that note; the family service asks its
  own row again before anything leaves for the phone. A row in only one of them shows nothing
  (tests hold both ways). The chart and a member's own list are made of what the family service
  already has, so they ask OpenAlgo one thing, whether its note holds their switch (the part
  `noted`), before a chart opens and before the list is read, changed or its prices followed. A
  symbol search is kept ten minutes for the member who made it and answers nobody else.
- **The Family page says what a member really gets.** When OpenAlgo could not keep its note of a
  switch, or holds it at a lower level than the family service, the switch says under it that
  they see less than this, or nothing, and to switch it off and on again, also after the page
  is opened again. The same for a member whose privacy OpenAlgo has not noted.
- **Each member at their own pace.** No member's phone can use up what another member's needs.
  The family service counts every read that is not answered from what it keeps against the
  member it is for (30 a minute for the scans, the journal, the goals, TRINETRA's reading and
  the note together; 30 chains, 20 charts, 30 searches and 30 changes to the own list), before
  OpenAlgo is asked and before anything is kept, and tells that member to wait in words.
  OpenAlgo's sealed doors count each member apart as well (120 lists, 120 parts and 60 searches
  a minute), before the request's nonce is kept, and the nonce book has room for every member at
  full pace, so one member cannot close the shared lists for the others either.
- **A part switched off stops at once.** Its page is refused from the next request, and an open
  screen lets its prices go within seconds, whatever else is switched on for that member. If a
  member's switches cannot be read after a change, they count as off until they can.
- **Named fields only.** A part's answer is built field by field from the contract's record on both
  sides (`publish/` in OpenAlgo's process, then the part's own module here), so a field added at the
  source reaches nobody by itself.
- **No new way out.** The family process has the same keys, the same ports and the same addresses as
  before. What a part needs from another service on this server, OpenAlgo asks for it
  (`sudarshan/family/publish/`, run by the bridge and never imported here).
- **The chart's history** comes through the price feed's request governor on this server, on the
  read-only Analytics Token, with the token this service already claims prices with (`chart.py`).
  The governor ships **off** (`SUDARSHAN_FEED_REST` in `/etc/sudarshan/feed.env`): until you turn it
  on, the chart is made of the prices this service has seen since it began following the symbol
  that day, and the phone says so: "Older prices are switched off on the server. This chart starts
  at 10:42, when the family view began following this price." Six months are then not shown, in
  words. Nothing polls: one read as a chart opens (30 s shared by every phone), then the ticks.
- **Your positions and the lists you share come first.** The service follows at most its share of the
  price feed's symbols. When that is full, the account's positions and then the lists you share
  keep their places, whoever opened a screen first; after them come a chain's legs, a scan's
  rows and last a member's own symbols, which then say "Not real-time · too many symbols open".
- **A chart's candles are today's.** The one-minute candles the service makes of its own ticks are
  dropped at the first tick of a new day, whether or not anybody opens a chart.
- **Language.** The menu, the Watchlist screen and every newer screen are in English, Gujarati or
  Hinglish by the language on the member's card; the screens of the first release stay in English.
  Hinglish (v0.29.0, code `hi`) is Hindi in Latin letters as a relative types it, with the trading
  words left in English. Every sentence has one row with a column a language (`bot_words.py`,
  `words.py`, `frontend/src/sudarshan/family/lang.ts`), and the tests hold each row to all of them.
  A page kept on a phone since an older release shows a language it does not know in English.

### Seeing what a member sees (D33, v0.28.0)

Family page, tap the member, "See what they see": the family view as that member has it now, with a band
that says whose view it is and a way back (`/family-members/see/<id>`,
`frontend/src/sudarshan/family/preview/`: the member's own screens in the member's own shell). It is
answered by the viewer routes' own classes on that member's row (`preview.py`, the sealed admin op
`preview`), so it cannot say anything else than their phone:
`test_every_look_is_what_the_members_own_phone_is_answered` asks both and compares, screen by screen,
for a viewer, a child, funds shown, nothing switched on and no list. A member who has not joined yet
can be looked at (see what the invite will show); one who is suspended sees nothing, and the page says
so. It follows no price: your own feed is another one than the family's, so on it the look could say
"Real-time" while their phone has closing prices. Prices are as they were last read, and the line says
"Not connected to prices".

It is a look and nothing else. What keeps it one, and the test in `tests/test_family_preview.py` that
fails when that guard is taken out:

| it must never | what holds it | test |
|---|---|---|
| be reached by a viewer | it is an op of the sealed admin door and of OpenAlgo's owner bridge (the owner's session, 401 or 403 for anybody else), and no viewer route; a member's cookie, another door's key, another op's seal and anything that came through nginx are refused | `test_nothing_a_family_phone_carries_reaches_it`; `test_a_look_at_what_a_member_sees_is_the_owners_alone_and_waits_for_the_portfolio` (`sudarshan/tests/test_family_bridge.py`); the G5 route list |
| make a session, a cookie or a code | the read routes are given a stand-in that is in no table (`stand_in`), and only the answer's data goes on, never a header | `test_a_look_leaves_one_line_of_the_audit_and_nothing_else` (every table before and after) |
| pass a write on | the looks are a closed list of reads (`PREVIEW_OPS`), and `Viewing.screens` has no other handler; every other op is refused in words before the member is even read | `test_every_other_op_is_refused_in_words_and_reaches_nothing`; `test_the_looks_are_a_closed_list_of_reads_and_what_is_left_out_is_named` |
| count as the member's visit, or move their phone | the stand-in is not a session, so "last seen" stays; a viewing has its own memory of the books, lists and parts, its own pace, and the sockets' rules with no socket behind them | the same test of the tables and of everything kept for the member's phone; `test_looking_takes_nothing_from_the_members_own_pace_and_tells_their_phone_nothing` |
| show one member's data as another's | a viewing is of one member id and its memory goes with it; the answer names the member and the page takes no other, and what the page read is kept for that member alone and thrown away on leaving | `test_two_members_looked_at_side_by_side_are_each_their_own`; `SeeAsMember.test.tsx` |
| use a member's own sign-in kept on your browser | while you look, every call of the family screens goes through the owner bridge (`lookThrough` in `api.ts`), and no family socket is opened | `SeeAsMember.test.tsx`; `e2e/sd-family-see.spec.ts` |
| be asked by another site | each look is a POST with the app's own CSRF token, as a write is, so an address opened in your browser neither reads nor writes a line of the audit | `test_only_the_apps_own_page_can_ask_a_look_and_write_its_line` (`sudarshan/tests/test_family_bridge.py`) |
| go unseen | the first look of a viewing writes one line of the audit (`previewed`) before anything is answered, and without the line there is no answer; ten minutes without a look end the viewing | `test_one_line_a_viewing_and_a_new_one_after_ten_minutes_without_a_look`; `test_without_its_line_there_is_no_answer_and_nothing_is_asked` |

Left out, and said on the page: their settings, devices and notifications (theirs alone), and the option
chain (its prices come only while a phone has it open, and opening one here would change what their
phone follows). A new viewer read is not looked at by itself: it goes on the list or in the test's
list of what is left out.

## For the pages

- Read `GET /family/api/me` once when a page opens: it answers the member (or 401 in words) and sets
  the CSRF cookie `__Host-sudarshan_family_csrf` when the browser has none. Every request that is not
  a GET carries that cookie's value in `X-Family-CSRF` and a JSON body; sign-in and join included.
- A 401 is `signed_out` with the sentence to show (expired, signed out on this device, removed,
  paused; or, for a phone that sent no sign-in at all, that it is not signed in); a wrong sign-in
  name, password or code is one answer, `signin_failed`; `locked` (429) names the time to try
  again.
- The WebSocket closes with 4401 and "Signed out on this device." when the session ends: go to the
  sign-in page, do not reconnect.

## Modules

| path | what | built in |
|---|---|---|
| `contract.py`, `gentypes.py` | the contract and its twin on the phone | F0 |
| `store.py`, `migrations.py`, `migrate.py`, `audit.py`, `errors.py`, `words.py` | family.db, its steps and `--status`, the audit, the refusals and their sentences | F1 |
| `accounts.py`, `sessions.py`, `invites.py`, `lockout.py`, `members.py` | passwords, codes, sign-ins, sessions, invites, lockout, the owner's members | F3 |
| `service.py`, `listener.py`, `ws.py`, `admin_api.py`, `health.py`, `config.py`, `__main__.py` | the process, its one listener and its doors | F2 |
| `viewer_api.py` | the viewer API: cookies, CSRF, sign-in, the member's own account | F4 |
| `switches.py`, `parts.py`, `ownlist.py`, `chart.py`, `chain.py`, `scans.py`, `journal.py`, `goals.py`, `household.py`, `regime.py`, `partread.py`, `fields.py` | what the owner switched on for one member: the switches, where each part is seated, the member's own small list, the view-only chart, the read-only option chain, the shared scans, the journal and a day's report, the shared goals, the household's net worth, TRINETRA's reading; and what they share: a part's answer kept a few seconds, each member's pace and OpenAlgo's note asked for one switch (`partread.py`), one field read by its type | v0.27.0, v0.27.0 |
| `preview.py` | the owner's look at what one member sees: a closed list of reads over a memory of its own | v0.28.0 |
| `partmask.py` | the one rule for what a member's privacy and a switch's level leave of the journal, a goal, the household's total and TRINETRA's label; applied by the publisher and again by this service | v0.27.0 |
| `publish/` | OpenAlgo's half of the parts: run by the bridge in OpenAlgo's process, never imported by this service | v0.27.0 |
| `notices.py`, `backup.py` | the owner's notices, the store's copy for the nightly backup | F11 |
| `derive.py`, `check.py` | the one-time set-up's pieces (the deploy runs them) | O2' |
| `bot.py`, `bot_words.py`, `telegram_client.py`, `quiet.py` (market hours) | the family bot: link codes, the read-only command table, three languages, its own pacer per chat | F8 |
| `push.py`, `quiet.py`, `digest.py`, `outbox.py`, `timers.py` | Web Push, quiet hours and Settings, the day's summary, the outbox, and the `channels` job that runs them with the bot | F10 |
| `safe_http.py` | the channels' HTTP transport: a request a stop cancels while it connects leaves no socket open (httpx 0.28 with anyio 4.14 loses it otherwise) | F8, F10 |

## Channels

### The family bot (F8, M16.4)

A second Telegram bot, separate from the owner's: only this service holds its token, and it can
show what each member may see and nothing else. There is no command that places, changes or
cancels an order, and its HTTP client can reach only Telegram's API and two loopback services
(the portfolio on 5583, the price feed on 5580); a request anywhere else is refused before it
leaves.

| command | answers |
|---|---|
| `/status` | the market (open or closed, "Real-time" only while ticks arrive) and the indices |
| `/positions`, `/holdings` | the account owner's positions or holdings, under the member's privacy, with the time of the figures |
| `/orders` | today's orders, when orders are shared with the member |
| `/portfolio` | the portfolios shared with the member |
| `/quiet on`, `/quiet off` | quiet hours for the daily summary (sign-in notices are never quiet) |
| `/language en`, `/language gu`, `/language hi` | English, Gujarati or Hinglish for the bot and the notifications |
| `/help`, `/stop` | the list; unlink this chat |

Anything else is answered "This bot only shows information. It cannot place, change or cancel an
order." A member links their chat from Settings, Link Telegram: the link works once, for 10
minutes. A chat that is not linked is only told how to link. Groups are never answered.

**The owner's steps, once.** The deploy does not make the token file; the owner puts it there.

1. In Telegram, open @BotFather and send `/newbot`. For the name, type
   `सुदर्शन / SUDARSHAN · Family`; for the user name, any free name ending in `bot`. BotFather
   answers with the token: a number, a colon and about 35 letters and digits. Copy it into your
   password manager; never paste it into a chat.
2. The family set-up (`sudarshan/ops/family/bootstrap.sh`) must have run, so that
   `/etc/sudarshan-family` exists on the server.
3. On the laptop, save the lines below as `sudarshan-family-bot.bat` (in Notepad: Save as, then
   Save as type "All files"), change `USER@SERVER` in its third line to the login you already use
   for the server, and double-click it:

   ```bat
   @echo off
   setlocal
   set "SERVER=USER@SERVER"
   ssh -t %SERVER% "sudo test -d /etc/sudarshan-family || { echo 'The family set-up has not been run on this server yet. Nothing was changed.'; exit 1; }; read -rs -p 'Family bot token (nothing shows as you paste it; press Enter after it): ' t; echo; [[ $t =~ ^[0-9]{5,16}:[A-Za-z0-9_-]{30,64}$ ]] || { echo 'Not saved: that is not a bot token as BotFather shows it. Nothing was changed.'; exit 1; }; printf '%%s\n' $t | sudo install -o root -g sudarshan-family -m 640 /dev/stdin /etc/sudarshan-family/telegram_bot_token && echo 'Saved. The family bot starts within a minute.'"
   if errorlevel 1 (
     echo The token was not saved: read the lines above, fix what they name and run this file again.
     pause
     exit /b 1
   )
   pause
   exit /b 0
   ```

   It asks for your password on the server once (`[sudo] password for ...:`), then for the token
   in a hidden prompt: paste it (a right-click pastes) and press Enter. Nothing shows as you
   paste, and the token is never on a screen, in a file on the laptop or in the shell history.
   The file it writes is `/etc/sudarshan-family/telegram_bot_token`, root:sudarshan-family 640.
4. Open Family on your phone: the Family bot card reads "Polling" within a minute. No restart is
   needed; the service reads the file again whenever it changes.

**When the card says otherwise.** "Token missing": the file is not there, or does not hold a token
as BotFather shows it (run step 3 again). "Telegram refused the token": the token was revoked or
mistyped; in @BotFather send `/token` (or `/revoke`, if it may have leaked), then run step 3 with
the new one. You also get one Telegram notice from the owner's bot when Telegram refuses a token.
If the service's journal says another program is using the token, a second copy of the bot is
running somewhere: stop it, or revoke the token and save a new one.

### Web Push, quiet hours and the day's summary (F10, M10.6, M10.9, M20.4)

A member turns notifications on per phone in Settings; the phone subscribes with this service's
own key (`vapid_public.txt`; the pair is made once by the provision step and held only here). Each
subscription is checked before it is kept: a known push service (Google, Mozilla, Apple, Microsoft),
https, no numeric address. A phone that signs out gets nothing more; three failed sends in a row
mark the phone ("Notifications may not arrive on this phone") and tell the owner once.

| message | when | push | Telegram | quiet hours |
|---|---|---|---|---|
| sign-in notice (a new phone, a locked sign-in) | at once | urgency high, topic `security-<kind>` | yes, when linked | never quiet |
| the day's summary | the last close + 25 min on trading days (16:05; 16:10 from 7 Dec 2026) | urgency low, TTL 6 h, topic `digest-<day>` | when chosen | held to the window's end inside its 6 h, else dropped with an audit line |
| a test (Settings, Send a test) | at once, this phone and the chat | urgency normal, TTL 60 s | when linked | never quiet |

Quiet hours are 21:00 to 08:00 unless the member changes them (Settings, or `/quiet on|off`). A
child is quiet outside the market session as well, so a child's 16:05 summary is dropped (with an
audit line) as the rules stand. The summary is six lines at most, through the member's privacy,
in their language: the day, the indices, positions (P&L when shown), the holdings' move today (when
P&L is shown), the journal's trades count (Y16: when orders are shown; won and lost with P&L too)
and the next trading day. Its text is made when it is sent, never stored; a summary the service
missed runs at its next start until 21:00, then the day is recorded as skipped.

`SUDARSHAN_FAMILY_JOURNAL_URL` (default `http://127.0.0.1:5586`) is where the summary asks the
journal for the day's counts; without the journal's family key (`seal-journal-family.key`) or an
answer, the summary goes without that line.

## Installing the nginx lines (O3)

Family phones reach the family view through nginx, and nginx keeps them out of everything else
of OpenAlgo. Three files in `sudarshan/ops/nginx/` do that, installed once by you and never
changed by the deploy tool:

| file | goes to | what it does |
|---|---|---|
| `sudarshan-family-zones.conf` | `/etc/nginx/conf.d/` | tells a family phone (the family view's cookie, without OpenAlgo's own) from your phone, lists what a family phone may reach, and sets the sign-in limits |
| `sudarshan-family.conf` | `/etc/nginx/snippets/` | the guard (one line at the top of the server, so it covers every location: pages, `/api`, `/auth`, `/sudarshan`, `/socket.io`, `/ws`), the refusal page, the family service's paths, the invite page |
| `sudarshan-family-proxy.conf` | `/etc/nginx/snippets/` | what the family service's paths share: the phone's own address, a 64 KiB cap, time limits, and nginx's own refusals in plain words |

What changes, once they are in:

- A family phone opening anything of OpenAlgo gets a page that says "This part of सुदर्शन /
  SUDARSHAN is for the account owner", with a button to the family view. It reaches only the
  family view (`/family/...`) and the files its pages load. OpenAlgo itself refuses such a phone
  anyway (it never holds an OpenAlgo session); nginx is the second lock.
  - The guard is one line at the top of the server rather than a line in each location, so every
    location the site has, or gains later, is covered.
  - The refusal page is held by nginx itself rather than taken from the app's build, so it leaves
    the site's own error pages alone and still answers while OpenAlgo restarts.
  - The server's address alone and About are refused too: both open your own app, whose every
    request the guard refuses, so a family phone gets the refusal page and its button instead of
    a broken page.
- Your phone and laptop, TradingView, Telegram and every other caller see no change: the guard
  acts only on a phone that carries the family cookie and not OpenAlgo's.
- Signing in and joining are held to 5 tries a minute from one connection, and 12 a minute from
  everyone together; past that the phone reads "Too many tries from this connection. Wait a
  minute, then try again." and the family service does no work for it. A refused sign-in is in
  nginx's error log with the address it came from.
- The family service's private routes and its `/health` cannot be reached from outside: nginx
  hands the service only `/family/api/...` and `/family/ws`, cleaned of `../` tricks.
- An invite link carries its code in the address, so the invite page and its details are kept
  out of nginx's access log, and the page asks the phone not to pass its address on to the
  requests it makes next.

### Your steps, once the release that carries the family view is installed

1. On the laptop, open the SSH session to the server.
2. Paste this line (it fetches the three files from GitHub at the release installed on the server,
   as the family set-up did, and copies them into place, owned by root, mode 644):

   ```sh
   sudo bash -c 'set -e; d="$(mktemp -d)"; trap "rm -rf \"$d\"" EXIT; . /etc/sudarshan/deploy.env; t="$(cat /var/lib/sudarshan/deployed_tag)"; for f in sudarshan-family-zones.conf sudarshan-family.conf sudarshan-family-proxy.conf; do curl -fsSL "https://raw.githubusercontent.com/${REPO#https://github.com/}/$t/sudarshan/ops/nginx/$f" -o "$d/$f"; done; install -m 644 -o root -g root "$d/sudarshan-family-zones.conf" /etc/nginx/conf.d/; install -m 644 -o root -g root "$d/sudarshan-family.conf" "$d/sudarshan-family-proxy.conf" /etc/nginx/snippets/; echo "copied the nginx files of $t"'
   ```

   You should see `copied the nginx files of v...`. A `curl` error means the installed release has
   no such files yet: nothing was copied.
3. Open the SUDARSHAN site (the file step 03-A wrote; `ls /etc/nginx/sites-enabled/` lists the
   sites): `sudo nano /etc/nginx/sites-enabled/<that file>`. In the `server { ... }` block that
   has `listen 443`, add this one line below its `ssl_`, `add_header`, `set` and `if` lines and
   above its first `location`, then save (Ctrl+O, Enter, Ctrl+X):

   ```nginx
       include snippets/sudarshan-family.conf;
   ```

4. Record which file that is, so the deploy tool's check reads that file and no other site's:

   ```sh
   echo /etc/nginx/sites-enabled/<that file> | sudo tee /etc/sudarshan/nginx-site
   ```

   You should see the path printed back.
5. Optional, and worth doing if OpenAlgo's `.env` sets `TRUST_PROXY_HEADERS = 'TRUE'` (the check
   warns when it does and these lines are missing): in the same file, inside the `location / { ... }`
   of that server block, add these two lines, because otherwise anyone can write an address of
   their choosing in these two headers, which OpenAlgo believes before nginx's own, and so put
   that address on OpenAlgo's ban list or step round its sign-in limiter:

   ```nginx
           proxy_set_header CF-Connecting-IP "";
           proxy_set_header True-Client-IP "";
   ```

6. Test, then reload. Never restart: a reload keeps every open connection, and if the test fails
   nothing is reloaded and the site keeps running as before.

   ```sh
   sudo nginx -t && sudo systemctl reload nginx
   ```

   You should see `syntax is ok` and `test is successful`. If not, the line nginx names is the
   one to fix (most often the include line outside the 443 server block); or undo (below).
7. Check it:

   ```sh
   sudo sudarshan-deploy --nginx-check
   ```

   You should see `nginx: PASS` lines and, last, `nginx: PASS. The family view's nginx lines are
   installed, loaded and this release's.` Each `nginx: FAIL` line says what to do, and a
   `nginx: WARN` line says what is worth doing (step 5). One FAIL you may meet: OpenAlgo's session
   cookie is named by `SESSION_COOKIE_NAME` in OpenAlgo's `.env` (`session` unless it was
   changed); if the check says the guard knows it under another name, put the name it gives in
   place of `__Secure-session` in `/etc/nginx/conf.d/sudarshan-family-zones.conf` (the line under
   `map $http_cookie $sud_owner`), then step 6 again.
8. On a family phone (a test member on your own phone works too): the family view opens, and the
   server's address without `/family` shows the refusal page.

The check reads the three files, the site file you recorded and OpenAlgo's `.env`, and nothing
else of nginx: no other site's file, and of `nginx -t` only whether it passes. From then on every
run of the deploy tool checks them again, reading only, and its log says it once if they change,
go missing or are not loaded, or when a later release brings new ones (then do steps 2 and 6
again; the include line stays). Nothing is said while none of the files is there.

`nginx -t` reads the whole of nginx's configuration, every site on the server with it, and the
deploy tool runs as root. So a ten-minute run asks for it only when one of these four files has
changed since it last asked, and keeps the answer until the next change; `sudo sudarshan-deploy
--nginx-check`, which you run yourself, asks every time. If a run's log says the test did not
pass "when these files last changed", run the check: it says what holds now.

**Trying the family view on your own phone.** While you are signed in to both, both work. Your own
sign-in ends at 03:30 and the family one does not, so the next morning your own pages show the
family refusal page: open the family view, Settings, tap Sign out next to this phone, then sign
in as usual. A second browser on the phone for the family view avoids this.

**To undo:** take the include line out of the site first, then
`sudo rm /etc/nginx/conf.d/sudarshan-family-zones.conf /etc/nginx/snippets/sudarshan-family.conf
/etc/nginx/snippets/sudarshan-family-proxy.conf /etc/sudarshan/nginx-site`, then step 6. Family
phones then cannot reach the family view (its pages say it is not set up); nothing else changes.
The two lines of step 5 can stay: they help OpenAlgo whether or not the family view is there.

**What this does not cover.**

- A family phone that once opened your own sign-in page holds an OpenAlgo cookie (an empty one,
  without your session), and nginx then takes it for yours: that phone meets OpenAlgo as any
  stranger does, and OpenAlgo refuses it, but it sees OpenAlgo's sign-in page instead of the
  refusal page. Clearing the site's data in Chrome on that phone and signing in to the family view
  again brings the refusal page back.
- nginx's error log can still name an invite's address if the family service is down at that
  moment (OpenAlgo's own logs mask the code). An invite works once, for two hours.
- The family account's firewall (made by the one-time set-up, and proved by the family check at
  every deploy run) refuses your ports, OpenAlgo's market-data bus (5555) and its WebSocket proxy
  (8765) among them, and every local port the family view does not use. It allows OpenAlgo itself
  on 127.0.0.1:5000, which the family view reads the shared watchlists through. So a break-in into
  the family service could reach OpenAlgo there directly, without nginx and its guard, as a
  stranger: the sign-in page and the public pages, never an order, which needs your session or API
  key. If OpenAlgo's `.env` sets `TRUST_PROXY_HEADERS = 'TRUE'`, such a process could also give any
  address as its own, and so draw OpenAlgo's ban of an address onto yours or step round its sign-in
  limit; with `'FALSE'`, OpenAlgo's own default, it cannot. Step 5 does not help there: such a
  process does not pass through nginx.

Tests: `sudarshan/family/tests/test_nginx_text.py` (every rule on the files' text, and the same
files run in a real nginx in front of fake services when an nginx binary is found:
`SUDARSHAN_NGINX`, then `nginx` on the PATH, then `/usr/sbin/nginx`) and
`sudarshan/ops/tests/test_deploy_nginx_check.py` (the deploy tool's check).

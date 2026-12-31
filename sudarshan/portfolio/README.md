# sudarshan-portfolio (M7, M3.11): the Upstox tab and the owner's own portfolios

The owner reads his money from this, so every number is an integer or an exact decimal, and every
rule that produces one is pinned by golden vectors that Python and the phone both run.

There are two kinds of tab. The **Upstox tab** is a read-only view of the Upstox account
(holdings, positions, MTF positions, funds). A **custom tab** is a portfolio the owner keeps
himself, by hand or by file: shares, ETFs, mutual funds, gold, deposits, anything with a value.
Every figure on a custom tab comes from entries (a ledger) and prices; nothing is typed in as a
total. It never places or changes an order.

Status: this branch (`feat/portfolio`) holds the contract, the pure core, the store and the
service skeleton. The Upstox reader, prices, closing records, mutual-fund NAVs, the import ops,
the bridge in OpenAlgo and the screens follow; `sudarshan/STATUS.md` has one row per feature.

```
Phone (/portfolio)
  prices   OpenAlgo's WebSocket proxy, ticks drawn once a frame        (valuation.ts)
  data     /sudarshan/portfolio/api/*  (session, owner, CSRF, limiter)
             -> blueprints/sudarshan_portfolio.py   (inside OpenAlgo, thin; no database)
             -> sealed POST http://127.0.0.1:5583/v1   (loopback)

sudarshan-portfolio (systemd, outside OpenAlgo; one writer)
  store    /var/lib/sudarshan-portfolio/portfolio.db
  core/    pure engines: money, ledger, valuation, performance, history, allocation
  imports/ generic CSV and the Zerodha tradebook
```

Absolute imports only: upstream owns a top-level `portfolio` package (the backtester) and
`/api/v1/portfolio/*`. This service is `sudarshan.portfolio` and `/sudarshan/portfolio/api/*`.

## Where things are

| path | what | built in |
|---|---|---|
| `core/kinds.py` | the contract: units, kinds, limits, sentences, op names | PF0 |
| `../../frontend/src/sudarshan/portfolio/types.ts` | its twin on the phone, and every JSON shape | PF0 |
| `core/days.py`, `core/money.py`, `core/words.py`, `core/model.py`, `core/ledger.py` | days, scales and rounding, the owner's words, the FIFO ledger | PA1 |
| `core/ledger_actions.py` | splits, bonus shares, transfers | PA2 |
| `core/valuation.py`, `core/daylines.py`, `core/freshness.py` | value, Today and a tab's totals; one day's holding lines from the ledger; how old a price is | PA3 |
| `core/performance.py`, `core/history.py` | XIRR, TWR, net money put in, daily series, benchmarks | PA4, PA5 |
| `core/networth.py`, `networth.py` | the household's net worth and its line over time | v0.28.0 |
| `core/allocation.py`, `core/filters.py` | allocation by class, sector, cap, account, member, tag; filters | PA6 |
| `imports/` | generic CSV, Zerodha tradebook | PA7, PA8 |
| `store.py`, `migrations.py`, `migrate.py`, `book.py` | portfolio.db, numbered migrations, tabs, entries | PB1, PB2 |
| `service.py`, `api.py`, `config.py`, `__main__.py`, `ops/` | the process and its sealed local API | PB3 |
| `tests/vectors/` | the golden vectors (JSON), computed independently of the code | every PR |

`core/` performs no I/O of any kind (no database, network, file, clock or logging); a structural
test holds every module in it to that.

## Units

Every service boundary and every store uses one unit (cross-design X3).

| what | unit | name | example |
|---|---|---|---|
| money | integer paise | `*_paise` | `142825` is ₹1,428.25 |
| quantity | integer `qty_u`, units x 10^6 | `qty_u` | `10_000_000` is 10 shares, `109_459_000` is 109.459 units |
| price | integer `price_u`, rupees x 10^4 | `price_u` | `456789` is ₹45.6789 |
| percentage | Decimal string, in percent, 4 decimals | `*_pct` | `"8.0000"`, `"-2.5000"`; never a float |
| instant | epoch milliseconds | `*_at` | |
| day | integer `YYYYMMDD` in IST | `day`, `trade_date`, `lot_date` | `20261108`, a trading day or not |

- The **value** of a holding line (one account's quantity of one asset) is
  `round(qty_u x price_u / 10^8)` paise, half away from zero. Lines are rounded one by one and
  then added, so every sum on a screen is a sum of figures on that screen.
- A listed price from the feed becomes `price_u` as `paise(v) x 100` (`sudarshan.alerts.market.grain`).
- At most 10^9 units of one holding: `qty_u` stays below 2^53 as a browser number, and the phone
  multiplies with BigInt. `price_u` and every sum of paise stay below 2^53 too (the limits are in
  `kinds.py`).
- A percentage is computed from integers, rounded half away from zero to four decimals, written
  with a plain minus, and never `-0.0000`. It is never stored.
- Shares of a listed asset are whole numbers. Mutual-fund units have up to four decimals, grams
  three, and a crypto quantity is rounded to six.

## The sealed local API

### Transport

The phone calls OpenAlgo's bridge, `/sudarshan/portfolio/api/*`: an OpenAlgo session, the owner's
and nobody else's, CSRF on writes, and a limiter (reads 120/min, writes 60/min, imports 10/min,
dry runs 120/min). The bridge forwards each request to the service on `127.0.0.1:5583` as one
sealed POST. The body is one Fernet token holding `{"op": "<name>", "nonce": "<32 hex>", "args":
{...}}`, under the key purpose `sudarshan/portfolio/api/v1` (`sudarshan/vault/keys.py`): it
expires after 60 s, its nonce is accepted once (`NonceBook`, answering 503 when full), and it is at
most 64 KiB (`import_preview`: 2 MiB, because a token is base64 and a file of 900 KB seals to
1.2 to 1.5 MiB). The JSON inside is written compact, with non-ASCII text left as UTF-8. The answer
is plain JSON.

The bridge waits 3 s for a read, 6 s for a write, 15 s for an import and 12 s for the Upstox ops.
A write is never retried by the bridge. A timeout on a write is told as "Not confirmed", never
as a failure.

The service also answers an unsealed `GET /health`: switch, versions, job states and counts, no
owner data (`PortfolioHealth`).

### Arguments

- `id` is the number in the route (`/tabs/<id>`). On `activity_update`, `activity_delete` it is the
  entry; on `import_commit` and `import_discard` the batch; on `asset_update`,
  `price_point_set` and `loan_move` the asset; on the routes under `/tabs/<id>` the tab.
- A GET's other arguments come from the query string, read as the *query* column says. `day` is
  `YYYYMMDD`; `ints` and `strs` are comma-separated lists.
- Every other op takes a JSON body of at most 64 KiB.
- The bridge builds `args` from these three sources and checks only their size and JSON type;
  the service validates everything else.

### The answer

There are two envelopes, and only the second one is the phone's contract.

**The service's sealed envelope** is internal, between this service and the bridge. It is flat:

```
{"status": "success", "data": {...}}
{"status": "success", "data": {"enabled": false, "message": "..."}}
{"status": "error", "code": "refused", "message": "...", "field": "qty_u", "entry_id": 12}
```

`field` and `entry_id` are present only when they apply. A switched-off portfolio is a success whose
`data` says `enabled: false` and why. The bridge reads this and never forwards it as it is.

**The public envelope** is what the bridge returns to the phone (and what `types.ts` describes). The
bridge builds it from the sealed one: `enabled` moves out of `data` to the top, and an error's
`code`, `message` and `entry_id` move into `error`.

```
{"status": "success", "enabled": true,  "data": {...}}
{"status": "success", "enabled": false, "data": null}
{"status": "error", "enabled": true, "error": {"code": "refused", "message": "...", "entry_id": 12}}
```

A switched-off portfolio is not an error: every op answers `enabled: false` and the screen says
"The portfolio is switched off on the server." An error carries a `code` for the program and a
`message`, a sentence for the owner: never a status code, an exception class or a protocol term
(`log/errors.jsonl` has those).

| code | HTTP | who | when |
|---|---|---|---|
| `not_ready` | 501 | service | the op is not built yet |
| `bad_request` | 400 | service | an argument is missing, of the wrong kind or out of range |
| `not_found` | 404 | service | the tab, entry, asset or batch is gone |
| `version_conflict` | 409 | service | it was changed on another screen; nothing was written |
| `refused` | 422 | service | the ledger or a rule says no; `entry_id` names the entry in the way |
| `unavailable` | 503 | service, bridge | the record could not be opened, or the service is not answering |
| `not_confirmed` | 504 | bridge | a write was sent and no answer came back |
| `unauthorized` | 401 | bridge | no session |
| `forbidden` | 403 | bridge | a session that is not the owner's |
| `rate_limited` | 429 | bridge | over the limiter |

The phone reads the code, never the HTTP status.

### Ops

*request* and *answer* are the TypeScript types in `types.ts`; the *query* column lists
`name:type` for the query-string arguments. `PortfolioOps` in `types.ts` pairs every op with its
two types, and a test holds this table, that map and `kinds.py` to each other.

| op | method | route | limiter | query | request | answer | notes |
|---|---|---|---|---|---|---|---|
| `state` | GET | `/state` | read | | `NoArgs` | `PortfolioState` | tabs, members, accounts, job states, the P7 switches |
| `summary` | GET | `/summary` | read | | `NoArgs` | `PortfolioSummary` | the dashboard card's live-math inputs |
| `tab_create` | POST | `/tabs` | write | | `TabCreateArgs` | `TabInfo` | |
| `tab_get` | GET | `/tabs/<id>` | read | `as_of:day, view:int, accounts:ints, classes:strs, tags:strs, held:str` | `TabGetArgs` | `TabView` | |
| `tab_update` | PATCH | `/tabs/<id>` | write | | `TabUpdateArgs` | `TabInfo` | |
| `tab_delete` | DELETE | `/tabs/<id>` | write | | `TabDeleteArgs` | `Deleted` | archived tabs only, name typed |
| `activities_list` | GET | `/tabs/<id>/activities` | read | `before:str, limit:int, asset:int` | `ActivitiesListArgs` | `ActivitiesPage` | newest first |
| `activity_create` | POST | `/tabs/<id>/activities` | write | | `ActivityCreateArgs` | `ActivitySaved` | `dry_run`, `request_id` |
| `activity_update` | PATCH | `/activities/<id>` | write | | `ActivityUpdateArgs` | `ActivitySaved` | the entry replaces the old one |
| `activity_delete` | DELETE | `/activities/<id>` | write | | `ActivityDeleteArgs` | `ActivityDeleted` | |
| `asset_create` | POST | `/assets` | write | | `AssetCreateArgs` | `Asset` | a share or fund the owner has already is answered as it is; a fund's name and class come from AMFI's list |
| `asset_update` | PATCH | `/assets/<id>` | write | | `AssetUpdateArgs` | `Asset` | |
| `price_point_set` | POST | `/assets/<id>/prices` | write | | `PricePointSetArgs` | `PricePoint` | a manual value, a fund's NAV or a liability's balance |
| `loan_move` | POST | `/assets/<id>/tab` | write | | `LoanMoveArgs` | `Asset` | a loan on no tab (made in v0.5.0) joins one |
| `mf_search` | GET | `/mf/search` | read | `q:str, limit:int` | `MfSearchArgs` | `MfSearch` | |
| `account_create` | POST | `/accounts` | write | | `AccountCreateArgs` | `Account` | |
| `account_update` | PATCH | `/accounts/<id>` | write | | `AccountUpdateArgs` | `Account` | |
| `member_create` | POST | `/members` | write | | `MemberCreateArgs` | `Member` | |
| `member_update` | PATCH | `/members/<id>` | write | | `MemberUpdateArgs` | `Member` | |
| `import_preview` | POST | `/tabs/<id>/imports` | import | | `ImportPreviewArgs` | `ImportPreview` | upload |
| `import_commit` | POST | `/imports/<id>/commit` | write | | `ImportCommitArgs` | `ImportCommitted` | |
| `import_discard` | DELETE | `/imports/<id>` | write | | `ImportDiscardArgs` | `ImportDiscarded` | drops a preview or undoes an import |
| `export_csv` | GET | `/tabs/<id>/export.csv` | read | `view:str` | `ExportArgs` | `ExportFile` | download; `view` from P7 X1 |
| `performance` | GET | `/tabs/<id>/performance` | read | | `Targets` | `PerformanceReport` | |
| `layout_get` | GET | `/tabs/<id>/layout` | read | | `Targets` | `LayoutState` | |
| `layout_set` | PUT | `/tabs/<id>/layout` | write | | `LayoutSetArgs` | `LayoutState` | `spec: null` resets |
| `view_list` | GET | `/tabs/<id>/views` | read | | `Targets` | `ViewList` | |
| `view_create` | POST | `/tabs/<id>/views` | write | | `ViewCreateArgs` | `SavedView` | |
| `view_update` | PATCH | `/views/<id>` | write | | `ViewUpdateArgs` | `SavedView` | |
| `view_delete` | DELETE | `/views/<id>` | write | | `Targets & Versioned` | `Deleted` | |
| `upstox_book` | GET | `/upstox` | upstox | `parts:strs, max_age:int` | `UpstoxBookArgs` | `UpstoxBook` | reads Upstox |
| `upstox_history` | GET | `/upstox/history` | upstox | `limit:int` | `UpstoxHistoryArgs` | `UpstoxHistory` | |
| `upstox_allocation` | GET | `/upstox/allocation` | upstox | `max_age:int` | `UpstoxAllocationArgs` | `UpstoxAllocation` | owner only; holdings from the reader's memory |
| `upstox_performance` | GET | `/upstox/performance` | upstox | | `NoArgs` | `UpstoxPerformance` | owner only; money from the trade history, value from the closing records |
| `upstox_classify` | PUT | `/upstox/classes` | write | | `UpstoxClassifyArgs` | `Asset` | owner only; sets the class and sector of one holding on the listed asset it matches (by ISIN, then instrument key), made on no tab when there is none; nothing goes to Upstox |
| `networth` | GET | `/networth` | upstox | `max_age:int` | `NetWorthArgs` | `NetWorthReport` | owner only: the household's net worth, its parts and the line over time (M7.41) |
| `networth_close` | GET | `/networth/close` | read | `member:str` | `NetWorthCloseArgs` | `NetWorthClose` | owner only: the family's figure at the newest full close; with `member`, which parts that family member sees already |
| `report_years` | GET | `/reports/years` | upstox | | `NoArgs` | `ReportYears` | |
| `report_trades` | GET | `/reports/trades` | upstox | `fy:int, segment:str, force:bool` | `ReportArgs` | `TradesReport` | reads Upstox, cached per year |
| `report_pnl` | GET | `/reports/pnl` | upstox | `fy:int, segment:str, force:bool` | `ReportArgs` | `PnlReport` | reads Upstox, cached per year |
| `shares_list` | GET | `/family/shares` | read | `tab_id:int, viewer:str` | `SharesListArgs` | `SharesList` | the Family page: the tab shares and every member's privacy floor |
| `share_set` | PUT | `/family/shares` | write | | `ShareSetArgs` | `TabShare` | a new share has no version; a change names its version |
| `share_remove` | DELETE | `/family/shares` | write | | `ShareRemoveArgs` | `ShareRemoved` | |
| `member_privacy_set` | PUT | `/family/privacy` | write | | `MemberPrivacySetArgs` | `MemberPrivacy` | a member's privacy floor (cross-design Y6) |
| `tax_get` | GET | `/tax` | read | `fy:int, member:int` | `TaxGetArgs` | `TaxPack` | P7 `tax`: the working paper of one year and taxpayer |
| `tax_inputs` | GET | `/tax/inputs` | read | `member:int` | `TaxInputsArgs` | `TaxInputs` | P7 `tax`: the owner's figures and how each account counts |
| `tax_input_set` | POST | `/tax/inputs` | write | | `TaxInputSetArgs` | `TaxInputSaved` | P7 `tax`: `kind` from a closed list; `dry_run` tells the effect first |
| `tax_input_delete` | DELETE | `/tax/inputs/<id>` | write | | `TaxInputDeleteArgs` | `Deleted` | P7 `tax` |
| `tax_csv` | GET | `/tax/export.csv` | read | `fy:int, member:int, schedule:str` | `TaxCsvArgs` | `ExportFile` | P7 `tax`, download |
| `report_csv` | GET | `/reports/export.csv` | read | `kind:str, fy:int, segment:str` | `ReportCsvArgs` | `ExportFile` | P7 `tax`, download: Upstox's rows as read |
| `ca_list` | GET | `/corporate-actions` | read | `scope:str, from:day, to:day, isin:str` | `CaListArgs` | `CaList` | P7 `insights` |
| `ca_decide` | POST | `/corporate-actions/<id>` | write | | `CaDecideArgs` | `CaDecisionRow` | P7 `insights`: nothing changes a lot without it |
| `ca_join` | POST | `/corporate-actions/<id>/join` | write | | `CaJoinArgs` | `CaJoinRow` | P7 `insights`: a share whose ISIN changed in a split joins its old purchases at Upstox, or is kept apart |
| `dividends` | GET | `/dividends` | read | `fy:int, member:int` | `DividendsArgs` | `DividendsReport` | P7 `insights` |
| `dividend_set` | POST | `/dividends/<id>` | write | | `DividendSetArgs` | `DividendLine` | P7 `insights` |
| `calendar` | GET | `/calendar` | read | `from:day, to:day` | `CalendarArgs` | `CalendarReport` | P7 `insights` |
| `risk` | GET | `/risk` | read | `tab:int` | `RiskArgs` | `RiskReport` | P7 `insights` |
| `settings_get` | GET | `/settings` | read | | `NoArgs` | `OwnerSettings` | P7 `insights` |
| `settings_set` | PUT | `/settings` | write | | `SettingsSetArgs` | `OwnerSettings` | P7 `insights` |
| `goals_list` | GET | `/goals` | read | | `NoArgs` | `GoalsList` | P7 `goals` |
| `goal_create` | POST | `/goals` | write | | `GoalCreateArgs` | `GoalsList` | P7 `goals` |
| `goal_update` | PATCH | `/goals/<id>` | write | | `GoalUpdateArgs` | `GoalsList` | P7 `goals` |
| `export_pdf` | GET | `/tabs/<id>/export.pdf` | read | `view:str` | `ExportArgs` | `ExportPdf` | P7 `goals`, download |
| `fo_get` | GET | `/tabs/<id>/fo` | read | | `Targets` | `FoBook` | owner only: the tab's futures and options |
| `fo_add` | POST | `/tabs/<id>/fo` | write | | `FoAddArgs` | `FoBook` | owner only; `request_id` |
| `fo_change` | PATCH | `/fo/<id>` | write | | `FoChangeArgs` | `FoBook` | owner only; the entry replaces the old one |
| `fo_delete` | DELETE | `/fo/<id>` | write | | `FoDeleteArgs` | `FoBook` | owner only |
| `fo_settle` | PUT | `/fo/contracts/<id>/settlement` | write | | `FoSettleArgs` | `FoContract` | owner only; the settlement of an expired contract, null takes it back |

The bridge builds all of these routes from one table (`OPS` in `kinds.py`), so a later op never
means editing it. An op the service does not have yet answers `not_ready` ("This part of the
portfolio is not ready yet."). A `dry_run` on `activity_create`, `activity_update` and
`tax_input_set` counts against the dry-run limiter, not the write limiter.

### Sentences said word for word

`WORDS` in `kinds.py` and `types.ts` holds the sentences the bridge, the service and the phone
say identically: the switched-off line, "not ready", "not answering", "Not confirmed: open the tab
to see whether it was saved.", the version-conflict line, the store failures, the draft-date rule,
the 50-tab limit, the 900 KB import limit. Anything that depends on a number or a name is built
where the number is known.

## What the shapes mean

`types.ts` is the single list of fields. These are the rules behind them.

### Versions and request ids

- A write that changes something existing sends the `version` it was shown. A **tab's version**
  moves with every change to the tab or its entries: an entry saved, edited or deleted, an import
  committed or undone, a rename. The layout, an asset, an account, a member and a saved view each
  have their own. A stale version answers `version_conflict` and writes nothing.
- Every create sends a `request_id` (a UUID). The service keeps it with the row, and a create
  sent again with the same id (the first answer was lost) returns the row already made, never a
  second one. An edit or a delete is protected by its version instead.
- The answer to a write carries the new version (`tab_version` for an entry).

### Fields by kind

An entry (`ActivityInput`) is a row of the ledger. `status` is `posted` or `draft`; a draft counts
nowhere, and a date after today can be saved only as a draft. Every kind takes `note`.
`amount_paise` is authoritative; when it is missing and `price_u` is given, the service uses
`round(qty_u x price_u / 10^8)`.

| kind | needs | may have | lots | money for returns |
|---|---|---|---|---|
| `BUY` | account, asset, date, quantity, amount | price, charges (and their breakdown) | a new lot: cost = amount + charges, dated the trade | in: amount + charges |
| `SELL` | account, asset, date, quantity, amount | price, charges | FIFO consumes lots; gain = (amount - charges) - FIFO cost | out: amount - charges |
| `RIGHTS` | as `BUY` | | a new lot, as a buy | in |
| `DIVIDEND` | account, asset, date, amount (gross) | TDS | none | out: the gross amount |
| `INTEREST` | account, date, amount (gross) | asset, TDS | none | out: the gross amount |
| `FEE` | account, date, amount | asset | none | a cost: neither in nor out, counted against the return |
| `TRANSFER` | asset, date, quantity, `account_id` (from; null is from outside), `to_account_id` (to; null is to outside), not both null | from outside: `amount_paise` (the lot's cost), `lot_date` (its first purchase), `value_paise`; to outside: `value_paise` | between accounts: lots move with cost and date; from outside: an opening lot; to outside: lots leave at cost, no gain | between accounts: none; from outside: in at the value; to outside: out at the value |
| `SPLIT` | asset, ex-date, `ratio_num`, `ratio_den` | account (null: every account holding it) | quantity x num / den; cost and date kept | none |
| `BONUS` | account, asset, date (allotment), quantity | | a new lot at nil cost dated the allotment | none |

"Each share becomes 5" is `ratio_num` 5, `ratio_den` 1; "1 for 10" is 1 and 10. An opening holding
is a transfer from outside dated its original purchase date, with the value equal to the cost. A
valuable or a loan is an asset of kind `manual` or `liability`; a liability's balance is a price
point, and it stays outside every return figure.

### Holding rows, lines and Today

A tab answers `rows`, one per asset. Each row has the asset, its price (`PriceInfo`), how fresh
the price is, and `lines`, one per account that holds it. Everything the phone needs to price a
line as ticks arrive is an integer on the line or the row.

For a listed line the service sends `qty_u` (now), `open_qty_u`, `in_today_paise`,
`out_today_paise` and `cost_paise`, and the row's `prev_close_u`.

- `open_qty_u` is the quantity at the open: after today's splits and bonuses (they take effect
  before trading, and the exchange's previous close is already adjusted for them), before today's
  trades.
- `in_today_paise` and `out_today_paise` are today's acquisitions and disposals at their gross
  trade amounts, charges left out. A transfer between two accounts of the tab counts on both
  sides at the previous close, so it nets to nothing in the tab and moves no gain between
  accounts. A transfer from or to outside counts at its `value_paise`. Dividends, interest and
  fees never count.
- The previous close is the latest official close before today. When the price on hand is from
  an earlier session (the market has not opened, or it is a holiday), the price is that close,
  and Today is only the effect of today's trades.

**Today** for a line is `value now - (open value + in - out)` in paise, where `value now` is
`round(qty_u x price_u / 10^8)` and `open value` is `round(open_qty_u x prev_close_u / 10^8)`.
Its percentage is Today over `open value + in`. A holding sold out today still counts in the
tab's Today (`closed_today_paise`) and is hidden from the list. Income and fees never count in
Today.

| `today_mode` | meaning | state of the figure |
|---|---|---|
| `ok` | a listed price, or a fund whose NAV is dated today | `ok`, or `unknown` when a price it needs is not known: "Today: not known yet", never 0 |
| `pending` | a mutual fund whose NAV is not dated today | `pending`: "NAV changes count when AMFI publishes them, around 9 PM." |
| `none` | a value kept by hand | `none` |

A tab's Today adds the rows that are `ok` and the holdings sold out today; `counted`, `unknown` and
`pending` say how many listed rows are in it and how many are left out. The rules in full are
under "Valuation and Today" below.

### Totals

- value = the sum of line values; **invested** = the sum of open lot cost (charges included);
  unrealised = value - invested. A holding with no price yet is counted at its cost, and
  `TabTotals.unpriced` says how many.
- **overall gain** = unrealised + realised + income - fees. Realised is the sum of sale gains,
  income the dividends and interest (gross), fees the standalone fees.
- **absolute return** = (value + money out - money in - fees) / (money in + fees), money in and out
  as the table above has them. Absent when nothing was put in.
- `TabTotals` holds these at the service's own prices; `TabFixed` holds the parts that do not move
  with a price, so the phone can recompute the rest from ticks.

### Closing auction

A stock that closes by auction (`cas`) stops continuous trading before the cash close. Every
listed row in `tab_get`, `summary` and `upstox_book` carries `cas` and three moments in epoch ms:
`auction_from` (continuous trading has ended), `auction_until` (the latest the auction's price may
come) and `auction_close` (when it is expected, for "price at about 15:30"), from
`sessions.auction_window` and `sessions.auction_close`. All three are null for a stock that does not
close by auction. The phone never computes sessions; its words are
`frontend/src/sudarshan/live/auction.ts`.

### The Upstox tab

`upstox_book` answers the parts asked for. Each part carries `state` (`ok`, `stale`,
`unavailable`), when it was read and a sentence when it is not fresh ("Upstox did not answer.
Figures from 10:41:05."). The phone starts from Upstox's own figures at the read and moves them
with ticks: value = quantity x tick; P&L = Upstox's P&L + quantity x (tick - the price at the
read); Today = quantity x (tick - Upstox's close). This is Upstox's convention, so the tab agrees
with the Upstox app; custom tabs use the exact rule above. The funds tree is data-driven (groups
of labelled lines). Funds are not read between 00:00 and 05:30 IST.

**The mutual funds held at Upstox** (D27, v0.31.0; `mutual_funds.py`, on the phone
`portfolio/upstox/MutualFunds.tsx`) are the part `mutual_funds` (`funds` is the money of the trading
account): `GET /v2/mf/holdings`, one row a fund and folio, with its ISIN when Upstox gives one, units,
buying price, the latest NAV with that NAV's own day, Upstox's P&L and what is pledged. What Upstox does
not say is null. The page reads them apart from the shares, so a slow or refused read holds nothing up:
no fund shows nothing, and a 401 or a 403 is a sentence in the funds' own section, asked again at the
times of a read refused alone. In the tab's total they are a line of their own with the NAV's day.

- **Which fund it is.** The ISIN; AMFI's list ties it to an own tab's fund (which carries a scheme code)
  and gives the class. Without an ISIN on either side only the whole name joins the two, but for case
  and spaces. A fund typed by hand under another name is counted apart, and the page says that it
  cannot tell.
- **Counted once.** A fund at Upstox and in an own tab of the same member is counted once, on the side
  that holds more units, in net worth (its line too) and in the Risk page's bars. That is the shares'
  rule with the other default: the Upstox account's shares cannot be entered in a tab, but funds could be
  and were, while SUDARSHAN did not read them. Where the tab's units are in another folio the owner turns
  "The funds in this tab are the ones at Upstox: count them once" off for it (the setting
  `upstox_other_fund_tabs`), and both are added.
- **Net worth** has them as the part `mf`, only while there are some. The closing record keeps them
  (`upstox_eod.mutual_funds`, schema step 9: no folio; empty text is "not read", `[]` is "none"). The line
  has a gap on a day they were not read. It begins with the first record that has them when that record
  held some, because what was held before is not known; when it held none, the days before stay.
- **Risk** has them in the bars and the overlap, from the newest closing record, at AMFI's NAV when that
  is newer. They are in none of the figures on daily values, and it says so.
- **The family** sees them where the Upstox tab is shared, by that tab's privacy, never a folio number.

### Other purposes: the family and the journal (ring prep, v0.10.0)

The listener opens four seal purposes (the screener's since GA8.3), told apart by which key opens the seal
(`sudarshan/vault/keys.py`); nothing here changes the owner's screens, and no caller of the other
two exists in this release. Each purpose has its own principal and its own list of ops
(`core/kinds.py`); an op not on its list answers 403 and is logged once a minute.

| purpose | principal | ops |
|---|---|---|
| owner (`PORTFOLIO_API_INFO`) | `owner` | the contract's ops, the four sharing ops among them (`shares_list`, `share_set`, `share_remove`, `member_privacy_set`) |
| family (`PORTFOLIO_FAMILY_API_INFO`) | `viewer:<member id>` | reads: `state`, `summary`, `tab_get`, `performance`, `upstox_book`, `upstox_history`, `shares_for_viewer` |
| journal (`PORTFOLIO_JOURNAL_API_INFO`) | `sudarshan-journal` | reads: `trades_day`, `order_history`, `historical_trades`, `pnl_report` (part `charges` also for some days: `from`, `to`, both inside the year), `positions`, `holdings`, `funds`, `benchmark_closes`, and `tax_pack` (`fy`, `member`: the owner's own working paper, as `tax_get` answers it, behind `SUDARSHAN_TAX`) |
| screener (`PORTFOLIO_SCREENER_API_INFO`, M9.13) | `sudarshan-screener` | `ex_dates` only, behind `SUDARSHAN_PORTFOLIO_INSIGHTS`: each share whose corporate actions were read cleanly in the last 15 days, with the kind and ex-date of its events from a week back to 400 days on (`corpactions.ex_dates`); public facts, no quantity, tab or decision |
| market alerts (`PORTFOLIO_ALERTS_API_INFO`, M10.2) | `sudarshan-alerts` | `splits` only, behind `SUDARSHAN_PORTFOLIO_INSIGHTS`: the splits and bonuses the nightly read keeps, from a year back to a month on, with the ex-date and the ratio as Upstox writes it (`ops/split_ops.py`), so a price alert set before one stops on that morning; public facts only |

* **Family scope** (`sharing.py`): built here, never taken from the caller. Tabs are the member's
  unexpired `tab_share` rows (the member's own row beats their role's) intersected with
  `args.tabs`; the mask is the stored floor from `member_privacy` union `args.mask` (a caller can
  only add) union the viewer mask when any shared tab is `restricted`. A member with no privacy
  row sees no figures. The Upstox book is read only for a member the Upstox tab is shared with
  and funds only while their `funds` category is shown (the funds share); otherwise "Not shared
  with you." The answer passes the mask once more on its way out.
* **One table of fields** (`sudarshan/family/privacy_fields.json`, `privacy.py`): `pnl`, `qty`,
  `funds`, `orders`. P&L is offered only with quantities; `value_paise` and `invested_paise`
  belong to `qty`. While P&L is hidden, the table's `cost` list goes with it whatever quantities
  say: every rupee figure and every price a P&L is worked out from beside a quantity (review H1).
  `serialize.VIEWER_MASK` is built from it.
  `fresh` (how old a holding's price is: a state and a sentence of dates and ages) is hidden by
  no category and is passed on with its sentence (`kept_whole`), because it carries no amount and
  an old number is never shown as current; a `fresh` of any other shape is looked inside like
  every other field.
* **Orders and trades** are two more parts of the Upstox reader (`UPSTOX_PARTS`); the owner's
  `upstox_book` reads the five of `UPSTOX_PAGE_PARTS` and the page shows neither.
* **Budget** (`budget.py`): a principal other than `owner` takes a token only while the API's
  30-minute bucket holds at least 100 and its minute bucket at least 10. The day's trades have a
  bucket (`day_trades`) apart from the trade history's (`trades`).
* **Start-up probe** (`probe.py`): one line in the journal with the HTTP status the Analytics Token
  got from retrieve-all, get-trades-for-day and order history. Read it with
  `journalctl -u sudarshan-portfolio | grep "Analytics Token probe"`. It is that line only: it
  never decides the token check below.
* **The token check** (`probe.py`, v0.16.0 review H1) is published in `/health` as
  `portfolio_state.analytics_token`: `state` (`ok`, `failed`, `unknown`), `at` (seconds) and
  `changed` when the token file is not the one that was read with. It is judged only from the
  reads the token is known to make, holdings and positions (`upstox.JUDGES`): `failed` when
  Upstox refused one of them (401), `ok` when it answered one. The Upstox tab, the family view and
  the closing record after each trading day read them anyway, so no call is made for it. An `ok`
  that lands after a `failed` of the same token file (the tab reads both at once) does not
  replace it; only a holdings read asked again does (v0.17.0 verification V3). Kept in
  `token-check` in the state folder. Never the token: the server's watch and the System page read
  this field.
* **When the token ends** (`probe.ends_of`, E96, v0.31.2) is published beside it as
  `portfolio_state.analytics_token_ends`: the instant the token on the server itself names (the
  `exp` of its middle part), in seconds, or `null` when the file is not there or the token names
  none. It is read from the file each time `/health` is asked, so a new token shows its own day
  at once; nothing else of the token is read out, kept or logged, and Upstox is asked nothing.
  The server's watch warns 14 days before that day and reminds once 3 days before.
* **Which reads a 401 pauses** (v0.17.0 verification V1) follows the read, until the token file
  changes. A 401 on holdings or positions pauses every read (the four parts, the day's orders and
  trades, the reports, corporate actions), in the words that say Upstox did not accept the token.
  A 401 on any other read pauses that read alone (`UpstoxReader.stopped`, one entry per API), in
  its own words ("Upstox did not let SUDARSHAN's read-only token read your funds; the rest of the
  Upstox tab is not affected."), which never say the token was refused: the closing record still
  gets its funds after the day's trades were refused. Corporate actions keep no pause of their
  own: a 401 there ends the night, as a 403 does. While Upstox refuses a token file at holdings
  or positions, a 401 on another read of that file is that refusal, and the tab's words are
  chosen once a refresh's answers are all in, so holdings, positions, MTF and funds say one thing
  whatever order Upstox answers in (v0.17.0 review M1).
* **A read refused alone is asked again** (v0.17.0 review M2), by whoever reads it next once its
  time has come (the tab, the journal, the closing record, a report's Read again), through the
  budget like any read: first at the token's retry time (`probe.next_try`: 15 minutes later in
  market hours), so a passing fault clears itself; once that try is refused too, at 08:00 on the
  next trading day (`probe.next_daily_try`), one call a day while the refusal is real. The first
  read sent then is the try (`UpstoxReader.sending`); a fault answer to it waits for the next
  retry time, and any 200 ends the pause (`answered`). Its words say when, with the day, so a
  kept report stays true: "... SUDARSHAN asks Upstox again after 08:00 on Tue 24 Nov."
* **Asked again** (v0.17.0 verification V2). While holdings and positions pause on a refused
  token, the job `token_retry` (`probe.retry_step`, checked every 30 s) lets one holdings read
  through (`UpstoxReader.ask_again`) 15 minutes after the last refusal or try when that falls in
  market hours (09:15 to 15:30 on a trading day, by the exchange's calendar), else at the first
  of a trading day's 08:00 (before the morning brief) or 15:45 (before the closing record) and
  the next session's start (v0.17.0 review L1), never sooner than 15 minutes after the last: at
  most 4 calls an hour, through the reader's budget and 429 pause. A refusal on a Friday at 15:40
  is asked again on Monday at 08:00. Its 200 ends every pause and tells the check `ok`, so the
  watch says the token is accepted again.
* **Schema step 4** adds `tab_share` and `member_privacy`.
* **Set from the owner's Family page** (v0.12.0). The four sharing ops are routes of the owner's
  bridge (`/sudarshan/portfolio/api/family/shares` and `/family/privacy`), sealed under the owner's
  purpose like every other route and never under the family's. The page writes a member's floor in
  the same action as the family service's own record of their privacy: what the edit hides is
  written to the floor first, what it shows is written to the floor last, after the family service
  confirmed its own write, so a half-done edit can only leave the member seeing less. "Every member"
  is a share for each role (`role:viewer`, `role:child`); a role share reaches a member once their
  floor names their role.
* **Schema step 9** (v0.31.0, D27) adds one column, `upstox_eod.mutual_funds`: the mutual funds held at
  Upstox in each closing record.
* **Schema step 6** (v0.26.0) adds `tax_etf`, the ETFs the owner tagged as equity ones; one new
  table, no row of any other touched.
* **Schema step 5** (phase P7, one step for the whole phase) adds `owner_setting`, the tax inputs
  (`tax_opening_lot`, `tax_fmv`, `tax_carry`, `tax_day_override`, `tax_trade_mark`), Upstox's
  corporate actions (`ca_event`, `ca_read`: public facts, no principal) with the owner's
  `ca_decision`, `dividend_line` and `goal`, and the column `account.tax_mode`, filled when it is
  made from each account's own kind (Upstox counts by its reports, every other account by its
  ledger) and never over a mode already there; an account made later counts by the same rule
  (`migrations.tax_mode_of`). The deploy's copy of `portfolio.db`, taken before the step runs, is
  the rollback.

### Phase P7: tax, insights and goals behind three switches

The money features of phase P7 (design p7) register their whole contract at once: every op above
marked P7, the journal purpose's `tax_pack`, the job `corporate_actions`, the closed lists
(`TAX_INPUT_KINDS`, `CARRY_BUCKETS`, `CA_KINDS`, `EXPORT_VIEWS`, `SWITCH_NAMES` and the rest) and
the answer shapes in `types.ts`. Each op answers "not ready" until its lane lands, so no later lane
edits `kinds.py`, `ops/__init__.py` or `timers.py`.

| switch (`.env`) | name | covers |
|---|---|---|
| `SUDARSHAN_TAX` | `tax` | `tax_get`, `tax_inputs`, `tax_input_set`, `tax_input_delete`, `tax_csv`, `report_csv`, `tax_pack` |
| `SUDARSHAN_PORTFOLIO_INSIGHTS` | `insights` | `ca_list`, `ca_decide`, `ca_join`, `dividends`, `dividend_set`, `calendar`, `risk`, `settings_get`, `settings_set`; the job `corporate_actions` |
| `SUDARSHAN_PORTFOLIO_GOALS` | `goals` | `goals_list`, `goal_create`, `goal_update`, `export_pdf` |

Each is off in code and set by the release that ships its part (`ops/deploy/openalgo-env.conf`).
v0.13.0 sets `SUDARSHAN_TAX` to on; the list names neither of the other two, so they stay off.
Off, its ops answer `not_ready` whatever their module does (`ops.switched`, put on at
registration), its jobs end at once (`timers.gate_switched`) and nothing is read from Upstox for
it. The owner's `state` answer carries `switches`, so the page offers a view only while its
switch is on.

**The watchlists' shares in the calendar** (GA8.1, P7 decision 15; `watchlists.py`). The night's
corporate-actions run first reads the shares on the owner's own watchlists through OpenAlgo's
sealed watchlists route (`op=own_members` under `WATCHLISTS_INTERNAL_INFO`, never the watchlists'
database; `SUDARSHAN_PORTFOLIO_OPENALGO_URL`, loopback only), keeps them as the `report_cache`
record of kind `watchlists` (no schema change), and reads their corporate actions after everything
the owner holds, has traded or keeps in a tab, inside the same 150 reads a night and the same
budget: a long watchlist takes longer to come round and never adds a read. `calendar` marks each
row `holding` and `watchlist` and leaves out a share that is neither any more; its `watchlists`
says when the lists were read, or why their shares are not shown (not read yet, Watchlists v2
switched off, a night that could not read them, which keeps the last shares). No family op reads
any of it.

**Futures and options in the owner's own tabs** (`fo.py`, `ops/fo_ops.py`; v0.26.0, schema step 7
`fo_contract` and `fo_entry`). A tab's ledger holds what is owned and never goes short, so F&O is
kept beside it: nothing of it is in the tab's value, allocation, return, export, the risk view or a
capital gain, and no family op reads it. The page shows it as a class of its own. A contract is an
exchange (NFO or BFO; commodity and currency contracts are refused, their money is not quantity
times price), an underlying, an expiry, a strike and a kind; its symbol is OpenAlgo's, made from
those, and today's list of contracts gives its lot size and the key the feed prices it by. A
contract no longer listed is entered with the lot size of the contract note and has no price. An
entry buys or sells whole lots; what it opens or closes is worked out by the tax core's own pairing
(`sudarshan.tax.business.pair`: first in, first out per account and contract, long and short), so
what the tab books is what the paper counts. After the expiry (from 15:30 of its last day) what is
still open waits for the settlement price the owner confirms: 0 for an option that expired
worthless, never assumed. For an option that is what one unit of the contract was worth, and a
price above half its strike is refused in words as a slip (the index's own level typed for a
26,000 call, v0.26.0 review); a true worth that large, the underlying half as far again above a
call's strike, cannot be entered yet. A settlement is the contract's, closes it in every tab and can be taken
back. In the tax paper the entries of an account that counts by its ledger are non-speculative
business income with their own charges; a contract still waiting is listed as unknown, an option
too, and `inputs.missing` names it. The feed follows the open contracts (`PriceBook.follow`) and the
closing record keeps each one's last price for when there is no tick.

**Risk with the Upstox account** (`ops/risk_ops.py`, `upstox_risk.py`; in it since v0.26.0).
`risk` answers one custom tab, the Upstox tab, or every custom tab and the Upstox account together
(no `tab`). Nothing is read from Upstox for it: the account's shares are those of its newest
closing record (each at a newer price when SUDARSHAN has one), its daily values are the records',
and the money between two of them is the share trades the report reader kept. It counts from the
first complete record, when what it held comes in as money, never as a gain. A day of a delivery
trade, a day past the last read of the trades and a day on which a bonus or a split has not
reached the account yet have no value of their own; without the trades read in full the account is
left out of the fall and the swings, and its shares stay in the bars. `upstox.words` says since
when it counts and what is left out and why; the emergency fund counts an Upstox holding of the
class cash and never the money in the trading account. F&O held at Upstox is in none
of it; the mutual funds there are in the bars alone (D27, "The Upstox tab" above).

**A share in an own tab and at Upstox is added** (v0.26.0 review). An own tab is another account:
nobody can enter the Upstox account's own units in one (`book.py` refuses its account), so 100 at
Upstox and 30 in a tab are 130, where the first build counted the larger side only. The report
names such shares tab by tab (`upstox.shared`: by ISIN, an old one included, in an account of the
same member; another member's demat is never the same units) with a sentence that says which way
they are counted, and the Risk page offers one choice for each of those tabs, off until the owner
turns it on: "This tab lists my Upstox shares too: count them once". It is the owner setting
`upstox_same_tabs` (tab ids, in `owner_setting`; no schema step), saved through `settings_set`
from the version the report carried. Only for a tab named there is a share counted once, on the
side that holds more units now, for the whole report, as before. A tab id that is gone counts for
nothing.

**The household's net worth** (M7.41, v0.28.0; `core/networth.py`, `networth.py`,
`ops/networth_ops.py`; on the phone `portfolio/networth/`). `networth` answers the parts, the page adds
them up for the family, one member or the owner alone, and again with every tick; both sides run
`tests/vectors/networth.json`. It is the owner's: neither op is a family op, and it waits for no switch.

| part | what it is worth | its time |
|---|---|---|
| Upstox shares | each holding as the Upstox tab values it, `quantity` x price (`upstox.held_qty_u`) | the read, then ticks |
| Mutual funds at Upstox, when there are any (D27) | units x the NAV Upstox gives, else AMFI's, else the cost | the NAV's day |
| Cash at Upstox | what is free, what is held as margin, and profit not settled yet (the table below) | the read |
| each own tab in use, a part for each member whose accounts it holds | the value the tab's page shows (a holding with no price at cost, and said) | ticks, the NAV's day, "as entered on" |
| less the loans of those tabs | the newest balance typed | "Balance from" |

- **Never twice.** A share at Upstox and in an own tab is added, because an own tab is another account;
  only in a tab named in `upstox_same_tabs` (the Risk page's own choice, offered here too) is it
  counted once, on the side that holds more, for the line's past days as well. What a pledge gives to
  trade with is not money: the shares are counted. A loan is subtracted once: for the member whose
  accounts its tab holds, for the owner when it holds none, and for the family only when it holds
  several members' ("Not one member's"). The same share or metal in two own tabs is counted in each,
  as two accounts, and the page says so in one sentence.
- **Shares still arriving (T1)** stand beside the quantity on the Holdings card and are in no value
  there, so they are in none here: one function, `upstox.held_qty_u`, for the tab's Allocation, the
  closing record its History shows and net worth, held to the phone's Holdings view by the vector `held`.
  The tab's Performance view and the Risk page add T1 to the quantity instead. Whether Upstox's
  `quantity` has those shares in it already is the owner's check on a day after buying (M7.1); one
  of the two rules is then changed.
- **A part that could not be read** is left out and named over the figure ("Without Upstox shares,
  which could not be read"), its amount reads "Not known", and today has no point on the line.
  Figures the reader kept count, with their sentence. A tab that cannot be worked out is one such
  part, whole: its loans are left out with it, never subtracted alone.
- **Not counted, and said on the page:** an archived tab with what it holds and owes, a loan on no tab,
  F&O kept in own tabs, open positions and MTF shares at Upstox. An option held overnight is the
  case to know: its premium has left the cash and its value is in neither.
- **The line** has a point for each trading day (400 at most) on which every part had its closing
  figure: the Upstox record's holdings and funds, and each asset's own close (`history`'s rules). Any
  other trading day is a gap. What only the owner prices (gold, a flat) is at its cost until the day of
  the first value he typed, as the figure of the moment has a holding without a price, and the line
  says so. A share or a fund added today with an old purchase date and no closes begins the line again
  from today: a market had a price for it on those days, and it is not known here.
- `networth_close` is the family's figure at the newest full close with its parts. It asks Upstox
  nothing; OpenAlgo passes it on to a member the owner switched the total on for
  (`sudarshan/family/README.md`). Asked with `member`, each part says whether that family member sees
  its worth already (`seen`, by `sharing.access_for`, the rule of their own requests): the Family page
  tells the owner what the total would give away beyond that.

**What "Cash at Upstox" is made of** (`core/networth.cash_of`), from `GET /v3/user/get-funds-and-margin`:

| on the Net worth page | the Upstox field | on the Funds view |
|---|---|---|
| Free | `available_to_trade.cash_available_to_trade.total` | "Cash available to trade" |
| held as margin | `margin_used.total` less `margin_used.loss.total` of the same group, never below 0 | "Margin used" less "Losses counted as margin" |
| profit not settled yet | `unavailable_to_trade.cash_unavailable_to_trade.unsettled_profit`, `todays_profit` and `previous_days` | "Unsettled profit, today" and "earlier days" |

Never in it: what a pledge gives (`pledge_available_to_trade`), and so not `available_to_trade.total`, which
has both. **Not confirmed on a live account yet.** The owner compares, once, on a day with a position
open, the three amounts under "Cash at Upstox" with the Funds screen of the Upstox app:

1. **Free** is the cash the app says can be traded with.
2. **Held as margin** is the margin the app shows as used, less the loss in it.
3. **Profit not settled yet** is the app's unsettled profit.
4. **Free is what is left after the margin**, or the margin would be counted twice. The Funds view here
   shows every line: opening balance + added today - withdrawn today + from stock sales - unpaid
   charges - margin used must come to "Cash available to trade". If it does only without taking the
   margin used off, `cash_of` must stop adding `held_paise`.

**The tax working paper** (`ops/tax_ops.py`, `tax_adapter.py`). `tax_get` is one taxpayer's
year (a member; none is the owner, the first member) among the three Upstox keeps; anything older
is refused with `tax_years`. The adapter turns the reader's cache, Upstox's P&L pairs, the custom
tabs' ledgers and the owner's inputs into the core's inputs, and the answer is the core's pack
(`sudarshan/tax/pack.py`) as it is: the one shape the phone and the journal read. A loss carried
from an earlier year comes from that year's own pack, worked out from the oldest year in reach,
and a loss the owner entered for a year wins over the computed one (shown beside it). An account
counts by its `tax_mode`; a ledger entry on the Upstox account is left out, so nothing counts
twice. The view starts no read of Upstox: what is not read in full is a line of
`inputs.missing`, and a read in flight for the year puts `tax_reading` first.

A bonus or a split changes the lots of its own account only (owner decision 10; the core's
`Action.account`): the corporate actions the owner accepted for Upstox (`corpactions`) reach the
Upstox account, one not decided yet is passed unaccepted (the core changes nothing and says so),
and a tab's SPLIT entry reaches that tab's accounts (all of the tab's accounts holding the share
when the entry names none). An Upstox pair lot sold after an accepted split, like a transfer in
after a tab's split, is put back into the units of its purchase day, so no split is applied twice.
The paper's `dividends` block is the year's dividend lines of the accounts that count
(`dividends.for_pack`), with the core's buyback receipt beside them and in the total.
Each sale in `capital_gains` (`schedule`, `needs_fmv`, `unknown_cost`, `exempt_buybacks`) carries
`name` beside its `isin`: the holding's own name (under each ISIN it has had), else the scrip name
of Upstox's trade history, else null. The tax core knows a share by its ISIN only.

**A share whose ISIN changed in a split** (v0.26.0; `joins.py`, schema step 8 `isin_join`). A split
gives a company's shares a new ISIN: Upstox keeps the purchases under the old one and lists the
sales under the new, so the old lots stay open and a sale of the new share has no purchase. `ca_list`
offers the two as one share (`joins`, state `offered`) only where a split Upstox lists explains it
and the account's records agree: the first nine characters of the ISIN the same (country, company,
kind of security), the old one last traded before the ex-date and held no more, the new one neither
held nor traded before it, and the units credited since equal to what one reading of the split makes
of the units held the day before (the closing record's, else the lots of the trade history; the
part of a share a company pays in cash left out). Two new ISINs at once, a share still held under
the old one, trades not read in full or a split the owner left out of his lots: no offer. `ca_join`
is his answer, `joined` or `left`, kept with a version and changed or taken back from it. Joining
confirms the split for the Upstox account too, in the reading the units prove, unless he had
confirmed it. The pair counts only while that split stands applied, since old purchases beside new
sales with no split between them would give every sale a wrong cost.

Joined, everything of the Upstox account from before the split counts under the new ISIN: trades,
purchases entered, Upstox's pairs, days of delivery, tenders and the 31 Jan 2018 price in the paper;
the lot check; the return of the account's shares. A bonus or a split Upstox lists under both ISINs
is one event (`core.corpactions.groups`), and a dividend is expected once, under the ISIN held that
day. The paper lists every sale under the new ISIN and says so where one was before the split, since
Upstox's own report has it under the old. An own tab needs no answer: its entries hang on the
asset, which follows the exchange's list to the new ISIN each morning (`resolver.reresolve`). Where
the owner has an asset for the share, joining puts the old ISIN on it as an alias, and taking the
answer back takes off only an alias that joining put there.

**Equity ETFs** (v0.26.0; `etfs.py`, schema step 6 `tax_etf`). Nothing in an ISIN tells an equity ETF
from a gold or liquid one, so an ETF's sale is listed and not computed until the owner tags that
ISIN "Equity ETF (taxed like shares)" (`tax_input_set` kind `equity_etf`, row `isin`). The tag is a
fact of the fund: it counts for every account and taxpayer and under each ISIN its holding has had.
The core then works it out as a share (`tax/classify.EQUITY_ETF`): 12 months, the share rates, the
31 Jan 2018 price, one yearly exemption with the shares, intraday first. The paper says how many
holdings were counted this way, for the CA to confirm (`equity_etfs` and a note), marks each sale
(`equity_etf`, a column in the CSV) and its lots join the lot check. An ETF whose name, symbol or
class says gold, silver, liquid, bond or overseas (`tax/classify.etf_kind`, `etfs.KIND_OF_CLASS`)
is never offered the tag and is refused with the reason; an ISIN neither the records nor today's
list of shares names is refused too. `tax_inputs` lists every ETF the records know (`etfs`), a
sale outside the paper says whether the tag may be offered (`etf`), and `upstox_allocation` carries
the choice on each ETF held while the tax paper is on.

`tax_input_set` keeps one input of a closed kind (`TAX_INPUT_KINDS`): a 31 Jan 2018 price (one
per share), a purchase from before the records (it wins over Upstox's pair for that share), a loss
brought forward (one per year, kind and source), a day of delivery, a buyback tender, an equity
ETF's tag, the readings of the open rules (`owner_setting` `tax:<member id>`, saved from the version
it was read at, 0 before the first save), or how an account counts (`account_mode`: row `member_id`,
`account_id`, `tax_mode` of `ledger` or `none`, saved from the account's version; the Upstox
account is refused, the change is logged by ids, and `tax_input_delete` refuses the kind). Every field is checked and refused in a sentence naming it; a new
row is made once per `request_id`; an existing one changes from its version. With `dry_run` it
writes nothing and answers `effect`, the year's headline figures that would change, as sentences.

`tax_csv` writes one schedule of that paper (`TAX_SCHEDULES`: every sale with its cost, expenses,
gain, term, rate and status, then the year's totals; business income by bucket and kind, with
charges, net, the turnover method, flags and what differs from Upstox; each set-off, carry and
lapse; dividends) under a first line naming सुदर्शन · SUDARSHAN, the year and the taxpayer, and
the working-paper sentence. `report_csv` writes Upstox's trades or P&L pairs of one year and
segment as the reader kept them (with the year's charges under the pairs), `_partial` in the name
when the read was not complete; a report not read yet is refused with a sentence. In both,
numbers are plain with their signs, text a spreadsheet would run as a formula gets an apostrophe
(`csvutil.guard`), and the file names are ASCII (`SUDARSHAN_Tax_FY2026-27_member1_losses.csv`,
`SUDARSHAN_Upstox_pnl_FY2026-27_FO.csv`).

A family member sees nothing of this phase: none of its ops is a family op (a test holds
`FAMILY_OPS` to that), and the mask table (version 3) hides its fields defensively anyway, its
rupee figures in `cost` too. A closed-world test walks every key of every answer a viewer can be
given and of every answer of the phase, in `types.ts` and in the service's real answers, and fails
on a key that no category or `cost` hides, that is not in `never_hidden` and that is not in its
reviewed list of structural keys: a new field cannot reach a viewer by being forgotten.

### Import and export

`import_preview` takes the file as UTF-8 text (`text`), at most 900,000 bytes and 5,000 rows;
the sheet checks both before it sends, and a bigger file is told in the `import_too_big` sentence
and never sent. An Excel workbook (v0.26.0) is not text: the bridge knows one by its first bytes
and passes it as base64 with `encoding: "base64"`, which seals to about 1.6 MB at the limit. If a
file under the limit still seals to more than 2 MiB (every field quoted and then some), the bridge
tells the same sentence. It stores the normalised rows, never
the file, and answers the counts, the problem rows first in words, and the tab version it saw.
`import_commit` writes them in one transaction if the tab version still matches. `import_discard`
drops a preview, or removes a committed import's rows if the tab stays valid (otherwise it is
refused and names the entry that depends on them). A row's duplicate key is the format's own id,
else a hash of its content plus its occurrence number in the file. `export_csv` writes the same
generic format, so that exporting a tab and importing the file into an empty tab of the same
portfolio gives the same entries, for every kind of holding a tab allows: a listed share is
written and read by its symbol, exchange and ISIN, and a holding with no symbol (gold, a plot, a
deposit, a fund kept without an ISIN) by its name.

A row's share is found by its symbol in the book, by its ISIN there, by its ISIN in today's list and by
its symbol there, in that order, and one the book does not have joins it (v0.30.0). A symbol whose
share has another company's ISIN than the row is passed over, in the book and in the list, and the row
is refused in those words when nothing else finds it: a symbol can pass to another company
(`_other_company` in `importer.py`; a split's new ISIN is the same company by `joins.alike`, two funds
are not told apart, because an ETF's ISIN goes with its fund house, and a cell that holds no ISIN, a
dash or a BSE code, says nothing).

**The kinds of file** (`IMPORT_FORMATS`; `imports/`): the generic columns (`generic.py`), the
Zerodha tradebook (`zerodha.py`), and since v0.26.0 the transactions a TradingView or a Trendlyne
portfolio exports (`exports.py`). Each is a CSV or an Excel workbook with the same columns.

**Excel** (`imports/xlsx.py`, the standard library only: no spreadsheet package is in the lock). The
first visible sheet with something in it is read into the same CSV text and goes through the same
reader; the answer says which sheet it was. Dates are written by the cell's number format, numbers
to the 15 digits Excel keeps, a formula by its last result. The file is bounded before it is
believed: parts are unpacked a piece at a time and given up past 24 MiB each or 32 MiB together, a
part that declares a document type or an entity is refused, a sheet has at most 5,020 rows and 100
columns, and no link is followed. An `.xls`, a workbook with a password and one that is not whole
are refused in words.

What is kept is counted as it is kept (v0.26.0 review): every cell of a sheet may point at one
long shared text, so the characters kept are added up cell by cell and the sheet is refused past
the 900,000 its CSV text may have (a 300 KB file of 150,000 such cells was 971 MB before the size
was looked at). Every other list made from a part has its own bound (500 sheets, 1,000 links,
70,000 styles, 200,000 shared texts of 8 MiB in all), a part that says it is over 24 MiB is not
opened, a part is given up past 2 million elements (6 million empty cells pack to 24 KB and took
25 seconds), and a cell's number over 1e30 is text, never worked out (`1e9999999` as a date took
minutes). Worst cases measured after the change: under 100 MB and about 5 seconds.

**Trendlyne and TradingView files.** Neither was checked against a real download: no file was at
hand, and their help pages could not be read when this was written. So the columns are matched
loosely (case, spaces, brackets and full stops ignored; the header may stand under up to 14 title
rows) against the spellings in `exports.py`. What was assumed, to check against the owner's first
real file:

- TradingView: `Symbol, Side, Qty, Fill Price, Commission, Closing Time`, symbols with the exchange in
  front (`NSE:RELIANCE`), `_` for `&` and `-`, cash rows as `$CASH`, days with the year first.
- Trendlyne: a name or NSE code, an ISIN where there is one, a transaction type, a date, a
  quantity, a price and charges, in any of the usual spellings.

**Which number is the day** (v0.26.0 review; both files). A day in numbers with the year last,
03/04/2026, may be the 3rd of April or the 4th of March, and neither site was seen writing one, so
it is never guessed: a Trendlyne file used to be read day first with no question. The file is
asked first: one date whose first number is over 12 settles every date of it as day first, one
whose second is as month first. A file with no such date is refused with both readings of its
first date, and the owner says which on the import sheet ("Dates in the file": Tell from the
file, Day first, Month first) and chooses the file again; that is `import_preview`'s optional
`date_order` (`dmy` or `mdy`), used only for such a file. What a file itself says goes before
what was chosen. A file with dates of both kinds is read date by date, and a date in it that
could be either day is that row's problem. A year-first date and one with the month in letters
need none of this. SUDARSHAN's own columns stay day first, as they are documented.

Only purchases and sales are taken; every other row is said in words. A file with no day or no price
is a list of holdings and is refused with where to find the transactions: a purchase is never dated
or priced for the owner. A column spelt another way is one more word in `exports.py`.

What the entries file does not bring back, because it holds entries and nothing else:

- **The holdings the owner named himself.** A listed share that the book does not have joins it as
  the file is looked at, by its ISIN and else by its symbol, on no portfolio until a row of it is
  added. A row naming neither is refused by name ("... is not in today's instrument list"). Into
  another portfolio (a new server, say), a holding the owner named himself must first be added to
  the list under the same name.
- **The values typed for a holding** (its price points) and **loans**. In the same portfolio they
  are still there, since a holding is shared by every tab; they are not in the file.
- **Drafts**, and the **breakdown of an entry's charges** (the total is written).
- **A name that could mean two things.** A holding is matched by its name only on a row with no
  exchange and no ISIN; a row that has either means a listed share. A holding named exactly like
  a listed symbol (one in the list, or one today's instrument list knows) is refused on such a
  row with a sentence; so is a name two of the owner's holdings share (a fund and a typed
  holding, or two funds). Rename one.

## Ledger, valuation, performance, allocation, imports

The ledger (`PA1`, `PA2`), the valuation (`PA3`), the performance figures (`PA4`) and the daily
history with its benchmarks (`PA5`) are written; allocation and the two file formats are written
with the PR that builds each (`PA6` to `PA8`).

### The ledger

A tab's ledger is its **posted entries replayed from the start**, never a running total
(`core/ledger.py`, `replay`). An edit, a delete or an addition is checked by replaying the tab with
the change, so the ledger can never disagree with the entries it is made of. Drafts count nowhere,
and `as_of` (a day) stops the replay there.

**FIFO is per account and asset within a tab.** A sale takes the lots of its own account first
bought first: by the day the lot was acquired, and for lots of one day in the order they were
made. A lot keeps its day when it moves (a transfer), so it counts as bought when it was
bought. A sale beyond what the account holds on that day is refused; it never goes short or
borrows from another account.

**The day has its own order**, not the order the owner typed. A sale typed before the purchase of
the same day is valid.

| group | entries | why |
|---|---|---|
| 0 | splits, bonus | the ex-date, before trading |
| 1 | purchases, rights, transfers in from outside | what was bought is there to sell |
| 2 | transfers between two accounts of the tab | moved shares can be sold in the new account the same day |
| 3 | sales, transfers out to outside | |
| 4 | dividends, interest, fees | they touch no lot |

Inside a group the entry's `seq` decides (an import keeps file order), then its `id`. Purchases,
rights, sales, dividends, interest and fees are handled in `core/ledger.py`; splits, bonus shares
and transfers in `core/ledger_actions.py`, which joins the same table of handlers.

**Numbers.**

- A purchase or rights lot costs `amount + charges`. The amount is what was typed; only when none
  was typed does it come from `round(qty_u x price_u / 10^8)`.
- A sale's gain is `amount - charges - cost of the lots it took`. A sale of part of a lot takes
  `round(remaining cost x part / remaining quantity)` paise of its cost, half away from zero, and
  taking a whole lot takes exactly what is left. Three sales of one unit from a 10,000 paise lot
  of three cost 3,333, 3,334 and 3,333, so a lot's cost is used up to the paisa and never lost or
  invented. Allocating from the original lot instead would give 3,333, 3,333 and 3,334.
- Income (dividend, interest) is counted **gross**; the TDS is shown beside it, not taken off.
  Fees are counted on their own. Neither changes a lot.
- Every figure is an integer. Rounding happens in exactly one function, `money.round_div`
  (half away from zero, so a loss mirrors a gain). Python's `round` and floats never touch a
  figure; a test compares the code with Decimal's `ROUND_HALF_UP` on thousands of numbers.
- Percentages are `money.pct(numerator, denominator)`: four decimals, half away from zero, a plain
  minus, never `-0.0000`, and `None` when there is nothing to divide by.

**Held more than a year** (`days.held_over_year`) means strictly after the first anniversary: a lot
bought 5 Jan 2024 is over a year old from 6 Jan 2025, and one bought on 29 Feb 2024 has its
anniversary on 28 Feb 2025. A figure for the screen, not tax advice. The financial year runs April
to March (`days.financial_year`).

**Splits.** `SPLIT` multiplies every lot of an asset by `ratio_num / ratio_den` (each share
becomes 5 is 5 over 1; one new share for every 10 old is 1 over 10). The lots keep their cost and
their day, so the cost of a unit changes and the cost of the holding does not, and a later sale
makes the gain it would have made had nothing happened to the shares. A split without an account
applies to every account of the tab that holds the asset that day, with one move for each, lowest
account first; with an account, to that account only. It is decided for every account before any
is changed, so an account that cannot take it refuses the split for all, and the lowest such
account is named. A split on an asset that nobody (or that account) holds that day is refused: "No
account holds RELIANCE on 12 Mar 2025, so a split cannot be saved. Check the date, or add the
missing purchase first." A split dated before the first purchase or after the last sale is almost
always a wrong date, and the sentence says to check the date first.

**What a split may leave.** The new quantity of a position must be exact and must fit the asset.
`replay(..., decimals={asset_id: places})` says how many decimals a quantity of each asset may
have (shares 0, fund units 4, grams 3); an asset left out is counted in whole units. A split that
would leave 1.5 shares is refused: "This split would leave 1.5 shares in Zerodha. Record the sale
of the fraction first, then the split." (the unit word is the asset's own: shares, units, grams).
A ratio that the total does not divide evenly (10 units by 1 over 3) is refused too, for any number
of decimals, because the ledger never invents the end of a repeating decimal. The lots themselves
may be fractions of a share when the total is whole: 5 + 5 shares consolidated 1 for 10 are two
lots of half a share, which together are one. They are rounded on the running total (the first
lot's share of the new total, then the first two lots', and so on) so that they always add up to
the new quantity: three lots of 1 share split 1 for 3 become 0.333333, 0.333334 and 0.333333, one
share together, where rounding each lot alone would make 0.999999. A split that would round a lot
to nothing (lots of a millionth of a unit) is refused with the same sentence, since a lot cannot
hold a cost and no quantity. Nothing re-checks the 100 crore unit limit of an entry after a split.

**Bonus shares.** `BONUS` adds a lot of `qty_u` at no cost, dated the allotment, to an account
that holds the asset that day, and is refused otherwise (same sentence as a split, "bonus"). A
bonus and a split dated the same day are applied in the order they were entered: a bonus entered
first is split with the rest, one entered after it is not. **Rights** are a purchase (`RIGHTS`): a
lot at the price paid, dated the day it was paid.

**Transfers** say which accounts they join. Between two accounts of the tab, the oldest lots move
with their cost and their acquisition day, in the account that receives them each lot queues by
that day (behind the lots it already has for the same day), so the units held over a year and the
order of a later sale are what they would have been had the shares always been there. Part of a
lot moves at `share_of_cost`, exactly as a sale takes it: moving 1 unit twice out of a 10,000 paise
lot of three costs 3,333 and then 3,334, and nothing is lost between the accounts. A transfer makes
no gain or loss and moves no money; its journal has two moves, one leaving and one reaching. *From
outside* (`to_account_id` only: the shares come from an account the tab does not track) opens one
lot at the cost entered, dated `lot_date` (the first purchase, if the owner knows it) or else the
transfer, so that it sorts with the other lots by the day it was really bought; `value_paise` is
what counts as money put in on that day (the value then) and defaults to the cost; the lot's cost
is always the cost entered. *To outside* (`account_id` only) takes the oldest lots out at their
cost with no gain or loss; `value_paise` says what counts as money taken out and defaults to the
cost.

**What a replay keeps.** `Ledger.positions` has one `Position` per (account, asset) with its lots,
its units and cost, and its realised gain, income and fees; an asset-less position holds an
account's own interest and fees. `Ledger.journal` has one `Move` per entry in the order applied: the
units and cost it added or took, the gain, the gross money, and for a sale the lots it used with
the cost given to each. Later numbers (Today, money put in, figures by financial year) are read
from the journal, so none of them needs a "today" argument inside the replay.

**Refusals are sentences for the owner.** `Refusal` carries `entry_id` (the entry that cannot
stand, `None` for one not saved yet), `reason` and `facts` (the numbers behind the sentence), and
its message is the sentence, for example "Zerodha holds 10 RELIANCE on 12 Mar 2025, so a sale of
12 cannot be saved. Add the missing purchase first." (`core/words.py`). `words.knock_on` says what
a delete, a change or an addition would break. An entry that is not well formed raises `BadEntry`
with a sentence that says what to fix ("A purchase needs a quantity."). Nothing in `core/` shows a
code, a class name or a field name to the owner.

**Vectors** (`tests/vectors/ledger.json`, `money.json`, `actions.json`): the design's F1 to F7,
C1 to C5 and its two dry-run sentences (D1, D2), plus cases for a half paisa of cost,
four-decimal fund units, a purchase and its sale on one day, drafts, `as_of`, income and fees,
FIFO by acquisition day and lots of one day; and for splits (lots that do not divide, a fraction,
every account or one, the day's order), bonus shares, rights and each way of transferring
(C1 to C9, TF1 to TF8). `make_pa1.py` and `make_pa2.py` next to them write the files, work every
number out with exact fractions and Decimal, and import nothing from `sudarshan`. A naive second implementation of the same rules
(`tests/portfolio_oracle.py`, plain dictionaries) is run on every vector and on hundreds of random
tabs and must agree with the engine to the paisa.

### Valuation and Today

Three small pieces, each pure. `daylines.lines_of(ledger, today, prev_close_u)` turns a ledger
replayed to `today` into the lines a screen prices. `valuation` turns lines and the price of the
moment into the figures of a holding (`row_figures`) and of the tab (`tab_totals`); the phone runs
the same sums as ticks arrive (`valuation.ts`) on the same vectors. `freshness` says how old a price
is (next section).

**A holding's figures.** Value is the sum of its line values, each rounded on its own; cost is the
sum of the lines' cost; unrealised is value less cost; the gain percentage is unrealised over cost,
absent when nothing was paid (bonus shares). A holding with **no price yet** is counted at its cost,
so that one missing price does not look like the loss of everything in it: it has no gain
percentage, its Today is `unknown`, and the tab's `unpriced` says how many there are. The screen
must say so ("2 holdings have no price yet and are counted at cost").

**Today for a line** is `value now - (open value + in - out)`. Each of the two values is rounded to
a whole paisa before they are subtracted, so Today is the difference of two figures on the screen
and not a rounded difference (one share at 0.0050 is worth a paisa at the open and, at 0.0149,
a paisa now: Today is 0, not the 0.99 of a paisa between the prices). It needs the previous
close only when units were held at the open, and the price only when units are held now: a share
bought today needs no previous close, a holding sold out today needs no price. A figure it needs
and does not have is `unknown`, never 0, and one line that cannot be worked out makes the whole
holding `unknown`. The percentage is Today over `open value + in`.

**Which close.** `previous_close_u` is the close Today is measured from. A price dated an earlier
day than today is itself the latest close (before the open, on a weekend or a holiday), so Today
is only the effect of today's trades; any other price is measured from the close it carries.
`today_mode` is `ok` for a listed stock, `ok` for a fund once a NAV dated today is in and `pending`
until then, and `none` for a value kept by hand and for a loan.

**The tab.** `tab_totals(rows, fixed)` adds the holdings held now (a row nobody holds is skipped, so
passing every row is harmless) and reads the rest from `Fixed`. Overall gain, absolute return and the
meaning of money in and out are as under "Totals". The tab's Today adds the rows that are `ok`
and **the holdings sold out today**, whose figure comes from `Fixed.closed_today_*` and is worked out
by `closed_today(rows)`: the sum of their Today and of their base, or `None` when one of them has
units at the open and no previous close, because a sum with a holding missing from it would be wrong
without saying so (the screen adds "not counting a holding sold today"). A fund still waiting for its
NAV is left out of it, as it is from the list. The tab's state is `ok` as soon as one row or a
closed holding is in the figure, else `unknown` when a row (or the closed figure) is not known,
else `pending`, else `none`; with nothing in the figure there is no number at all.

**Day lines.** The open is the quantity after today's splits and bonus shares and before today's
trades (the exchange's previous close is already adjusted for the split). Money in and out are
today's acquisitions and disposals at their gross trade amounts; shares brought in from or taken
out to outside count at the value entered; shares moved between two accounts count in one and out
of the other at the previous close, each side valued as a holding of that many shares would be, and
at nothing when the close is not known (that holding's Today is then unknown anyway). A position
that holds nothing and traded nothing today has no line. The units held more than a year are
counted as of today.

**What this does not model.**

- A day shares move between two accounts: the rupee Today is exact, but the percentage's base
  counts the moved shares once more (as money in on the receiving side), so the percentage is a
  little lower than the holding's own change that day.
- Today on the ex-date of a split or bonus takes the exchange's previous close to be adjusted. A
  price kept by hand does not know the split, so that one day's Today is wrong.
- Today uses the gross amount of a trade. Charges are in the cost and the gain, not in Today.

**Vectors** (`tests/vectors/valuation.json`, `daylines.json`): the design's VA3 to VA8 and cases
for every rule above (rounding line by line, the missing previous close or price, the fund that
waits, the value kept by hand, the sold-out holding with and without a close, the tab's states in
each order, the absolute return with fees, a loss, nothing put in), the close Today is measured from
and the replays R1 to R3 (the frames of a morning's ticks, as the phone repeats them); fourteen
ledgers turned into lines by hand in `daylines.json`. `make_pa3.py` writes them, works every number
out again with exact fractions and imports nothing from `sudarshan`. The tests run the engine on
every vector, run the generator's evaluator on thousands of random rows, and check identities
(a dearer price never lowers a value or a Today, the counts add up, no float is ever written);
`tests/portfolio_oracle.py` reads the lines from a naive replay on hundreds of random tabs.

### Freshness

Every price a holding is valued at carries the day it belongs to. `freshness.of_price` says
whether it is `fresh` or `old` and gives a sentence where a number alone would mislead. `today` is
the IST day now and `last_session_day` the latest trading day whose session has begun (the
Friday, before the market opens on a Monday); the service works out both, since `core/` knows
neither the clock nor the exchange's calendar.

| price | old when | words |
|---|---|---|
| a fund's NAV | more than 3 business days behind `last_session_day` (weekdays less the exchange's holidays) | "NAV of 22 Oct", and "; AMFI has not published a newer one." when old |
| a value kept by hand, a loan's balance | older than the tab's limit in days (30 unless the tab says; read as 7 to 365) | "Value from 12 Sep" or "Balance from 12 Sep", then "45 days old", "1 day old" or "today" |
| a listed price | its day is before `last_session_day` | none for a tick (the feed line speaks); "Last price 10:41:05 (quote)"; "Last price 15:29:58, 23 Oct (closing record)", ", taken late" when the service was down; "Close of 23 Oct"; "Price of 22 Oct; no newer price yet." |
| none yet | always | "No price yet" |

A "business day" needs the exchange's holiday list, which only the server has: the phone repeats
these rules on the same vectors (`freshness.ts`) for a value kept by hand and for a listed price,
and shows the server's answer for a fund's NAV. A day is written "27 Oct", with the year ("30 Dec 2025") when it is not the year of the day it is
compared with. The words say nothing about the feed ("Real-time" is for ticks arriving).
`days.business_days_between(start, end, holidays)` counts the weekdays after `start` up to and
including `end`, less the holidays that are weekdays in that range; `day_of_instant` and
`clock_of_instant` turn epoch milliseconds into the IST day and `HH:MM:SS` (the milliseconds are
dropped, not rounded). **Vectors** (`tests/vectors/freshness.json`): the design's FR1 to FR4, the
edge of every rule, the business days between two days with and without holidays, and the
instants around midnight, a leap day and the turn of a year.

### Performance

`core/performance.py` turns what moved in and out of a tab into the figures of the Performance
view: the money put in, the absolute return, the XIRR, the time-weighted return and the year's
figures. Money is paise and every percentage is text of four decimals (half away from zero); no
float is ever written. The one number that cannot be exact, a yearly rate found by solving an
equation, is found in `Decimal` to forty digits and shown to four.

**Money flows.** `flows_of(ledger)` reads them from the replayed ledger, one `Flow` for each day on
which any moved, oldest first (a day on which nothing moved has none):

| entry | in | out | fee |
|---|---|---|---|
| purchase, rights issue | amount + charges | | |
| sale | | amount - charges | |
| dividend, interest | | the gross amount (TDS is tax paid, not a loss) | |
| shares brought in from outside | the value entered, else the cost | | |
| shares taken out to outside | | the value entered, else the cost of the lots | |
| a fee on its own | | | the fee |
| a transfer between accounts, a split, bonus shares | nothing | nothing | nothing |

A sale whose charges are above its amount is a negative amount out (money in); nothing is clamped.
Charges on a trade are inside its flow and never fees. **Money put in** up to a day is
in + fees - out, **total gain** is the value less that, and the **absolute return** is the gain over
(in + fees): the figure of "Totals", worked out here from the flows. A tab that took out more than
it put in has a negative money put in. `summary(flows, value, day)` returns the money figures of
the `PerformanceReport` (those up to `xirr`) for a valuation day; a flow dated after it counts for
nothing.

**XIRR** is the yearly rate r at which the cash of each day, out less in and fees, with the value now
added on the valuation day, adds up to nothing when each amount is discounted by
(1 + r) ^ (days / 365): actual days over 365, as Excel counts. With q = (1 + r) ^ (-1 / 365) the sum
is a polynomial in q, so the solver (no package, no float) adds, multiplies and raises to whole
powers of the gaps between days in `Decimal`, which Horner's rule makes cheap (3,000 flows take a
third of a second). It walks outward from 0% on both sides together, in steps of a tenth of the log of
the rate over the span (growing 3% a step once past thirty-three), takes the first sign change on
each side and halves it to a bracket of 1e-17 of q. **When several rates fit, the one nearest zero on
the log scale wins**, a gain and a loss of the same size being equally near (+100% and -50%) and the
gain winning; cash that adds up to nothing has the rate 0 exactly.

- `shown` when the valuation day is at least 365 days after the first day with cash (a day whose
  purchases and sales cancel out starts nothing): 366 days of 1 Jan 2024 to 1 Jan 2025 and
  `1.1 ^ (365 / 366) - 1 = 9.9714%`.
- `later` before that: the view shows the absolute return and `from_day` with the sentence "XIRR
  appears after one year (from 1 May 2027)". The year is counted in days, so across a 29 February
  it arrives the day before the anniversary.
- `none` with "Return needs at least one purchase and a value." when no day pays or no day
  receives (only money in and nothing left; a value and no purchase), checked before the year so
  that a tab that lost everything is never promised a figure it will not get. A tab that sold
  everything still has an XIRR from its flows alone. `none` with "These purchases and sales do not
  give a single yearly return." when the cash changes sign but no rate fits (money in, money out at
  a profit, then in again and lost).

**TWR** multiplies the returns of the periods between complete days (a day with a closing value for
everything), each (value + out - fees) / (value before + in): money in works from the start of the
period and money out leaves at its end. A day that is not complete joins the next complete day's
period together with its money (Modified Dietz across the gap). A period with nothing at work is
skipped, and none loses more than everything in it, so a period that reaches nothing makes the
product nothing for good. The first period begins at the first complete day, or earlier when the
tab was known to be empty before the series (`opening_paise` 0, so that the first day's own return
counts). The product is exact (whole numbers, one division at the end) and the figure is labelled
"TWR since 3 Nov 2026"; it is annualised, as the same rate over 365 days, only when it spans more
than 365 days. With no period there is no figure, only "TWR needs closing prices for at least two
days."

**The year's figures.** `by_financial_year(ledger)` gives the realised gain, the gross income and the
fees of each financial year (April to March; 2026 is FY 2026-27) that has any, oldest first, and
`income_report(ledger, day)` the income of the financial year the day is in and of each of the
twelve months ending with its own, none shown as 0 and nothing after the day counted.

**What this does not model.**

- Cash that changes sign several times can have several rates; the one nearest zero is shown. Two
  rates closer together than one step of the walk are taken for none, and a rate beyond a loss of
  99.99999999% or a gain of ten billion times a year is not looked for.
- A dividend is its gross amount, whatever tax was withheld; charges on a trade are in its flow.
- The time-weighted return starts when every holding had a closing price; nothing before it is
  rebuilt.

**Vectors** (`tests/vectors/performance.json`): the design's X1 to X5, N1 and T1 to T5 and the edges
around them: the 365th day, a leap day, a round trip on the first day, a loss, a doubling, no gain
at all, fees, a flow after the day asked for, thirteen monthly purchases, rates beyond a hundred
thousand percent and a loss of nearly everything; rates of cash alone with two and three rates, a
tie, a rate too small to round and a day of one percent; the flows of sixteen small ledgers; the
periods of twenty-one daily series; the year's figures through 31 March and 1 April, a January
reading, the turn of a century and an income dated after the day asked for. Each case has its
derivation, and `make_pa4.py` finds every rate by another route than the code's (floats walked out
from 0%, halved, then polished with Newton's method on `Decimal` exponentials and checked by
substituting) and refuses to write a percentage that sits near a rounding tie. The tests also run
the code on random tabs and random cash against the flows read from the entries
(`portfolio_oracle.py`), a scan for every rate in floats and the periods multiplied as fractions,
and check what must hold whatever the numbers are: money put in is what the positions cost less
what was earned, scaling the money or moving the dates changes no rate, time read backwards
inverts it, and deposits in proportion change no time-weighted return.

### History and benchmarks

`core/history.py` draws what a tab was worth on each day, reads its time-weighted return from that
and compares its money with the same money put into an index. Nothing here is stored: it is worked
out on demand from the entries and the closing prices, so a back-dated entry corrects history
wherever there are prices.

**Prices.** `Quotes.of({"kind": ..., "prices": [[day, price_u], ...]})` holds one asset's closing
prices in any order (of two for one day the later wins). A price that is not above nothing is a gap
in the data and is left out, or the holding would show as lost on that day; a kind that holds no
value (a liability) is refused, because its price would be read by some other kind's rule.
`price_on(quotes, day, holidays)` says what a day may use:

| kind | the price of a day |
|---|---|
| listed | that very day's close and no other: no close that day, no price |
| mf | the newest NAV, if it is no more than 3 business days behind the day (weekends and the exchange's holidays do not age it) |
| manual | the newest value on or before the day, however old (the freshness note says how old) |

**The series.** `daily(ledger, quotes, last_day, holidays)` walks every calendar day from the first
day money moved to `last_day`, with the units each account held at the end of the day (the journal's
moves, so a split, a bonus and a transfer are in).

- A day is **complete** when every (account, asset) line held at its end has a price. Its value is
  the lines added up, each rounded half away from zero on its own (the module of "Valuation and
  Today" does the same, so the last day of a series is the number on the screen). A line sold out
  needs no price: a tab that sold everything is worth nothing on the days after, priced or not.
- `series` has a point (`day`, `value_paise`, `net_put_in_paise`) for each complete day and none for
  any other: a weekend with a listed share in it is not complete, and a day with an unpriced
  holding is a gap, never the holding at cost (the totals do that; a history that guessed would
  draw a false jump).
- `points` are what the time-weighted return reads: each complete day and each day money moved on,
  whether priced or not. A day that is not complete joins the next complete day's period together
  with its money (see "Performance").
- The series starts at the first complete day. When that is the first day with money, the tab was
  empty before it and its first day's own return counts (`opening_paise` 0). When it is later, the
  time-weighted return begins at that close and `words` says "Daily history from 3 Nov 2026, the first
  day every holding here had a closing price."; with no complete day yet it says "Daily history
  starts once every holding here has a closing price."
- Prices must be the closes as traded, not adjusted for splits: the quantity the ledger holds on a
  day is in that day's units, and a split is applied by the ledger itself.
- A loan is not subtracted: the series is the value of the holdings, as the Performance view is.

**The index.** `benchmark(name, flows, closes, valuation_day, now_u, span)` puts the same money into
NIFTY 50 or NIFTY 500. Each day's net money put in (in + fees - out) buys or sells units of the index
at its close on that day, or on the last day before it (money on a Saturday buys at Friday's close).
Units are kept exactly, as fractions. They are worth units x level now, rounded to a paisa: the
level is the last close on or before the valuation day, or `now_u` when given. The XIRR of the same
money with that value is the benchmark's, shown once a year has passed as for the tab itself. The
index's own return is close(end) / close(start) - 1 over the days the tab's time-weighted return
runs (`Daily.span()`). Both are price indices, so every figure carries "Dividends not included".

- Units that go below nothing (a withdrawal the index could not have paid) are kept, negative, and
  the figure is flagged with "The index could not have paid every withdrawal; the comparison is
  approximate."; units that dip and recover are flagged too, and units of exactly nothing are not.
- Money on a day before the index has any close has no honest comparison: no value, no rate,
  flagged, "NIFTY 50 prices start 3 Apr 2023; this comparison needs every entry after that."
- With no closes at all: "NIFTY 50 prices are not available yet; the comparison appears when they
  are."
- Money and closes dated after the valuation day are not seen. A close not above nothing is a gap.

`report(ledger, valuation_day, value_now_paise, quotes, closes, now_u, holidays)` is the whole
`PerformanceReport`: the money figures of "Performance", then `twr`, one `benchmarks` entry for each
index (always both, in the order of `BENCHMARKS`), `series`, `by_fy`, `income` and `series_words`,
in the order of `types.ts`.

**What this does not model.**

- Dividends: both indices are price indices, and the tab's own dividends are money out, so the
  comparison is of prices only (the label says so). A total-return index is not modelled.
- A holding's value on a day is its close of that day. Nothing intraday, and a stock that traded but
  has no close in the records leaves the day out instead of borrowing another day's.
- A fund whose NAV is more than 3 business days old, or an exchange holiday missing from the
  holiday list, leaves days out rather than guess; a NAV published late fills in its days when it
  arrives.
- For a tab that began empty, the time-weighted return counts its first day (money in from the
  start of the day, at the price paid); the index's return starts at that day's close, since the
  index units are bought at the close. The two begin at the same place and the index's move during
  the first day is not counted.
- The index return ends on the tab's last complete day, not on the day asked for, so that the two
  cover the same days; when today's close is missing for some holding, both end yesterday.

**Vectors** (`tests/vectors/history.json`): the prices of a day by kind (a share's own close, a NAV's
three business days with and without a holiday, holidays given in any order, a value kept by hand,
two prices for a day, prices of nothing and below nothing); sixteen small tabs day by day with the
days their time-weighted return runs over, among them the design's T4 from the entries up, a
back-dated entry whose prices start later, a fund over a weekend, a NAV too old, a holiday that
keeps one good, a split, a transfer between accounts, a sale of everything, a dividend on a day
without a price and each account's line rounded on its own; the design's B1 and B2 and the edges
around them (a Saturday, a fee, units that recover, a level now, a close of nothing, an index
whose prices start late or are missing, money after the valuation day, two closes for a day, the
later of them the lower); and three whole reports (a tab bought today among them). `make_pa5.py` replays the entries again for every single day, reads each price
list from the back, keeps the index units as fractions and finds a rate by walking out from zero,
and refuses to write a number it does not agree with. The tests also run the code on random tabs
with random prices against it and against `portfolio_oracle.py`, and check what must hold whatever
the numbers are: the last day of a series is what the valuation module adds up, its net money put
in is what the performance module counts, more prices only ever add days, an index fund bought at
the index's own close is worth what the same money in the index is worth (exactly, in whole units
at whole-rupee closes), and moving every date, scaling the money or reordering the lists changes no
figure.

### Allocation and filters

`core/allocation.py` says how a tab's value divides and `core/filters.py` which holdings a view
shows. Both are pure and read the same lines the holdings list is made of.

**Bars.** `allocate(by, holdings, accounts, members)` gives the bars of one kind and
`allocate_all(...)` all six (`ALLOCATION_BY`: class, sector, cap size, account, member, tag) in the
shape of `TabView.allocation`. `holdings` are `(Facts, Row)` pairs (`Holding.of(row_json)` makes
one from a `HoldingRow`), `accounts` map an account's id to `Owner(name, member_id)` and `members`
a member's id to a name.

- A line is worth what the holdings list says: its units at the price, each line rounded half away
  from zero on its own, or its cost while the holding has no price (`valuation.line_value`). So the
  bars of class, sector, cap size, account and member add up to the tab's value to the paisa, and a
  holding without a price does not make its class look empty. A line sold out is not counted.
- A share is the bar's value over the tab's value, rounded on its own to four decimals, half away
  from zero ("99.2188"), by `money.pct` as everywhere else. Shares are not adjusted to make a
  hundred (three equal thirds say 33.3333 three times); a tab worth nothing says "0.0000".
- A holding with several tags is in every tag's bar with all its value, so the tag bars add up to
  more than the tab; a tag written twice on one asset counts once. A holding with no sector, no cap
  size or no tag is in a bar of its own with the key `""` ("No sector set", "No cap size set", "No
  tag"), so that a tapped bar can always be matched to its holdings.
- `holdings` is how many different assets are in the bar: one share held in two accounts of one
  member is one holding in the class bar and in the member's bar, and one in each account's bar.
- Largest value first. Bars of equal value go by name and then by key (as text, so account 10
  comes before account 2), so the order never depends on the order the holdings arrived in.
- `mf_class(header)` gives a mutual fund the class its AMFI section header names: the words before
  the first dash inside the outermost brackets, compared without regard to case or spacing. "Equity
  Scheme" is MF equity, "Debt Scheme" MF debt and "Hybrid Scheme" MF hybrid. Anything else (a
  solution oriented scheme, an index fund, a bracket never closed, no brackets, no header) is MF
  other: a guess would put the fund in a bar it does not belong to, and the owner can set the class
  of any asset himself.

**Filters.** `Filters.of(raw)` reads the choices of a view: `accounts`, `classes`, `tags`, `held`
("over" or "under") and `as_of`. A key it does not know is dropped and a null is nothing. An account
is a whole number above nothing. A tag is 1 to 30 characters with no comma (a tab is asked for with
its tags in one comma-separated list), at most 10 different tags, compared exactly once the spaces
round them are trimmed. The day is a real day. The result is in one order whoever wrote it:
accounts sorted, classes in the order of the kinds, tags sorted. A value that cannot be used is
refused with `BadFilter`, whose message is the trader's sentence; the first thing wrong is the one
said, taking accounts, kinds, tags, held and the day in that order.

`select(filters, lines, positions, facts, today)` returns the lines that pass, by asset, with the
order of both kept. Choices of one kind are alternatives and different kinds all have to hold:
accounts 1 and 2, kind equity, tag income is the equity holdings tagged income in either account.
Nothing chosen is everything, and `facts` and `positions` are read only when a kind, a tag or the
lots are asked for.

- `held` works on the lots, not on the holding. "Over" keeps the units in lots bought more than a
  year before the day, with the cost of exactly those lots, and "under" the rest. A holding with
  some of each is in both views, in part, and the two together are the whole line. The first
  anniversary itself is not yet more than a year (`days.held_over_year`; 29 February becomes 28
  February): the rule of `over_year_qty_u` on a line. The day the lots are judged on is the
  filter's `as_of`, else today.
- A filtered line is the chosen lots and nothing else: its open is its units, nothing came in or
  went out today, and its over-year units are all its units for "over" and none for "under".
- A line with no lots (a position the replay does not have, or one sold out) is not in a lots view.
- `as_of` alone changes no line: the caller replays the entries up to that day and prices the lines
  at that day's closes.
- A selection with `today_off` set (lots, or a day gone by) says so, and its rows go out with
  `today_mode` "none": Today is not worked out for lots or for a past day.

**What this does not model.** The sums beside the holdings (realised gain, income, fees, money in
and money out) belong to a tab and its accounts, not to a lot or a kind of asset, so what a
filtered view's totals say is for the tab service (`PB10`) to decide; this module filters lines.
The bars have no twin on the phone yet; the vectors are plain JSON, so one can be written to them.

**Vectors** (`tests/vectors/allocation.json`, `filters.json`): bars by every kind for equal thirds
and the 99.9999 they make, a tag shared by two holdings, one share in three accounts of two
members, a holding without a price, lines sold out, half a paisa on two lines, nothing held, a tab
worth nothing, a share exactly between two numbers (1 of 128), equal values ordered by name and
then by key, the three cap sizes, and bars whose names order differently from their keys; fourteen
mutual fund headers; a filter read into one order with its unknown keys, ten tags and capitals, and
sixteen refusals; and the filters applied to six lines in two accounts (alternatives, the lot
exactly a year old, the leap day on the days it turns, a day given against the day the lots are
judged on, a line without lots, line order). `make_pa6.py` builds the bars from scratch for each
kind and orders them by three stable passes, applies the filters one kind at a time and works out
each lot's anniversary again, and refuses to write a number it does not agree with. The tests also
run the code on random tabs replayed from random entries against it and against
`portfolio_oracle.py`, and check what must hold whatever the numbers are: the bars of five kinds add
up to the tab's value, a share is the exact rounding of its bar, the lots over a year and under it
are the whole line, a choice of one kind only adds lines and a choice of another kind only takes
them away, and moving or repeating the holdings changes no bar.

### Imports

Written with `PA7` and `PA8`.

## Storage

Written with `PB1`: `portfolio.db` under `/var/lib/sudarshan-portfolio`, numbered migrations,
`python -m sudarshan.portfolio.migrate --status`, the single writer, versions.

## The service

Written with `PB3`: the unit, its settings, the port, `/health`, the jobs.

## Tests

`uv run pytest sudarshan/portfolio/tests` (nice it on the shared box). Golden vectors are JSON in
`tests/vectors/`, written by the `make_*.py` generators beside them, which import nothing from
`sudarshan` and are the only place a number changes; each case carries the derivation that
explains its expected value. `valuation.json` and `freshness.json` are also read by the
phone's tests, so the two languages cannot drift. Fixtures are typed from documented field lists
and are synthetic: nothing is ever captured from an account.

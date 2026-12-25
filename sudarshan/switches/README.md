# sudarshan/switches: features on and off from the phone (D25)

Many SUDARSHAN features ship switched off and wait for one line in a settings file on the server.
Those files are root's, so each line needed a laptop, an SSH session and `sudo`. This folder lets
the owner turn the features that only read or only tell on and off from his phone: Menu, Features
(`/system/switches`), one card per feature.

The web app does not get root for this. It leaves a note that names one switch and says on or off.
A small program of root's own, which the owner installs once, reads the note, compares it with a
list of its own, and does that one thing or nothing. Until the owner has installed it, the page
shows the switches, says "This server cannot change settings from the phone yet" and gives the
steps; nothing else is different.

## What a stolen or borrowed phone could do with this page

Very little. This table is the reason the design is the way it is.

| somebody with the owner's signed-in phone tries to | what happens |
|---|---|
| look | They see which features are on. The app shows that anyway. |
| change a switch | The account password is asked for, every time; it is not remembered from the change before. A code from the authenticator app is not taken in its place: a signed-in browser can open the Profile page, which shows the key those codes are made from, so a code would prove nothing the session does not already have. Five tries a minute and twenty an hour, and each wrong one is in Login activity. |
| change one with the password as well | They can turn the features in "The list" below on or off, and nothing else. None of them can send, change or cancel an order, loosen a limit, turn off the kill switch, show or replace a key, change an address or run a command. |
| do it without being seen | Every change is told on Telegram by the server, also one that was put back. Order alerts, and these messages with them, are not on the list, so the page cannot silence what reports it. |
| do damage with what is on the list | At worst: market alerts or the screener stop until the owner turns them on again, the family view opens for the members the owner already invited, with what he already shares, or the app restarts in the evening. Twelve changes an hour at most, and in market hours nothing may be turned on and neither the app nor the price feed may be restarted. |
| use it as a way in | A request is a name and "on" or "off", both looked up in root's list. There is no box, no file, no address and no text that reaches a file or a command. |

The password is a hurdle; the list is the wall. The page is safe to have because of what root
accepts, not because of who is asking. And it adds nothing to what a signed-in phone can do
already: the app itself places orders. A lost phone is handled as before, by signing out every
device (`sudarshan/README.md`, "Signing out every device, and a lost phone").

## What if the web app itself is taken over

The note is not trusted. Every program that runs as the app's account (`sudarshan`) could write one
without the page, the password or the session, so root treats each as if a stranger wrote it.
Signing the note would not change that: any key the app could sign with, everything running as the
same account could read. What protects the server is that the note can say so little:

- it is one small file with five fixed fields; anything longer, longer-named, repeated, half
  written or with a character out of place is refused and removed;
- the switch's name and its value must be in the list inside root's own program
  (`/usr/local/sbin/sudarshan-switches`), which the app's account cannot write. The app's copy of
  the list is only for its page;
- the setting's name, the file, the services and the health address all come from that list, never
  from the note. No shell is started, and nothing outside this server is called;
- a note is good for 90 seconds and once: an old one, or one seen before, is refused;
- a note the page could never have written (a switch or a value that is not on the list, a field too
  many) is told to the owner on Telegram, at most twice a day: something on the server is wrong;
- in the app's own folder root acts as the app's account, never as root (`sudarshan/README.md`, "What an
  install does as root"), so a planted link leads nowhere that account could not already go.

What such a taker-over gains from this program: the switches in the list, twelve times an hour. The
app's account could already change everything the app does with its own code and its own `.env`.

## How a change is made

```
phone: Features, a card, On or Off, the account password
  -> OpenAlgo (user sudarshan): session, owner, CSRF, password, the list, the hours, what is missing
       writes <app>/db/sudarshan-switches/request.json   (folder 700, file 600, complete or not there)
  -> sudarshan-switches.path (systemd) sees the file
  -> sudarshan-switches.service (root, runs once): judges the note by its own list
       keeps the settings file as it was, writes the one line, whole file at a time
       restarts the services the list names, waits until each answers and says the new state
       one that does not come up: the old line goes back and they restart again
       writes what came of it in /var/lib/sudarshan-switches/   (root's; the app may read it)
  -> the page reads it there, also after the app itself was restarted by the change
  -> sudarshan-alerts reads it there and tells the owner on Telegram
```

- **One at a time.** A second change is refused while one waits or runs, whichever phone it is from.
- **The answer survives a restart.** It is a file of root's, not something the app remembers. While
  the app is down the page says it is restarting and keeps asking.
- **A change cut off half way** (a power cut) is finished at the next start: if the services answer
  and say the new state it stands, otherwise the old line goes back. Either way it is told. A copy
  of a settings file that such a run left is removed at the next run.
- **Only its own line.** Each file is read again right before it is written, and the way back holds
  only the old line, so a setting OpenAlgo saves while a change runs is kept.
- **Not during an install or the nightly backup's upload**: it takes the deploy tool's own lock, so
  neither runs while the other does, and the server check stands aside as it does for an install.

## Market hours

From 09:00 to 15:45 on a trading day (the day files in `/etc/sudarshan` decide, as they do for
everything else; a special session's own window counts the same way):

- nothing may be turned **on**;
- a feature may be turned **off**, because switching off something that misbehaves must not wait,
  unless that would restart OpenAlgo itself or the price feed. With the app away for a minute
  nobody can place or cancel an order, and a restarted feed can meet Upstox's limit on
  connections, so those two wait until 15:45.

The page says all of this before it asks for the password. Root decides it again by itself.

## The list

`SWITCHES` in `root/helper.py`. Each is a feature that reads or tells; the values are on and off.

| on the page | setting | file | what restarts | needs first |
|---|---|---|---|---|
| Market alerts | `SUDARSHAN_MARKET_ALERTS` | `alerts.env` | the alerts service | |
| Screener | `SUDARSHAN_SCREENER` | `screener.env` | the screener | |
| Closing record | `SUDARSHAN_SCREENER_RECORD` | `screener.env` | the screener | |
| Analyze mode orders on Telegram | `SUDARSHAN_ORDER_ALERTS_SANDBOX` | `alerts.env` | the alerts service | |
| Phone notifications | `SUDARSHAN_PUSH` | `push.env` | the notification service | a release that has it |
| Watchlist sections and lists that follow | `SUDARSHAN_WATCHLISTS_V2` | OpenAlgo's `.env` | OpenAlgo | |
| Charts on every device | `SUDARSHAN_CHARTS_SYNC` | OpenAlgo's `.env` | OpenAlgo | |
| Journal and reports | `SUDARSHAN_JOURNAL` | OpenAlgo's `.env` | the journal | Portfolio on |
| Portfolio | `SUDARSHAN_PORTFOLIO` | OpenAlgo's `.env` | the portfolio | the read-only Upstox token |
| Tax view and actual charges | `SUDARSHAN_TAX` | OpenAlgo's `.env` | the portfolio, the journal | Portfolio on |
| Calendar, dividends and risk | `SUDARSHAN_PORTFOLIO_INSIGHTS` | OpenAlgo's `.env` | the portfolio | Portfolio on |
| Goals and exports | `SUDARSHAN_PORTFOLIO_GOALS` | OpenAlgo's `.env` | the portfolio | Portfolio on |
| TRINETRA view | `SUDARSHAN_SIGNALS` | OpenAlgo's `.env` | the TRINETRA reader, the journal | the letterbox's set-up |
| Family view | `SUDARSHAN_FAMILY` | `family.env` and `alerts.env` | the family view, the alerts service | the family set-up |
| Past candles from Upstox | `SUDARSHAN_FEED_REST` | `feed.env` | the price feed | the read-only Upstox token |

A switch whose service this release or this server does not have is not shown, or says so.

## Never on the list

Anything that can send, change or cancel an order, or that changes a guard: the risk guard's stage,
automation, Protect, every order placed together or kept by the server (`SUDARSHAN_LEGS_TOGETHER`,
`SUDARSHAN_LEFTOVER_CANCEL`, `SUDARSHAN_CONVERT_POSITION`, `SUDARSHAN_BRACKET`), Cancel all's wider
reach, a reversal sized from the fills, the scalping screens, and Live for any of them. Security
settings, keys and addresses. The AI assistant. Order alerts on Telegram. The page shows these with
their state and says they are changed on the server.

`tests/test_switches_list.py` reads every settings list a release ships and every stage in the
code, and fails when one of them is on the list, or is neither on the list nor named here as
changed on the server. Adding a switch is a change of `root/helper.py` that a reviewer reads.

## Installing it, once

Four lines in an SSH session on the server, from a laptop or a phone. The first three ask `sudo` for
your password on the server. The files come from GitHub at the release that is installed, never
from the app's own folder, which the app's account can change.

1. Fetch the three files into a folder only root can read:

   ```sh
   sudo bash -c 'set -e; . /etc/sudarshan/deploy.env; t="$(cat /var/lib/sudarshan/deployed_tag)"; u="https://raw.githubusercontent.com/${REPO#https://github.com/}/$t/sudarshan/switches/root"; install -d -m 700 /root/sudarshan-switches; cd /root/sudarshan-switches; for f in helper.py sudarshan-switches.service sudarshan-switches.path; do curl -fsSL "$u/$f" -o "$f"; done; echo "fetched the three files of $t"'
   ```

   You should see `fetched the three files of` and the release. To read what will run as root:
   `sudo less /root/sudarshan-switches/helper.py`.

2. Put them in their places:

   ```sh
   sudo bash -c 'set -e; cd /root/sudarshan-switches; install -m 755 -o root -g root helper.py /usr/local/sbin/sudarshan-switches; install -m 644 -o root -g root sudarshan-switches.service sudarshan-switches.path /etc/systemd/system/; systemctl daemon-reload; echo "in place"'
   ```

3. Start it, now and at every boot:

   ```sh
   sudo systemctl enable --now sudarshan-switches.path sudarshan-switches.service
   ```

4. Check it. This only reads and reports; it changes nothing:

   ```sh
   cd /opt/sudarshan/apps/openalgo && sudo -u sudarshan .venv/bin/python -m sudarshan.switches.check
   ```

   You should see `PASS` on every line. A `FAIL` line says what to do.

Then open Features on the phone and turn one small thing on, "Analyze mode orders on Telegram" for
example, and off again. Both come on Telegram within a minute or two.

**After a release.** The deploy tool brings the installed program to each release it installs, read
from GitHub at the release's tag as it reads itself, so a feature that a release adds to the list can be
switched on from the phone with no visit to the server. It never installs the program on a server
whose owner has not done the steps above, and it never touches the two unit files: when a release
changes those, the changelog says so and the steps are run again.

**Taking it out.** The page then says again that this server cannot change settings from the phone.
Every setting stays as it is.

```sh
sudo systemctl disable --now sudarshan-switches.path sudarshan-switches.service
sudo rm -f /etc/systemd/system/sudarshan-switches.path /etc/systemd/system/sudarshan-switches.service /usr/local/sbin/sudarshan-switches
sudo rm -rf /var/lib/sudarshan-switches && sudo systemctl daemon-reload
```

## Files

| path | what | who writes it |
|---|---|---|
| `root/helper.py` | the only code here that runs as root: the list, the judge, the change | this repository; installed as `/usr/local/sbin/sudarshan-switches` |
| `root/sudarshan-switches.path`, `.service` | the watcher and the program's unit. They are not in `sudarshan/ops/systemd`: the deploy tool installs nothing from there that runs as root | the owner, once |
| `catalogue.py`, `words.py` | what each switch does, needs and restarts, and every sentence, for the page and Telegram | this repository |
| `state.py`, `ask.py` | the app's side: what the files say now, and the note. The page asks the judge root asks, with the same code, so it does not offer what root would refuse | this repository |
| `steps.py`, `check.py` | the steps above for the page, and the report of step 4 | this repository |
| `blueprints/sudarshan_switches.py` | the page's two routes, and the password | this repository |
| `<app>/db/sudarshan-switches/request.json` | the note, for as long as it waits | the app |
| `/var/lib/sudarshan-switches/state.json` | which switches the installed program knows | root |
| `.../now.json` | the change that runs now, and its step | root |
| `.../results.json` | the last 30 answers | root |
| `.../events.jsonl` | the notices for Telegram, the newest 200 (`sudarshan/ops/events.py`) | root |
| `.../ledger.json`, `.../undo.json` | the notes seen, and the way back while a change runs (mode 600) | root |
| `.../before/` | each settings file as it was before its last change (folder 700, files 600: OpenAlgo's `.env` holds secrets) | root |

The state folder is root's, group `sudarshan`, mode 750. Nothing in it that the app can read holds
a secret.

## Tests

In `tests/`: `test_switches_judge.py` (the judge as a pure function, with a suite of hostile notes),
`test_switches_file.py` (the settings file's text), `test_switches_hours.py` (held to the calendar the
other services read), `test_switches_change.py` (a change, the way back, a cut-off one, two at once),
`test_switches_proof.py` (each service's real health document says its state where root looks for it),
`test_switches_state.py` (what the page shows, and that root answers the same), `test_switches_answers.py`
(the answers the page's own tests read are the server's), `test_switches_words.py` (every sentence),
`test_switches_list.py` (what may be on the list), `test_switches_unit.py` (the units, with
`systemd-analyze` where it is installed) and `test_switches_check.py`. The routes are in
`sudarshan/tests/test_switches_bridge.py`, and in `sudarshan/ops/tests/test_deploy_switches.py` the deploy
tool keeps the program at the release and never installs it by itself.

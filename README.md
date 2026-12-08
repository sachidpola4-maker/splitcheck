# SplitCheck

Split a restaurant bill with friends from your phones. One person enters the
bill (or scans the check), everyone else scans a QR code to join, ticks what
they ordered, and gets a payment request for their exact share.

This is a learning project. Payments are simulated: no real card is ever
charged, and a pretend card network approves or declines test numbers.

**Stack:** Python, FastAPI, SQLite, JavaScript, HTML, CSS, pytest

## Screenshots

| Claiming items | Paying requests |
| --- | --- |
| <img src="docs/claim-items.png" width="300" alt="Bill page on a phone: items with checkboxes, each person's share, and a QR code to invite friends"> | <img src="docs/pay-requests.png" width="300" alt="Locked bill on a phone: one person has paid and one has a Pay button"> |

## How it works

1. **Create a bill.** Type the items, tax, and tip. Or scan the QR code on a
   check and the items fill themselves in (try the sample check at
   `/demo/receipt`).
2. **Friends join.** The bill page shows a QR code. Friends scan it with their
   phone camera and land on the same bill.
3. **Claim items.** Everyone ticks what they had. Items ticked by several
   people are split between them. Items nobody ticks are shared by the table.
   Each phone updates live as others tick.
4. **Lock and request.** The host locks the bill. Shares are frozen and each
   person gets a payment request for their amount.
5. **Pay.** Each person pays their request. When the last one is paid, the
   bill is settled.

## Run it

```bash
pip install -r requirements.txt
python run.py
```

It prints two addresses. Open the "On your phone" one on your laptop too, so
the QR codes point at an address phones can reach. Phones must be on the same
wifi.

Test cards:

| Number | Result |
| --- | --- |
| 4242 4242 4242 4242 | approved |
| 5555 5555 5555 4444 | approved |
| 4000 0000 0000 0002 | declined |

Run the tests:

```bash
python -m pytest
```

## How it is put together

```
app/split.py      the math: who owes what, to the cent (no database)
app/cards.py      card number check and the pretend card network
app/db.py         SQLite tables
app/main.py       API routes, bill states, QR codes
static/           pages: index (new bill), bill (join/claim/pay), receipt (demo)
tests/            41 tests
```

A good order to read the code: `split.py`, `tests/test_split.py`, `db.py`,
`main.py`, then `static/bill.js`.

## Design decisions

**Shares always add up to exactly the bill.** $10.00 split three ways is
333.33 cents each, so someone has to take the extra cent. All money is
integer cents, and `split.py` hands out leftover cents by fixed rules: even
splits give them to the first people in sorted order, and tax and tip use the
largest remainder method (everyone gets their share rounded down, then the
spare cents go to whoever was rounded down the most). A test builds 500
random bills and checks that the shares sum to the total every time. The lock
step checks it once more before creating any payment request.

**A double tap can't charge twice.** Phones on restaurant wifi drop and
resend requests. Each payment attempt carries an `Idempotency-Key`. Paying
runs inside one `BEGIN IMMEDIATE` transaction, which takes SQLite's write
lock before reading the request's status, so two attempts can't both see
"unpaid". A retry with the same key gets the original answer back; a
different attempt on a paid request gets a 409. A test fires 8 payments at
one request from 8 threads and checks that exactly one succeeds.

**A bill is a small state machine.** `open` (people join and claim), `locked`
(shares frozen, requests sent), `settled` (all paid). Every change checks the
state first, so nobody can re-claim items after amounts have been requested.

**The database backs up the code.** A person can only have one payment
request per bill (`UNIQUE`), amounts must be positive (`CHECK`), and one name
can only join a bill once. If the app code had a bug, the database would
refuse the bad row.

**Card numbers are never stored.** Only the last four digits are kept. A test
reads the raw database file and checks the full number isn't in it.

**The check's QR code is just a link.** The receipt is packed into the URL
(`/?d=...`), so scanning it with any phone camera opens the new-bill page
with the items filled in. No app install and no camera permission needed. A
real restaurant integration would need the point-of-sale system to print
this code.

**Dollars are parsed without floats.** `19.99 * 100` is `1998.9999999999998`
in JavaScript, so `money.js` reads the digits as text and builds the cents
directly.

## What I would improve next

- Real payments through a payment provider's test mode instead of the
  pretend network.
- Replace polling with WebSockets so phones update instantly.
- Let the host fix a mistake after locking (unlock if nobody has paid yet).
- Read a paper receipt from a photo.
- Accounts, so a bill's host is the only one who can lock it.

## Note on tooling

Built with an AI-assisted workflow (Claude) for scaffolding and code review.

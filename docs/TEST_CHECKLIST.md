# KAT Market V12 — Neon Branch + Discord Test Checklist

Tick each box. Stop and report the exact error if any step fails.
Never test migrations on production first.

## Part 1 — Disposable Neon branch (database)

- [ ] Neon console → your project → Branches → Create branch
      (name it `kat-test-v12`, from production).
- [ ] Copy the branch connection string.
- [ ] Extract `KATMarket-complete-v12.zip` over `D:\KATMarket`
      (do NOT overwrite `.env`, `.env.neon`, `.venv`).

```bat
cd /d D:\KATMarket
.venv\Scripts\activate.bat
python -m pip install -r requirements.txt
python -m pip install pytest
copy .env.neon .env.neon.backup
```

- [ ] Edit `.env.neon`: set `DATABASE_URL` to the **branch**
      connection string.

```bat
python -m kat_market.database.migrate
```

- [ ] Output shows migrations `0001`–`0012` applied, no errors.

```bat
python -m kat_market.database.migrate
```

- [ ] Second run says already applied / up to date (idempotent).

```bat
set "KAT_TEST_DATABASE_URL=<same branch connection string>"
python -m pytest tests -q
```

- [ ] **41 passed** (any failure: copy the full output and send it).

## Part 2 — Start bot against the branch

```bat
python bot.py
```

- [ ] Bot comes online, no traceback in console.
- [ ] In Discord: `/ping` replies.
- [ ] `/market_setup` — set review + listings channels.
- [ ] `/market_staff_setup` — set your staff role.
- [ ] `/ops health` — database ok, storage ok.

## Part 3 — Marketplace (one listing per category)

For each: submit → public PENDING post (no private evidence) →
staff copy with evidence → Approve → public VERIFIED → seller DM.

- [ ] Cars: `/market` → Cars → Sell a Car (car + licence
      screenshots, owners ≥ 1). Licence must NOT appear publicly.
- [ ] Cars: reject a second car → public post removed, seller DM.
- [ ] Cars: Search finds the approved car; My Listings shows it.
- [ ] Cars: Edit Price → goes back to PENDING for re-review.
- [ ] Skins: sell → approve → search finds it.
- [ ] Houses & Apartments: type select → sell → approve.
- [ ] Businesses: sell (business + profit screenshots) → approve.
      Profit screenshots must NOT appear publicly.
- [ ] Other Items: sell a Jetpack → approve.
- [ ] Mark Sold on one listing → status SOLD, not "verified sale".
- [ ] Restart bot → staff Approve/Reject buttons still work
      (persistent views).
- [ ] Delete a staff review message → `/market_reconcile <id>`
      restores it without duplicates.

## Part 4 — Catalogue + Wishlist

- [ ] `/catalogue search` shows the car you listed.
- [ ] `/wishlist add` a car name with max price.
- [ ] Approve a matching car listing (different seller) →
      wishlist DM arrives once only.
- [ ] `/wishlist list`, `/wishlist renew`, `/wishlist remove`.

## Part 5 — Security Center

- [ ] `/security report` a test account with evidence screenshot.
- [ ] `/security scammers` does NOT show it (report ≠ guilt).
- [ ] `/security staff-decide` → Under Investigation → Confirmed.
- [ ] Now it appears in `/security scammers`, reporter hidden.
- [ ] `/security appeal` → staff overturn → removed from list.
- [ ] `/security research` by in-game ID; `/security intel`.

## Part 6 — Middleman

- [ ] `/middleman apply` (3 character screenshots + deposit proof).
- [ ] `/middleman staff-application` approve → `/middleman
      available true`.
- [ ] Second account: `/middleman request` → offer DM → I'm In.
- [ ] Private deal ticket channel created after assignment only.
- [ ] Buyer, seller, middleman, staff each `/middleman confirm`
      → deal COMPLETED.

## Part 7 — Coins + Events

- [ ] `/coins daily` → +100; again → blocked (already claimed).
- [ ] `/coins wallet` balance + history correct.
- [ ] `/coins transfer` small amount to another account.
- [ ] `/event host` giveaway tomorrow → staff approve →
      `/event list` shows it → `/event register` → register
      again blocked → `/event staff-winner` picks winner.

## Part 8 — Partner, Staff, AI, Support, WhatsApp

- [ ] `/kat-partner setup` in a test server (or same server test
      channel) → `/staff verify-partner` → `/kat-partner status`.
- [ ] `/staff analytics` numbers look sane.
- [ ] `/staff audit` shows recent actions.
- [ ] `/ask hello` → KAT AI replies (or honest not-configured
      message if no `KAT_AI_API_KEY` yet).
- [ ] `/support submit` → Report ID → staff update RESOLVED →
      DM arrives → `/support confirm worked:true` → CLOSED.
- [ ] `/whatsapp opt-in` saves preference (sending stays off
      until official credentials are configured).

## Part 9 — Go production (only if everything above passed)

```bat
copy .env.neon.backup .env.neon
python -m kat_market.database.migrate
python bot.py
```

- [ ] `/ops health` ok on production.
- [ ] Delete the temporary Neon branch.
- [ ] Announce to Server 2. 🎉

## Report back

Send: pytest result line, any failed checklist step number,
exact error text/screenshot, and which parts passed. Do not send
tokens, connection strings, or `.env` contents.

## V14 multi-server checks
- [ ] Migrate test branch (0014), restart bot, `/setup` in home server
- [ ] Invite bot to a second test server; owner gets setup DM
- [ ] `/setup` there with different channels/features; confirm ACTIVE
- [ ] Listing in server A not visible in server B search
- [ ] Disable EVENTS in B; `/events` blocked in B, works in A
- [ ] `/kat servers` works for owner, denied for server admin
- [ ] Suspend B via `/kat server-suspend`; A unaffected; reactivate

## V15 network checks
- [ ] Migrate 0015 on test branch, restart, `/network join` in A+B
- [ ] Global admin approves both; settings AUTO/AUTO both
- [ ] Approve car in A, seller `/network share` -> mirror in B
- [ ] I'm Interested from B -> seller DM; mark sold -> mirror SOLD

## V17 checks
- [ ] /shop shows 12 starter products with balance
- [ ] /shop-buy violet_theme -> confirm -> receipt
- [ ] /inventory-equip applies theme; /profile shows it
- [ ] /coins buy violet_theme no longer "not found"

## V25 interaction reliability (live Discord)

- [ ] `/home` and `/daily` respond (no "interaction failed" / 10062
      in console); repeat `/daily` shows already-claimed.
- [ ] `/setup` wizard buttons, `/shop` buy confirm, review
      Approve/Reject/View Evidence, and a modal upload all complete.
- [ ] `/ops health` shows interaction metrics; 10062 count stays 0
      during normal use.
- [ ] Restart bot; old market-panel/hub/review buttons still work.

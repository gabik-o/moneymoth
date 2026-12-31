# The plan file

One small JSON file per person. `examples/plan.json` in the repository is a full sample.

| Field | Meaning |
| --- | --- |
| `country`, `currency` | Home country and the currency reports use |
| `rates` | `{"USD": 1.43}` = home currency per 1 USD. Note the date in `rates_date` |
| `tone` | `gentle` or `roast` |
| `income_month`, `income_varies` | Take-home pay in a normal month |
| `weekly_limit`, `watch` | Day-to-day limit and up to three watched groups |
| `accounts` | id → `name`, `job`, `"count": false` to leave out, and `currency` when it differs from the home currency |
| `categories` | App category → MoneyMoth group, only where the default is wrong |
| `shops` | Shop → category, for shops already decided |
| `debts` | `name`, `balance`, `rate` in % (required), `min`, and `currency` if foreign. Add `"in_loans": true` when its payment already shows in the app's loan category |
| `private_shops` | Shops never to name on a wrapped page |
| `target_debt`, `debt_payment` | The one debt in focus, and the monthly total for all debts |
| `bills` | `name`, `amount`, `next` date, `every` (`week`, `2 weeks`, `month`, `quarter`, `year`, `once`), optional `until` and `currency` |
| `keep_in_account` | Cushion to leave in the bill-paying account |
| `events` | Life changes: `name`, `date`, `prepare_days`, `steps` with `do`, `by`, `done` |
| `last` | `week_end` of the last report, the last move, and whether it was done |

Groups: groceries, eating out, rides, gas and parking, shopping, fun, fitness, personal, cash, other (these make up the weekly limit); housing, utilities, car payment, insurance, loans, childcare; card interest, fees, taxes; travel, health, home, gifts, work, education (shown as one-offs); transfer, card payment, income.

## The week file

```json
{
  "week_start": "2027-01-17", "week_end": "2027-01-23",
  "cash": 2150, "sent": 0,
  "accounts": [{"name": "Everyday", "last_synced": "2027-01-23", "needs_reconnect": false}],
  "totals": {"Groceries": -92, "Restaurants & Bars": -64},
  "history": [{"week_start": "2027-01-10", "totals": {"Groceries": -110}}]
}
```

`cash` is the balance of the account bills come out of. Without it, the report never suggests sending spare money anywhere. `sent` is money sent to other people that week, which apps often hide as a transfer. Saved reports carry their own `totals`, so they can be reused as `history`.

## Where things live

- **Claude app:** the person's private dashboard page, which has its own storage. Plan in `state/plan`, reports in `weeks/<week_end>`.
- **Claude Code:** a folder they choose, such as `~/moneymoth/`.
- **Neither available:** give them the plan as a file to keep, and ask for it next time.

Never look for it in Claude's memory or past chats.

# The wrapped details file

One small JSON file per page. `examples/wrapped.json` in the repository is a full sample. Only `period` is required.

| Field | Meaning |
| --- | --- |
| `period` | `"2026-12"` makes a monthly wrapped, `"2026"` a yearly one |
| `through` | Last full day, only when the month or year isn't over yet |
| `name` | First name for the cover, only if they want it |
| `accounts` | `name`, `last_synced`, `needs_reconnect`, for the accounts that count |
| `gaps` | Known holes, in a few words: `"May is missing Maple Card"` |
| `previous` | `{"totals": {...}}` for the month or year before. Skipped when `through` is set |
| `have`, `owe` | Balances: `name`, `amount`, optional `before` (at the start of the period) and `currency` |
| `moments` | Up to five things the money bought: `date`, `title`, `text` |
| `lines` | Your own headline for a card, such as `{"shops": "They know your order"}` |

Cards: `cover`, `count`, `shops`, `cats`, `food`, `day`, `clock`, `flow`, `moves`, `interest`, `stand`, `moments`, `type`, `end`. A card with nothing to show is left out.

The share-safe page keeps only `cover`, `count`, `shops`, `food`, `clock`, `type` and `end`. It has shop names, counts and percentages, but no amounts, balances or account names. A line of yours with a number in it is dropped there.

`private_shops` in the plan lists shops that are never named on either page. Health and charity shops are never named.

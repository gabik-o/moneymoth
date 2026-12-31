# Monarch

Works in the US and Canada. Reading is the default; editing only works if the person allowed it when connecting.

## Cheapest calls

- **Week or month totals:** `GetCashFlow` with `group_by_entity: "category"` and `category_type: "expense"` for the exact dates. About 15 rows. Don't add `group_by_time`: Monarch weeks start on Monday, whatever dates you ask for.
- **Status and balances:** `GetAccounts` gives balance, last sync and `needs_reconnect` together.
- **Transactions:** only for tidying and wrapped, and only the dates you need. At most 100 come back at a time: keep the same dates and filters, and raise `offset` to `next_offset` until there is none. The script stops if a page is missing.
- Leave out uncounted accounts with `exclude_accounts`, using the exact account name.

## Traps

- **No currency support.** Monarch adds CAD and USD as if they were the same dollar. With both, treat its net worth and totals as wrong, and fetch each currency separately.
- **Card interest** often arrives as Interest, which Monarch counts as income, or as Financial Fees.
- **Money sent to people** (LemFi, Remitly, Wise, Interac, Zelle, Venmo) is filed as Transfer and vanishes from spending. Fetch the week's outgoing transfers with a search for those names, leave out moves to the person's own accounts, and put the total in `sent`.
- **Hidden accounts** can hold months that the visible copy is missing. Ask before unhiding.
- **New categories start as flexible.** A new fixed bill lands inside the Flex Budget until the person changes it to Fixed in Monarch. Until then, raise the Flex Budget by the same amount.
- **Budgets:** `SetBudgetAmount` changes one month unless `apply_to_future` is true. Leave it false when something is about to change.
- **Undo:** bulk changes return a `change_batch_id`. Keep them.

## Editing safely

`BulkRecategorizeTransactions` with `dry_run: true` first. Go ahead only when `would_affect_count` equals your own count.

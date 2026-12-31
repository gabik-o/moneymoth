#!/usr/bin/env python3
"""MoneyMoth engine. Standard library only, no network, never moves money.

Claude explains and decides; this file does every sum, so the same data
always gives the same answer.

  moth.py tidy   TXNS.json PLAN.json
  moth.py budget PLAN.json TOTALS.json [--months N]
  moth.py debt   PLAN.json [--pay N]
  moth.py week   PLAN.json WEEK.json --out REPORT.json
  moth.py wrapped PLAN.json DETAILS.json TXNS.json [TXNS.json ...] --out FULL.json [--safe-out SAFE.json]
  moth.py page   REPORT.json TEMPLATE.html --out PAGE.html
"""
import argparse
import calendar
import collections
import datetime as dt
import json
import re
import sys

# ---------------------------------------------------------------- categories
LIVING = ("groceries", "eating out", "rides", "gas and parking", "shopping",
          "fun", "fitness", "personal", "cash", "other")
FIXED = ("housing", "utilities", "car payment", "insurance", "loans", "childcare")
COSTS = ("card interest", "fees", "taxes")
ONE_OFF = ("travel", "health", "home", "gifts", "work", "education")
MOVES = ("transfer", "card payment", "income")

DEFAULT_BUCKETS = {
    "groceries": "groceries", "restaurants & bars": "eating out", "coffee shops": "eating out",
    "food & dining": "eating out", "fast food": "eating out",
    "taxi & ride shares": "rides", "public transit": "rides",
    "gas": "gas and parking", "parking & tolls": "gas and parking",
    "shopping": "shopping", "clothing": "shopping", "electronics": "shopping",
    "furniture & housewares": "shopping",
    "entertainment & recreation": "fun", "fun money": "fun", "subscriptions": "fun",
    "fitness": "fitness", "personal": "personal", "pets": "personal",
    "cash & atm": "cash", "miscellaneous": "other", "uncategorized": "other", "check": "other",
    "mortgage": "housing", "rent": "housing", "condo fees": "housing", "hoa": "housing",
    "garbage": "utilities", "water": "utilities", "gas & electric": "utilities",
    "internet & cable": "utilities", "phone": "utilities",
    "auto payment": "car payment", "insurance": "insurance",
    "loan repayment": "loans", "student loans": "loans", "child care": "childcare",
    "card interest": "card interest", "financial fees": "fees", "taxes": "taxes",
    "travel & vacation": "travel", "medical": "health", "dentist": "health",
    "home improvement": "home", "auto maintenance": "home", "gifts": "gifts", "charity": "gifts",
    "education": "education", "child activities": "education",
    "financial & legal services": "work",
    "transfer": "transfer", "balance adjustments": "transfer", "buy": "transfer", "sell": "transfer",
    "credit card payment": "card payment",
    "paychecks": "income", "business income": "income", "other income": "income",
    "interest": "income", "dividends & capital gains": "income",
}
INCOME_CATEGORIES = {c for c, b in DEFAULT_BUCKETS.items() if b == "income"}


class MothError(Exception):
    """A problem the person should hear about in plain words."""


def bucket(category, plan):
    """The person's own mapping wins over the default."""
    key = (category or "uncategorized").strip().lower()
    own = {k.lower(): v for k, v in plan.get("categories", {}).items()}
    if key in own:
        return own[key]
    return DEFAULT_BUCKETS.get(key, "work" if key.startswith(("business", "office", "postage", "advertis")) else "other")


def money(n):
    """1234.5 -> 1,235. Whole dollars, half rounds up like people expect."""
    n = float(n)
    return ("-" if n < 0 else "") + "{:,}".format(int(abs(n) + 0.5))


def day(s):
    return dt.date.fromisoformat(str(s)[:10])


def pretty(d):
    return f"{d:%b} {d.day}"


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError as e:
        raise MothError(f"{path} is not valid JSON: {e}")
    except OSError as e:
        raise MothError(f"Can't open {path}: {e.strerror}")


def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def convert(amount, currency, plan):
    """Never add dollars of two countries together. No rate means stop."""
    home = plan.get("currency", "USD")
    if not currency or currency == home:
        return amount
    rate = plan.get("rates", {}).get(currency)
    if not rate:
        raise MothError(f"There is {currency} money but no {currency} to {home} rate in the plan. Add one under 'rates'.")
    return amount * float(rate)


def rate_of(d):
    """A debt's yearly rate. Guessing 0 would hide a costly debt, so ask."""
    if d.get("rate") is None:
        raise MothError(f"{d['name']} needs an interest rate. It is on the statement.")
    return float(d["rate"])


def costly_debt(plan):
    return any(rate_of(d) >= 10 for d in plan.get("debts", []) if float(d["balance"]) > 0)


# --------------------------------------------------------------------- tidy
def unwrap(raw):
    """Connectors may put their answer inside {'result': '...'} as text."""
    while isinstance(raw, dict) and "transactions" not in raw and "result" in raw:
        raw = json.loads(raw["result"]) if isinstance(raw["result"], str) else raw["result"]
    return raw


def join_pages(pages):
    """Join pages of one search, drop overlaps, and stop if any are missing."""
    rows, expected = {}, 0
    for raw in map(unwrap, pages):
        if isinstance(raw, dict):
            expected = max(expected, int(raw.get("transaction_count") or 0))
        for t in transactions(raw):
            rows[t["id"]] = t
    if len(rows) < expected:
        raise MothError(f"Only {len(rows)} of {expected} transactions were loaded. Fetch the remaining pages first.")
    return list(rows.values())


def transactions(raw):
    """Accept a connector's answer ({'transactions': [...]}) or a plain list."""
    raw = unwrap(raw)
    rows = raw.get("transactions", []) if isinstance(raw, dict) else raw
    out = []
    for r in rows:
        out.append({
            "id": str(r["id"]), "date": str(r["date"])[:10], "amount": float(r["amount"]),
            "shop": (r.get("merchant") or r.get("shop") or "Unknown").strip(),
            "category": r.get("category") or "Uncategorized",
            "account": str(r.get("account_id") or r.get("account") or ""),
            "account_name": r.get("account") or "", "pending": bool(r.get("pending")),
            "currency": r.get("currency"),
        })
    return out


TRANSFER_WORDS = ("transfer", "payment", "xfer", "tfr")


def looks_moved(t, plan):
    """Does this row itself say it is a transfer or card payment?"""
    return bucket(t["category"], plan) in ("transfer", "card payment") or any(w in t["shop"].lower() for w in TRANSFER_WORDS)


def tidy(txns, plan):
    """Find likely mistakes. Suggests only; nothing is changed here."""
    accounts = plan.get("accounts", {})
    skip = {a for a, v in accounts.items() if not v.get("count", True)}
    cards = {a for a, v in accounts.items() if v.get("job") == "card"}
    known = {k.lower(): v for k, v in plan.get("shops", {}).items()}
    home = plan.get("currency", "USD")
    rows = [dict(t, currency=t["currency"] or accounts.get(t["account"], {}).get("currency") or home)
            for t in txns if t["account"] not in skip and not t["pending"]]
    found = collections.defaultdict(list)
    used = set()

    def item(t, to, why):
        return {"id": t["id"], "date": t["date"], "shop": t["shop"], "amount": t["amount"], "currency": t["currency"],
                "from": t["category"], "to": to, "why": why}

    def flag(kind, t, to, why):
        if t["id"] not in used:
            used.add(t["id"])
            found[kind].append(item(t, to, why))

    # 1. money between the person's own accounts. The same amount twice is not proof:
    # both rows must look like a transfer, otherwise it is only a question.
    by_size = collections.defaultdict(list)
    for t in rows:
        if t["amount"]:
            by_size[(t["currency"], round(abs(t["amount"]), 2))].append(t)
    asked = set()
    for sure in (True, False):
        for group in by_size.values():
            for o in (t for t in group if t["amount"] < 0):
                for i in (t for t in group if t["amount"] > 0):
                    if {o["id"], i["id"]} & (used | asked) or o["account"] == i["account"]:
                        continue
                    if abs((day(o["date"]) - day(i["date"])).days) > 3:
                        continue
                    if sure and looks_moved(o, plan) and looks_moved(i, plan):
                        to = "Credit Card Payment" if i["account"] in cards else "Transfer"
                        for t in (o, i):
                            if bucket(t["category"], plan) not in ("transfer", "card payment"):
                                flag("own_money", t, to, "Same amount left one of your accounts and reached another")
                        used.update((o["id"], i["id"]))
                    elif not sure:
                        # not added to used, so a clearer fix below can still apply
                        asked.update((o["id"], i["id"]))
                        why = f"The same amount arrived from {i['shop']} on {i['date']}. Did you move this between your own accounts?"
                        found["maybe_own_money"].append(dict(item(o, None, why), pair=i["id"]))

    for t in rows:
        shop, cat = t["shop"].lower(), t["category"].lower()
        # 2. a shop the person has already decided on
        if shop in known and known[shop].lower() != cat:
            flag("known_shop", t, known[shop], "You chose this for the shop before")
        # 3. card interest hiding as income or a bank fee
        elif t["account"] in cards and t["amount"] < 0 and cat in ("interest", "financial fees") and abs(t["amount"]) >= 20:
            flag("card_interest", t, "Card Interest", "A charge from the card itself, not a shop")
        # 4. spending filed as income
        elif t["amount"] < 0 and cat in INCOME_CATEGORIES:
            flag("not_income", t, None, "Money going out is filed as income")
        # 5. large one-off sitting in fees
        elif t["amount"] <= -500 and cat == "financial fees":
            flag("big_fee", t, None, "Too large to be a fee, so ask what it was")

    # 6. one shop, several categories
    cats = collections.defaultdict(collections.Counter)
    for t in rows:
        if t["amount"] < 0 and bucket(t["category"], plan) not in MOVES:
            cats[t["shop"]][t["category"]] += 1
    for t in rows:
        c = cats[t["shop"]]
        if t["id"] not in used and len(c) > 1 and sum(c.values()) >= 4 and t["category"] in c:
            top, n = c.most_common(1)[0]
            if t["category"] != top and n / sum(c.values()) >= 0.75:
                flag("mixed_shop", t, top, f"{n} of {sum(c.values())} from this shop are {top}")

    # 7. possible doubles: reported, never recategorized
    seen = {}
    for t in rows:
        k = (t["account"], t["shop"].lower(), t["amount"], t["date"])
        if k in seen and t["amount"] < 0:
            found["possible_double"].append(item(t, None, "Same shop, day and amount twice"))
        seen[k] = t

    # 8. shops to ask about once
    new = collections.defaultdict(lambda: [0, 0.0, collections.Counter()])
    for t in rows:
        if t["amount"] < 0 and t["shop"].lower() not in known and bucket(t["category"], plan) not in MOVES:
            n = new[t["shop"]]
            n[0] += 1
            n[1] += convert(-t["amount"], t["currency"], plan)
            n[2][t["category"]] += 1
    shops = [{"shop": s, "times": n, "total": round(a, 2), "now": c.most_common(1)[0][0]} for s, (n, a, c) in new.items()]
    shops.sort(key=lambda x: -x["total"])
    return {"checked": len(rows), "fixes": dict(found), "new_shops": shops}


# ------------------------------------------------------------------- budget
def group_totals(totals, plan):
    """{'Groceries': -22.59} -> {'groceries': 22.59}. Spending is positive."""
    out = collections.Counter()
    for cat, amount in totals.items():
        out[bucket(cat, plan)] += -float(amount)
    return {k: round(v, 2) for k, v in out.items()}


def budget(plan, totals, months=1):
    if months <= 0:
        raise MothError("Months must be more than zero.")
    g = {k: v / months for k, v in group_totals(totals, plan).items()}
    income = float(plan.get("income_month") or 0)
    if income <= 0:
        raise MothError("The plan needs income_month: a normal month's take-home pay.")
    minimums = sum(convert(float(d.get("min") or 0), d.get("currency"), plan) for d in plan.get("debts", []) if float(d["balance"]) > 0 and not d.get("in_loans"))
    needs = sum(g.get(b, 0) for b in FIXED) + g.get("groceries", 0) + g.get("gas and parking", 0) + minimums
    living = sum(g.get(b, 0) for b in LIVING)
    share = needs / income
    method = pick_method(share, plan)
    commitments = sum(g.get(b, 0) for b in FIXED + COSTS) + minimums
    one_offs = sum(g.get(b, 0) for b in ONE_OFF)
    room = income - commitments - one_offs
    return {
        "currency": plan.get("currency", "USD"), "income": round(income), "commitments": round(commitments),
        "one_offs": round(one_offs), "living_now": round(living), "left_now": round(room - living), "needs_share": round(share, 3), "method": method,
        "weekly_now": round(living * 12 / 52), "weekly_max": round(max(0, room) * 12 / 52),
        "by_group": {k: round(v) for k, v in sorted(g.items(), key=lambda x: -x[1]) if k not in MOVES and round(v)},
        "rung": rung(plan, income, commitments + one_offs + living, needs),
        "watch": [k for k, _ in sorted(((b, g.get(b, 0)) for b in LIVING if b not in ("other", "cash", "groceries")), key=lambda x: -x[1])[:3]],
    }


def pick_method(share, plan):
    costly = costly_debt(plan)
    if plan.get("method"):
        return plan["method"]
    if plan.get("income_varies"):
        return "zero-based"
    if share > 0.60:
        return "commitments first"
    if share > 0.50:
        return "60/30/10"
    return "50/30/20" if costly or plan.get("goals") else "pay yourself first"


def rung(plan, income, spending, essentials):
    cash = float(plan.get("cash") or 0)
    if plan.get("missed_bills") or spending > income:
        return {"n": 1, "name": "Stop the slide", "why": "More goes out than comes in" if spending > income else "A bill has been missed"}
    if cash < essentials * 14 / 30.4:
        return {"n": 2, "name": "Small cushion", "why": "Under two weeks of essentials in cash"}
    if costly_debt(plan):
        return {"n": 3, "name": "Clear costly debt", "why": "A debt charges 10% or more"}
    if cash < essentials * 3:
        return {"n": 4, "name": "Safety net", "why": "Under three months of essentials saved"}
    return {"n": 5, "name": "Grow", "why": "Everything below this is done"}


# --------------------------------------------------------------------- debt
def payoff(debts, pay, order):
    """Month by month. Every debt gets its minimum; the rest goes to one target."""
    left = {d["name"]: float(d["balance"]) for d in debts}
    rate = {d["name"]: float(d["rate"]) / 1200 for d in debts}
    least = {d["name"]: float(d.get("min") or 0) for d in debts}
    interest, cleared, month = 0.0, [], 0
    while any(v > 0.005 for v in left.values()):
        month += 1
        if month > 600:
            return None
        for n in left:
            i = left[n] * rate[n]
            left[n] += i
            interest += i
        budget_left = pay
        for n in left:
            p = min(left[n], least[n], budget_left)
            left[n] -= p
            budget_left -= p
        for n in order:
            p = min(left[n], budget_left)
            left[n] -= p
            budget_left -= p
        for n in order:
            if left[n] <= 0.005 and n not in [c["name"] for c in cleared]:
                cleared.append({"name": n, "month": month})
    return {"months": month, "interest": round(interest), "cleared": cleared}


def debt(plan, pay=None):
    debts = [dict(d) for d in plan.get("debts", []) if float(d["balance"]) > 0]
    if not debts:
        return {"debts": 0, "note": "Nothing owed"}
    for d in debts:
        d["rate"] = rate_of(d)
        d["balance"] = convert(float(d["balance"]), d.get("currency"), plan)
        d["min"] = convert(float(d.get("min") or 0), d.get("currency"), plan)
    floor = sum(d["min"] for d in debts)
    pay = float(pay or plan.get("debt_payment") or floor)
    if pay < floor - 0.005:
        raise MothError(f"${money(pay)} doesn't cover the minimum payments of ${money(floor)}.")
    small = [d["name"] for d in sorted(debts, key=lambda d: d["balance"])]
    high = [d["name"] for d in sorted(debts, key=lambda d: (-float(d["rate"]), d["balance"]))]
    a, b = payoff(debts, pay, small), payoff(debts, pay, high)
    if not a or not b:
        raise MothError(f"${money(pay)} a month never clears this. It has to be more than the interest.")
    extra = a["interest"] - b["interest"]
    # smallest first keeps people going, so use it unless it costs real money
    use_small = extra <= max(100, 0.05 * b["interest"])
    more = payoff(debts, pay + 100, small if use_small else high)
    return {"currency": plan.get("currency", "USD"), "pay": round(pay), "minimums": round(floor),
            "smallest_first": dict(a, order=small), "highest_rate_first": dict(b, order=high),
            "smallest_first_costs_extra": extra, "use": "smallest_first" if use_small else "highest_rate_first",
            "same_order": small == high,
            "with_100_more": {"months": more["months"], "interest": more["interest"]}}


# --------------------------------------------------------------------- week
MONTHS = {"month": 1, "monthly": 1, "quarter": 3, "quarterly": 3, "3 months": 3, "year": 12, "yearly": 12, "annual": 12, "annually": 12}
DAYS = {"week": 7, "weekly": 7, "2 weeks": 14, "biweekly": 14}


def due_dates(item, start, end):
    """Every date a repeating bill lands between start and end, both included."""
    d, every, out = day(item["next"]), str(item.get("every") or "month").strip().lower(), []
    if every != "once" and every not in MONTHS and every not in DAYS:
        raise MothError(f"{item.get('name', 'A bill')} repeats every '{item['every']}', which isn't known. Use week, 2 weeks, month, quarter, year or once.")
    until = day(item["until"]) if item.get("until") else None
    first = d.day
    guard = 0
    while d <= end and guard < 500:
        guard += 1
        if d >= start and not (until and d > until):
            out.append(d)
        if every == "once":
            break
        if every in DAYS:
            d += dt.timedelta(DAYS[every])
        else:
            y, m = divmod(d.year * 12 + d.month - 1 + MONTHS[every], 12)
            d = dt.date(y, m + 1, min(first, calendar.monthrange(y, m + 1)[1]))
    return out


LINES = {
    "gentle": {"under": "Nice work. You had room to spare.", "near": "Right on the line. That counts.",
               "over": "Over this week. Now you know where it went."},
    "roast": {"under": "The moth went hungry this week.", "near": "The moth is circling your wallet.",
              "over": "The moth has invited friends."},
}


def week(plan, data):
    start, end = day(data["week_start"]), day(data["week_end"])
    if (end - start).days != 6:
        raise MothError("A week report needs exactly seven days.")
    cur = plan.get("currency", "USD")
    limit = float(plan["weekly_limit"])
    now = group_totals(data["totals"], plan)
    history = sorted((h for h in data.get("history", []) if day(h["week_start"]) < start), key=lambda h: h["week_start"])[-4:]
    past = [group_totals(h["totals"], plan) for h in history]
    living = lambda g: round(sum(g.get(b, 0) for b in LIVING), 2)
    spent = living(now)
    # "last week" must be the week before. A run up to two days late still counts; older or overlapping weeks don't.
    before = [g for h, g in zip(history, past) if 7 <= (start - day(h["week_start"])).days <= 9]
    last = living(before[-1]) if before else None

    # what moved, against the person's own usual week
    usual = {b: sum(p.get(b, 0) for p in past) / len(past) for b in LIVING} if past else {}
    moves = sorted(({"name": b, "now": round(now.get(b, 0)), "usual": round(usual[b]), "change": round(now.get(b, 0)) - round(usual[b])}
                    for b in usual), key=lambda m: -abs(m["change"]))
    moves = [m for m in moves if abs(m["change"]) >= 5][:3]

    one_off = [{"name": b, "amount": round(now[b])} for b in ONE_OFF if round(now.get(b, 0)) > 0]
    # money sent to people hides as a transfer in most apps, so it is always shown
    sent = round(abs(float(data.get("sent") or 0)))
    stale = []
    for a in data.get("accounts", []):
        old = (end - day(a["last_synced"])).days if a.get("last_synced") else 99
        if a.get("needs_reconnect") or old > 3:
            stale.append({"name": a["name"], "last": pretty(day(a["last_synced"])) if a.get("last_synced") else "never"})

    # bills in the ten days after the report
    lo, hi = end + dt.timedelta(1), end + dt.timedelta(10)
    bills = sorted(({"name": b["name"], "amount": round(convert(float(b["amount"]), b.get("currency"), plan), 2), "date": d.isoformat()}
                    for b in plan.get("bills", []) for d in due_dates(b, lo, hi)), key=lambda b: (b["date"], -b["amount"]))
    due = round(sum(b["amount"] for b in bills), 2)
    cash = data.get("cash")
    keep = float(plan.get("keep_in_account", 0))

    # life changes: a move, a new job, a baby
    event = None
    for e in sorted(plan.get("events", []), key=lambda e: e["date"]):
        days = (day(e["date"]) - end).days
        todo = [s for s in e.get("steps", []) if not s.get("done")]
        if -90 <= days <= int(e.get("prepare_days", 60)) and todo:
            todo.sort(key=lambda s: s["by"])
            soon = [s for s in todo if day(s["by"]) <= end + dt.timedelta(14)]
            event = {"name": e["name"], "days": days, "date": pretty(day(e["date"])),
                     "next": [{"do": s["do"], "by": pretty(day(s["by"])), "late": day(s["by"]) < lo} for s in (soon or todo[:1])[:3]],
                     "left": len(todo), "urgent": bool(soon)}
            break

    over = spent - limit
    level = "over" if over > 0 else "near" if spent >= 0.9 * limit else "under"
    room = None if cash is None else cash - due - keep  # what is safe to take out of the account
    tight = room is not None and room < 0
    if tight and not bills:
        concern = {"kind": "cushion", "title": f"${money(cash)} in your bills account", "text": f"You planned to keep ${money(keep)} there",
                   "have": round(cash), "need": round(keep)}
        move = {"title": f"Move ${money(-room)} in", "text": "That brings your cushion back."}
    elif tight:
        short = round(due + keep - cash)
        concern = {"kind": "bills", "title": f"${money(due)} of bills by {pretty(day(bills[-1]['date']))}",
                   "text": f"${money(cash)} in the account they come from", "have": round(cash), "need": round(due + keep)}
        move = {"title": f"Move ${money(short)} in before {pretty(day(bills[0]['date']))}", "text": "That covers every bill and keeps your cushion."}
    elif level == "over":
        top = next((m for m in moves if m["change"] > 0), None)
        concern = {"kind": "over", "title": f"${money(over)} over the limit", "text": f"Mostly {top['name']}" if top else "Spread across the week",
                   "have": round(limit), "need": round(spent)}
        move = {"title": f"Pick one day with no {top['name']}" if top and top["name"] in ("eating out", "rides", "shopping", "fun") else "Pick one no-spend day",
                "text": f"The limit starts fresh at ${money(limit)}."}
    else:
        concern = ({"kind": "bills", "title": f"${money(due)} of bills by {pretty(day(bills[-1]['date']))}",
                    "text": f"You have ${money(cash)} there, so you're covered" if cash is not None else "Check the account they come from",
                    "have": round(due), "need": round(cash) if cash else round(due)} if bills else
                   {"kind": "clear", "title": "Nothing worrying", "text": "No large bills in the next ten days", "have": 1, "need": 1})
        # only suggest sending money that is unspent, spare after bills and cushion, and based on complete data
        spare = int(max(0, min(limit - spent, room))) if room is not None else 0
        target = plan.get("target_debt")
        if stale:
            move = {"title": "Keep the same limit", "text": "Some accounts are out of date, so hold any extra payment for now."}
        elif target and spare >= 10:
            move = {"title": f"Send ${money(spare)} to {target}", "text": "You didn't spend it, and your bills and cushion are covered."}
        else:
            move = {"title": "Keep the same limit", "text": "It is working."}
    if event and event["urgent"] and concern["kind"] != "over" and not tight:
        s = event["next"][0]
        move = {"title": s["do"], "text": f"{'Was due' if s['late'] else 'By'} {s['by']}. It gets you ready for what's coming."}
    if stale:
        move_note = f"Reconnect {', '.join(sorted({s['name'] for s in stale}))} so next week is complete."
    else:
        move_note = ""
    return {
        "version": 1, "week_start": start.isoformat(), "week_end": end.isoformat(),
        "label": f"{pretty(start)} to {pretty(end)}", "currency": cur, "limit": round(limit), "spent": round(spent),
        "last": round(last) if last is not None else None, "level": level,
        "line": LINES.get(plan.get("tone", "gentle"), LINES["gentle"])[level],
        "moves": moves, "one_off": one_off, "sent": sent, "stale": stale, "concern": concern, "bills": bills[:5],
        "move": move, "move_note": move_note, "event": event,
        "totals": {k: float(v) for k, v in data["totals"].items()},
    }


# ------------------------------------------------------------------ wrapped
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
DELIVERY = ("uber eats", "ubereats", "doordash", "skipthedishes", "skip the dishes", "grubhub", "postmates", "deliveroo")
HABITS = ("eating out", "rides", "shopping", "fun")
SAFE_CARDS = ("cover", "count", "shops", "food", "clock", "type", "end")
TYPES = {
    "eating out": ("The Table Regular", "Menus fear you. Kitchens thank you."),
    "groceries": ("The Home Chef", "Your fridge is the busiest place in town."),
    "rides": ("The Back Seat Boss", "If it moves, you ride in it."),
    "gas and parking": ("The Road Tripper", "The car eats first."),
    "shopping": ("The Cart Filler", "Checkout knows your name."),
    "fun": ("The Front Row", "You paid for the memories. Good seats, too."),
    "fitness": ("The Early Riser", "Your sneakers are earning their keep."),
    "personal": ("The Self-Care Pro", "Looking after yourself, one visit at a time."),
    "travel": ("The Window Seat", "Home is where the suitcase is."),
    "gifts": ("The Generous One", "Other people had a great time too."),
    "cash": ("The Cash Ghost", "Where did it go? Nobody knows."),
}
HEADS = {
    "gentle": {"cover": "Your money, wrapped", "count": "You were busy", "shops": "Your top shops", "cats": "Where it all went",
               "food_out": "Other people did most of the cooking", "food_in": "Your kitchen did the work", "day": "Your biggest day",
               "clock": "{day}s are your day", "moves": "What changed", "interest": "The price of paying later",
               "stand": "Where you're standing", "moments": "Look what it bought", "end": "That's {title}. Breathe."},
    "roast": {"cover": "You had money. Briefly.", "count": "Your card needs a nap", "shops": "They know your name", "cats": "The scene of the crime",
              "food_out": "Your stove filed a missing person report", "food_in": "Your stove is exhausted", "day": "One day did real damage",
              "clock": "{day}s should be taxed separately", "moves": "Plot twists", "interest": "The price of paying later",
              "stand": "Where you're standing", "moments": "But look what it bought", "end": "That's {title}. Breathe."},
}


def period_dates(period):
    m = re.fullmatch(r"(\d{4})(?:-(0[1-9]|1[0-2]))?", str(period or ""))
    if not m:
        raise MothError("Wrapped needs a period: a year such as 2026, or a month such as 2026-12.")
    y = int(m[1])
    if m[2]:
        n = int(m[2])
        start = dt.date(y, n, 1)
        before = start - dt.timedelta(1)
        return "month", start, dt.date(y, n, calendar.monthrange(y, n)[1]), f"{start:%B %Y}", f"{before:%B %Y}"
    return "year", dt.date(y, 1, 1), dt.date(y, 12, 31), str(y), str(y - 1)


def wrapped(plan, details, txns, safe=False):
    """The story of a month or a year, as cards. safe=True builds one with no amounts at all."""
    kind, start, last_day, title, before = period_dates(details.get("period"))
    end = day(details["through"]) if details.get("through") else last_day
    if not start <= end <= last_day:
        raise MothError(f"'through' has to be a date inside {title}.")
    partial = end < last_day
    accounts = plan.get("accounts", {})
    span = [t for t in txns if start <= day(t["date"]) <= end]
    rows = []
    for t in span:
        account = accounts.get(t["account"], {})
        if t["pending"] or not account.get("count", True):
            continue
        rows.append(dict(t, day=day(t["date"]), group=bucket(t["category"], plan),
                         home=convert(t["amount"], t["currency"] or account.get("currency"), plan)))
    spend = [t for t in rows if t["group"] not in MOVES]
    charges = [t for t in spend if t["home"] < 0]
    if not charges:
        raise MothError(f"No spending found in {title}.")

    private = {x.lower() for x in plan.get("private_shops", [])}
    namable = [t for t in spend if t["group"] in LIVING + ONE_OFF and t["group"] != "health"
               and t["category"].lower() != "charity" and t["shop"].lower() not in private]
    total = lambda some: -sum(t["home"] for t in some)
    group = collections.Counter()
    for t in spend:
        group[t["group"]] -= t["home"]
    spent = total(spend)
    income = sum(t["home"] for t in rows if t["group"] == "income")
    heads = HEADS.get(plan.get("tone", "gentle"), HEADS["gentle"])
    cards = []

    def add(name, head=None, **data):
        own = (details.get("lines") or {}).get(name)
        if safe and own and re.search(r"[\d$€£¥]|dollar|buck|cent\b|cents\b", own, re.I):
            own = None  # a share-safe page must never carry an amount
        cards.append(dict({"type": name, "head": own or head or heads[name]}, **data))

    # 1. cover, with anything missing said first
    gaps = [f"{a['name']} last updated {pretty(day(a['last_synced'])) if a.get('last_synced') else 'never'}"
            for a in details.get("accounts", []) if a.get("needs_reconnect") or not a.get("last_synced") or day(a["last_synced"]) < end]
    gaps += details.get("gaps", [])
    if kind == "year":
        active = {t["day"].month for t in charges}
        quiet = [calendar.month_name[m] for m in range(1, end.month + 1) if m not in active]
        if quiet:
            gaps.append("No spending in " + (", ".join(quiet[:2]) + f" and {len(quiet) - 2} more months" if len(quiet) > 3 else ", ".join(quiet)))
    if safe and gaps:
        gaps = ["Some data is missing"]
    add("cover", text=f"{details['name']}'s {title}" if details.get("name") else title, gaps=gaps)

    # 2. how many
    days = (end - start).days + 1
    per_day = collections.Counter(t["day"] for t in charges)
    busy, most = min(per_day.items(), key=lambda x: (-x[1], x[0]))
    add("count", n=len(charges), per_day=round(len(charges) / days, 1), busiest={"date": f"{busy:%A, %B} {busy.day}", "n": most})

    # 3. top shops, by visits
    shops = collections.defaultdict(lambda: [0, 0.0])
    for t in namable:
        shops[t["shop"]][0] += t["home"] < 0
        shops[t["shop"]][1] -= t["home"]
    top = sorted(((n, a, s) for s, (n, a) in shops.items() if n), key=lambda x: (-x[0], -x[1], x[2]))[:5]
    if top:
        add("shops", shops=[dict({"name": s, "times": n}, **({} if safe else {"spent": round(a)})) for n, a, s in top])

    # 4. every group
    if not safe:
        ranked = [(g, a) for g, a in group.most_common() if round(a) > 0]
        rest = spent - sum(a for _, a in ranked[:7])
        parts = [{"name": g, "amount": round(a)} for g, a in ranked[:7]] + ([{"name": "everything else", "amount": round(rest)}] if round(rest) > 0 else [])
        add("cats", total=round(spent), parts=parts)

    # 5. food
    food = [t for t in spend if t["group"] in ("eating out", "groceries")]
    ordered = [t for t in food if any(w in t["shop"].lower() for w in DELIVERY)]
    split = [("Eating out", total(t for t in food if t["group"] == "eating out" and t not in ordered)), ("Delivery", total(ordered)),
             ("Groceries", total(t for t in food if t["group"] == "groceries" and t not in ordered))]
    split = [(n, a) for n, a in split if a > 0]
    if len(split) > 1:
        whole, parts, left = sum(a for _, a in split), [], 100
        for i, (n, a) in enumerate(split):
            share = left if i == len(split) - 1 else round(100 * a / whole)
            left -= share
            parts.append(dict({"name": n, "share": share}, **({} if safe else {"amount": round(a)})))
        cooked = dict(split).get("Groceries", 0) >= whole / 2
        add("food", heads["food_in" if cooked else "food_out"], parts=parts)

    # 6. the biggest day, bills and private shops aside
    if not safe:
        by_day = collections.defaultdict(list)
        for t in namable:
            if t["home"] < 0:
                by_day[t["day"]].append(t)
        if by_day:
            big = min(by_day, key=lambda d: (-total(by_day[d]), d))
            items = collections.Counter()
            for t in by_day[big]:
                items[t["shop"]] -= t["home"]
            shown = items.most_common(4)
            other = total(by_day[big]) - sum(a for _, a in shown)
            add("day", date=f"{big:%A, %B} {big.day}", total=round(total(by_day[big])),
                items=[{"name": n, "amount": round(a)} for n, a in shown] + ([{"name": "and more", "amount": round(other)}] if round(other) > 0 else []))

    # 7. favourite weekday: average per Friday, not total, because a month has uneven weekdays
    calendar_days = [start + dt.timedelta(i) for i in range(days)]
    seen = collections.Counter(d.weekday() for d in calendar_days)
    hits = collections.Counter(t["day"].weekday() for t in charges)
    fav = min(seen, key=lambda w: (-hits[w] / seen[w], w))
    if kind == "month":
        cells = [per_day[d] for d in calendar_days]
    else:
        cells = [[0] * 7 for _ in range(end.month)]
        for t in charges:
            cells[t["day"].month - 1][t["day"].weekday()] += 1
    add("clock", heads["clock"].format(day=WEEKDAYS[fav]), day=WEEKDAYS[fav], share=round(100 * hits[fav] / len(charges)), grid=kind, first=start.weekday(), cells=cells)

    if not safe:
        # 8. in and out
        if income > 0:
            slots = range(1, end.month + 1) if kind == "year" else range((end.day - 1) // 7 + 1)
            slot = (lambda d: d.month) if kind == "year" else (lambda d: (d.day - 1) // 7)
            bars = [{"label": calendar.month_abbr[k] if kind == "year" else f"{k * 7 + 1} to {min(k * 7 + 7, end.day)}",
                     "in": round(sum(t["home"] for t in rows if t["group"] == "income" and slot(t["day"]) == k)),
                     "out": round(total(t for t in spend if slot(t["day"]) == k))} for k in slots]
            gap = income - spent
            add("flow", f"${money(gap)} stayed with you" if gap >= 0 else f"${money(-gap)} more went out than came in",
                **{"in": round(income), "out": round(spent), "bars": bars})
        # 9. against the period before, only when both are complete
        prev = (details.get("previous") or {}).get("totals")
        if prev and not partial:
            was = group_totals(prev, plan)
            names = [g for g in set(group) | set(was) if g not in MOVES]
            moves = [{"name": g, "now": round(group.get(g, 0)), "was": round(was.get(g, 0)), "change": round(group.get(g, 0)) - round(was.get(g, 0))} for g in names]
            moves = sorted((m for m in moves if abs(m["change"]) >= 10), key=lambda m: (-abs(m["change"]), m["name"]))[:3]
            if moves:
                add("moves", before=before, moves=moves, was_total=round(sum(was.get(g, 0) for g in names)), now_total=round(spent))
        # 10. interest and fees
        cost = group.get("card interest", 0) + group.get("fees", 0)
        if round(cost) > 0:
            add("interest", total=round(cost), interest=round(group.get("card interest", 0)), fees=round(group.get("fees", 0)))
        # 11. balances, if given
        lists = {k: [dict(x, amount=convert(float(x["amount"]), x.get("currency"), plan),
                          before=convert(float(x["before"]), x.get("currency"), plan) if x.get("before") is not None else None)
                     for x in details.get(k, [])] for k in ("have", "owe")}
        if lists["have"] or lists["owe"]:
            sums = {k: sum(x["amount"] for x in v) for k, v in lists.items()}
            owe = lists["owe"]
            known = owe and all(x["before"] is not None for x in owe)
            add("stand", have=[{"name": x["name"], "amount": round(x["amount"])} for x in lists["have"]], have_total=round(sums["have"]),
                owe=[{"name": x["name"], "amount": round(x["amount"])} for x in owe], owe_total=round(sums["owe"]),
                owe_change=round(sums["owe"] - sum(x["before"] for x in owe)) if known else None)
        # 12. moments the person picked
        moments = sorted(details.get("moments", []), key=lambda m: m["date"])[:5]
        if moments:
            add("moments", moments=[{"date": pretty(day(m["date"])), "title": m["title"], "text": m.get("text", "")} for m in moments])

    # 13. money personality, from what happens most often
    often = collections.Counter(t["group"] for t in charges if t["group"] in TYPES)
    persona = ("The Free Spirit", "No habit ran the show.")
    if often:
        first = often.most_common(1)[0][0]
        persona = TYPES[first]
        if first in ("eating out", "rides") and min(often["eating out"], often["rides"]) >= 0.1 * len(charges):
            persona = ("The Backseat Gourmet", "If it moves, you ride in it. If it doesn't, you have it delivered.")
    add("type", persona[0], text=persona[1], traits=[{"name": g, "times": n} for g, n in often.most_common(4)])

    # 14. the end
    recap = [{"name": "Purchases", "value": f"{len(charges):,}"}, {"name": "Favourite day", "value": WEEKDAYS[fav]}]
    if top:
        recap.append({"name": "Most visited", "value": top[0][2]})
    recap.append({"name": "You are", "value": persona[0]})
    more = {}
    if not safe:
        recap = [{"name": "Out", "value": "$" + money(spent)}] + ([{"name": "In", "value": "$" + money(income)}] if income > 0 else []) + recap
        habit = max(HABITS, key=lambda g: group.get(g, 0))
        saved = round(group.get(habit, 0) / 4)
        target = plan.get("target_debt")
        more["move"] = (f"A quarter less on {habit} would have kept ${money(saved)}" + (f" for {target}." if target else ".")) if saved >= 5 else "Keep doing what you're doing."
    add("end", heads["end"].format(title=title), recap=recap, **more)

    label = f"{start:%B} {start.day} to " + (f"{end.day}, {end.year}" if kind == "month" else f"{end:%B} {end.day}, {end.year}")
    out = {"version": 1, "kind": kind, "title": title, "label": label, "partial": partial, "safe": safe,
           "cards": [c for c in cards if c["type"] in SAFE_CARDS] if safe else cards}
    if not safe:
        out.update(currency=plan.get("currency", "USD"), spent=round(spent),
                   to_fix={k: len(v) for k, v in tidy(span, plan)["fixes"].items()})
    return out


def page(report, template):
    if "__MOTH_DATA__" not in template:
        raise MothError("The template has no __MOTH_DATA__ marker.")
    safe = json.dumps(report, ensure_ascii=False).replace("<", "\\u003c").replace("\u2028", "").replace("\u2029", "")
    return template.replace("__MOTH_DATA__", safe)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    c = s.add_parser("tidy"); c.add_argument("txns"); c.add_argument("plan")
    c = s.add_parser("budget"); c.add_argument("plan"); c.add_argument("totals"); c.add_argument("--months", type=float, default=1)
    c = s.add_parser("debt"); c.add_argument("plan"); c.add_argument("--pay", type=float)
    c = s.add_parser("week"); c.add_argument("plan"); c.add_argument("data"); c.add_argument("--out")
    c = s.add_parser("wrapped"); c.add_argument("plan"); c.add_argument("details"); c.add_argument("txns", nargs="+"); c.add_argument("--out", required=True); c.add_argument("--safe-out")
    c = s.add_parser("page"); c.add_argument("report"); c.add_argument("template"); c.add_argument("--out", required=True)
    a = p.parse_args(argv)
    try:
        if a.cmd == "tidy":
            out = tidy(transactions(load(a.txns)), load(a.plan))
        elif a.cmd == "budget":
            t = load(a.totals)
            out = budget(load(a.plan), t.get("totals", t), a.months)
        elif a.cmd == "debt":
            out = debt(load(a.plan), a.pay)
        elif a.cmd == "week":
            out = week(load(a.plan), load(a.data))
            if a.out:
                save(a.out, out)
        elif a.cmd == "wrapped":
            plan, details, txns = load(a.plan), load(a.details), join_pages(load(f) for f in a.txns)
            full = wrapped(plan, details, txns)
            save(a.out, full)
            if a.safe_out:
                save(a.safe_out, wrapped(plan, details, txns, safe=True))
            # the full story is in the file; print only what a short message needs
            out = {k: full[k] for k in ("title", "label", "partial", "currency", "spent", "to_fix")}
            out.update(gaps=full["cards"][0]["gaps"], recap=full["cards"][-1]["recap"], move=full["cards"][-1]["move"])
        else:
            with open(a.template, encoding="utf-8") as f:
                html = page(load(a.report), f.read())
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(html)
            out = {"page": a.out, "characters": len(html)}
    except (MothError, KeyError, ValueError) as e:
        why = f"Missing {e} in the input." if isinstance(e, KeyError) else str(e)
        print(json.dumps({"error": why}))
        return 1
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""MoneyMoth engine. Standard library only, no network, never moves money.

Claude explains and decides; this file does every sum, so the same data
always gives the same answer.

  moth.py tidy   TXNS.json PLAN.json
  moth.py budget PLAN.json TOTALS.json [--months N]
  moth.py debt   PLAN.json [--pay N]
  moth.py week   PLAN.json WEEK.json --out REPORT.json
  moth.py page   REPORT.json TEMPLATE.html --out PAGE.html
"""
import argparse
import calendar
import collections
import datetime as dt
import json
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
def transactions(raw):
    """Accept a connector's answer ({'transactions': [...]}) or a plain list."""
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
                with open(a.out, "w", encoding="utf-8") as f:
                    json.dump(out, f, ensure_ascii=False, indent=1)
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

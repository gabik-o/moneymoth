import copy, json, pathlib, sys, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared" / "scripts"))
sys.dont_write_bytecode = True
import moth

def ex(name): return json.loads((ROOT / "examples" / name).read_text())

class Tidy(unittest.TestCase):
    def setUp(self): self.r = moth.tidy(moth.transactions(ex("transactions.json")), ex("plan.json"))
    def ids(self, k): return sorted(x["id"] for x in self.r["fixes"].get(k, []))
    def test_own_money(self): self.assertEqual(self.ids("own_money"), ["1", "2", "4"])
    def test_card_payment_target(self):
        self.assertEqual(next(x["to"] for x in self.r["fixes"]["own_money"] if x["id"] == "4"), "Credit Card Payment")
    def test_interest(self): self.assertEqual(self.ids("card_interest"), ["5"])
    def test_known_shop(self): self.assertEqual(self.ids("known_shop"), ["6"])
    def test_double(self): self.assertEqual(self.ids("possible_double"), ["8"])
    def test_mixed(self): self.assertEqual(self.ids("mixed_shop"), ["10"])
    def test_big_fee_asks(self): self.assertIsNone(self.r["fixes"]["big_fee"][0]["to"])
    def test_shared_and_pending_skipped(self): self.assertEqual(self.r["checked"], 11)
    def test_new_shops_once(self): self.assertEqual([s["shop"] for s in self.r["new_shops"]].count("Noodle Bar"), 1)

class Budget(unittest.TestCase):
    totals = {"Rent": -1650, "Groceries": -430, "Phone": -65, "Auto Payment": -260, "Gas": -180, "Restaurants & Bars": -600, "Shopping": -300, "Credit Card Payment": -400}
    def test_method_and_gap(self):
        b = moth.budget(ex("plan.json"), self.totals)
        # needs 1650+430+65+260+180+75+25 = 2685 of 4600 = 58%
        self.assertEqual(b["needs_share"], round(2685 / 4600, 3)); self.assertEqual(b["method"], "60/30/10")
        # commitments 1975+100, living 1510
        self.assertEqual((b["commitments"], b["living_now"], b["left_now"]), (2075, 1510, 1015))
    def test_card_payments_not_spending(self):
        self.assertNotIn("card payment", moth.budget(ex("plan.json"), self.totals)["by_group"])
    def test_rung_one(self):
        p = ex("plan.json"); p["income_month"] = 3000
        self.assertEqual(moth.budget(p, self.totals)["rung"]["n"], 1)
    def test_needs_income(self):
        p = ex("plan.json"); p["income_month"] = 0
        with self.assertRaises(moth.MothError): moth.budget(p, self.totals)

class Debt(unittest.TestCase):
    def test_one_debt_matches_hand_sum(self):
        # 1000 at 12%: month 1 interest 10 -> 510 left, month 2 5.10 -> 15.10, month 3 0.151
        p = {"debts": [{"name": "A", "balance": 1000, "rate": 12, "min": 50}]}
        d = moth.debt(p, 500)
        self.assertEqual((d["highest_rate_first"]["months"], d["highest_rate_first"]["interest"]), (3, 15))
    def test_highest_rate_never_costs_more(self):
        d = moth.debt(ex("plan.json"))
        self.assertLessEqual(d["highest_rate_first"]["interest"], d["smallest_first"]["interest"])
    def test_below_minimums(self):
        with self.assertRaises(moth.MothError): moth.debt(ex("plan.json"), 100)
    def test_never_clears(self):
        with self.assertRaises(moth.MothError): moth.debt({"debts": [{"name": "A", "balance": 10000, "rate": 35, "min": 50}]}, 200)
    def test_currency_needs_rate(self):
        with self.assertRaises(moth.MothError): moth.debt({"currency": "USD", "debts": [{"name": "A", "balance": 100, "rate": 20, "min": 50, "currency": "CAD"}]}, 60)

class Week(unittest.TestCase):
    def test_example(self):
        r = moth.week(ex("plan.json"), ex("week.json"))
        self.assertEqual((r["spent"], r["last"], r["level"]), (310, 468, "under"))
        self.assertEqual(r["one_off"], [{"name": "travel", "amount": 120}])
        self.assertEqual(r["moves"][0]["name"], "eating out")
        self.assertEqual([b["name"] for b in r["bills"]], ["Phone", "Car loan", "Rent"])
        self.assertEqual(r["event"]["next"][0]["do"], "Ask when the first pay lands")
    def test_short_on_bills_beats_everything(self):
        w = ex("week.json"); w["cash"] = 1000
        r = moth.week(ex("plan.json"), w)
        self.assertEqual(r["move"]["title"], "Move $1,035 in before Jan 27")  # 1835 due + 200 kept - 1000
    def test_over(self):
        w = ex("week.json"); w["totals"]["Shopping"] = -300
        r = moth.week(ex("plan.json"), w); self.assertEqual((r["level"], r["concern"]["kind"]), ("over", "over"))
    def test_first_week_has_no_comparison(self):
        w = ex("week.json"); w["history"] = []
        r = moth.week(ex("plan.json"), w); self.assertIsNone(r["last"]); self.assertEqual(r["moves"], [])
    def test_stale_named(self):
        w = ex("week.json"); w["accounts"][0]["needs_reconnect"] = True
        r = moth.week(ex("plan.json"), w); self.assertEqual(r["stale"][0]["name"], "Everyday"); self.assertIn("Everyday", r["move_note"])
    def test_money_sent_is_shown_not_counted(self):
        w = ex("week.json"); w["sent"] = -250
        r = moth.week(ex("plan.json"), w); self.assertEqual((r["sent"], r["spent"]), (250, 310))
    def test_month_end_bills(self):
        self.assertEqual([d.isoformat() for d in moth.due_dates({"next": "2027-01-31", "every": "month"}, moth.day("2027-02-01"), moth.day("2027-03-31"))], ["2027-02-28", "2027-03-31"])
    def test_seven_days_only(self):
        w = ex("week.json"); w["week_end"] = "2027-01-24"
        with self.assertRaises(moth.MothError): moth.week(ex("plan.json"), w)
    def test_shop_text_cannot_break_page(self):
        r = moth.week(ex("plan.json"), ex("week.json")); r["bills"][0]["name"] = "</script><b>x"
        out = moth.page(r, (ROOT / "shared/assets/weekly.html").read_text()); self.assertNotIn("</script><b>x", out)

class Repo(unittest.TestCase):
    def test_copies_match(self):
        for src in (ROOT / "shared").rglob("*"):
            if src.is_file():
                for copy_ in ROOT.glob(f"skills/*/{src.relative_to(ROOT / 'shared')}"):
                    self.assertEqual(src.read_bytes(), copy_.read_bytes(), f"{copy_} is out of date: run tools/sync.py")

if __name__ == "__main__": unittest.main()

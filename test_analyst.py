import json
import sqlite3
import unittest
from fastapi.testclient import TestClient
from analyst import DEFAULT, InputError, analyze, _read_only, SQL
from app import app

class AnalystTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report=analyze(DEFAULT)
        cls.api=TestClient(app)

    def test_seed_and_reconciliation(self):
        d=self.report
        self.assertEqual(d["metrics"]["change"],-40056)
        self.assertEqual(d["metrics"]["current_revenue"],182526)
        self.assertEqual(d["period"]["current"],"2025Q4")
        self.assertEqual(d["dataset"]["rows"],192)
        self.assertEqual(len(d["stages"]),7)
        self.assertTrue(d["validation"]["passed"])
        self.assertEqual(sum(x["change"] for x in d["drivers"]),d["metrics"]["change"])
        self.assertEqual(d["drivers"][0]["product"],"Atlas Laptop")

    def test_forecast_checks(self):
        d=self.report
        self.assertEqual(len(d["forecast"]),3)
        self.assertEqual(d["forecast"][0]["month"],"2026-01")
        self.assertEqual(d["forecast_info"]["holdout_months"],3)
        self.assertEqual(d["forecast_info"]["selected_mae"],min(d["forecast_info"]["moving_average_mae"],d["forecast_info"]["last_value_mae"]))

    def test_selected_period(self):
        d=analyze("Revenue from Q3 2025 vs previous quarter")
        self.assertEqual(d["period"]["current"],"2025Q3")
        self.assertTrue(d["validation"]["passed"])

    def test_csv_sparse_and_noncausal(self):
        raw="order_date,product,price,quantity\n2025-01-02,A,3.20,4\n2025-01-02,A,3.20,4\nbad-date,A,5,1\n"
        d=analyze("Show data quality",raw)
        self.assertEqual(d["trend"][0]["revenue"],25.6)
        self.assertEqual(d["dataset"]["cleaning"]["possible_duplicate_rows_retained"],1)
        self.assertEqual(d["dataset"]["cleaning"]["excluded_invalid"],1)
        self.assertIsNone(d["period"]["current"])
        with self.assertRaises(InputError):
            analyze(DEFAULT,raw)

    def test_bad_questions_and_malformed_files(self):
        for q in ("Tell me a joke","Compare customer regions","Profit last quarter","Sales YoY"):
            with self.assertRaises(InputError):analyze(q)
        for raw in ("color,size\nred,4", "date,product,revenue\n2025-01-01,\"A,8", "x"*1500001):
            with self.assertRaises(InputError):analyze(DEFAULT,raw)

    def test_read_only_sql(self):
        con=sqlite3.connect(":memory:")
        with con:
            con.execute("CREATE TABLE sales (date TEXT, product TEXT, cents INTEGER)")
            con.execute("INSERT INTO sales VALUES (?,?,?)",("2025-10-01","prod",100))
            con.commit()
            con.execute("PRAGMA query_only = ON")
            con.set_authorizer(_read_only)
            self.assertEqual(con.execute(SQL,["2025-10-01","2026-01-01","2025-07-01","2025-10-01","2025-07-01","2026-01-01"]).fetchone(),("prod",100,0))
            with self.assertRaises(sqlite3.DatabaseError):con.execute("UPDATE sales SET cents = 0")
        con.close()

    def test_api_contract(self):
        self.assertEqual(self.api.get("/api/health").json(),{"status":"ready"})
        self.assertEqual(self.api.get("/api/demo").json()["metrics"]["change"],-40056)
        self.assertEqual(self.api.post("/api/analyze",json={"question":DEFAULT}).status_code,200)
        self.assertEqual(self.api.post("/api/analyze",json={"question":"unknown"}).status_code,422)
        self.assertEqual(self.api.post("/api/analyze",content=b"{",headers={"Content-Type":"application/json"}).status_code,400)

if __name__=="__main__":unittest.main()

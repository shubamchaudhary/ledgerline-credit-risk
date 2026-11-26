import os
import io
import json
from contextlib import closing
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.app import Decision, decide, flags
from src import analytics as a
from src.assistant import answer


class PortfolioChecks(unittest.TestCase):
    def test_hosted_review_store(self):
        from src import hosted_reviews

        env = {
            "UPSTASH_REDIS_REST_URL": "https://example.invalid",
            "UPSTASH_REDIS_REST_TOKEN": "local-test-token",
        }
        with (
            patch.dict(os.environ, env),
            patch.object(hosted_reviews, "urlopen") as http,
        ):
            http.side_effect = [
                io.BytesIO(b'{"result":1}'),
                io.BytesIO(b'{"result":["ACC1","Confirmed"]}'),
            ]
            hosted_reviews.save("ACC1", "Confirmed")
            self.assertEqual(hosted_reviews.decisions(), {"ACC1": "Confirmed"})
            commands = [json.loads(call.args[0].data) for call in http.call_args_list]
            self.assertEqual(
                commands,
                [
                    ["HSET", hosted_reviews.HASH, "ACC1", "Confirmed"],
                    ["HGETALL", hosted_reviews.HASH],
                ],
            )

    def setUp(self):
        self.db = a.connect()
        self.addCleanup(self.db.close)

    def test_no_join_fanout(self):
        d = self.db
        self.assertEqual(
            d.execute("SELECT count(*) FROM portfolio").fetchone()[0], 14685
        )
        self.assertEqual(
            d.execute("SELECT count(DISTINCT customer_id) FROM portfolio").fetchone()[
                0
            ],
            10000,
        )
        for source, derived in [
            (
                "SELECT sum(outstanding_balance) FROM repayment_history WHERE payment_month=12",
                "sum(exposure)",
            ),
            (
                "SELECT count(*) FROM collections_events",
                "sum(collection_actions+excluded_collection_events)",
            ),
            (
                "SELECT sum(amount_recovered) FROM collections_events JOIN loan_accounts USING(account_id) WHERE event_date>=origination_date",
                "sum(recovered)",
            ),
        ]:
            self.assertAlmostEqual(
                d.execute(source).fetchone()[0],
                d.execute("SELECT " + derived + " FROM portfolio").fetchone()[0],
                places=3,
            )
        self.assertEqual(
            d.execute(
                "SELECT count(*) FROM customers WHERE gender IN ('M','F')"
            ).fetchone()[0],
            0,
        )
        self.assertEqual(
            d.execute(
                "SELECT SUM(excluded_collection_events),SUM(relationship_date_conflict) FROM portfolio"
            ).fetchone()[:],
            (3875, 7293),
        )

    def test_features_and_cutoff(self):
        d = self.db
        row = d.execute(
            "SELECT * FROM portfolio WHERE prior_lines>0 AND prior_writeoffs>0 LIMIT 1"
        ).fetchone()
        self.assertIsNotNone(row)
        peak = d.execute(
            "SELECT MAX(days_past_due) FROM repayment_history WHERE account_id=? AND payment_month<=3",
            (row["account_id"],),
        ).fetchone()[0]
        self.assertEqual(row["early_max_dpd"], peak)
        early = d.execute(
            """SELECT COUNT(*) FROM bureau_credit WHERE customer_id=? AND account_status='Written-Off'
             AND date_opened<=date(?,'+3 months') AND date_closed<=date(?,'+3 months')""",
            (row["customer_id"], row["origination_date"], row["origination_date"]),
        ).fetchone()[0]
        self.assertEqual(row["prior_writeoffs"], early)
        self.assertEqual(
            d.execute(
                "SELECT count(*) FROM scores WHERE score<0 OR score>1 OR score IS NULL"
            ).fetchone()[0],
            0,
        )

    def test_filter_and_insights(self):
        v = a.overview(self.db, {"region": "South"}, "age_band")
        self.assertEqual(v["summary"]["accounts"], 3600)
        self.assertEqual(sum(s["accounts"] for s in v["segments"]), 3600)
        self.assertEqual(len(v["insights"]), 5)

    def test_grounded_aggregate(self):
        plan = dict(
            metric="default_rate", group_by="loan_type", operation="highest", filters={}
        )
        result = answer(
            self.db,
            "Which loan type has the highest default rate?",
            {},
            lambda q, opts: plan,
        )
        top = result["rows"][0]
        self.assertEqual(
            (top["segment"], top["defaults"], top["accounts"]), ("Mortgage", 353, 1432)
        )
        self.assertEqual(top["figure"], "24.65%")
        self.assertEqual(len(result["evidence"]), 5)
        self.assertEqual(sum(r["accounts"] for r in result["evidence"]), 14685)
        self.assertIn("loan_accounts.csv", result["source"])

    def test_refusals(self):
        for plan in [
            {"unsupported": True},
            [],
            dict(metric="forecast", group_by="none", operation="total", filters={}),
            dict(
                metric="accounts",
                group_by="none",
                operation="total",
                filters={"region": "Atlantis"},
            ),
            dict(
                metric="defaults",
                group_by="none",
                operation="total",
                filters={"region": "North"},
            ),
        ]:
            with self.subTest(plan=plan):
                self.assertFalse(
                    answer(self.db, "example", {"region": "South"}, lambda *_: plan)[
                        "rows"
                    ]
                )

    def test_reviews_persist_and_filter(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, {"REVIEW_DB": str(Path(tmp) / "reviews.sqlite")}),
        ):
            first = flags(offset=0)["rows"][0]
            self.assertGreaterEqual(first["latest_dpd"], 30)
            self.assertGreaterEqual(first["change_dpd"], 20)
            account_id = first["account_id"]
            decide(account_id, Decision(decision="Confirmed"))
            self.assertEqual(
                flags(status="Confirmed", offset=0)["rows"][0]["account_id"], account_id
            )
            decide(account_id, Decision(decision="Dismissed"))
            self.assertEqual(flags(status="Confirmed", offset=0)["total"], 0)
            self.assertEqual(flags(status="Dismissed", offset=0)["total"], 1)


if __name__ == "__main__":
    unittest.main()

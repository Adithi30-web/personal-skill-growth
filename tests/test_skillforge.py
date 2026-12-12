import sys
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timedelta, timezone

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main import Store, skill_score, password_hash, verify_password, tier_for

class SkillForgeTests(unittest.TestCase):
    def test_password_hashing(self):
        rec = password_hash("StrongPassword123")
        self.assertTrue(verify_password("StrongPassword123", rec))
        self.assertFalse(verify_password("wrong", rec))
        self.assertNotIn("StrongPassword123", str(rec))

    def test_tiers(self):
        self.assertEqual(tier_for(20), "Beginner")
        self.assertEqual(tier_for(50), "Intermediate")
        self.assertEqual(tier_for(70), "Advanced")
        self.assertEqual(tier_for(90), "Expert")

    def test_mastery_formula_and_decay(self):
        with tempfile.TemporaryDirectory() as d:
            store = Store(Path(d) / "db.json")
            user_id = "u1"
            skill = {"id":"s1","user_id":user_id,"name":"Python"}
            store.add("skills", skill)
            start = datetime.now(timezone.utc) - timedelta(hours=1)
            end = start + timedelta(hours=2)
            store.add("activities", {
                "id":"a1","user_id":user_id,"skill_id":"s1",
                "activity_type":"HANDS_ON_PROJECT","start_at":start.isoformat(),
                "end_at":end.isoformat(),"duration_ms":7200000
            })
            p = skill_score(store, skill, user_id)
            self.assertGreater(p["score"], 0)
            self.assertEqual(p["effective_hours"], 3.0)
            store.add("milestones", {
                "id":"m1","user_id":user_id,"skill_id":"s1","status":"COMPLETED","weight":10
            })
            p2 = skill_score(store, skill, user_id)
            self.assertGreater(p2["score"], p["score"])

if __name__ == "__main__":
    unittest.main()

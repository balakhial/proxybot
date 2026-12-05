import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.database import Base
from app.db.models import Proxy, ProxyTest
from app.services.mtproto_tester import TestResult
from app.services.proxy_service import test_pending
from app.scheduler import _minutes_before


class ProxyRefreshLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)
        self.db = self.Session()

    async def asyncTearDown(self):
        self.db.close()
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    async def test_stale_eligible_proxy_is_retested_before_failed_backlog(self):
        now = datetime.now(timezone.utc)
        stale_eligible = Proxy(
            server="stale.example.com",
            port=443,
            secret="dd" + "1" * 32,
            status="mtproto_ok",
            score=78.0,
            last_tested_at=now - timedelta(minutes=45),
        )
        fresh_eligible = Proxy(
            server="fresh.example.com",
            port=443,
            secret="dd" + "2" * 32,
            status="mtproto_ok",
            score=82.0,
            last_tested_at=now - timedelta(minutes=5),
        )
        old_failed = Proxy(
            server="failed.example.com",
            port=443,
            secret="dd" + "3" * 32,
            status="mtproto_failed",
            score=0.0,
            last_tested_at=now - timedelta(days=2),
        )
        self.db.add_all([stale_eligible, fresh_eligible, old_failed])
        self.db.commit()

        with patch(
            "app.services.proxy_service.test_mtproto",
            new=AsyncMock(return_value=TestResult(True, 120.0)),
        ):
            result = await test_pending(
                self.db,
                limit=1,
                concurrency=1,
                repeats=1,
                retest_after_minutes=25,
            )

        self.assertEqual(result, {"checked": 1, "mtproto_ok": 1})
        tested_ids = set(self.db.scalars(select(ProxyTest.proxy_id)).all())
        self.assertEqual(tested_ids, {stale_eligible.id})
        self.assertEqual(
            self.db.get(Proxy, stale_eligible.id).status,
            "mtproto_ok",
        )
        self.assertEqual(
            self.db.get(Proxy, fresh_eligible.id).last_tested_at,
            fresh_eligible.last_tested_at,
        )
        self.assertEqual(self.db.get(Proxy, old_failed.id).status, "mtproto_failed")


class SchedulerPreflightTimingTests(unittest.TestCase):
    def test_preflight_time_handles_regular_slot(self):
        self.assertEqual(_minutes_before(14, 0, 15), (13, 45))

    def test_preflight_time_rolls_back_across_midnight(self):
        self.assertEqual(_minutes_before(0, 5, 15), (23, 50))


if __name__ == "__main__":
    unittest.main()

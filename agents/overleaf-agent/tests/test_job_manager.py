import os
import unittest
import uuid


@unittest.skipUnless(
    os.getenv("OVERLEAF_AGENT_TEST_DB") == "1",
    "Requires Postgres and OVERLEAF_AGENT_TEST_DB=1",
)
class JobManagerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        from core.db import init_db

        await init_db()

    async def asyncTearDown(self) -> None:
        from core.db import close_db

        await close_db()

    async def test_create_reuses_active_url(self) -> None:
        from services.job_manager import job_manager

        url = f"https://www.overleaf.com/project/test-job-manager-{uuid.uuid4().hex}"
        first, first_reused = await job_manager.create_or_reuse_job(
            url=url,
            add_comments=False,
            advanced_comments=False,
            ai_settings=None,
        )
        second, second_reused = await job_manager.create_or_reuse_job(
            url=url,
            add_comments=False,
            advanced_comments=False,
            ai_settings=None,
        )

        self.assertFalse(first_reused)
        self.assertTrue(second_reused)
        self.assertEqual(first["job_id"], second["job_id"])

    async def test_claim_next_job_marks_running(self) -> None:
        from services.job_manager import job_manager

        url = f"https://www.overleaf.com/project/test-claim-job-manager-{uuid.uuid4().hex}"
        created, _ = await job_manager.create_or_reuse_job(
            url=url,
            add_comments=False,
            advanced_comments=False,
            ai_settings=None,
        )

        claimed = await job_manager.claim_next_job()

        self.assertIsNotNone(claimed)
        self.assertEqual(claimed["job_id"], created["job_id"])
        self.assertEqual(claimed["status"], "running")


if __name__ == "__main__":
    unittest.main()

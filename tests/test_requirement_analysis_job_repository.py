"""结构化需求分析任务防重 Repository 测试。"""
import sqlite3
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from database.repositories import requirement_analysis_job_repository as job_repository


class TestRequirementAnalysisJobRepository(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "analysis_jobs.db"
        self.connection_patch = patch.object(
            job_repository,
            "get_connection",
            side_effect=self._get_connection,
        )
        self.connection_patch.start()

        with self._get_connection() as conn:
            conn.execute("""
                CREATE TABLE projects (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL DEFAULT 'active'
                )
            """)
            conn.execute("""
                CREATE TABLE documents (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    is_deleted INTEGER NOT NULL DEFAULT 0,
                    FOREIGN KEY (project_id) REFERENCES projects(id)
                )
            """)
            conn.execute(
                "INSERT INTO projects (id, status) VALUES ('project-1', 'active')"
            )
            conn.execute(
                "INSERT INTO documents (id, project_id) VALUES ('document-1', 'project-1')"
            )

    def tearDown(self):
        self.connection_patch.stop()
        self.temp_dir.cleanup()

    def _get_connection(self, write=False):
        @contextmanager
        def connection_context():
            conn = sqlite3.connect(self.db_path, timeout=30)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
        return connection_context()

    def test_only_one_active_job_can_be_acquired(self):
        first = job_repository.acquire_requirement_analysis_job(
            "project-1", "document-1"
        )
        second = job_repository.acquire_requirement_analysis_job(
            "project-1", "document-1"
        )

        self.assertTrue(first)
        self.assertIsNone(second)

    def test_completed_job_allows_a_new_analysis(self):
        first = job_repository.acquire_requirement_analysis_job(
            "project-1", "document-1"
        )
        job_repository.finish_requirement_analysis_job(
            first, status="completed"
        )

        second = job_repository.acquire_requirement_analysis_job(
            "project-1", "document-1"
        )

        self.assertTrue(second)
        self.assertNotEqual(first, second)

    def test_failed_job_allows_retry(self):
        first = job_repository.acquire_requirement_analysis_job(
            "project-1", "document-1"
        )
        job_repository.finish_requirement_analysis_job(
            first, status="failed", error_message="模拟 AI 异常"
        )

        second = job_repository.acquire_requirement_analysis_job(
            "project-1", "document-1"
        )

        self.assertTrue(second)

    def test_concurrent_requests_create_only_one_active_job(self):
        barrier = threading.Barrier(2)
        results = []
        errors = []

        def acquire():
            try:
                barrier.wait()
                results.append(
                    job_repository.acquire_requirement_analysis_job(
                        "project-1", "document-1"
                    )
                )
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=acquire) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(errors, [])
        self.assertEqual(sum(bool(item) for item in results), 1)
        self.assertEqual(sum(item is None for item in results), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)

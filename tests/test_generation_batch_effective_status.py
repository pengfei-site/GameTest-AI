"""测试点生成批次自动有效状态 Repository 测试。"""

import sqlite3
import tempfile
import unittest

from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from database import init_db
from database.repositories import generation_batch_repository as batch_repository


class TestGenerationBatchEffectiveStatus(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "generation_batch_status.db"
        self.connection_patches = [
            patch.object(init_db, "get_connection", side_effect=self._get_connection),
            patch.object(batch_repository, "get_connection", side_effect=self._get_connection),
        ]
        for patcher in self.connection_patches:
            patcher.start()

        init_db.init_db()
        self._create_test_data()

    def tearDown(self):
        for patcher in reversed(self.connection_patches):
            patcher.stop()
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

    def _create_test_data(self):
        with self._get_connection() as conn:
            conn.execute(
                "INSERT INTO projects (id, name) VALUES ('project-1', '项目一')"
            )
            for document_id, document_key in (
                ("document-v1", "DOC-001"),
                ("document-v2", "DOC-002"),
            ):
                conn.execute(
                    """
                    INSERT INTO documents (
                        id, project_id, document_key, document_name, file_type
                    ) VALUES (?, 'project-1', ?, ?, 'txt')
                    """,
                    (document_id, document_key, document_key),
                )
            analyses = [
                ("analysis-v1-a", "document-v1"),
                ("analysis-v1-b", "document-v1"),
                ("analysis-v2", "document-v2"),
            ]
            for analysis_id, document_id in analyses:
                conn.execute(
                    """
                    INSERT INTO requirement_analyses (
                        id, project_id, document_id, module, analysis_json
                    ) VALUES (?, 'project-1', ?, '测试模块', '{}')
                    """,
                    (analysis_id, document_id),
                )

    def _create_batch(self, analysis_id):
        return batch_repository.create_generation_batch(
            project_id="project-1",
            requirement_analysis_id=analysis_id,
        )

    def test_new_batch_is_effective_and_previous_batch_becomes_history(self):
        first = self._create_batch("analysis-v1-a")
        second = self._create_batch("analysis-v1-b")

        first_after = batch_repository.get_generation_batch(first["id"])
        second_after = batch_repository.get_generation_batch(second["id"])

        self.assertEqual(first_after["batch_status"], "obsolete")
        self.assertEqual(second_after["batch_status"], "effective")

    def test_latest_batch_is_effective_across_analyses_of_same_document(self):
        first = self._create_batch("analysis-v1-a")
        second = self._create_batch("analysis-v1-b")

        listed = {
            item["id"]: item
            for item in batch_repository.list_generation_batches("project-1")
        }

        self.assertEqual(listed[first["id"]]["batch_status"], "obsolete")
        self.assertEqual(listed[second["id"]]["batch_status"], "effective")

    def test_each_document_version_has_its_own_latest_effective_batch(self):
        version_one_first = self._create_batch("analysis-v1-a")
        version_two = self._create_batch("analysis-v2")
        version_one_latest = self._create_batch("analysis-v1-b")

        self.assertEqual(
            batch_repository.get_generation_batch(version_one_first["id"])["batch_status"],
            "obsolete",
        )
        self.assertEqual(
            batch_repository.get_generation_batch(version_one_latest["id"])["batch_status"],
            "effective",
        )
        self.assertEqual(
            batch_repository.get_generation_batch(version_two["id"])["batch_status"],
            "effective",
        )

    def test_effective_status_is_computed_without_manual_database_flags(self):
        first = self._create_batch("analysis-v1-a")
        second = self._create_batch("analysis-v1-b")

        with self._get_connection() as conn:
            conn.execute(
                "UPDATE generation_batches SET batch_status = 'effective' WHERE id = ?",
                (first["id"],),
            )
            conn.execute(
                "UPDATE generation_batches SET batch_status = 'obsolete' WHERE id = ?",
                (second["id"],),
            )

        self.assertEqual(
            batch_repository.get_generation_batch(first["id"])["batch_status"],
            "obsolete",
        )
        self.assertEqual(
            batch_repository.get_generation_batch(second["id"])["batch_status"],
            "effective",
        )

    def test_latest_batch_order_uses_insertion_order_when_generated_at_ties(self):
        first = self._create_batch("analysis-v1-a")
        second = self._create_batch("analysis-v1-a")

        self.assertEqual(
            batch_repository.get_generation_batch(first["id"])["batch_status"],
            "obsolete",
        )
        self.assertEqual(
            batch_repository.get_generation_batch(second["id"])["batch_status"],
            "effective",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)

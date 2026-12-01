from core import document_storage


def test_save_original_document_accepts_xlsx(tmp_path, monkeypatch):
    project_root = tmp_path / "project"
    storage_dir = project_root / "data" / "documents"
    monkeypatch.setattr(document_storage, "BASE_DIR", project_root)
    monkeypatch.setattr(document_storage, "DOCUMENT_STORAGE_DIR", storage_dir)

    original_bytes = b"fake-xlsx-content"

    relative_path = document_storage.save_original_document(
        project_id="project-1",
        document_id="document-1",
        file_name="活动需求.xlsx",
        file_bytes=original_bytes,
    )

    assert relative_path.endswith(".xlsx")
    assert document_storage.read_original_document(relative_path) == original_bytes

    saved_path = document_storage.get_original_document_path(relative_path)
    assert saved_path is not None
    assert saved_path.is_file()


def test_save_original_document_still_rejects_xls(tmp_path, monkeypatch):
    project_root = tmp_path / "project"
    monkeypatch.setattr(document_storage, "BASE_DIR", project_root)
    monkeypatch.setattr(
        document_storage,
        "DOCUMENT_STORAGE_DIR",
        project_root / "data" / "documents",
    )

    try:
        document_storage.save_original_document(
            project_id="project-1",
            document_id="document-1",
            file_name="legacy.xls",
            file_bytes=b"legacy-content",
        )
    except ValueError as exc:
        assert "不支持保存该文件类型" in str(exc)
    else:
        raise AssertionError("预期 .xls 文件不被支持")

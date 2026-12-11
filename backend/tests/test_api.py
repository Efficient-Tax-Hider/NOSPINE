from __future__ import annotations

import re
import zipfile

import pytest
from fastapi.testclient import TestClient
from nospine_api import core, publishing
from nospine_api.core import initialize_db
from nospine_api.main import app


def desktop_client() -> TestClient:
    return TestClient(app, headers={"X-Nospine-Client": "nospine-desktop"})


@pytest.fixture(autouse=True)
def isolated_local_storage(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(core, "APP_HOME", tmp_path)
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(core, "OUTPUT_DIR", tmp_path / "exports")
    monkeypatch.setattr(publishing, "OUTPUT_DIR", tmp_path / "exports")


def test_project_bible_and_lock(tmp_path, monkeypatch) -> None:
    initialize_db()
    with desktop_client() as client:
        project = client.post("/api/projects", json={"title": "The Quiet Harbor", "author": "A. Writer"}).json()
        client.patch(
            f"/api/projects/{project['id']}",
            json={"content": "Mara met Elias in 1999. Mara liked the harbor. Elias returned to the harbor."},
        )
        bible = client.post(f"/api/projects/{project['id']}/bible/extract")
        assert bible.status_code == 200
        assert any(person["name"] == "Mara" for person in bible.json()["characters"])
        assert client.put(f"/api/projects/{project['id']}/bible/lock", json={"locked": True}).json()["locked"]
        assert client.post(f"/api/projects/{project['id']}/bible/extract").status_code == 409


def test_epub_export_has_mimetype_first_and_metadata(tmp_path, monkeypatch) -> None:
    initialize_db()
    with desktop_client() as client:
        project = client.post("/api/projects", json={"title": "A Book", "author": "Writer"}).json()
        client.patch(f"/api/projects/{project['id']}", json={"content": "# First Chapter\n\nHello world."})
        result = client.post(f"/api/projects/{project['id']}/export/epub").json()
    archive_path = result["path"]
    with zipfile.ZipFile(archive_path) as archive:
        assert archive.namelist()[0] == "mimetype"
        assert archive.read("mimetype") == b"application/epub+zip"
        assert b"A Book" in archive.read("OEBPS/content.opf")


def test_isbn_checksum_and_cover_calculation() -> None:
    assert publishing.isbn_valid("9780306406157")
    assert not publishing.isbn_valid("9780306406158")
    with desktop_client() as client:
        result = client.post("/api/cover/calculate", json={"page_count": 250, "isbn": "9780306406157"})
    assert result.status_code == 200
    data = result.json()
    assert data["spine_width_in"] > 0
    assert re.search(r"<svg.*</svg>", data["barcode_svg"])


def test_import_markdown_and_diff(tmp_path, monkeypatch) -> None:
    initialize_db()
    with desktop_client() as client:
        project = client.post("/api/projects", json={"title": "Diff test"}).json()
        imported = client.post(
            f"/api/projects/{project['id']}/import",
            files={"file": ("draft.md", b"# Chapter one\n\nold paragraph", "text/markdown")},
        )
        assert imported.status_code == 200
        assert "# Chapter one" in imported.json()["content"]
        diff = client.post(
            f"/api/projects/{project['id']}/diff",
            params={"revised_text": "# Chapter one\nnew paragraph"},
        )
    assert diff.status_code == 200
    assert diff.json()["changes"][0]["type"] == "replace"


def test_model_router_and_pdf_export() -> None:
    with desktop_client() as client:
        project = client.post("/api/projects", json={"title": "Print proof", "author": "Writer"}).json()
        client.patch(
            f"/api/projects/{project['id']}",
            json={"content": "# First chapter\n\nA few paragraphs for a local print proof."},
        )
        routes = client.get("/api/model-routes").json()
        assert any(route["task"] == "translation" for route in routes)
        saved = client.put(
            "/api/model-routes/translation",
            json={"engine": "ollama", "model": "qwen2.5:14b"},
        )
        assert saved.json()["model"] == "qwen2.5:14b"
        pdf = client.post(f"/api/projects/{project['id']}/export/pdf")
    assert pdf.status_code == 200
    with open(pdf.json()["path"], "rb") as rendered:
        assert rendered.read(5) == b"%PDF-"


def test_plugin_installer_rejects_non_github_urls() -> None:
    with desktop_client() as client:
        response = client.post(
            "/api/plugins/install",
            json={"url": "https://example.com/owner/repo"},
        )
    assert response.status_code == 400


def test_local_api_rejects_browser_style_unmarked_requests() -> None:
    with TestClient(app) as client:
        response = client.get("/api/projects")
    assert response.status_code == 403


def test_desktop_origin_can_preflight_custom_client_header() -> None:
    with TestClient(app) as client:
        response = client.options(
            "/api/projects",
            headers={
                "Origin": "http://tauri.localhost",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "x-nospine-client",
            },
        )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://tauri.localhost"

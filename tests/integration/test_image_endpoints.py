"""Integration tests for FastAPI static serving, catalog image endpoints, and uploads."""
import pytest
from fastapi.testclient import TestClient

from tests.conftest import make_image_bytes


@pytest.mark.integration
def test_static_product_images_served_over_http(test_client: TestClient) -> None:
    """Both /storage/products/... and /images/products/... serve valid WebP files."""
    resp_storage = test_client.get("/storage/products/MP-BRM-001/01.webp")
    assert resp_storage.status_code == 200
    assert resp_storage.headers["content-type"].startswith("image/webp")
    assert resp_storage.content[:4] == b"RIFF"

    resp_legacy = test_client.get("/images/products/MP-KTM-101/05.webp")
    assert resp_legacy.status_code == 200
    assert resp_legacy.headers["content-type"].startswith("image/webp")
    assert resp_legacy.content[:4] == b"RIFF"


@pytest.mark.integration
def test_product_images_catalog_endpoints(test_client: TestClient) -> None:
    """List, search, lookup by SKU/ID, and 404 envelope work as specified."""
    resp = test_client.get("/api/v1/products/images?page=1&limit=10")
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert len(body["data"]) == 10
    assert body["meta"] == {"page": 1, "limit": 10, "total": 58, "total_pages": 6}
    assert body["request_id"].startswith("req_")

    by_sku = test_client.get("/api/v1/products/images/MP-BRM-001")
    assert by_sku.status_code == 200
    assert by_sku.json()["data"]["frontend_id"] == "prod-01"
    assert len(by_sku.json()["data"]["images"]) == 5

    by_id = test_client.get("/api/v1/products/images/prod-eng-01")
    assert by_id.status_code == 200
    assert by_id.json()["data"]["sku"] == "MP-KTM-101"

    missing = test_client.get("/api/v1/products/images/DOES-NOT-EXIST")
    assert missing.status_code == 404
    err = missing.json()
    assert err["success"] is False
    assert err["error_code"] == "NOT_FOUND"


@pytest.mark.integration
def test_upload_image_and_document_endpoints(test_client: TestClient) -> None:
    """Upload endpoints validate payloads and serve stored files cleanly."""
    png_bytes = make_image_bytes("PNG", (40, 40))
    resp = test_client.post(
        "/api/v1/uploads/image",
        data={"folder": "products"},
        files={"file": ("part.png", png_bytes, "image/png")},
    )
    assert resp.status_code == 200
    uploaded = resp.json()["data"]
    assert uploaded["mime_type"] == "image/png"
    assert uploaded["url"].startswith("/storage/products/")

    served = test_client.get(uploaded["url"])
    assert served.status_code == 200
    assert served.content == png_bytes

    bad_img = test_client.post(
        "/api/v1/uploads/image",
        data={"folder": "products"},
        files={"file": ("fake.png", b"not-an-image", "image/png")},
    )
    assert bad_img.status_code == 400
    assert bad_img.json()["error_code"] == "VALIDATION_ERROR"

    bad_folder = test_client.post(
        "/api/v1/uploads/image",
        data={"folder": "../bad"},
        files={"file": ("part.png", png_bytes, "image/png")},
    )
    assert bad_folder.status_code == 400
    assert bad_folder.json()["error_code"] == "VALIDATION_ERROR"

    doc_resp = test_client.post(
        "/api/v1/uploads/document",
        data={"folder": "invoices"},
        files={"file": ("inv.pdf", b"%PDF-1.4\n1 0 obj\n", "application/pdf")},
    )
    assert doc_resp.status_code == 200
    assert doc_resp.json()["data"]["mime_type"] == "application/pdf"


@pytest.mark.integration
def test_health_endpoints(test_client: TestClient) -> None:
    """Health endpoints report liveness and storage health accurately."""
    live = test_client.get("/health/live")
    assert live.status_code == 200
    assert live.json() == {"status": "alive"}

    health = test_client.get("/health")
    assert health.status_code == 200
    assert health.json()["checks"]["storage"] == "healthy"

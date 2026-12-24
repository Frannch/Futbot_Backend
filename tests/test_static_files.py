from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import STATIC_DIR, app


def test_uploaded_club_photo_is_available_over_http():
    upload_dir = STATIC_DIR / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid4()}.jpg"
    image_path = upload_dir / filename
    image_path.write_bytes(b"test-image")

    try:
        response = TestClient(app).get(f"/static/uploads/{filename}")
    finally:
        image_path.unlink(missing_ok=True)

    assert response.status_code == 200
    assert response.content == b"test-image"

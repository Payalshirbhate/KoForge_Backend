import base64
import hashlib
from io import BytesIO
import os
from pathlib import Path
import sys
from unittest.mock import AsyncMock, patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from dotenv import dotenv_values
from fastapi.testclient import TestClient
from PIL import Image
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

# Configure DATABASE_URL to point to koforge_test_db BEFORE importing app.database
_env = dotenv_values(BACKEND_DIR / ".env")
_base_url, _ = _env["DATABASE_URL"].rsplit("/", 1)
TEST_DATABASE_URL = f"{_base_url}/koforge_test_db"
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.models.user import HRProfile, User
from app.services.auth_service import hash_password
from app.services.rate_limit import track_rate_limiter


test_engine = create_engine(TEST_DATABASE_URL)
TestSessionLocal = sessionmaker(bind=test_engine, autocommit=False, autoflush=False)


def make_django_pbkdf2_hash(password: str, salt: str = "testsalt123", iterations: int = 10000) -> str:
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), iterations)
    b64 = base64.b64encode(digest).decode("ascii").strip()
    return f"pbkdf2_sha256${iterations}${salt}${b64}"


def make_png_bytes() -> bytes:
    buf = BytesIO()
    img = Image.new("RGB", (32, 32), color=(11, 26, 48))
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture(autouse=True)
def isolated_test_env(tmp_path, monkeypatch):
    Base.metadata.create_all(bind=test_engine)

    # Clean tables in koforge_test_db before each test
    with test_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE status_histories, applications, jobs, hr_profiles, users, "
                "contact_enquiries, consultation_requests RESTART IDENTITY CASCADE"
            )
        )

    monkeypatch.setattr(settings, "PUBLIC_UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setattr(settings, "PRIVATE_MEDIA_DIR", str(tmp_path / "private_uploads"))
    track_rate_limiter.reset()

    def override_get_db():
        db = TestSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    yield tmp_path
    app.dependency_overrides.clear()


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def seeded_users():
    db = TestSessionLocal()
    try:
        hr_user = User(
            username="hr_migrated",
            email="hr@koforge.example.com",
            first_name="Priya",
            last_name="Sharma",
            password_hash=make_django_pbkdf2_hash("StrongPass!99"),
            is_staff=True,
            is_superuser=False,
            is_active=True,
        )
        regular_user = User(
            username="regular_user",
            email="user@koforge.example.com",
            first_name="Regular",
            last_name="User",
            password_hash=hash_password("StrongPass!99"),
            is_staff=False,
            is_superuser=False,
            is_active=True,
        )
        db.add_all([hr_user, regular_user])
        db.commit()
        db.refresh(hr_user)
        db.refresh(regular_user)
        return {"hr": hr_user, "regular": regular_user}
    finally:
        db.close()


def login_hr(client: TestClient, username: str = "hr_migrated", password: str = "StrongPass!99") -> dict:
    res = client.post("/api/hr/login/", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return res.json()


def test_hr_login_django_hash_and_permissions(client, seeded_users):
    tokens = login_hr(client)
    assert "access" in tokens and "refresh" in tokens

    # Non-HR user cannot log in to HR portal
    res_reg = client.post(
        "/api/hr/login/",
        json={"username": "regular_user", "password": "StrongPass!99"},
    )
    assert res_reg.status_code == 403

    # Wrong password returns 401
    res_bad = client.post(
        "/api/hr/login/",
        json={"username": "hr_migrated", "password": "WrongPassword1"},
    )
    assert res_bad.status_code == 401

    # Token refresh returns new access token
    res_ref = client.post("/api/token/refresh/", json={"refresh": tokens["refresh"]})
    assert res_ref.status_code == 200
    assert "access" in res_ref.json()


def test_hr_profile_upload_remove_and_password_change(client, seeded_users):
    tokens = login_hr(client)
    headers = {"Authorization": f"Bearer {tokens['access']}"}

    # Get profile
    res_get = client.get("/api/hr/profile/", headers=headers)
    assert res_get.status_code == 200
    assert res_get.json()["username"] == "hr_migrated"

    # Update profile + upload PNG avatar
    res_patch = client.patch(
        "/api/hr/profile/",
        headers=headers,
        data={"first_name": "Priya", "last_name": "Kulkarni", "email": "priya@koforge.example.com"},
        files={"profile_picture": ("avatar.png", make_png_bytes(), "image/png")},
    )
    assert res_patch.status_code == 200, res_patch.text
    body = res_patch.json()
    assert body["last_name"] == "Kulkarni"
    assert "/media/hr_profiles/" in body["profile_picture"]

    # Fetch uploaded avatar via /media/hr_profiles/
    avatar_path = "/" + body["profile_picture"].split("/", 3)[3]
    res_img = client.get(avatar_path)
    assert res_img.status_code == 200

    # Remove profile picture
    res_remove = client.patch(
        "/api/hr/profile/",
        headers=headers,
        data={"remove_profile_picture": "true"},
    )
    assert res_remove.status_code == 200
    assert res_remove.json()["profile_picture"] is None

    # Change password & verify login with new password
    res_pw = client.post(
        "/api/hr/change-password/",
        headers=headers,
        json={"old_password": "StrongPass!99", "new_password": "NewSecurePass!2026"},
    )
    assert res_pw.status_code == 200, res_pw.text
    new_tokens = login_hr(client, "hr_migrated", "NewSecurePass!2026")
    assert "access" in new_tokens


def test_jobs_lifecycle_and_delete_protection(client, seeded_users):
    tokens = login_hr(client)
    headers = {"Authorization": f"Bearer {tokens['access']}"}

    # Create draft job
    res_draft = client.post(
        "/api/jobs/",
        headers=headers,
        json={
            "job_code": "KF-ENG-101",
            "title": "Mechanical Design Engineer",
            "department": "Engineering",
            "location": "Pune, Maharashtra",
            "employment_type": "Full-time",
            "experience_level": "2-5 yrs",
            "key_skills": "SolidWorks, GD&T",
            "description": "Design industrial conveyor assemblies.",
            "requirements": "BE Mechanical, 2+ years experience.",
            "status": "draft",
        },
    )
    assert res_draft.status_code == 201, res_draft.text
    draft_id = res_draft.json()["id"]

    # Public cannot see draft job
    res_pub_list = client.get("/api/jobs/")
    assert res_pub_list.status_code == 200
    assert len(res_pub_list.json()) == 0
    assert client.get(f"/api/jobs/{draft_id}/").status_code == 404

    # HR sees draft job
    assert len(client.get("/api/jobs/", headers=headers).json()) == 1

    # Publish job
    res_pub = client.patch(f"/api/jobs/{draft_id}/", headers=headers, json={"status": "published"})
    assert res_pub.status_code == 200
    assert res_pub.json()["status"] == "published"
    assert len(client.get("/api/jobs/").json()) == 1

    # Delete job with no applications succeeds
    assert client.delete(f"/api/jobs/{draft_id}/", headers=headers).status_code == 204


@patch("app.routers.applications.send_application_confirmation", return_value=True)
@patch("app.routers.applications.send_hr_new_application_alert", return_value=True)
@patch("app.routers.applications.send_status_update_email", return_value=True)
def test_application_submission_validation_tracking_and_hr_flow(
    mock_status_mail,
    mock_hr_mail,
    mock_confirm_mail,
    client,
    seeded_users,
):
    tokens = login_hr(client)
    headers = {"Authorization": f"Bearer {tokens['access']}"}

    job_res = client.post(
        "/api/jobs/",
        headers=headers,
        json={
            "job_code": "KF-SW-201",
            "title": "Full-Stack Developer",
            "department": "Software & Technology",
            "location": "Pune / Hybrid",
            "employment_type": "Full-time",
            "experience_level": "2-5 yrs",
            "key_skills": "React, FastAPI, PostgreSQL",
            "description": "Build industrial software.",
            "requirements": "Python & React.",
            "status": "published",
        },
    )
    job_id = job_res.json()["id"]

    valid_pdf = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF"
    fake_pdf = b"MZ\x90\x00\x03\x00\x00\x00"

    # Reject fake PDF magic bytes
    bad_file_res = client.post(
        "/api/applications/",
        data={
            "job": str(job_id),
            "candidate_name": "Aarav Patel",
            "email": "aarav@example.com",
            "phone": "9876543210",
            "total_experience": "3",
            "consent": "true",
        },
        files={"resume": ("malicious.pdf", fake_pdf, "application/pdf")},
    )
    assert bad_file_res.status_code == 400

    # Reject missing consent
    no_consent_res = client.post(
        "/api/applications/",
        data={
            "job": str(job_id),
            "candidate_name": "Aarav Patel",
            "email": "aarav@example.com",
            "phone": "9876543210",
            "total_experience": "3",
            "consent": "false",
        },
        files={"resume": ("resume.pdf", valid_pdf, "application/pdf")},
    )
    assert no_consent_res.status_code == 400

    # Valid submission with all KoForge fields
    ok_res = client.post(
        "/api/applications/",
        data={
            "job": str(job_id),
            "candidate_name": "Aarav Patel",
            "email": "Aarav@Example.com",
            "phone": "9876543210",
            "total_experience": "3.5",
            "current_company": "TechWorks India",
            "portfolio_url": "https://linkedin.com/in/aarav-patel",
            "cover_note": "Excited to contribute to KoForge CMS.",
            "consent": "true",
        },
        files={"resume": ("aarav_resume.pdf", valid_pdf, "application/pdf")},
    )
    assert ok_res.status_code == 201, ok_res.text
    created = ok_res.json()
    tracking_id = created["tracking_id"]
    app_id = created["id"]
    assert tracking_id.startswith("HIR-")
    assert created["total_experience"] == 3.5
    assert created["current_company"] == "TechWorks India"
    assert created["consent"] is True
    mock_confirm_mail.assert_called_once()
    mock_hr_mail.assert_called_once()

    # Duplicate email for same job rejected
    dup_res = client.post(
        "/api/applications/",
        data={
            "job": str(job_id),
            "candidate_name": "Aarav Patel",
            "email": "aarav@example.com",
            "phone": "9876543210",
            "total_experience": "3.5",
            "consent": "true",
        },
        files={"resume": ("aarav_resume.pdf", valid_pdf, "application/pdf")},
    )
    assert dup_res.status_code == 400

    # Job with existing application cannot be deleted
    del_job_res = client.delete(f"/api/jobs/{job_id}/", headers=headers)
    assert del_job_res.status_code == 400

    # HR updates status with internal_note and candidate_note
    status_res = client.patch(
        f"/api/hr/applications/{app_id}/status/",
        headers=headers,
        json={
            "status": "shortlisted",
            "candidate_note": "Invited for technical round.",
            "internal_note": "Strong FastAPI background - confidential.",
        },
    )
    assert status_res.status_code == 200
    mock_status_mail.assert_called_once()

    # Candidate tracking returns history WITHOUT internal_note
    track_res = client.post(
        "/api/track/",
        json={"tracking_id": tracking_id, "email": "aarav@example.com"},
    )
    assert track_res.status_code == 200
    track_data = track_res.json()
    assert track_data["status"] == "shortlisted"
    assert track_data["job"]["title"] == "Full-Stack Developer"
    assert len(track_data["status_history"]) == 2
    for entry in track_data["status_history"]:
        assert "internal_note" not in entry

    # Resume download requires HR auth
    assert client.get(f"/api/hr/applications/{app_id}/resume/").status_code == 401
    dl_res = client.get(f"/api/hr/applications/{app_id}/resume/", headers=headers)
    assert dl_res.status_code == 200
    assert dl_res.content.startswith(b"%PDF")

    # HR deletes application and resume file is removed
    del_app_res = client.delete(f"/api/hr/applications/{app_id}/", headers=headers)
    assert del_app_res.status_code == 204
    assert client.get(f"/api/hr/applications/{app_id}/resume/", headers=headers).status_code == 404


def test_existing_koforge_endpoints_regression(client):
    assert client.get("/api/health").status_code == 200

    with (
        patch("app.routers.contact.verify_recaptcha", new=AsyncMock(return_value=True)),
        patch("app.routers.contact.send_email", return_value=True),
    ):
        contact_res = client.post(
            "/api/contact",
            json={
                "full_name": "Rohan Patil",
                "email": "rohan@sahyadri.example.com",
                "phone": "9876543210",
                "company": "Sahyadri Auto",
                "subject": "Sales",
                "message": "Interested in conveyor automation for our Pune plant.",
                "consent": True,
                "recaptcha_token": "dummy-token",
            },
        )
        assert contact_res.status_code == 201, contact_res.text

    with (
        patch("app.routers.consultation.verify_recaptcha", new=AsyncMock(return_value=True)),
        patch("app.routers.consultation.send_email", return_value=True),
    ):
        consult_res = client.post(
            "/api/consultation",
            json={
                "required_service": "Conveyor Management Systems",
                "industry_type": "Automotive",
                "conveyor_types": ["Belt", "Roller"],
                "conveyor_lines": 12,
                "expected_timeline": "1-3 months",
                "project_requirements": "Need real-time speed and vibration monitoring.",
                "contact_name_designation": "Rohan Patil, Operations Head",
                "company": "Sahyadri Auto Components",
                "business_email": "rohan@sahyadri.example.com",
                "phone": "9876543210",
                "city_state": "Pune, Maharashtra",
                "preferred_mode": "Video call",
                "recaptcha_token": "dummy-token",
            },
        )
        assert consult_res.status_code == 201, consult_res.text


def test_contact_and_consultation_validation_and_attachments(client, tmp_path):
    # Invalid reCAPTCHA rejected
    with patch("app.routers.contact.verify_recaptcha", side_effect=__import__("fastapi").HTTPException(status_code=400, detail="reCAPTCHA verification failed.")):
        bad_cap = client.post(
            "/api/contact",
            json={
                "full_name": "Rohan Patil",
                "email": "rohan@example.com",
                "subject": "General",
                "message": "Interested in conveyor systems.",
                "consent": True,
                "recaptcha_token": "bad",
            },
        )
        assert bad_cap.status_code == 400

    # Invalid phone & missing consent rejected on Contact
    with patch("app.routers.contact.verify_recaptcha", new=AsyncMock(return_value=True)):
        bad_contact = client.post(
            "/api/contact",
            json={
                "full_name": "Rohan",
                "email": "rohan@example.com",
                "phone": "12345",
                "subject": "General",
                "message": "Short",
                "consent": False,
                "recaptcha_token": "ok",
            },
        )
        assert bad_contact.status_code == 422

    # Consultation multipart attachment validation (valid PDF vs invalid .txt vs >10MB)
    import json as _json
    import app.services.file_upload as file_upload

    orig_base_dir = file_upload.BASE_DIR
    orig_upload_dir = file_upload.UPLOAD_DIR
    file_upload.BASE_DIR = tmp_path
    file_upload.UPLOAD_DIR = tmp_path / "consult_uploads"
    try:
        valid_payload = {
            "required_service": "Conveyor Automation",
            "industry_type": "Manufacturing & Assembly",
            "conveyor_types": ["Belt"],
            "conveyor_lines": 5,
            "expected_timeline": "1-3 months",
            "project_requirements": "Need PLC automation for 5 lines.",
            "contact_name_designation": "Rohan Patil, Manager",
            "company": "Sahyadri Auto",
            "business_email": "rohan@example.com",
            "phone": "9876543210",
            "city_state": "Pune, Maharashtra",
            "preferred_mode": "Phone call",
            "recaptcha_token": "dummy",
        }
        with (
            patch("app.routers.consultation.verify_recaptcha", new=AsyncMock(return_value=True)),
            patch("app.routers.consultation.send_email", return_value=True),
        ):
            # Reject invalid .txt attachment
            bad_ext = client.post(
                "/api/consultation",
                data={"data": _json.dumps(valid_payload)},
                files={"attachment": ("notes.txt", b"hello", "text/plain")},
            )
            assert bad_ext.status_code == 400

            # Reject oversized >10MB attachment
            big_pdf = b"%PDF-1.4\n" + (b"0" * (10 * 1024 * 1024 + 100))
            too_big = client.post(
                "/api/consultation",
                data={"data": _json.dumps(valid_payload)},
                files={"attachment": ("huge.pdf", big_pdf, "application/pdf")},
            )
            assert too_big.status_code == 413

            # Reject 'Not sure' combined with other conveyor types
            bad_combo = {**valid_payload, "conveyor_types": ["Belt", "Not sure"]}
            combo_res = client.post("/api/consultation", json=bad_combo)
            assert combo_res.status_code == 422

            # Accept valid PDF attachment
            ok_att = client.post(
                "/api/consultation",
                data={"data": _json.dumps(valid_payload)},
                files={"attachment": ("layout.pdf", b"%PDF-1.4\n%%EOF", "application/pdf")},
            )
            assert ok_att.status_code == 201, ok_att.text
    finally:
        file_upload.BASE_DIR = orig_base_dir
        file_upload.UPLOAD_DIR = orig_upload_dir


def test_security_auth_restrictions_and_tracking_case_insensitivity(client, seeded_users):
    # Unauthenticated access to HR endpoints returns 401
    assert client.get("/api/hr/profile/").status_code == 401
    assert client.get("/api/hr/applications/").status_code == 401
    assert client.post("/api/jobs/", json={"title": "X", "description": "Y"}).status_code == 401

    # Regular (non-HR) user JWT cannot access HR endpoints even if forged/tested
    from app.services.auth_service import create_access_token
    reg_token = create_access_token(seeded_users["regular"])
    reg_headers = {"Authorization": f"Bearer {reg_token}"}
    assert client.get("/api/hr/profile/", headers=reg_headers).status_code == 403
    assert client.get("/api/hr/applications/", headers=reg_headers).status_code == 403
    assert client.post("/api/jobs/", headers=reg_headers, json={"title": "X", "description": "Y"}).status_code == 403

    tokens = login_hr(client)
    hr_headers = {"Authorization": f"Bearer {tokens['access']}"}

    # Disguised GIF image uploaded as image/png rejected by Pillow format verification
    gif_bytes = b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
    bad_img = client.patch(
        "/api/hr/profile/",
        headers=hr_headers,
        files={"profile_picture": ("evil.png", gif_bytes, "image/png")},
    )
    assert bad_img.status_code == 400

    # Create job, submit application, track with lowercase tracking ID
    job_res = client.post(
        "/api/jobs/",
        headers=hr_headers,
        json={
            "title": "Control Engineer",
            "department": "Engineering",
            "location": "Pune",
            "description": "PLC work",
            "status": "published",
        },
    )
    job_id = job_res.json()["id"]

    with (
        patch("app.routers.applications.send_application_confirmation", return_value=True),
        patch("app.routers.applications.send_hr_new_application_alert", return_value=True),
    ):
        app_res = client.post(
            "/api/applications/",
            data={
                "job": str(job_id),
                "candidate_name": "Neha Joshi",
                "email": "neha@example.com",
                "phone": "9876543210",
                "total_experience": "2",
                "consent": "true",
            },
            files={"resume": ("neha.pdf", b"%PDF-1.4\n%%EOF", "application/pdf")},
        )
    assert app_res.status_code == 201
    tracking_id = app_res.json()["tracking_id"]

    # Case-insensitive tracking ID & email lookup
    track_lower = client.post(
        "/api/track/",
        json={"tracking_id": tracking_id.lower(), "email": "NEHA@EXAMPLE.COM"},
    )
    assert track_lower.status_code == 200
    assert track_lower.json()["tracking_id"] == tracking_id

    # Non-existent tracking ID returns 404
    assert client.post("/api/track/", json={"tracking_id": "HIR-2099-9999-XXXX", "email": "neha@example.com"}).status_code == 404

    # Weak password change rejected
    weak_pw = client.post(
        "/api/hr/change-password/",
        headers=hr_headers,
        json={"old_password": "StrongPass!99", "new_password": "123"},
    )
    assert weak_pw.status_code == 400

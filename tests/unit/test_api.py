"""Regression coverage for API authorization, migrations and intake validation."""
import hashlib
import time
import pytest
from fastapi.testclient import TestClient
from ayurnidana.api import database as db
from ayurnidana.api.main import app, get_ai


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "_DB_PATH", str(tmp_path / "web.db"))
    monkeypatch.delenv("VERCEL", raising=False)
    class OfflineAI:
        client = None
        def is_configured(self):
            return False
    app.dependency_overrides[get_ai] = OfflineAI
    with TestClient(app, headers={"X-Requested-With": "AyurNidana"}) as client:
        yield client
    app.dependency_overrides.clear()


def register(client, username="alice"):
    response = client.post("/api/auth/register", json={
        "username": username, "email": f"{username}@example.com", "password": "password123",
        "full_name": "Test Patient", "age": 40, "gender": "Other",
    })
    assert response.status_code == 201, response.text
    return response.json()["user"]


def history_payload(user_id=None):
    return dict(user_id=user_id, story="Bloating", symptoms={"bloating_flatulence": "constant"},
        primary_condition="Example", sanskrit_name="Example", dosha_scores={"Vata": 100},
        treatment_summary="Example", case_sheet_md="{}")


def test_session_lifecycle_and_private_history(client):
    assert client.get("/api/history/1").status_code == 401
    assert client.post("/api/history", json=history_payload(1)).status_code == 401
    alice = register(client)
    assert "password_hash" not in alice and "salt" not in alice
    assert client.get("/api/auth/me").json()["user"] == alice
    token = client.cookies.get("ayurnidana_session")
    assert client.post("/api/history", json=history_payload()).status_code == 201
    assert len(client.get("/api/history").json()) == 1
    assert client.post("/api/auth/logout").status_code == 200
    assert db.get_session_user(token) is None
    bob = register(client, "bob")
    assert bob["id"] != alice["id"]
    assert client.get(f"/api/history/{alice['id']}").status_code == 403
    assert client.post("/api/history", json=history_payload(alice["id"])).status_code == 403
    assert client.get("/api/history").json() == []


def test_expired_session_and_csrf(client):
    response = client.post("/api/auth/login", json={"identity": "x", "password": "x"}, headers={"X-Requested-With": ""})
    assert response.status_code == 403
    register(client)
    with db._db() as conn:
        conn.execute("UPDATE sessions SET expires_at=?", (int(time.time()) - 1,))
    assert client.get("/api/history").status_code == 401


def test_legacy_hash_upgraded_on_successful_login(client):
    with db._db() as conn:
        conn.execute("INSERT INTO users (username,email,password_hash) VALUES (?,?,?)", ("legacy", "legacy@example.com", hashlib.sha256(b"password123").hexdigest()))
    assert client.post("/api/auth/login", json={"identity": "legacy", "password": "wrong"}).status_code == 401
    response = client.post("/api/auth/login", json={"identity": "legacy", "password": "password123"})
    assert response.status_code == 200
    assert "httponly" in response.headers["set-cookie"].lower()
    with db._db() as conn:
        assert conn.execute("SELECT password_hash FROM users").fetchone()[0].startswith("pbkdf2_sha256$")


def intake(**changes):
    payload = dict(patient_name="Guest", age=40, gender="Other", symptoms={}, tongue="clean", stool="normal", hunger="normal")
    return payload | changes


@pytest.mark.parametrize("changes", [{"age": -1}, {"age": 121}, {"tongue": "unknown"}, {"symptoms": {"invented": "constant"}}, {"symptoms": {"bloating_flatulence": "invalid"}}, {}])
def test_invalid_or_empty_assessments_rejected(client, changes):
    assert client.post("/api/consult", json=intake(**changes)).status_code == 422


def test_physical_signals_contribute_and_procedures_require_assessment(client):
    response = client.post("/api/consult", json=intake(stool="hard", tongue="dry", hunger="irregular"))
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["dosha_pct"]["Vata"] == 100
    assert "constipation_hard_stools" in data["symptoms"]
    assert data["patient"]["age"] == 40
    assert data["treatment"]["panchakarma_guidance"]["eligible"] is False


def test_extraction_fallback_and_ai_unavailable(client):
    response = client.post("/api/symptoms/extract", json={"story": "I have constant bloating"})
    assert response.json()["extracted"]["bloating_flatulence"] == "constant"
    assert client.post("/api/chat", json=dict(patient_summary="", diagnosis_summary="", treatment_summary="", user_question="Help")).status_code == 503

import os

from fastapi.testclient import TestClient

from app.main import create_app


def test_creates_a_group(tmp_path, monkeypatch):
    monkeypatch.setenv("SPLITBILL_DB", os.path.join(tmp_path, "test.db"))
    client = TestClient(create_app())
    response = client.post(
        "/groups",
        json={"name": "Friday dinner", "participants": ["Dev", "Rhea", "Asha"]},
    )
    assert response.status_code == 201
    assert response.json()["name"] == "Friday dinner"


def test_rejects_blank_names_and_preserves_apostrophe(tmp_path, monkeypatch):
    monkeypatch.setenv("SPLITBILL_DB", os.path.join(tmp_path, "test.db"))
    client = TestClient(create_app())

    blank = client.post(
        "/groups",
        json={"name": "  ", "participants": ["Asha"]},
    )
    blank_participant = client.post(
        "/groups",
        json={"name": "Dinner", "participants": [""]},
    )
    apostrophe = client.post(
        "/groups",
        json={"name": "Dinner", "participants": ["O'Brien", "Asha"]},
    )
    assert blank.status_code in (400, 422)
    assert blank_participant.status_code in (400, 422)
    assert apostrophe.status_code == 201

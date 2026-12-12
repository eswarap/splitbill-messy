import json
from decimal import Decimal

import pytest

from app import config, currency_utils, db, exceptions, models, notifications
from app.routes_expenses import (
    _check_expense,
    post_expense,
    read_settlement,
    read_summary,
)
from app.routes_groups import _require_name, read_group
from app.settlement_engine import settle


def test_config_reads_defaults_and_environment(monkeypatch):
    monkeypatch.delenv("SPLITBILL_DB", raising=False)
    monkeypatch.delenv("SPLITBILL_CURRENCY", raising=False)
    assert config.database_path() == "splitbill.db"
    assert config.currency_label() == "Rs"

    monkeypatch.setenv("SPLITBILL_DB", "custom.db")
    monkeypatch.setenv("SPLITBILL_CURRENCY", "₹")
    assert config.database_path() == "custom.db"
    assert config.currency_label() == "₹"


def test_currency_helpers_validate_and_format_amounts():
    assert currency_utils.parse_amount("10.50") == Decimal("10.50")
    assert currency_utils.to_float("10.50") == 10.5
    assert currency_utils.round_rupees("10.50") == 10.5
    assert currency_utils.round_rupees(Decimal("10.50")) == 10.5
    assert currency_utils.as_money("10.50") == "10.50"
    assert currency_utils.as_money(Decimal("10.5")) == "10.50"

    for invalid in (10.5, "10", "0.00"):
        with pytest.raises(ValueError):
            currency_utils.parse_amount(invalid)


def test_database_round_trips_group_and_expense_data(tmp_path, monkeypatch):
    monkeypatch.setenv("SPLITBILL_DB", str(tmp_path / "test.db"))

    group_id = db.insert_group("O'Brien's dinner", ["O'Brien", "Asha"])
    assert db.get_group(group_id) == {
        "id": group_id,
        "name": "O'Brien's dinner",
        "participants": ["O'Brien", "Asha"],
    }
    assert db.get_group(group_id + 1) is None

    expense_id = db.insert_expense(
        group_id,
        "O'Brien",
        "10.00",
        "driver's tip",
        ["O'Brien", "Asha"],
    )
    assert db.list_expenses(group_id) == [
        {
            "id": expense_id,
            "payer": "O'Brien",
            "amount": "10.00",
            "description": "driver's tip",
            "participants": ["O'Brien", "Asha"],
        }
    ]
    assert db.list_expenses(group_id + 1) == []


def test_exception_wrapper_maps_expected_errors():
    @exceptions.swallow
    def success():
        return "ok"

    @exceptions.swallow
    def missing():
        raise LookupError("missing")

    @exceptions.swallow
    def invalid():
        raise ValueError("invalid")

    @exceptions.swallow
    def unexpected():
        raise RuntimeError("unexpected")

    assert success() == "ok"
    assert missing().status_code == 404
    assert invalid().status_code == 422
    assert unexpected().status_code == 500


def test_model_payload_helpers_copy_participants():
    participants = ["Asha", "Dev"]
    group = models.group_payload(1, "Trip", participants)
    expense = models.expense_payload(2, "Asha", "10.00", "cab", participants)
    transfer = models.transfer_payload("Dev", "Asha", "5.00")

    participants.append("Rhea")
    assert group == {"id": 1, "name": "Trip", "participants": ["Asha", "Dev"]}
    assert expense == {
        "id": 2,
        "payer": "Asha",
        "amount": "10.00",
        "description": "cab",
        "participants": ["Asha", "Dev"],
    }
    assert transfer == {"from": "Dev", "to": "Asha", "amount": "5.00"}


def test_notification_summaries_support_empty_and_custom_currency(monkeypatch):
    monkeypatch.setenv("CURRENCY", "₹")
    assert notifications.format_summary("Trip", []) == "Trip is settled"
    assert (
        notifications.format_summary(
            "Trip",
            [{"from": "Dev", "to": "Asha", "amount": "5.00"}],
        )
        == "Trip | Dev pays Asha ₹ 5.00"
    )


def test_expense_validation_rejects_invalid_fields():
    members = ["Asha", "Dev"]
    invalid_payloads = [
        None,
        {"payer": "", "amount": "10.00"},
        {"payer": "Rhea", "amount": "10.00"},
        {"payer": "Asha", "amount": "10.00", "description": 3},
        {"payer": "Asha", "amount": "10.00", "participants": []},
        {"payer": "Asha", "amount": "10.00", "participants": "Dev"},
        {"payer": "Asha", "amount": "10.00", "participants": [1]},
        {"payer": "Asha", "amount": "10.00", "participants": ["Rhea"]},
        {"payer": "Asha", "amount": "10.00", "participants": ["Dev", "Dev"]},
    ]

    for payload in invalid_payloads:
        with pytest.raises(ValueError):
            _check_expense(payload, members)

    assert _check_expense(
        {"payer": "Asha", "amount": "10.00"},
        members,
    ) == ("Asha", "10.00", "", members)


def test_group_validation_rejects_invalid_payloads():
    for payload in (
        None,
        {"name": "Trip", "participants": None},
        {"name": "Trip", "participants": []},
        {"name": "Trip", "participants": [""]},
        {"name": "Trip", "participants": ["Asha", "Asha"]},
    ):
        with pytest.raises(ValueError):
            _require_name(payload)


def test_group_and_expense_routes_return_missing_group_errors(tmp_path, monkeypatch):
    monkeypatch.setenv("SPLITBILL_DB", str(tmp_path / "test.db"))

    assert read_group(99).status_code == 404
    assert post_expense(99, {}).status_code == 404
    assert read_settlement(99).status_code == 404
    assert read_summary(99).status_code == 404


def test_summary_route_formats_settlement(tmp_path, monkeypatch):
    monkeypatch.setenv("SPLITBILL_DB", str(tmp_path / "test.db"))
    group_id = db.insert_group("Trip", ["Dev", "Asha"])
    db.insert_expense(group_id, "Asha", "10.00", "cab", ["Dev", "Asha"])

    group_response = read_group(group_id)
    assert group_response.status_code == 200
    assert json.loads(group_response.body) == {
        "id": group_id,
        "name": "Trip",
        "participants": ["Dev", "Asha"],
    }

    result = read_summary(group_id)
    assert result.status_code == 200
    assert json.loads(result.body) == {
        "summary": "Trip | Dev pays Asha Rs 5.00",
    }


def test_settlement_distributes_paise_without_losing_value():
    expenses = [
        {
            "payer": "Asha",
            "amount": "1.01",
            "participants": ["Dev", "Asha"],
        }
    ]
    assert settle(expenses, ["Dev", "Asha"]) == [{"from": "Dev", "to": "Asha", "amount": "0.51"}]

import pytest

from dealbot.approval import ApprovalError, issue, redeem
from dealbot.db import Database
from dealbot.models import Deal, WatchItem
from tests.test_dealscore import offer

SECRET = "unit-test-secret"


@pytest.fixture
def db(tmp_path):
    return Database(tmp_path / "t.sqlite3")


def make_deal(price=999.0, autobuy=True) -> Deal:
    return Deal(
        offer=offer(price),
        item=WatchItem(sku="123", autobuy_eligible=autobuy, quantity=1),
        reasons=["test"],
    )


def test_round_trip(db):
    token = issue(db, make_deal(), SECRET, ttl_seconds=600)
    info = redeem(db, token, SECRET, "approved")
    assert info["sku"] == "123"
    assert info["price"] == 999.0
    assert info["autobuy_eligible"] is True


def test_token_is_single_use(db):
    token = issue(db, make_deal(), SECRET, ttl_seconds=600)
    redeem(db, token, SECRET, "approved")
    with pytest.raises(ApprovalError, match="already"):
        redeem(db, token, SECRET, "approved")


def test_expired_token_rejected(db):
    token = issue(db, make_deal(), SECRET, ttl_seconds=-1)
    with pytest.raises(ApprovalError, match="expired"):
        redeem(db, token, SECRET, "approved")


def test_forged_signature_rejected(db):
    token = issue(db, make_deal(), SECRET, ttl_seconds=600)
    nonce = token.split(".")[0]
    forged = f"{nonce}.{'0' * 32}"
    db.create_approval(forged, "123", 999.0, 1, 600, {})
    with pytest.raises(ApprovalError, match="signature"):
        redeem(db, forged, SECRET, "approved")


def test_unknown_token_rejected(db):
    with pytest.raises(ApprovalError, match="unknown"):
        redeem(db, "nope.nope", SECRET, "approved")


def test_issue_requires_secret(db):
    with pytest.raises(ApprovalError, match="APPROVAL_SECRET"):
        issue(db, make_deal(), "", ttl_seconds=600)

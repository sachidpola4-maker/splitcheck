import base64
import json
import sqlite3
import threading

import pytest
from fastapi.testclient import TestClient

from app.main import DEMO_RECEIPT, create_app, encode_receipt

GOOD_CARD = "4242 4242 4242 4242"
DECLINED_CARD = "4000000000000002"

DINNER = {
    "title": "Friday dinner",
    "items": [
        {"name": "Burger", "price_cents": 1200},
        {"name": "Salad", "price_cents": 800},
        {"name": "Fries", "price_cents": 600},
    ],
    "tax_cents": 208,
    "tip_cents": 520,
}


@pytest.fixture
def db_path(tmp_path):
    return str(tmp_path / "test.db")


@pytest.fixture
def client(db_path):
    return TestClient(create_app(db_path))


def new_bill(client, **changes):
    response = client.post("/api/bills", json=DINNER | changes)
    assert response.status_code == 201
    return response.json()


def join(client, bill, name):
    return client.post(f"/api/bills/{bill['id']}/people", json={"name": name}).json()


def claim(client, bill, person, item_index, claimed=True):
    body = {"person_id": person["id"], "item_id": bill["items"][item_index]["id"], "claimed": claimed}
    return client.post(f"/api/bills/{bill['id']}/claims", json=body)


def locked_dinner(client):
    """Ana has the burger, Ben the salad, they share the fries. Then lock."""
    bill = new_bill(client)
    ana, ben = join(client, bill, "Ana"), join(client, bill, "Ben")
    claim(client, bill, ana, 0)
    claim(client, bill, ben, 1)
    claim(client, bill, ana, 2)
    claim(client, bill, ben, 2)
    bill = client.post(f"/api/bills/{bill['id']}/lock").json()
    requests = {r["person_id"]: r for r in bill["requests"]}
    return bill, requests[ana["id"]], requests[ben["id"]]


def pay(client, request, card=GOOD_CARD, key=None):
    headers = {"Idempotency-Key": key} if key else {}
    return client.post(f"/api/requests/{request['id']}/pay", json={"card_number": card}, headers=headers)


# --------------------------------------------------------------- creating

def test_create_bill(client):
    bill = new_bill(client)
    assert bill["status"] == "open"
    assert bill["subtotal_cents"] == 2600
    assert bill["total_cents"] == 3328
    assert [item["name"] for item in bill["items"]] == ["Burger", "Salad", "Fries"]
    assert client.get(f"/api/bills/{bill['id']}").json() == bill


def test_bill_validation(client):
    def post(**changes):
        return client.post("/api/bills", json=DINNER | changes).status_code

    assert post(items=[]) == 422                                        # needs an item
    assert post(items=[{"name": "Free", "price_cents": 0}]) == 422       # price must be positive
    assert post(items=[{"name": "Soda", "price_cents": 2.5}]) == 422     # cents are whole numbers
    assert post(tip_cents=-1) == 422
    assert post(title="") == 422


def test_unknown_bill_is_404(client):
    assert client.get("/api/bills/nope").status_code == 404
    assert client.get("/api/bills/nope/qr.svg").status_code == 404


# --------------------------------------------------- joining and claiming

def test_join_and_rejoin_with_same_name(client):
    bill = new_bill(client)
    first = join(client, bill, "  Ana ")
    again = join(client, bill, "ana")
    assert first == again == {"id": first["id"], "name": "Ana"}
    assert len(client.get(f"/api/bills/{bill['id']}").json()["people"]) == 1


def test_blank_name_is_rejected(client):
    bill = new_bill(client)
    assert client.post(f"/api/bills/{bill['id']}/people", json={"name": "   "}).status_code == 400


def test_shares_update_as_people_claim(client):
    bill = new_bill(client)
    ana, ben = join(client, bill, "Ana"), join(client, bill, "Ben")

    # Nothing claimed yet: everything is shared evenly.
    shares = client.get(f"/api/bills/{bill['id']}").json()["shares"]
    assert shares[str(ana["id"])]["total"] == shares[str(ben["id"])]["total"] == 1664

    claim(client, bill, ana, 0)
    claim(client, bill, ben, 1)
    claim(client, bill, ana, 2)
    shares = claim(client, bill, ben, 2).json()["shares"]
    assert shares[str(ana["id"])] == {"subtotal": 1500, "tax": 120, "tip": 300, "total": 1920}
    assert shares[str(ben["id"])] == {"subtotal": 1100, "tax": 88, "tip": 220, "total": 1408}


def test_unclaim_and_double_claim(client):
    bill = new_bill(client)
    ana = join(client, bill, "Ana")
    claim(client, bill, ana, 0)
    assert claim(client, bill, ana, 0).status_code == 200           # claiming twice is harmless
    state = claim(client, bill, ana, 0, claimed=False).json()
    assert state["items"][0]["claimed_by"] == []


def test_cannot_claim_for_another_bills_person_or_item(client):
    bill, other = new_bill(client), new_bill(client)
    ana, outsider = join(client, bill, "Ana"), join(client, other, "Zed")
    assert claim(client, bill, outsider, 0).status_code == 404
    body = {"person_id": ana["id"], "item_id": other["items"][0]["id"], "claimed": True}
    assert client.post(f"/api/bills/{bill['id']}/claims", json=body).status_code == 404


# ---------------------------------------------------------------- locking

def test_lock_creates_one_request_per_person_for_their_exact_share(client):
    bill, ana_request, ben_request = locked_dinner(client)
    assert bill["status"] == "locked"
    assert ana_request["amount_cents"] == 1920
    assert ben_request["amount_cents"] == 1408
    assert ana_request["amount_cents"] + ben_request["amount_cents"] == bill["total_cents"]
    assert {r["status"] for r in bill["requests"]} == {"requested"}


def test_lock_needs_people_and_happens_once(client):
    bill = new_bill(client)
    assert client.post(f"/api/bills/{bill['id']}/lock").json()["error"]["code"] == "no_people"
    join(client, bill, "Ana")
    assert client.post(f"/api/bills/{bill['id']}/lock").status_code == 200
    assert client.post(f"/api/bills/{bill['id']}/lock").json()["error"]["code"] == "bill_locked"


def test_locked_bill_cannot_change(client):
    bill, _, _ = locked_dinner(client)
    ana = bill["people"][0]
    assert claim(client, bill, ana, 1).json()["error"]["code"] == "bill_locked"
    late = client.post(f"/api/bills/{bill['id']}/people", json={"name": "Latecomer"})
    assert late.json()["error"]["code"] == "bill_locked"
    # Someone already on the bill can still "join" again to get back in.
    assert join(client, bill, "Ana") == ana


def test_person_who_owes_nothing_gets_no_request(client):
    bill = new_bill(client)
    ana, ben = join(client, bill, "Ana"), join(client, bill, "Ben")
    for index in range(3):
        claim(client, bill, ana, index)
    locked = client.post(f"/api/bills/{bill['id']}/lock").json()
    assert [r["person_id"] for r in locked["requests"]] == [ana["id"]]
    assert locked["requests"][0]["amount_cents"] == locked["total_cents"]


# ----------------------------------------------------------------- paying

def test_paying_every_request_settles_the_bill(client):
    bill, ana_request, ben_request = locked_dinner(client)

    paid = pay(client, ana_request)
    assert paid.status_code == 200
    assert paid.json()["status"] == "paid"
    assert paid.json()["card_last4"] == "4242"

    state = client.get(f"/api/bills/{bill['id']}").json()
    assert state["status"] == "locked"            # Ben still owes
    assert state["paid_cents"] == 1920

    pay(client, ben_request)
    state = client.get(f"/api/bills/{bill['id']}").json()
    assert state["status"] == "settled"
    assert state["paid_cents"] == state["total_cents"]


def test_declined_card_can_be_retried(client):
    bill, ana_request, _ = locked_dinner(client)
    declined = pay(client, ana_request, card=DECLINED_CARD)
    assert declined.status_code == 402
    assert declined.json()["error"]["code"] == "card_declined"
    assert client.get(f"/api/bills/{bill['id']}").json()["paid_cents"] == 0
    assert pay(client, ana_request).status_code == 200


def test_invalid_card_number(client):
    _, ana_request, _ = locked_dinner(client)
    response = pay(client, ana_request, card="4242 4242 4242 4241")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_card_number"


def test_cannot_pay_twice(client):
    bill, ana_request, _ = locked_dinner(client)
    assert pay(client, ana_request, key="tap-1").status_code == 200
    second = pay(client, ana_request, key="tap-2")       # a different attempt
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "already_paid"
    assert pay(client, ana_request).status_code == 409   # no key at all
    assert client.get(f"/api/bills/{bill['id']}").json()["paid_cents"] == 1920


def test_retry_with_same_idempotency_key_returns_original_answer(client):
    _, ana_request, _ = locked_dinner(client)
    first = pay(client, ana_request, key="tap-1")
    retry = pay(client, ana_request, key="tap-1")
    assert retry.status_code == 200
    assert retry.json() == first.json()
    assert retry.headers["Idempotent-Replayed"] == "true"
    assert "Idempotent-Replayed" not in first.headers


def test_double_tap_from_many_threads_charges_once(client):
    _, ana_request, _ = locked_dinner(client)
    codes = []

    def tap(n):
        codes.append(pay(client, ana_request, key=f"thread-{n}").status_code)

    threads = [threading.Thread(target=tap, args=(n,)) for n in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(codes) == [200] + [409] * 7


def test_unknown_request_is_404(client):
    assert pay(client, {"id": "req_nope"}).status_code == 404


def test_full_card_number_is_never_stored(client, db_path):
    _, ana_request, _ = locked_dinner(client)
    pay(client, ana_request, card="4242424242424242")
    with open(db_path, "rb") as f:
        assert b"4242424242424242" not in f.read()


def test_database_refuses_a_second_request_for_the_same_person(client, db_path):
    bill, ana_request, _ = locked_dinner(client)
    conn = sqlite3.connect(db_path)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO requests (id, bill_id, person_id, amount_cents) VALUES (?, ?, ?, ?)",
                     ("req_dupe", bill["id"], ana_request["person_id"], 100))
    conn.close()


# ---------------------------------------------------------------- QR codes

def test_bill_qr_is_an_svg(client):
    bill = new_bill(client)
    response = client.get(f"/api/bills/{bill['id']}/qr.svg")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert b"<svg" in response.content


def test_receipt_code_round_trips(client):
    code = encode_receipt(DEMO_RECEIPT)
    assert "=" not in code and "+" not in code and "/" not in code     # safe inside a URL
    decoded = json.loads(base64.urlsafe_b64decode(code + "=" * (-len(code) % 4)))
    assert decoded == DEMO_RECEIPT

    info = client.get("/api/demo-receipt").json()
    assert info["d"] == code
    assert client.get("/api/demo-receipt/qr.svg").status_code == 200


def test_pages_are_served(client):
    for path in ("/", "/b/anything", "/demo/receipt", "/static/app.css", "/static/bill.js", "/static/index.js", "/static/money.js"):
        assert client.get(path).status_code == 200, path

"""SplitCheck API.

Flow of one bill:

    open      host creates the bill, friends join and claim their items
    locked    host locks it; shares are frozen and each person gets a
              payment request for their exact amount
    settled   every request has been paid
"""

import base64
import io
import json
import os
import secrets
import time
from pathlib import Path

import qrcode
import qrcode.image.svg
from fastapi import FastAPI, Header, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictBool, StrictInt

from . import cards, db
from .split import compute_shares

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
MAX_CENTS = 1_000_000   # $10,000.00 per line is plenty for dinner
MAX_PEOPLE = 20

# A made-up restaurant check, used by the demo "scan the check" page.
DEMO_RECEIPT = {
    "t": "Casa Verde Grill, Table 12",
    "i": [["Chips and Guacamole", 950], ["Chicken Tacos", 1425], ["Steak Burrito", 1650],
          ["Veggie Bowl", 1295], ["Churros", 700], ["Horchata", 425], ["Lemonade", 375]],
    "x": 563,
}


class ApiError(Exception):
    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code, self.code, self.message = status_code, code, message


class ItemIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    price_cents: StrictInt = Field(gt=0, le=MAX_CENTS)


class BillIn(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    items: list[ItemIn] = Field(min_length=1, max_length=50)
    tax_cents: StrictInt = Field(default=0, ge=0, le=MAX_CENTS)
    tip_cents: StrictInt = Field(default=0, ge=0, le=MAX_CENTS)


class PersonIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)


class ClaimIn(BaseModel):
    person_id: StrictInt
    item_id: StrictInt
    claimed: StrictBool


class PayIn(BaseModel):
    card_number: str = Field(max_length=40)


def create_app(db_path: str | None = None) -> FastAPI:
    db_path = db_path or os.environ.get("SPLITCHECK_DB", "splitcheck.db")
    db.init(db_path)
    app = FastAPI(title="SplitCheck")
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.exception_handler(ApiError)
    def api_error(request: Request, error: ApiError):
        return JSONResponse({"error": {"code": error.code, "message": error.message}},
                            status_code=error.status_code)

    def write(operation):
        """Run `operation(conn)` as one all-or-nothing database transaction.

        BEGIN IMMEDIATE takes the write lock right away, so two requests that
        touch the same bill run one after the other instead of interleaving.
        """
        conn = db.connect(db_path)
        try:
            conn.execute("BEGIN IMMEDIATE")
            result = operation(conn)
            conn.execute("COMMIT")
            return result
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def read(operation):
        conn = db.connect(db_path)
        try:
            return operation(conn)
        finally:
            conn.close()

    # ---------------------------------------------------------------- bills

    @app.post("/api/bills", status_code=201)
    def create_bill(body: BillIn):
        def operation(conn):
            bill_id = secrets.token_urlsafe(6)   # unguessable, short enough for a QR code
            conn.execute(
                "INSERT INTO bills (id, title, tax_cents, tip_cents, created_at) VALUES (?, ?, ?, ?, ?)",
                (bill_id, body.title.strip(), body.tax_cents, body.tip_cents, time.time()),
            )
            conn.executemany(
                "INSERT INTO items (bill_id, name, price_cents) VALUES (?, ?, ?)",
                [(bill_id, item.name.strip(), item.price_cents) for item in body.items],
            )
            return load_bill(conn, bill_id)
        return write(operation)

    @app.get("/api/bills/{bill_id}")
    def get_bill(bill_id: str):
        return read(lambda conn: load_bill(conn, bill_id))

    @app.post("/api/bills/{bill_id}/people", status_code=201)
    def join(bill_id: str, body: PersonIn):
        name = " ".join(body.name.split())
        if not name:
            raise ApiError(400, "invalid_name", "Enter a name.")

        def operation(conn):
            bill = load_bill(conn, bill_id)
            # Joining twice with the same name (a refresh, a second device)
            # returns the same person instead of an error.
            for person in bill["people"]:
                if person["name"].lower() == name.lower():
                    return person
            require_open(bill)
            if len(bill["people"]) >= MAX_PEOPLE:
                raise ApiError(400, "bill_full", f"A bill can have at most {MAX_PEOPLE} people.")
            cursor = conn.execute("INSERT INTO people (bill_id, name) VALUES (?, ?)", (bill_id, name))
            return {"id": cursor.lastrowid, "name": name}
        return write(operation)

    @app.post("/api/bills/{bill_id}/claims")
    def claim(bill_id: str, body: ClaimIn):
        def operation(conn):
            bill = load_bill(conn, bill_id)
            require_open(bill)
            if body.person_id not in {p["id"] for p in bill["people"]}:
                raise ApiError(404, "not_found", "That person is not on this bill.")
            if body.item_id not in {i["id"] for i in bill["items"]}:
                raise ApiError(404, "not_found", "That item is not on this bill.")
            if body.claimed:
                conn.execute("INSERT OR IGNORE INTO claims (item_id, person_id) VALUES (?, ?)",
                             (body.item_id, body.person_id))
            else:
                conn.execute("DELETE FROM claims WHERE item_id = ? AND person_id = ?",
                             (body.item_id, body.person_id))
            return load_bill(conn, bill_id)
        return write(operation)

    @app.post("/api/bills/{bill_id}/lock")
    def lock(bill_id: str):
        """Freeze the split and create one payment request per person."""
        def operation(conn):
            bill = load_bill(conn, bill_id)
            require_open(bill)
            if not bill["people"]:
                raise ApiError(400, "no_people", "At least one person has to join first.")
            rows = [
                (f"req_{secrets.token_hex(8)}", bill_id, int(person_id), share["total"])
                for person_id, share in bill["shares"].items() if share["total"] > 0
            ]
            # Last line of defence: never send requests that don't add up.
            if sum(row[3] for row in rows) != bill["total_cents"]:
                raise RuntimeError("shares do not add up to the bill total")
            conn.executemany(
                "INSERT INTO requests (id, bill_id, person_id, amount_cents) VALUES (?, ?, ?, ?)", rows)
            conn.execute("UPDATE bills SET status = 'locked' WHERE id = ?", (bill_id,))
            return load_bill(conn, bill_id)
        return write(operation)

    # ------------------------------------------------------------- payments

    @app.post("/api/requests/{request_id}/pay")
    def pay(request_id: str, body: PayIn, idempotency_key: str | None = Header(None)):
        """Pay one request with a (pretend) card.

        Phones on restaurant wifi drop connections, so the page may send the
        same payment twice. It sends an Idempotency-Key header with each
        attempt; a repeat with the same key gets the original answer back
        and the card is charged once.
        """
        def operation(conn):
            row = conn.execute("SELECT * FROM requests WHERE id = ?", (request_id,)).fetchone()
            if row is None:
                raise ApiError(404, "not_found", "No such payment request.")

            if row["status"] == "paid":
                if idempotency_key and idempotency_key == row["idempotency_key"]:
                    return 200, request_json(row), True       # a retry of the same payment
                raise ApiError(409, "already_paid", "This request has already been paid.")

            number = cards.clean(body.card_number)
            if not cards.luhn_valid(number):
                raise ApiError(400, "invalid_card_number", "That card number is not valid.")
            decline_code = cards.authorize(number)
            if decline_code:
                # Nothing is saved for a decline, so the person can try another card.
                return 402, {"error": {"code": decline_code, "message": "The card was declined."}}, False

            conn.execute(
                "UPDATE requests SET status = 'paid', card_last4 = ?, idempotency_key = ?, paid_at = ?"
                " WHERE id = ?",
                (number[-4:], idempotency_key, time.time(), request_id),
            )
            unpaid = conn.execute(
                "SELECT COUNT(*) FROM requests WHERE bill_id = ? AND status != 'paid'",
                (row["bill_id"],),
            ).fetchone()[0]
            if unpaid == 0:
                conn.execute("UPDATE bills SET status = 'settled' WHERE id = ?", (row["bill_id"],))
            paid = conn.execute("SELECT * FROM requests WHERE id = ?", (request_id,)).fetchone()
            return 200, request_json(paid), False

        status_code, payload, replayed = write(operation)
        headers = {"Idempotent-Replayed": "true"} if replayed else {}
        return JSONResponse(payload, status_code=status_code, headers=headers)

    # ------------------------------------------------------------- QR codes

    @app.get("/api/bills/{bill_id}/qr.svg")
    def bill_qr(bill_id: str, request: Request):
        """QR code friends scan to open this bill on their phones."""
        read(lambda conn: load_bill(conn, bill_id))    # 404 if the bill doesn't exist
        return qr_svg(f"{request.base_url}b/{bill_id}")

    @app.get("/api/demo-receipt/qr.svg")
    def demo_receipt_qr(request: Request):
        """QR code like one printed on a restaurant check. Scanning it opens
        the new-bill page with the items already filled in."""
        return qr_svg(f"{request.base_url}?d={encode_receipt(DEMO_RECEIPT)}")

    @app.get("/api/demo-receipt")
    def demo_receipt():
        return DEMO_RECEIPT | {"d": encode_receipt(DEMO_RECEIPT)}

    # ---------------------------------------------------------------- pages

    @app.get("/")
    def home():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/b/{bill_id}")
    def bill_page(bill_id: str):
        return FileResponse(STATIC_DIR / "bill.html")

    @app.get("/demo/receipt")
    def receipt_page():
        return FileResponse(STATIC_DIR / "receipt.html")

    return app


# -------------------------------------------------------------------- helpers

def load_bill(conn, bill_id: str) -> dict:
    """Everything the page needs to draw one bill, including live shares."""
    bill = conn.execute("SELECT * FROM bills WHERE id = ?", (bill_id,)).fetchone()
    if bill is None:
        raise ApiError(404, "not_found", "No such bill.")

    people = [dict(row) for row in conn.execute(
        "SELECT id, name FROM people WHERE bill_id = ? ORDER BY id", (bill_id,))]
    items = [dict(row) | {"claimed_by": []} for row in conn.execute(
        "SELECT id, name, price_cents FROM items WHERE bill_id = ? ORDER BY id", (bill_id,))]
    by_id = {item["id"]: item for item in items}
    for row in conn.execute(
        "SELECT c.item_id, c.person_id FROM claims c JOIN items i ON i.id = c.item_id"
        " WHERE i.bill_id = ? ORDER BY c.person_id", (bill_id,)):
        by_id[row["item_id"]]["claimed_by"].append(row["person_id"])

    shares = compute_shares(
        [(item["price_cents"], item["claimed_by"]) for item in items],
        bill["tax_cents"], bill["tip_cents"], [person["id"] for person in people],
    )
    requests = [request_json(row) for row in conn.execute(
        "SELECT * FROM requests WHERE bill_id = ? ORDER BY person_id", (bill_id,))]
    subtotal = sum(item["price_cents"] for item in items)

    return {
        "id": bill["id"],
        "title": bill["title"],
        "status": bill["status"],
        "tax_cents": bill["tax_cents"],
        "tip_cents": bill["tip_cents"],
        "subtotal_cents": subtotal,
        "total_cents": subtotal + bill["tax_cents"] + bill["tip_cents"],
        "paid_cents": sum(r["amount_cents"] for r in requests if r["status"] == "paid"),
        "items": items,
        "people": people,
        "shares": {str(person_id): share for person_id, share in shares.items()},
        "requests": requests,
    }


def request_json(row) -> dict:
    return {
        "id": row["id"],
        "person_id": row["person_id"],
        "amount_cents": row["amount_cents"],
        "status": row["status"],
        "card_last4": row["card_last4"],
    }


def require_open(bill: dict) -> None:
    if bill["status"] != "open":
        raise ApiError(409, "bill_locked", "This bill is locked and can no longer be changed.")


def qr_svg(text: str) -> Response:
    image = qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    buffer = io.BytesIO()
    image.save(buffer)
    return Response(buffer.getvalue(), media_type="image/svg+xml")


def encode_receipt(receipt: dict) -> str:
    """Pack a receipt into URL-safe text small enough to fit in a QR code."""
    raw = json.dumps(receipt, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")

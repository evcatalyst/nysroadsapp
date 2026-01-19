from fastapi import APIRouter
from pydantic import BaseModel, Field

router = APIRouter()


class PartyIn(BaseModel):
    role: str
    name: str


class AddressIn(BaseModel):
    line1: str
    city: str
    state: str = Field(min_length=2, max_length=2)
    postal: str
    country: str = "US"


class IncidentIn(BaseModel):
    lat: float
    lng: float


class MatterCreateIn(BaseModel):
    title: str
    parties: list[PartyIn]
    address: AddressIn
    incident: IncidentIn


@router.post("/matters")
def create_matter(payload: MatterCreateIn) -> dict:
    return {"id": "mat_123", "status": "DRAFT", "title": payload.title}


@router.get("/matters/{matter_id}")
def get_matter(matter_id: str) -> dict:
    return {"id": matter_id, "status": "DRAFT"}


class QuoteIn(BaseModel):
    currency: str = "USD"
    amount_cents: int


@router.post("/notices/{notice_id}/quote")
def create_quote(notice_id: str, payload: QuoteIn) -> dict:
    return {"notice_id": notice_id, "amount_cents": payload.amount_cents}


@router.post("/notices/{notice_id}/payment-link")
def create_payment_link(notice_id: str, payload: QuoteIn) -> dict:
    return {"notice_id": notice_id, "payment_link": "https://pay.stripe.com/example"}


@router.post("/webhooks/stripe")
def stripe_webhook() -> dict:
    return {"ok": True}


@router.post("/webhooks/lob")
def lob_webhook() -> dict:
    return {"ok": True}


@router.post("/webhooks/servemanager")
def servemanager_webhook() -> dict:
    return {"ok": True}

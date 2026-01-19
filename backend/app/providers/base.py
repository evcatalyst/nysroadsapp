from typing import Protocol


class PaymentsProvider(Protocol):
    def create_payment_link(self, amount_cents: int, currency: str, idempotency_key: str) -> str:
        ...


class MailProvider(Protocol):
    def create_mail_piece(self, notice_id: str, pdf_url: str, external_id: str) -> dict:
        ...


class ProcessServerProvider(Protocol):
    def create_job(self, notice_id: str, pdf_url: str, external_id: str) -> dict:
        ...

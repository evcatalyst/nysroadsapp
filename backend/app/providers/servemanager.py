class ServeManagerProvider:
    def __init__(self, api_key: str) -> None:
        self.api_key = api_key

    def create_job(self, notice_id: str, pdf_url: str, external_id: str) -> dict:
        return {"external_id": external_id, "status": "created", "notice_id": notice_id}

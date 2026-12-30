from typing import Optional, Literal
from pydantic import AliasChoices, BaseModel, Field, ValidationError, field_validator

class LocationPayload(BaseModel):
    lat: float
    lon: float = Field(validation_alias=AliasChoices("lon", "lng"))  # installed phones send lng
    accuracy_m: Optional[float] = None
    fix_age_s: Optional[int] = None

class IngestPayload(BaseModel):
    idempotency_key: str = Field(..., description="sha256(sender + '|' + body + '|' + received_ts_ms)")
    source: Literal["sms", "notification", "screenshot_ocr", "share_text"]
    sender: str = Field(..., min_length=1)
    app_package: Optional[str] = None
    body: str = Field(..., min_length=1)
    received_at_ms: int = Field(..., description="Epoch milliseconds when message was received on phone")
    device_tz: str = Field(default="Asia/Kolkata")
    location: Optional[LocationPayload] = None
    ocr_confidence: Optional[float] = None
    app_version: Optional[str] = None

    @field_validator("location", mode="wrap")
    @classmethod
    def _location_is_optional(cls, value, handler):
        """A bad location is dropped: it must never cost the bank message it came with."""
        try:
            return handler(value)
        except ValidationError:
            return None

class IngestResponse(BaseModel):
    status: Literal["stored", "duplicate", "ignored"]
    raw_id: Optional[int] = None
    message: Optional[str] = None
    parsed_transaction_id: Optional[int] = None
    needs_review: bool = False
    is_split_candidate: bool = False
    is_repayment_candidate: bool = False
    repayment_person_id: Optional[int] = None
    repayment_person_name: Optional[str] = None
    counterparty: Optional[str] = None
    transaction_type: Optional[str] = None
    merchant: Optional[str] = None
    amount_inr: Optional[float] = None
    category: Optional[str] = None
    location_name: Optional[str] = None

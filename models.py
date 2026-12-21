"""Plain data types shared by the finder, the caller and the coordinator."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timezone, tzinfo
from typing import Optional


def local_tz(name: str = "Europe/London") -> tzinfo:
    """London time, or UTC if the machine has no time-zone database."""
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(name)
    except Exception:
        return timezone.utc


@dataclass
class MedicineRequest:
    medicine: Optional[str] = None      # e.g. "Elvanse"
    strength: Optional[str] = None      # e.g. "30mg"
    quantity: Optional[int] = None      # e.g. 30 (capsules/tablets)
    postcode: Optional[str] = None      # e.g. "E8 1DY"
    patient_name: Optional[str] = None  # only used to ask a pharmacy to hold it

    @property
    def medicine_text(self) -> str:
        return " ".join(x for x in [self.medicine, self.strength] if x)

    def missing(self) -> list[str]:
        out = []
        if not self.medicine:
            out.append("the medicine name (and strength, e.g. 30mg)")
        if not self.postcode:
            out.append("your postcode")
        return out


@dataclass
class Pharmacy:
    name: str
    address: str
    postcode: str
    phone: str
    latitude: float
    longitude: float
    distance_miles: float = 0.0
    open_now: bool = True
    closes_at: Optional[str] = None
    ods_code: Optional[str] = None


@dataclass
class CallResult:
    pharmacy: Pharmacy
    status: str = "pending"            # completed | no-answer | busy | failed | timeout
    in_stock: str = "unknown"          # yes | no | partial | unknown
    quantity: Optional[int] = None
    expected: Optional[str] = None     # e.g. "Thursday"
    can_order: Optional[bool] = None
    hold_agreed: Optional[bool] = None
    hold_until: Optional[str] = None
    delivers: Optional[bool] = None    # can they deliver it to the patient?
    delivery_when: Optional[str] = None  # e.g. "this afternoon", "tomorrow"
    courier_ok: Optional[bool] = None  # if they don't deliver: would they hand it to a courier?
    notes: str = ""
    transcript: list[str] = field(default_factory=list)

    @property
    def success(self) -> bool:
        return self.status == "completed" and self.in_stock in {"yes", "partial"}

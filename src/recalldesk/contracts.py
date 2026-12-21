"""Data contracts for the two NHTSA feeds. Anything that fails goes to quarantine."""
import hashlib
import json
import re
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .safety import looks_injected, redact


def digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def parse_date(value: str, day_first: bool) -> date:
    """The feeds disagree. Live recalls have shown 25/03/2021 (day first) while complaints
    use month first. Try the feed's own order, then the other, so an impossible month does
    not lose the row. Dates like 03/04/2021 stay ambiguous: see docs/decisions.md."""
    order = ["%d/%m/%Y", "%m/%d/%Y"] if day_first else ["%m/%d/%Y", "%d/%m/%Y"]
    for fmt in order:
        try:
            return datetime.strptime(value.strip(), fmt).date()
        except ValueError:
            continue
    raise ValueError(f"unreadable date {value!r}")


def clean(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


class Vehicle(BaseModel):
    make: str = Field(min_length=1, max_length=60)
    model: str = Field(min_length=1, max_length=80)
    year: int = Field(ge=1950, le=2100)

    @field_validator("make", "model")
    @classmethod
    def normalise(cls, value: str) -> str:
        return clean(value).upper()


class RecallIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    campaign: str = Field(alias="NHTSACampaignNumber", pattern=r"^\d{2}[A-Z]\d{3,6}$")
    manufacturer: str = Field(alias="Manufacturer", min_length=1)
    component: str = Field(alias="Component", min_length=1)
    summary: str = Field(alias="Summary", min_length=10)
    consequence: str = Field(alias="Consequence", default="")
    remedy: str = Field(alias="Remedy", min_length=5)
    reported_on: date = Field(alias="ReportReceivedDate")
    park_it: bool = Field(alias="parkIt", default=False)
    park_outside: bool = Field(alias="parkOutSide", default=False)
    make: str = Field(alias="Make")
    model: str = Field(alias="Model")
    year: int = Field(alias="ModelYear")

    @field_validator("reported_on", mode="before")
    @classmethod
    def _date(cls, value: str) -> date:
        return parse_date(value, day_first=True)

    @field_validator("component", "summary", "consequence", "remedy")
    @classmethod
    def _clean(cls, value: str) -> str:
        return clean(value)

    def key(self) -> str:
        return self.campaign

    def vehicles(self) -> list[Vehicle]:
        return [Vehicle(make=self.make, model=self.model, year=self.year)]

    def row(self) -> dict:
        row = self.model_dump(exclude={"make", "model", "year"})
        return row | {"content_hash": digest(row)}


class ProductIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    type: str = "Vehicle"
    productYear: str
    productMake: str
    productModel: str
    manufacturer: str = ""


# NHTSA test vehicles (year 9999, make "TBD") found attached to real complaints.
# Only this exact manufacturer is dropped; any other bad product still quarantines the record.
DEMO_MANUFACTURER = "ODI Demo Co"


class ComplaintIn(BaseModel):
    model_config = ConfigDict(extra="ignore")  # drops the partial VIN on purpose
    odi: int = Field(alias="odiNumber", gt=0)
    manufacturer: str
    components: str
    summary: str = Field(min_length=10)
    crash: bool
    fire: bool
    injuries: int = Field(alias="numberOfInjuries", ge=0)
    deaths: int = Field(alias="numberOfDeaths", ge=0)
    filed_on: date = Field(alias="dateComplaintFiled")
    products: list[ProductIn] = Field(min_length=1)

    @field_validator("filed_on", mode="before")
    @classmethod
    def _date(cls, value: str) -> date:
        return parse_date(value, day_first=False)

    @field_validator("products")
    @classmethod
    def _drop_demo(cls, products: list[ProductIn]) -> list[ProductIn]:
        real = [p for p in products if p.manufacturer != DEMO_MANUFACTURER]
        if not real:
            raise ValueError("only NHTSA demo products")
        return real

    def key(self) -> str:
        return str(self.odi)

    def vehicles(self) -> list[Vehicle]:
        return [
            Vehicle(make=p.productMake, model=p.productModel, year=int(p.productYear))
            for p in self.products if p.type.lower() == "vehicle"
        ]

    def row(self) -> dict:
        row = self.model_dump(exclude={"products", "summary"})
        row["summary"] = redact(clean(self.summary))
        row["suspicious"] = looks_injected(self.summary)
        return row | {"content_hash": digest(row)}


CONTRACTS = {"recall": RecallIn, "complaint": ComplaintIn}

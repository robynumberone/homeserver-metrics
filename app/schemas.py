from datetime import datetime
from typing import Annotated, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

Bytes = Annotated[int, Field(ge=0, lt=2**63)]
TotalBytes = Annotated[int, Field(gt=0, lt=2**63)]


class SampleIn(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    ts: AwareDatetime
    cpu_percent: float = Field(ge=0, le=100)
    mem_used: Bytes
    mem_total: TotalBytes
    disk_used: Bytes
    disk_total: TotalBytes
    temp_c: float | None = Field(default=None, ge=-50, le=150)
    boot_time: AwareDatetime

    @model_validator(mode="after")
    def used_fits_total(self) -> Self:
        if self.mem_used > self.mem_total or self.disk_used > self.disk_total:
            raise ValueError("used darf nicht größer als total sein")
        return self


class IngestResult(BaseModel):
    stored: int


class Latest(BaseModel):
    ts: datetime
    age_seconds: float
    cpu_percent: float
    mem_used: int
    mem_total: int
    disk_used: int
    disk_total: int
    temp_c: float | None
    boot_time: datetime


class Point(BaseModel):
    """Ein Zeitabschnitt. Alle Werte sind null, wenn in der Zeit nichts gemessen wurde."""

    ts: datetime
    cpu: float | None = None
    cpu_max: float | None = None
    mem: float | None = None
    disk: float | None = None
    temp: float | None = None


class History(BaseModel):
    bucket_seconds: int
    points: list[Point]


from pydantic import BaseModel, Field
from typing import Literal


class IncidentCreate(BaseModel):
    title: str = Field(min_length=5, max_length=200)
    description: str = Field(min_length=10)
    severity: Literal["low", "medium", "high", "critical"]
    error_message: str = Field(min_length=1)

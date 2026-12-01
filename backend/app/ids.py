"""Bounded integer types for database ids that arrive from a client.

SQLite stores an INTEGER as a signed 64-bit value. FastAPI/pydantic accept an `int` of any size, so a path such as
`/flashcard-decks/999999999999999999999999999999` used to reach the database layer and raise OverflowError (a 500).
A value outside the 64-bit range can never match a row, so it is rejected with a normal 422 validation error instead.
Values inside the range behave exactly as before (a missing row is still a 404).
"""

from typing import Annotated

from fastapi import Path
from pydantic import Field

MIN_ID = -(2**63)
MAX_ID = 2**63 - 1

Id = Annotated[int, Path(ge=MIN_ID, le=MAX_ID)]       # id in a URL path
BodyId = Annotated[int, Field(ge=MIN_ID, le=MAX_ID)]  # id inside a JSON request body

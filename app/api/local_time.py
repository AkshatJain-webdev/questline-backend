from typing import Annotated

from fastapi import Header

# Sent by the app on every request: minutes the device's clock is ahead of UTC (330 in India).
UtcOffsetMinutes = Annotated[int, Header(alias="X-UTC-Offset-Minutes", ge=-720, le=840)]

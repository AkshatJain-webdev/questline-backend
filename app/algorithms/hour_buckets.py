from datetime import datetime, timedelta

from app.models.common import HourBucket


# The offset comes from the user's device, so buckets follow their local clock.
def hour_bucket(moment: datetime, utc_offset_minutes: int) -> HourBucket:
    local_hour = (moment + timedelta(minutes=utc_offset_minutes)).hour
    if 5 <= local_hour < 12:
        return HourBucket.MORNING
    if 12 <= local_hour < 17:
        return HourBucket.AFTERNOON
    if 17 <= local_hour < 21:
        return HourBucket.EVENING
    return HourBucket.NIGHT

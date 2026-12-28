from datetime import datetime
from enum import StrEnum
from typing import ClassVar

from app.models.base import AppDBModel
from app.models.common import PyObjectId


class EvidenceKind(StrEnum):
    COMMIT = "commit"
    URL = "url"
    NOTE = "note"
    TEST = "test"


# Something that shows work on a node happened.
class Evidence(AppDBModel):
    COLLECTION: ClassVar[str] = "evidence"

    node_id: PyObjectId
    kind: EvidenceKind
    # The commit or the user's link.
    url: str | None = None
    # The note, the link's label, the commit's first line or the test's result.
    text: str = ""
    # Only set for a test.
    attempt_id: PyObjectId | None = None
    created_at: datetime

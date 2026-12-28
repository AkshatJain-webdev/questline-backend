from datetime import datetime
from enum import StrEnum
from typing import ClassVar

from app.models.base import AppDBModel
from app.models.common import PyObjectId


class KnowledgeTestScope(StrEnum):
    # A node, or the leaf nodes under it when it has children.
    NODE = "node"


# A set of questions on some nodes, answered in one or more attempts.
class KnowledgeTest(AppDBModel):
    COLLECTION: ClassVar[str] = "knowledge_tests"

    scope: KnowledgeTestScope
    root_node_id: PyObjectId
    # The nodes whose questions it draws on.
    node_ids: list[PyObjectId]
    question_ids: list[PyObjectId]
    # Score out of 100 an attempt needs to pass.
    pass_mark: int = 70
    created_at: datetime

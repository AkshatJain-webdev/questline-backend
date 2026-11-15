from datetime import UTC, datetime

from bson import ObjectId

from app.algorithms.lifecycle import next_status
from app.models.node import Node, NodeStatus
from app.models.prerequisite import Prerequisite


async def recompute_statuses(node_ids: list[ObjectId]) -> None:
    # Each wave rechecks the dependents of nodes that just became done, so completions cascade.
    pending = node_ids
    while pending:
        newly_done: list[ObjectId] = []
        for node in await Node.find({"_id": {"$in": pending}}):
            prerequisites = await Prerequisite.find({"node_id": node.id})
            prerequisite_node_ids = [
                prerequisite.prerequisite_node_id for prerequisite in prerequisites
            ]
            prerequisite_nodes = await Node.find({"_id": {"$in": prerequisite_node_ids}})
            status = next_status(node, prerequisite_nodes)
            if status == node.status:
                continue
            completed_at = datetime.now(UTC) if status == NodeStatus.DONE else None
            await Node.replace(
                node.model_copy(update={"status": status, "completed_at": completed_at})
            )
            if status == NodeStatus.DONE:
                newly_done.append(node.id)
        pending = await Prerequisite.list_dependent_ids(newly_done) if newly_done else []

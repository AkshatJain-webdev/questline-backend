import math

from bson import ObjectId

from app.models.node import Focus, Node, NodeStatus, TimeDriftReason

# Each bucket is pulled toward "on estimate" as if it had this many on-estimate nodes too.
PRIOR_WEIGHT = 5
MIN_BUCKET_SIZE = 2
MIN_MULTIPLIER = 0.5
MAX_MULTIPLIER = 3.0


# Finished nodes that say something about pace; an estimate the user called off doesn't.
def is_calibration_sample(node: Node) -> bool:
    return (
        node.status == NodeStatus.DONE
        and node.est_minutes > 0
        and node.consumed_minutes > 0
        and node.time_drift_reason != TimeDriftReason.ESTIMATE_OFF
    )


def shrunk_multiplier(samples: list[Node]) -> float:
    log_ratios = [math.log(node.consumed_minutes / node.est_minutes) for node in samples]
    multiplier = math.exp(sum(log_ratios) / (len(log_ratios) + PRIOR_WEIGHT))
    return min(max(multiplier, MIN_MULTIPLIER), MAX_MULTIPLIER)


# Only for a bucket with enough finished nodes to say something; otherwise None.
def bucket_multiplier(samples: list[Node]) -> float | None:
    return shrunk_multiplier(samples) if len(samples) >= MIN_BUCKET_SIZE else None


# The goal and focus bucket, falling back to the whole goal, then to every finished node.
def calibration_multiplier(goal_id: ObjectId, focus: Focus, finished_nodes: list[Node]) -> float:
    samples = [node for node in finished_nodes if is_calibration_sample(node)]
    goal_samples = [node for node in samples if node.goal_id == goal_id]
    bucket_samples = [node for node in goal_samples if node.focus == focus]
    if len(bucket_samples) >= MIN_BUCKET_SIZE:
        return shrunk_multiplier(bucket_samples)
    if len(goal_samples) >= MIN_BUCKET_SIZE:
        return shrunk_multiplier(goal_samples)
    return shrunk_multiplier(samples)


def calibrated_minutes(node: Node, multiplier: float) -> int:
    return round(node.est_minutes * multiplier)

import re
from datetime import date

from bson import ObjectId

from app.models.interview import Interview, InterviewMatch
from app.models.node import Node, NodeStatus

LABEL_WEIGHT = 0.6
TITLE_WEIGHT = 0.4
MIN_MATCH = 0.35
MAX_MATCHES = 20
# An interview starts to matter this many days ahead.
URGENCY_DAYS = 21
# Title words that say nothing about the skill.
COMMON_WORDS = {"a", "an", "and", "at", "for", "from", "in", "of", "on", "one", "the", "this"}
COMMON_WORDS |= {"to", "with", "your", "you", "is", "what", "when", "why", "how", "their"}


# Lowercase words without punctuation or a plural "s"; + and # stay for C++ and C#.
def words_of(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9+#]+", text.lower())
    return [
        word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word
        for word in words
    ]


# Padded with spaces, so " sql " isn't found inside " mysql ".
def _searchable(text: str) -> str:
    return f" {' '.join(words_of(text))} "


# The node's tags and the branches above it; "Backend / API" counts as two names.
def _labels(node: Node, nodes_by_id: dict[ObjectId, Node]) -> list[str]:
    labels = list(node.tags)
    parent_id = node.parent_id
    while parent_id is not None:
        parent = nodes_by_id[parent_id]
        labels.extend(re.split(r"[/&,]", parent.title))
        parent_id = parent.parent_id
    return [label.strip() for label in labels if words_of(label)]


# Unfinished nodes with work of their own.
def matchable_nodes(nodes: list[Node]) -> list[Node]:
    parent_ids = {node.parent_id for node in nodes if node.status != NodeStatus.ARCHIVED}
    return [
        node
        for node in nodes
        if node.status not in (NodeStatus.DONE, NodeStatus.ARCHIVED) and node.id not in parent_ids
    ]


def heuristic_matches(jd_text: str, nodes: list[Node]) -> list[InterviewMatch]:
    jd = _searchable(jd_text)
    nodes_by_id = {node.id: node for node in nodes}
    matches = []
    for node in sorted(matchable_nodes(nodes), key=lambda node: node.slug):
        found_labels = [label for label in _labels(node, nodes_by_id) if _searchable(label) in jd]
        title_words = [word for word in words_of(node.title) if word not in COMMON_WORDS]
        found_words = [word for word in title_words if f" {word} " in jd]
        title_share = len(found_words) / len(title_words) if title_words else 0.0
        match = LABEL_WEIGHT * bool(found_labels) + TITLE_WEIGHT * title_share
        if match < MIN_MATCH:
            continue
        # Title words are only worth naming when no label already covers them.
        label_words = {word for label in found_labels for word in words_of(label)}
        mentions = {label.lower(): label for label in found_labels}
        mentions |= {word: word for word in found_words if word not in label_words}
        matches.append(
            InterviewMatch(
                node_id=node.id,
                match=round(match, 2),
                reason=f"Mentions {', '.join(mentions.values())}",
            )
        )
    return sorted(matches, key=lambda match: -match.match)[:MAX_MATCHES]


def is_upcoming(interview: Interview, today: date) -> bool:
    return interview.round_date >= today


# 0 three weeks ahead, rising to 1 on the day.
def urgency(interview: Interview, today: date) -> float:
    if not is_upcoming(interview, today):
        return 0.0
    return max(0.0, 1 - (interview.round_date - today).days / URGENCY_DAYS)


# The strongest boost any interview gives each node, with the interview it comes from.
def interview_boosts(
    interviews: list[Interview], today: date
) -> dict[ObjectId, tuple[float, Interview]]:
    boosts: dict[ObjectId, tuple[float, Interview]] = {}
    for interview in interviews:
        interview_urgency = urgency(interview, today)
        for match in interview.matches:
            boost = match.match * interview_urgency
            if boost > 0 and (match.node_id not in boosts or boost > boosts[match.node_id][0]):
                boosts[match.node_id] = (boost, interview)
    return boosts


# The soonest upcoming interview that any of these nodes helps prepare for.
def next_interview_for(
    goal_nodes: list[Node], interviews: list[Interview], today: date
) -> Interview | None:
    node_ids = {node.id for node in goal_nodes}
    relevant = [
        interview
        for interview in interviews
        if is_upcoming(interview, today)
        and any(match.node_id in node_ids for match in interview.matches)
    ]
    return min(relevant, key=lambda interview: interview.round_date, default=None)

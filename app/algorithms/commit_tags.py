import re
from dataclasses import dataclass

# [ql:some-slug], or [ql:some-slug done] when the commit finishes the node.
COMMIT_TAG = re.compile(r"\[ql:([^\s\]]+)( done)?\]")


@dataclass
class CommitTag:
    slug: str
    done: bool


# One per node, even when a message names it twice.
def commit_tags(message: str) -> list[CommitTag]:
    tags_by_slug: dict[str, CommitTag] = {}
    for slug, done in COMMIT_TAG.findall(message):
        tag = tags_by_slug.setdefault(slug, CommitTag(slug=slug, done=False))
        tag.done = tag.done or done != ""
    return list(tags_by_slug.values())

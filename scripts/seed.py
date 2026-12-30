import argparse
import asyncio
import json
from pathlib import Path

from app.db import client, create_indexes, current_user_id
from app.models.attempt import Attempt
from app.models.evidence import Evidence
from app.models.goal import Goal
from app.models.knowledge_test import KnowledgeTest
from app.models.node import Node
from app.models.prerequisite import Prerequisite
from app.models.question import Question
from app.models.review_state import ReviewState
from app.models.user import User
from app.models.work_session import WorkSession
from app.services.goals import create_goal
from app.services.nodes import create_node
from app.services.prerequisites import add_prerequisite

SEED_PATH = Path(__file__).with_name("interview_prep.json")


async def main(email: str) -> None:
    try:
        await create_indexes()
        user = await User.find_one({"email": email.lower()})
        if user is None:
            raise SystemExit(f"No account has the email {email}; sign up on the site first")
        current_user_id.set(user.id)

        # Wipes this account's old data first, so the script can be rerun.
        await Evidence.delete_many({})
        await Attempt.delete_many({})
        await KnowledgeTest.delete_many({})
        await Question.delete_many({})
        await ReviewState.delete_many({})
        await WorkSession.delete_many({})
        await Prerequisite.delete_many({})
        await Node.delete_many({})
        await Goal.delete_many({})

        # The file has "goals", "nodes" and "prerequisites" lists; nodes name their goal by title.
        seed = json.loads(SEED_PATH.read_text(encoding="utf-8"))

        goal_ids_by_title = {}
        for goal_fields in seed["goals"]:
            goal = await create_goal(Goal(**goal_fields))
            goal_ids_by_title[goal.title] = goal.id

        # A parent must come before its children in the file, since create_node checks it exists.
        node_ids_by_slug = {}
        for node_fields in seed["nodes"]:
            goal_title = node_fields.pop("goal")
            parent_slug = node_fields.pop("parent", None)
            node = await create_node(
                Node(
                    goal_id=goal_ids_by_title[goal_title],
                    parent_id=node_ids_by_slug[parent_slug] if parent_slug else None,
                    **node_fields,
                )
            )
            node_ids_by_slug[node.slug] = node.id

        for prerequisite in seed["prerequisites"]:
            await add_prerequisite(
                node_ids_by_slug[prerequisite["node"]],
                node_ids_by_slug[prerequisite["prerequisite"]],
            )

        print(
            f"Created {len(seed['goals'])} goals, {len(seed['nodes'])} nodes "
            f"and {len(seed['prerequisites'])} prerequisites"
        )
    finally:
        await client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Replace an account's goals and everything on them with the starter roadmap."
    )
    parser.add_argument("email")
    asyncio.run(main(parser.parse_args().email))

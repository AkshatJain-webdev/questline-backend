import asyncio

from app.db import client, db

# Old documents have fields the models no longer know, so they're moved on the raw documents.
# Each step only matches documents still in the old shape, so the script can be rerun.


async def main() -> None:
    try:
        timers = await db["work_sessions"].update_many(
            {"timer_started_at": {"$exists": True}},
            [
                {
                    "$set": {
                        "timer": {
                            "$cond": [
                                {"$ne": [{"$ifNull": ["$timer_started_at", None]}, None]},
                                {
                                    "started_at": "$timer_started_at",
                                    "ended_at": {"$ifNull": ["$timer_ended_at", None]},
                                },
                                None,
                            ]
                        }
                    }
                },
                {"$unset": ["timer_started_at", "timer_ended_at"]},
            ],
        )
        required_tests = await db["nodes"].update_many(
            {"test_id": {"$exists": True}},
            [
                {
                    "$set": {
                        "required_test": {
                            "$cond": [
                                {"$ne": [{"$ifNull": ["$test_id", None]}, None]},
                                {
                                    "knowledge_test_id": "$test_id",
                                    "passed_at": {"$ifNull": ["$test_passed_at", None]},
                                },
                                None,
                            ]
                        }
                    }
                },
                {"$unset": ["test_id", "test_passed_at"]},
            ],
        )
        grades = await db["attempts"].update_many(
            {"graded_at": {"$exists": True}},
            [
                {
                    "$set": {
                        "grade": {
                            "$cond": [
                                {"$ne": [{"$ifNull": ["$graded_at", None]}, None]},
                                {"score": "$score", "passed": "$passed", "graded_at": "$graded_at"},
                                None,
                            ]
                        }
                    }
                },
                {"$unset": ["score", "passed", "graded_at"]},
            ],
        )
        attempt_indexes = await db["attempts"].index_information()
        if "graded_at_1" in attempt_indexes:
            await db["attempts"].drop_index("graded_at_1")
        print(
            f"Moved {timers.modified_count} work session timers, "
            f"{required_tests.modified_count} node test fields and {grades.modified_count} attempt grades"
        )
    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())

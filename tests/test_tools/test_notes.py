"""Tests for note tools."""

from typing import Any

import pytest

from rtm_mcp.tools.notes import register_note_tools


class FakeMCP:
    """Collects tool functions registered with @mcp.tool()."""

    def __init__(self) -> None:
        self.tools: dict[str, Any] = {}

    def tool(self) -> Any:
        def decorator(fn: Any) -> Any:
            self.tools[fn.__name__] = fn
            return fn

        return decorator


class FakeClient:
    """Records API calls; serves one task, which is either incomplete or completed."""

    def __init__(self, response: dict[str, Any], completed: bool) -> None:
        self.response = response
        self.completed = completed
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def call(self, method: str, **params: Any) -> dict[str, Any]:
        self.calls.append((method, params))
        if self.completed and params.get("filter") == "status:incomplete":
            return {"stat": "ok", "tasks": {}}
        return self.response


def make_tools(response: dict[str, Any], completed: bool) -> tuple[dict[str, Any], FakeClient]:
    client = FakeClient(response, completed)

    async def get_client() -> FakeClient:
        return client

    mcp = FakeMCP()
    register_note_tools(mcp, get_client)
    return mcp.tools, client


BY_IDS = {"task_id": "789", "taskseries_id": "456", "list_id": "123"}
BY_NAME = {"task_name": "Test Task"}


@pytest.mark.parametrize(
    ("lookup", "scope"),
    [(BY_IDS, {"list_id": "123"}), (BY_NAME, {})],
    ids=["by_ids", "by_name"],
)
class TestGetTaskNotes:
    """get_task_notes must request an unfiltered list only as a fallback.

    An unfiltered rtm.tasks.getList includes every completed task, and RTM
    can answer HTTP 502 for such a request on a list with a long history.
    """

    async def test_incomplete_task_needs_only_the_filtered_call(
        self, sample_task_response: dict, lookup: dict, scope: dict
    ) -> None:
        tools, client = make_tools(sample_task_response, completed=False)

        result = await tools["get_task_notes"](None, **lookup)

        assert result["data"]["task_name"] == "Test Task"
        assert client.calls == [("rtm.tasks.getList", {**scope, "filter": "status:incomplete"})]

    async def test_completed_task_is_found_by_the_fallback(
        self, sample_task_response: dict, lookup: dict, scope: dict
    ) -> None:
        series = sample_task_response["tasks"]["list"]["taskseries"]
        series["task"]["completed"] = "2024-01-15T12:00:00Z"
        series["notes"] = {"note": [{"id": "1", "title": "", "$t": "Old note"}]}
        tools, client = make_tools(sample_task_response, completed=True)

        result = await tools["get_task_notes"](None, **lookup)

        assert result["data"]["task_name"] == "Test Task"
        assert [note["body"] for note in result["data"]["notes"]] == ["Old note"]
        assert client.calls == [
            ("rtm.tasks.getList", {**scope, "filter": "status:incomplete"}),
            ("rtm.tasks.getList", scope),
        ]

    async def test_unknown_task_is_an_error(self, lookup: dict, scope: dict) -> None:
        tools, client = make_tools({"stat": "ok", "tasks": {}}, completed=False)

        result = await tools["get_task_notes"](None, **lookup)

        assert result["data"]["error"].startswith("Task not found")
        assert len(client.calls) == 2

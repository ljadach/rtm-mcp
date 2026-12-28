"""Tests for task tools."""

from typing import Any

import pytest

from rtm_mcp.tools.tasks import register_task_tools


class TestTaskAnalysis:
    """Test task analysis functionality."""

    def test_analyze_empty_tasks(self) -> None:
        """Test analysis of empty task list."""
        from rtm_mcp.tools.tasks import _analyze_tasks

        result = _analyze_tasks([])
        assert result == {}

    def test_analyze_tasks_with_priorities(self) -> None:
        """Test priority counting."""
        from rtm_mcp.tools.tasks import _analyze_tasks

        tasks = [
            {"priority": "1", "due": None, "tags": []},
            {"priority": "1", "due": None, "tags": []},
            {"priority": "2", "due": None, "tags": ["work"]},
            {"priority": "N", "due": None, "tags": []},
        ]

        result = _analyze_tasks(tasks)

        assert result["summary"]["total"] == 4
        assert result["summary"]["by_priority"]["high"] == 2
        assert result["summary"]["by_priority"]["medium"] == 1
        assert result["summary"]["by_priority"]["none"] == 1
        assert "work" in result["tags_used"]

    def test_analyze_overdue_tasks(self) -> None:
        """Test overdue task detection."""
        from rtm_mcp.tools.tasks import _analyze_tasks

        tasks = [
            {"priority": "N", "due": "2020-01-01T00:00:00Z", "tags": []},  # Overdue
            {"priority": "N", "due": "2099-12-31T00:00:00Z", "tags": []},  # Future
        ]

        result = _analyze_tasks(tasks)

        assert result["summary"]["overdue"] == 1

    def test_analyze_tasks_with_timezone(self) -> None:
        """Test that timezone is properly applied for date comparisons."""
        from datetime import UTC, datetime
        from zoneinfo import ZoneInfo

        from rtm_mcp.tools.tasks import _analyze_tasks

        # Create a task due "today" in a specific timezone
        # Use a timezone that's ahead of UTC (e.g., Europe/Warsaw = UTC+1 or UTC+2)
        test_tz = ZoneInfo("Europe/Warsaw")
        now_local = datetime.now(test_tz)
        today_local = now_local.date()

        # Create a due date at midnight local time, converted to UTC
        due_midnight_local = datetime(
            today_local.year, today_local.month, today_local.day, 0, 0, 0, tzinfo=test_tz
        )
        due_utc = due_midnight_local.astimezone(UTC)

        tasks = [
            {
                "priority": "N",
                "due": due_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "tags": [],
            },
        ]

        # With correct timezone, task should be "due today"
        result = _analyze_tasks(tasks, timezone="Europe/Warsaw")
        assert result["summary"]["due_today"] == 1
        assert result["summary"]["overdue"] == 0

    def test_analyze_tasks_timezone_overdue(self) -> None:
        """Test that overdue detection works correctly with timezone."""
        from datetime import datetime, timedelta
        from zoneinfo import ZoneInfo

        from rtm_mcp.tools.tasks import _analyze_tasks

        # Create a task that was due yesterday in the user's timezone
        test_tz = ZoneInfo("Europe/Warsaw")
        now_local = datetime.now(test_tz)
        yesterday_local = (now_local - timedelta(days=1)).date()

        # Due at noon yesterday local time
        due_yesterday = datetime(
            yesterday_local.year,
            yesterday_local.month,
            yesterday_local.day,
            12,
            0,
            0,
            tzinfo=test_tz,
        )
        due_utc = due_yesterday.astimezone(ZoneInfo("UTC"))

        tasks = [
            {
                "priority": "N",
                "due": due_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "tags": [],
            },
        ]

        result = _analyze_tasks(tasks, timezone="Europe/Warsaw")
        assert result["summary"]["overdue"] == 1
        assert result["summary"]["due_today"] == 0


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
    """Returns write_response for every method except the read-only lookups."""

    def __init__(self, write_response: dict[str, Any], lists_response: dict[str, Any]) -> None:
        self.responses = {
            "rtm.settings.getList": {"stat": "ok", "settings": {"timezone": "Europe/Warsaw"}},
            "rtm.lists.getList": lists_response,
        }
        self.write_response = write_response

    async def call(self, method: str, **params: Any) -> dict[str, Any]:
        return self.responses.get(method, self.write_response)


def write_response(*task_ids: str, list_id: str = "1") -> dict[str, Any]:
    """RTM write response: "list" is at the top level, with no "tasks" wrapper."""
    return {
        "stat": "ok",
        "transaction": {"id": "999", "undoable": "1"},
        "list": {
            "id": list_id,
            "taskseries": [
                {
                    "id": "456",
                    "name": "Pay bill",
                    "tags": [],
                    "notes": [],
                    "task": [{"id": task_id, "priority": "1"} for task_id in task_ids],
                }
            ],
        },
    }


def task_tools(response: dict[str, Any], lists_response: dict[str, Any]) -> dict[str, Any]:
    client = FakeClient(response, lists_response)

    async def get_client() -> FakeClient:
        return client

    mcp = FakeMCP()
    register_task_tools(mcp, get_client)
    return mcp.tools


IDS = {"task_id": "20", "taskseries_id": "456", "list_id": "1"}

UPDATE_TOOLS = [
    ("complete_task", {}),
    ("uncomplete_task", {}),
    ("set_task_name", {"new_name": "Pay bill"}),
    ("set_task_due_date", {"due": "tomorrow"}),
    ("set_task_priority", {"priority": "high"}),
    ("postpone_task", {}),
    ("move_task", {"to_list_name": "Work"}),
    ("add_task_tags", {"tags": "home"}),
    ("remove_task_tags", {"tags": "home"}),
    ("set_task_recurrence", {"repeat": "every month"}),
    ("set_task_start_date", {"start": "tomorrow"}),
    ("set_task_estimate", {"estimate": "5 minutes"}),
    ("set_task_url", {"url": "https://example.com"}),
]


class TestWriteResponses:
    """Tools that change a task must return that task."""

    async def test_add_task_returns_created_task(self, sample_lists_response: dict) -> None:
        tools = task_tools(write_response("20"), sample_lists_response)

        result = await tools["add_task"](None, name="Pay bill")

        assert result["data"]["task"]["name"] == "Pay bill"
        assert result["data"]["task"]["id"] == "20"
        assert result["data"]["task"]["taskseries_id"] == "456"
        assert result["data"]["task"]["list_id"] == "1"
        assert result["metadata"]["transaction_id"] == "999"

    @pytest.mark.parametrize(("tool", "args"), UPDATE_TOOLS)
    async def test_update_returns_matching_occurrence(
        self, tool: str, args: dict[str, str], sample_lists_response: dict
    ) -> None:
        """The response may hold several occurrences of a repeating task."""
        tools = task_tools(write_response("10", "20", "30"), sample_lists_response)

        result = await tools[tool](None, **IDS, **args)

        assert result["data"]["task"]["name"] == "Pay bill"
        assert result["data"]["task"]["id"] == "20"
        assert result["metadata"]["transaction_id"] == "999"

    async def test_move_task_returns_new_list_id(self, sample_lists_response: dict) -> None:
        tools = task_tools(write_response("20", list_id="3"), sample_lists_response)

        result = await tools["move_task"](None, to_list_name="Work", **IDS)

        assert result["data"]["task"]["id"] == "20"
        assert result["data"]["task"]["list_id"] == "3"

    async def test_update_never_returns_another_task(self, sample_lists_response: dict) -> None:
        tools = task_tools(write_response("10", "30"), sample_lists_response)

        result = await tools["complete_task"](None, **IDS)

        assert result["data"]["task"]["id"] is None
        assert result["metadata"]["transaction_id"] == "999"

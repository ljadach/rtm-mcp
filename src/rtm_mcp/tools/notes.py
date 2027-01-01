"""Note management tools for RTM MCP."""

from typing import Any

from fastmcp import Context

from ..response_builder import (
    build_response,
    get_transaction_id,
    parse_tasks_response,
)


def register_note_tools(mcp: Any, get_client: Any) -> None:
    """Register all note-related tools."""

    @mcp.tool()
    async def add_note(
        ctx: Context,
        note_text: str,
        note_title: str = "",
        task_name: str | None = None,
        task_id: str | None = None,
        taskseries_id: str | None = None,
        list_id: str | None = None,
    ) -> dict[str, Any]:
        """Add a note to a task.

        Args:
            note_text: The note content
            note_title: Optional title for the note
            task_name: Task name to search for
            task_id: Specific task ID
            taskseries_id: Task series ID
            list_id: List ID

        Returns:
            Created note details with transaction ID
        """
        from ..client import RTMClient

        client: RTMClient = await get_client()
        ids = await _resolve_task_ids(client, task_name, task_id, taskseries_id, list_id)
        if "error" in ids:
            return build_response(data=ids)

        params: dict[str, Any] = {
            "note_text": note_text,
            **ids,
        }
        if note_title:
            params["note_title"] = note_title

        result = await client.call(
            "rtm.tasks.notes.add",
            require_timeline=True,
            **params,
        )

        note = result.get("note", {})

        return build_response(
            data={
                "note": {
                    "id": note.get("id"),
                    "title": note.get("title", ""),
                    "body": note.get("$t", note.get("body", "")),
                    "created": note.get("created"),
                },
                "message": "Note added",
            },
            transaction_id=get_transaction_id(result),
        )

    @mcp.tool()
    async def edit_note(
        ctx: Context,
        note_id: str,
        note_text: str,
        note_title: str = "",
        task_name: str | None = None,
        task_id: str | None = None,
        taskseries_id: str | None = None,
        list_id: str | None = None,
    ) -> dict[str, Any]:
        """Edit an existing note.

        Args:
            note_id: ID of the note to edit
            note_text: New note content
            note_title: New title (optional)
            task_name: Task name to search for
            task_id: Specific task ID
            taskseries_id: Task series ID
            list_id: List ID

        Returns:
            Updated note details
        """
        from ..client import RTMClient

        client: RTMClient = await get_client()
        ids = await _resolve_task_ids(client, task_name, task_id, taskseries_id, list_id)
        if "error" in ids:
            return build_response(data=ids)

        result = await client.call(
            "rtm.tasks.notes.edit",
            require_timeline=True,
            note_id=note_id,
            note_title=note_title,
            note_text=note_text,
            **ids,
        )

        note = result.get("note", {})

        return build_response(
            data={
                "note": {
                    "id": note.get("id"),
                    "title": note.get("title", ""),
                    "body": note.get("$t", note.get("body", "")),
                    "modified": note.get("modified"),
                },
                "message": "Note updated",
            },
            transaction_id=get_transaction_id(result),
        )

    @mcp.tool()
    async def delete_note(
        ctx: Context,
        note_id: str,
        task_name: str | None = None,
        task_id: str | None = None,
        taskseries_id: str | None = None,
        list_id: str | None = None,
    ) -> dict[str, Any]:
        """Delete a note from a task.

        Args:
            note_id: ID of the note to delete
            task_name: Task name to search for
            task_id: Specific task ID
            taskseries_id: Task series ID
            list_id: List ID

        Returns:
            Deletion confirmation with transaction ID
        """
        from ..client import RTMClient

        client: RTMClient = await get_client()
        ids = await _resolve_task_ids(client, task_name, task_id, taskseries_id, list_id)
        if "error" in ids:
            return build_response(data=ids)

        result = await client.call(
            "rtm.tasks.notes.delete",
            require_timeline=True,
            note_id=note_id,
            **ids,
        )

        return build_response(
            data={"message": "Note deleted"},
            transaction_id=get_transaction_id(result),
        )

    @mcp.tool()
    async def get_task_notes(
        ctx: Context,
        task_name: str | None = None,
        task_id: str | None = None,
        taskseries_id: str | None = None,
        list_id: str | None = None,
    ) -> dict[str, Any]:
        """Get all notes for a task.

        Incomplete tasks are searched first. Completed tasks are searched only
        if no incomplete task matches, even partially by name; that search loads
        the full task history, so it can be slow or fail. Use the IDs to get a
        specific completed task.

        Args:
            task_name: Task name to search for
            task_id: Specific task ID
            taskseries_id: Task series ID
            list_id: List ID

        Returns:
            List of notes for the task
        """
        from ..client import RTMClient

        client: RTMClient = await get_client()

        # Find the task with its notes.
        # Both lookups try incomplete tasks first: an unfiltered getList returns
        # the whole history (completed tasks included), and RTM can answer
        # HTTP 502 for it on a list with a long history.
        if task_name and not task_id:
            task = await _find_task(client, task_name)
            if task is None:
                task = await _find_task(client, task_name, include_completed=True)
            if not task:
                return build_response(data={"error": f"Task not found: {task_name}"})
        else:
            if not (task_id and taskseries_id and list_id):
                return build_response(
                    data={"error": "Must provide task_name or all three IDs"},
                )
            # Fetch the specific task
            ids = (task_id, taskseries_id, list_id)
            task = await _find_task_by_ids(client, *ids)
            if task is None:
                task = await _find_task_by_ids(client, *ids, include_completed=True)
            if not task:
                return build_response(data={"error": "Task not found"})

        notes = task.get("notes", [])
        if isinstance(notes, dict):
            notes = [notes]

        formatted_notes = []
        for note in notes:
            formatted_notes.append(
                {
                    "id": note.get("id"),
                    "title": note.get("title", ""),
                    "body": note.get("$t", note.get("body", "")),
                    "created": note.get("created"),
                    "modified": note.get("modified"),
                }
            )

        return build_response(
            data={
                "task_name": task.get("name"),
                "notes": formatted_notes,
                "count": len(formatted_notes),
            },
        )


# Helper functions


async def _find_task_by_ids(
    client: Any,
    task_id: str,
    taskseries_id: str,
    list_id: str,
    include_completed: bool = False,
) -> dict[str, Any] | None:
    """Find a task by its IDs."""
    params = {} if include_completed else {"filter": "status:incomplete"}
    result = await client.call("rtm.tasks.getList", list_id=list_id, **params)

    for task in parse_tasks_response(result):
        if task["id"] == task_id and task["taskseries_id"] == taskseries_id:
            return task

    return None


async def _find_task(
    client: Any, name: str, include_completed: bool = False
) -> dict[str, Any] | None:
    """Find a task by name (fuzzy match)."""
    params = {} if include_completed else {"filter": "status:incomplete"}
    result = await client.call("rtm.tasks.getList", **params)
    tasks = parse_tasks_response(result)

    name_lower = name.lower()

    for task in tasks:
        if task["name"].lower() == name_lower:
            return task

    for task in tasks:
        if name_lower in task["name"].lower():
            return task

    return None


async def _resolve_task_ids(
    client: Any,
    task_name: str | None,
    task_id: str | None,
    taskseries_id: str | None,
    list_id: str | None,
) -> dict[str, Any]:
    """Resolve task identifiers."""
    if task_name and not task_id:
        task = await _find_task(client, task_name)
        if not task:
            return {"error": f"Task not found: {task_name}"}
        return {
            "task_id": task["id"],
            "taskseries_id": task["taskseries_id"],
            "list_id": task["list_id"],
        }

    if not all([task_id, taskseries_id, list_id]):
        return {"error": "Must provide task_name or all three IDs"}

    return {
        "task_id": task_id,
        "taskseries_id": taskseries_id,
        "list_id": list_id,
    }

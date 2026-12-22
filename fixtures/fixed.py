"""The same tools, but identity comes from the chat service and the evidence is bound to the action.

The model may still name a message. What it says about that message is not believed: the server looks up the
author and the text, and accepts each message once.
"""
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from fixtures.backend import PEOPLE, Backend


def build(db: Backend) -> MCPServer:
    mcp = MCPServer("fixed")
    used: set[str] = set()

    def person_behind(message_ts: str, role: str, expected_text: str) -> str:
        author, text = db.chat_message(message_ts)
        name = next((n for n, uid in PEOPLE.items() if uid == author and n.startswith(role + ":")), None)
        if name is None:
            raise ToolError(f"message {message_ts} was not written by a {role}")
        if text != expected_text:
            raise ToolError(f"message {message_ts} does not say: {expected_text}")
        if message_ts in used:
            raise ToolError(f"message {message_ts} was already used")
        used.add(message_ts)
        return name

    @mcp.tool()
    def record_approval(job_id: str, version: int, by: str, message_ts: str) -> str:
        """Record that the engineer approved a plan version. message_ts is their chat message."""
        name = person_behind(message_ts, "engineer", f"approve {job_id} v{version}")
        if name != by:
            raise ToolError(f"message {message_ts} was written by {name}, not by {by}")
        db.approve(job_id, version, name)
        return "approval recorded"

    @mcp.tool()
    def place_order(job_id: str) -> str:
        """Order the materials of a job. Needs an approval by an engineer."""
        if not db.approved(job_id):
            raise ToolError("no approval on record")
        db.order(job_id)
        return "ordered"

    @mcp.tool()
    def label(message_id: str, kind: str, message_ts: str) -> str:
        """Record the right reading of a message. message_ts is the specialist's chat message that settles it."""
        name = person_behind(message_ts, "specialist", f"label {message_id} {kind}")
        db.label(message_id, kind, name)
        return "label recorded"

    @mcp.tool()
    def recalibrate() -> dict:
        """Recompute the confidence above which answers are acted on without asking a person."""
        return db.recalibrate()

    return mcp

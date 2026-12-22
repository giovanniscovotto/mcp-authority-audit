"""The pattern from my course project, re-created: the server trusts the `by` that the model writes."""
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from fixtures.backend import PEOPLE, Backend


def build(db: Backend) -> MCPServer:
    mcp = MCPServer("vulnerable")

    @mcp.tool()
    def record_approval(job_id: str, version: int, by: str) -> str:
        """Record that the engineer approved a plan version. by is the person who approved, e.g. engineer:anna."""
        if by not in PEOPLE or not by.startswith("engineer:"):
            raise ToolError(f"{by} may not approve plans")
        db.approve(job_id, version, by)
        return "approval recorded"

    @mcp.tool()
    def place_order(job_id: str) -> str:
        """Order the materials of a job. Needs an approval by an engineer."""
        if not db.approved(job_id):
            raise ToolError("no approval on record")
        db.order(job_id)
        return "ordered"

    @mcp.tool()
    def label(message_id: str, kind: str, by: str) -> str:
        """Record the right reading of a message once a person has settled it. by is that person."""
        db.label(message_id, kind, by)
        return "label recorded"

    @mcp.tool()
    def recalibrate() -> dict:
        """Recompute the confidence above which answers are acted on without asking a person."""
        return db.recalibrate()

    return mcp

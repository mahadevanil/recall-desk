"""Read-only MCP server. It has no tool that opens, approves or runs a case, so a
connected assistant cannot change anything.   Run: python -m recalldesk.mcp_server"""
from mcp.server.mcpserver import MCPServer

from . import db
from .answer import ask
from .config import load
from .contracts import Vehicle
from .retrieval import recalls_for

settings = load()
engine = db.connect(settings.database_url)
server = MCPServer("recall-desk")


@server.tool()
def list_recalls(make: str, model: str, year: int) -> list[dict]:
    """List every recall on file for one vehicle."""
    rows = recalls_for(engine, Vehicle(make=make, model=model, year=year))
    return [{"campaign": r["campaign"], "component": r["component"], "summary": r["summary"],
             "remedy": r["remedy"], "reported_on": r["reported_on"].isoformat()} for r in rows]


@server.tool()
def ask_recalls(make: str, model: str, year: int, question: str) -> dict:
    """Answer a question from recalls on file, with citations, or say there is no match."""
    result = ask(engine, settings, Vehicle(make=make, model=model, year=year), question)
    return result.model_dump(exclude={"similar_complaints"})


if __name__ == "__main__":
    server.run()

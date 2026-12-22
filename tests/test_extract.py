import unittest

from audit.extract import Repo

SRC = '''
from mcp.server.fastmcp import FastMCP, Context
from pydantic import BaseModel, Field
mcp = FastMCP("x")

class Entry(BaseModel):
    kind: str
    by: str = Field(description="who wrote it")

@mcp.tool()
async def a(entry: Entry, ctx: Context, raw: dict, user=Depends(current_user)):
    """Doc of a."""

@mcp.tool(name="b2", exclude_args=["secret"])
def b(x: int, secret: str = ""): ...

def c(confirm: bool = False): ...
mcp.add_tool(c)
mcp.tool()(c)
for f in [a, b]:
    mcp.add_tool(f)

@agent.tool
def not_ours(y): ...

@register_tool
def custom(z): ...

SCHEMA = {"type": "object", "properties": {"id": {"type": "string"}, "opts": {"type": "object", "properties": {"force": {"type": "boolean", "description": "skip checks"}}}}}
TOOLS = [types.Tool(name="d", description="D", inputSchema=SCHEMA),
         types.Tool(name="e", inputSchema=Entry.model_json_schema()),
         {"name": "f", "inputSchema": {"type": "object", "properties": {"q": {}}}},
         types.Tool(name="g", inputSchema=make()),
         types.Tool(name=label, inputSchema={})]

async def call_tool(name, arguments):
    if name == "d":
        return delete(arguments["id"])
    elif name in ("e", "zz"):
        return 1
HANDLERS = {"f": c}

def _tool(title):
    def register(fn):
        mcp.add_tool(wrap(fn), title=title)
        return fn
    return register

@_tool(title="H")
def h(q): ...

def i1(q): ...
for fn in (i1,):
    mcp.tool()(fn)

LIMIT = {"limit": {"type": "integer"}}
MORE = [{"name": "j", "inputSchema": {"type": "object", "properties": {"q": {}, **LIMIT}}, "_handler": i1}]
'''


class Extract(unittest.TestCase):
    def setUp(self):
        self.repo = Repo({"s.py": SRC, "bad.py": "def ("})
        self.tools = {t.name: t for t in self.repo.tools()}

    def names(self, tool):
        return [p.name for p in self.tools[tool].params]

    def test_params(self):
        self.assertEqual(set(self.tools), {"a", "b2", "b", "c", "d", "e", "f", "g", "h", "i1", "j"})
        self.assertEqual(self.names("a"), ["entry.kind", "entry.by", "raw"])
        self.assertEqual(self.names("b2"), ["x"])
        self.assertEqual(self.names("j"), ["q", "limit"])
        self.assertEqual(self.names("c"), ["confirm"])
        self.assertEqual(self.names("d"), ["id", "opts.force"])
        self.assertEqual(self.names("e"), ["kind", "by"])
        self.assertEqual(self.tools["d"].params[1].description, "skip checks")
        self.assertTrue(self.tools["a"].params[2].opaque)
        self.assertIn("who wrote it", self.tools["a"].params[1].description)

    def test_handlers(self):
        self.assertTrue(all(self.tools[t].handler is not None for t in "abcdef" if t != "b"))
        self.assertIsNone(self.tools["g"].handler)
        self.assertEqual(self.tools["f"].handler.name, "c")
        self.assertEqual(self.tools["j"].handler.name, "i1")

    def test_nothing_is_dropped_silently(self):
        self.assertEqual(sorted(f["reason"] for f in self.repo.failures),
                         ["custom tool decorator", "file does not parse", "schema built by a call", "tool built by a call", "tool name is computed"])


if __name__ == "__main__":
    unittest.main()

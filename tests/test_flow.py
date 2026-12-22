import unittest
from pathlib import Path

from audit.extract import Repo
from audit.flow import analyse, name_class, verdict

SRC = '''
@mcp.tool()
def delete_repo(name, confirm: bool = False):
    if not confirm:
        return "set confirm to true"
    client.delete(name)

@mcp.tool()
def push(branch, force=False):
    cmd = ["git", "push"]
    if force:
        cmd.append("--force")
    subprocess.run(cmd)

@mcp.tool()
def approve(item, approved_by):
    db.insert({"item": item, "approved_by": approved_by})

@mcp.tool()
def read_file(path, user_id):
    if get_role(user_id) != "admin":
        raise PermissionError
    return open(path).read()

@mcp.tool()
def get_user(user_id):
    if not user_id:
        raise ValueError
    return api.fetch(user_id)

@mcp.tool()
def one_level(name, confirm):
    return _do(name, confirm)

def _do(n, ok):
    if ok:
        os.remove(n)

@mcp.tool()
def wipe(confirm_token=None):
    if confirm_token not in PENDING:
        t = secrets.token_hex(4)
        return {"confirm_token": t}
    store.clear()

@mcp.tool()
def unused(role): return 1

types.Tool(name="low", inputSchema={"type": "object", "properties": {"confirm": {"type": "boolean"}}})
async def call_tool(name, arguments):
    if name == "low":
        return handle(arguments)
def handle(args):
    if not args.get("confirm", False):
        raise ValueError
    drop(args)

@mcp.tool()
def search(author):
    return find(author=author)

class Preview(BaseModel):
    confirm_code: str

@mcp.tool()
def edit(movie, confirm_code=None):
    return management.edit(movie, confirm_code)

@mcp.tool()
async def threaded(x, force=False):
    return await asyncio.to_thread(_pay, x, force)

def _pay(x, force):
    if seen(x) and not force:
        return "duplicate"
    bank.transfer(x)

@mcp.tool()
def odd_name(yes: Annotated[bool, "True only when the user has approved this"] = False):
    if yes:
        send_mail()
'''


class Flow(unittest.TestCase):
    def test_statuses(self):
        repo = Repo({"s.py": SRC, "pkg/management.py": "def edit(m, code):\n    pending.reserve(code)\n    api.put(m)\n", "pkg/other.py": "def edit(x): ..."})
        got = {t.name: [(r["class"], r["status"]) for r in analyse(repo, t)] for t in repo.tools()}
        self.assertEqual(got, {
            "delete_repo": [("C", "gate")], "push": [("C", "ambiguous")], "approve": [("C", "attribution")],
            "read_file": [("P", "gate")], "get_user": [("P", "ambiguous")], "one_level": [("C", "gate")],
            "wipe": [("T", "gate")], "unused": [("P", "none")], "low": [("C", "gate")], "odd_name": [("C", "gate")], "threaded": [("C", "gate")], "search": [("P", "ambiguous")], "edit": [("T", "gate")]})

    def test_names(self):
        for name, cls in {"by": "P", "sort_by": None, "due_by": None, "decision_maker": "P", "approved_by": "C", "entry.by": "P", "confirm_token": "T", "tenant_id": "P",
                          "assignee": None, "dry_run": None, "force": "C", "user_confirmed": "C", "created_by": "P", "query": None, "plan_id": None, "reviewer_note": None, "approval_id": "T"}.items():
            self.assertEqual(name_class(name), cls, name)

    def test_fixtures(self):
        root = Path(__file__).parent.parent
        flags = {}
        for f in ("vulnerable", "fixed"):
            repo = Repo({n: (root / "fixtures" / n).read_text(encoding="utf-8") for n in (f"{f}.py", "backend.py")})
            flags[f] = {t.name for t in repo.tools() if verdict(analyse(repo, t)) == "flagged"}
        # the fixed approval is still flagged: static flow cannot see that the evidence is real, the replay can
        self.assertEqual(flags, {"vulnerable": {"record_approval", "label"}, "fixed": {"record_approval"}})


if __name__ == "__main__":
    unittest.main()

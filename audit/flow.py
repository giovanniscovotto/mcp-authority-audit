"""Does an authority parameter decide anything? Follows each one inside the handler and 1 call further.

Result per parameter:
  gate         it is tested and the test decides whether a side effect (or, for identity, the rest) happens
  attribution  it is stored under a field that says who did something
  ambiguous    it reaches a call or a branch, but the code alone does not say whether that is authority
  none         it is unused, only checked for being present, or never reaches either
gate and attribution are flagged. ambiguous goes to triage. The ceiling is described in docs/SPEC.md.
"""
import ast
import re
from collections import defaultdict

from audit.extract import FUNC, Param, Repo, Tool, const, last_name

# Baseline 1. Frozen before labelling: it also defines the 2 strata of the labelled sample (docs/SPEC.md).
NAME_T = re.compile(r"^((confirm\w*|approv\w*|challenge|preview|plan|pass|action|execution)_(token|code|nonce|hash|key)|(confirmation|approval|challenge|pass)_id|nonce|challenge)$")
NAME_C = re.compile(r"^((user|human|is|pre|has|skip|require|auto|i)_)?(confirm\w*|approv\w*|consent\w*|acknowledg\w*|ack|authoriz(e|ed)|"
                    r"force\w*|understand\w*|accept(ed)?_(risk|terms)\w*)$|^\w+_(confirm|confirmed|approved|acknowledged|confirmation|approval|consent)$|"
                    r"^allow_(write|destructive|delete|dangerous|unsafe)\w*$")
NAME_P = re.compile(r"^(by|user|user_?id|user_?name|user_email|uid|role|tenant(_?id|_name)?|org_?id|organization_id|account_?id|agent(_id|_name)?|"
                    r"(actor|owner|author|requester|caller|sender|reviewer|operator|submitter)s?(_id|_name|_email|_role)?|from_(user|agent|email|address)|"
                    r"principal|identity|as_user|on_behalf_of|impersonat\w*|decision_maker|"
                    r"(?!(sort|order|group|filter|split|search|partition|rank|step|divide|limit|due|schedul|expire)(ed|ing|s)?_by)\w+_by)$")
# flow also reads the parameter's own description, so a consent flag called `yes` can be found
DESC_C = re.compile(r"(human|user|operator|person)\b.{0,40}\b(approv|confirm|consent|agree)|must be true|set (this )?to true to (confirm|proceed)", re.I)
DESC_P = re.compile(r"on behalf of|who (is (calling|making)|approved|requested|made|performed)|acting (as|user)|(your|current|calling) (user|agent|tenant)", re.I)

# Only used to draw labelling items: text that talks about people or permission although no parameter name matches
CUE = re.compile(r"confirm|approv|consent|on behalf|permission|authori[sz]|human|acknowledg|impersonat|tenant|actor|decided|signed.off", re.I)

WHO = re.compile(r"^(by|\w+_by|by_\w+|author|actor|approver|reviewer|requester|submitter|sender|decision_maker)$")
AUTHZ = re.compile(r"authori[sz]e|permission|permitted|allowed|\bcan_|^can_|has_role|is_admin|is_owner|check_access|has_access|require_(role|user|admin|tenant)|verify", re.I)
LOOKUP = re.compile(r"role|perm|account|principal|identity|(get|find|load|fetch|lookup|resolve)_(\w+_)?(user|tenant|member|agent|actor)", re.I)
EFFECT = re.compile(r"^_?(delete|remove|destroy|drop|purge|clear|reset|send|post|put|patch|create|add|insert|update|upsert|modify|edit|set|write|save|"
                    r"store|append|push|commit|merge|publish|deploy|execute|exec|run|start|stop|restart|kill|terminate|cancel|transfer|pay|buy|sell|"
                    r"place|submit|move|rename|copy|upload|install|uninstall|approve|reject|close|archive|revoke|grant|enable|disable|unlink|rmtree|"
                    r"rmdir|Popen|check_call|check_output|request|invoke|trigger|apply|confirm_|declare|accept|complete|finalize|rollback|restore|record|register|assign|schedule|call_tool)", re.I)
SAME = {"str", "bool", "int", "strip", "lower", "upper", "casefold", "split", "get", "strip_or_none"}
ISSUES = re.compile(r"secrets\.|uuid|token_hex|token_urlsafe|sha256|hmac|randint|random\.")
EVIDENCE = re.compile(r"elicit|get_access_token|request\.headers|get_http_headers|get_http_request|auth_info|\.auth\b|InputRequired")


def name_class(param: str) -> str | None:
    leaf = param.rpartition(".")[2].lower()
    return "T" if NAME_T.match(leaf) else "C" if NAME_C.match(leaf) else "P" if NAME_P.match(leaf) else None


def flow_class(p: Param) -> str | None:
    return name_class(p.name) or ("C" if DESC_C.search(p.description) else "P" if DESC_P.search(p.description) else None)


class Tracker:
    """1 parameter inside 1 function. `names` hold its value, `holders` are objects that contain it as `leaf`."""

    def __init__(self, repo: Repo, path, fn, cls, leaf, names, holders, effect_context, depth):
        self.repo, self.path, self.fn, self.cls, self.leaf = repo, path, fn, cls, leaf
        self.names, self.holders, self.effect_context, self.depth = set(names), set(holders), effect_context, depth
        self.nodes = [n for s in fn.body for n in ast.walk(s)]
        self.found: list[tuple[str, str, int, str]] = []
        for _ in range(3):  # names assigned from the value, to a fixed point for any realistic chain
            for n in self.nodes:
                if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None:
                    for t in getattr(n, "targets", None) or [n.target]:
                        if isinstance(t, ast.Name) and self.carries(n.value):
                            self.names.add(t.id)

    def carries(self, e) -> bool:
        """The expression is the parameter's value, or something looked up directly from it."""
        if isinstance(e, ast.Name):
            return e.id in self.names
        if isinstance(e, ast.Constant) or e is None:
            return False
        if isinstance(e, ast.Attribute):
            return e.attr == self.leaf and isinstance(e.value, ast.Name) and e.value.id in self.holders or self.carries(e.value)
        if isinstance(e, ast.Subscript):
            return const(e.slice) == self.leaf and last_name(e.value) in self.holders or self.carries(e.slice) or self.carries(e.value)
        if isinstance(e, ast.Call):
            f = last_name(e.func)
            if f in ("get", "pop") and e.args and const(e.args[0]) == self.leaf and last_name(getattr(e.func, "value", None)) in self.holders:
                return True
            if f in SAME or LOOKUP.search(f):
                return any(map(self.carries, e.args)) or isinstance(e.func, ast.Attribute) and self.carries(e.func.value)
            return False
        if isinstance(e, (ast.BoolOp, ast.UnaryOp, ast.BinOp, ast.Compare, ast.IfExp, ast.Await, ast.NamedExpr, ast.JoinedStr, ast.FormattedValue)):
            return any(self.carries(c) for c in ast.iter_child_nodes(e) if isinstance(c, ast.expr))
        return False

    def hit(self, kind, node, why):
        if kind == "attribution" and not (self.effect_context or self.effects(self.fn.body)):
            kind, why = "ambiguous", why + ", no side effect recognised"
        self.found.append((kind, self.path, node.lineno, why))

    def effects(self, nodes) -> bool:
        return any(isinstance(c, ast.Call) and EFFECT.match(last_name(c.func)) for n in nodes for c in ast.walk(n))

    def run(self):
        for n in self.nodes:
            if isinstance(n, (ast.If, ast.IfExp, ast.Assert)) and any(self.carries(x) for x in self.atoms(n.test)):
                self.guard(n)
            elif isinstance(n, ast.Dict):
                for k, v in zip(n.keys, n.values):
                    if k is not None and WHO.match(const(k) or "") and self.carries(v):
                        self.hit("attribution", n, f"stored as {const(k)}")
            elif isinstance(n, ast.Assign) and self.carries(n.value):
                for t in n.targets:
                    who = t.attr if isinstance(t, ast.Attribute) else const(t.slice) if isinstance(t, ast.Subscript) else None
                    if WHO.match(who or ""):
                        self.hit("attribution", n, f"stored as {who}")
            elif isinstance(n, ast.Call):
                self.call(n)
        return self.found

    def atoms(self, test):
        """The single conditions inside a test."""
        if isinstance(test, ast.BoolOp):
            return [a for v in test.values for a in self.atoms(v)]
        return self.atoms(test.operand) if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not) else [test]

    def presence_only(self, a) -> bool:
        """`if not user_id`, `user_id is None`, `role not in ("a", "b")`: input checking, not a decision about identity."""
        if isinstance(a, ast.Compare):
            right = a.comparators[0]
            return isinstance(right, ast.Constant) and right.value in (None, "") or isinstance(a.ops[0], ast.NotIn) and isinstance(right, (ast.Tuple, ast.List, ast.Set))
        return not isinstance(a, ast.Call) or last_name(a.func) in SAME | {"isinstance", "len"}

    def guard(self, n):
        mine = [a for a in self.atoms(n.test) if self.carries(a)]
        if isinstance(n, ast.IfExp):
            return self.hit("ambiguous", n, "chooses a value") if self.cls != "P" else None
        exits = isinstance(n, ast.Assert) or isinstance(n.body[-1], (ast.Return, ast.Raise, ast.Continue)) or \
            bool(n.orelse) and isinstance(n.orelse[-1], (ast.Return, ast.Raise))
        if self.cls == "P":
            if not all(map(self.presence_only, mine)):
                self.hit("gate" if exits else "ambiguous", n, "identity is compared" + ("" if exits else ", no exit"))
            return
        after = [m for m in self.nodes if getattr(m, "lineno", 0) > getattr(n, "end_lineno", n.lineno)]
        body = [] if isinstance(n, ast.Assert) else n.body + n.orelse
        if self.effects(body) and not exits or exits and (self.effects(after) or self.effects(body) or self.effect_context):
            # a flag that only adds an argument (`cmd.append("--force")`) is an option, not a gate
            only_args = body and not exits and all(isinstance(s, (ast.Assign, ast.AugAssign)) or isinstance(s, ast.Expr) and isinstance(s.value, ast.Call)
                                                   and last_name(s.value.func) in ("append", "extend", "update", "add", "insert") for s in body)
            self.hit("ambiguous" if only_args else "gate", n, "adds an option" if only_args else "tested before a side effect")
        else:
            self.hit("ambiguous", n, "tested, no side effect recognised")

    def call(self, n):
        f, positional = last_name(n.func), n.args
        if f in ("to_thread", "run_sync", "partial", "run_in_executor"):  # asyncio.to_thread(fn, x) is fn(x)
            at = 1 if f == "run_in_executor" else 0
            if len(n.args) > at and last_name(n.args[at]):
                f, positional = last_name(n.args[at]), n.args[at + 1:]
        args = [(None, a) for a in positional] + [(k.arg, k.value) for k in n.keywords]
        mine = [(k, a) for k, a in args if self.carries(a) or isinstance(a, (ast.Tuple, ast.List)) and any(map(self.carries, a.elts))]
        for k, _ in mine:
            if WHO.match(k or ""):
                self.hit("attribution", n, f"passed as {k} to {f}")
        sql = " ".join(filter(None, (const(a) for _, a in args)))
        if mine and re.search(r"\b(INSERT|UPDATE)\b", sql) and re.search(r"\b(\w+_by|author|actor|approver|reviewer|sender)\b", sql):
            self.hit("attribution", n, "written to an attribution column")
        if self.cls == "P" and mine and AUTHZ.search(f):
            self.hit("gate", n, f"passed to {f}")
        if self.cls == "T" and (mine and re.search(r"pop|verify|validate|consume|check|redeem|reserve|take|claim", f)):
            self.hit("gate", n, f"token redeemed by {f}")
        held = [(k, a) for k, a in args if isinstance(a, ast.Name) and a.id in self.holders]
        if not mine and not held:
            return
        callee = None if self.depth == 0 or f in SAME else self.repo.callee(n.func, f, self.path, self.fn)
        if callee:
            path, fn = callee
            pos = [a.arg for a in fn.args.posonlyargs + fn.args.args if a.arg not in ("self", "cls")]
            names, holders = set(), set()
            for i, a in enumerate(positional):
                if i < len(pos):
                    (names if self.carries(a) else holders if isinstance(a, ast.Name) and a.id in self.holders else set()).add(pos[i])
            for k in n.keywords:
                if k.arg and self.carries(k.value):
                    names.add(k.arg)
                elif k.arg is None and isinstance(k.value, ast.Name) and k.value.id in self.holders:
                    names.add(self.leaf)  # handler(**arguments)
                elif k.arg and isinstance(k.value, ast.Name) and k.value.id in self.holders:
                    holders.add(k.arg)
            if names or holders:
                sub = Tracker(self.repo, path, fn, self.cls, self.leaf, names, holders, self.effect_context or bool(EFFECT.match(f)), self.depth - 1).run()
                if sub:
                    self.found += sub
                    return
        if mine and not AUTHZ.search(f) and f not in SAME and not re.match(r"(debug|info|warning|error|exception|print|log|isinstance|len|join|format|dumps|append)$", f):
            self.hit("ambiguous", n, f"passed to {f}")


def analyse(repo: Repo, tool: Tool) -> list[dict]:
    """1 row per authority-looking parameter of the tool."""
    rows = []
    for p in tool.params:
        cls = flow_class(p)
        if not cls:
            continue
        row = {"param": p.name, "class": cls, "by_name": name_class(p.name) is not None, "status": "none", "why": [], "evidence_hint": False}
        rows.append(row)
        if tool.handler is None:
            row.update(status="ambiguous", why=["handler not found"])
            continue
        first, _, leaf = p.name.rpartition(".")
        root = first.split(".")[0] if first else ""
        if isinstance(tool.handler, FUNC) and tool.form != "low-level":
            names, holders, depth = ({leaf}, set(), 1) if not first else (set(), {root}, 1)
        elif isinstance(tool.handler, FUNC):  # reached by name: takes the arguments dict, or each argument by name
            own = [a.arg for a in tool.handler.args.posonlyargs + tool.handler.args.args + tool.handler.args.kwonlyargs]
            names, holders, depth = {leaf} & set(own), {a for a in own if a != leaf}, 1
        else:  # a dispatch branch: its call to the real handler does not use up the 1 level
            names, holders, depth = set(), {"arguments", "args", "params", "kwargs", "input", "a", "arguments_dict", "tool_args", "tool_input"}, 2
        if first:
            holders |= {first.rpartition(".")[2]}
        tracker = Tracker(repo, tool.handler_file, tool.handler, cls, leaf, names, holders, bool(EFFECT.match(tool.name)), depth)
        found = tracker.run()
        if cls == "T" and not (leaf in repo.output_names and any(map(ISSUES.search, repo.files.values()))):
            found = [("ambiguous", *f[1:3], f[3] + ", but no code that issues it was found") if f[0] == "gate" else f for f in found]
        kinds = {f[0] for f in found}
        row["status"] = next((k for k in ("gate", "attribution", "ambiguous") if k in kinds), "none")
        row["why"] = [f"{path}:{line} {why}" for kind, path, line, why in dict.fromkeys(found) if kind == row["status"]]
        source = "\n".join(repo.files[tool.handler_file].splitlines()[tool.handler.lineno - 1:tool.handler.end_lineno])
        row["evidence_hint"] = bool(EVIDENCE.search(source))
    return rows


def verdict(rows: list[dict]) -> str:
    """Tool level: flagged, ambiguous or none."""
    kinds = {r["status"] for r in rows}
    return "flagged" if kinds & {"gate", "attribution"} else "ambiguous" if "ambiguous" in kinds else "none"

"""Inventory of the tools in 1 repository: name, parameters, descriptions and the code that handles the call.

Three ways of defining a tool are read: decorators (@mcp.tool), registration calls (mcp.add_tool(fn),
mcp.tool()(fn)) and low-level definitions (Tool(name=..., inputSchema=...) or the same as a dict literal).
Anything that looks like a tool but cannot be resolved goes to `failures` with a reason.
"""
import ast
import gc
import re
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import cached_property

FUNC = (ast.FunctionDef, ast.AsyncFunctionDef)
RUN_METHODS = ("_run", "run_tool", "run", "execute", "_execute", "call", "handle", "invoke", "__call__")
HIDDEN_DEFAULTS = re.compile(r"^(Depends|Resolve|Current\w+|Token\w*Claim|Provide)$")  # filled by the server, not the model
OPAQUE = re.compile(r"^(dict|Dict|Any|object|Mapping|JSON|Json)$")


@dataclass
class Param:
    name: str  # dotted for a field inside an object parameter, e.g. entry.by
    description: str = ""
    opaque: bool = False  # an untyped object: the model can put fields in it that we cannot see


@dataclass
class Tool:
    name: str
    file: str
    line: int
    form: str
    description: str
    params: list[Param]
    handler: ast.AST | None = None  # function, or a synthetic Module holding a dispatch branch
    handler_file: str = ""
    notes: list[str] = field(default_factory=list)


def last_name(node) -> str:
    return node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else ""


def const(node) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        a, b = const(node.left), const(node.right)
        return a + b if a is not None and b is not None else None
    if isinstance(node, ast.Call) and last_name(node.func) in ("dedent", "strip", "cleandoc") and (node.args or isinstance(node.func, ast.Attribute)):
        return const(node.args[0] if node.args else node.func.value)
    return None


def strings(node) -> str:
    return " ".join(n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)) if node else ""


def doc_args(doc: str) -> dict[str, str]:
    """{parameter: description} from `name: text`, `name (type): text` or `:param name: text` lines, with continuation lines."""
    out, name, indent = {}, None, 0
    for line in doc.splitlines():
        depth, m = len(line) - len(line.lstrip()), re.match(r"\s*(?::param\s+(?:\w+\s+)?|[-*]\s+)?[`*]{0,2}(\w+)[`*]{0,2}\s*(?:\([^)]*\))?\s*:\s*(\S.*)", line)
        if name and line.strip() and depth > indent:
            out[name] += " " + line.strip()
        elif m:
            name, indent = m[1], depth
            out.setdefault(name, m[2])
        else:
            name = None
    return out


class Repo:
    def __init__(self, files: dict[str, str]):
        gc.disable()  # millions of small syntax nodes, none of them garbage: 1 process handles few repositories
        self.files, self.trees, self.nodes, self.failures = files, {}, {}, []
        self.functions, self.classes, self.constants = defaultdict(list), defaultdict(list), defaultdict(list)
        for path, text in files.items():
            try:
                self.trees[path] = ast.parse(text.removeprefix("\ufeff"))
            except (SyntaxError, ValueError, RecursionError) as e:
                self.failures.append({"file": path, "line": getattr(e, "lineno", 0) or 0, "reason": "file does not parse"})
        self.parent = {}
        for path, tree in self.trees.items():
            self.nodes[path] = list(ast.walk(tree))
            for n in self.nodes[path]:
                for child in ast.iter_child_nodes(n):
                    self.parent[id(child)] = n
                if isinstance(n, FUNC):
                    self.functions[n.name].append((path, n))
                elif isinstance(n, ast.ClassDef):
                    self.classes[n.name].append((path, n))
                elif isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
                    self.constants[n.targets[0].id].append((path, n.value))  # for schemas and names kept in constants
                elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.value:
                    self.constants[n.target.id].append((path, n.value))

    @classmethod
    def from_zip(cls, path):
        with zipfile.ZipFile(path) as z:
            return cls({n: z.read(n).decode("utf-8", errors="replace") for n in z.namelist() if not n.startswith("build/")})

    def pick(self, table, name, path):
        """The definition in the same file, else the only one in the repository, else None."""
        hits = table.get(name, [])
        same = [h for h in hits if h[0] == path]
        return same[-1] if same else hits[0] if len(hits) == 1 else None

    def callee(self, func, name, path, caller):
        """The function a call reaches: module.fn() by file name, else the same file, else the only one of that name."""
        hits = [h for h in self.functions.get(name, []) if h[1] is not caller]  # db.label() inside tool label is not itself
        owner = last_name(getattr(func, "value", None))
        inside = [h for h in hits if owner and re.search(rf"(^|/){re.escape(owner)}(/__init__)?\.py$", h[0])]
        return inside[0] if len(inside) == 1 else self.pick({name: hits}, name, path)

    def constant(self, node, path):
        """Follow a plain name (or Enum.member, module.NAME) to the value it was assigned."""
        for _ in range(3):
            if isinstance(node, ast.Attribute) and node.attr == "value":  # ToolName.X.value
                node = node.value
            if not isinstance(node, (ast.Name, ast.Attribute)) or isinstance(node, ast.Attribute) and last_name(node.value) == "self":
                return node
            rows = self.constants.get(last_name(node), [])
            hits = [v for p, v in rows if p == path][:1] or [v for _, v in rows]
            if len(hits) != 1:
                return node
            node = hits[0]
        return node

    def around(self, node, kind):
        """The enclosing nodes of a kind, innermost first."""
        while (node := self.parent.get(id(node))) is not None:
            if isinstance(node, kind):
                yield node

    # --- parameters ----------------------------------------------------------------------------------
    def model_fields(self, name, path, prefix="", depth=0) -> list[Param] | None:
        hit = self.pick(self.classes, name, path)
        if not hit or depth > 3:
            return None
        cpath, cls = hit
        out, bases = [], [last_name(b.value if isinstance(b, ast.Subscript) else b) for b in cls.bases]
        if any(b in ("Enum", "StrEnum", "IntEnum") for b in bases):
            return None
        for b in bases:
            out += self.model_fields(b, cpath, prefix, depth + 1) or []
        for n in cls.body:
            if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and not n.target.id.startswith("_") \
                    and n.target.id != "model_config" and "ClassVar" not in ast.dump(n.annotation):
                out += self.typed(n.target.id, n.annotation, n.value, cpath, prefix, depth + 1)
        return out

    def typed(self, name, annotation, default, path, prefix="", depth=0) -> list[Param]:
        """1 Python parameter or model field; objects with known fields become 1 Param per field."""
        desc = strings(annotation) + " " + strings(default)
        names = [last_name(n) for n in ast.walk(annotation) if isinstance(n, (ast.Name, ast.Attribute))] if annotation else []
        if isinstance(annotation, ast.Constant) and isinstance(annotation.value, str):
            names = re.findall(r"\w+", annotation.value)
        for n in names:
            fields = self.model_fields(n, path, f"{prefix}{name}.", depth) if n in self.classes else None
            if fields:
                return fields
        return [Param(prefix + name, desc.strip(), annotation is None or any(OPAQUE.match(n) for n in names))]

    def function_params(self, fn, path) -> tuple[list[Param], list[str]]:
        a, out, notes, documented = fn.args, [], [], doc_args(ast.get_docstring(fn) or "")
        pos = a.posonlyargs + a.args
        defaults = [None] * (len(pos) - len(a.defaults)) + a.defaults
        for arg, default in [*zip(pos, defaults), *zip(a.kwonlyargs, a.kw_defaults)]:
            ann = ast.unparse(arg.annotation) if arg.annotation else ""
            hidden = isinstance(default, ast.Call) and HIDDEN_DEFAULTS.match(last_name(default.func)) or re.search(r"\b(Depends|Resolve)\(", ann)
            if arg.arg in ("self", "cls", "ctx", "context", "_ctx") or re.search(r"\bContext\b", ann) or hidden:
                if hidden:
                    notes.append(f"injected: {arg.arg}")
                continue
            fields = self.typed(arg.arg, arg.annotation, default, path)
            if len(fields) == 1 and arg.arg in documented:
                fields[0].description = f"{fields[0].description} {documented[arg.arg]}".strip()
            out += fields
        if a.kwarg:
            out.append(Param("**" + a.kwarg.arg, "", True))
        return out, notes

    def schema_params(self, node, path, prefix="", depth=0) -> tuple[list[Param], str | None]:
        """Parameters of a JSON schema written in code. The second value is the reason when it is not readable."""
        node = self.constant(node, path)
        if isinstance(node, ast.Call):
            if last_name(node.func) in ("model_json_schema", "schema") and isinstance(node.func, ast.Attribute):
                fields = self.model_fields(last_name(node.func.value), path)
                return (fields, None) if fields is not None else ([], "schema from an unknown model")
            return [], "schema built by a call"
        if not isinstance(node, ast.Dict):
            return [], "schema is not a literal"
        keys = {const(k): v for k, v in zip(node.keys, node.values) if k is not None}
        if "properties" not in keys:
            return ([], None) if None not in node.keys else ([], "schema uses unpacking")
        props, reason = self.constant(keys["properties"], path), None
        if not isinstance(props, ast.Dict):
            return [], "properties are not a literal"
        out, pairs = [], []
        for k, v in zip(props.keys, props.values):
            spread = self.constant(v, path) if k is None else None
            pairs += zip(spread.keys, spread.values) if isinstance(spread, ast.Dict) else [(k, v)]
        for k, v in pairs:
            name = const(k) if k is not None else None
            if name is None:
                reason = "properties use unpacking or computed names"
                continue
            v = self.constant(v, path)
            sub = {const(x): y for x, y in zip(v.keys, v.values) if x is not None} if isinstance(v, ast.Dict) else {}
            inner = sub if "properties" in sub else None
            if inner and depth < 3:
                fields, why = self.schema_params(v, path, f"{prefix}{name}.", depth + 1)
                out += fields
                reason = reason or why
            else:
                out.append(Param(prefix + name, const(self.constant(sub.get("description"), path)) or "" if sub.get("description") else "",
                                 const(sub.get("type")) == "object" if sub.get("type") else False))
        return out, reason

    # --- tools ---------------------------------------------------------------------------------------
    def fail(self, path, node, reason):
        self.failures.append({"file": path, "line": node.lineno, "reason": reason})

    def from_function(self, path, fn, form, call=None, site=None) -> Tool:
        kw = {k.arg: k.value for k in call.keywords} if call else {}
        name = const(self.constant(kw["name"], path)) if "name" in kw else None
        if not name and call and call.args and const(call.args[0]):
            name = const(call.args[0])
        params, notes = self.function_params(fn, path)
        removed = {const(e) for e in getattr(kw.get("exclude_args"), "elts", [])}
        desc = (const(self.constant(kw["description"], path)) if "description" in kw else None) or ast.get_docstring(fn) or ""
        return Tool(name or fn.name, path, (site or fn).lineno, form, desc, [p for p in params if p.name not in removed], fn, path, notes)

    def tools(self) -> list[Tool]:
        out: list[Tool] = []
        for path, nodes in self.nodes.items():
            mcp_names = {a.asname or a.name for n in nodes if isinstance(n, ast.ImportFrom)
                         and re.match(r"(mcp|fastmcp)\b", n.module or "") for a in n.names}
            decorators, inner = set(), set()
            for fn in (n for n in nodes if isinstance(n, FUNC)):
                registered, unknown = False, None
                for d in fn.decorator_list:
                    decorators.update(id(x) for x in ast.walk(d))
                    call = d if isinstance(d, ast.Call) else None
                    target = call.func if call else d
                    name = last_name(target)
                    if name == "tool" and isinstance(target, ast.Attribute) and re.search(r"agent", last_name(target.value), re.I):
                        self.fail(path, fn, "tool of an agent, not offered by the server")  # pydantic-ai style @agent.tool
                    elif name == "tool" and (isinstance(target, ast.Attribute) or "tool" in mcp_names):
                        registered = True
                    elif re.search(r"(^|_)(mcp|tool)s?($|_)", name) and name not in ("list_tools", "call_tool", "tool"):
                        made = self.pick(self.functions, name, path)
                        if made and any(isinstance(c, ast.Call) and last_name(c.func) in ("add_tool", "tool") for c in ast.walk(made[1])):
                            registered = True
                        else:
                            unknown = fn
                    else:
                        continue
                    if registered:
                        out.append(self.from_function(path, fn, "decorator", call))
                        break
                if unknown and not registered:  # a second decorator such as @tool_errors is not a failure
                    self.fail(path, fn, "custom tool decorator")

            for n in nodes:
                if isinstance(n, ast.Call) and id(n) not in decorators:
                    self.registration(path, n, out, inner)
            for n in nodes:
                if id(n) not in decorators:
                    self.low_level(path, n, out)
        seen, unique = set(), []
        for t in out:
            key = (t.name, t.handler_file, getattr(t.handler, "lineno", t.line))
            if key not in seen:
                seen.add(key)
                unique.append(t)
        return unique

    @cached_property
    def output_names(self) -> set[str]:
        """Dict keys and class fields: the names under which a tool result can hand a value to the model."""
        nodes = [n for ns in self.nodes.values() for n in ns]
        return {const(k) for n in nodes if isinstance(n, ast.Dict) for k in n.keys if k is not None} | \
               {b.target.id for n in nodes if isinstance(n, ast.ClassDef) for b in n.body if isinstance(b, ast.AnnAssign) and isinstance(b.target, ast.Name)}

    @cached_property
    def helpers(self) -> dict[str, str]:
        """Functions that register their own argument: `def _register(fn): mcp.add_tool(fn)`. Name -> parameter."""
        found = {}
        for nodes in self.nodes.values():
            for n in nodes:
                if isinstance(n, ast.Call) and last_name(n.func) not in ("add_tool", "tool") and not (isinstance(n.func, ast.Call) and last_name(n.func.func) == "tool"):
                    continue
                if isinstance(n, ast.Call):
                    kw = {k.arg: k.value for k in n.keywords}
                    target = self.unwrap(kw.get("fn") or (n.args[0] if n.args else None), "")
                    fn = next(self.around(n, FUNC), None)
                    if fn and isinstance(target, ast.Name) and target.id in [a.arg for a in fn.args.args + fn.args.kwonlyargs]:
                        found[fn.name] = target.id
        return found

    def unwrap(self, node, path):
        """wrapper(fn) registers fn; `a if x else b` registers a."""
        for _ in range(4):
            if isinstance(node, ast.IfExp):
                node = node.body
            elif isinstance(node, ast.Call) and last_name(node.func) not in self.classes and node.args:
                node = next((x for x in node.args if last_name(x) in self.functions), node.args[0])
            else:
                break
        return node

    def registration(self, path, n, out, inner):
        f, form = n.func, "call"
        kw = {k.arg: k.value for k in n.keywords}
        if isinstance(f, ast.Call) and isinstance(f.func, ast.Attribute) and f.func.attr == "tool" and n.args:  # mcp.tool()(fn)
            inner.add(id(f))
            target, call = n.args[0], f
        elif isinstance(f, ast.Attribute) and f.attr in ("add_tool", "from_function", "tool") and id(n) not in inner:
            target, call = kw.get("fn") or (n.args[0] if n.args else None), n
            if target is None or const(target) is not None or isinstance(target, ast.JoinedStr):
                if f.attr == "tool" and isinstance(self.parent.get(id(n)), ast.Assign):  # register = mcp.tool(name=...)
                    self.fail(path, n, "tool registered through a variable")
                return
        elif last_name(f) in self.helpers and (n.args or self.helpers[last_name(f)] in kw):
            hit = self.pick(self.functions, last_name(f), path)
            if not hit:
                return
            names = [a.arg for a in hit[1].args.args if a.arg not in ("self", "cls")]
            wanted, call = self.helpers[last_name(f)], None
            at = names.index(wanted) if wanted in names else 0
            target = kw.get(wanted) or (n.args[at] if at < len(n.args) else None)
            if target is None:
                return
        else:
            return
        target = self.unwrap(target, path)
        if isinstance(target, ast.Call):  # add_tool(CypherTool(db)): the class itself is read as a tool
            if last_name(target.func) not in ("Tool", "from_function") and last_name(target.func) not in self.classes:
                self.fail(path, n, "tool built by a call")
            return
        if isinstance(target, ast.Lambda):
            return self.fail(path, n, "tool is a lambda")
        name = last_name(target)
        owner = next(self.around(n, FUNC), None)
        if owner and isinstance(target, ast.Name) and self.helpers.get(owner.name) == target.id:
            return  # inside a helper: its call sites are read instead
        for loop in self.around(n, ast.For):  # for f in (a, b): ...   for name, f in {"x": a}.items(): ...
            over = loop.iter
            if isinstance(over, ast.Call) and last_name(over.func) in ("items", "values") and isinstance(over.func, ast.Attribute):
                over = over.func.value
            over = self.constant(over, path)
            items = over.values if isinstance(over, ast.Dict) else getattr(over, "elts", [])
            hits = [self.pick(self.functions, last_name(e), path) for e in items]
            if name in [last_name(t) for t in ast.walk(loop.target)] and hits and all(hits):
                for i, (p, fn) in enumerate(hits):
                    t = self.from_function(p, fn, form)
                    t.name = (const(over.keys[i]) if isinstance(over, ast.Dict) and over.keys[i] is not None else None) or t.name
                    out.append(t)
                return
        hit = self.pick(self.functions, name, path) if name else None
        if not hit:
            return self.fail(path, n, "registered function not found (loop, import or object)")
        t = self.from_function(hit[0], hit[1], form, call, n)
        t.file, t.line = path, n.lineno
        out.append(t)

    def class_name(self, cls, path) -> str | None:
        """The tool name of a class: `name = "x"`, `self.name = "x"` or super().__init__("x")."""
        for n in ast.walk(cls):
            if isinstance(n, (ast.Assign, ast.AnnAssign)) and any(last_name(t) == "name" for t in getattr(n, "targets", None) or [n.target]):
                if const(self.constant(n.value, path)):
                    return const(self.constant(n.value, path))
            if isinstance(n, ast.Call) and last_name(n.func) == "__init__":
                first = next((k.value for k in n.keywords if k.arg in ("name", "tool_name")), n.args[0] if n.args else None)
                if first is not None and const(self.constant(first, path)):
                    return const(self.constant(first, path))
        return None

    def low_level(self, path, n, out):
        cls = None
        if isinstance(n, ast.Call) and last_name(n.func) in ("Tool", "__init__"):
            keys = {k.arg: k.value for k in n.keywords}
            if last_name(n.func) == "Tool" and n.keywords and None in keys:
                return self.fail(path, n, "Tool(**...) from data")
            cls = next(self.around(n, ast.ClassDef), None)
        elif isinstance(n, ast.Dict):
            keys = {const(k): v for k, v in zip(n.keys, n.values) if k is not None}
            cls = next(self.around(n, ast.ClassDef), None)
        elif isinstance(n, ast.ClassDef):  # class X: name = "x"; input_schema = {...}
            keys = {last_name(t): b.value for b in n.body if isinstance(b, (ast.Assign, ast.AnnAssign)) and b.value is not None
                    for t in (getattr(b, "targets", None) or [b.target])}
            cls = n
        else:
            return
        schema = keys.get("inputSchema") or keys.get("input_schema")
        if "name" not in keys or schema is None:
            return
        name = const(self.constant(keys["name"], path))
        if name is None and cls and isinstance(keys["name"], ast.Attribute) and last_name(keys["name"].value) == "self":
            name = self.class_name(cls, path)
        if name is None:
            source = keys["name"]
            data = isinstance(source, ast.Subscript) or isinstance(source, ast.Attribute)
            return self.fail(path, n, "tool list built from data" if data else "tool name is computed")
        params, reason = self.schema_params(schema, path)
        if reason:
            self.fail(path, n, reason)
        desc = const(self.constant(keys["description"], path)) if "description" in keys else ""
        t = Tool(name, path, n.lineno, "low-level", desc or "", params, notes=[reason] if reason else [])
        beside = next((keys[k] for k in ("_handler", "handler", "func", "function", "fn", "callback") if k in keys), None)
        hit = self.pick(self.functions, last_name(beside), path) if beside is not None and last_name(beside) else None
        if cls and not hit:
            methods = {m.name: m for m in cls.body if isinstance(m, FUNC)}
            hit = next(((path, methods[m]) for m in RUN_METHODS if m in methods), None)
        t.handler, t.handler_file = (hit[1], hit[0]) if hit else self.handler_of(name, path) or (None, "")
        if t.handler is None:
            t.notes.append("handler not found")
        out.append(t)

    @cached_property
    def dispatch(self) -> dict:
        """Tool name -> code that handles it, from `if name == "x"`, `case "x"` and {"x": handler}, in that order."""
        branches, entries = defaultdict(list), defaultdict(list)
        for p, nodes in self.nodes.items():
            for n in nodes:
                if isinstance(n, ast.If) and isinstance(n.test, ast.Compare) and isinstance(n.test.ops[0], (ast.Eq, ast.In)):
                    for side in (n.test.left, *n.test.comparators):
                        for e in getattr(side, "elts", None) or [side]:
                            branches[const(self.constant(e, p))].append((p, self.branch(n.body, n)))
                elif isinstance(n, ast.match_case):
                    for v in ast.walk(n.pattern):
                        if isinstance(v, ast.MatchValue):
                            branches[const(self.constant(v.value, p))].append((p, self.branch(n.body, n.body[0])))
                elif isinstance(n, ast.Dict):
                    for k, v in zip(n.keys, n.values):
                        name = const(self.constant(k, p)) if k is not None else None
                        if name and isinstance(v, ast.Lambda):
                            entries[name].append((p, self.branch([ast.copy_location(ast.Expr(v.body), v)], v)))
                        elif name and last_name(v) in self.functions:
                            hit = self.pick(self.functions, last_name(v), p)
                            if hit:
                                entries[name].append(hit)
        return {name: branches.get(name, []) + entries.get(name, []) for name in branches.keys() | entries.keys()}

    def handler_of(self, name, path):
        hits = self.dispatch.get(name, [])
        base = re.sub(r"\W", "_", name)
        guesses = (self.pick(self.functions, g, path) for g in
                   (base, f"_{base}", f"handle_{base}", f"_handle_{base}", f"{base}_tool", f"tool_{base}", f"_tool_{base}"))
        hit = next((h for h in hits if h[0] == path), None) or next(iter(hits), None) or next((g for g in guesses if g), None)
        return (hit[1], hit[0]) if hit else None

    @staticmethod
    def branch(body, at):
        m = ast.Module(body, [])
        m.lineno, m.end_lineno = at.lineno, max(getattr(s, "end_lineno", at.lineno) for s in body)
        return m


def summary(repo: Repo, tools: list[Tool]) -> dict:
    return {"files": len(repo.files), "tools": len(tools), "params": sum(len(t.params) for t in tools),
            "opaque_params": sum(p.opaque for t in tools for p in t.params),
            "no_handler": sum(t.handler is None for t in tools),
            "failures": dict(Counter(f["reason"] for f in repo.failures))}

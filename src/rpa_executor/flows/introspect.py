"""脚本参数识别。

主路径：AST 静态解析 argparse 的 add_argument 调用（不执行脚本）。
回退：执行 `python script --help` 解析帮助文本。
"""

from __future__ import annotations

import ast
import os
import re
import subprocess
import tokenize
from pathlib import Path

_CREATE_NO_WINDOW = 0x08000000

_TYPE_NAMES = {"int": "int", "float": "float", "str": "str", "bool": "bool"}


def _literal(node):
    try:
        return ast.literal_eval(node)
    except Exception:  # noqa: BLE001
        return None


def _type_name(node) -> str:
    if node is None:
        return "str"
    if isinstance(node, ast.Name):
        return _TYPE_NAMES.get(node.id, "str")
    if isinstance(node, ast.Attribute):
        return _TYPE_NAMES.get(node.attr, "str")
    return "str"


def _is_parser_call(node: ast.Call) -> bool:
    """判断是否 ArgumentParser(...) 调用。"""
    func = node.func
    name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
    return name == "ArgumentParser"


def extract_ast_args(source: str) -> list[dict]:
    """从脚本源码 AST 提取 argparse 参数定义（按源码出现顺序）。"""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []

    parser_lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _is_parser_call(node):
            parser_lines.add(node.lineno)
    # 找到被赋值的 parser 变量名（如 parser = argparse.ArgumentParser()）
    parser_vars: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) and _is_parser_call(node.value):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    parser_vars.add(t.id)

    calls: list[ast.Call] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "add_argument":
            owner = node.func.value
            # 只接受 parser 变量或链式调用（ArgumentParser().add_argument 少见），避免误抓其它对象
            if isinstance(owner, ast.Name) and parser_vars and owner.id not in parser_vars and not parser_lines:
                continue
            calls.append(node)
    calls.sort(key=lambda n: (n.lineno, n.col_offset))

    result: list[dict] = []
    for call in calls:
        opt_names: list[str] = []
        positional_name: str | None = None
        for arg in call.args:
            val = _literal(arg)
            if isinstance(val, str):
                if val.startswith("-"):
                    opt_names.append(val)
                elif positional_name is None:
                    positional_name = val
        kwargs = {kw.arg: kw.value for kw in call.keywords if kw.arg}

        flag = ""
        if opt_names:
            long_opts = [o for o in opt_names if o.startswith("--")]
            flag = long_opts[0] if long_opts else opt_names[0]

        dest = _literal(kwargs.get("dest")) if "dest" in kwargs else None
        if not isinstance(dest, str) or not dest:
            if flag:
                dest = flag.lstrip("-").replace("-", "_")
            elif positional_name:
                dest = positional_name
            else:
                continue
        name = dest

        action = _literal(kwargs.get("action")) if "action" in kwargs else None
        default = _literal(kwargs.get("default")) if "default" in kwargs else None
        required = _literal(kwargs.get("required")) if "required" in kwargs else False
        required = bool(required)
        help_text = _literal(kwargs.get("help")) if "help" in kwargs else ""
        help_text = str(help_text) if help_text is not None else ""
        choices = _literal(kwargs.get("choices")) if "choices" in kwargs else None
        if isinstance(choices, (list, tuple, set)):
            choices = [str(c) for c in choices]
        else:
            choices = None

        positional = bool(positional_name) and not flag
        kind = _type_name(kwargs.get("type"))
        if action in ("store_true", "store_false"):
            kind = "bool"
            if default is None:
                default = action == "store_false"
        elif action == "count":
            kind = "int"
            if default is None:
                default = 0
        if choices:
            kind = "choice"

        if default is None and kind == "bool":
            default = False

        item = {
            "name": name,
            "label": name,
            "flag": flag,
            "kind": kind,
            "required": required,
            "default": default,
            "choices": choices,
            "help": help_text,
            "positional": positional,
            "index": len(result),
        }
        if positional:
            item["name"] = positional_name or name
            item["label"] = item["name"]
        result.append(item)
    return result


_HELP_OPT_RE = re.compile(r"(--?[A-Za-z0-9][A-Za-z0-9_-]*)")
_DEFAULT_RE = re.compile(r"\(default:\s*([^)]*)\)", re.I)
_CHOICES_RE = re.compile(r"\{([^}]*)\}")


def parse_help_text(text: str) -> list[dict]:
    """解析 argparse --help 文本（尽力而为）。"""
    result: list[dict] = []
    current: dict | None = None
    for raw in text.splitlines():
        if not raw.strip():
            continue
        stripped = raw.strip()
        # 选项行：缩进 + '-' 开头
        if raw[:1].isspace() and stripped.startswith("-"):
            opts = _HELP_OPT_RE.findall(stripped)
            if not opts:
                continue
            long_opts = [o for o in opts if o.startswith("--")]
            flag = long_opts[0] if long_opts else opts[0]
            rest = stripped
            for o in opts:
                rest = rest.replace(o, " ", 1)
            rest = rest.strip()
            choices = None
            m_ch = _CHOICES_RE.search(rest)
            if m_ch:
                choices = [c.strip() for c in m_ch.group(1).split(",") if c.strip()]
                rest = rest.replace(m_ch.group(0), " ", 1).strip()
            kind = "str"
            # 选项后紧跟的全大写占位符视为类型提示
            m_type = re.match(r"([A-Z][A-Z0-9_]*)\b", rest)
            if m_type:
                tname = m_type.group(1).lower()
                if tname in ("n", "num", "number", "count") or "int" in tname:
                    kind = "int"
                elif "float" in tname or "double" in tname:
                    kind = "float"
                rest = rest[m_type.end():].strip()
            default = None
            m_def = _DEFAULT_RE.search(rest)
            if m_def:
                default = m_def.group(1).strip()
                rest = rest.replace(m_def.group(0), "").strip()
            if choices:
                kind = "choice"
            current = {
                "name": flag.lstrip("-").replace("-", "_"),
                "label": flag.lstrip("-").replace("-", "_"),
                "flag": flag,
                "kind": kind,
                "required": False,
                "default": default,
                "choices": choices,
                "help": rest.strip(),
                "positional": False,
                "index": len(result),
            }
            result.append(current)
        elif current is not None and raw.startswith((" ", "\t")):
            # 续行说明
            extra = stripped
            if not _DEFAULT_RE.search(extra) or True:
                current["help"] = (current["help"] + " " + extra).strip()
    return result


def get_help_text(python_path: str, script_path: str, work_dir: str, timeout: int = 8) -> str:
    """运行 `python script --help`（加超时，捕获 stdout+stderr）。"""
    if not python_path or not script_path:
        return ""
    script = Path(script_path)
    if not script.is_absolute() and work_dir:
        script = Path(work_dir) / script
    if not Path(python_path).is_file() or not script.is_file():
        return ""
    cwd = work_dir if work_dir and Path(work_dir).is_dir() else None
    env = os.environ.copy()
    env.update({"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"})
    try:
        proc = subprocess.run(
            [python_path, str(script), "--help"],
            cwd=cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            creationflags=_CREATE_NO_WINDOW,
        )
    except Exception:  # noqa: BLE001
        return ""
    return proc.stdout.decode("utf-8", errors="replace")


def read_source(script_path: Path) -> str:
    """按 PEP 263 编码声明读取脚本源码。"""
    try:
        with tokenize.open(str(script_path)) as fh:
            return fh.read()
    except Exception:  # noqa: BLE001
        return script_path.read_text(encoding="utf-8", errors="replace")


def introspect(python_path: str, script_path: str, work_dir: str = "") -> dict:
    """识别脚本参数，返回 {ok, args_schema, args_source, raw_help, message}。"""
    if not python_path or not str(python_path).strip():
        return {"ok": False, "message": "请先填写 Python 解释器路径"}
    if not script_path or not str(script_path).strip():
        return {"ok": False, "message": "请先填写启动脚本路径"}
    script = Path(script_path)
    if not script.is_absolute() and work_dir:
        script = Path(work_dir) / script
    if not script.is_file():
        return {"ok": False, "message": f"启动脚本不存在：{script}"}

    source = read_source(script)
    args = extract_ast_args(source)
    if args:
        return {"ok": True, "args_schema": args, "args_source": "ast", "raw_help": "", "message": ""}

    help_text = get_help_text(python_path, script_path, work_dir)
    if help_text:
        args = parse_help_text(help_text)
        if args:
            return {"ok": True, "args_schema": args, "args_source": "help", "raw_help": help_text, "message": ""}
    return {
        "ok": True,
        "args_schema": [],
        "args_source": "none",
        "raw_help": help_text,
        "message": "未识别到 argparse 参数，可手动添加",
    }
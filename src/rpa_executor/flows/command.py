"""参数规范化与命令行拼装（不经过 shell，元素原样传给子进程）。"""

from __future__ import annotations


def _truthy(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    return str(value).strip().lower() in ("1", "true", "yes", "on", "是")


def _coerce(name: str, kind: str, value, choices: list | None):
    """规范化参数值；非法时抛 ValueError（中文提示）。"""
    if kind == "bool":
        return _truthy(value)
    if value is None or (isinstance(value, str) and value.strip() == ""):
        return None
    text = str(value).strip()
    if kind == "int":
        try:
            return int(text)
        except ValueError as exc:
            raise ValueError(f"参数 {name} 需要整数") from exc
    if kind == "float":
        try:
            return float(text)
        except ValueError as exc:
            raise ValueError(f"参数 {name} 需要数字") from exc
    if kind == "choice":
        if choices and text not in [str(c) for c in choices]:
            raise ValueError(f"参数 {name} 只能取：{' / '.join(map(str, choices))}")
        return text
    return text


def resolve_params(flow: dict, override: dict | None = None) -> dict:
    """合并 流程默认参数 + 本次覆盖，得到生效参数（按 schema 规范化）。"""
    schema = flow.get("args_schema") or []
    defaults = flow.get("default_args") or {}
    override = override or {}
    effective: dict = {}
    for item in schema:
        name = item.get("name")
        if not name:
            continue
        raw = override[name] if name in override else (defaults[name] if name in defaults else item.get("default"))
        value = _coerce(name, item.get("kind", "str"), raw, item.get("choices"))
        if item.get("required") and (value is None or value == ""):
            raise ValueError(f"缺少必填参数：{name}（{item.get('flag') or '位置参数'}）")
        if value is not None:
            effective[name] = value
        elif item.get("kind") == "bool":
            effective[name] = False
    return effective


def build_command(flow: dict, override: dict | None = None) -> tuple[list[str], dict]:
    """生成 argv 列表与生效参数。"""
    schema = flow.get("args_schema") or []
    params = resolve_params(flow, override)
    argv: list[str] = [flow["python_path"], flow["script_path"]]

    positional_items = sorted(
        [i for i in schema if i.get("positional")], key=lambda i: i.get("index", 0)
    )
    option_items = [i for i in schema if not i.get("positional")]
    option_items.sort(key=lambda i: i.get("index", 0))

    for item in option_items:
        name = item["name"]
        kind = item.get("kind", "str")
        flag = (item.get("flag") or "").strip()
        if kind == "bool":
            if params.get(name) and flag:
                argv.append(flag)
            continue
        value = params.get(name)
        if value is None:
            continue
        argv.extend([flag, str(value)])

    for item in positional_items:
        name = item["name"]
        value = params.get(name)
        if value is None or value == "":
            continue
        argv.append(str(value))
    return argv, params
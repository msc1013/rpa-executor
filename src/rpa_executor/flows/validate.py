"""流程配置校验（提交/保存前调用）。"""

from __future__ import annotations

from pathlib import Path


def resolve_script_path(script_path: str, work_dir: str) -> Path:
    p = Path(script_path)
    if p.is_absolute():
        return p
    return Path(work_dir) / p if work_dir else p


def validate_flow_payload(payload: dict) -> dict:
    """校验流程配置。errors 阻止保存；warnings 仅提示。"""
    errors: list[str] = []
    warnings: list[str] = []

    name = (payload.get("name") or "").strip()
    if not name:
        errors.append("流程名称不能为空")
    elif len(name) > 80:
        errors.append("流程名称不能超过 80 个字符")

    python_path = (payload.get("python_path") or "").strip()
    script_path = (payload.get("script_path") or "").strip()
    work_dir = (payload.get("work_dir") or "").strip()

    if not python_path:
        errors.append("请填写 Python 解释器路径")
    elif not Path(python_path).is_file():
        errors.append(f"Python 解释器不存在：{python_path}")
    else:
        pname = Path(python_path).name.lower()
        if not (pname.startswith("python") or pname.startswith("py")):
            warnings.append("解释器文件名不像 python.exe，请确认路径正确")

    if not script_path:
        errors.append("请填写启动脚本路径")
    else:
        script = resolve_script_path(script_path, work_dir)
        if not script.is_file():
            errors.append(f"启动脚本不存在：{script}")
        elif script.suffix.lower() != ".py":
            warnings.append("启动脚本后缀不是 .py，请确认是可执行的 Python 脚本")

    if not work_dir:
        errors.append("请填写执行目录")
    elif not Path(work_dir).is_dir():
        errors.append(f"执行目录不存在：{work_dir}")

    try:
        timeout_sec = int(payload.get("timeout_sec", 0) or 0)
    except (TypeError, ValueError):
        timeout_sec = -1
    if timeout_sec < 0:
        errors.append("超时时间必须为非负整数（0 表示不限）")

    schema = payload.get("args_schema") or []
    if not isinstance(schema, list):
        errors.append("参数定义格式不正确")
    else:
        seen: set[str] = set()
        for idx, item in enumerate(schema):
            if not isinstance(item, dict):
                errors.append(f"第 {idx + 1} 个参数定义格式不正确")
                continue
            pname2 = (item.get("name") or "").strip()
            if not pname2:
                errors.append(f"第 {idx + 1} 个参数缺少参数名")
                continue
            if pname2 in seen:
                errors.append(f"参数名重复：{pname2}")
            seen.add(pname2)
            kind = item.get("kind", "str")
            if kind not in ("bool", "int", "float", "str", "choice"):
                errors.append(f"参数 {pname2} 的类型不正确：{kind}")
            if not item.get("positional") and not (item.get("flag") or "").strip():
                errors.append(f"参数 {pname2} 缺少命令行 flag（如 --date）")
            if kind == "choice":
                choices = item.get("choices")
                if not choices:
                    errors.append(f"参数 {pname2} 为 choice 类型但没有可选项")

    return {"ok": not errors, "errors": errors, "warnings": warnings}
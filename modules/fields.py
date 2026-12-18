from __future__ import annotations
import ast, math, operator
from collections.abc import Callable, Mapping
from typing import Any
import pymupdf

_BIN: dict[type[ast.operator], Callable[[float, float], float]] = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}
_UNARY: dict[type[ast.unaryop], Callable[[float], float]] = {ast.UAdd: operator.pos, ast.USub: operator.neg}

def _eval_ast(node: ast.AST, values: Mapping[str, Any]) -> float:
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)) or not math.isfinite(node.value):
            raise ValueError(f"公式仅允许有限数字常量: {node.value!r}")
        return float(node.value)
    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
        if node.id not in values:
            raise KeyError(f"缺少计算字段: {node.id}")
        raw = values[node.id]
        try:
            val = float(raw.strip()) if isinstance(raw, str) else float(raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"字段 {node.id} 不是有效数字: {raw!r}") from exc
        if isinstance(raw, bool) or not math.isfinite(val):
            raise ValueError(f"字段 {node.id} 必须为有限数字")
        return val
    if isinstance(node, ast.UnaryOp) and (op := _UNARY.get(type(node.op))):
        return op(_eval_ast(node.operand, values))
    if isinstance(node, ast.BinOp) and (op := _BIN.get(type(node.op))):
        left, right = _eval_ast(node.left, values), _eval_ast(node.right, values)
        if isinstance(node.op, ast.Pow) and abs(right) > 1000:
            raise ValueError("幂运算指数超出安全范围")
        try:
            res = op(left, right)
        except (ZeroDivisionError, OverflowError) as exc:
            raise (ZeroDivisionError("公式计算发生除以零错误") if isinstance(exc, ZeroDivisionError) else ValueError("公式计算结果溢出")) from exc
        if isinstance(res, complex) or not math.isfinite(res):
            raise ValueError("公式计算结果不是有效实数")
        return float(res)
    raise ValueError(f"公式包含不允许的语法: {type(node).__name__}")

def calculate(formula: str, values: Mapping[str, Any]) -> float:
    if not isinstance(formula, str) or not formula.strip():
        raise ValueError("公式必须为非空字符串")
    if not isinstance(values, Mapping):
        raise TypeError("计算字段值必须为映射类型")
    try:
        tree = ast.parse(formula, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"公式语法错误: {exc.msg}") from exc
    if sum(1 for _ in ast.walk(tree)) > 200:
        raise ValueError("公式过于复杂，超出安全限制")
    return _eval_ast(tree.body, values)

def _as_bool(value: Any, on_state: Any, name: str) -> bool:
    if isinstance(value, (bool, int, float)):
        return bool(value)
    if isinstance(value, str):
        raw = value.strip()
        if (isinstance(on_state, str) and on_state and raw.lstrip("/") == on_state.lstrip("/")) or raw.lower() in {"true", "yes", "on", "1", "checked"}:
            return True
        if raw.lower() in {"false", "no", "off", "0", ""}:
            return False
    raise ValueError(f"复选框字段 {name} 的值无效: {value!r}")

def _choice(w: pymupdf.Widget, value: Any, name: str) -> str:
    text, choices = ("" if value is None else str(value)), w.choice_values or []
    for item in choices:
        vals = [str(x) for x in item[:2]] if isinstance(item, (tuple, list)) and item else [str(item)]
        if text in vals:
            return vals[0]
    if not choices or (w.field_type == pymupdf.PDF_WIDGET_TYPE_COMBOBOX and (w.field_flags & pymupdf.PDF_CH_FIELD_IS_EDIT)):
        return text
    raise ValueError(f"下拉框字段 {name} 不包含选项: {value!r}")

def fill(doc: pymupdf.Document, values: Mapping[str, Any]) -> int:
    if doc is None or getattr(doc, "is_closed", False) or not getattr(doc, "is_pdf", False):
        raise ValueError("PDF 文档无效或已关闭")
    if not isinstance(values, Mapping):
        raise TypeError("表单字段值必须为映射类型")
    updated, radios, matched = 0, set(), set()
    for page in doc:
        for w in page.widgets() or ():
            if not (name := w.field_name) or name not in values:
                continue
            val, wt = values[name], w.field_type
            if wt == pymupdf.PDF_WIDGET_TYPE_TEXT:
                w.field_value = "" if val is None else str(val)
            elif wt == pymupdf.PDF_WIDGET_TYPE_CHECKBOX:
                w.field_value = (on if isinstance(on, str) and on else True) if _as_bool(val, on := w.on_state(), name) else False
            elif wt in (pymupdf.PDF_WIDGET_TYPE_COMBOBOX, pymupdf.PDF_WIDGET_TYPE_LISTBOX):
                w.field_value = _choice(w, val, name)
            elif wt == pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON:
                radios.add(name)
                on, off = w.on_state(), val is None or val is False or val in ("", "Off")
                if not off and not (isinstance(on, str) and on and str(val).lstrip("/") == on.lstrip("/")):
                    continue
                w.field_value = False if off else on
                matched.add(name)
            else:
                raise ValueError(f"不支持的表单字段类型: {name}")
            w.update()
            updated += 1
    if missing := sorted(radios - matched):
        raise ValueError(f"单选框字段 {missing[0]} 不包含选项: {values[missing[0]]!r}")
    return updated

def reply(page: pymupdf.Page, xref: int, author: str, text: str) -> int:
    if (doc := getattr(page, "parent", None)) is None or getattr(doc, "is_closed", False):
        raise ValueError("页面或所属 PDF 文档无效")
    if isinstance(xref, bool) or not isinstance(xref, int) or xref <= 0:
        raise ValueError("批注 xref 必须为正整数")
    if not isinstance(author, str) or not author.strip() or not isinstance(text, str) or not text.strip():
        raise ValueError("回复作者和内容均必须为非空字符串")
    if (parent := next((a for a in (page.annots() or ()) if a.xref == xref), None)) is None:
        raise ValueError(f"当前页面中未找到批注: xref={xref}")
    if (annot := page.add_text_annot(parent.rect.tl, text, icon="Comment")) is None or annot.xref <= 0:
        raise RuntimeError("创建回复批注失败")
    try:
        annot.set_info({"title": author.strip(), "content": text})
        annot.update()
        annot.set_irt_xref(xref) if hasattr(annot, "set_irt_xref") else doc.xref_set_key(annot.xref, "IRT", f"{xref} 0 R")
        doc.xref_set_key(annot.xref, "RT", "/R")
    except Exception as exc:
        page.delete_annot(annot)
        raise ValueError(f"关联回复批注失败 (xref={xref}): {exc}") from exc
    return int(annot.xref)

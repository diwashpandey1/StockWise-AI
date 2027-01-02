"""Safe AST-based formula evaluator for custom dataset insights."""

from __future__ import annotations

import ast
import math
from typing import Any

import numpy as np
import pandas as pd

from .custom_metrics import PRESET_NAMES, resolve_column

MAX_AST_NODES = 128

DISALLOWED_NAMES: frozenset[str] = frozenset({
    "eval",
    "exec",
    "compile",
    "open",
    "input",
    "print",
    "__import__",
    "__builtins__",
    "getattr",
    "setattr",
    "delattr",
    "hasattr",
    "globals",
    "locals",
    "vars",
    "dir",
    "type",
    "object",
    "super",
    "breakpoint",
})

ALLOWED_FUNCTIONS: frozenset[str] = frozenset({
    "SUM",
    "AVG",
    "MIN",
    "MAX",
    "LAST",
    "AVG_IF",
    "NULLIF",
    "ROUND",
    "ABS",
})

ALLOWED_BINOPS = (ast.Add, ast.Sub, ast.Mult, ast.Div)
ALLOWED_UNARYOPS = (ast.UAdd, ast.USub, ast.Not)
ALLOWED_CMPOPS = (ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE)
ALLOWED_BOOLOPS = (ast.And, ast.Or)

ALLOWED_NODE_TYPES = (
    ast.Expression,
    ast.BinOp,
    ast.UnaryOp,
    ast.Compare,
    ast.BoolOp,
    ast.Call,
    ast.Name,
    ast.Constant,
    ast.Load,
    *ALLOWED_BINOPS,
    *ALLOWED_UNARYOPS,
    *ALLOWED_CMPOPS,
    *ALLOWED_BOOLOPS,
)

# Canonical column aliases resolved across history and inventory snapshots.
CANONICAL_HISTORY_COLUMNS: tuple[str, ...] = (
    "date",
    "sku_key",
    "store_id",
    "category",
    "units_sold",
    "price",
    "unit_cost",
    "discount",
    "competitor_pricing",
    "promotion",
    "epidemic",
)

CANONICAL_INVENTORY_COLUMNS: tuple[str, ...] = (
    "sku_key",
    "unit_cost",
    "current_stock",
    "stock_value",
    "idle_capital",
    "total_revenue",
    "inventory_turnover",
    "days_to_stockout",
    "lead_time_days",
)

# 10 preset business KPI formulas evaluated via the safe AST engine.
PRESET_FORMULAS: dict[str, str] = {
    "Total Revenue": "ROUND(SUM(units_sold * price), 2)",
    "Gross Profit": "ROUND(SUM(units_sold * price) - SUM(units_sold * unit_cost), 2)",
    "Gross Margin %": (
        "ROUND((SUM(units_sold * price) - SUM(units_sold * unit_cost)) "
        "/ NULLIF(SUM(units_sold * price), 0) * 100, 4)"
    ),
    "Effective Discount %": (
        "ROUND(SUM(units_sold * price * discount) "
        "/ NULLIF(SUM(units_sold * price), 0), 4)"
    ),
    "Price vs Competitor Gap %": (
        "ROUND((SUM(units_sold * price) - SUM(units_sold * competitor_pricing)) "
        "/ NULLIF(SUM(units_sold * competitor_pricing), 0) * 100, 4)"
    ),
    "Inventory Value": "ROUND(SUM(stock_value), 2)",
    "Days of Cover": "ROUND(SUM(current_stock) / NULLIF(SUM(units_sold) / NULLIF(num_days, 0), 0), 4)",
    "Sell-Through Rate": (
        "ROUND(SUM(units_sold) / NULLIF(SUM(units_sold) + SUM(current_stock), 0) * 100, 4)"
    ),
    "Promo Lift Ratio": (
        "ROUND(AVG_IF(units_sold, promotion > 0) / NULLIF(AVG_IF(units_sold, promotion == 0), 0), 4)"
    ),
    "Epidemic Demand Impact %": (
        "ROUND((AVG_IF(units_sold, epidemic > 0) - AVG_IF(units_sold, epidemic == 0)) "
        "/ NULLIF(AVG_IF(units_sold, epidemic == 0), 0) * 100, 4)"
    ),
}

_INVENTORY_ONLY_DEFAULTS: frozenset[str] = frozenset({
    "current_stock",
    "stock_value",
    "idle_capital",
    "total_revenue",
    "inventory_turnover",
    "days_to_stockout",
    "lead_time_days",
})


def _finite_float_or_none(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, (int, float)):
        result = float(value)
        return result if math.isfinite(result) else None
    return None


def _is_series(value: Any) -> bool:
    return isinstance(value, pd.Series)


def _to_numeric_series(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce").replace([np.inf, -np.inf], np.nan)


def _safe_div(left: Any, right: Any) -> Any:
    if left is None or right is None:
        return None
    if _is_series(left) or _is_series(right):
        if _is_series(left) and _is_series(right) and len(left) != len(right):
            raise ValueError("Cannot combine columns from datasets with different row counts")
        if _is_series(right):
            denom = _to_numeric_series(right)
            denom = denom.where(denom != 0)
        else:
            scalar = _finite_float_or_none(right)
            if scalar is None or scalar == 0:
                return None
            denom = scalar
        num = _to_numeric_series(left) if _is_series(left) else _finite_float_or_none(left)
        if num is None:
            return None
        return (num / denom).replace([np.inf, -np.inf], np.nan)
    a = _finite_float_or_none(left)
    b = _finite_float_or_none(right)
    if a is None or b is None or b == 0:
        return None
    result = a / b
    return result if math.isfinite(result) else None


def _safe_arith(op: ast.operator, left: Any, right: Any) -> Any:
    if isinstance(op, ast.Div):
        return _safe_div(left, right)
    if left is None or right is None:
        return None
    if _is_series(left) or _is_series(right):
        if _is_series(left) and _is_series(right) and len(left) != len(right):
            raise ValueError("Cannot combine columns from datasets with different row counts")
        a = _to_numeric_series(left) if _is_series(left) else _finite_float_or_none(left)
        b = _to_numeric_series(right) if _is_series(right) else _finite_float_or_none(right)
        if a is None or b is None:
            return None
        if isinstance(op, ast.Add):
            res = a + b
        elif isinstance(op, ast.Sub):
            res = a - b
        elif isinstance(op, ast.Mult):
            res = a * b
        else:
            raise ValueError(f"Unsupported binary operator: {type(op).__name__}")
        return res.replace([np.inf, -np.inf], np.nan)

    a = _finite_float_or_none(left)
    b = _finite_float_or_none(right)
    if a is None or b is None:
        return None
    if isinstance(op, ast.Add):
        result = a + b
    elif isinstance(op, ast.Sub):
        result = a - b
    elif isinstance(op, ast.Mult):
        result = a * b
    else:
        raise ValueError(f"Unsupported binary operator: {type(op).__name__}")
    return result if math.isfinite(result) else None


def _apply_cmp(op: ast.cmpop, left: Any, right: Any) -> Any:
    if left is None or right is None:
        return False
    if _is_series(left) or _is_series(right):
        if _is_series(left) and _is_series(right) and len(left) != len(right):
            raise ValueError("Cannot compare columns from datasets with different row counts")
        a = _to_numeric_series(left) if _is_series(left) else left
        b = _to_numeric_series(right) if _is_series(right) else right
    else:
        a, b = left, right
    if isinstance(op, ast.Eq):
        return a == b
    if isinstance(op, ast.NotEq):
        return a != b
    if isinstance(op, ast.Lt):
        return a < b
    if isinstance(op, ast.LtE):
        return a <= b
    if isinstance(op, ast.Gt):
        return a > b
    if isinstance(op, ast.GtE):
        return a >= b
    raise ValueError(f"Unsupported comparison operator: {type(op).__name__}")


def _validate_ast(tree: ast.AST) -> None:
    """Strictly validate parsed AST nodes against the allowlist."""
    count = 0
    for node in ast.walk(tree):
        count += 1
        if count > MAX_AST_NODES:
            raise ValueError(f"Formula exceeds maximum complexity ({MAX_AST_NODES} AST nodes)")
        if isinstance(node, ast.Attribute):
            raise ValueError("Attribute access is not allowed in formulas")
        if isinstance(node, ast.Subscript):
            raise ValueError("Subscript indexing is not allowed in formulas")
        if isinstance(node, ast.Lambda):
            raise ValueError("Lambda expressions are not allowed in formulas")
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            raise ValueError("Import statements are not allowed in formulas")
        if not isinstance(node, ALLOWED_NODE_TYPES):
            raise ValueError(f"Disallowed expression construct: {type(node).__name__}")
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool):
                continue
            if not isinstance(node.value, (int, float)):
                raise ValueError(f"Disallowed constant type: {type(node.value).__name__}")
            if isinstance(node.value, float) and not math.isfinite(node.value):
                raise ValueError("Non-finite numeric literals are not allowed")
        if isinstance(node, ast.Name):
            if node.id.lower() in DISALLOWED_NAMES:
                raise ValueError(f"Disallowed identifier: '{node.id}'")
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name):
                raise ValueError("Only allowlisted named function calls are permitted")
            func_name = node.func.id.upper()
            if node.func.id.lower() in DISALLOWED_NAMES or func_name not in ALLOWED_FUNCTIONS:
                raise ValueError(f"Function '{node.func.id}' is not allowed")
            if node.keywords:
                raise ValueError("Keyword arguments are not allowed in formula functions")


def parse_and_validate(formula: str) -> ast.Expression:
    """Parse a formula string in eval mode and validate it against the AST allowlist."""
    if not isinstance(formula, str):
        raise ValueError("Formula must be a string")
    text = formula.strip()
    if not text:
        raise ValueError("Formula cannot be empty")
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"Invalid formula syntax: {exc.msg}") from exc
    _validate_ast(tree)
    return tree


def _call_function(name: str, args: list[Any]) -> Any:
    if name in ("SUM", "AVG", "MIN", "MAX", "LAST"):
        if len(args) != 1:
            raise ValueError(f"{name} expects exactly 1 argument")
        value = args[0]
        if value is None:
            return None
        if _is_series(value):
            series = _to_numeric_series(value).dropna()
            if series.empty:
                return None
            if name == "SUM":
                return _finite_float_or_none(series.sum())
            if name == "AVG":
                return _finite_float_or_none(series.mean())
            if name == "MIN":
                return _finite_float_or_none(series.min())
            if name == "MAX":
                return _finite_float_or_none(series.max())
            return _finite_float_or_none(series.iloc[-1])
        return _finite_float_or_none(value)

    if name == "AVG_IF":
        if len(args) != 2:
            raise ValueError("AVG_IF expects exactly 2 arguments: AVG_IF(values, condition)")
        values, cond = args
        if values is None or cond is None:
            return None
        if not _is_series(values):
            truthy = bool(cond) if not _is_series(cond) else bool(cond.fillna(False).any())
            return _finite_float_or_none(values) if truthy else None
        numeric = _to_numeric_series(values)
        if _is_series(cond):
            if len(cond) != len(numeric):
                raise ValueError("AVG_IF value and condition must have the same length")
            if pd.api.types.is_bool_dtype(cond):
                mask = cond.fillna(False)
            else:
                mask = _to_numeric_series(cond).fillna(0) > 0
            filtered = numeric[mask].dropna()
        else:
            filtered = numeric.dropna() if bool(cond) else numeric.iloc[0:0]
        if filtered.empty:
            return None
        return _finite_float_or_none(filtered.mean())

    if name == "NULLIF":
        if len(args) != 2:
            raise ValueError("NULLIF expects exactly 2 arguments: NULLIF(value, target)")
        value, target = args
        if value is None:
            return None
        if _is_series(value):
            series = _to_numeric_series(value)
            if _is_series(target):
                if len(target) != len(series):
                    raise ValueError("NULLIF arguments must have the same length")
                return series.where(series != _to_numeric_series(target))
            tgt = _finite_float_or_none(target)
            return series if tgt is None else series.where(series != tgt)
        a = _finite_float_or_none(value)
        b = _finite_float_or_none(target)
        if a is None:
            return None
        if b is not None and a == b:
            return None
        return a

    if name == "ROUND":
        if len(args) not in (1, 2):
            raise ValueError("ROUND expects 1 or 2 arguments: ROUND(value[, digits])")
        value = args[0]
        digits = 0
        if len(args) == 2:
            raw_digits = _finite_float_or_none(args[1])
            if raw_digits is None or raw_digits != int(raw_digits) or not (-6 <= int(raw_digits) <= 10):
                raise ValueError("ROUND digits must be an integer between -6 and 10")
            digits = int(raw_digits)
        if value is None:
            return None
        if _is_series(value):
            return _to_numeric_series(value).round(digits)
        scalar = _finite_float_or_none(value)
        if scalar is None:
            return None
        return _finite_float_or_none(round(scalar, digits))

    if name == "ABS":
        if len(args) != 1:
            raise ValueError("ABS expects exactly 1 argument")
        value = args[0]
        if value is None:
            return None
        if _is_series(value):
            return _to_numeric_series(value).abs()
        scalar = _finite_float_or_none(value)
        return abs(scalar) if scalar is not None else None

    raise ValueError(f"Function '{name}' is not allowed")


class _AstEvaluator:
    def __init__(
        self,
        history: pd.DataFrame,
        inventory: pd.DataFrame | None = None,
        mapping: dict[str, str] | None = None,
    ):
        self.mapping = mapping or {}
        self.history = self._prepare_history(history, inventory)
        self.inventory = self._prepare_inventory(inventory)
        self.num_days = self._compute_num_days(self.history)

    def _prepare_history(
        self,
        history: pd.DataFrame,
        inventory: pd.DataFrame | None,
    ) -> pd.DataFrame:
        if history is None:
            return pd.DataFrame()
        renames: dict[str, str] = {}
        for field in CANONICAL_HISTORY_COLUMNS:
            actual = resolve_column(field, history.columns, self.mapping)
            if actual is not None and actual != field and field not in history.columns:
                renames[actual] = field
        df = history.rename(columns=renames).copy()
        if (
            "unit_cost" not in df.columns
            and inventory is not None
            and not inventory.empty
            and "sku_key" in df.columns
        ):
            inv_sku = resolve_column("sku_key", inventory.columns, self.mapping)
            inv_cost = resolve_column("unit_cost", inventory.columns, self.mapping)
            if inv_sku is not None and inv_cost is not None:
                costs = inventory.drop_duplicates(inv_sku).set_index(inv_sku)[inv_cost]
                df["unit_cost"] = pd.to_numeric(df["sku_key"].map(costs), errors="coerce")
        return df

    def _prepare_inventory(self, inventory: pd.DataFrame | None) -> pd.DataFrame:
        if inventory is None:
            return pd.DataFrame()
        renames: dict[str, str] = {}
        for field in CANONICAL_INVENTORY_COLUMNS:
            actual = resolve_column(field, inventory.columns, self.mapping)
            if actual is not None and actual != field and field not in inventory.columns:
                renames[actual] = field
        return inventory.rename(columns=renames)

    @staticmethod
    def _compute_num_days(history: pd.DataFrame) -> int:
        if history.empty or "date" not in history.columns:
            return 0
        parsed = pd.to_datetime(history["date"], errors="coerce").dt.normalize()
        return int(parsed.nunique())

    def _resolve_name(self, name: str) -> Any:
        if name.lower() in DISALLOWED_NAMES:
            raise ValueError(f"Disallowed identifier: '{name}'")
        if name.casefold() == "num_days":
            return self.num_days

        # Prefer history column match (exact, mapped, or normalized).
        if not self.history.empty or len(self.history.columns):
            hist_col = resolve_column(name, self.history.columns, self.mapping)
            if hist_col is not None and not (
                name.casefold() in _INVENTORY_ONLY_DEFAULTS and hist_col not in self.history.columns
            ):
                return _to_numeric_series(self.history[hist_col])

        # Fall back to inventory column match.
        if not self.inventory.empty or len(self.inventory.columns):
            inv_col = resolve_column(name, self.inventory.columns, self.mapping)
            if inv_col is not None:
                return _to_numeric_series(self.inventory[inv_col])

        # Allow known canonical columns to evaluate safely to None when absent in dataset.
        if (
            name.casefold() in CANONICAL_HISTORY_COLUMNS
            or name.casefold() in CANONICAL_INVENTORY_COLUMNS
            or name in self.mapping
        ):
            return None

        raise ValueError(f"Unknown column or variable: '{name}'")

    def eval_node(self, node: ast.AST) -> Any:
        if isinstance(node, ast.Expression):
            return self.eval_node(node.body)
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            return self._resolve_name(node.id)
        if isinstance(node, ast.UnaryOp):
            operand = self.eval_node(node.operand)
            if operand is None:
                return None
            if isinstance(node.op, ast.UAdd):
                return operand if _is_series(operand) else _finite_float_or_none(operand)
            if isinstance(node.op, ast.USub):
                return (-_to_numeric_series(operand)) if _is_series(operand) else (
                    None if _finite_float_or_none(operand) is None else -_finite_float_or_none(operand)
                )
            if isinstance(node.op, ast.Not):
                if _is_series(operand):
                    return ~operand.fillna(False).astype(bool)
                return not bool(operand)
            raise ValueError(f"Unsupported unary operator: {type(node.op).__name__}")
        if isinstance(node, ast.BinOp):
            left = self.eval_node(node.left)
            right = self.eval_node(node.right)
            return _safe_arith(node.op, left, right)
        if isinstance(node, ast.Compare):
            left = self.eval_node(node.left)
            result: Any = None
            for op, comparator in zip(node.ops, node.comparators):
                right = self.eval_node(comparator)
                part = _apply_cmp(op, left, right)
                result = part if result is None else (result & part)
                left = right
            return result
        if isinstance(node, ast.BoolOp):
            values = [self.eval_node(v) for v in node.values]
            if any(_is_series(v) for v in values):
                result = None
                for value in values:
                    mask = value.fillna(False).astype(bool) if _is_series(value) else bool(value)
                    if result is None:
                        result = mask
                    elif isinstance(node.op, ast.And):
                        result = result & mask
                    else:
                        result = result | mask
                return result
            if isinstance(node.op, ast.And):
                return all(bool(v) for v in values)
            return any(bool(v) for v in values)
        if isinstance(node, ast.Call):
            func_name = node.func.id.upper()
            args = [self.eval_node(arg) for arg in node.args]
            return _call_function(func_name, args)
        raise ValueError(f"Unsupported expression node: {type(node).__name__}")


def evaluate_formula(
    formula: str,
    history: pd.DataFrame,
    inventory: pd.DataFrame | None = None,
    mapping: dict[str, str] | None = None,
) -> float | None:
    """Safely parse and evaluate a formula against sales history and inventory frames.

    Returns a finite float, or None on missing data or zero denominators (never NaN/Inf).
    Raises ValueError for invalid syntax or disallowed AST constructs/functions.
    """
    tree = parse_and_validate(formula)
    evaluator = _AstEvaluator(history=history, inventory=inventory, mapping=mapping)
    if (history is None or history.empty) and (inventory is None or inventory.empty):
        return None
    raw = evaluator.eval_node(tree)
    if _is_series(raw):
        raise ValueError("Formula must produce a single scalar value (wrap columns in SUM, AVG, MIN, MAX, or LAST)")
    if isinstance(raw, bool):
        return float(int(raw))
    return _finite_float_or_none(raw)


def evaluate_presets(
    history: pd.DataFrame,
    inventory: pd.DataFrame | None = None,
    mapping: dict[str, str] | None = None,
) -> dict[str, float | None]:
    """Evaluate all 10 preset KPI formulas via the safe AST evaluator."""
    evaluator = _AstEvaluator(history=history, inventory=inventory, mapping=mapping)
    results: dict[str, float | None] = {}
    for name in PRESET_NAMES:
        formula = PRESET_FORMULAS[name]
        tree = parse_and_validate(formula)
        if (history is None or history.empty) and (inventory is None or inventory.empty):
            results[name] = None
            continue
        raw = evaluator.eval_node(tree)
        results[name] = _finite_float_or_none(raw)
    return results

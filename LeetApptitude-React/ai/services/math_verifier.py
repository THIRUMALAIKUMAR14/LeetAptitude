"""Deterministic mathematical verification using safe AST parsing, SymPy, Decimal, and Fraction.

STRICT SECURITY: Never calls eval() or exec() on AI-generated expressions or code.
"""

from __future__ import annotations

import ast
import operator
import re
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from typing import Any

from ai.schemas import (
    VALIDATION_ANSWER_MATCH_ONLY,
    VALIDATION_CONFLICTING_ANSWER,
    VALIDATION_DETERMINISTICALLY_VERIFIED,
    VALIDATION_NEEDS_REVIEW,
)

try:
    import sympy as sp  # type: ignore
    HAS_SYMPY = True
except Exception:
    sp = None
    HAS_SYMPY = False

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}
_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

_MAX_AST_NODES = 40
_MAX_EXPONENT = 20


def safe_eval_numeric(expr: str) -> Fraction | float | None:
    """Safely evaluate a pure arithmetic expression using Python's AST (no eval/exec)."""
    cleaned = (
        str(expr)
        .replace("×", "*")
        .replace("÷", "/")
        .replace("−", "-")
        .replace("–", "-")
        .replace(",", "")
        .replace("₹", "")
        .replace("$", "")
        .strip()
    )
    if not cleaned or len(cleaned) > 120:
        return None
    # Handle percentages like 20% -> (20/100)
    cleaned = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", cleaned)
    # Only allow digits, basic operators, whitespace, parens, dot
    if not re.fullmatch(r"[0-9+\-*/().\s]+", cleaned):
        return None
    try:
        tree = ast.parse(cleaned, mode="eval")
    except SyntaxError:
        return None

    node_count = sum(1 for _ in ast.walk(tree))
    if node_count > _MAX_AST_NODES:
        return None

    def _eval(node: ast.AST) -> Fraction:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return Fraction(str(node.value))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
            return _UNARY_OPS[type(node.op)](_eval(node.operand))
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
            left = _eval(node.left)
            right = _eval(node.right)
            if isinstance(node.op, ast.Pow):
                if right.denominator != 1 or abs(right.numerator) > _MAX_EXPONENT:
                    raise ValueError("Exponent out of safe bounds")
                return left ** right.numerator
            if isinstance(node.op, ast.Div) and right == 0:
                raise ZeroDivisionError("Division by zero")
            return _BIN_OPS[type(node.op)](left, right)
        raise ValueError("Disallowed AST node")

    try:
        return _eval(tree)
    except Exception:
        return None


def _parse_number_like(text: str) -> Decimal | None:
    if not text:
        return None
    s = str(text).strip().replace(",", "").replace("₹", "").replace("$", "").replace("%", "")
    # Try simple fraction a/b
    frac_m = re.fullmatch(r"\s*(-?\d+)\s*/\s*(\d+)\s*", s)
    if frac_m:
        den = int(frac_m.group(2))
        if den != 0:
            return Decimal(frac_m.group(1)) / Decimal(den)
    # Extract first standalone numeric token
    num_m = re.search(r"-?\d+(?:\.\d+)?", s)
    if not num_m:
        return None
    try:
        return Decimal(num_m.group(0))
    except InvalidOperation:
        return None


def values_equivalent(a: str, b: str, rel_tol: float = 0.005) -> bool:
    """Compare two mathematical strings (fractions, percentages, decimals, or SymPy expressions)."""
    if not a or not b:
        return False
    na = _parse_number_like(a)
    nb = _parse_number_like(b)
    if na is not None and nb is not None:
        if na == nb:
            return True
        fa, fb = float(na), float(nb)
        if abs(fa - fb) <= max(1e-6, rel_tol * max(abs(fa), abs(fb), 1.0)):
            return True
    if HAS_SYMPY:
        try:
            sa = safe_eval_numeric(a)
            sb = safe_eval_numeric(b)
            if sa is not None and sb is not None:
                return sp.simplify(sp.Rational(sa.numerator, sa.denominator) - sp.Rational(sb.numerator, sb.denominator)) == 0
        except Exception:
            pass
    return False


def extract_final_answer_letter(explanation: str, options: dict[str, str]) -> str | None:
    """Extract the AI's stated final option letter (A-E) if present."""
    if not explanation:
        return None
    patterns = [
        r"(?i)final\s+answer[^\nA-E]{0,25}\b(?:option\s*)?([A-E])\b",
        r"(?i)correct\s+(?:answer|option)[^\nA-E]{0,25}\b(?:option\s*)?([A-E])\b",
        r"(?i)\banswer\s*[:\-–—]\s*\**\s*(?:option\s*)?([A-E])\)?(?:\s|$|\.|,|\*)",
    ]
    valid_keys = {k.upper() for k in (options or {}).keys()}
    for pat in patterns:
        matches = re.findall(pat, explanation)
        if matches:
            cand = matches[-1].upper()
            if not valid_keys or cand in valid_keys:
                return cand
    return None


def verify_intermediate_steps(explanation: str) -> dict[str, Any]:
    """Safely check pure arithmetic equalities like '600 - 500 = 100' inside an explanation."""
    checked = 0
    matched = 0
    mismatches: list[str] = []
    # Match lines containing LHS = RHS where LHS has at least one operator
    eq_pattern = re.compile(
        r"([0-9][0-9.,+\-*/×÷()\s%]{1,40})\s*=\s*₹?\$?\s*(-?[0-9][0-9.,]*(?:\s*/\s*[0-9]+)?)\s*%?"
    )
    for m in eq_pattern.finditer(explanation or ""):
        lhs_raw, rhs_raw = m.group(1).strip(), m.group(2).strip()
        if not any(op in lhs_raw for op in ("+", "-", "*", "/", "×", "÷")):
            continue
        lhs_val = safe_eval_numeric(lhs_raw)
        rhs_val = safe_eval_numeric(rhs_raw)
        if lhs_val is None or rhs_val is None:
            continue
        checked += 1
        fl, fr = float(lhs_val), float(rhs_val)
        # Allow percentage-scaled equivalence (e.g. (100/500)*100 = 20 vs 0.2)
        if (
            abs(fl - fr) <= max(0.02, 0.005 * max(abs(fl), abs(fr), 1.0))
            or abs(fl * 100 - fr) <= max(0.05, 0.005 * max(abs(fl * 100), abs(fr), 1.0))
        ):
            matched += 1
        else:
            mismatches.append(f"{lhs_raw} = {rhs_raw}")
        if checked >= 12:
            break
    return {
        "steps_checked": checked,
        "steps_matched": matched,
        "mismatches": mismatches[:5],
    }


def verify_explanation(
    explanation: str,
    qd: dict[str, Any],
    mode: str,
) -> dict[str, Any]:
    """Verify an AI-generated explanation against the official answer and safe arithmetic checks."""
    options = qd.get("options") or {}
    official_key = str(qd.get("correct_answer") or "").strip().upper()
    official_val = str(options.get(official_key, "")).strip()

    if not explanation or not explanation.strip():
        return {
            "validation_status": VALIDATION_NEEDS_REVIEW,
            "math_verification_status": "EMPTY_OUTPUT",
            "extracted_answer": None,
            "official_answer": official_key,
            "step_check": {"steps_checked": 0, "steps_matched": 0, "mismatches": []},
            "flagged_for_review": True,
        }

    # Special safety rule: Hint Mode must NOT reveal the final answer.
    if mode == "hint":
        leaked = extract_final_answer_letter(explanation, options)
        return {
            "validation_status": VALIDATION_NEEDS_REVIEW if leaked else VALIDATION_DETERMINISTICALLY_VERIFIED,
            "math_verification_status": "HINT_LEAK_DETECTED" if leaked else "HINT_SAFE",
            "extracted_answer": leaked,
            "official_answer": official_key,
            "step_check": {"steps_checked": 0, "steps_matched": 0, "mismatches": []},
            "flagged_for_review": bool(leaked),
        }

    # Check if AI flagged the question itself as ambiguous/impossible
    if "flagged for admin review" in explanation.lower():
        return {
            "validation_status": VALIDATION_NEEDS_REVIEW,
            "math_verification_status": "QUESTION_FLAGGED",
            "extracted_answer": extract_final_answer_letter(explanation, options),
            "official_answer": official_key,
            "step_check": verify_intermediate_steps(explanation),
            "flagged_for_review": True,
        }

    step_check = verify_intermediate_steps(explanation)
    extracted_key = extract_final_answer_letter(explanation, options)
    # Check if the official option's numeric value appears near the end of the explanation
    tail = explanation[-400:]
    value_present = bool(official_val) and (
        official_val.lower() in tail.lower()
        or any(values_equivalent(tok, official_val) for tok in re.findall(r"-?\d+(?:\.\d+)?(?:/\d+)?", tail))
    )

    if extracted_key and official_key and extracted_key != official_key:
        return {
            "validation_status": VALIDATION_CONFLICTING_ANSWER,
            "math_verification_status": "ANSWER_CONFLICT",
            "extracted_answer": extracted_key,
            "official_answer": official_key,
            "step_check": step_check,
            "flagged_for_review": True,
        }

    if step_check["mismatches"]:
        return {
            "validation_status": VALIDATION_NEEDS_REVIEW,
            "math_verification_status": "STEP_MISMATCH",
            "extracted_answer": extracted_key or (official_key if value_present else None),
            "official_answer": official_key,
            "step_check": step_check,
            "flagged_for_review": True,
        }

    answer_matched = (extracted_key == official_key and bool(official_key)) or value_present
    if answer_matched and step_check["steps_checked"] > 0 and step_check["steps_matched"] == step_check["steps_checked"]:
        return {
            "validation_status": VALIDATION_DETERMINISTICALLY_VERIFIED,
            "math_verification_status": "STEPS_AND_ANSWER_VERIFIED" if HAS_SYMPY else "AST_STEPS_AND_ANSWER_VERIFIED",
            "extracted_answer": extracted_key or official_key,
            "official_answer": official_key,
            "step_check": step_check,
            "flagged_for_review": False,
        }

    if answer_matched:
        return {
            "validation_status": VALIDATION_ANSWER_MATCH_ONLY,
            "math_verification_status": "ANSWER_MATCH_ONLY",
            "extracted_answer": extracted_key or official_key,
            "official_answer": official_key,
            "step_check": step_check,
            "flagged_for_review": False,
        }

    return {
        "validation_status": VALIDATION_NEEDS_REVIEW,
        "math_verification_status": "UNVERIFIED_OUTPUT",
        "extracted_answer": extracted_key,
        "official_answer": official_key,
        "step_check": step_check,
        "flagged_for_review": True,
    }

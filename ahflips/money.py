"""Prices are whole copper everywhere in the code: 1g = 100s = 10,000c."""
import re


def money(c):
    """25846 -> '2g 58s'. Copper is only shown under 1g."""
    if c is None:
        return "?"
    sign, c = ("-" if c < 0 else ""), abs(round(c))
    g, s, cp = c // 10000, c // 100 % 100, c % 100
    parts = [f"{g}g" if g else "", f"{s}s" if s else "", f"{cp}c" if cp and not g else ""]
    return sign + (" ".join(p for p in parts if p) or "0c")


def parse_money(text):
    """'5g80s' or '5g 80s' -> 58000. Raises ValueError on anything else."""
    if not re.fullmatch(r"\s*(?=\S)(\d+\s*g)?\s*(\d+\s*s)?\s*(\d+\s*c)?\s*", text):
        raise ValueError(f"Write prices like 5g80s, not {text!r}")
    return sum(int(n) * {"g": 10000, "s": 100, "c": 1}[u] for n, u in re.findall(r"(\d+)\s*([gsc])", text))

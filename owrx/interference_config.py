import math


def valid_interference_config(value):
    if type(value) is not dict or set(value) != {"nb", "threshold_db", "auto", "frequencies", "width"}:
        return False
    def number(x, lo, hi):
        return type(x) in (int, float) and math.isfinite(x) and lo <= x <= hi
    return (
        type(value["nb"]) is bool and type(value["auto"]) is bool
        and number(value["threshold_db"], 3, 60)
        and number(value["width"], 5, 500)
        and isinstance(value["frequencies"], list)
        and len(value["frequencies"]) <= 8
        and all(number(f, 20, 24000) for f in value["frequencies"])
    )

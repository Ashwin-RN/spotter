"""Strict comparison of independent, synthetic runs. No implicit exemptions."""

from copy import deepcopy


def differences(before, after, path=""):
    if type(before) is type(after):
        if isinstance(before, dict):
            changes = []
            for name in sorted(before.keys() | after.keys()):
                child = f"{path}.{name}" if path else name
                if name not in before or name not in after:
                    changes.append(child)
                else:
                    changes.extend(differences(before[name], after[name], child))
            return changes
        if isinstance(before, list):
            if len(before) == len(after):
                return [diff for i, (left, right) in enumerate(zip(before, after))
                        for diff in differences(left, right, f"{path}[{i}]")]
        elif before == after:
            return []
    return [path or "$"]


def prove_detection(result):
    """Inject one fault at a time into copies of a real observation."""
    total, extra, leak = (deepcopy(result) for _ in range(3))
    total["day"]["water_ml"] += 1
    extra["writes"].append(deepcopy(extra["writes"][0]))
    leak["other_account"]["private_note"] = "synthetic"
    found = []
    for sample, expected in zip((total, extra, leak), ("day.water_ml", "writes", "other_account.private_note")):
        paths = differences(result, sample)
        if paths != [expected]:
            raise ValueError(f"Missed {expected}, found {paths}")
        found.extend(paths)
    return found


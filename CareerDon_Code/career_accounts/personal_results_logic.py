"""Display-only projection of verified local-pilot summaries.

This module is not authorization or scoring. The DB service first revalidates
the current release, owner invitation, consent, response hash and actual
scorer output. Never call it with a QA journey or a submitted client payload.
"""
from .assessment_demo_logic import DemoRejected, COUNTS

# Totals are the existing version-pinned instruments' raw scale ranges.
SPECS = {
    "onet_mini_ip": (6, 0, 20, "Raw interest totals", "These totals reflect your selected work activities, not your ability or occupational suitability."),
    "ipip_50": (5, 10, 50, "Raw trait totals", "These are independent broad personality dimensions. Neither end of a dimension is inherently better; these are not norms or diagnoses."),
    "careerdon_cdra": (4, 0, 6, "Correct answers", "Correct-answer counts describe performance on this practice set only, not IQ, general aptitude or future success."),
    "careerdon_work_preferences": (6, 2, 10, "Raw preference totals", "These totals and means reflect your stated preferences, not occupational fit or a validated work-values profile."),
}


def project_summary(key, summary, labels):
    """Return only display fields. Defensively reject invalid score structures."""
    if key not in SPECS or not isinstance(summary, dict):
        raise DemoRejected("Result cannot be displayed.")
    count, minimum, maximum, heading, explanation = SPECS[key]
    rows = summary.get("dimensions")
    labels = list(labels)
    if (summary.get("personal_matching_authorized") is not False or
        type(summary.get("answered_count")) is not int or summary["answered_count"] != COUNTS[key] or
        not isinstance(rows, list) or len(rows) != count or len(labels) != count or len(set(labels)) != count):
        raise DemoRejected("Result cannot be displayed.")
    result_rows = []
    for row, label in zip(rows, labels):
        if (not isinstance(row, dict) or not isinstance(label, str) or not label.strip() or
            row.get("label") != label or type(row.get("raw")) is not int or
            not minimum <= row["raw"] <= maximum or type(row.get("maximum")) is not int or
            row["maximum"] != maximum or
            (key != "onet_mini_ip" and (type(row.get("minimum")) is not int or row["minimum"] != minimum))):
            raise DemoRejected("Result scale or dimension cannot be displayed.")
        value = row["raw"]
        item = dict(label=label, raw=value, minimum=minimum, maximum=maximum, has_mean=False)
        if key == "careerdon_work_preferences":
            if type(row.get("mean")) not in (int,float) or row["mean"] != value/2:
                raise DemoRejected("Preference mean cannot be displayed.")
            item["mean"] = value/2
            item["has_mean"] = True
        result_rows.append(item)
    raw = [r["raw"] for r in result_rows]
    same = len(set(raw)) == 1
    out = dict(rows=result_rows, heading=heading, explanation=explanation,
               minimum=minimum, maximum=maximum, note="", practice_total=None, is_practice=key=="careerdon_cdra")
    if key == "careerdon_cdra":
        if type(summary.get("total_correct")) is not int or summary["total_correct"] != sum(raw):
            raise DemoRejected("Practice total cannot be displayed.")
        out["practice_total"] = sum(raw)
    elif key in ("onet_mini_ip", "careerdon_work_preferences"):
        flat_field = "all_interests_equal" if key == "onet_mini_ip" else "flat"
        if summary.get(flat_field) is not same:
            raise DemoRejected("Equal-score indicator cannot be displayed.")
        if same:
            out["note"] = "All totals are equal. No distinct strongest theme is identified."
        else:
            # Report ties accurately, without ranking unrelated instruments.
            leaders = [r["label"] for r in result_rows if r["raw"] == max(raw)]
            out["note"] = ("Highest raw total (tie): " if len(leaders) > 1 else "Highest raw total: ") + ", ".join(leaders) + "."
    return out

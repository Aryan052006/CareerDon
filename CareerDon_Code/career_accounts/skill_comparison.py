"""Compare documented role skills with self-reported experience and goals."""
from fractions import Fraction
from .personal_planning_logic import derive_focus, plan_summary
from .assessment_demo_logic import fingerprint

def build(profiles, grouped):
    titles={p.code:p.title for p in profiles}
    if not set(grouped)<=titles.keys():
        raise ValueError("Unknown role")
    skills={}
    roles={}
    for code,rows in grouped.items():
        focus=derive_focus(rows)
        if not focus:
            continue
        for skill in focus:
            if skills.setdefault(skill["key"],skill["label"])!=skill["label"]:
                raise ValueError("Skill identity mismatch")
        roles[fingerprint(code)]=(titles[code],code,focus)
    if not roles:
        raise ValueError("Missing skill data")
    return skills,roles

def compare(roles, choices):
    out=[]
    for token,(title,code,focus) in roles.items():
        known=[s["label"] for s in focus if choices.get(s["key"])=="experience"]
        goals=[s["label"] for s in focus if choices.get(s["key"])=="learning_goal"]
        n=len(focus)
        out.append(dict(token=token,title=title,known=known,goals=goals,total=n,current=len(known),
                        potential=len(known)+len(goals),unknown=n-len(known)-len(goals)))
    return sorted(out,key=lambda r:(-Fraction(r["current"],r["total"]),-r["current"],r["title"].casefold(),r["token"]))

def summary(focus,choices):
    return plan_summary(focus,{s["key"]:choices.get(s["key"],"unknown") for s in focus})

def validate(fields,skills,roles):
    if set(fields)!=set(skills)|{"target","revision","agree"} or fields["agree"]!="yes":
        raise ValueError("Invalid inventory")
    if fields["target"] and fields["target"] not in roles:
        raise ValueError("Unknown target")
    if any(fields[k] not in ("experience","learning_goal","unknown") for k in skills):
        raise ValueError("Invalid choice")
    return {k:fields[k] for k in skills if fields[k]!="unknown"}

def projects(title):
    if title.casefold() in ("data scientists","machine learning engineers"):
        return [
            "Use SQL to group a public dataset and check missing values. Document what one row represents.",
            "Use Python and pandas to explore the dataset. Plot a distribution and explain one limitation of the sample.",
            "Build a baseline prediction, then compare it with a simple model on held-out data. Explain errors and check for data leakage.",
            "Write a short project report with reproducible code, your evaluation metric and one improvement to test."]
    return []

# Curated study exercises. These do not alter the occupational skill scores.
TASKS={
    "Python":"Write a script that cleans a CSV and checks for duplicate rows.",
    "SQL":"Join two tables, group the results and verify the row counts.",
    "Statistics":"Calculate a confidence interval and explain your sampling assumptions.",
    "Data visualization":"Build a chart that answers one question and annotate a limitation.",
    "Data preparation":"Document missing values and fit preprocessing on training data only.",
    "Machine learning":"Compare a simple baseline with a decision tree on unseen examples.",
    "Model evaluation":"Use a confusion matrix to explain two kinds of prediction error.",
    "Model deployment":"Serve a saved model locally and test invalid inputs and repeatability.",
}
TRACKS={"Data science":["Python","SQL","Statistics","Data visualization","Data preparation","Machine learning","Model evaluation"],
        "AI / ML engineering":["Python","Statistics","Data preparation","Machine learning","Model evaluation","Model deployment"]}

def tracks(choices):
    result=[]
    for title,names in TRACKS.items():
        known=[n for n in names if choices.get(n)=="experience"]
        goals=[n for n in names if choices.get(n)=="learning_goal"]
        result.append(dict(title=title,current=len(known),potential=len(known)+len(goals),total=len(names),
            remaining=[n for n in names if n not in known],tasks=[(n,TASKS[n]) for n in goals]))
    return result

"""Generate a local self-contained print-ready report (no scripts or external calls)."""
from html import escape
from .source_review_logic import digest

LABELS = {"declared_supported": "Declared supported (fictional)",
          "declared_learning_goal": "Declared learning goal (fictional)",
          "unknown": "Evidence unknown"}


def esc(value):
    return escape(str(value), quote=True)


def render_report(report):
    body = {k: v for k, v in report.items() if k != "report_sha256"}
    if (report.get("report_sha256") != digest(body) or report.get("actual_participant") is not False
            or report.get("personal_serving_authorized") is not False):
        raise ValueError("Not an intact fictional reference report.")
    source = report["source"]
    sections = []
    for role in report["roles"]:
        match, native, esco = role["match"], role["native_focus"], role["esco_context"]
        counts = native["counts"]
        rows = []
        for skill in native["focus_skills"]:
            prov = skill["importance_provenance"]
            level = skill["level"] if skill["level"] is not None else "Unavailable"
            rows.append(f'<tr><td>{esc(skill["label"])}<small>{esc(skill["kind"])} · {esc(skill["element_id"])}</small></td>'
                        f'<td>{esc(skill["importance"])} / 5</td><td>{esc(level)}</td>'
                        f'<td>{esc(LABELS[skill["state"]])}</td>'
                        f'<td>{esc(prov["file"])}<small>Logical row {esc(prov["logical_row"])}</small></td></tr>')
        if not rows:
            rows.append('<tr><td colspan="5">No usable focus ratings.</td></tr>')
        actions = []
        for item in native["learning_actions"] + native["clarification_actions"]:
            action = ("Practice a declared goal" if item["action"] == "practice_declared_goal"
                      else "Clarify unknown evidence")
            steps = "".join(f"<li>{esc(step)}</li>" for step in item["steps"])
            actions.append(f'<article class="action"><h4>{esc(item["label"])}</h4><p class="sub">{esc(action)}</p>'
                           f'<ol>{steps}</ol><p><strong>Evidence to collect:</strong> {esc(item["completion_evidence"])}</p></article>')
        if not actions:
            actions.append("<p>No specific actions identified by this fictional focus rule.</p>")
        out = native["declared_outside_focus"]
        outside = "" if not out else "<p>Declared fixture skills outside the focus list: " + ", ".join(
            f"{esc(r['label'])} ({esc(r['reason'].replace('_', ' '))})" for r in out) + ".</p>"
        zone = role["job_zone_us"] if role["job_zone_us"] is not None else "Not available"
        sections.append(f'''
<section class="role">
  <div class="rolehead"><div><p class="eyeline">Interest rank {esc(match["rank"])} · {esc(match["onet_code"])}</p>
  <h2>{esc(match["title"])}</h2></div><div class="corr">r = {esc(match["display_r"])}<small>Interest pattern correlation</small></div></div>
  <p>{esc(role["description"])}</p><p class="sub">US Job Zone: {esc(zone)} · {esc(match["fit_category"])} interest-pattern category. Not a personal suitability score.</p>
  <h3>Direct O*NET skill context</h3>
  <div class="stats"><div><strong>{esc(native["focus_count"])}</strong>Focus skills</div>
  <div><strong>{esc(counts["declared_supported"])}</strong>Declared supported</div>
  <div><strong>{esc(counts["declared_learning_goal"])}</strong>Declared learning goals</div>
  <div><strong>{esc(counts["unknown"])}</strong>Unknown evidence</div></div>
  <p class="sub">Illustrative focus rule: usable importance of at least 3 on the 1–5 scale. Level is a separate 0–7 reference scale if usable. Omitted unusable ratings are not zero.</p>
  <p>{esc(native["rated_skill_elements"])} rated skill elements; {esc(sum(native["exclusions"].values()))} excluded from focus.</p>
  {outside}
  <div class="scroll"><table><thead><tr><th>Skill</th><th>Importance</th><th>Level (0–7)</th><th>Fictional evidence</th><th>Source</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>
  <h3>Suggested learning and evidence actions</h3>
  <p>{esc(len(native["learning_actions"]))} practice actions · {esc(len(native["clarification_actions"]))} evidence checks · {esc(native["remaining_unknown"])} other unknowns remain for later review.</p>
  {"".join(actions)}
  <aside><h3>ESCO mapping and skill gap</h3><p>{esc(esco["message"])}</p>
  <p class="sub">Mapping state: {esc(esco["mapping_state"])}. Indian prerequisites: unknown.</p></aside>
</section>''')
    limits = "".join(f"<li>{esc(x)}</li>" for x in report["limitations"])
    pin = esc(report["audit_content_sha256"])
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>CareerDON — Real reference counselling preview</title>
<style>
:root{{--ink:#17332f;--muted:#536763;--line:#d9e1df;--accent:#205a50;--bg:#f3f4f0}}
*{{box-sizing:border-box}} body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 system-ui,sans-serif}}
main{{max-width:1180px;margin:auto;padding:32px 24px}} header{{border-bottom:1px solid var(--line);padding:0 0 24px}}
.brand{{font-size:22px;font-weight:800;color:var(--accent);letter-spacing:-.04em}} .brand span{{color:#b78760}}
h1{{font-size:clamp(28px,4vw,42px);line-height:1.12;margin:20px 0 10px}} h2{{font-size:28px;line-height:1.16;margin:3px 0}}
h3{{margin-top:26px;font-size:20px}} h4{{margin:0 0 3px;font-size:17px}} p{{margin:9px 0}}
.sub,small{{color:var(--muted)}} small{{display:block;font-size:12px;overflow-wrap:anywhere}}
.role{{background:white;border:1px solid var(--line);border-top:3px solid var(--accent);border-radius:10px;margin:24px 0;padding:26px}}
.rolehead{{display:flex;gap:20px;justify-content:space-between;align-items:flex-start;flex-wrap:wrap}}
.eyeline{{color:var(--accent);font-size:13px;font-weight:650;margin:0 0 5px}}
.corr{{font-weight:700;font-size:22px;text-align:right}}.corr small{{font-weight:400}}
.stats{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));border:1px solid var(--line);border-radius:8px;overflow:hidden;margin:12px 0}}
.stats div{{padding:14px;color:var(--muted);border-right:1px solid var(--line)}}.stats div:last-child{{border:0}}
.stats strong{{display:block;font-size:26px;color:var(--accent)}}.scroll{{overflow:auto}}
table{{width:100%;border-collapse:collapse;font-size:14px;text-align:left}}th,td{{padding:10px;border-bottom:1px solid var(--line);vertical-align:top}} th{{background:#e7efeb}}
.action{{border:1px solid var(--line);padding:14px 16px;border-radius:8px;margin:12px 0}}.action ol{{padding-left:23px}}
aside{{margin-top:24px;padding:13px 16px;background:#f2f5f2;border-left:3px solid var(--accent)}}aside h3{{margin:0}}
footer{{border-top:1px solid var(--line);padding:14px 0}}.hash{{overflow-wrap:anywhere;font:12px monospace}}
@media(max-width:680px){{main{{padding:18px 12px}}.role{{padding:16px}}.stats{{grid-template-columns:1fr 1fr}}.stats div{{border-bottom:1px solid var(--line)}}}}
@media print{{body{{background:white;font-size:11pt}}main{{max-width:none;padding:0}}.role{{break-before:page;border:0;padding:0}}tr,.action,.rolehead{{break-inside:avoid}}.scroll{{overflow:visible}}}}
</style></head><body><main>
<header><div class="brand">CareerDON<span>.</span></div><h1>Real occupational reference preview</h1>
<p><strong>Internal technical evaluation only.</strong> Fixed fictional interest and skill evidence compared with actual US occupational reference data. Not a personal career report.</p>
<p>O*NET {esc(source["source_version"])} · {esc(source["catalog_count"])} occupations · {esc(source["rankable_count"])} rankable · {esc(source["qualifying_matches"])} qualifying matches.</p>
<p class="sub">Fictional RIASEC vector (R, I, A, S, E, C): {esc(", ".join(map(str, source["interest_vector"])))}. Source approval: {esc(source["approval_state"])}.</p></header>
{"".join(sections)}
<footer><h2>Interpretation limits</h2><ul>{limits}</ul>
<p>Sources: O*NET Database {esc(source["source_version"])} (US occupational reference), ESCO and the historical O*NET–ESCO crosswalk (mapping availability only). Original source files, hashes and logical rows are recorded in the accompanying JSON.</p>
<p class="hash">Fresh content audit pin: {pin}<br>Report integrity SHA-256: {esc(report["report_sha256"])}</p>
</footer></main></body></html>'''

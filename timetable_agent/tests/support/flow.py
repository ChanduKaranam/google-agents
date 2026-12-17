"""Helpers for the six-step flow tests: press a step button, read the panel's tabs and fields, and get a session ready up to a step."""
from timetable_builder.agent import callbacks

from support.agent import a2ui_messages, Context, press, run


def comps_of(messages):
    return [c for m in messages if "updateComponents" in m for c in m["updateComponents"]["components"]]


def model_of(messages):
    return next(m["updateDataModel"]["value"] for m in messages if "updateDataModel" in m)


def ids_ok(messages):
    comps = {c["id"]: c for c in comps_of(messages)}
    assert "root" in comps and comps["root"]["component"] == "Canvas"
    for c in comps.values():
        for ref in ([c["child"]] if "child" in c else []) + list(c.get("children") or []):
            assert ref in comps, ref
    return comps


def paths(value):
    """Every data path a component or a button context reads."""
    if isinstance(value, dict):
        return ([value["path"]] if set(value) == {"path"} else []) + [p for v in value.values() for p in paths(v)]
    if isinstance(value, list):
        return [p for v in value for p in paths(v)]
    return []


def resolve(model, path):
    node = model
    for part in path.strip("/").split("/"):
        node = node[part]
    return node


def turn(context, name, values):
    context.user_content = press(name, values)
    return run(callbacks.read_uploads(context))


DETAILS = {"academic_year": "2026-27", "year": "2", "half": "odd", "branches": "cse, ece", "prompt": "Next"}


def tab_list(comps):
    """The section tabs of a week panel as [{"title", "child"}] (MaterialTabs > MaterialTab > the week's table)."""
    comps = list(comps.values()) if isinstance(comps, dict) else list(comps)
    by_id = {c["id"]: c for c in comps}
    group = next(c for c in comps if c["component"] == "MaterialTabs" and by_id[by_id[c["children"][0]]["children"][0]]["columns"][0]["header"] == "Day")
    return [{"title": by_id[t]["label"], "child": by_id[t]["children"][0]} for t in group["children"]]


def boxes(periods, days="Mon-Fri"):
    values = {"days": days}
    for i, (start, end) in enumerate(periods, start=1):
        values[f"s{i}"], values[f"e{i}"] = start, end
    return values


YEAR1 = [("08:30", "09:30"), ("09:30", "10:30"), ("10:45", "11:45"), ("11:45", "12:45"), ("13:45", "14:40"), ("14:40", "15:35"),
         ("15:35", "16:30")]


def ready(count="3", days="Mon-Fri", periods=YEAR1):
    context = Context(says="hi")
    turn(context, "step1_details", {**DETAILS, "year": "1", "branches": "CSE"})
    turn(context, "step1_sections", {"count_CSE": count, "students_CSE": "60"})
    turn(context, "step2_times", boxes(periods, days))
    return context


def subjects(*rows):
    values = {"count": str(len(rows))}
    for i, row in enumerate(rows, start=1):
        name, periods, kind = row[:3]
        values[f"n{i}"], values[f"p{i}"], values[f"t{i}"] = name, periods, kind
        if len(row) > 3:
            values[f"b{i}"] = row[3]
    return values


def table_rows(answer):
    """The rows of the first table on the screen, as tuples of their values."""
    table = next(c for c in comps_of(a2ui_messages(answer)) if c["component"] == "DataTable")
    return [tuple(r.values()) for r in table["rows"]]


def press_form(answer, button):
    """(action name, the values sent) when `button` is pressed on a form with its boxes as they are."""
    messages = a2ui_messages(answer)
    event = next(c["action"]["event"] for c in comps_of(messages) if (c.get("action") or {}).get("event", {}).get("name") == button)
    model = model_of(messages)
    return button, {k: resolve(model, v["path"]) if isinstance(v, dict) else v for k, v in event["context"].items()}


def joined(row):
    """One week row with each value and its small second line as one text: {"Mon": "Maths · Dr. A · A101"}."""
    return {k: " · ".join(v for v in (row[k], row.get(f"{k}_sub")) if v) for k in row if not k.endswith("_sub")}


def buttons_first(answer):
    """The shared look of a results screen: under the step bar (if any) come the buttons, before any text or table."""
    comps = {c["id"]: c for c in comps_of(a2ui_messages(answer))}
    body = comps[comps["root"]["children"][0]]["children"]
    first = comps[body[1] if body[0].endswith("-bar") else body[0]]

    def only_buttons(c):
        return c["component"] in ("Button", "MaterialButton", "MaterialMenu") or (
            c["component"] in ("Row", "MaterialRow") and all(only_buttons(comps[i]) for i in c["children"]))
    return only_buttons(first)


def decision_rows(answer):
    """Every decision row in a panel as [(its text, the answer's component, [option values], the value shown)], in order."""
    messages = a2ui_messages(answer)
    comps = {c["id"]: c for c in comps_of(messages)}
    if not any("updateDataModel" in m for m in messages):
        return []
    model = model_of(messages)
    rows = []
    for cid, c in comps.items():
        tail = cid.rsplit("-", 1)[-1]
        if tail.startswith("a") and tail[1:].isdigit() and c["component"] in ("MaterialSelect", "MaterialInput"):
            rows.append((int(tail[1:]), comps[cid.rsplit("-", 1)[0] + "-q" + tail[1:]]["text"], c,
                         [o["value"] for o in c.get("options", [])], resolve(model, c["value"]["path"])))
    return [r[1:] for r in sorted(rows, key=lambda r: r[0])]

"""Exercise the command actually used by the candidate's served editor.

R6 has a compound set_job command. The proposed №43 workbench edits a
revision-bound diff; never issue the old command to "fix" a failed new one.
"""
from desktop import cents, check, hash_of
from evidence import observe, single_record

EDITOR = "/api/god/editor"


def modern(app):
    return EDITOR.encode() in app.call("/app/ui/god.js", raw=True)


def changes_for(before, job, wage):
    if job != before["job"]:
        check(wage == before["wage"], "only a job switch is intended")
        return {"profession": job}
    # The matched sham explicitly writes the old wage to the same API.
    return {"wage": wage / 100}


def command(body):
    if body.get("apply") is True:
        check(body.get("revision") and body.get("backup_id"), "no revision/backup")
        return {"op": "edit", "changes": body["changes"]}
    check(len(body["ops"]) == 1, "more than one operation")
    return body["ops"][0]


def verified_write(app, key, before, body, reply):
    hero = before["hero"]
    check(body["targets"] == [hero] and reply["ok"], "wrong target or reply")
    rows = app.events(key)
    check(hash_of(rows[:-1]) == before["log"], "history changed or multiple events")
    op = command(body)
    if op["op"] == "edit":
        check(reply["targets"] == [hero] and reply["backup"] == body["backup_id"]
              and body["backup_id"] != key, "bad editor receipt")
        check(app.events(body["backup_id"]) == rows[:-1], "bad pre-edit backup")
    else:
        check(reply["touched"] == 1, "wrong number of edits")
    single_record(rows, before["events"], hero, op)
    return op


def edit(app, key, before, job, wage):
    hero = before["hero"]
    targets = [hero]
    if modern(app):
        fields = app.call(EDITOR, dict(targets=targets))
        values = {f["key"]: f["value"] for f in fields["fields"]}
        check(fields["targets"] == targets and fields["world_id"] == key
              and values["profession"] == before["job"] and cents(values["wage"]) == before["wage"],
              "snapshot diverges from dossier")
        changes = changes_for(before, job, wage)
        body = dict(targets=targets, revision=fields["revision"], changes=changes)
        preview = app.call(EDITOR, body)
        check(preview["revision"] == body["revision"] and preview["targets"] == targets,
              "preview of another revision")
        explicit = {r["key"]: r["after"] for r in preview["rows"] if not r["dependency"]}
        check(explicit == changes, "preview omitted/modified input")
        check(observe(app, key, hero) == before, "preview modified the world")
        body.update(apply=True, backup_id=app.clone(key))
        reply = app.call(EDITOR, body)
    else:
        body = dict(targets=targets, ops=[dict(op="set_job", profession=job, wage_uah=wage / 100)])
        reply = app.call("/api/god", body)
    verified_write(app, key, before, body, reply)
    after = observe(app, key, hero)
    check((after["job"], after["wage"]) == (job, wage), "operation had no effect")
    return after

"""Independent, opt-in trash policies. No expiry applies to live items."""
from urllib.error import HTTPError
import threading
import time

import cabinet
import resources
from studio import ensure

DAYS = (0, 7, 30, 90)
POLICIES = {area: threading.Lock() for area in ("resources", "cabinet")}


def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS trash_policy(
        area TEXT PRIMARY KEY, days INTEGER NOT NULL, failed INTEGER NOT NULL DEFAULT 0)""")


def settings(db, area, form):
    schema(db)
    if "days" in form:
        ensure(form["days"] in tuple(map(str, DAYS)), "api.invalid")
        days = int(form["days"])
        # Once a change is acknowledged, no batch may still use the old cutoff.
        with POLICIES[area]:
            db.execute("""INSERT INTO trash_policy(area,days) VALUES(?,?)
                          ON CONFLICT(area) DO UPDATE SET days=excluded.days,failed=0""", (area, days))
            db.commit()
    row = db.execute("SELECT days,failed FROM trash_policy WHERE area=?", (area,)).fetchone()
    return dict(days=row[0] if row else 0, failed=bool(row and row[1]), choices=DAYS)


def clean_files(db, cutoff):
    with resources.preserve_objects():
        resources.lock(db)
        rows = db.execute("""SELECT id FROM resource_files f WHERE removed<=?
            AND NOT EXISTS(SELECT 1 FROM resource_references r WHERE r.file=f.id)
            ORDER BY removed LIMIT 250""", (cutoff,)).fetchall()
        resources.dispatch(db, "purge", {"ids": [r[0] for r in rows]})
        return not db.execute("SELECT 1 FROM resource_cleanup LIMIT 1").fetchone()


def clean_secrets(db, cutoff):
    # Recheck the native deletion marker under the same lock used by restore.
    with cabinet.MUTATIONS:
        cabinet.index(db)
        rows = db.execute("""SELECT id,version FROM cabinet_labels l
            WHERE removed=1 AND updated<=? AND NOT EXISTS(
                SELECT 1 FROM cabinet_pending p WHERE p.id=l.id)
            ORDER BY updated LIMIT 25""", (cutoff * 1_000_000_000,)).fetchall()
        if not rows:
            return True
        store = cabinet.Store()
        complete = True
        for key, version in rows:
            try:
                meta = store.call("metadata", key)
            except HTTPError as ex:
                # A prior metadata deletion can have succeeded before the index commit.
                if ex.code != 404:
                    raise
            else:
                if meta["current_version"] != version or not meta["versions"][str(version)]["deletion_time"]:
                    complete = False
                    continue
                store.call("metadata", key, method="DELETE")
            for table in ("cabinet_labels", "cabinet_actions", "cabinet_grants", "cabinet_requests"):
                db.execute(f"DELETE FROM {table} WHERE id=?", (key,))
            db.commit()
        return complete


def sweep(db, area):
    with POLICIES[area]:
        run_batch(db, area)


def run_batch(db, area):
    policy = settings(db, area, {})
    days = policy["days"]
    if not days or days not in DAYS:
        return
    cutoff = int(time.time()) - days * 86400
    try:
        complete = (clean_files if area == "resources" else clean_secrets)(db, cutoff)
    except Exception:
        db.rollback()
        complete = False
    db.execute("UPDATE trash_policy SET failed=? WHERE area=? AND days=?", (int(not complete), area, days))


def launch(connect):
    def worker():
        while True:
            for area in ("resources", "cabinet"):
                try:
                    with connect() as db:
                        sweep(db, area)
                except Exception:
                    print("Trash cleanup unavailable", area, flush=True)
            time.sleep(3600)
    threading.Thread(target=worker, name="trash-expiry", daemon=True).start()

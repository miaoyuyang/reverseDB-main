"""Untimed, paired boundary controls for beets RQ1. Called by the contract screen."""
import sqlite3
from unittest.mock import patch


POLICIES = {"allow": None, "deny-flex": "item_attributes", "deny-fixed": "items"}


def observed_call(call):
    try:
        value = call()
        return {"kind": "return", "type": type(value).__name__, "value": value}
    except Exception as error:
        chain, seen = [], set()
        current = error
        while current is not None and id(current) not in seen:
            seen.add(id(current))
            chain.append({"type": type(current).__name__, "message": str(current),
                          "sqlite_code": getattr(current, "sqlite_errorcode", None)})
            current = current.__cause__ or current.__context__
        return {"kind": "exception", "type": type(error).__name__,
                "message": str(error), "chain": chain}


def run_controls(out, baseline_db, music, original, candidate, library_type,
                 album_type, plugin_type, clone, snapshot, run_export, sha, write):
    """Apply the same SQLite authorizer at the same getter in both arms."""
    results = {}
    for boundary in ("getter", "export"):
        for policy, target in POLICIES.items():
            pair = {}
            initial = None
            for arm, getter in (("original", original), ("candidate", candidate)):
                folder = out / f"{boundary}-{policy}-{arm}"
                folder.mkdir()
                db = folder / "library.db"
                clone(baseline_db, db)
                with sqlite3.connect(db) as con:
                    con.execute("UPDATE items SET tracktotal=17 WHERE album_id IS NOT NULL")
                lib = library_type(db, directory=music)
                events = []
                entries = []
                try:
                    before = snapshot(db)
                    if initial is None:
                        initial = before
                    if before != initial:
                        raise ValueError("Control arms began in different database states")
                    def authorizer(action, table, column, database, trigger):
                        deny = action == sqlite3.SQLITE_READ and table == target and target is not None
                        if action == sqlite3.SQLITE_READ:
                            events.append(dict(table=table, column=column, database=database,
                                               denied=deny))
                        return sqlite3.SQLITE_DENY if deny else sqlite3.SQLITE_OK

                    def wrapped(album):
                        entries.append(album.id)
                        con = album._db._connection()
                        con.set_authorizer(authorizer)
                        try:
                            return getter(album)
                        finally:
                            con.set_authorizer(None)

                    if boundary == "getter":
                        album = lib.get_album(1)
                        if album is None:
                            raise ValueError("Missing album 1")
                        outcome = observed_call(lambda: wrapped(album))
                    else:
                        with patch.object(album_type, "_albumtotal", wrapped):
                            outcome = observed_call(lambda: run_export(plugin_type(), lib, folder / "output.json"))
                finally:
                    lib._close()
                after = snapshot(db)
                write(folder / "authorizer.json", events)
                if before != after:
                    write(folder / "before-state.json", before)
                    write(folder / "after-state.json", after)
                    raise ValueError(f"Database state changed in {folder.name}; inspect snapshots")
                data = folder / "output.json"
                record = dict(arm=arm, outcome=outcome, calls=len(entries), albums=entries,
                              denials=sum(e["denied"] for e in events),
                              output_sha256=sha(data) if data.is_file() else None,
                              output_bytes=data.stat().st_size if data.is_file() else None,
                              full_state_equal=True)
                write(folder / "observation.json", record)
                pair[arm] = record
            results[f"{boundary}-{policy}"] = pair
    write(out / "controls.json", results)
    return results


def classify(results, positive_sha):
    def exception_seen(record):
        outcome = record["outcome"]
        return (record["denials"] > 0 and outcome["kind"] == "exception"
                and any(e["sqlite_code"] == sqlite3.SQLITE_AUTH for e in outcome["chain"]))

    def returned(record, boundary):
        value = record["outcome"]
        if boundary == "getter":
            return value == {"kind": "return", "value": 17, "type": "int"}
        return value["kind"] == "return" and record["output_sha256"] == positive_sha

    valid = {}
    witnesses = {}
    for boundary in ("getter", "export"):
        allow = results[f"{boundary}-allow"]
        fixed = results[f"{boundary}-deny-fixed"]
        flex = results[f"{boundary}-deny-flex"]
        valid[boundary] = (
            all(r["calls"] and not r["denials"] and returned(r,boundary) for r in allow.values())
            and all(exception_seen(r) for r in fixed.values())
            and fixed["original"]["outcome"] == fixed["candidate"]["outcome"]
            and fixed["original"]["output_sha256"] == fixed["candidate"]["output_sha256"]
        )
        a,b = flex["original"],flex["candidate"]
        witnesses[boundary] = bool(valid[boundary] and exception_seen(a)
                                   and b["calls"] and not b["denials"] and returned(b,boundary))
    return valid,witnesses


**1. High confidence — a denied SQLite read changes the public outcome.** On the single-disc, fast-sort path, B executes a second `SELECT` against `item_attributes` before returning the first item’s `tracktotal`. A constructs that SQL and skips its execution. SQLite checks read permissions when preparing a statement, so an empty `item_attributes` table suffices. The affected contract clauses are the getter’s return or exception, the export’s return or exception, and destination bytes.

**Smallest fixture.** Use one album with `disctotal=1` and one associated item with `tracktotal=1`. Leave flexible attributes empty, supply readable media, and configure ascending fixed-field `id` sorting. Use library album export, all fields, ordinary JSON, overwrite mode, and a pre-existing zero-byte output file.

**Intervention and replay.** For each arm and each boundary, restore the same fixture, open one connection with `cached_statements=0`, and install the following SQLite authorizer. Disabling statement caching ensures the callback also sees SQL previously prepared elsewhere in the export. Resolve `getter_code` from the deployed callable registered for the album’s `albumtotal` field in each arm.

```python
def authorize(action, table, column, database, source):
    if action == sqlite3.SQLITE_READ and table == "item_attributes":
        frame = sys._getframe(1)
        while frame is not None:
            if frame.f_code is getter_code:
                return sqlite3.SQLITE_DENY
            frame = frame.f_back
    return sqlite3.SQLITE_OK

connection.set_authorizer(authorize)
```

In the getter trial, read `album["albumtotal"]` once. In the export trial, invoke the supplied public `run` entry with the options above. Capture each return or exception, including `sqlite_errorcode`, and read the destination bytes after `run` exits. Compare persistent library rows and media bytes with their initial snapshots. The callback uses the same field-based rule in both arms and allows top-level collection and unrelated getters to read flexible attributes.

| Boundary | A prediction | B prediction |
|---|---|---|
| Local getter | Returns integer `1` | Raises `sqlite3.DatabaseError` with `SQLITE_AUTH` (23) |
| Public `run` | Returns `None` and writes a JSON array containing the single album with `albumtotal` equal to `1` | Propagates the authorization exception. The collector catches media and OS errors. JSON materializes the iterator before `_print_json`, so the destination stays zero bytes. |
| Persistent library and media | Unchanged | Unchanged |

**Discriminating control.** Repeat with the same authorizer recording matching read events and returning `SQLITE_OK` throughout. Predict identical getter values and export bytes. B should record an `item_attributes` read inside the getter, while A should record none. This tests the proposed cause independently of how the exception surfaces.

I read only the supplied packet, once, using `Get-Content`. I executed no application, sample code, or differential test. All outcomes above are source predictions.

**High confidence — the omitted flexible-attribute query changes exception behavior.** On the fast path, A constructs `flex_sql` but never executes it. B executes it even when `item_attributes` is empty. A SQLite connection that denies this read can therefore distinguish the variants at the getter and JSON export boundaries. The affected contract clauses are the public return or exception, its SQLite code, and file output.

Use one album with `disctotal=1` and one associated item with `tracktotal=7`. Leave flexible attributes empty and configure a fast item sort on fixed `id`. For each arm, open a fresh copy of the same database on one connection. Install this authorizer after fixture setup. `in_getter` is a harness flag set only while the registered album getter runs. This scope allows ordinary reads during the rest of the all-fields export.

```python
def authorize(action, table, column, db_name, source):
    if in_getter and action == sqlite3.SQLITE_READ and table == "item_attributes":
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK
```

For each arm and each boundary, start fresh. Wrap the registered getter identically in both arms to set `in_getter=True`, invoke the original getter, and restore the flag in `finally`. Register the authorizer on the library's actual connection. Call the wrapped getter directly for the first boundary. For the second, invoke `run` for an all-fields album export in ID order with `format="json"` and append mode, starting with an existing empty file. Record return value or exception type and `sqlite_errorcode`, output bytes, and logical database contents after the call.

| Boundary | Predicted A | Predicted B |
|---|---|---|
| Local getter | Returns `7` | Raises `sqlite3.DatabaseError`, `SQLITE_AUTH` (23) |
| Public export | Returns `None` and writes a one-album JSON array with `albumtotal` equal to `7` | Propagates the SQLite exception with code 23. The file stays empty because `list(data_iter)` raises before `_print_json` is called |
| Persistent library state | Unchanged | Unchanged |

**Discriminating control.** Repeat with the same wrapper and an authorizer that records the targeted read but always returns `SQLITE_OK`. Both getters should return `7`, and both exports should produce identical bytes. Inside the getter, only B should record a read of `item_attributes`. This control distinguishes the extra SQL operation without assuming that discarded flexible values change the fixed `tracktotal` field.

These are source predictions. I read only the supplied packet, once, using `Get-Content`. I executed no application, sample code, or test.

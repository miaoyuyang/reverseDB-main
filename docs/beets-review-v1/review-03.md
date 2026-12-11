**High confidence — A skips a database read whose failure B propagates.** This affects the getter’s public return or exception and can change the JSON file produced by album export. The differing query count alone would not establish a contract difference.

Use one stored album with `disctotal=1` and one associated item with fixed `tracktotal=7`. Leave `item_attributes` empty. Use ascending `id` as the fast item sort. SQLite checks read authorization when it prepares a statement, even when the selected table is empty.

**Proposed offline differential test**

1. Clone the same fixture for each arm and each boundary. Use one fresh SQLite connection per run with `cached_statements=0`. Register the arm’s deployed getter as `Album._albumtotal`, wrapped in a `try/finally` that sets an `inside_albumtotal` flag during the call and restores its previous value afterward.
2. Install the same SQLite authorizer on each connection. Return `SQLITE_DENY` exactly when `inside_albumtotal` is set, the action is `SQLITE_READ`, the database is `main`, and the table is `item_attributes`. Return `SQLITE_OK` otherwise. This leaves the outer export free to read flexible attributes.
3. For the local boundary, load the album and request its registered `albumtotal` field. For the public boundary, call the supplied `run` entry with album mode, JSON format, all fields, `id` order, no limit, and append disabled. Start with an existing zero-byte output file. Record the return value or exception class and `sqlite_errorcode`, final file bytes, and logical database contents.
4. Repeat on fresh copies with the authorizer always returning `SQLITE_OK`. Keep the getter wrapper in place.

**Source predictions.** With selective denial, A’s getter returns `7`. B executes the flexible-attribute query, and SQLite raises `sqlite3.DatabaseError` with `SQLITE_AUTH` (23). At export, A returns `None` and writes a one-album JSON array containing `"albumtotal": 7`. B propagates the database error. JSON export materializes `list(data_iter)` before calling `_print_json`, so the pre-existing empty file contains zero bytes, with no partial JSON. Both database copies retain their initial logical contents.

With the always-allow control, both getters return `7`, both exports return `None`, and their JSON bytes should match. This isolates the failure of the additional read. The excerpts do not establish an ordinary value difference from omitting flexible attributes when the getter reads fixed `tracktotal` under a fast sort.

I read only the supplied packet, once. The file-read command was the only command I executed. I did not run the application or differential test. All outcomes above are predictions.

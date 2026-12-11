# Fossil Linux recovery review: first C-side candidate

Input: `fossil-recovery-review.tar.gz`, SHA-256
`d66e76fd3b522057a767f00b055deac8ccd39c8d03aaeb4b30d320bd20781406`.
The archive binds ten recovered functions to x86-64 Fossil binary SHA-256
`ddeb26c2b3634227d9bb7e96fd2a63b08fc61fdeef13fbb9216266f32836db80`.

The recovered `timeline_cmd` calls `timeline_query_for_tty`, which registers
`wiki_to_text` and returns SQL that computes the rich comment field. The SQL
function calls wiki conversion, plaintext conversion, and SQLite result APIs.
`db_step` calls `sqlite3_step` and increments `Stmt.nStep`. `db_column_text`
returns a borrowed SQLite text pointer. The recovered `print_timeline` reads
columns 0-5 and 7-11 and constructs an `mprintf` string before processing the
user's format. These facts rule out treating the unused comment text as a
pure, automatically removable value under an unrestricted error/effect
contract.

Ghidra's C output is an analysis aid, not compilable replacement source. For
example, it presents several `char *` values as `wchar_t *` and omits arguments
from some variadic `fossil_print` calls. Use the pinned native source for types
and lowering. The source-side `mprintf` `%S` conversion calls `hash_digits(0)`
when the hash pointer is non-NULL; that routine can read the `hash-digits`
setting. `fossil_free(NULL)` delegates to `free(NULL)`.

The first candidate from `scripts/fossil_fresh_c_candidate.py` changes only
the discarded C string construction on exact non-verbose `%H`. It keeps the
original SQL, wiki callback, SQLite stepping and column reads, prefix/private
work, row loop, and all other-format fallbacks. It explicitly retains the
`hash_digits(0)` call when the hash pointer is non-NULL. Its declared contract
requires exact stdout, stderr, exit status, full repository state, and all
normal SQLite read/callback behavior on valid inputs. Allocation identity,
allocation counts, out-of-memory behavior, and execution time are outside
this bounded contract; this exclusion must be stated in any admission claim.

Preparation is not admission. The Linux server must compile the candidate,
compare all original baseline modes and relevant edge cases, and record the
actual effect and timing results before claiming improvement. A failed build,
observable difference, or insufficient gain is retained as a result.

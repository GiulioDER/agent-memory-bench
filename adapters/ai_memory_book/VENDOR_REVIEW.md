# Vendor review for AI-Memory-Book (`ai_memory_book`)

## What we are asking you to review

This is a maintainer-contributed adapter. The benchmark team controls its review
window, registration, preregistration, execution and publication.

1. **Integration.** Review [config.frozen.json](config.frozen.json) and the
   [published Claude Code integration](https://github.com/Afloat16/AI-Memory-Book/tree/v0.13.0).
   The released stdio server runs with one exact project binding and seven
   read-only tools. The shared protocol has one search sentence and no appendix.
   The gate requires the `mcp__memory-book__` tool prefix at session startup.
2. **Corpus.** Ingest checks all supplied transcript digests and imports each
   file as one canonical session under its neutral harness ID. The first event
   timestamp dates the session. Text turns retain their roles and content.
   Tool names, inputs and outputs are stored as JSON tool messages, including
   tool-only events. Later timestamps and blank text are omitted. No separate
   lineage hints, model calls, task prompt or gold paths enter the store.
3. **Pins.** In a dedicated CPython 3.12 venv on Linux x86_64, install with
   `python -m pip install -r adapters/ai_memory_book/pins`. Set
   `AI_MEMORY_BOOK_VENV` to that venv's absolute root. [pins](pins) specifies
   the released v0.13.0 wheel by SHA-256 and MCP SDK 1.29.0. SQLite FTS5 is
   required. No product image or credentials are needed.

Use a new namespace for each feed. The adapter refuses to reuse an existing
archive. All task sessions within a namespace read the same database. The
native recall cache can warm up. The harness owns the staging tree and the
stdio process lifetime. Keep that tree outside the agent workspace and
discard it after the run. No global Claude settings are modified.

## Two offers

Local ingestion and retrieval use host resources. No sponsored credits or
tuned variant are proposed. Only organizer-run, admitted cells can qualify.

## After publication

Record reproduction findings or disputes alongside the published evidence.
Any config changes after the freeze require a separate run.

## Record

| Date | Event |
| --- | --- |
| 2026-12-16 | Maintainer-contributed candidate prepared for review. No formal invitation or deadline is asserted. |

### Vendor response, verbatim

No separate review response has been recorded. This record is open for the
organizers' review process.

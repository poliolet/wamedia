BEGIN;
CREATE TABLE archive_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE archive_entries (
    ref_id INTEGER PRIMARY KEY,
    occurrence_id TEXT NOT NULL UNIQUE REFERENCES occurrences(id),
    relative_path TEXT,
    kind TEXT NOT NULL,
    size_bytes INTEGER NOT NULL CHECK(size_bytes >= 0),
    phase TEXT NOT NULL CHECK(phase IN ('pending','verified','failed','skipped')),
    failure_code TEXT
);
CREATE INDEX archive_entries_phase ON archive_entries(phase, ref_id);
INSERT INTO schema_migrations VALUES (3, strftime('%Y-%m-%dT%H:%M:%SZ','now'));
COMMIT;

BEGIN;
CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
CREATE TABLE runs (id TEXT PRIMARY KEY, status TEXT NOT NULL);
CREATE TABLE sources (id TEXT PRIMARY KEY, run_id TEXT REFERENCES runs(id));
CREATE TABLE assets (
    id TEXT PRIMARY KEY, sha256 TEXT NOT NULL, size_bytes INTEGER NOT NULL CHECK(size_bytes >= 0),
    media_type TEXT NOT NULL, detected_extension TEXT NOT NULL,
    integrity TEXT NOT NULL CHECK(integrity IN ('not_checked','hash_verified','decode_checked','decode_failed','decoder_unsupported')),
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(sha256, size_bytes)
);
CREATE TABLE occurrences (
    id TEXT PRIMARY KEY, asset_id TEXT REFERENCES assets(id), source_ref TEXT NOT NULL REFERENCES sources(id),
    timestamp TEXT, caption TEXT DEFAULT NULL,
    outcome TEXT NOT NULL CHECK(outcome IN ('available','thumbnail_only','missing','unsupported_media','unsupported_schema','read_error','unsafe_path','ambiguous_reference','excluded_by_scope'))
);
CREATE TABLE export_plans (id TEXT PRIMARY KEY, run_id TEXT REFERENCES runs(id));
CREATE TABLE export_items (plan_id TEXT REFERENCES export_plans(id), asset_id TEXT REFERENCES assets(id), status TEXT NOT NULL, PRIMARY KEY(plan_id,asset_id));
CREATE TABLE destinations (id TEXT PRIMARY KEY, failure_domain_evidence TEXT NOT NULL);
CREATE TABLE copy_verifications (
    asset_id TEXT REFERENCES assets(id), destination_id TEXT REFERENCES destinations(id),
    expected_sha256 TEXT NOT NULL, expected_size INTEGER NOT NULL,
    reread_sha256 TEXT, reread_size INTEGER,
    status TEXT NOT NULL CHECK(status IN ('not_checked','verified','mismatch','read_error')),
    verified_at TEXT, relative_path TEXT NOT NULL, failure_code TEXT,
    PRIMARY KEY(asset_id,destination_id)
);
INSERT INTO schema_migrations VALUES (1, strftime('%Y-%m-%dT%H:%M:%SZ','now'));
COMMIT;

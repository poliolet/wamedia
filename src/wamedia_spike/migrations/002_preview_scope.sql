BEGIN;
CREATE TABLE preview_inventory_scope (
    run_id TEXT PRIMARY KEY REFERENCES runs(id),
    reference_limit INTEGER NOT NULL CHECK(reference_limit > 0),
    references_examined INTEGER NOT NULL CHECK(references_examined >= 0),
    more_references INTEGER NOT NULL CHECK(more_references IN (0,1)),
    selection_policy TEXT NOT NULL
);
INSERT INTO schema_migrations VALUES (2, strftime('%Y-%m-%dT%H:%M:%SZ','now'));
COMMIT;

"""Canonical v0.2 outcome vocabulary."""

EXIT_CODES = {
    0: 'success', 1: 'internal_error', 2: 'invalid_configuration',
    3: 'action_required', 4: 'unsupported', 5: 'unsafe',
    6: 'integrity_failure', 7: 'resource_or_io_failure',
    8: 'dependency_unavailable', 9: 'partial', 130: 'cancelled',
}
INVENTORY = frozenset(('available', 'thumbnail_only', 'missing', 'unsupported_media',
                       'unsupported_schema', 'read_error', 'unsafe_path',
                       'ambiguous_reference', 'excluded_by_scope'))
INTEGRITY = frozenset(('not_checked', 'hash_verified', 'decode_checked',
                       'decode_failed', 'decoder_unsupported'))

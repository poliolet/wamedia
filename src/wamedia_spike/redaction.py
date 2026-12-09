"""Structured diagnostic projection; no free text or nested backend data."""
import re
from pathlib import Path

CODES = frozenset(('SOURCE_CHANGED', 'UNSAFE_PATH', 'AMBIGUOUS_REFERENCE',
                    'DESTINATION_MISMATCH', 'CANCELLED', 'DEPENDENCY_UNAVAILABLE',
                    'UNSUPPORTED_SCHEMA', 'MISSING', 'NETWORK_DENIED'))
COUNTS = frozenset(('assets', 'occurrences', 'exported', 'failed', 'bytes'))
VERSIONS = frozenset(('python_version', 'sqlite_version', 'dependency_version'))
VERSION_PATTERN = re.compile(r'\d{1,3}\.\d{1,3}\.\d{1,3}')
REPORT_PATTERNS = tuple(re.compile(pattern) for pattern in (
    r'/(?:Users|home)/[^\s]+', r'\+1-202-555-0199',
    r'SYNTHETIC_(?:CAPTION|MESSAGE|SECRET|DEVICE|ROW)_[A-Z_]+', 'a'*64))


def shareable(record):
    result = {}
    for key, value in record.items():
        if key == 'code' and isinstance(value, str) and value in CODES:
            result[key] = value
        elif key in COUNTS and type(value) is int and value >= 0:
            result[key] = value
        elif key in VERSIONS and isinstance(value, str) and VERSION_PATTERN.fullmatch(value):
            result[key] = value
    return result


def scan_reports(root):
    """Sentinel regression gate, not a universal personal-data classifier."""
    files = sorted(p for p in Path(root).rglob('*') if p.suffix in ('.md', '.json') and p.is_file())
    violations = 0
    for path in files:
        text = path.read_text()
        violations += bool(any(pattern.search(text) for pattern in REPORT_PATTERNS))
    return {'files_scanned': len(files), 'violations': violations}

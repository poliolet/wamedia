"""Closed synthetic JSONL emitter: caller strings never become diagnostics."""
from datetime import datetime, timezone
import json
import re
from uuid import uuid4

from .outcomes import EXIT_CODES

EVENTS = frozenset(('run_started', 'progress', 'action_required', 'source_checked',
                    'asset_found', 'occurrence_found', 'duplicate_detected',
                    'plan_item', 'copy_verified', 'warning', 'error', 'summary',
                    'dependency_probe', 'fixture_built'))
ENVELOPE = frozenset(('protocol_version', 'run_id', 'seq', 'emitted_at', 'type',
                      'phase', 'level', 'code', 'message_key', 'message', 'data'))
COUNTS = frozenset(('assets', 'occurrences', 'exported', 'failed'))
CODES = frozenset(('SYNTHETIC_WARNING', 'SYNTHETIC_ERROR'))


def _validated_data(event, data):
    data = {} if data is None else dict(data)
    allowed = COUNTS | {'exit_code'} if event == 'summary' else frozenset()
    if set(data) - allowed:
        raise ValueError('DATA_INVALID')
    for key, value in data.items():
        if type(value) is not int or value < 0:
            raise ValueError('DATA_INVALID')
        if key == 'exit_code' and value not in EXIT_CODES:
            raise ValueError('DATA_INVALID')
    if event == 'summary' and 'exit_code' not in data:
        raise ValueError('EXIT_CODE_REQUIRED')
    return data


class EventStream:
    def __init__(self):
        self.run_id = uuid4().hex
        self.seq = 0
        self.finished = False

    def emit(self, event, *, code=None, data=None):
        if self.finished or event not in EVENTS:
            raise ValueError('EVENT_INVALID')
        if code is not None and code not in CODES:
            raise ValueError('CODE_INVALID')
        if event in ('warning', 'error') and code is None:
            raise ValueError('CODE_REQUIRED')
        data = _validated_data(event, data)
        self.seq += 1
        payload = dict(protocol_version='1.0', run_id=self.run_id, seq=self.seq,
                       emitted_at=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                       type=event, phase='inventory',
                       level=event if event in ('warning', 'error') else 'info',
                       code=code, message_key='spike.' + event,
                       message=event.replace('_', ' ').capitalize(), data=data)
        self.finished = event == 'summary'
        return json.dumps(payload, separators=(',', ':')) + '\n'

    def finish(self, exit_code):
        return self.emit('summary', data={'exit_code': exit_code})


def parse_line(line):
    event = json.loads(line)
    if not isinstance(event, dict) or not ENVELOPE <= event.keys():
        raise ValueError('ENVELOPE_INVALID')
    if not re.fullmatch(r'1\.\d+', str(event['protocol_version'])):
        raise ValueError('PROTOCOL_INCOMPATIBLE')
    if event['type'] not in EVENTS:
        return None
    return event

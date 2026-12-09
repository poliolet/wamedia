import json
import re
import unittest

import support
from wamedia_spike.protocol import EventStream, parse_line
from wamedia_spike.outcomes import EXIT_CODES, INVENTORY, INTEGRITY


class ProtocolTests(unittest.TestCase):
    def test_contract(self):
        expected = {0: 'success', 1: 'internal_error', 2: 'invalid_configuration',
                    3: 'action_required', 4: 'unsupported', 5: 'unsafe',
                    6: 'integrity_failure', 7: 'resource_or_io_failure',
                    8: 'dependency_unavailable', 9: 'partial', 130: 'cancelled'}
        self.assertEqual(EXIT_CODES, expected)
        self.assertEqual(len(INVENTORY), 9)
        self.assertEqual(len(INTEGRITY), 5)
        envelope = {'protocol_version', 'run_id', 'seq', 'emitted_at', 'type',
                    'phase', 'level', 'code', 'message_key', 'message', 'data'}
        traps = ['/Users/synthetic/private.png', '+1-202-555-0199',
                 'SYNTHETIC_CAPTION_TRAP', 'SYNTHETIC_SECRET_TRAP']
        for exit_code in expected:
            with self.subTest(exit_code=exit_code):
                stream = EventStream()
                events = [json.loads(stream.emit('run_started'))]
                for trap in traps:
                    with self.assertRaises(ValueError):
                        stream.emit('progress', data={'caption': trap})
                for event in ('warning', 'error'):
                    with self.assertRaises(ValueError):
                        stream.emit(event)
                events.append(json.loads(stream.emit('warning', code='SYNTHETIC_WARNING')))
                events.append(json.loads(stream.finish(exit_code)))
                self.assertEqual([e['seq'] for e in events], [1, 2, 3])
                self.assertEqual(sum(e['type'] == 'summary' for e in events), 1)
                for event in events:
                    self.assertEqual(set(event), envelope)
                    self.assertRegex(event['emitted_at'], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')
                    self.assertEqual(parse_line(json.dumps(event)), event)
                for trap in traps:
                    self.assertNotIn(trap, json.dumps(events))
                with self.assertRaises(ValueError):
                    stream.finish(exit_code)
                with self.assertRaises(ValueError):
                    stream.emit('progress')
                future = dict(events[0], type='future_event')
                self.assertIsNone(parse_line(json.dumps(future)))
                with self.assertRaises(ValueError):
                    parse_line(json.dumps(dict(future, protocol_version='2.0')))
        stream = EventStream()
        for bad in ({'assets': True}, {'assets': -1}, {'exit_code': 999}, {'assets': 'trap'}):
            with self.assertRaises(ValueError):
                stream.emit('summary', data=bad)

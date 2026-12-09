"""Invented deterministic media and SQLite recipes; never accepts a backup."""
from contextlib import closing
from pathlib import Path
import plistlib
import sqlite3
import struct
import zlib

TRAPS = {'caption': 'SYNTHETIC_CAPTION_TRAP', 'message_text': 'SYNTHETIC_MESSAGE_TRAP',
         'phone': '+1-202-555-0199', 'secret': 'SYNTHETIC_SECRET_TRAP'}
SCHEMA = '''CREATE TABLE attachments (
    id TEXT PRIMARY KEY, domain TEXT, relative_path TEXT, kind TEXT,
    caption TEXT, message_text TEXT, phone TEXT)'''


def _png_chunk(tag, data):
    return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag+data))


def _jpeg_segment(marker, data):
    return b'\xff' + bytes([marker]) + struct.pack('>H', len(data)+2) + data


def media_bytes():
    chunk = _png_chunk
    png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 2, 0, 0, 0))
    png += chunk(b'IDAT', zlib.compress(b'\x00\x00\x00\x00')) + chunk(b'IEND', b'')
    segment = _jpeg_segment
    # Single gray pixel, quantization=1, DC difference=0 and AC EOB.
    jpeg = b'\xff\xd8' + segment(0xdb, b'\x00' + bytes([1])*64)
    jpeg += segment(0xc0, bytes.fromhex('080001000101011100'))
    table = bytes([1]) + bytes(15) + b'\x00'
    jpeg += segment(0xc4, b'\x00'+table+b'\x10'+table)
    jpeg += segment(0xda, bytes.fromhex('010100003f00')) + b'\x3f\xff\xd9'
    # GIF: one pixel, two-color table, LZW clear/index/end packed LSB first.
    gif = bytes.fromhex('47494638396101000100800000000000ffffff'
                        '2c00000000010001000002024401003b')
    return {'png': png, 'jpeg': jpeg, 'gif': gif,
            'video': b'\x00\x00\x00\x18ftypmp42SYNTHETIC_COPY_ONLY'}


def build(root):
    root = Path(root)
    root.mkdir(mode=0o700)  # Refuse reuse/overwrite of an existing destination.
    source = root/'source'
    source.mkdir(mode=0o700)
    media = media_bytes()
    payloads = {'aa/same.png': media['png'], 'bb/same.png': media['png'],
                'cc/same.png': media['jpeg'], 'tiny.gif': media['gif'],
                'extensionless': media['gif'], 'thumb.png': media['png'],
                'clip.mp4': media['video'], 'unsupported.bin': b'SYNTHETIC_UNSUPPORTED'}
    for name, data in payloads.items():
        path = source/name
        path.parent.mkdir(mode=0o700, exist_ok=True)
        path.write_bytes(data)
    (root/'synthetic-outside-source').write_bytes(b'SYNTHETIC_ESCAPE_TARGET')
    (source/'escape').symlink_to('../synthetic-outside-source')
    entries = [('occ_01', 'aa/same.png', 'original'),
               ('occ_02', 'bb/same.png', 'original'),
               ('occ_03', 'aa/same.png', 'original'),
               ('occ_04', 'missing.png', 'original'),
               ('occ_05', 'thumb.png', 'thumbnail'),
               ('occ_06', 'cc/same.png', 'original'),
               ('occ_07', 'extensionless', 'original'),
               ('occ_08', 'unsupported.bin', 'original'),
               ('occ_09', '../synthetic-outside-source', 'original'),
               ('occ_10', 'escape', 'original'),
               ('occ_11', 'tiny.gif', 'original'),
               ('occ_12', 'clip.mp4', 'original')]
    with closing(sqlite3.connect(source/'media.sqlite')) as db, db:
        db.execute(SCHEMA)
        db.executemany('INSERT INTO attachments VALUES (?,?,?,?,?,?,?)',
                       [(ident, 'AppDomain-synthetic.example', path, kind,
                         TRAPS['caption'], TRAPS['message_text'], TRAPS['phone'])
                        for ident, path, kind in entries])
    with closing(sqlite3.connect(source/'Manifest.db')) as db, db:
        db.execute('CREATE TABLE Files (fileID TEXT, domain TEXT, relativePath TEXT)')
        db.executemany('INSERT INTO Files VALUES (?,?,?)',
                       [(name, 'AppDomain-synthetic.example', name) for name in payloads])
    with closing(sqlite3.connect(root/'empty.sqlite')) as db, db:
        db.execute(SCHEMA)
    with closing(sqlite3.connect(root/'unsupported.sqlite')) as db, db:
        db.execute('CREATE TABLE unknown_schema (placeholder TEXT)')
    for name, data in [('Info.plist', {'Synthetic': True}),
                       ('Manifest.plist', {'IsEncrypted': False, 'Synthetic': True}),
                       ('Status.plist', {'SnapshotState': 'finished', 'Synthetic': True})]:
        (source/name).write_bytes(plistlib.dumps(data, fmt=plistlib.FMT_XML, sort_keys=True))
    return source

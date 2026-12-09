"""Private synthetic-only runner. No external source input or candidate imports on host."""
import base64
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import selectors
import signal
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT/'.tools/python/cpython-3.12.15-linux-x86_64-gnu'
PYTHON_HASH = '9b6fd06e487935c92477cb47cabbda8d814cda44823a5159eddf791178afe7d0'
WHEELS = (
    ('.tools/wheelhouse/iphone_backup_decrypt-0.9.0-py3-none-any.whl',
     '55b5adfafac757f58aa6444b83a4cc2c20cdd699c6ff1d2f4b549936a5dad92c'),
    ('evidence-private/acquisition-2026-10-04/pycryptodome-3.23.0-cp37-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl',
     'c8987bd3307a39bc03df5c8e0e3d8be0c4c3518b7f044b0f4c15d1aa78f52575'),
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def unpack_wheel(path, digest, target):
    raw = path.read_bytes()
    if sha(raw) != digest:
        raise ValueError('ARTIFACT_HASH')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        infos = z.infolist()
        names = [i.filename for i in infos]
        if len(names) != len(set(names)) or len(names) > 10000 or sum(i.file_size for i in infos) > 128*1024**2:
            raise ValueError('ARCHIVE_LIMIT')
        for i in infos:
            p = PurePosixPath(i.filename)
            mode = i.external_attr >> 16
            if (p.is_absolute() or '..' in p.parts or '\\' in i.filename or '\x00' in i.filename
                    or str(p) != i.filename.rstrip('/') or i.filename.endswith('.pth')
                    or (stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR)) or i.flag_bits & 1):
                raise ValueError('ARCHIVE_PATH')
        records = [n for n in names if n.endswith('.dist-info/RECORD')]
        if len(records) != 1:
            raise ValueError('RECORD_COUNT')
        rows = list(csv.reader(io.StringIO(z.read(records[0]).decode())))
        entries = {r[0]: r[1:] for r in rows}
        if len(entries) != len(rows) or set(entries) != {i.filename for i in infos if not i.is_dir()}:
            raise ValueError('RECORD_COVERAGE')
        for name, entry in entries.items():
            if name == records[0]:
                if entry != ['', '']:
                    raise ValueError('RECORD_SELF')
                continue
            data = z.read(name)
            hashed = 'sha256=' + base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip('=')
            if entry != [hashed, str(len(data))]:
                raise ValueError('RECORD_MISMATCH')
        # No changes until the entire archive validates. Fresh owned root only.
        for i in infos:
            if i.is_dir():
                continue
            out = target/i.filename
            out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with out.open('xb') as f:
                f.write(z.read(i.filename))


def verify_output(original, encoded):
    actual = base64.b64decode(encoded, validate=True)
    if actual != original or sha(actual) != sha(original):
        raise ValueError('OUTPUT_MISMATCH')
    return len(actual)


def original_png():
    def chunk(tag, data):
        return struct.pack('>I', len(data))+tag+data+struct.pack('>I', zlib.crc32(tag+data))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(b'\x00\x00\x00\x00')) + chunk(b'IEND', b''))


def snapshot(root):
    return {str(p.relative_to(root)): (p.stat().st_size, p.stat().st_mtime_ns,
             stat.S_IMODE(p.stat().st_mode), sha(p.read_bytes()))
            for p in sorted(root.rglob('*')) if p.is_file()}


def limited_process(command):
    """Bound aggregate diagnostics, wall time and process-tree lifetime."""
    proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, close_fds=True, start_new_session=True,
                            env={'PATH': '/usr/bin:/bin', 'LANG': 'C'})
    output = {proc.stdout: bytearray(), proc.stderr: bytearray()}
    sel = selectors.DefaultSelector()
    for f in output:
        sel.register(f, selectors.EVENT_READ)
    started = time.monotonic()
    try:
        while sel.get_map():
            if time.monotonic()-started > 180:
                raise RuntimeError('WALL_TIMEOUT')
            for key, _ in sel.select(timeout=0.2):
                data = os.read(key.fd, 65536)
                if not data:
                    sel.unregister(key.fileobj)
                else:
                    output[key.fileobj].extend(data)
                    if sum(map(len, output.values())) > 2*1024**2:
                        raise RuntimeError('LOG_LIMIT')
        returncode = proc.wait(timeout=3)
        stdout, stderr = bytes(output[proc.stdout]), bytes(output[proc.stderr])
        if returncode or stderr:
            safe = ''
            try:
                detail = json.loads(stderr)
                if detail.get('error_class') in ('AssertionError', 'ValueError', 'OSError', 'FileNotFoundError',
                        'PermissionError', 'ImportError', 'ModuleNotFoundError', 'AttributeError', 'RuntimeError'):
                    safe = '_' + detail['error_class']
                    if type(detail.get('source_line')) is int and 0 < detail['source_line'] < 100000:
                        safe += '_line_' + str(detail['source_line'])
            except (ValueError, AttributeError, TypeError):
                pass
            raise RuntimeError('CHILD_FAILED_' + str(returncode) + safe)
        return json.loads(stdout), round(time.monotonic()-started, 3)
    finally:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait(timeout=5)
        sel.close()
        proc.stdout.close()
        proc.stderr.close()


def run_phase(phase, job, source, port):
    command = ['/usr/bin/prlimit', '--as=536870912', '--cpu=120', '--fsize=16777216',
               '--nofile=64', '--core=0', '--', '/usr/bin/bwrap', '--unshare-all',
               '--unshare-user', '--disable-userns', '--die-with-parent', '--new-session', '--clearenv',
               '--cap-drop', 'ALL', '--ro-bind', '/usr', '/usr', '--symlink', 'usr/lib', '/lib',
               '--symlink', 'usr/lib64', '/lib64', '--ro-bind', str(RUNTIME), '/runtime',
               '--ro-bind', str(job/'deps'), '/deps', '--ro-bind', str(job/'probe'), '/probe',
               '--ro-bind', str(job/'oracle'), '/oracle', '--ro-bind', str(source), '/source',
               '--proc', '/proc', '--dev', '/dev', '--size', '67108864', '--tmpfs', '/work',
               '--remount-ro', '/', '--chdir', '/work',
               '--setenv', 'WAMEDIA_SYNTHETIC_SANDBOX', '1',
               '--setenv', 'WAMEDIA_HOST_NETNS', os.readlink('/proc/self/ns/net'),
               '--setenv', 'WAMEDIA_OUTSIDE_MARKER', str(job/'host-marker'),
               '--setenv', 'WAMEDIA_CONTROL_PORT', str(port),
               '/runtime/bin/python3.12', '-I', '-S', '/probe/minimal_probe.py', phase]
    return limited_process(command)


def main(discovery=False):
    os.umask(0o077)
    label = 'discovery-probe' if discovery else 'minimal-probe'
    success = 'synthetic_discovery_verified' if discovery else 'synthetic_extraction_verified'
    report = {'date_utc': datetime.now(timezone.utc).isoformat(), 'result': 'not_run',
              'data': 'invented_only', 'platform': 'Linux x86_64', 'python': '3.12.15',
              'iphone_backup_decrypt': '0.9.0', 'pycryptodome': '3.23.0',
              'wheel_hashes': [h for _, h in WHEELS], 'phases': {}}
    stage = 'artifact_validation'
    job_path = None
    verified_payload = None
    try:
        if sha((RUNTIME/'bin/python3.12').read_bytes()) != PYTHON_HASH:
            raise ValueError('PYTHON_HASH')
        temp_parent = ROOT/'.agent-runtime/tmp'
        temp_parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.TemporaryDirectory(prefix=label+'-', dir=temp_parent) as folder:
            job = Path(folder)
            job_path = job
            for sub in ('oracle', 'probe', 'empty-source'):
                (job/sub).mkdir(mode=0o700)
            (job/'host-marker').write_bytes(b'INVENTED_OUTSIDE_MARKER')
            original = original_png()
            (job/'oracle/original.png').write_bytes(original)
            for script in ('minimal_probe.py', 'discovery_probe.py'):
                (job/'probe'/script).write_bytes((ROOT/'tools'/script).read_bytes())
            for path, digest in WHEELS:
                unpack_wheel(ROOT/path, digest, job/'deps')
            with socket.socket() as server:
                server.bind(('127.0.0.1', 0))
                server.listen(8)
                port = server.getsockname()[1]
                with socket.create_connection(('127.0.0.1', port), timeout=1):
                    peer, _ = server.accept()
                    peer.close()
                stage = 'generate-discovery' if discovery else 'generate'
                generated, elapsed = run_phase(stage, job, job/'empty-source', port)
                assert generated['phase'] == stage and all(generated['controls'].values())
                report['phases'][stage] = {'status': 'pass', 'seconds': elapsed,
                                           'controls': generated['controls'], 'kdf': generated['kdf']}
                source = job/'source'
                source.mkdir(mode=0o700)
                files = generated['fixture']
                paths = ('ChatStorage.sqlite', 'Message/Media/probe-present.png') if discovery else ('Message/Media/synthetic.png',)
                fids = [hashlib.sha1(('AppDomainGroup-group.net.whatsapp.WhatsApp.shared-'+p).encode()).hexdigest() for p in paths]
                assert set(files) == {'Manifest.plist', 'Manifest.db'} | {fid[:2]+'/'+fid for fid in fids}
                total = 0
                for name, encoded in files.items():
                    data = base64.b64decode(encoded, validate=True)
                    total += len(data)
                    assert total < 1024**2
                    dest = source/name
                    dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                    dest.write_bytes(data)
                baseline = snapshot(source)
                report['fixture_bytes'] = total
                for stage in (('discovery' if discovery else 'correct-password'), 'wrong-password'):
                    outcome, elapsed = run_phase(stage, job, source, port)
                    assert outcome['phase'] == stage and all(outcome['controls'].values())
                    assert outcome['temporary_cleanup_verified']
                    assert snapshot(source) == baseline
                    if stage == 'discovery':
                        records = outcome['records']
                        assert len(records) == 2 and outcome['partial'] and outcome['column_allowlist_enforced']
                        assert outcome['schema_model'] == 'exporter-9537b4c-minimal-invented-v1'
                        assert [{k:v for k,v in r.items() if k != 'output'} for r in records] == [
                            {'attachment_id':1, 'message_id':1, 'chat_id':1, 'status':'available', 'integrity':'hash_verified'},
                            {'attachment_id':2, 'message_id':2, 'chat_id':1, 'status':'missing', 'integrity':'not_checked'}]
                        assert 'output' not in records[1]
                        report['verified_bytes'] = verify_output(original, records[0]['output'])
                        verified_payload = base64.b64decode(records[0]['output'], validate=True)
                        report['discovery'] = {'candidates':2, 'extracted':1, 'missing':1, 'operation_status':'partial',
                            'schema_model':outcome['schema_model'], 'column_allowlist_enforced':True,
                            'records':[{k:v for k,v in r.items() if k != 'output'} for r in records]}
                    elif stage == 'correct-password':
                        size = verify_output(original, outcome['output'])
                        assert outcome['reread_verified'] and outcome['unique_match']
                        report['verified_bytes'] = size
                        verified_payload = base64.b64decode(outcome['output'], validate=True)
                    else:
                        assert outcome['authentication_rejected'] and outcome['output_absent']
                    report['phases'][stage] = {'status': 'pass', 'seconds': elapsed,
                        'controls': outcome['controls'], 'source_unchanged': True,
                        'temporary_cleanup_verified': True}
            report['result'] = success
        if report['result'] == success:
            retained = ROOT/'fixtures/generated'/(label+'-2026-11-14.png')
            retained.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            if retained.exists():
                assert retained.read_bytes() == verified_payload
            else:
                with retained.open('xb') as f:
                    f.write(verified_payload)
            report['synthetic_png_retained'] = True
    except Exception as e:
        report.update(result='blocked', blocked_phase=stage, error_class=type(e).__name__)
        if isinstance(e, RuntimeError) and str(e).startswith(('CHILD_FAILED_', 'WALL_TIMEOUT', 'LOG_LIMIT')):
            report['error_code'] = str(e)
    finally:
        report['owned_job_removed'] = job_path is not None and not job_path.exists()
        if not report['owned_job_removed']:
            report['result'] = 'blocked'
        report['limitations'] = ['synthetic_vector_only', 'no_iphone_or_whatsapp_compatibility_claim',
                                  'shared_crypto_primitives', 'accepted_native_wheel_provenance_gap',
                                  'shared_host_kernel', 'no_personal_data', 'no_publication']
        (ROOT/'reports').mkdir(exist_ok=True)
        target = ROOT/'reports'/(label+'-2026-11-14.json')
        target.write_text(json.dumps(report, indent=2, sort_keys=True)+'\n')
        print(json.dumps(report, sort_keys=True))
    return 0 if report['result'] == success else 1


if __name__ == '__main__':
    if sys.argv[1:] not in ([], ['discovery']):
        raise SystemExit('Only the invented discovery experiment is an optional argument.')
    raise SystemExit(main(discovery=sys.argv[1:] == ['discovery']))

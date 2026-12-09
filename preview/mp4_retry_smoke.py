"""Native RETRY regression: invented encrypted media, no personal sources."""
import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import plistlib
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
RUNTIME=Path(sys.argv[1]).resolve() if len(sys.argv)==2 else ROOT
sys.path.insert(0,str(ROOT/'preview'))
from confinement import spawn,profile
from launcher import event,send
from batch_launcher import lock_archive,cleanup_scratch


def main():
    os.umask(0o077)
    spec=importlib.util.spec_from_file_location('fixture',ROOT/'tools/run_minimal_probe.py')
    fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
    with tempfile.TemporaryDirectory(prefix='wamedia-retry-smoke-',dir='/private/tmp') as d,socket.socket() as server:
        base=Path(d);source=base/'source';source.mkdir();gen=base/'gen';gen.mkdir()
        (gen/'oracle').mkdir();original=fixture.original_png();(gen/'oracle/original.png').write_bytes(original)
        guard=base/'guard';guard.mkdir();(guard/'read-marker').write_bytes(b'INVENTED_READ_ONLY')
        outside=base/'outside';outside.write_bytes(b'INVENTED_PRIVATE_CONTROL')
        server.bind(('127.0.0.1',0));server.listen(8)
        password=(bytes(range(33,65))+b'fixture').decode()
        def config(work):return dict(source=str(source),work=str(work),guard=str(guard),outside=str(outside),port=server.getsockname()[1],password=password,wal=True,scenario='retry-mp4')
        p=spawn(source,gen,guard,[str(ROOT/'preview/fixture_worker.py')])
        output,err=p.communicate(json.dumps(config(gen)).encode()+b'\n',timeout=60)
        assert p.returncode==0 and not err,(p.returncode,err)
        for rel,data in json.loads(output)['fixture'].items():
            path=source/rel;path.parent.mkdir(exist_ok=True);path.write_bytes(base64.b64decode(data))
        (source/'Status.plist').write_bytes(plistlib.dumps({'SnapshotState':'finished'}))
        (source/'Info.plist').write_bytes(plistlib.dumps({'Synthetic':True}))
        source_before=fixture.snapshot(source)
        archive=base/'archive';archive.mkdir();(archive/'.batch-v1').write_bytes(b'wamedia-batch-v1\n')
        # Reproduce the earlier major-only decision in a disposable worker.
        # This script is test-only and is never installed in the app.
        legacy=guard/'legacy-worker.py'
        legacy.write_text('import sys\nsys.path.insert(0,'+repr(str(RUNTIME/'preview'))+')\nimport batch,batch_worker\n'
                          'current=batch.media_kind\n'
                          'def major_only(data):\n'
                          ' if data[4:8]==b"ftyp" and data[8:12] not in (b"isom",b"iso2",b"mp41",b"mp42",b"avc1",b"M4V "):return None\n'
                          ' return current(data[:32])\n'
                          'batch.media_kind=major_only\nraise SystemExit(batch_worker.main())\n')
        def run(limit=0,retry=False,entry=RUNTIME/'preview/batch_worker.py'):
            fd=lock_archive(archive);cleanup_scratch(archive)
            policy=profile(source,archive,guard,code=RUNTIME,deps=RUNTIME/'.tools/macos-deps')
            p=subprocess.Popen(['/usr/bin/sandbox-exec','-p',policy,sys.executable,'-I','-S',str(entry)],
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True,pass_fds=(fd,),
                env={'PATH':'/usr/bin:/bin','LANG':'en_US.UTF-8','TMPDIR':str(archive/'tmp')})
            cfg=config(archive);cfg['lock_fd']=fd;events=[]
            try:
                send(p,cfg)
                while True:
                    e=event(p,120);events.append(e)
                    if e['type']=='action_required':
                        send(p,dict(operation='plan',limit=limit,retry_failed=retry) if e['code']=='CHOOSE_BATCH' else dict(operation='export'))
                    if e['type']=='summary':
                        assert p.wait(timeout=10)==e['data']['exit_code'];break
                assert password not in json.dumps(events) and str(source) not in json.dumps(events)
                return events[-1]['data']
            finally:
                if p.poll() is None:os.killpg(p.pid,signal.SIGKILL);p.wait()
                for stream in (p.stdin,p.stdout,p.stderr):stream.close()
                cleanup_scratch(archive);os.close(fd)
        first=run(limit=1)
        assert first['verified']==1 and first['pending']==1,first
        png=next((archive/'exports').rglob('*.png'));before=(png.stat().st_ino,png.stat().st_mtime_ns,png.read_bytes())
        assert before[-1]==original
        rejected=run(entry=legacy)
        assert rejected['verified']==1 and rejected['failed']==1 and rejected['pending']==0,rejected
        with sqlite3.connect(archive/'catalog.sqlite') as db:
            assert db.execute("SELECT failure_code FROM archive_entries WHERE phase='failed'").fetchall()==[('UNSUPPORTED_MEDIA_CONTENT',)]
            original_verification=db.execute('SELECT * FROM copy_verifications').fetchall()
        result=run(retry=True)
        assert result['verified']==2 and result['failed']==0 and result['pending']==0,result
        assert (png.stat().st_ino,png.stat().st_mtime_ns,png.read_bytes())==before
        video=next((archive/'exports').rglob('*.mp4'));data=video.read_bytes()
        expected_body=b'X001'+bytes(4)+b'X002'*8+b'isommp42'
        assert data==(len(expected_body)+8).to_bytes(4,'big')+b'ftyp'+expected_body+b'INVENTED_VIDEO_PAYLOAD'
        with sqlite3.connect(archive/'catalog.sqlite') as db:
            assert db.execute('PRAGMA integrity_check').fetchone()==('ok',)
            assert not db.execute('PRAGMA foreign_key_check').fetchall()
            assert original_verification[0] in db.execute('SELECT * FROM copy_verifications').fetchall()
            assert db.execute('SELECT sha256,size_bytes FROM assets WHERE media_type=?',('mp4',)).fetchone()==(hashlib.sha256(data).hexdigest(),len(data))
        assert fixture.snapshot(source)==source_before and not (archive/'tmp').exists()
        print(json.dumps(dict(synthetic_retry='pass',existing_export_unchanged=True,mp4_bytes_and_catalog_verified=True,source_unchanged=True,scratch_removed=True)))


if __name__=='__main__':main()

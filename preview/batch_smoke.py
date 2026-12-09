"""Native encrypted synthetic batch/resume tests; never reads personal backups."""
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
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'preview'))
from confinement import spawn
from launcher import event,send
from batch_launcher import lock_archive,cleanup_scratch

def main(scenario='large-chat'):
    if scenario not in ('large-chat','unsafe-paths'):raise ValueError('UNKNOWN_SYNTHETIC_SCENARIO')
    os.umask(0o077);started=time.monotonic();observed={}
    spec=importlib.util.spec_from_file_location('old',ROOT/'tools/run_minimal_probe.py')
    old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
    with tempfile.TemporaryDirectory(prefix='wamedia-batch-smoke-',dir='/private/tmp') as folder,socket.socket() as server:
        base=Path(folder);source=base/'source';source.mkdir();gen=base/'generate';gen.mkdir()
        guard=base/'guard';guard.mkdir();(guard/'read-marker').write_bytes(b'INVENTED_READ_ONLY')
        outside=base/'outside';outside.write_bytes(b'INVENTED_PRIVATE_CONTROL')
        (gen/'oracle').mkdir();original=old.original_png();(gen/'oracle/original.png').write_bytes(original)
        server.bind(('127.0.0.1',0));server.listen(32)
        with socket.create_connection(server.getsockname(),timeout=1):peer,_=server.accept();peer.close()
        password=(bytes(range(33,65))+b'fixture').decode()
        def config(work,secret=password):return dict(source=str(source),work=str(work),guard=str(guard),outside=str(outside),port=server.getsockname()[1],password=secret,wal=True,scenario=scenario)
        p=spawn(source,gen,guard,[str(ROOT/'preview/fixture_worker.py')])
        output,stderr=p.communicate(json.dumps(config(gen)).encode()+b'\n',timeout=180)
        assert p.returncode==0 and not stderr
        for relative,encoded in json.loads(output)['fixture'].items():
            path=source/relative;path.parent.mkdir(exist_ok=True);path.write_bytes(base64.b64decode(encoded))
        (source/'Status.plist').write_bytes(plistlib.dumps({'SnapshotState':'finished'}))
        (source/'Info.plist').write_bytes(plistlib.dumps({'Synthetic':True}))
        baseline=old.snapshot(source)
        def new_job(name):
            job=base/name;job.mkdir();(job/'.batch-v1').write_bytes(b'wamedia-batch-v1\n');return job
        def run(job,limit=0,secret=password,kill=False,cancel=False):
            fd=lock_archive(job);cleanup_scratch(job)
            p=spawn(source,job,guard,[str(ROOT/'preview/batch_worker.py')],pass_fds=(fd,))
            cfg=config(job,secret);cfg['lock_fd']=fd;send(p,cfg);events=[]
            try:
                while True:
                    e=event(p,180);events.append(e)
                    if e['type']=='action_required':
                        if e['code']=='CHOOSE_BATCH':send(p,{'operation':'cancel'} if cancel else {'operation':'plan','limit':limit})
                        else:send(p,{'operation':'export'})
                    if kill and e['type']=='progress' and e['data'].get('stage')=='export' and e['data'].get('verified',0)>=1:
                        os.killpg(p.pid,signal.SIGKILL);p.wait(timeout=10);break
                    if e['type']=='summary':p.wait(timeout=10);break
                assert [x['seq'] for x in events]==list(range(1,len(events)+1))
                rendered=json.dumps(events)
                assert str(source) not in rendered and password not in rendered and 'INVENTED_PRIVATE' not in rendered
                return p.returncode,events
            finally:
                if p.poll() is None:os.killpg(p.pid,signal.SIGKILL);p.wait()
                for stream in (p.stdin,p.stdout,p.stderr):stream.close()
                cleanup_scratch(job);os.close(fd)
        def summary(events):return events[-1]['data']
        def error(events):return next(e['code'] for e in events if e['type']=='error')

        job=new_job('batch-test')
        code,events=run(job,limit=1)
        data=summary(events)
        assert code==0 and data['total']==10005 and data['verified']==1 and data['pending']==1 and data['state']=='paused',(code,events[-3:])
        files=list((job/'exports').rglob('*.png'));assert len(files)==1 and files[0].read_bytes()==original
        before=files[0].stat().st_mtime_ns
        observed['complete_inventory_first_batch']='pass'

        code,events=run(job,secret='WRONG_INVENTED')
        assert code==5 and error(events)=='KEY_UNLOCK_FAILED'
        assert files[0].stat().st_mtime_ns==before
        observed['wrong_password_preserves_archive']='pass'

        code,events=run(job,cancel=True)
        assert code==130 and summary(events)['pending']==1
        observed['pause_preserves_inventory']='pass'

        code,events=run(job)
        data=summary(events)
        assert code==6 and data['state']=='partial' and data['verified']==2 and data['pending']==0 and data['skipped']==10003,(code,events[-3:])
        assert data['unique_assets']==1 and files[0].read_bytes()==original and files[0].stat().st_mtime_ns==before
        with sqlite3.connect(job/'catalog.sqlite') as c:
            assert c.execute('SELECT count(*) FROM occurrences').fetchone()[0]==10005
            assert c.execute('SELECT count(*) FROM copy_verifications').fetchone()[0]==1
            assert c.execute("SELECT value FROM archive_meta WHERE key='inventory_complete'").fetchone()[0]=='1'
            assert c.execute('SELECT version FROM schema_migrations ORDER BY version').fetchall()==[(1,),(2,),(3,)]
        observed['resume_deduplicates_and_reports_missing']='pass'
        if scenario=='unsafe-paths':
            assert data['outcomes']=={'available':2,'missing':9998,'unsafe_path':5}
            with sqlite3.connect(job/'catalog.sqlite') as c:
                assert c.execute("SELECT relative_path,phase,failure_code FROM archive_entries WHERE failure_code='UNSAFE_MEDIA_PATH'").fetchall()==[(None,'skipped','UNSAFE_MEDIA_PATH')]*5
            observed['unsafe_references_excluded_without_resolution_or_export']='pass'

        files[0].write_bytes(b'X'*len(original))
        code,events=run(job)
        assert code==6 and error(events)=='ARCHIVE_VERIFICATION_FAILED'
        files[0].write_bytes(original)
        observed['altered_export_rejected']='pass'

        info_stat=(source/'Info.plist').stat()
        info=(source/'Info.plist').read_bytes();(source/'Info.plist').write_bytes(plistlib.dumps({'Synthetic':True,'Changed':True}))
        code,events=run(job)
        assert code==6 and error(events)=='RESUME_SOURCE_MISMATCH'
        (source/'Info.plist').write_bytes(info)
        os.utime(source/'Info.plist',ns=(info_stat.st_atime_ns,info_stat.st_mtime_ns))
        observed['different_source_rejected']='pass'

        crash=new_job('batch-crash')
        code,events=run(crash,kill=True)
        assert code==-signal.SIGKILL
        code,events=run(crash)
        assert code==6 and summary(events)['verified']==2 and summary(events)['unique_assets']==1
        assert len(list((crash/'exports').rglob('*.png')))==1
        observed['killed_worker_resumes_without_duplicates']='pass'
        for name,sig in (('hangup',signal.SIGHUP),('termination',signal.SIGTERM)):
            child=subprocess.Popen([sys.executable,'-I','-S',str(ROOT/'preview/batch_signal_fixture.py'),str(base),name],
                stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
            try:
                deadline=time.monotonic()+60
                while not (base/name/'ready').exists() and child.poll() is None and time.monotonic()<deadline:time.sleep(0.1)
                assert (base/name/'ready').exists(),'BATCH_SIGNAL_NOT_READY'
                worker_pid=int((base/name/'worker-pid').read_text())
                child.send_signal(sig);stdout,stderr=child.communicate(timeout=15)
                assert child.returncode==130 and not stderr,(child.returncode,stderr)
                jobs=base/name/'Library/Application Support/Wamedia Preview/Jobs'
                remaining=list(jobs.iterdir());assert len(remaining)==1
                kept=remaining[0]
                assert (kept/'catalog.sqlite').is_file() and not (kept/'tmp').exists()
                lease=lock_archive(kept);os.close(lease)
                try:os.kill(worker_pid,0)
                except ProcessLookupError:pass
                else:raise AssertionError('BATCH_WORKER_REMAINED')
                observed['launcher_'+name+'_retains_catalog_and_cleans_scratch']='pass'
            finally:
                if child.poll() is None:child.kill();child.wait()
                child.stdout.close();child.stderr.close()
        for mode,expected,verified in (('export-one',0,1),('resume-all',6,2)):
            child=subprocess.run([sys.executable,'-I','-S',str(ROOT/'preview/batch_signal_fixture.py'),str(base),'launcher-export',mode],
                capture_output=True,timeout=90)
            assert child.returncode==expected and not child.stderr,(child.returncode,child.stderr)
            jobs=base/'launcher-export/Library/Application Support/Wamedia Preview/Jobs'
            remaining=list(jobs.iterdir());assert len(remaining)==1
            with sqlite3.connect(remaining[0]/'catalog.sqlite') as c:
                assert c.execute("SELECT count(*) FROM archive_entries WHERE phase='verified'").fetchone()[0]==verified
            assert not (remaining[0]/'tmp').exists()
            observed['launcher_'+mode.replace('-','_')]='pass'
        assert old.snapshot(source)==baseline
        assert not (job/'tmp').exists() and not (crash/'tmp').exists()
    report=dict(result='native_batch_resume_synthetic_verified',cases=observed,data='invented_only',
                personal_backup_access='not_run',source_unchanged=True,owned_test_root_removed=not base.exists(),
                seconds=round(time.monotonic()-started,3))
    report['scenario']=scenario
    name='batch-unsafe-path-native-2026-11-15.json' if scenario=='unsafe-paths' else 'batch-resume-native-2026-11-15.json'
    (ROOT/'reports').mkdir(exist_ok=True)
    (ROOT/'reports'/name).write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report))

if __name__=='__main__':main(sys.argv[1] if len(sys.argv)==2 else 'large-chat')

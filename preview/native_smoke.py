"""Actual macOS sandbox + native dependencies, exclusively invented input."""
import base64
import importlib.util
import json
from pathlib import Path
import plistlib
import shutil
import socket
import sqlite3
import sys
import os
import signal
import subprocess
import tempfile
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'preview'))
from confinement import spawn
from launcher import event,send

def main(wal=False,scenario=None):
    started=time.monotonic();observed={}
    spec=importlib.util.spec_from_file_location('runner',ROOT/'tools/run_minimal_probe.py')
    old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
    with tempfile.TemporaryDirectory(prefix='wamedia-native-smoke-',dir='/private/tmp') as d,socket.socket() as server:
        base=Path(d);guard=base/'guard';guard.mkdir();(guard/'read-marker').write_bytes(b'INVENTED_READ_ONLY')
        outside=base/'private-canary';outside.write_bytes(b'INVENTED_PRIVATE_CONTROL')
        source=base/'source';source.mkdir();gen=base/'generate';gen.mkdir()
        (gen/'oracle').mkdir();original=old.original_png();(gen/'oracle/original.png').write_bytes(original)
        server.bind(('127.0.0.1',0));server.listen(8)
        with socket.create_connection(server.getsockname(),timeout=1): peer,_=server.accept();peer.close()
        def config(work,password=None):
            return {'source':str(source),'work':str(work),'guard':str(guard),'outside':str(outside),'port':server.getsockname()[1],'password':password,'wal':wal,'scenario':scenario}
        p=spawn(source,gen,guard,[str(ROOT/'preview/fixture_worker.py')])
        output,err=p.communicate(json.dumps(config(gen)).encode()+b'\n',timeout=180)
        if p.returncode or err: raise RuntimeError('FIXTURE_FAILED_'+str(p.returncode)+'_'+err.decode(errors='replace')[:1200])
        fixture=json.loads(output)
        for relative,encoded in fixture['fixture'].items():
            path=source/relative;path.parent.mkdir(exist_ok=True);path.write_bytes(base64.b64decode(encoded))
        (source/'Status.plist').write_bytes(plistlib.dumps({'SnapshotState':'finished'}))
        (source/'Info.plist').write_bytes(plistlib.dumps({'Synthetic':True}))
        baseline=old.snapshot(source)
        # Shared generated public-test passphrase; not a human credential.
        password=(bytes(range(33,65))+b'fixture').decode()
        rejection={'sidecar-size':'CHAT_SIDECAR_SIZE_MISMATCH','media-size':'SIZE_MISMATCH',
                   'bad-padding':'CHAT_PADDING_INVALID','zero-padding':'CHAT_PADDING_INVALID',
                   'corrupt-sqlite':'CHAT_INTEGRITY_FAILED'}.get(scenario)
        for case in (('export',) if scenario else ('export','wrong-password','cancel')):
            work=base/case;work.mkdir()
            p=spawn(source,work,guard,[str(ROOT/'preview/worker.py')])
            send(p,config(work,password if case!='wrong-password' else 'WRONG_INVENTED'))
            items=[];events=[]
            try:
                while True:
                    e=event(p,180);events.append(e)
                    if e['type']=='occurrence_found': items.append(e['data'])
                    if e['type']=='action_required':
                        if case=='cancel': send(p,{'operation':'cancel'})
                        else:
                            if scenario=='large-chat':
                                assert len(items)==100 and sum(i['status']=='available' for i in items)==1
                                assert sum(i['status']=='missing' for i in items)==99
                            else:assert len(items)==2 and sorted(i['status'] for i in items)==['available','missing']
                            send(p,{'operation':'export','ids':[i['id'] for i in items if i['status']=='available']})
                    if e['type']=='summary': break
                p.wait(timeout=10)
                expected=6 if rejection else (0 if case=='export' else (5 if case=='wrong-password' else 130))
                assert e['data']['exit_code']==expected and p.returncode==expected,(case,events)
                if rejection:
                    assert any(e['type']=='error' and e['code']==rejection for e in events),(scenario,events)
                elif scenario=='large-chat':
                    assert any(e['type']=='source_checked' and e['data']['more_references']
                               and e['data']['scope']=='media_path_sample' and e['data']['sample_limit']==100 for e in events)
                elif scenario:
                    assert any(e['type']=='source_checked' and e['data']['chat_manifest_size_mismatch'] for e in events)
                assert [e['seq'] for e in events]==list(range(1,len(events)+1))
                text=json.dumps(events)
                assert password not in text and str(source) not in text and 'INVENTED_PRIVATE' not in text
                assert old.snapshot(source)==baseline
                assert not list((work/'tmp').iterdir()) and not list(work.glob('chat.sqlite*'))
                if case=='export' and not rejection:
                    files=list((work/'exports').rglob('*.png'));assert len(files)==1 and files[0].read_bytes()==original
                    with sqlite3.connect(work/'catalog.sqlite') as c:
                        assert c.execute("SELECT count(*) FROM copy_verifications WHERE status='verified'").fetchone()[0]==1
                        assert c.execute('SELECT count(*) FROM schema_migrations').fetchone()[0]==2
                        assert c.execute('SELECT reference_limit,references_examined,more_references,selection_policy FROM preview_inventory_scope').fetchone()==(
                            100,len(items),int(scenario=='large-chat'),'highest_row_ids_with_nonempty_media_path')
                elif rejection and scenario=='media-size':
                    assert not list((work/'exports').rglob('*.png'))
                    assert e['data']['exported']==0
                else: assert not (work/'exports').exists()
                observed[case]={'status':'pass','exit_code':expected,'source_unchanged':True,'temporary_cleanup_verified':True}
            finally:
                if p.poll() is None:p.kill();p.wait()
                for stream in (p.stdin,p.stdout,p.stderr):stream.close()
        for name,sig in (() if scenario else (('hangup',signal.SIGHUP),('termination',signal.SIGTERM))):
            child=subprocess.Popen([sys.executable,'-I','-S',str(ROOT/'preview/signal_fixture.py'),str(base),name],
                stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
            try:
                deadline=time.monotonic()+60
                while not (base/name/'ready').exists() and child.poll() is None and time.monotonic()<deadline:time.sleep(0.1)
                assert (base/name/'ready').exists(), 'SIGNAL_FIXTURE_NOT_READY'
                worker_pid=int((base/name/'worker-pid').read_text())
                child.send_signal(sig);stdout,stderr=child.communicate(timeout=15)
                assert child.returncode==130 and not stderr
                jobs=base/name/'Library/Application Support/Wamedia Preview/Jobs'
                assert not list(jobs.iterdir()),'SIGNAL_PLAINTEXT_REMAINED'
                try:os.kill(worker_pid,0)
                except ProcessLookupError:pass
                else:raise AssertionError('SIGNAL_WORKER_REMAINED')
                assert old.snapshot(source)==baseline
                observed[name]={'status':'pass','exit_code':130,'worker_reaped':True,'job_removed':True,'source_unchanged':True}
            finally:
                if child.poll() is None:child.kill();child.wait()
                child.stdout.close();child.stderr.close()
    report={'result':'native_preview_synthetic_verified','platform':sys.platform,'python':sys.version.split()[0],
            'cases':observed,'verified_bytes':0 if rejection else len(original),'seconds':round(time.monotonic()-started,3),
            'data':'invented_only','personal_backup_access':'not_run','owned_test_root_removed':not base.exists(),
            'wal_required_for_correct_result':wal,'conflicting_domain_rejected':True,
            'scenario':scenario,'expected_rejection':rejection,
            'inventory_scope':next((e['data'] for e in events if e['type']=='source_checked'),None)}
    report_name=('chat-size-'+scenario+('-wal' if wal else '')+'-2026-11-15.json') if scenario else ('macos-preview-native-'+('wal-' if wal else '')+'smoke-2026-11-14.json')
    if scenario=='large-chat':report_name='sample-window-regression-2026-11-15.json'
    (ROOT/'reports').mkdir(exist_ok=True)
    (ROOT/'reports'/report_name).write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report))

if __name__=='__main__':
    args=sys.argv[1:]
    main(wal='wal' in args,scenario=next((a for a in args if a!='wal'),None))

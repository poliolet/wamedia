"""Exercise the bundled UI broker end to end with encrypted invented data only."""
import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import plistlib
import signal
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'preview'))
from confinement import profile
from launcher import event,send
from batch_launcher import lock_archive


def main(bundle):
    os.umask(0o077)
    subprocess.run(['/usr/bin/codesign','--verify','--deep','--strict',str(bundle)],check=True)
    resources=bundle/'Contents/Resources'
    runtime=resources/'runtime'
    config=json.loads((resources/'runtime-config.json').read_text())
    python=resources/config['python_relative'] if config.get('mode')=='bundled' else Path(config['python'])
    # The driver itself must use this interpreter so sandbox roots match it.
    assert Path(sys.executable).resolve()==python.resolve(),'Run smoke.py with the bundle interpreter'

    spec=importlib.util.spec_from_file_location('fixture_recipe',ROOT/'tools/run_minimal_probe.py')
    recipe=importlib.util.module_from_spec(spec);spec.loader.exec_module(recipe)
    with tempfile.TemporaryDirectory(prefix='wamedia-native-smoke-',dir='/private/tmp') as folder,socket.socket() as server:
        root=Path(folder);source=root/'source';source.mkdir();work=root/'generator';work.mkdir()
        guard=root/'guard';guard.mkdir();(guard/'read-marker').write_bytes(b'INVENTED_READ_ONLY')
        outside=root/'outside';outside.write_bytes(b'INVENTED_PRIVATE_CONTROL')
        (work/'oracle').mkdir();original=recipe.original_png();(work/'oracle/original.png').write_bytes(original)
        server.bind(('127.0.0.1',0));server.listen(4)
        password=(bytes(range(33,65))+b'fixture').decode()
        fixture=root/'fixture-code';(fixture/'preview').mkdir(parents=True);(fixture/'tools').mkdir()
        for name in ('fixture_worker.py','worker.py','core.py'):
            shutil.copyfile(ROOT/'preview'/name,fixture/'preview'/name)
        for name in ('minimal_probe.py','discovery_probe.py'):
            shutil.copyfile(ROOT/'tools'/name,fixture/'tools'/name)
        shutil.copytree(runtime/'.tools/macos-deps',fixture/'.tools/macos-deps')
        if config.get('mode')=='bundled':
            check='''from pathlib import Path
for candidate in ('/opt/homebrew/bin/python3','/usr/local/bin/python3','/usr/bin/python3'):
 try:Path(candidate).read_bytes()
 except (PermissionError,FileNotFoundError):pass
 else:raise AssertionError('EXTERNAL_WORKER_RUNTIME_ACCESSIBLE')
'''
            subprocess.run(['/usr/bin/sandbox-exec','-p',profile(source,work,guard,code=fixture,deps=fixture/'.tools/macos-deps'),str(python),'-B','-I','-S','-c',check],check=True,capture_output=True)
        generator=subprocess.Popen(['/usr/bin/sandbox-exec','-p',profile(source,work,guard,code=fixture,deps=fixture/'.tools/macos-deps'),
                                    str(python),'-B','-I','-S',str(fixture/'preview/fixture_worker.py')],
                                   stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                   env={'PATH':'/usr/bin:/bin','LANG':'en_US.UTF-8','TMPDIR':str(work/'tmp')})
        output,errors=generator.communicate(json.dumps(dict(source=str(source),work=str(work),guard=str(guard),outside=str(outside),port=server.getsockname()[1],password=password,wal=True,scenario='large-chat')).encode()+b'\n',timeout=180)
        assert generator.returncode==0 and not errors,(generator.returncode,errors)
        for name,encoded in json.loads(output)['fixture'].items():
            path=source/name;path.parent.mkdir(exist_ok=True);path.write_bytes(base64.b64decode(encoded))
        (source/'Status.plist').write_bytes(plistlib.dumps(dict(SnapshotState='finished')))
        (source/'Info.plist').write_bytes(plistlib.dumps(dict(Synthetic=True)))
        baseline=recipe.snapshot(source)
        storage=root/'storage';archive=None;observed=[]

        def start(command):
            p=subprocess.Popen([str(python),'-B','-I','-S',str(runtime/'preview/gui_bridge.py'),str(storage)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            send(p,command);return p

        def execute(command,limit=0,stop=None,retry=False):
            nonlocal archive
            p=start(command);events=[]
            try:
                while True:
                    e=event(p,180);events.append(e)
                    assert password not in json.dumps(e)
                    if e['type']=='archive_selected':archive=Path(e['data']['path'])
                    if e['type']=='action_required':
                        if e['code']=='CHOOSE_BATCH':
                            if stop=='signal':p.terminate()
                            elif stop=='eof':p.stdin.close()
                            elif stop=='invalid':send(p,dict(operation='export'))
                            else:send(p,dict(operation='plan',limit=limit,retry_failed=retry))
                        else:send(p,dict(operation='export'))
                    if e['type'] in ('summary','paused','error','archives','comparison_prepared','comparison_rendered','preservation_loaded','preservation_selected','preservation_review_saved','preservation_plan','preservation_saved','preservation_receipts','preservation_photos_ready'):
                        if e['type']=='error' and e.get('protocol_version'):continue
                        break
                p.wait(timeout=20)
                assert not p.stderr.read()
                return p.returncode,events
            finally:
                if p.poll() is None:p.terminate();p.wait(timeout=20)
                for stream in (p.stdin,p.stdout,p.stderr):stream.close()

        def extraction(**extra):return dict(operation='extract',source=str(source),password=password,**({'archive':str(archive)} if archive else {}),**extra)
        code,events=execute(dict(operation='list'));assert code==0 and events[-1]['data']['archives']==[]
        code,events=execute(extraction(),limit=1)
        assert code==0 and events[-1]['data'].get('verified')==1 and events[-1]['data']['pending']==1,events
        file=next((archive/'exports').rglob('*.png'));assert file.read_bytes()==original
        stat=file.stat();kept=(stat.st_ino,stat.st_mtime_ns,stat.st_size,hashlib.sha256(file.read_bytes()).digest())
        observed.append('native_broker_encrypted_inventory_plan_export')
        def preserved():
            stat=file.stat();assert kept==(stat.st_ino,stat.st_mtime_ns,stat.st_size,hashlib.sha256(file.read_bytes()).digest())
            assert not (archive/'tmp').exists()
            fd=lock_archive(archive);os.close(fd)
        for stop in ('signal','eof','invalid'):
            code,events=execute(extraction(),stop=stop)
            assert code==(1 if stop=='invalid' else 130),(code,events)
            preserved()
        observed.append('pause_close_protocol_guard_cleanup_and_lease')
        command=extraction();command['password']='WRONG_INVENTED'
        code,events=execute(command);assert any(e.get('code')=='KEY_UNLOCK_FAILED' for e in events)
        preserved();observed.append('wrong_password_preserves_verified')
        code,events=execute(extraction(),retry=True)
        assert code==0 and events[-1]['data']['exit_code']==6 and events[-1]['data']['verified']==2 and events[-1]['data']['pending']==0,events
        preserved();observed.append('resume_all_and_retry_deduplicate')
        # Invent a failed occurrence with an already verified exact asset.
        with sqlite3.connect(archive/'catalog.sqlite') as db:
            db.execute("UPDATE archive_entries SET phase='failed',failure_code='MEDIA_TYPE_MISMATCH' WHERE ref_id=(SELECT max(ref_id) FROM archive_entries WHERE phase='verified')")
        code,events=execute(extraction(),retry=True)
        assert code==0 and events[-1]['data']['verified']==2 and events[-1]['data']['failed']==0
        preserved();observed.append('retry_failed_preserves_existing_asset')
        code,events=execute(dict(operation='list'))
        assert code==0 and events[-1]['data']['archives'][0]['verified']==2
        catalog=(archive/'catalog.sqlite').read_bytes()
        code,events=execute(dict(operation='prepare_comparison',archive=str(archive)))
        assert code==0;comparison=Path(events[-1]['data']['path'])
        assert (archive/'catalog.sqlite').read_bytes()==catalog;preserved()
        item=json.loads((comparison/'input.json').read_text())['items'][0]
        (comparison/'result.json').write_text(json.dumps(dict(state='completed',matches={str(item['size'])+':'+item['sha256']:[dict(filename='invented.png',asset_id='INVENTED',resource_type=1)]})))
        code,events=execute(dict(operation='render_comparison',path=str(comparison)))
        assert code==0 and events[-1]['data']['exact_matches']==1
        observed.append('readonly_comparison_prepare_and_review')
        code,events=execute(dict(operation='preservation_load',archive=str(archive)))
        assert code==0 and events[-1]['data']['selected']==0
        relative=str(file.relative_to(archive/'exports'))
        code,events=execute(dict(operation='preservation_select',archive=str(archive),relative=relative,keep=True));assert code==0
        code,events=execute(dict(operation='preservation_load',archive=str(archive)));assert events[-1]['data']['selected']==1
        destination=root/'kept';destination.mkdir()
        code,events=execute(dict(operation='preservation_plan_folder',archive=str(archive),destination=str(destination)))
        assert code==0 and list(destination.iterdir())==[];plan=events[-1]['data']['id']
        code,events=execute(dict(operation='preservation_execute_folder',archive=str(archive),plan_id=plan,confirm=True))
        assert code==0 and events[-1]['data']['verified']==1
        assert (destination/'Wamedia'/file.name).read_bytes()==original
        code,events=execute(dict(operation='preservation_execute_folder',archive=str(archive),plan_id=plan,confirm=True))
        assert code==0 and events[-1]['data']['reused']==1
        code,events=execute(dict(operation='preservation_prepare_photos',archive=str(archive)));assert code==0
        code,events=execute(dict(operation='preservation_receipts',archive=str(archive)));assert code==0 and events[-1]['data']['receipts'][0]['verified']==1
        assert (archive/'catalog.sqlite').read_bytes()==catalog;preserved()
        observed.append('persistent_selection_confirmed_folder_copy_reuse_and_receipts')
        file.write_bytes(b'X'*len(original))
        code,events=execute(dict(operation='prepare_comparison',archive=str(archive)))
        assert code==1 and events[-1]['data']['code']=='OUTPUT_DIGEST'
        observed.append('altered_export_blocks_comparison')
        assert recipe.snapshot(source)==baseline
        subprocess.run(['/usr/bin/codesign','--verify','--deep','--strict',str(bundle)],check=True)
        observed.append('bundle_signature_preserved_after_runtime_use')
        print(json.dumps(dict(result='passed',checks=observed,personal_data_accessed=False)))


if __name__=='__main__':main(Path(sys.argv[1]).resolve())

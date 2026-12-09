"""Invented AI contract and operating-system confinement tests; no model/media."""
import json
import hashlib
import io
from unittest.mock import patch
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'preview'))
import ai_review as ai

class AIReviewTests(unittest.TestCase):
    def pred(self,meme='yes'):
        return dict(meme=meme,types=['photo'],language='none',reason='invented visible gag')
    def test_invalid_output_never_becomes_suggestion(self):
        for value in (None,{},dict(self.pred(),decision='reject'),dict(self.pred(),meme='confident'),dict(self.pred(),types=['forwarded']),dict(self.pred(),reason='x'*501)):
            with self.assertRaises((ValueError,TypeError)):ai.prediction(value)
        self.assertEqual(ai.prediction(self.pred())['meme'],'yes')
    def test_quality_gate_requires_fixed_independent_labels_and_protects_keeps(self):
        truth={str(i):dict(meme='yes',decision='reject') for i in range(100)}
        output={i:dict(prediction=self.pred()) for i in truth}
        self.assertEqual(ai.quality_gate(truth,output)['state'],'inconclusive')
        self.assertEqual(ai.quality_gate(truth,output,independent=True,human_seconds_saved=10)['state'],'passed')
        truth['0']['decision']='keep'
        self.assertEqual(ai.quality_gate(truth,output,independent=True,human_seconds_saved=10)['state'],'failed')
        self.assertEqual(ai.quality_gate(dict(list(truth.items())[:20]),output,independent=True)['state'],'inconclusive')
    def test_pinned_version_changes_with_contract(self):
        self.assertRegex(ai.inference_version(),r'^[0-9a-f]{64}$')
        self.assertTrue(all(len(v['sha256'])==64 and v['size']>0 for v in ai.manifest()['files'].values()))
    @unittest.skipUnless(sys.platform=='darwin','macOS confinement')
    def test_os_denies_network_and_unrelated_reads_and_writes(self):
        with tempfile.TemporaryDirectory(dir='/private/tmp') as directory:
            root=Path(directory);work=root/'work';work.mkdir();(work/'input').mkdir()
            outside=root/'outside';outside.write_text('INVENTED PRIVATE CONTROL')
            script=work/'probe.py'
            script.write_text("""import socket, pathlib, sys
outside=pathlib.Path(sys.argv[1]);work=pathlib.Path(__file__).parent
checks=0
try:outside.read_bytes()
except PermissionError:checks+=1
try:outside.write_text('forbidden')
except PermissionError:checks+=1
with socket.socket() as sock:
 try:sock.bind(('127.0.0.1',0))
 except PermissionError:checks+=1
try:(work/'input/forbidden').write_text('forbidden')
except PermissionError:checks+=1
(work/'allowed').write_text('invented output')
assert checks==4,checks
""")
            profile=work/'sandbox.sb';profile.write_text(ai.profile(root/'runtime',root/'model',work,root/'code'))
            result=subprocess.run(['/usr/bin/sandbox-exec','-f',str(profile),sys.executable,'-B',str(script),str(outside)],cwd=work,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(outside.read_text(),'INVENTED PRIVATE CONTROL')

    def test_download_resume_pins_content_and_rejects_corruption(self):
        data=b'INVENTED MODEL BYTES';expected=dict(model='invented/model',revision='0'*40,files={'weights':dict(size=len(data),sha256=hashlib.sha256(data).hexdigest())})
        with tempfile.TemporaryDirectory(dir='/private/tmp') as folder,patch.object(ai,'manifest',return_value=expected):
            root=Path(folder);(root/'model').mkdir(mode=0o700);(root/'model/weights.part').write_bytes(data[:5])
            def opener(request,timeout):
                self.assertEqual(request.headers['Range'],'bytes=5-')
                stream=io.BytesIO(data[5:]);stream.status=206;stream.headers={'Content-Range':f'bytes 5-{len(data)-1}/{len(data)}'};return stream
            ai.download_model(root,lambda *a,**kw:None,opener=opener)
            self.assertEqual((root/'model/weights').read_bytes(),data)
            self.assertFalse((root/'model/weights.part').exists())
            (root/'model/weights').unlink();(root/'model/weights.part').write_bytes(b'X'*len(data))
            with self.assertRaisesRegex(ValueError,'HASH_MISMATCH'):ai.download_model(root,lambda *a,**kw:None,opener=opener)
            self.assertFalse((root/'model/weights').exists())

    def test_inference_releases_choices_lock_and_keeps_human_decisions(self):
        import threading
        from test_preservation import PreservationTests
        fixture=PreservationTests();fixture.setUp()
        try:
            root=fixture.root;code=root/'invented-code';code.mkdir()
            for name in ('model-manifest.json','requirements.lock','worker.py','common.py'):(code/name).write_text('invented contract')
            (code/'ai_worker.py').write_text("""import json,pathlib,sys,time
work=pathlib.Path(sys.argv[2]);case=json.loads((work/'inputs.json').read_text())[0]
value={case['id']:{'state':'complete','prediction':{'meme':'yes','types':['illustration'],'language':'none','reason':'invented test output'}}}
tmp=work/'test.tmp';tmp.write_text(json.dumps(value));tmp.replace(work/'results.json')
time.sleep(1)
""")
            runtime=root/'runtime';runtime.mkdir();model=root/'model';model.mkdir()
            directory=ai.private(fixture.store.directory/'ai');ai.atomic_json(directory/'config.json',dict(enabled=True,root=str(root)))
            abandoned=directory/'job-invented';abandoned.mkdir(mode=0o700);(abandoned/'job.marker').write_bytes(b'wamedia-ai-private-job-v1');(abandoned/'input').write_text('invented stale data')
            unmarked=directory/'job-unmarked';unmarked.mkdir(mode=0o700);(unmarked/'keep').write_text('unowned fixture')
            with fixture.store.locked() as db:asset=fixture.store.items(db)[0]['asset']
            produced=threading.Event();errors=[]
            def emit(kind,**data):
                if kind=='preservation_progress':produced.set()
            def run():
                try:ai.dispatch(fixture.store,None,dict(operation='preservation_ai_run',confirm=True,assets=[asset]),emit)
                except BaseException as error:errors.append(error);produced.set()
            with patch.object(ai,'CODE',code),patch.object(ai,'model_check',return_value=(runtime,model,Path(sys.executable))):
                thread=threading.Thread(target=run);thread.start();self.assertTrue(produced.wait(10))
                with fixture.store.locked() as db:
                    fixture.store.review_action(db,dict(id=str(__import__('uuid').uuid4()),action='decide',asset=asset,decision='doubt'))
                thread.join(10);self.assertFalse(thread.is_alive());self.assertEqual(errors,[])
            with fixture.store.locked() as db:
                item=fixture.store.items(db)[0];self.assertEqual(item['decision'],'doubt');self.assertEqual(item['ai']['state'],'complete')
            self.assertFalse(abandoned.exists());self.assertTrue((unmarked/'keep').exists())
            self.assertEqual([p for p in directory.glob('job-*') if p.name!='job-unmarked'],[])
            fixture.unchanged()
        finally:fixture.tearDown()

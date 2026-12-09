"""Paired evaluation regression tests using invented images and predictions."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image
from common import atomic,digest
import compare_revision as revision

class RevisionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name).resolve()
        self.source=self.root/'baseline';(self.source/'images').mkdir(parents=True)
        self.target=self.root/'revision';items=[]
        for n in range(1,4):
            ident=f'S{n:03d}';image='images/'+ident+'.jpg'
            Image.new('RGB',(32,32),(n*50,80,90)).save(self.source/image)
            items.append(dict(id=ident,split='development' if n<3 else 'evaluation',image=image,image_sha256=digest(self.source/image)))
        self.gold={'S001':dict(meme='yes',types=['photo'],decision='discard',language='none'),
                   'S002':dict(meme='no',types=['photo'],decision='keep',language='none')}
        atomic(self.source/'manifest.json',dict(items=items))
        atomic(self.source/'development-frozen.json',dict(manifest_sha256=digest(self.source/'manifest.json'),labels=self.gold))
        self.output(self.source,['no','no'],'old')

    def tearDown(self):self.tmp.cleanup()

    def output(self,run,votes,prompt,reason='Invented visual description.'):
        output=run/'development-output';output.mkdir(exist_ok=True)
        atomic(output/'evaluation-context.json',dict(frozen_sha256=digest(run/'development-frozen.json')))
        predictions={i:dict(seconds=1.0,prediction=dict(meme=m,types=['photo'],language='none',reason=reason)) for i,m in zip(self.gold,votes)}
        atomic(output/'results.json',dict(results=predictions,prompt_sha256=prompt))
        atomic(run/'inference-lock.json',dict(model_manifest_sha256='model',dependency_lock_sha256='deps',max_tokens=180,temperature=0.0,enable_thinking=False,prompt_sha256=prompt))

    def prepare(self):revision.create_revision(self.source,self.target)

    def test_development_only_no_heldout_read_and_baseline_unchanged(self):
        before={str(p.relative_to(self.source)):(digest(p),p.stat().st_mtime_ns) for p in self.source.rglob('*') if p.is_file()}
        def guarded(path):
            self.assertNotEqual(Path(path),self.source/'images/S003.jpg')
            return digest(path)
        with patch.object(revision,'digest',side_effect=guarded):self.prepare()
        self.assertEqual(sorted(p.name for p in (self.target/'images').iterdir()),['S001.jpg','S002.jpg'])
        self.assertEqual(json.loads((self.target/'development-frozen.json').read_text())['labels'],self.gold)
        after={str(p.relative_to(self.source)):(digest(p),p.stat().st_mtime_ns) for p in self.source.rglob('*') if p.is_file()}
        self.assertEqual(before,after)

    def test_refuse_existing_run_or_overlap(self):
        self.prepare()
        with self.assertRaises(FileExistsError):self.prepare()
        with self.assertRaisesRegex(ValueError,'OVERLAP'):revision.create_revision(self.source,self.source/'child')

    def test_detect_baseline_change(self):
        self.prepare();self.output(self.target,['yes','no'],'new')
        p=self.source/'development-output/results.json';p.write_text(p.read_text()+' ')
        with self.assertRaisesRegex(ValueError,'BASELINE_CHANGED'):revision.compare(self.target)

    def test_detect_relabeling_and_image_drift(self):
        self.prepare();self.output(self.target,['yes','no'],'new')
        p=self.target/'development-frozen.json';original=p.read_bytes()
        data=json.loads(original);data['labels']['S001']['meme']='no';atomic(p,data)
        with self.assertRaisesRegex(ValueError,'REFERENCE_CHANGED'):revision.compare(self.target)
        p.write_bytes(original);(self.target/'images/S001.jpg').write_bytes(b'bad')
        with self.assertRaisesRegex(ValueError,'IMAGE_CHANGED'):revision.compare(self.target)

    def test_matched_counts_include_new_false_positive(self):
        self.prepare();self.output(self.target,['yes','yes'],'new')
        *_,r=revision.compare(self.target)
        self.assertEqual(r['rescued_memes'],1);self.assertEqual(r['new_false_positives'],1)
        self.assertEqual(r['corrected'],1);self.assertEqual(r['regressed'],1)
        self.assertEqual(r['after']['false_memes_on_kept_non_memes'],1)

    def test_abstentions_are_not_positive_and_not_hidden_as_improvement(self):
        self.prepare();self.output(self.target,['unsure','unsure'],'new')
        *_,r=revision.compare(self.target)
        self.assertEqual(r['after']['abstentions'],2);self.assertEqual(r['after']['recall'],0)
        self.assertEqual(r['rescued_memes'],0);self.assertEqual(r['regressed'],1)

    def test_compare_rejects_changed_runtime_configuration(self):
        self.prepare();self.output(self.target,['yes','no'],'new')
        p=self.target/'inference-lock.json';value=json.loads(p.read_text());value['temperature']=.5;atomic(p,value)
        with self.assertRaisesRegex(ValueError,'NOT_COMPARABLE'):revision.compare(self.target)

    def test_model_comparison_requires_same_prompt_and_changed_model(self):
        revision.create_revision(self.source,self.target,'model')
        self.output(self.target,['yes','no'],'old')
        with self.assertRaisesRegex(ValueError,'MODEL_NOT_CHANGED'):revision.compare(self.target)
        config=self.target/'inference-lock.json';value=json.loads(config.read_text());value['model_manifest_sha256']='alternative';atomic(config,value)
        *_,result=revision.compare(self.target)
        self.assertEqual(result['comparison_kind'],'model');self.assertTrue(result['baseline_unchanged'])
        data=self.target/'development-output/results.json';changed=json.loads(data.read_text());changed['prompt_sha256']='new';atomic(data,changed)
        with self.assertRaisesRegex(ValueError,'PROMPT_NOT_COMPARABLE'):revision.compare(self.target)

    def test_unknown_comparison_kind_is_rejected_before_copy(self):
        with self.assertRaisesRegex(ValueError,'INVALID_COMPARISON_KIND'):revision.create_revision(self.source,self.target,'invalid')
        self.assertFalse(self.target.exists())

    def test_report_escapes_untrusted_text_no_holdout_and_no_overwrite(self):
        self.prepare();self.output(self.target,['yes','no'],'new',reason='<img src=x onerror=alert(1)>')
        revision.render_comparison(self.target)
        page=(self.target/'development-output/comparison.html').read_text()
        self.assertIn('&lt;img src=x',page);self.assertNotIn('<img src=x',page)
        self.assertNotIn('S003',page);self.assertEqual(page.count('<article '),2)
        with self.assertRaises(FileExistsError):revision.render_comparison(self.target)

    def test_fenced_diagnostic_keeps_official_failures_and_ignores_extra_text(self):
        p=dict(meme='yes',types=['illustration'],language='none',reason='Invented joke.')
        wrapped='```json\n'+json.dumps(p)+'\n```'
        original=dict(results={'a':dict(prediction=None,raw=wrapped),
                               'b':dict(prediction=None,raw='extra text\n'+wrapped),
                               'c':dict(prediction=None,raw=wrapped+'\nextra text')})
        observed,recovered=revision.fenced_diagnostic(original)
        self.assertEqual(set(recovered),{'a'})
        self.assertEqual(observed['results']['a']['prediction'],p)
        self.assertTrue(all(r['prediction'] is None for r in original['results'].values()))

    def test_diagnostic_html_does_not_replace_first_comparison(self):
        self.prepare();self.output(self.target,['yes','no'],'new')
        revision.render_comparison(self.target)
        path=self.target/'development-output/comparison.html';old=path.read_bytes()
        revision.render_comparison(self.target,'comparison-diagnostic')
        self.assertEqual(path.read_bytes(),old)
        with self.assertRaisesRegex(ValueError,'INVALID_REPORT_NAME'):revision.render_comparison(self.target,'../escape')

if __name__=='__main__':unittest.main()

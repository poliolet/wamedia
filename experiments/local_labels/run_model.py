"""Guarded model entrypoint. Provision online first; all inference is sandboxed."""
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import shutil
import re
import signal
import subprocess
import time
from common import atomic, digest, label, metrics, read_manifest
from provision import MODEL, REVISION

def sb_string(path):
    # Sandbox syntax uses quoted strings. JSON escaping covers our path characters.
    return json.dumps(str(Path(path).resolve()))

def execute(root, run, split, smoke=False, profile="qwen"):
    if profile not in ("qwen","gemma3"):raise ValueError("INVALID_MODEL_PROFILE")
    os.umask(0o077)
    root=root.resolve();run=run.resolve()
    if not root.is_relative_to(Path.home()) or not run.is_relative_to(Path.home()):
        raise ValueError('PRIVATE_HOME_DIRECTORY_REQUIRED')
    truth={}
    if not smoke:
        manifest=read_manifest(run)
        frozen_path=run/(split+'-frozen.json')
        frozen=json.loads(frozen_path.read_text())
        if frozen['manifest_sha256']!=digest(run/'manifest.json'):
            raise ValueError('MANIFEST_CHANGED')
        selected=[i for i in manifest['items'] if i['split']==split]
        if not selected:raise ValueError('EMPTY_SPLIT')
        for item in selected:
            truth[item['id']]=label(frozen['labels'][item['id']])
            if digest(run/item['image'])!=item['image_sha256']:raise ValueError('INPUT_CHANGED')
    dependency_lock=Path(__file__).parent/'requirements-macos-arm64-py314.lock'
    for name,version in re.findall(r'^([A-Za-z0-9_.-]+)==([^\s\\]+)',dependency_lock.read_text(),re.M):
        if importlib.metadata.version(name)!=version:raise ValueError('RUNTIME_VERSION_CHANGED')
    model_base=root if profile=='qwen' else root/'models/gemma3'
    lock=json.loads((model_base/'model-lock.json').read_text())
    if profile=='qwen' and (lock['model'] != MODEL or lock['revision'] != REVISION):
        raise ValueError('UNEXPECTED_MODEL')
    from provision import FILES
    if profile=='qwen' and set(lock['files']) != FILES:raise ValueError('INCOMPLETE_MODEL_LOCK')
    expected=json.loads((Path(__file__).parent/('model-manifest.json' if profile=='qwen' else 'model-gemma3-manifest.json')).read_text())
    if lock!=expected:raise ValueError('MODEL_PROVENANCE_CHANGED')
    for name, info in lock['files'].items():
        path=model_base/'model'/name
        if path.parent != model_base/'model' or path.is_symlink() or digest(path)!=info['sha256']:
            raise ValueError('MODEL_HASH_MISMATCH')
    if not smoke:
        from worker import PROMPT
        inference=dict(model_manifest_sha256=digest(model_base/'model-lock.json'),
                       dependency_lock_sha256=digest(dependency_lock),
                       prompt_sha256=hashlib.sha256(PROMPT.encode()).hexdigest(),
                       max_tokens=180,temperature=0.0,enable_thinking=False,
                       worker_sha256=digest(Path(__file__).parent/'worker.py'))
        pinned=run/'inference-lock.json'
        if pinned.exists():
            if json.loads(pinned.read_text())!=inference:raise ValueError('INFERENCE_CONFIGURATION_CHANGED')
        else:atomic(pinned,inference)
    work=run/('smoke-output' if smoke else split+'-output')
    work.mkdir(mode=0o700, parents=True, exist_ok=False)
    (work/'tmp').mkdir();(work/'cache').mkdir();(work/'input').mkdir()
    if smoke:
        from PIL import Image, ImageDraw
        image=Image.new('RGB',(384,384),'white')
        ImageDraw.Draw(image).ellipse((80,80,304,304),fill='red')
        image.save(work/'input'/'control.png')
        cases=[dict(id='control',image='control.png',image_sha256=digest(work/'input'/'control.png'))]
    else:
        cases=[]
        for item in selected:
            source=run/item['image']
            if digest(source)!=item['image_sha256']:raise ValueError('INPUT_CHANGED')
            name=item['id']+'.jpg'
            shutil.copyfile(source,work/'input'/name)
            cases.append(dict(id=item['id'],image=name,image_sha256=item['image_sha256']))
        atomic(work/'evaluation-context.json',dict(frozen_sha256=digest(frozen_path),split=split))
    atomic(work/'input'/'inputs.json',cases)
    # Invented canaries prove that files outside the inference work directory
    # remain unreadable/unwritable. These contain no personal data.
    canary=run/'sandbox-canary.txt'
    if not canary.exists():canary.write_text('invented isolation control')
    # Inference cannot read home, archives, labels, or other pilot runs. It may
    # read only this staged input, pinned model/runtime and public program code.
    code=Path(__file__).resolve().parent
    profile='''(version 1)
(allow default)
(deny network*)
(deny file-read* (subpath %s))
(allow file-read-metadata)
(allow file-read* (subpath %s) (subpath %s) (subpath %s) (subpath %s))
(deny file-write*)
(allow file-write* (subpath %s) (literal "/dev/null"))
''' % tuple(sb_string(p) for p in (Path.home(),model_base/'model',root/'runtime',work,code,work))
    # Deny labels even if work is accidentally moved inside a readable location.
    profile+='(deny file-read* (literal %s))\n' % sb_string(work/'evaluation-context.json')
    profile+='(deny file-write* (subpath %s))\n' % sb_string(work/'input')
    (work/'sandbox.sb').write_text(profile)
    env={k:os.environ[k] for k in ('PATH','LANG','LC_CTYPE','__CF_USER_TEXT_ENCODING') if k in os.environ}
    env.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',
               DO_NOT_TRACK='1',TOKENIZERS_PARALLELISM='false',PYTHONDONTWRITEBYTECODE='1',PYTHONNOUSERSITE='1',
               TMPDIR=str(work/'tmp'),HF_HOME=str(work/'cache'),XDG_CACHE_HOME=str(work/'cache'),
               WAMEDIA_CANARY=str(canary))
    cmd=['/usr/bin/sandbox-exec','-f',str(work/'sandbox.sb'),str(root/'runtime/bin/python'),
         str(code/'worker.py'),str(model_base/'model'),str(work/'input/inputs.json'),str(work)]
    if smoke:cmd.append('--smoke')
    with (work/'worker.log').open('x') as log:
        process=subprocess.Popen(cmd,cwd=work,env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        start=time.monotonic()
        try:
            while process.poll() is None:
                memory=subprocess.run(['/bin/ps','-o','rss=','-p',str(process.pid)],capture_output=True,text=True).stdout.strip()
                if memory and int(memory)*1024>8*1024**3:raise RuntimeError('MEMORY_BUDGET')
                if time.monotonic()-start>(300 if smoke else 180*len(cases)+300):raise RuntimeError('TIME_BUDGET')
                time.sleep(1)
        except BaseException:
            os.killpg(process.pid,signal.SIGTERM)
            try:process.wait(timeout=5)
            except subprocess.TimeoutExpired:os.killpg(process.pid,signal.SIGKILL);process.wait()
            raise
    if process.returncode:raise RuntimeError('MODEL_WORKER_FAILED')
    if canary.read_text()!='invented isolation control':raise ValueError('ISOLATION_FAILED')
    result=json.loads((work/'results.json').read_text())
    if set(result['results'])!={i['id'] for i in cases}:raise ValueError('INCOMPLETE_MODEL_RESULTS')
    for item in cases:
        if digest(work/'input'/item['image'])!=item['image_sha256']:raise ValueError('INPUT_CHANGED')
    if smoke:
        if not result['results']['control']['visual_control_passed']:raise ValueError('VISUAL_CONTROL_FAILED')
        print(json.dumps(dict(smoke='passed',**{k:v for k,v in result.items() if k!='results'})))
    else:
        if result['prompt_sha256']!=inference['prompt_sha256']:raise ValueError('PROMPT_CHANGED')
        report=metrics(truth,result['results'])
        times=sorted(r['seconds'] for r in result['results'].values())
        report.update(median_seconds=__import__('statistics').median(times),p95_seconds=times[__import__('math').ceil(.95*len(times))-1],
                      peak_rss_bytes=result['peak_rss_bytes'],peak_metal_bytes=result['peak_metal_bytes'])
        atomic(work/'evaluation.json',report)
        print(json.dumps(dict(state='evaluation_saved',images=len(cases))))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('run',type=Path)
    p.add_argument('--split',choices=['development','evaluation'],default='development');p.add_argument('--smoke',action='store_true')
    p.add_argument('--profile',choices=['qwen','gemma3'],default='qwen')
    a=p.parse_args();execute(a.root,a.run,a.split,a.smoke,a.profile)

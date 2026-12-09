"""Explicit, bounded experimental labels. Never changes human choices or media."""
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import urllib.request
import signal
import subprocess
import tempfile
import time
from preservation import atomic_json, canonical, private, check_item, hashed, fail, now

CODE=Path(__file__).resolve().parent/'local_ai'
CATEGORIES={'photo','screenshot','document','advert','illustration','other'}

def prediction(value):
    if not isinstance(value,dict) or set(value)!={'meme','types','language','reason'}:fail('AI_INVALID_OUTPUT')
    if value['meme'] not in ('yes','no','unsure') or value['language'] not in ('ca','es','en','other','none','unsure'):fail('AI_INVALID_OUTPUT')
    if not isinstance(value['types'],list) or not value['types'] or any(t not in CATEGORIES for t in value['types']):fail('AI_INVALID_OUTPUT')
    if not isinstance(value['reason'],str) or len(value['reason'])>500:fail('AI_INVALID_OUTPUT')
    return value

def load(path,default):
    path=canonical(path)
    return json.loads(path.read_text()) if path.exists() else default

def profile(runtime,model,work,code):
    q=lambda p:json.dumps(str(p))
    reads=[Path('/System'),Path('/usr'),Path('/Library/Apple'),Path('/opt/homebrew'),runtime,model,work,code]
    ancestors={p for root in reads for p in root.parents}
    literals=' '.join('(literal '+q(p)+')' for p in sorted(ancestors))
    return '''(version 1)
(allow default)
(deny network*)
(deny file-read-data)
(allow file-read-metadata)
(allow file-read-data %s (literal "/dev/random") (literal "/dev/urandom") (literal "/dev/null"))
(deny file-write*)
(allow file-write* (subpath %s) (literal "/dev/null"))
(deny file-write* (subpath %s))
''' % (' '.join('(subpath '+q(p)+')' for p in reads)+' '+literals,q(work),q(work/'input'))

def manifest():return json.loads((CODE/'model-manifest.json').read_text())

def model_check(root):
    if platform.machine()!='arm64':fail('AI_APPLE_SILICON_REQUIRED')
    root=canonical(root)
    runtime=root/'runtime';python=runtime/'bin/python'
    if not python.is_file():fail('AI_REVIEWED_RUNTIME_REQUIRED')
    model=canonical(root/'model')
    expected=manifest()
    for name,entry in expected['files'].items():
        path=canonical(model/name)
        if not path.is_file():fail('AI_MODEL_NOT_INSTALLED')
        if path.stat().st_size!=entry['size'] or hashed(path)[0]!=entry['sha256']:fail('AI_MODEL_HASH_MISMATCH')
    return runtime,model,python

def inference_version():
    h=hashlib.sha256()
    for name in ('model-manifest.json','requirements.lock','worker.py','ai_worker.py','common.py'):h.update((CODE/name).read_bytes())
    return h.hexdigest()

def download_model(root,emit,opener=urllib.request.urlopen):
    """Pinned public weights only. Interrupted .part files are never trusted."""
    root=canonical(root);model=private(root/'model');expected=manifest()
    needed=sum(v['size'] for v in expected['files'].values())
    if shutil.disk_usage(model).free<needed+256*1024**2:fail('AI_DOWNLOAD_SPACE')
    for index,(name,entry) in enumerate(expected['files'].items(),1):
        target=canonical(model/name);part=canonical(model/(name+'.part'))
        if target.exists():
            if hashed(target)[:2]==(entry['sha256'],entry['size']):continue
            fail('AI_MODEL_HASH_MISMATCH')
        offset=part.stat().st_size if part.exists() else 0
        if offset>entry['size']:fail('AI_DOWNLOAD_PART_INVALID')
        if offset<entry['size']:
            url='https://huggingface.co/'+expected['model']+'/resolve/'+expected['revision']+'/'+name
            req=urllib.request.Request(url,headers={'Range':'bytes='+str(offset)+'-'} if offset else {})
            with opener(req,timeout=30) as response:
                if response.status==206:
                    content_range=response.headers.get('Content-Range','')
                    if not content_range.startswith('bytes '+str(offset)+'-') or not content_range.endswith('/'+str(entry['size'])):fail('AI_DOWNLOAD_RANGE')
                elif response.status==200:offset=0
                else:fail('AI_DOWNLOAD_HTTP')
                fd=os.open(part,os.O_WRONLY|os.O_CREAT|os.O_NOFOLLOW|(os.O_APPEND if offset else os.O_TRUNC),0o600)
                with os.fdopen(fd,'wb') as out:
                    while block:=response.read(1024**2):
                        offset+=len(block)
                        if offset>entry['size']:fail('AI_DOWNLOAD_SIZE')
                        out.write(block);emit('preservation_progress',done=offset,total=entry['size'],stage='ai_model_download')
                    out.flush();os.fsync(out.fileno())
        if hashed(part)[:2]!=(entry['sha256'],entry['size']):fail('AI_MODEL_HASH_MISMATCH')
        os.replace(part,target)
        fd=os.open(model,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(fd)
        finally:os.close(fd)
    atomic_json(root/'model-lock.json',expected)

def dispatch(store,db,request,emit):
    directory=private(store.directory/'ai');config_path=directory/'config.json';results_path=directory/'results.json'
    config=load(config_path,dict(enabled=False));results=load(results_path,{})
    # Caller holds the global AI lease; only explicitly marked abandoned jobs
    # belong to us. Never remove an unmarked directory or follow a symlink.
    for abandoned in directory.glob('job-*'):
        if abandoned.is_symlink() or not abandoned.is_dir():continue
        marker=canonical(abandoned/'job.marker')
        if marker.is_file() and marker.read_bytes()==b'wamedia-ai-private-job-v1':
            private(canonical(abandoned));shutil.rmtree(abandoned)
    op=request['operation']
    if op=='preservation_ai_configure':
        enabled=request.get('enabled')
        if type(enabled) is not bool:fail('AI_CONFIRMATION_REQUIRED')
        if enabled:
            if request.get('experimental_confirm') is not True:fail('AI_CONFIRMATION_REQUIRED')
            root=canonical(Path(request['root']))
            if not (root/'runtime/bin/python').is_file():fail('AI_REVIEWED_RUNTIME_REQUIRED')
            config=dict(enabled=True,root=str(root),experimental=True)
        else:config=dict(config,enabled=False)
        atomic_json(config_path,config)
    elif op=='preservation_ai_download':
        if not config.get('enabled') or request.get('confirm') is not True:fail('AI_CONFIRMATION_REQUIRED')
        download_model(Path(config['root']),emit)
    elif op=='preservation_ai_correct':
        asset=request.get('asset')
        if asset not in results:fail('AI_RESULT_MISSING')
        results[asset]['rejected']=True;atomic_json(results_path,results)
    elif op=='preservation_ai_run':
        if not config.get('enabled') or request.get('confirm') is not True:fail('AI_CONFIRMATION_REQUIRED')
        runtime,model,python=model_check(Path(config['root']));version=inference_version()
        wanted=request.get('assets',[])
        if not isinstance(wanted,list) or not 1<=len(wanted)<=20 or len(set(wanted))!=len(wanted):fail('AI_BATCH_LIMIT')
        if db is None:
            with store.locked() as snapshot:known={i['asset']:i for i in store.items(snapshot)}
        else:known={i['asset']:i for i in store.items(db)}
        if any(a not in known for a in wanted):fail('INVALID_REVIEW_QUEUE')
        with tempfile.TemporaryDirectory(prefix='job-',dir=directory) as folder:
            work=Path(folder);(work/'job.marker').write_bytes(b'wamedia-ai-private-job-v1');private(work/'input');private(work/'tmp');private(work/'cache')
            canary=directory/'canary';canary.write_text('invented isolation control')
            cases=[]
            for asset in wanted:
                item=known[asset]
                if results.get(asset,{}).get('version')==version and results.get(asset,{}).get('state') in ('complete','unsupported'):continue
                if item['kind'] not in ('jpg','png','heic','avif','webp') or item['size']>32*1024**2:
                    results[asset]=dict(version=version,state='unsupported',reason='Vídeo, GIF o mida fora de la prova estàtica',updated=now());continue
                source,_=check_item(store.archive,item)
                target=work/'input'/str(len(cases))
                with source.open('rb') as src,target.open('xb') as dest:
                    while block:=src.read(1024**2):dest.write(block)
                if hashed(target)[:2]!=(item['sha256'],item['size']):fail('OUTPUT_DIGEST')
                cases.append(dict(id=asset,image='input/'+target.name,image_sha256=item['sha256']))
            atomic_json(results_path,results)
            if cases:
                atomic_json(work/'inputs.json',cases)
                (work/'sandbox.sb').write_text(profile(runtime,model,work,CODE))
                env=dict(PATH='/usr/bin:/bin:/opt/homebrew/bin',LANG='en_US.UTF-8',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',PYTHONDONTWRITEBYTECODE='1',PYTHONNOUSERSITE='1',TOKENIZERS_PARALLELISM='false',TMPDIR=str(work/'tmp'),HF_HOME=str(work/'cache'),XDG_CACHE_HOME=str(work/'cache'),WAMEDIA_CANARY=str(canary))
                proc=subprocess.Popen(['/usr/bin/sandbox-exec','-f',str(work/'sandbox.sb'),str(python),str(CODE/'ai_worker.py'),str(model),str(work)],env=env,cwd=work,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
                seen=set();started=time.monotonic()
                def collect():
                    path=work/'results.json'
                    if not path.exists():return
                    rows=load(path,{})
                    if not isinstance(rows,dict) or any(a not in {c['id'] for c in cases} for a in rows):fail('AI_INVALID_OUTPUT')
                    for asset,value in rows.items():
                        if asset in seen:continue
                        state=value.get('state')
                        if state=='complete':prediction(value['prediction'])
                        elif state not in ('error','unsupported'):fail('AI_INVALID_OUTPUT')
                        results[asset]=dict(value,version=version,rejected=False,updated=now());seen.add(asset)
                        atomic_json(results_path,results);emit('preservation_progress',done=len(seen),total=len(cases),stage='ai_experimental')
                try:
                    while proc.poll() is None:
                        collect()
                        if time.monotonic()-started>300+180*len(cases):fail('AI_TIME_LIMIT')
                        memory=subprocess.run(['/bin/ps','-o','rss=','-p',str(proc.pid)],capture_output=True,text=True).stdout.strip()
                        if memory and int(memory)*1024>8*1024**3:fail('AI_MEMORY_LIMIT')
                        time.sleep(.25)
                    collect()
                    if proc.returncode or len(seen)!=len(cases):fail('AI_WORKER_FAILED')
                finally:
                    if proc.poll() is None:
                        os.killpg(proc.pid,signal.SIGTERM)
                        try:proc.wait(timeout=5)
                        except subprocess.TimeoutExpired:os.killpg(proc.pid,signal.SIGKILL);proc.wait()
                    try:collect()
                    except (ValueError,TypeError,KeyError):pass
                if canary.read_text()!='invented isolation control':fail('AI_ISOLATION_FAILED')
    else:fail('INVALID_OPERATION')
    emit('preservation_ai_updated',enabled=config.get('enabled',False))


def quality_gate(truth,results,*,independent=False,human_seconds_saved=None):
    """Gate for a frozen independent set; never promoted by model self-confidence."""
    if not independent or len(truth)<100:return dict(state='inconclusive',reason='independent_fixed_labels_required')
    positive=correct=kept=errors=0
    for ident,gold in truth.items():
        if gold.get('decision') not in ('keep','reject','doubt') or gold.get('meme') not in ('yes','no','unsure'):fail('INVALID_FIXED_LABEL')
        value=results.get(ident,{})
        try:pred=prediction(value.get('prediction'))
        except (ValueError,TypeError):errors+=1;continue
        if pred['meme']=='yes':
            positive+=1;correct+=gold['meme']=='yes';kept+=gold['decision']=='keep'
    precision=correct/positive if positive else None
    interval=None
    if positive:
        z=1.96;denom=1+z*z/positive
        centre=(precision+z*z/(2*positive))/denom
        radius=z*((precision*(1-precision)/positive+z*z/(4*positive*positive))**.5)/denom
        interval=[max(0,centre-radius),min(1,centre+radius)]
    enough=positive>=60
    passed=enough and precision>=.95 and kept==0 and human_seconds_saved is not None and human_seconds_saved>0
    return dict(state='passed' if passed else ('failed' if kept or (precision is not None and precision<.95) else 'inconclusive'),
                suggested=positive,correct=correct,keep_in_suggestions=kept,invalid=errors,total=len(truth),precision=precision,
                human_seconds_saved=human_seconds_saved,precision_wilson95=interval,experimental_only=not passed)

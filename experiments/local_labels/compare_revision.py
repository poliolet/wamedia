"""Development-only paired revision; private copies and escaped offline review."""
import argparse
import base64
import copy
from html import escape
import json
import math
import os
from pathlib import Path
import shutil
import statistics

from common import atomic, digest, label, metrics, prediction, read_manifest
from render_review import percent, word

BASELINE_FILES = ('manifest.json', 'development-frozen.json',
                  'development-output/results.json', 'development-output/evaluation-context.json', 'inference-lock.json')

def baseline(run):
    manifest = read_manifest(run)
    frozen = json.loads((run/'development-frozen.json').read_text())
    context = json.loads((run/'development-output/evaluation-context.json').read_text())
    if frozen['manifest_sha256'] != digest(run/'manifest.json') or context['frozen_sha256'] != digest(run/'development-frozen.json'):
        raise ValueError('BASELINE_CHANGED')
    selected = [i for i in manifest['items'] if i['split']=='development']
    ids = {i['id'] for i in selected}
    if not ids or set(frozen['labels']) != ids:
        raise ValueError('INVALID_DEVELOPMENT_LABELS')
    result = json.loads((run/'development-output/results.json').read_text())
    if set(result['results']) != ids:
        raise ValueError('INCOMPLETE_BASELINE')
    for i in selected:
        label(frozen['labels'][i['id']])
        if (run/i['image']).is_symlink() or digest(run/i['image']) != i['image_sha256']:
            raise ValueError('BASELINE_IMAGE_CHANGED')
    return selected, frozen, result

def create_revision(source, destination, kind="prompt"):
    if kind not in ("prompt","model"):raise ValueError("INVALID_COMPARISON_KIND")
    os.umask(0o077)
    source, destination = source.resolve(), destination.resolve()
    if source == destination or source in destination.parents or destination in source.parents:
        raise ValueError('RUNS_OVERLAP')
    selected, frozen, _ = baseline(source)
    hashes = {name:digest(source/name) for name in BASELINE_FILES}
    destination.mkdir(mode=0o700, parents=True, exist_ok=False)
    (destination/'images').mkdir(mode=0o700)
    items=[]
    for item in selected:
        shutil.copyfile(source/item['image'], destination/item['image'])
        if digest(destination/item['image']) != item['image_sha256']:
            raise ValueError('COPY_DIGEST')
        items.append({k:item[k] for k in ('id','split','image','image_sha256')})
    atomic(destination/'manifest.json', dict(version=1, items=items,
           purpose='paired development revision; no held-out images'))
    atomic(destination/'development-frozen.json', dict(manifest_sha256=digest(destination/'manifest.json'),labels=frozen['labels']))
    reference=dict(baseline=str(source), comparison_kind=kind, files_sha256=hashes,
                   development_labels_sha256=digest(destination/'development-frozen.json'),
                   revision_manifest_sha256=digest(destination/'manifest.json'))
    atomic(destination/'paired-reference.json',reference)
    if any(digest(source/name)!=sha for name,sha in hashes.items()):
        raise ValueError('BASELINE_CHANGED')
    return len(items)

def completed(run):
    selected, frozen, result = baseline(run)
    for row in result['results'].values():
        if row.get('prediction') is not None:
            prediction(json.dumps(row['prediction']))
        if not isinstance(row.get('seconds'),(int,float)) or not math.isfinite(row['seconds']) or row['seconds']<0:
            raise ValueError('INVALID_TIMING')
    return selected, frozen['labels'], result

def summarize(truth, result):
    summary=metrics(truth,result['results'])
    durations=sorted(v['seconds'] for v in result['results'].values())
    summary.update(median_seconds=statistics.median(durations), p95_seconds=durations[math.ceil(.95*len(durations))-1],
                   abstentions=sum(v.get('prediction') is not None and v['prediction']['meme']=='unsure' for v in result['results'].values()),
                   peak_metal_bytes=result.get('peak_metal_bytes'),peak_rss_bytes=result.get('peak_rss_bytes'))
    return summary

def fenced_diagnostic(result):
    """Explain formatting failures without repairing official predictions."""
    diagnostic=copy.deepcopy(result)
    recovered={}
    for ident,row in diagnostic['results'].items():
        if row.get('prediction') is not None:continue
        lines=row.get('raw','').strip().splitlines()
        if len(lines)<3 or lines[0] not in ('```json','```') or lines[-1]!='```':continue
        try:
            parsed=prediction('\n'.join(lines[1:-1]))
        except (ValueError,TypeError,KeyError):
            continue
        row['prediction']=parsed
        recovered[ident]=parsed
    return diagnostic,recovered

def compare(run):
    reference=json.loads((run/'paired-reference.json').read_text())
    source=Path(reference['baseline'])
    if set(reference['files_sha256'])!=set(BASELINE_FILES):
        raise ValueError('INVALID_PAIRED_REFERENCE')
    for name,sha in reference['files_sha256'].items():
        if name not in BASELINE_FILES or digest(source/name)!=sha:
            raise ValueError('BASELINE_CHANGED')
    if digest(run/'manifest.json')!=reference['revision_manifest_sha256'] or digest(run/'development-frozen.json')!=reference['development_labels_sha256']:
        raise ValueError('REVISION_REFERENCE_CHANGED')
    old_items, old_truth, old = completed(source)
    items, truth, new = completed(run)
    if old_truth!=truth or {i['id']:i['image_sha256'] for i in old_items}!={i['id']:i['image_sha256'] for i in items}:
        raise ValueError('UNPAIRED_INPUTS')
    kind=reference.get('comparison_kind','prompt')
    if kind not in ('prompt','model'):raise ValueError('INVALID_COMPARISON_KIND')
    if kind=='prompt' and old['prompt_sha256']==new['prompt_sha256']:raise ValueError('PROMPT_NOT_CHANGED')
    if kind=='model' and old['prompt_sha256']!=new['prompt_sha256']:raise ValueError('PROMPT_NOT_COMPARABLE')
    old_config=json.loads((source/'inference-lock.json').read_text())
    new_config=json.loads((run/'inference-lock.json').read_text())
    if kind=='model' and old_config['model_manifest_sha256']==new_config['model_manifest_sha256']:raise ValueError('MODEL_NOT_CHANGED')
    fixed=('dependency_lock_sha256','max_tokens','temperature','enable_thinking')
    for key in fixed+(() if kind=='model' else ('model_manifest_sha256',)):
        if old_config[key]!=new_config[key]:raise ValueError('INFERENCE_NOT_COMPARABLE')
    if old_config['prompt_sha256']!=old['prompt_sha256'] or new_config['prompt_sha256']!=new['prompt_sha256']:
        raise ValueError('PROMPT_CHANGED')
    transitions=[]
    for ident,gold in truth.items():
        a,b=old['results'][ident].get('prediction'),new['results'][ident].get('prediction')
        old_meme=a['meme'] if a else 'invalid'
        new_meme=b['meme'] if b else 'invalid'
        known=gold['meme']!='unsure'
        corrected=known and old_meme!=gold['meme'] and new_meme==gold['meme']
        regressed=known and old_meme==gold['meme'] and new_meme!=gold['meme']
        transitions.append(dict(id=ident,before=old_meme,after=new_meme,truth=gold['meme'],
                 corrected=corrected,regressed=regressed,changed=a!=b,
                 new_false_positive=known and gold['meme']=='no' and old_meme!='yes' and new_meme=='yes',
                 rescued_meme=gold['meme']=='yes' and old_meme!='yes' and new_meme=='yes'))
    report=dict(before=summarize(truth,old),after=summarize(truth,new),transitions=transitions,
                corrected=sum(t['corrected'] for t in transitions),regressed=sum(t['regressed'] for t in transitions),
                rescued_memes=sum(t['rescued_meme'] for t in transitions),new_false_positives=sum(t['new_false_positive'] for t in transitions),
                before_prompt_sha256=old['prompt_sha256'],after_prompt_sha256=new['prompt_sha256'],
                baseline_unchanged=True,development_only=True,comparison_kind=kind)
    diagnostic,recovered=fenced_diagnostic(new)
    report['format_diagnostic']=dict(recovered_count=len(recovered),recovered=recovered,
                                    hypothetical_summary=summarize(truth,diagnostic),official_results_unchanged=True)
    return items,truth,old,new,report

def render_comparison(run,name='comparison'):
    if name not in ('comparison','comparison-diagnostic'):raise ValueError('INVALID_REPORT_NAME')
    items,truth,old,new,report=compare(run)
    output=run/'development-output'
    target=output/(name+'.html')
    if target.exists() or (output/(name+'.json')).exists():
        raise FileExistsError('COMPARISON_EXISTS')
    transitions={t['id']:t for t in report['transitions']}
    cards=[]
    for item in items:
        ident=item['id'];gold=truth[ident];a=old['results'][ident];b=new['results'][ident];t=transitions[ident]
        ps=[a.get('prediction'),b.get('prediction')]
        disagreement=any(p is None or p['meme']!=gold['meme'] or set(p['types'])!=set(gold['types']) for p in ps)
        image=base64.b64encode((run/item['image']).read_bytes()).decode()
        def field(p,key):
            if p is None:return 'Resposta invàlida'
            return ', '.join(word(v) for v in p[key]) if key=='types' else word(p[key])
        badge='Corregit' if t['corrected'] else 'Nou desacord' if t['regressed'] else 'Canvi en meme' if t['before']!=t['after'] else 'Meme sense canvi'
        rows=''.join(f'<tr><th>{name}</th><td>{field(gold,key)}</td><td>{field(ps[0],key)}</td><td>{field(ps[1],key)}</td></tr>' for key,name in (('meme','Meme'),('types','Tipus'),('language','Idioma')))
        reasons=''.join(f'<div><strong>{name}</strong><p>{escape(p["reason"]) if p else "Format invàlid; abstenció."}</p></div>' for name,p in zip(('Abans','Ara'),ps))
        recovered=report['format_diagnostic']['recovered'].get(ident)
        if recovered:
            reasons+=f'<div><strong>Diagnòstic de format (fora del resultat estricte)</strong><p>JSON recuperable dins de Markdown. Meme: {word(recovered["meme"])}. Tipus: {", ".join(word(v) for v in recovered["types"])}. {escape(recovered["reason"])}</p></div>'
        cards.append(f'''<article data-changed="{str(t['before']!=t['after']).lower()}" data-disagreement="{str(disagreement).lower()}" data-regressed="{str(t['regressed']).lower()}"><div class="image"><img alt="{escape(ident)}" src="data:image/jpeg;base64,{image}"></div><div><div class="top"><h2>{escape(ident)}</h2><span>{badge}</span></div><table><thead><tr><th></th><th>Tu</th><th>Abans</th><th>Ara</th></tr></thead><tbody>{rows}<tr><th>Conservar</th><td>{word(gold['decision'])}</td><td colspan="2">Decisió personal: no inferida</td></tr></tbody></table><div class="reasons">{reasons}</div><p class="muted">Temps: {a['seconds']:.2f} s → {b['seconds']:.2f} s. Les justificacions poden ser incorrectes.</p></div></article>''')
    a,b=report['before'],report['after']
    summary_rows=''.join(f'<tr><th>{name}</th><td>{func(a[key])}</td><td>{func(b[key])}</td></tr>' for key,name,func in (
        ('true_positive','Memes detectats',str),('false_negative','Memes perduts',str),('false_positive','Falsos memes',str),
        ('precision','Precisió de meme',percent),('recall','Recall de meme',percent),('abstentions','Dubtes del model',str),
        ('false_memes_on_kept_non_memes','Falsos memes que conservaries',str),('invalid_or_missing','Respostes invàlides',str),
        ('median_seconds','Temps medià',lambda v:f'{v:.2f} s')))
    page='''<!doctype html><html lang="ca"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><title>Wamedia · Comparació de les dues proves</title><style>
*{box-sizing:border-box}body{font:16px -apple-system,BlinkMacSystemFont,sans-serif;color:#20352c;background:#f4f6f2;max-width:1350px;margin:32px auto;padding:0 24px}h1{font-size:34px}p{line-height:1.55}.summary{padding:22px;background:#e4eee7;border-radius:16px}.summary table{max-width:650px}table{width:100%;border-collapse:collapse;text-align:left}th,td{padding:10px;border-bottom:1px solid #d9e2db}nav{display:flex;gap:12px;flex-wrap:wrap;margin:24px 0}button{font:inherit;padding:12px 16px;border:1px solid #cedbd1;border-radius:10px;background:white;cursor:pointer}article{display:grid;grid-template-columns:1fr 1.5fr;gap:24px;padding:24px;background:white;border:1px solid #dce5df;border-radius:18px;margin:20px 0}.image{display:flex;align-items:center;justify-content:center;height:390px;background:#ecf0ed;border-radius:12px}.image img{max-width:100%;max-height:100%;object-fit:contain}.top{display:flex;justify-content:space-between;align-items:center;gap:12px}.top span{background:#f4ecdb;padding:8px 14px;border-radius:20px;font-size:14px}.reasons{display:grid;grid-template-columns:1fr 1fr;gap:20px;margin-top:20px}.reasons p,.muted{font-size:14px;color:#52665b}[hidden]{display:none!important}@media(max-width:900px){article{grid-template-columns:1fr}.image{height:320px}}
</style></head><body><p>EXPERIMENT LOCAL · MATEIXES IMATGES I ETIQUETES</p><h1>Ha millorat la segona prova?</h1>'''
    page+=f'''<div class="summary"><p>{len(items)} imatges de desenvolupament. Cap imatge reservada passada pel model. Els dubtes i les respostes invàlides no compten com a memes detectats.</p><table><thead><tr><th></th><th>Abans</th><th>Ara</th></tr></thead><tbody>{summary_rows}</tbody></table><p>{report['rescued_memes']} memes recuperats · {report['new_false_positives']} nous falsos memes · {report['corrected']} decisions de meme corregides · {report['regressed']} nous desacords.</p><p>Ajustar instruccions sobre aquests casos no demostra qualitat amb imatges noves. La teua decisió de conservar es manté intacta; no s’importa ni s’esborra res.</p></div><nav><button data-filter="all">Totes</button><button data-filter="changed">Canvis en meme</button><button data-filter="disagreement">Desacords amb tu</button><button data-filter="regressed">Nous desacords</button></nav><p id="count"></p>'''
    diagnostic=report['format_diagnostic']
    if diagnostic['recovered_count']:
        d=diagnostic['hypothetical_summary']
        page+=f'''<section class="summary"><h2>Problema de format, separat de la qualitat</h2><p>{diagnostic['recovered_count']} respostes contenen JSON vàlid dins de blocs Markdown. El lector estricte les rebutja. Sense executar de nou el model ni modificar les etiquetes, si només llevàrem eixe embolcall, el contingut donaria:</p><p><strong>{d['true_positive']} memes detectats · {d['false_positive']} falsos memes · {d['false_memes_on_kept_non_memes']} falsos memes que conservaries</strong>. Precisió {percent(d['precision'])}; recall {percent(d['recall'])}.</p><p>Açò és un diagnòstic del contingut recuperable, no una correcció aplicada al pilot. La taula superior conserva els errors de format. Les targetes afectades mostren el contingut recuperable a banda.</p></section>'''
    page+=''.join(cards)+'''<script>for(const b of document.querySelectorAll('button'))b.onclick=()=>{let n=0;for(const a of document.querySelectorAll('article')){a.hidden=b.dataset.filter!=='all'&&a.dataset[b.dataset.filter]!=='true';if(!a.hidden)n++;}document.getElementById('count').textContent=n+' imatges en aquest filtre';};</script></body></html>'''
    with target.open('x',encoding='utf8') as f:
        os.chmod(target,0o600);f.write(page)
    atomic(output/(name+'.json'),report)
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest='action',required=True)
    c=sub.add_parser('prepare');c.add_argument('baseline',type=Path);c.add_argument('revision',type=Path);c.add_argument('--kind',choices=['prompt','model'],default='prompt')
    c=sub.add_parser('report');c.add_argument('revision',type=Path);c.add_argument('--name',choices=['comparison','comparison-diagnostic'],default='comparison')
    a=p.parse_args()
    if a.action=='prepare':print(json.dumps(dict(prepared=create_revision(a.baseline,a.revision,a.kind),development_only=True)))
    else:
        r=render_comparison(a.revision,a.name)
        print(json.dumps({k:v for k,v in r.items() if k not in ('transitions','before','after','format_diagnostic')}))

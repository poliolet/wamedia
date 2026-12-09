"""Private, offline error review. Escapes all human/model strings; no uploads."""
import argparse
import base64
from html import escape
import json
from pathlib import Path
from common import digest, read_manifest

WORDS={'yes':'Sí','no':'No','unsure':'Dubte','keep':'Conservar','discard':'No conservar',
       'photo':'Fotografia','screenshot':'Captura','document':'Document','advert':'Publicitat',
       'illustration':'Il·lustració','other':'Altres','none':'Sense text','ca':'Català / valencià','es':'Castellà','en':'Anglés'}
def word(value):return escape(WORDS.get(value,str(value)))
def percent(value):return 'No calculable' if value is None else f'{value*100:.1f}%'

def render(run,split):
    manifest=read_manifest(run)
    frozen_path=run/(split+'-frozen.json')
    frozen=json.loads(frozen_path.read_text())
    output=run/(split+'-output')
    context=json.loads((output/'evaluation-context.json').read_text())
    if context['frozen_sha256']!=digest(frozen_path) or frozen['manifest_sha256']!=digest(run/'manifest.json'):
        raise ValueError('REFERENCE_CHANGED')
    result=json.loads((output/'results.json').read_text())
    report=json.loads((output/'evaluation.json').read_text())
    cards=[]
    for item in manifest['items']:
        if item['split']!=split:continue
        ident=item['id'];gold=frozen['labels'][ident];row=result['results'][ident];p=row.get('prediction')
        different=p is None or p['meme']!=gold['meme']
        important=p is not None and p['meme']=='yes' and gold['meme']=='no' and gold['decision']=='keep'
        types_differ=p is None or set(p['types'])!=set(gold['types'])
        source=run/item['image']
        if digest(source)!=item['image_sha256']:raise ValueError('INPUT_CHANGED')
        image=base64.b64encode(source.read_bytes()).decode()
        note=escape(p['reason']) if p else 'Resposta amb format invàlid: compta com a abstenció.'
        badge='Fals meme que conservaries' if important else 'Desacord en meme' if different else 'Diferència de tipus' if types_differ else 'Coincidència'
        predicted_types=', '.join(word(t) for t in p['types']) if p else '—'
        cards.append(f'''<article data-disagreement="{str(different or types_differ).lower()}" data-important="{str(important).lower()}">
<div class="photo"><img alt="{escape(ident)}" src="data:image/jpeg;base64,{image}"></div><div class="detail"><div class="top"><h2>{escape(ident)}</h2><span class="badge">{badge}</span></div>
<table><thead><tr><th></th><th>Tu</th><th>Qwen</th></tr></thead><tbody><tr><th>Meme</th><td>{word(gold['meme'])}</td><td>{word(p['meme']) if p else 'Resposta invàlida'}</td></tr><tr><th>Tipus</th><td>{', '.join(word(t) for t in gold['types'])}</td><td>{predicted_types}</td></tr><tr><th>Idioma</th><td>{word(gold['language'])}</td><td>{word(p['language']) if p else '—'}</td></tr><tr><th>Decisió personal</th><td>{word(gold['decision'])}</td><td>No inferida</td></tr></tbody></table>
<p><strong>Motiu del model:</strong> {note}</p><p class="muted">{row['seconds']:.2f} s · La justificació del model pot ser incorrecta.</p></div></article>''')
    page='''<!doctype html><html lang="ca"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><title>Wamedia · Revisió de Qwen</title><style>
*{box-sizing:border-box}body{font:16px -apple-system,BlinkMacSystemFont,sans-serif;margin:32px auto;padding:0 24px;max-width:1200px;background:#f4f6f2;color:#202e2a}h1{font-size:34px}p{line-height:1.55}.summary{background:#e4eee7;padding:20px;border-radius:16px}.stats{display:flex;gap:25px;flex-wrap:wrap}.stats strong{display:block;font-size:26px}nav{display:flex;gap:12px;margin:24px 0;flex-wrap:wrap}button{font:inherit;padding:12px;border-radius:10px;background:white;border:1px solid #cad8ce;cursor:pointer}article{display:grid;grid-template-columns:1fr 1.2fr;gap:24px;background:white;border:1px solid #dce5df;border-radius:18px;padding:22px;margin:20px 0}.photo{height:360px;background:#ecf0ed;display:flex;align-items:center;justify-content:center;border-radius:10px}.photo img{max-width:100%;max-height:100%;object-fit:contain}.top{display:flex;justify-content:space-between;align-items:center;gap:12px}.badge{padding:8px 12px;background:#f4ecdb;border-radius:20px;font-size:13px}table{width:100%;border-collapse:collapse;text-align:left}th,td{padding:10px 8px;border-bottom:1px solid #e4e9e5}th{font-weight:600}.muted{color:#58665f;font-size:14px}[hidden]{display:none!important}@media(max-width:800px){article{grid-template-columns:1fr}.photo{height:300px}}
</style></head><body><p>PROVA LOCAL · REFERÈNCIES HUMANES FIXADES</p><h1>On encerta i on s’equivoca Qwen?</h1>'''
    page+=f'''<div class="summary"><p>Grup: <strong>{'calibratge' if split=='development' else 'avaluació reservada'}</strong>. {report['n']} imatges. Açò encara no valida la classificació de tota la biblioteca ni cap eliminació automàtica.</p><div class="stats"><div><strong>{percent(report['precision'])}</strong>Precisió de «meme»</div><div><strong>{percent(report['recall'])}</strong>Memes detectats</div><div><strong>{report['false_memes_on_kept_non_memes']}</strong>Falsos memes que conservaries</div><div><strong>{report['median_seconds']:.2f} s</strong>Temps medià</div></div><p>Encerts meme: {report['true_positive']} · Falsos memes: {report['false_positive']} · Memes perduts: {report['false_negative']} · Respostes invàlides: {report['invalid_or_missing']} · Dubtes humans fora de la mètrica binària: {report['uncertain_truth']} · p95: {report['p95_seconds']:.2f} s.</p></div>
<nav><button data-filter="all">Totes</button><button data-filter="disagreement">Desacords</button><button data-filter="important">Falsos memes que conservaria</button></nav><p id="count"></p>'''
    page+=''.join(cards)
    page+='''<p>No es modifica cap etiqueta ni original. Les propostes són només per a revisió.</p><script>for(const b of document.querySelectorAll('button'))b.onclick=()=>{let n=0;for(const a of document.querySelectorAll('article')){a.hidden=b.dataset.filter!=='all'&&a.dataset[b.dataset.filter]!=='true';if(!a.hidden)n++;}document.getElementById('count').textContent=n+' imatges en aquest filtre';};</script></body></html>'''
    target=output/'review.html'
    with target.open('x',encoding='utf8') as f:f.write(page)
    target.chmod(0o600)
    return target

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('run',type=Path);p.add_argument('--split',choices=['development','evaluation'],default='development')
    a=p.parse_args();render(a.run,a.split)

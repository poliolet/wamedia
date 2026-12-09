"""Private, standalone pilot data. No production application imports."""
import hashlib
import json
import os
from pathlib import Path
import re
import uuid

TYPES = ('photo', 'screenshot', 'document', 'advert', 'illustration', 'other')
DECISIONS = ('keep', 'discard', 'unsure')
MEMES = ('yes', 'no', 'unsure')
LANGUAGES = ('ca', 'es', 'en', 'other', 'none', 'unsure')

def digest(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def atomic(path, data):
    path = Path(path)
    tmp = path.with_name('.' + uuid.uuid4().hex + '.tmp')
    try:
        with tmp.open('x', encoding='utf8') as f:
            os.chmod(tmp, 0o600)
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        tmp.unlink(missing_ok=True)

def label(value):
    if not isinstance(value, dict) or set(value) != {'meme', 'types', 'decision', 'language'}:
        raise ValueError('INVALID_LABEL')
    if value['meme'] not in MEMES or value['decision'] not in DECISIONS or value['language'] not in LANGUAGES:
        raise ValueError('INVALID_LABEL')
    types = value['types']
    if not isinstance(types, list) or not types or len(set(types)) != len(types) or any(t not in TYPES for t in types):
        raise ValueError('INVALID_LABEL')
    return value

def prediction(text):
    # No repair or coercion: malformed output is an abstention, never a meme vote.
    value = json.loads(text)
    if not isinstance(value, dict) or set(value) != {'meme', 'types', 'language', 'reason'}:
        raise ValueError('INVALID_PREDICTION')
    label({k: value[k] for k in ('meme', 'types', 'language')} | {'decision': 'unsure'})
    if not isinstance(value['reason'], str) or len(value['reason']) > 500:
        raise ValueError('INVALID_PREDICTION')
    return value

def read_manifest(run):
    data = json.loads((run / 'manifest.json').read_text())
    ids = set()
    for item in data['items']:
        if not re.fullmatch(r'S\d{3}', item['id']) or item['id'] in ids or item['split'] not in ('development', 'evaluation'):
            raise ValueError('INVALID_MANIFEST')
        ids.add(item['id'])
        if item['image'] != 'images/' + item['id'] + '.jpg':
            raise ValueError('INVALID_MANIFEST')
    return data

def metrics(truth, results):
    tp = fp = fn = uncertain = invalid = personal_false = 0
    errors = []
    for ident, gold in truth.items():
        p = results.get(ident, {}).get('prediction')
        if p is None:
            invalid += 1
        if gold['meme'] == 'unsure':
            uncertain += 1
            continue
        positive = p is not None and p['meme'] == 'yes'
        tp += positive and gold['meme'] == 'yes'
        fp += positive and gold['meme'] == 'no'
        fn += not positive and gold['meme'] == 'yes'
        personal_false += positive and gold['meme'] == 'no' and gold['decision'] == 'keep'
        if p is None or p['meme'] != gold['meme']:
            errors.append(ident)
    tags = {}
    for tag in TYPES:
        a = b = c = 0
        for ident, gold in truth.items():
            p = results.get(ident, {}).get('prediction')
            found = p is not None and tag in p.get('types', [])
            expected = tag in gold['types']
            a += found and expected
            b += found and not expected
            c += not found and expected
        tags[tag] = dict(support=a+c, precision=a/(a+b) if a+b else None, recall=a/(a+c) if a+c else None)
    languages = {}
    for lang in LANGUAGES:
        subset = {i:g for i,g in truth.items() if g['language']==lang}
        if subset:
            languages[lang] = dict(support=len(subset), meme_disagreements=sum(
                results.get(i,{}).get('prediction') is None or results[i]['prediction']['meme']!=g['meme'] for i,g in subset.items()))
    return dict(n=len(truth), true_positive=tp, false_positive=fp, false_negative=fn,
                precision=tp/(tp+fp) if tp+fp else None, recall=tp/(tp+fn) if tp+fn else None,
                invalid_or_missing=invalid, uncertain_truth=uncertain,
                false_memes_on_kept_non_memes=personal_false, review_ids=errors,
                type_metrics=tags, by_language=languages)

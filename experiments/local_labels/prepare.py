"""Sample verified exports read-only; write metadata-free review derivatives elsewhere."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import random
import sys
import warnings

from PIL import Image, ImageOps
from common import atomic, digest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'preview'))
from preservation import catalog_items, check_item, identity, lease, canonical

Image.MAX_IMAGE_PIXELS = 24_000_000
warnings.simplefilter('error', Image.DecompressionBombWarning)

def fingerprint(image):
    pixels = list(image.convert('L').resize((9, 8)).get_flattened_data())
    value = 0
    for y in range(8):
        for x in range(8):
            value = (value << 1) | (pixels[y*9+x] > pixels[y*9+x+1])
    return value

def prepare(archive, run, seed=20261117, count=120, development=20):
    os.umask(0o077)
    archive = canonical(archive.resolve())
    run = run.resolve()
    if run == archive or archive in run.parents or run in archive.parents:
        raise ValueError('SOURCE_DESTINATION_OVERLAP')
    run.mkdir(parents=True, mode=0o700, exist_ok=False)
    (run / 'images').mkdir(mode=0o700)
    skipped = Counter()
    accepted = []
    with lease(archive / '.lock'):
        before = digest(archive / 'catalog.sqlite')
        items = catalog_items(archive)
        random.Random(seed).shuffle(items)
        signatures = []
        for item in items:
            if item['kind'] not in ('jpg', 'png', 'webp', 'gif'):
                skipped['format_out_of_pilot'] += 1
                continue
            if item['size'] > 32*1024**2:
                skipped['oversize'] += 1
                continue
            path, st = check_item(archive, item)
            try:
                with Image.open(path) as source:
                    if getattr(source, 'n_frames', 1) != 1:
                        skipped['animated'] += 1
                        continue
                    image = ImageOps.exif_transpose(source).convert('RGB')
                    image.thumbnail((1024, 1024))
                    sig = fingerprint(image)
                    # Conservative similarity exclusion across the entire sample.
                    if any((sig ^ old).bit_count() <= 6 for old in signatures):
                        skipped['near_duplicate_heuristic'] += 1
                        continue
                    ident = f'S{len(accepted)+1:03d}'
                    target = run / 'images' / (ident + '.jpg')
                    # Fresh raster drops EXIF, ICC, text chunks and filenames.
                    clean = Image.new('RGB', image.size)
                    clean.paste(image)
                    clean.save(target, 'JPEG', quality=90)
            except (OSError, Image.DecompressionBombError, Image.DecompressionBombWarning):
                skipped['decode_rejected'] += 1
                continue
            if identity(st) != identity(path.stat()) or digest(path) != item['sha256']:
                raise ValueError('SOURCE_CHANGED')
            signatures.append(sig)
            accepted.append(dict(id=ident, split='development' if len(accepted)<development else 'evaluation',
                                 image='images/'+ident+'.jpg', image_sha256=digest(target),
                                 source=item, source_identity=identity(st), dhash=f'{sig:016x}'))
            if len(accepted) == count:
                break
        if len(accepted) != count:
            raise ValueError('INSUFFICIENT_SAMPLE')
        if digest(archive / 'catalog.sqlite') != before:
            raise ValueError('CATALOG_CHANGED')
        # Recheck all chosen originals after preparation, while retaining the lease.
        for item in accepted:
            path, st = check_item(archive, item['source'])
            if list(identity(st)) != list(item['source_identity']):
                raise ValueError('SOURCE_CHANGED')
    atomic(run / 'manifest.json', dict(version=1, seed=seed, archive=str(archive),
           catalog_sha256=before, items=accepted, skipped_candidates=dict(skipped),
           limitation='Random static readable images; no guaranteed class balance. dHash is only a heuristic.'))
    atomic(run / 'labels.json', dict(version=1, labels={}, frozen={}))
    print(json.dumps(dict(prepared=count, development=development, evaluation=count-development,
                          originals_unchanged=True, catalog_unchanged=True)))

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('archive', type=Path)
    parser.add_argument('run', type=Path)
    args = parser.parse_args()
    prepare(args.archive, args.run)

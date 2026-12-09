"""Static, hash-verified wheel inspection. Never imports or extracts a candidate."""
from email.parser import BytesParser
import hashlib
from pathlib import Path, PurePosixPath
import zipfile

MAX_ARTIFACT_BYTES = 10 * 1024 * 1024


def inspect_wheel(path, expected_sha256, expected_bytes):
    path = Path(path)
    if path.stat().st_size != expected_bytes or expected_bytes > MAX_ARTIFACT_BYTES:
        raise ValueError('ARTIFACT_MISMATCH')
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected_sha256:
        raise ValueError('ARTIFACT_MISMATCH')
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if len(set(names)) != len(names):
            raise ValueError('ARTIFACT_PATH')
        for name in names:
            member = PurePosixPath(name)
            if member.is_absolute() or '..' in member.parts or '\\' in name:
                raise ValueError('ARTIFACT_PATH')
        if sum(info.file_size for info in archive.infolist()) > MAX_ARTIFACT_BYTES:
            raise ValueError('ARTIFACT_LIMIT')
        metadata_names = [n for n in names if n.endswith('.dist-info/METADATA')]
        if len(metadata_names) != 1:
            raise ValueError('ARTIFACT_METADATA')
        metadata = BytesParser().parsebytes(archive.read(metadata_names[0]))
        return {'name': metadata['Name'], 'version': metadata['Version'],
                'requires_python': metadata['Requires-Python'],
                'requires_dist': metadata.get_all('Requires-Dist', []),
                'licenses': {n: archive.read(n).decode() for n in names if 'license' in n.lower()},
                'sources': {n: archive.read(n).decode() for n in names if n.endswith('.py')}}

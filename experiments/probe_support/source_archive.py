"""Read retained source fingerprints using repository-relative archive paths."""

import hashlib
from posixpath import relpath
from zipfile import ZipFile


def archived_source_fingerprints(path, probe):
    sources = {}
    with ZipFile(path) as archive:
        for entry in archive.infolist():
            if entry.is_dir():
                continue
            name = relpath(entry.filename, probe)
            if name in sources:
                raise ValueError(f"Duplicate archived source: {name}")
            sources[name] = hashlib.sha256(archive.read(entry)).hexdigest()
    return sources

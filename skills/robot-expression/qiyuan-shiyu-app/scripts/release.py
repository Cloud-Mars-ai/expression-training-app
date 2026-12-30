"""Assemble the handoff from a whitelist, then test the extracted ZIP in isolation."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
VERSION = '0.4.1'
ARCHIVE = ROOT / 'dist' / ('拾语全量复测-' + VERSION + '.zip')


def release():
    files = ['DELIVERY.md', 'SHA256SUMS.json', 'docs/交付验证.md', f'docs/测试结果-{VERSION}.txt',
             'scripts/verify_rpk.py', 'scripts/smoke_phase2.py', 'scripts/check_service.py']
    folder = ROOT / 'dist' / VERSION
    packages = sorted(folder.glob('*.rpk'))
    manifest = json.loads((ROOT / 'SHA256SUMS.json').read_text(encoding='utf8'))
    if len(packages) != 11 or {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in packages} != manifest:
        raise SystemExit('Refusing to ship packages that do not match the manifest')
    files.extend(p.relative_to(ROOT).as_posix() for p in packages)
    with tempfile.TemporaryDirectory(dir=ROOT / 'dist') as tmp:
        stage = Path(tmp)
        output = stage / ARCHIVE.name
        with ZipFile(output, 'w') as bundle:
            for name in files:
                path = ROOT / name
                data = path.read_bytes() if name.endswith('.rpk') else path.read_text(encoding='utf-8-sig').encode('utf8')
                info = ZipInfo(name, (2026, 12, 30, 0, 0, 0))
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                bundle.writestr(info, data, compress_type=ZIP_DEFLATED)
        extracted = stage / 'extracted'
        with ZipFile(output) as bundle:
            if bundle.namelist() != files or bundle.testzip():
                raise SystemExit('Invalid handoff ZIP')
            bundle.extractall(extracted)
        for script in ('verify_rpk.py', 'smoke_phase2.py'):
            subprocess.run([sys.executable, '-I', '-X', 'utf8', 'scripts/' + script], cwd=extracted,
                           env=dict(os.environ, TEMP=tmp, TMP=tmp, TMPDIR=tmp), check=True)
        os.replace(output, ARCHIVE)
    print(ARCHIVE.name, hashlib.sha256(ARCHIVE.read_bytes()).hexdigest())


if __name__ == '__main__':
    release()

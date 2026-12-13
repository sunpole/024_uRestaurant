"""Package only source/runtime assets, never a live database or profile."""
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parent
version = json.loads((ROOT / 'version.json').read_text(encoding='utf-8'))['version']
if not all(p.isdigit() for p in version.split('.')) or len(version.split('.')) != 3:
    raise ValueError('Expected version X.Y.Z')
name = f'uRestaurant-{version}'
files = [ROOT / f for f in ('version.json','server.py','START.cmd','START-LAUNCHER.cmd','uLauncher.py','uqa_reports.py','uqa_update.py','README.md','AUDIT.md','build_release.py')]
for directory in ('web','content','tests'):
    files.extend(p for p in (ROOT / directory).rglob('*') if p.is_file() and p.suffix in {'.py','.html','.css','.js','.json','.svg','.wav'})
archive = ROOT.parent / (name + '.zip')
with ZipFile(archive,'w',ZIP_DEFLATED) as z:
    for f in sorted(files):
        z.write(f, name + '/' + f.relative_to(ROOT).as_posix())
print(archive)

#!/usr/bin/env python3
"""Package world.radar.beta into dist/world.radar.beta-v<version>.zip + SHA256SUMS.txt."""
import hashlib
import json
import pathlib
import re
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
MOD_DIR = ROOT / 'world.radar.beta'
DIST_DIR = ROOT / 'dist'


def read_version() -> str:
    ini = (MOD_DIR / 'mod.ini').read_text(encoding='utf-8')
    m = re.search(r'^version\s*=\s*(.+)$', ini, re.M)
    if not m:
        raise RuntimeError('version not found in mod.ini')
    return m.group(1).strip()


def validate():
    cfg = json.loads((MOD_DIR / 'config.ui.json').read_text(encoding='utf-8'))
    assert cfg.get('schema') == 1, 'config.ui.json schema must be 1'
    assert isinstance(cfg.get('fields'), list) and len(cfg['fields']) > 0, 'fields empty'
    for req in ('mod.ini', 'main.lua', 'render.lua', 'hotkey.lua', 'bridge.lua', 'icons_str.lua'):
        assert (MOD_DIR / req).is_file(), f'missing required file: {req}'


def main():
    validate()
    version = read_version()
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    zip_name = f'world.radar.beta-v{version}.zip'
    zip_path = DIST_DIR / zip_name

    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(MOD_DIR.rglob('*')):
            if f.is_file():
                zf.write(f, f.relative_to(ROOT).as_posix())

    sha256 = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    (DIST_DIR / 'SHA256SUMS.txt').write_text(f'{sha256}  {zip_name}\n', encoding='utf-8')
    print(f'Packaged: {zip_path} ({zip_path.stat().st_size} bytes)')
    print(f'SHA-256 : {sha256}')


if __name__ == '__main__':
    main()

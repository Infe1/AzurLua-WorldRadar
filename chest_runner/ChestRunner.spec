# -*- mode: python ; coding: utf-8 -*-

a = Analysis(
    ['chest_runner.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('plans/plan_100_all47.json', 'plans'),
        ('plans/plan_101_all50.json', 'plans'),
        ('plans/plan_200_all3.json', 'plans'),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='ChestRunner',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    uac_admin=True,
)

# pyinstaller --noconfirm packaging/duet.spec  →  dist/duet/duet.exe
from pathlib import Path

root = Path(SPECPATH).parent
a = Analysis([str(root / "packaging" / "launch.py")], pathex=[str(root)],
             datas=[(str(root / "duet" / "static"), "duet/static")])
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="duet", console=False,
          icon=str(root / "duet" / "static" / "duet.ico"))
COLLECT(exe, a.binaries, a.datas, name="duet")

# pyinstaller --noconfirm packaging/tiebreak.spec  →  dist/tiebreak/tiebreak.exe
from pathlib import Path

root = Path(SPECPATH).parent
a = Analysis([str(root / "packaging" / "launch.py")], pathex=[str(root)],
             datas=[(str(root / "tiebreak" / "static"), "tiebreak/static")])
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="tiebreak", console=False,
          icon=str(root / "tiebreak" / "static" / "tiebreak.ico"))
COLLECT(exe, a.binaries, a.datas, name="tiebreak")

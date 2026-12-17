# PyInstaller 設定: python -m PyInstaller moshimo.spec --noconfirm
# console=True: READY 行を stdout で受け渡すため（Electron 側は windowsHide で窓を出さない）
from PyInstaller.utils.hooks import collect_all, collect_submodules

datas, binaries, hiddenimports = [], [], []
for pkg in ("yfinance", "curl_cffi", "certifi"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h
hiddenimports += collect_submodules("uvicorn")

a = Analysis(
    ["run_engine.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "IPython", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="moshimo-engine", console=True, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="moshimo-engine", upx=False)

# PyInstaller の設定: AZILE-App を1つのアプリにまとめる
#   pyinstaller azile.spec --noconfirm
# できあがり: dist/AZILE-App/（Windows・Linux）、dist/AZILE-App.app（Mac）
# -*- mode: python ; coding: utf-8 -*-
import sys

from PyInstaller.utils.hooks import collect_submodules

hiddenimports = collect_submodules("webview")

a = Analysis(
    ["desktop/__main__.py"],
    pathex=["."],
    datas=[
        ("config", "config"),  # カテゴリ・状態の変化・評価・入力の理解のルール
        ("scenarios", "scenarios"),  # 相談者
        ("desktop/web", "desktop/web"),  # 画面
    ],
    hiddenimports=hiddenimports,
    excludes=["tkinter", "streamlit", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="AZILE-App",
    console=False,  # ウィンドウだけ出す（黒い画面を出さない）
    argv_emulation=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="AZILE-App")

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="AZILE-App.app",
        bundle_identifier="com.github.ricky0614.azile-app",
        info_plist={"CFBundleDisplayName": "AZILE-App", "NSHighResolutionCapable": True},
    )

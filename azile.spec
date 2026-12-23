# PyInstaller の設定: AZILE-App を1つのアプリにまとめる
#   pyinstaller azile.spec --noconfirm
# できあがり: dist/AZILE-App/（Windows・Linux）、dist/AZILE-App.app（Mac）
# -*- mode: python ; coding: utf-8 -*-
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

# janome の辞書（janome/sysdic/*.py）は、モジュールとして import されるだけでなく、
# ファイルとしても直接読まれる（mmap）。そのため .py ファイルのままでも含める
hiddenimports = collect_submodules("janome") + collect_submodules("webview")
janome_files = collect_data_files("janome", include_py_files=True)

a = Analysis(
    ["desktop/__main__.py"],
    pathex=["."],
    datas=[
        ("data", "data"),  # AZILE のシナリオ・辞書・ルール（azile/knowledge.py が ../data を読む）
        ("config", "config"),  # 入力の理解（AI）の設定
        ("desktop/web", "desktop/web"),  # 画面
        ("ENGINE_SOURCE.txt", "."),
        *janome_files,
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

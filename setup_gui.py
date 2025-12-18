import os
import sys
import barcode_app

from cx_Freeze import setup, Executable

if sys.platform == "win32":
    base = "gui"
else:
    base = None

executables=[Executable("barcode_app.py", base=base, icon=os.path.join('resources', 'x.ico'))]
include_files = ['resources/']

options= {
    "build_exe": {
        'include_files': include_files,
        'excludes': ['unittest'],
        "zip_include_packages": ['PySide6'],
    },
}

setup(
    name='Barcode Generator',
    version=barcode_app.__version__,
    options=options,
    executables=executables,
)
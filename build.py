import os
import shutil
import PyInstaller.__main__

# Clean previous builds
if os.path.exists('dist'):
    shutil.rmtree('dist')
if os.path.exists('build'):
    shutil.rmtree('build')

# PyInstaller arguments
args = [
    'main.py',
    '--name=InterviewHelper',
    '--onefile',
    '--windowed',
    '--icon=icon.ico',
    '--add-data=assets;assets',
    '--hidden-import=google.generativeai',
    '--hidden-import=PIL',
    '--hidden-import=pynput',
    '--hidden-import=PyQt5',
    '--clean',
]

print("Building executable...")
PyInstaller.__main__.run(args)
print("Build complete! Check the 'dist' folder.")

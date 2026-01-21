@echo off
echo Installing dependencies...
pip install -r requirements.txt

echo Building executable...
pyinstaller --noconsole --onefile --name "FileDedupTool" --hidden-import=PIL --hidden-import=sqlite3 --hidden-import=tkinter gui_app.py

echo Done! The executable is in the dist folder.
pause

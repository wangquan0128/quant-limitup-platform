@echo off
set APP_ENV=development
if not exist .venv (
  py -3.11 -m venv .venv
)
call .venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
echo.
echo Open the web workbench: http://127.0.0.1:8000/ui/
echo API docs: http://127.0.0.1:8000/docs
uvicorn app.main:app --host 127.0.0.1 --port 8000
pause

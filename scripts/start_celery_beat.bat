@echo off
cd /d "%~dp0.."
call venv\Scripts\activate.bat
celery -A app.tasks.celery_app beat --loglevel=info >> logs\celery_beat.log 2>&1

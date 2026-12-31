@echo off
cd /d "%~dp0.."
call venv\Scripts\activate.bat
celery -A app.tasks.celery_app worker -Q model_inference --loglevel=info --pool=solo -n ai_worker@%%COMPUTERNAME%% >> logs\celery_ai_worker.log 2>&1

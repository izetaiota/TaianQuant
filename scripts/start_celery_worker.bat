@echo off
cd /d "%~dp0.."
call venv\Scripts\activate.bat
celery -A app.tasks.celery_app worker -Q history_sync,realtime_feed,news_crawl,model_inference --loglevel=info --pool=solo -n worker@%%COMPUTERNAME%% >> logs\celery_worker.log 2>&1

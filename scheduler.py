import threading
import time
import logging
from app import app, db
from models import ExtractionTask
from scrapers.cuevana_scraper import CuevanaScraper
from scrapers.embed69_scraper import Embed69Scraper

def worker():
    with app.app_context():
        while True:
            task = ExtractionTask.query.filter_by(status='pending').first()
            if task:
                task.status = 'in_progress'
                db.session.commit()
                try:
                    logging.info(f"Processing task {task.id} for {task.tmdb_id}")
                    # Here you would call the actual extraction logic
                    # and save results to ScrapedLink and update task.status
                    task.status = 'completed'
                except Exception as e:
                    logging.error(f"Error processing task {task.id}: {e}")
                    task.status = 'failed'
                    task.last_error = str(e)
                db.session.commit()
            time.sleep(10)

def start_worker():
    thread = threading.Thread(target=worker, daemon=True)
    thread.start()

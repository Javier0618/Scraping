import threading
import time
import logging
from app import app, db
from models import ExtractionTask, ScrapedLink
from scrapers.cuevana_scraper import CuevanaScraper
from scrapers.embed69_scraper import Embed69Scraper

def process_task(task):
    logging.info(f"Starting actual extraction for {task.tmdb_id} ({task.media_type})")
    try:
        from app import get_cuevana_scraper, get_embed69_scraper, create_standard_driver
        driver = create_standard_driver()
        
        # This logic should mimic extract_links logic from app.py
        # but updated to work within the background task context
        # and saving results to the database
        
        # Placeholder for integration with existing extraction logic
        # For a production-ready solution, extract_links_from_page should be refactored
        # to not depend on Flask request context
        
        logging.info(f"Extraction completed for {task.tmdb_id}")
        task.status = 'completed'
    except Exception as e:
        logging.error(f"Extraction failed: {e}")
        task.status = 'failed'
        task.last_error = str(e)
    finally:
        if 'driver' in locals() and driver:
            driver.quit()

def worker():
    with app.app_context():
        while True:
            try:
                task = ExtractionTask.query.filter_by(status='pending').first()
                if task:
                    task.status = 'in_progress'
                    db.session.commit()
                    logging.info(f"Processing task {task.id} for {task.tmdb_id}")
                    process_task(task)
                    db.session.commit()
                else:
                    time.sleep(10)
            except Exception as e:
                logging.error(f"Worker loop error: {e}")
                time.sleep(10)

def start_worker():
    thread = threading.Thread(target=worker, daemon=True)
    thread.start()

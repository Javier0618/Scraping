import threading
import time
import logging
import requests
from app import app, db
from models import ExtractionTask, ScrapedLink
from scrapers.cuevana_scraper import CuevanaScraper
from scrapers.embed69_scraper import Embed69Scraper

TMDB_API_KEY = '32e5e53999e380a0291d66fb304153fe'

def get_imdb_id(tmdb_id, is_series):
    media_type = 'tv' if is_series else 'movie'
    url = f"https://api.themoviedb.org/3/{media_type}/{tmdb_id}/external_ids?api_key={TMDB_API_KEY}"
    try:
        response = requests.get(url)
        return response.json().get('imdb_id')
    except:
        return None

def process_task(task):
    logging.info(f"Starting actual extraction for {task.tmdb_id} ({task.media_type})")
    try:
        from app import create_standard_driver
        driver = create_standard_driver()
        
        is_series = task.media_type == 'series'
        imdb_id = get_imdb_id(task.tmdb_id, is_series)
        
        results = []
        if imdb_id:
            scraper = Embed69Scraper()
            if is_series:
                # Basic implementation: extract specific episode or first season
                season = task.season or 1
                episode = task.episode or 1
                links = scraper.extract_series_links(imdb_id, season, episode)
            else:
                links = scraper.extract_movie_links(imdb_id)
            
            if links:
                for link in links:
                    scraped = ScrapedLink(
                        task_id=task.id,
                        server=link['server'],
                        url=link['link'],
                        link_type=link['link_type'],
                        language=link['language']
                    )
                    db.session.add(scraped)
                    results.append(link)
        
        task.results = results
        task.status = 'completed'
        logging.info(f"Extraction completed for {task.tmdb_id} with {len(results)} links")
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

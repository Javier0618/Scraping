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

def process_auto_task(task):
    logging.info(f"Starting AUTO extraction for year {task.year} ({task.media_type})")
    try:
        page = task.page or 1
        # Forzar language=es-MX en el discover
        url = f"https://api.themoviedb.org/3/discover/{task.media_type}?api_key={TMDB_API_KEY}&primary_release_year={task.year}&year={task.year}&page={page}&language=es-MX"
        if task.media_type == 'series':
            url = f"https://api.themoviedb.org/3/discover/tv?api_key={TMDB_API_KEY}&first_air_date_year={task.year}&page={page}&language=es-MX"
            
        response = requests.get(url)
        data = response.json()
        results = data.get('results', [])
        
        if not results:
            task.status = 'completed'
            return

        for item in results:
            tmdb_id = str(item['id'])
            # TMDB ya devuelve el título en el idioma solicitado si está disponible
            title = item.get('title') or item.get('name') or item.get('original_title') or item.get('original_name')
            poster_path = item.get('poster_path')
            poster_url = f"https://image.tmdb.org/t/p/w200{poster_path}" if poster_path else None
            
            # Create a sub-task for each item to show in history
            sub_task = ExtractionTask(
                tmdb_id=tmdb_id,
                title=title,
                poster_url=poster_url,
                media_type=task.media_type,
                status='pending',
                is_auto=False
            )
            db.session.add(sub_task)
            db.session.commit()
            
            # Process this item immediately
            process_task(sub_task)
            db.session.commit()
            
            # Respect rate limits and be nice to the web
            time.sleep(2)
            
        # Update main task to next page if needed or complete
        if page < data.get('total_pages', 1):
            task.page = page + 1
            task.status = 'pending' # Re-queue for next batch
        else:
            task.status = 'completed'
            
    except Exception as e:
        logging.error(f"Auto extraction failed: {e}")
        task.status = 'failed'
        task.last_error = str(e)

def worker():
    with app.app_context():
        while True:
            try:
                task = ExtractionTask.query.filter_by(status='pending').first()
                if task:
                    task.status = 'in_progress'
                    db.session.commit()
                    logging.info(f"Processing task {task.id}")
                    if task.is_auto:
                        process_auto_task(task)
                    else:
                        process_task(task)
                    db.session.commit()
                else:
                    time.sleep(10)
            except Exception as e:
                logging.error(f"Worker loop error: {e}")
                db.session.rollback()
                time.sleep(10)

def start_worker():
    thread = threading.Thread(target=worker, daemon=True)
    thread.start()

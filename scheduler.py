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
        from app import create_standard_driver, supabase, get_imdb_id_from_tmdb, get_series_info_from_tmdb
        driver = create_standard_driver()
        
        is_series = task.media_type == 'series'
        
        # Obtener metadatos completos de TMDB para asegurar consistencia
        imdb_id, poster_url, content_title, backdrop_url, description = get_imdb_id_from_tmdb(task.tmdb_id, TMDB_API_KEY, is_series)
        
        if not imdb_id:
            task.status = 'failed'
            task.last_error = "No IMDB ID found"
            return

        from app import supabase
        scraper = Embed69Scraper()
        
        if is_series:
            # Si es una subtarea de auto_task, extraemos la serie COMPLETA
            # a menos que ya tenga temporada/episodio definidos
            if task.season and task.episode:
                episodes_to_process = [(task.season, task.episode)]
            else:
                series_info = get_series_info_from_tmdb(task.tmdb_id, TMDB_API_KEY)
                if not series_info:
                    task.status = 'failed'
                    task.last_error = "Could not get series structure"
                    return
                episodes_to_process = []
                for s_info in series_info:
                    for ep_num in range(1, s_info['episodes'] + 1):
                        episodes_to_process.append((s_info['season'], ep_num))
            
            total_results = []
            for s_num, e_num in episodes_to_process:
                logging.info(f"Extracting {content_title} {s_num}x{e_num}")
                links = scraper.extract_series_links(imdb_id, s_num, e_num)
                if links:
                    for link in links:
                        scraped = ScrapedLink(
                            task_id=task.id,
                            server=link.get('server'),
                            url=link.get('link'),
                            link_type=link.get('link_type', 'embed'),
                            language=link.get('language')
                        )
                        db.session.add(scraped)
                        total_results.append(link)
                    
                    # Guardar en Supabase por cada episodio
                    if supabase and content_title:
                        try:
                            links_dict = {l.get('server', '').lower(): l.get('link', '') for l in links if l.get('server')}
                            existing = supabase.table("series").select("id").eq("id_tmdb", str(task.tmdb_id)).eq("temporada", s_num).eq("episodio", e_num).execute()
                            data_to_save = {
                                "titulo": content_title,
                                "id_tmdb": str(task.tmdb_id),
                                "temporada": s_num,
                                "episodio": e_num,
                                "vidhide": links_dict.get("vidhide"),
                                "streamwish": links_dict.get("streamwish"),
                                "filemoon": links_dict.get("filemoon"),
                                "voe": links_dict.get("voe"),
                                "poster": poster_url,
                                "backdrop": backdrop_url,
                                "descripcion": description
                            }
                            if not existing.data:
                                supabase.table("series").insert(data_to_save).execute()
                            else:
                                supabase.table("series").update(data_to_save).eq("id", existing.data[0]['id']).execute()
                        except Exception as e:
                            logging.error(f"Error saving series episode {s_num}x{e_num} to Supabase: {e}")
                time.sleep(1) # Be nice to servers
            task.results = total_results
        else:
            # Proceso normal para películas
            links = scraper.extract_movie_links(imdb_id)
            if links:
                for link in links:
                    scraped = ScrapedLink(
                        task_id=task.id,
                        server=link.get('server'),
                        url=link.get('link'),
                        link_type=link.get('link_type', 'embed'),
                        language=link.get('language')
                    )
                    db.session.add(scraped)
                
                if supabase and content_title:
                    try:
                        links_dict = {l.get('server', '').lower(): l.get('link', '') for l in links if l.get('server')}
                        existing = supabase.table("peliculas").select("id").eq("id_tmdb", str(task.tmdb_id)).execute()
                        data_to_save = {
                            "titulo": content_title,
                            "id_tmdb": str(task.tmdb_id),
                            "poster": poster_url,
                            "backdrop": backdrop_url,
                            "descripcion": description,
                            "vidhide": links_dict.get("vidhide"),
                            "streamwish": links_dict.get("streamwish"),
                            "filemoon": links_dict.get("filemoon"),
                            "voe": links_dict.get("voe")
                        }
                        if not existing.data:
                            supabase.table("peliculas").insert(data_to_save).execute()
                        else:
                            supabase.table("peliculas").update(data_to_save).eq("id", existing.data[0]['id']).execute()
                    except Exception as e:
                        logging.error(f"Error saving movie to Supabase: {e}")
            task.results = links
        
        task.status = 'completed'
        logging.info(f"Extraction completed for {task.tmdb_id}")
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
            import app as app_module
            if app_module.stop_auto_extraction_flag:
                logging.info("Auto extraction stopped by user")
                task.status = 'cancelled'
                # Reset the flag for future extractions
                app_module.stop_auto_extraction_flag = False
                db.session.commit()
                return

            tmdb_id = str(item['id'])
            # TMDB ya devuelve el título en el idioma solicitado si está disponible
            title = item.get('title') or item.get('name') or item.get('original_title') or item.get('original_name')
            poster_path = item.get('poster_path')
            poster_url = f"https://image.tmdb.org/t/p/w500{poster_path}" if poster_path else None
            
            # Create a sub-task for each item to show in history
            sub_task = ExtractionTask(
                tmdb_id=tmdb_id,
                title=title,
                poster_url=poster_url,
                media_type='series' if task.media_type == 'series' else 'movie',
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

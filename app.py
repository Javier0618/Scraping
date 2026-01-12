# app.py - Scraper mejorado para extraer enlaces .mp4
# Soporta: embed69.org y cuevana.is
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
import requests
import json
import time
import os
import logging
import subprocess
import re
from urllib.parse import urlparse
from dotenv import load_dotenv
from supabase import create_client, Client

# Cargar variables de entorno desde .env si existe (para ejecución local)
load_dotenv()

SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY")
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY) if SUPABASE_URL and SUPABASE_KEY else None

from scrapers.cuevana_scraper import CuevanaScraper
from scrapers.embed69_scraper import Embed69Scraper
from flask import Flask, request, jsonify, render_template, Response
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.orm import DeclarativeBase
from werkzeug.middleware.proxy_fix import ProxyFix
import io
import csv

class Base(DeclarativeBase):
    pass

db = SQLAlchemy(model_class=Base)
app = Flask(__name__)
app.secret_key = os.environ.get("SESSION_SECRET")
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)

app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get("DATABASE_URL")
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
    "pool_recycle": 300,
    "pool_pre_ping": True,
}
db.init_app(app)

with app.app_context():
    import models
    db.create_all()

logging.basicConfig(level=logging.DEBUG)

cuevana_scraper = None
embed69_scraper = None

def get_cuevana_scraper():
    global cuevana_scraper
    if cuevana_scraper is None:
        cuevana_scraper = CuevanaScraper()
    return cuevana_scraper

def get_embed69_scraper():
    global embed69_scraper
    if embed69_scraper is None:
        embed69_scraper = Embed69Scraper()
    return embed69_scraper

def get_chromium_paths():
    """Obtiene las rutas de chromium y chromedriver del sistema"""
    try:
        chromium_path = subprocess.check_output(['which', 'chromium'], text=True).strip()
        chromedriver_path = subprocess.check_output(['which', 'chromedriver'], text=True).strip()
        return chromium_path, chromedriver_path
    except Exception as e:
        print(f"--- [DEBUG] Error obteniendo rutas de Chrome: {e} ---")
        return None, None

stop_extraction_flag = False
stop_auto_extraction_flag = False

@app.route('/stop_auto_extraction', methods=['POST'])
def stop_auto_extraction():
    global stop_auto_extraction_flag
    stop_auto_extraction_flag = True
    return jsonify({"status": "success", "message": "Extraction stopping..."})

def get_imdb_id_from_tmdb(tmdb_id, api_key, is_series):
    print(f"--- [DEBUG] Buscando IMDB ID y Poster para TMDB ID: {tmdb_id} (Es serie: {is_series}) ---")
    media_type = 'tv' if is_series else 'movie'
    url = f"https://api.themoviedb.org/3/{media_type}/{tmdb_id}?api_key={api_key}&language=es-MX&append_to_response=external_ids"
    try:
        response = requests.get(url)
        response.raise_for_status()
        data = response.json()
        
        external_ids = data.get('external_ids', {})
        imdb_id = external_ids.get('imdb_id')
        poster_path = data.get('poster_path')
        poster_url = f"https://image.tmdb.org/t/p/w500{poster_path}" if poster_path else None
        
        title = data.get('title') or data.get('name')
        if not title:
            title = data.get('original_title') or data.get('original_name')
        
        backdrop_path = data.get('backdrop_path')
        backdrop_url = f"https://image.tmdb.org/t/p/original{backdrop_path}" if backdrop_path else None
        description = data.get('overview', '')
        
        print(f"--- [DEBUG] Respuesta de TMDB (es-MX): IMDB={imdb_id}, Title={title}, Poster={poster_url} ---")
        return imdb_id, poster_url, title, backdrop_url, description
    except requests.exceptions.RequestException as e:
        print(f"--- [DEBUG] ERROR consultando TMDB: {e} ---")
        return None, None, None, None, None

def get_series_info_from_tmdb(tmdb_id, api_key):
    print(f"--- [DEBUG] Buscando info de episodios para TMDB ID: {tmdb_id} ---")
    tmdb_url = f"https://api.themoviedb.org/3/tv/{tmdb_id}?api_key={api_key}&language=es-MX"
    try:
        response = requests.get(tmdb_url)
        response.raise_for_status()
        data = response.json()
        series_structure = []
        for season in data.get('seasons', []):
            if season['season_number'] > 0:
                series_structure.append({
                    "season": season['season_number'],
                    "episodes": season['episode_count'],
                    "name": season.get('name')
                })
        print(f"--- [DEBUG] Estructura de series encontrada: {series_structure} ---")
        return series_structure
    except requests.exceptions.RequestException as e:
        print(f"--- [DEBUG] ERROR consultando TMDB para episodios: {e} ---")
        return None

def create_standard_driver():
    """Crea un driver de Chrome estándar para extracción de enlaces embed"""
    chromium_path, chromedriver_path = get_chromium_paths()
    
    options = Options()
    options.add_argument('--headless=new')
    options.add_argument('--disable-gpu')
    options.add_argument('--no-sandbox')
    options.add_argument('--disable-dev-shm-usage')
    
    if chromium_path:
        options.binary_location = chromium_path
    
    if chromedriver_path:
        service = Service(chromedriver_path)
        driver = webdriver.Chrome(service=service, options=options)
    else:
        driver = webdriver.Chrome(options=options)
    
    driver.set_page_load_timeout(60)
    return driver

def extract_links_from_page(driver, url, servers_to_extract, video_language='LAT'):
    print(f"--- [DEBUG] Extrayendo enlaces de: {url} (Idioma: {video_language}) ---")
    found_links = []
    try:
        driver.get(url)
        wait = WebDriverWait(driver, 20)
        
        try:
            page_source = driver.page_source.lower()
            if 'not found' in page_source or '404' in page_source or 'no existe' in page_source:
                print(f"--- [DEBUG] Página no encontrada (404): {url} ---")
                return None
        except:
            pass
        
        wait.until(lambda d: d.execute_script("return typeof dataLink !== 'undefined' && dataLink.length > 0;"))
        print(f"--- [DEBUG] dataLink encontrado en {url} ---")
        
        encrypted_data = driver.execute_script("return dataLink;")
        
        target_servers = []
        if servers_to_extract:
            if isinstance(servers_to_extract, str):
                target_servers = [s.strip().lower() for s in servers_to_extract.split(',')]
            elif isinstance(servers_to_extract, list):
                target_servers = [s.strip().lower() for s in servers_to_extract]
        
        for lang_data in encrypted_data:
            current_language = lang_data.get('video_language', '')
            if video_language and current_language != video_language:
                continue
            
            for server in lang_data.get('sortedEmbeds', []):
                server_name = server.get('servername', '').lower()
                if target_servers and server_name not in target_servers:
                    continue
                
                link_data = server.get('link', {})
                video_link = ''
                if isinstance(link_data, dict):
                    video_link = link_data.get('link', '')
                elif isinstance(link_data, str):
                    video_link = link_data
                
                if video_link and video_link.startswith('http'):
                    found_links.append({
                        "server": server_name,
                        "link": video_link,
                        "language": current_language
                    })
        return found_links
    except Exception as e:
        print(f"--- [DEBUG] Error en extract_links_from_page: {e} ---")
        return []

def process_links_by_server(links):
    if not links:
        return []
    return links

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/extract', methods=['POST'])
def extract():
    global stop_extraction_flag
    stop_extraction_flag = False
    
    tmdb_id = request.form.get('tmdb_id')
    is_series = request.form.get('type') == 'series'
    server_to_extract = request.form.get('server', '')
    video_language = request.form.get('video_language', 'LAT')
    source_site = request.form.get('source_site', 'embed69')
    cuevana_url = request.form.get('cuevana_url', '')
    
    extraction_mode = request.form.get('extraction_mode', 'specific')
    season_param = request.form.get('season', '')
    episode_param = request.form.get('episode', '')
    
    TMDB_API_KEY = '32e5e53999e380a0291d66fb304153fe'
    driver = None
    cuevana_results = {}
    
    imdb_id_data, poster_url, content_title, backdrop_url, description = get_imdb_id_from_tmdb(tmdb_id, TMDB_API_KEY, is_series)
    
    if is_series:
        series_data = get_series_info_from_tmdb(tmdb_id, TMDB_API_KEY)
        if not series_data:
            return jsonify({'status': 'error', 'message': 'No se pudo obtener info de episodios.'})
            
        driver = create_standard_driver()
        final_results = {}
        imdb_id = imdb_id_data
        
        if extraction_mode == 'specific' and season_param and episode_param:
            season_num = int(season_param)
            episode_num = int(episode_param)
            episode_url = f"https://embed69.org/f/{imdb_id}-{season_num}x{episode_num:02d}/"
            links = extract_links_from_page(driver, episode_url, server_to_extract, video_language)
            processed_links = process_links_by_server(links)
            final_results[f"Temporada {season_num}"] = {f"Episodio {episode_num}": processed_links}
            
            # Local DB save
            from models import ExtractionTask, ScrapedLink
            new_task = ExtractionTask(tmdb_id=tmdb_id, title=f"{content_title} - T{season_num}E{episode_num}", poster_url=poster_url, media_type='series', season=season_num, episode=episode_num, status='completed', results=final_results)
            db.session.add(new_task)
            db.session.commit()
            for link in processed_links:
                scraped = ScrapedLink(task_id=new_task.id, server=link.get('server'), url=link.get('link'), language=link.get('language'))
                db.session.add(scraped)
            db.session.commit()
            
        elif season_param:
            season_num = int(season_param)
            season_info = next((s for s in series_data if s['season'] == season_num), None)
            season_episodes = {}
            for ep_num in range(1, season_info['episodes'] + 1):
                if stop_extraction_flag: break
                episode_url = f"https://embed69.org/f/{imdb_id}-{season_num}x{ep_num:02d}/"
                links = extract_links_from_page(driver, episode_url, server_to_extract, video_language)
                season_episodes[f"Episodio {ep_num}"] = process_links_by_server(links)
                time.sleep(1)
            final_results[f"Temporada {season_num}"] = season_episodes
            
        driver.quit()
        return jsonify({'status': 'success', 'data': final_results, 'poster': poster_url, 'title': content_title})
    else:
        # Movie handling
        driver = create_standard_driver()
        movie_url = f"https://embed69.org/f/{imdb_id_data}/"
        links = extract_links_from_page(driver, movie_url, server_to_extract, video_language)
        final_results = {"Película": process_links_by_server(links)}
        driver.quit()
        return jsonify({'status': 'success', 'data': final_results, 'poster': poster_url, 'title': content_title})

@app.route('/stop_extraction', methods=['POST'])
def stop_extraction():
    global stop_extraction_flag
    stop_extraction_flag = True
    return jsonify({"status": "success"})

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)

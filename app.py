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
from flask import Flask, request, jsonify, render_template
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.orm import DeclarativeBase
from werkzeug.middleware.proxy_fix import ProxyFix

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
    # Forzamos language=es-MX para asegurar títulos en español de México
    url = f"https://api.themoviedb.org/3/{media_type}/{tmdb_id}?api_key={api_key}&language=es-MX&append_to_response=external_ids"
    try:
        response = requests.get(url)
        response.raise_for_status()
        data = response.json()
        
        external_ids = data.get('external_ids', {})
        imdb_id = external_ids.get('imdb_id')
        poster_path = data.get('poster_path')
        poster_url = f"https://image.tmdb.org/t/p/w500{poster_path}" if poster_path else None
        
        # Priorizar título en español de México
        title = data.get('title') or data.get('name')
        if not title:
            # Fallback si por alguna razón no vienen los campos estándar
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

def create_driver_with_logging():
    """Crea un driver de Chrome con logging de rendimiento habilitado"""
    chromium_path, chromedriver_path = get_chromium_paths()
    print(f"--- [DEBUG] Chromium: {chromium_path}, ChromeDriver: {chromedriver_path} ---")
    
    options = Options()
    options.add_argument('--headless=new')
    options.add_argument('--disable-gpu')
    options.add_argument('--no-sandbox')
    options.add_argument('--disable-dev-shm-usage')
    options.add_argument('--disable-web-security')
    options.add_argument('--allow-running-insecure-content')
    options.add_argument('--disable-features=IsolateOrigins,site-per-process')
    options.add_argument('--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')
    
    if chromium_path:
        options.binary_location = chromium_path
    
    options.set_capability('goog:loggingPrefs', {'performance': 'ALL'})
    
    if chromedriver_path:
        service = Service(chromedriver_path)
        driver = webdriver.Chrome(service=service, options=options)
    else:
        driver = webdriver.Chrome(options=options)
    
    driver.set_page_load_timeout(60)
    return driver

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

def get_network_requests_from_logs(driver):
    """Extrae URLs de video de los logs de rendimiento del navegador"""
    video_urls = []
    
    try:
        logs = driver.get_log('performance')
        
        for entry in logs:
            try:
                log = json.loads(entry['message'])['message']
                
                if log['method'] == 'Network.requestWillBeSent':
                    url = log['params'].get('request', {}).get('url', '')
                    if url:
                        url_lower = url.lower()
                        if '.mp4' in url_lower or '.m3u8' in url_lower:
                            video_type = 'mp4' if '.mp4' in url_lower else 'm3u8'
                            if url not in [v['url'] for v in video_urls]:
                                video_urls.append({
                                    'url': url,
                                    'type': video_type,
                                    'source': 'network_log'
                                })
                                print(f"--- [DEBUG] Video en logs de red: {url[:80]}... ---")
                
                elif log['method'] == 'Network.responseReceived':
                    url = log['params'].get('response', {}).get('url', '')
                    mime_type = log['params'].get('response', {}).get('mimeType', '')
                    
                    if url and ('video' in mime_type or 'mpegurl' in mime_type):
                        if url not in [v['url'] for v in video_urls]:
                            video_type = 'mp4' if '.mp4' in url.lower() else 'm3u8' if '.m3u8' in url.lower() else 'video'
                            video_urls.append({
                                'url': url,
                                'type': video_type,
                                'source': 'network_log'
                            })
            except:
                continue
                
    except Exception as e:
        print(f"--- [DEBUG] Error leyendo logs de rendimiento: {e} ---")
    
    return video_urls

def extract_video_from_page_source(driver, prefer_mp4=True):
    """
    Extrae URLs de video del código fuente de la página usando expresiones regulares
    """
    print("--- [DEBUG] Buscando videos en código fuente ---")
    video_urls = []
    
    try:
        page_source = driver.page_source
        
        mp4_patterns = [
            r'(https?://[^\s\'"<>\[\]]+\.mp4[^\s\'"<>\[\]]*)',
            r'file\s*[=:]\s*["\']([^"\']+\.mp4[^"\']*)["\']',
            r'source\s*[=:]\s*["\']([^"\']+\.mp4[^"\']*)["\']',
            r'src\s*[=:]\s*["\']([^"\']+\.mp4[^"\']*)["\']',
            r'video_url\s*[=:]\s*["\']([^"\']+\.mp4[^"\']*)["\']',
            r'"file"\s*:\s*"([^"]+\.mp4[^"]*)"',
            r"'file'\s*:\s*'([^']+\.mp4[^']*)'",
        ]
        
        m3u8_patterns = [
            r'(https?://[^\s\'"<>\[\]]+\.m3u8[^\s\'"<>\[\]]*)',
            r'file\s*[=:]\s*["\']([^"\']+\.m3u8[^"\']*)["\']',
            r'source\s*[=:]\s*["\']([^"\']+\.m3u8[^"\']*)["\']',
            r'src\s*[=:]\s*["\']([^"\']+\.m3u8[^"\']*)["\']',
            r'hls\s*[=:]\s*["\']([^"\']+)["\']',
            r'"file"\s*:\s*"([^"]+\.m3u8[^"]*)"',
            r"'file'\s*:\s*'([^']+\.m3u8[^']*)'",
        ]
        
        patterns_to_use = mp4_patterns + m3u8_patterns if prefer_mp4 else m3u8_patterns + mp4_patterns
        
        for pattern in patterns_to_use:
            matches = re.findall(pattern, page_source, re.IGNORECASE)
            for match in matches:
                if 'http' in match.lower():
                    clean_url = match.strip().replace('\\/', '/').replace('\\', '')
                    if clean_url not in [v['url'] for v in video_urls]:
                        video_type = 'mp4' if '.mp4' in clean_url.lower() else 'm3u8'
                        video_urls.append({
                            'url': clean_url,
                            'type': video_type,
                            'source': 'page_source'
                        })
                        print(f"--- [DEBUG] Video encontrado en source: {clean_url[:80]}... ---")
        
        try:
            js_scripts = [
                "return typeof file !== 'undefined' ? file : null;",
                "return typeof source !== 'undefined' ? source : null;",
                "return typeof videoUrl !== 'undefined' ? videoUrl : null;",
                "return typeof hlsUrl !== 'undefined' ? hlsUrl : null;",
                "return typeof mp4Url !== 'undefined' ? mp4Url : null;",
            ]
            
            for js in js_scripts:
                try:
                    result = driver.execute_script(js)
                    if result and isinstance(result, str) and 'http' in result.lower():
                        if '.mp4' in result.lower() or '.m3u8' in result.lower():
                            if result not in [v['url'] for v in video_urls]:
                                video_type = 'mp4' if '.mp4' in result.lower() else 'm3u8'
                                video_urls.append({
                                    'url': result,
                                    'type': video_type,
                                    'source': 'javascript'
                                })
                                print(f"--- [DEBUG] Video encontrado via JS: {result[:80]}... ---")
                except:
                    continue
        except:
            pass
        
        try:
            video_elements = driver.find_elements(By.TAG_NAME, 'video')
            for video in video_elements:
                src = video.get_attribute('src')
                if src and 'http' in src.lower():
                    if src not in [v['url'] for v in video_urls]:
                        video_type = 'mp4' if '.mp4' in src.lower() else 'm3u8' if '.m3u8' in src.lower() else 'video'
                        video_urls.append({
                            'url': src,
                            'type': video_type,
                            'source': 'video_element'
                        })
                
                sources = video.find_elements(By.TAG_NAME, 'source')
                for source_elem in sources:
                    src = source_elem.get_attribute('src')
                    if src and 'http' in src.lower():
                        if src not in [v['url'] for v in video_urls]:
                            video_type = 'mp4' if '.mp4' in src.lower() else 'm3u8' if '.m3u8' in src.lower() else 'video'
                            video_urls.append({
                                'url': src,
                                'type': video_type,
                                'source': 'source_element'
                            })
        except:
            pass
        
        try:
            performance_videos = driver.execute_script("""
                var entries = performance.getEntriesByType('resource');
                var videoUrls = [];
                entries.forEach(function(entry) {
                    var name = entry.name.toLowerCase();
                    if (name.includes('.m3u8') || name.includes('.mp4')) {
                        videoUrls.push(entry.name);
                    }
                });
                return videoUrls;
            """)
            
            if performance_videos:
                for url in performance_videos:
                    if url not in [v['url'] for v in video_urls]:
                        video_type = 'mp4' if '.mp4' in url.lower() else 'm3u8'
                        video_urls.append({
                            'url': url,
                            'type': video_type,
                            'source': 'performance_api'
                        })
                        print(f"--- [DEBUG] Video en Performance API: {url[:80]}... ---")
        except:
            pass
        
        return video_urls
    except Exception as e:
        print(f"--- [DEBUG] Error extrayendo de source: {e} ---")
        return video_urls

def extract_direct_link_improved(driver, embed_url, server_name, prefer_mp4=True):
    """
    Versión mejorada de extracción de enlaces directos.
    Combina análisis de código fuente + logs de rendimiento + iframes
    """
    print(f"--- [DEBUG] Extracción mejorada de: {embed_url} (Servidor: {server_name}) ---")
    
    all_videos = []
    referer = ''
    origin = ''
    
    try:
        driver.get(embed_url)
        time.sleep(3)
        
        current_url = driver.current_url
        parsed_url = urlparse(current_url)
        referer = f"{parsed_url.scheme}://{parsed_url.netloc}/"
        origin = f"{parsed_url.scheme}://{parsed_url.netloc}"
        
        page_videos = extract_video_from_page_source(driver, prefer_mp4)
        all_videos.extend(page_videos)
        
        try:
            network_videos = get_network_requests_from_logs(driver)
            all_videos.extend(network_videos)
        except:
            pass
        
        try:
            iframes = driver.find_elements(By.TAG_NAME, 'iframe')
            for iframe in iframes:
                try:
                    iframe_src = iframe.get_attribute('src')
                    if iframe_src and 'http' in iframe_src:
                        print(f"--- [DEBUG] Entrando a iframe: {iframe_src[:60]}... ---")
                        driver.switch_to.frame(iframe)
                        time.sleep(2)
                        
                        iframe_videos = extract_video_from_page_source(driver, prefer_mp4)
                        all_videos.extend(iframe_videos)
                        
                        driver.switch_to.default_content()
                except Exception as e:
                    print(f"--- [DEBUG] Error en iframe: {e} ---")
                    driver.switch_to.default_content()
        except:
            pass
        
        if not all_videos:
            try:
                player_click_selectors = [
                    '.jw-icon-playback',
                    '.vjs-big-play-button',
                    '.play-button',
                    '[class*="play"]',
                    'video'
                ]
                
                for selector in player_click_selectors:
                    try:
                        element = driver.find_element(By.CSS_SELECTOR, selector)
                        element.click()
                        time.sleep(3)
                        
                        new_videos = extract_video_from_page_source(driver, prefer_mp4)
                        all_videos.extend(new_videos)
                        
                        try:
                            network_videos = get_network_requests_from_logs(driver)
                            all_videos.extend(network_videos)
                        except:
                            pass
                        
                        if all_videos:
                            break
                    except:
                        continue
            except:
                pass
        
        unique_videos = []
        seen_urls = set()
        for video in all_videos:
            if video['url'] not in seen_urls:
                seen_urls.add(video['url'])
                unique_videos.append(video)
        
        if prefer_mp4:
            mp4_videos = [v for v in unique_videos if v['type'] == 'mp4']
            if mp4_videos:
                unique_videos = mp4_videos + [v for v in unique_videos if v['type'] != 'mp4']
        
        if unique_videos:
            best_video = unique_videos[0]
            user_agent = driver.execute_script("return navigator.userAgent;")
            
            # Para m3u8, crear URL de proxy CORS
            cors_headers = {
                'Referer': referer,
                'Origin': origin,
                'User-Agent': user_agent
            }
            
            proxy_url = None
            if best_video['type'] == 'm3u8':
                import urllib.parse
                encoded_url = urllib.parse.quote(best_video['url'], safe='')
                proxy_url = f"/proxy_m3u8?url={encoded_url}&referer={urllib.parse.quote(referer)}"
            
            return {
                'status': 'success',
                'direct_link': best_video['url'],
                'proxy_url': proxy_url,
                'type': best_video['type'],
                'server': server_name,
                'referer': referer,
                'origin': origin,
                'user_agent': user_agent,
                'cors_headers': cors_headers,
                'embed_url': embed_url,
                'all_links': unique_videos,
                'note': 'Para m3u8, usa proxy_url o incluye headers CORS en tu reproductor'
            }
        else:
            return {
                'status': 'error',
                'message': f'No se encontró enlace de video en {server_name}. El servidor puede usar protección anti-scraping.',
                'server': server_name,
                'embed_url': embed_url
            }
            
    except Exception as e:
        print(f"--- [DEBUG] ERROR en extracción mejorada: {e} ---")
        return {
            'status': 'error',
            'message': f'Error al procesar {server_name}: {str(e)}',
            'server': server_name,
            'embed_url': embed_url
        }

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
        print(f"--- [DEBUG] encrypted_data (crudo): {encrypted_data} ---")
        
        target_servers = []
        if servers_to_extract:
            if isinstance(servers_to_extract, str):
                target_servers = [s.strip().lower() for s in servers_to_extract.split(',')]
            elif isinstance(servers_to_extract, list):
                target_servers = [s.strip().lower() for s in servers_to_extract]
        
        print(f"--- [DEBUG] Servidores objetivo: {target_servers} ---")
        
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
                        "language": current_language,
                        "link_type": "embed"
                    })
                    print(f"--- [DEBUG] Enlace directo encontrado para {server_name} ({current_language}): {video_link} ---")
        
        if found_links:
            print(f"--- [DEBUG] Enlaces finales extraídos para {url}: {found_links} ---")
            return found_links
        
        print("--- [DEBUG] No se encontraron enlaces directos, intentando descifrar... ---")
        encrypted_links = []
        link_map = []
        
        for lang_data in encrypted_data:
            current_language = lang_data.get('video_language', '')
            
            if video_language and current_language != video_language:
                continue
                
            for server in lang_data.get('sortedEmbeds', []):
                server_name = server.get('servername', '').lower()
                
                if target_servers and server_name not in target_servers:
                    continue
                    
                encrypted_links.append(server['link'])
                link_map.append({
                    "language": current_language,
                    "server": server.get('servername'),
                    "type": server.get('type')
                })
                
        print(f"--- [DEBUG] Enlaces cifrados a descifrar: {len(encrypted_links)}. ---")
        if not encrypted_links:
            print("--- [DEBUG] No hay enlaces cifrados para procesar. ---")
            return []

        js_script = """
            var encryptedLinks = arguments[0];
            var callback = arguments[1];
            
            if (typeof decryptLinks === 'undefined') {
                callback({error: 'decryptLinks function not found'});
                return;
            }
            
            decryptLinks(encryptedLinks).then(function(decryptedLinks) {
                callback(decryptedLinks);
            }).catch(function(error) {
                callback({error: error.toString()});
            });
        """
        
        print("--- [DEBUG] Ejecutando script de descifrado... ---")
        result = driver.execute_async_script(js_script, encrypted_links)
        print(f"--- [DEBUG] Resultado del descifrado (crudo): {result} ---")
        
        if not result:
            print("--- [DEBUG] ERROR: El resultado del descifrado es nulo o vacío. ---")
            return []
        if isinstance(result, dict) and result.get('error'):
            print(f"--- [DEBUG] ERROR: El script de descifrado devolvió un error: {result['error']} ---")
            return []
        if not isinstance(result, list):
            print(f"--- [DEBUG] ERROR: El resultado del descifrado no es una lista. Tipo: {type(result)} ---")
            return []
        if len(result) == 0:
            print("--- [DEBUG] ERROR: El resultado del descifrado es una lista vacía. ---")
            return []

        for i, decrypted_link in enumerate(result):
            info = link_map[i]
            current_server_name = info['server'].lower()
            
            video_link = ''
            if isinstance(decrypted_link, dict):
                video_link = decrypted_link.get('link', '')
            elif isinstance(decrypted_link, list) and len(decrypted_link) > 0:
                video_link = decrypted_link[0]
            elif isinstance(decrypted_link, str):
                video_link = decrypted_link
            
            if video_link:
                found_links.append({
                    "server": current_server_name,
                    "link": video_link,
                    "language": info['language'],
                    "link_type": "embed"
                })
                    
        print(f"--- [DEBUG] Enlaces finales extraídos para {url}: {found_links} ---")
        return found_links
    except (TimeoutException, Exception) as e:
        print(f"--- [DEBUG] ERROR extrayendo de {url}: {e} ---")
        return None

def get_tmdb_data(tmdb_id, api_key, is_series, language='es-MX'):
    print(f"--- [DEBUG] Extrayendo datos de TMDB para ID: {tmdb_id} ---")
    
    media_type = 'tv' if is_series else 'movie'
    base_url = f"https://api.themoviedb.org/3/{media_type}/{tmdb_id}"
    
    try:
        info_url = f"{base_url}?api_key={api_key}&language={language}"
        info_response = requests.get(info_url)
        info_response.raise_for_status()
        info_data = info_response.json()
        
        description = info_data.get('overview', 'No hay descripción disponible')
        
        images_url = f"{base_url}/images?api_key={api_key}&include_image_language={language},null"
        images_response = requests.get(images_url)
        images_response.raise_for_status()
        images_data = images_response.json()
        
        # Ordenar posters y backdrops por vote_average (de mayor a menor) para mejor presentación
        posters_data = sorted(images_data.get('posters', []), key=lambda x: x.get('vote_average', 0), reverse=True)
        posters = [f"https://image.tmdb.org/t/p/original{poster['file_path']}" for poster in posters_data]
        
        backdrops_data = sorted(images_data.get('backdrops', []), key=lambda x: x.get('vote_average', 0), reverse=True)
        backdrops = [f"https://image.tmdb.org/t/p/original{backdrop['file_path']}" for backdrop in backdrops_data]
        
        result = {
            'description': description,
            'posters': posters,
            'backdrops': backdrops
        }
        
        if is_series:
            episode_images = {}
            series_info = get_series_info_from_tmdb(tmdb_id, api_key)
            
            if series_info:
                for season_info in series_info:
                    season_num = season_info['season']
                    
                    season_url = f"{base_url}/season/{season_num}?api_key={api_key}&language={language}"
                    season_response = requests.get(season_url)
                    
                    if season_response.status_code == 200:
                        season_data = season_response.json()
                        season_key = f"Temporada {season_num}"
                        
                        for episode in season_data.get('episodes', []):
                            ep_num = episode['episode_number']
                            still_path = episode.get('still_path')
                            air_date = episode.get('air_date', 'Fecha no disponible')
                            ep_name = episode.get('name', f'Episodio {ep_num}')
                            
                            if season_key not in episode_images:
                                episode_images[season_key] = {}
                            
                            episode_key = f"Episodio {ep_num}"
                            if still_path:
                                episode_images[season_key][episode_key] = {
                                    'image': f"https://image.tmdb.org/t/p/original{still_path}",
                                    'air_date': air_date,
                                    'name': ep_name
                                }
                            else:
                                episode_images[season_key][episode_key] = {
                                    'image': None,
                                    'air_date': air_date,
                                    'name': ep_name
                                }
            
            result['episode_images'] = episode_images
        
        print(f"--- [DEBUG] Datos TMDB extraídos: {len(posters)} posters, {len(backdrops)} backdrops ---")
        return result
        
    except requests.exceptions.RequestException as e:
        print(f"--- [DEBUG] ERROR consultando TMDB para datos: {e} ---")
        return None

def process_links_by_server(links, source_site='embed69'):
    if not links:
        return []
    
    if links and isinstance(links[0], dict) and 'server' in links[0]:
        for link in links:
            if 'sitio_origen' not in link:
                link['sitio_origen'] = source_site
        return links
    
    processed_links = []
    for link in links:
        processed_links.append({
            "server": "Desconocido",
            "link": link,
            "language": "LAT",
            "link_type": "embed",
            "sitio_origen": source_site
        })
    
    return processed_links

@app.route('/stop_extraction', methods=['POST'])
def stop_extraction():
    global stop_extraction_flag
    stop_extraction_flag = True
    print("--- [DEBUG] STOP EXTRACTION solicitado por el usuario ---")
    return jsonify({'status': 'success', 'message': 'Detención solicitada'})

def extract_with_cuevana(cuevana_url, servers_to_extract, video_language, is_series, season=None, episode=None):
    """Extrae enlaces usando el scraper de Cuevana"""
    print(f"--- [DEBUG] Extracción con Cuevana: {cuevana_url} ---")
    scraper = get_cuevana_scraper()
    
    try:
        if is_series and season and episode:
            links = scraper.extract_series_links(cuevana_url, season, episode, servers_to_extract, video_language)
        else:
            links = scraper.extract_movie_links(cuevana_url, servers_to_extract, video_language)
        
        return links
    except Exception as e:
        print(f"--- [DEBUG] Error en Cuevana: {e} ---")
        return None
    finally:
        scraper.close_driver()

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/extract_cuevana', methods=['POST'])
def extract_cuevana():
    """Endpoint para extraer enlaces desde Cuevana"""
    global stop_extraction_flag
    stop_extraction_flag = False
    
    print("\n========= NUEVA PETICIÓN DE EXTRACCIÓN (CUEVANA) =========")
    
    cuevana_url = request.form.get('cuevana_url', '')
    is_series = request.form.get('type') == 'series'
    server_to_extract = request.form.get('server', '')
    video_language = request.form.get('video_language', 'LAT')
    season_param = request.form.get('season', '')
    episode_param = request.form.get('episode', '')
    extraction_mode = request.form.get('extraction_mode', 'single')
    start_episode = request.form.get('start_episode', '')
    end_episode = request.form.get('end_episode', '')
    total_episodes = request.form.get('total_episodes', '')
    
    print(f"--- [DEBUG] Cuevana URL: {cuevana_url}, Type: {is_series}, Servers: {server_to_extract} ---")
    print(f"--- [DEBUG] Mode: {extraction_mode}, Season: {season_param}, Episodes: {start_episode}-{end_episode}, Total: {total_episodes} ---")
    
    if not cuevana_url:
        return jsonify({'status': 'error', 'message': 'La URL de Cuevana es obligatoria.'})
    
    scraper = get_cuevana_scraper()
    final_results = {}
    
    try:
        if is_series:
            if extraction_mode == 'full_series':
                print(f"--- [DEBUG] Cuevana: Extrayendo SERIE COMPLETA para {cuevana_url} ---")
                series_data = get_series_info_from_tmdb(tmdb_id, TMDB_API_KEY)
                if not series_data:
                    return jsonify({'status': 'error', 'message': 'No se pudo obtener la estructura de la serie desde TMDB.'})
                
                final_results = {}
                for season_info in series_data:
                    if stop_extraction_flag: break
                    season_num = season_info['season']
                    ep_count = season_info['episodes']
                    print(f"--- [DEBUG] Cuevana: Procesando temporada {season_num} ---")
                    season_links = get_cuevana_scraper().extract_full_season(cuevana_url, season_num, ep_count)
                    if season_links:
                        # Convertir el formato del scraper al formato que espera el frontend
                        processed_season = {}
                        for ep_key, ep_val in season_links.items():
                            links = ep_val.get('links', [])
                            processed_season[ep_key] = process_links_by_server(links)
                        final_results[f"Temporada {season_num}"] = processed_season
                return jsonify({'status': 'success', 'data': final_results})

            elif extraction_mode == 'full_season' and season_param and total_episodes:
                season_num = int(season_param)
                total_eps = int(total_episodes)
                
                print(f"--- [DEBUG] Extrayendo temporada {season_num} completa ({total_eps} episodios) ---")
                season_data = scraper.extract_full_season(
                    cuevana_url, season_num, total_eps, 
                    server_to_extract, video_language
                )
                
                season_episodes = {}
                for ep_key, ep_data in season_data.items():
                    ep_num = ep_data['episode']
                    season_episodes[f"Episodio {ep_num}"] = ep_data['links']
                
                final_results[f"Temporada {season_num}"] = season_episodes
                
            elif extraction_mode == 'range' and season_param and start_episode and end_episode:
                season_num = int(season_param)
                start_ep = int(start_episode)
                end_ep = int(end_episode)
                
                print(f"--- [DEBUG] Extrayendo temporada {season_num}, episodios {start_ep}-{end_ep} ---")
                range_data = scraper.extract_episode_range(
                    cuevana_url, season_num, start_ep, end_ep,
                    server_to_extract, video_language
                )
                
                season_episodes = {}
                for ep_key, ep_data in range_data.items():
                    ep_num = ep_data['episode']
                    season_episodes[f"Episodio {ep_num}"] = ep_data['links']
                
                final_results[f"Temporada {season_num}"] = season_episodes
                
            elif season_param and episode_param:
                season_num = int(season_param)
                episode_num = int(episode_param)
                
                links = scraper.extract_series_links(cuevana_url, season_num, episode_num, server_to_extract, video_language)
                
                if links is None:
                    return jsonify({
                        'status': 'error',
                        'message': f'No se encontraron enlaces para T{season_num}E{episode_num}'
                    })
                
                final_results[f"Temporada {season_num}"] = {f"Episodio {episode_num}": links}
            elif season_param:
                season_num = int(season_param)
                season_episodes = {}
                
                episodes = scraper.get_season_episodes(cuevana_url, season_num)
                if not episodes:
                    for ep_num in range(1, 25):
                        if stop_extraction_flag:
                            break
                        links = scraper.extract_series_links(cuevana_url, season_num, ep_num, server_to_extract, video_language)
                        if links:
                            season_episodes[f"Episodio {ep_num}"] = links
                        else:
                            break
                        time.sleep(2)
                else:
                    for ep in episodes:
                        if stop_extraction_flag:
                            break
                        ep_num = ep['episode']
                        links = scraper.extract_series_links(cuevana_url, season_num, ep_num, server_to_extract, video_language)
                        season_episodes[f"Episodio {ep_num}"] = links if links else []
                        time.sleep(2)
                
                final_results[f"Temporada {season_num}"] = season_episodes
            else:
                links = scraper.extract_movie_links(cuevana_url, server_to_extract, video_language)
                final_results["Serie"] = links if links else []
        else:
            links = scraper.extract_movie_links(cuevana_url, server_to_extract, video_language)
            
            if links is None or len(links) == 0:
                return jsonify({
                    'status': 'error',
                    'message': 'No se encontraron enlaces para esta película.'
                })
            
            final_results["Película"] = links
        
        return jsonify({'status': 'success', 'data': final_results})
        
    except Exception as e:
        print(f"--- [DEBUG] ERROR EN CUEVANA: {e} ---")
        return jsonify({'status': 'error', 'message': f'Error: {str(e)}'})
    finally:
        scraper.close_driver()

@app.route('/search_cuevana', methods=['GET'])
def search_cuevana():
    """Buscar contenido en Cuevana"""
    query = request.args.get('query', '')
    content_type = request.args.get('type', 'all')
    
    if not query or len(query) < 2:
        return jsonify({'status': 'success', 'results': []})
    
    scraper = get_cuevana_scraper()
    
    try:
        results = scraper.search_content(query, content_type)
        return jsonify({'status': 'success', 'results': results})
    except Exception as e:
        print(f"--- [DEBUG] ERROR EN BÚSQUEDA CUEVANA: {e} ---")
        return jsonify({'status': 'error', 'message': str(e), 'results': []})
    finally:
        scraper.close_driver()

@app.route('/export_csv', methods=['POST'])
def export_csv():
    import csv
    import io
    from flask import Response
    try:
        data = request.json
        # Si no hay datos en el cuerpo, intentar obtener de la base de datos
        results = data.get('results') if data else None
        title = data.get('title', 'Extraccion') if data else 'Extraccion'
        poster = data.get('poster', '') if data else ''
        
        output = io.StringIO()
        writer = csv.writer(output)
        
        if not results:
            # Fallback: exportar todo el historial de la base de datos
            from models import ExtractionTask, ScrapedLink
            tasks = ExtractionTask.query.order_by(ExtractionTask.created_at.desc()).all()
            
            headers = ['Título', 'Poster', 'Vidhide', 'StreamWish', 'Filemoon', 'Voe', 'Download']
            writer.writerow(headers)
            
            for task in tasks:
                links = ScrapedLink.query.filter_by(task_id=task.id).all()
                if not links:
                    continue # No exportar si no hay enlaces
                
                # Agrupar links por servidor
                server_links = {
                    'vidhide': [],
                    'streamwish': [],
                    'filemoon': [],
                    'voe': [],
                    'download': []
                }
                
                for link in links:
                    srv = (link.server or '').lower()
                    if 'vidhide' in srv: server_links['vidhide'].append(link.url)
                    elif 'streamwish' in srv: server_links['streamwish'].append(link.url)
                    elif 'filemoon' in srv: server_links['filemoon'].append(link.url)
                    elif 'voe' in srv: server_links['voe'].append(link.url)
                    elif 'download' in srv or link.link_type == 'direct': server_links['download'].append(link.url)
                
                # Verificar si después de agrupar hay algún enlace (por seguridad)
                if not any(server_links.values()):
                    continue

                # Unir múltiples links con saltos de línea o comas
                writer.writerow([
                    task.title,
                    task.poster_url,
                    "\n".join(server_links['vidhide']),
                    "\n".join(server_links['streamwish']),
                    "\n".join(server_links['filemoon']),
                    "\n".join(server_links['voe']),
                    "\n".join(server_links['download'])
                ])
        else:
            # Exportar datos específicos enviados por el frontend
            headers = ['Título', 'Poster', 'Vidhide', 'StreamWish', 'Filemoon', 'Voe', 'Download']
            writer.writerow(headers)
            
            # Función auxiliar para aplanar resultados y agrupar por servidor
            def get_row_data(item_title, item_poster, links_list):
                if not links_list:
                    return None

                srv_links = {
                    'vidhide': [],
                    'streamwish': [],
                    'filemoon': [],
                    'voe': [],
                    'download': []
                }
                for link in links_list:
                    url = link.get('link', '') if isinstance(link, dict) else str(link)
                    srv = (link.get('server', '') if isinstance(link, dict) else '').lower()
                    ltype = link.get('link_type', '') if isinstance(link, dict) else ''
                    
                    if 'vidhide' in srv: srv_links['vidhide'].append(url)
                    elif 'streamwish' in srv: srv_links['streamwish'].append(url)
                    elif 'filemoon' in srv: srv_links['filemoon'].append(url)
                    elif 'voe' in srv: srv_links['voe'].append(url)
                    elif 'download' in srv or ltype == 'direct': srv_links['download'].append(url)
                
                # Si no se clasificó ningún enlace, no retornar fila
                if not any(srv_links.values()):
                    return None

                return [
                    item_title,
                    item_poster,
                    "\n".join(srv_links['vidhide']),
                    "\n".join(srv_links['streamwish']),
                    "\n".join(srv_links['filemoon']),
                    "\n".join(srv_links['voe']),
                    "\n".join(srv_links['download'])
                ]

            for section, content in results.items():
                if isinstance(content, dict):
                    for sub_section, links in content.items():
                        if isinstance(links, list):
                            row = get_row_data(f"{title} - {section} - {sub_section}", poster, links)
                            if row: writer.writerow(row)
                elif isinstance(content, list):
                    row = get_row_data(f"{title} - {section}", poster, content)
                    if row: writer.writerow(row)
        
        output.seek(0)
        return Response(
            output.getvalue(),
            mimetype="text/csv",
            headers={"Content-disposition": f"attachment; filename={title}.csv"}
        )
    except Exception as e:
        print(f"--- [DEBUG] Error en export_csv: {e} ---")
        return jsonify({'status': 'error', 'message': str(e)})

@app.route('/clear_history', methods=['POST'])
def clear_history():
    """Borrar el historial de extracciones"""
    try:
        from models import ExtractionTask, ScrapedLink
        ScrapedLink.query.delete()
        ExtractionTask.query.delete()
        db.session.commit()
        return jsonify({'status': 'success', 'message': 'Historial borrado correctamente.'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'status': 'error', 'message': str(e)})

def process_links_by_server(links):
    """Agrupa los enlaces por servidor"""
    if not links:
        return []
    return links

@app.route('/extract', methods=['POST'])
def extract():
    global stop_extraction_flag
    stop_extraction_flag = False
    
    print("\n========= NUEVA PETICIÓN DE EXTRACCIÓN =========")
    tmdb_id = request.form.get('tmdb_id')
    is_series = request.form.get('type') == 'series'
    server_to_extract = request.form.get('server', '')
    video_language = request.form.get('video_language', 'LAT')
    source_site = request.form.get('source_site', 'embed69')
    cuevana_url = request.form.get('cuevana_url', '')
    
    extraction_mode = request.form.get('extraction_mode', 'specific')
    season_param = request.form.get('season', '')
    episode_param = request.form.get('episode', '')
    season_start = request.form.get('season_start', '')
    season_end = request.form.get('season_end', '')
    
    print(f"--- [DEBUG] Sitio fuente: {source_site} ---")
    print(f"--- [DEBUG] Formulario recibido: TMDB_ID={tmdb_id}, Type={is_series}, Server={server_to_extract}, Language={video_language} ---")
    print(f"--- [DEBUG] Modo de extracción: {extraction_mode}, Season={season_param}, Episode={episode_param} ---")
    
    if source_site == 'cuevana' and not cuevana_url:
        return jsonify({'status': 'error', 'message': 'Para Cuevana, debes proporcionar una URL.'})
    
    if source_site in ['embed69', 'both'] and not tmdb_id:
        return jsonify({'status': 'error', 'message': 'El ID de TMDB es obligatorio para Embed69.'})
    
    if source_site == 'both' and not cuevana_url:
        return jsonify({'status': 'error', 'message': 'Para extraer de ambos sitios, debes proporcionar la URL de Cuevana.'})

    TMDB_API_KEY = '32e5e53999e380a0291d66fb304153fe'
    driver = None
    cuevana_results = {}
    
    # Obtener info básica de TMDB (Posters y Título en es-MX)
    imdb_id_data, poster_url, content_title, backdrop_url, description = None, None, None, None, None
    if tmdb_id and TMDB_API_KEY:
        # Sincronizamos título con es-MX antes de cualquier operación
        imdb_id_data, poster_url, content_title, backdrop_url, description = get_imdb_id_from_tmdb(tmdb_id, TMDB_API_KEY, is_series)
        if content_title:
            print(f"--- [DEBUG] Título sincronizado con TMDB (es-MX): {content_title} ---")
            
        # Guardar en Supabase si es película y no es extracción específica de serie
        if supabase and not is_series:
            try:
                # Intentar guardar/actualizar película en Supabase
                existing = supabase.table("peliculas").select("id").eq("id_tmdb", str(tmdb_id)).execute()
                if not existing.data:
                    supabase.table("peliculas").insert({
                        "titulo": content_title,
                        "id_tmdb": str(tmdb_id),
                        "poster": poster_url,
                        "backdrop": backdrop_url,
                        "descripcion": description
                    }).execute()
            except Exception as e:
                print(f"--- [DEBUG] Error Supabase Película: {e} ---")

    if source_site in ['cuevana', 'both'] and cuevana_url:
        try:
            cuevana_scraper = get_cuevana_scraper()
            if is_series:
                if season_param and episode_param:
                    links = cuevana_scraper.extract_series_links(cuevana_url, int(season_param), int(episode_param), server_to_extract, video_language)
                    if links:
                        cuevana_results[f"Temporada {season_param}"] = {f"Episodio {episode_param}": links}
                else:
                    links = cuevana_scraper.extract_movie_links(cuevana_url, server_to_extract, video_language)
                    if links:
                        cuevana_results["Serie (Cuevana)"] = links
            else:
                links = cuevana_scraper.extract_movie_links(cuevana_url, server_to_extract, video_language)
                if links:
                    cuevana_results["Película (Cuevana)"] = links
            cuevana_scraper.close_driver()
            
            if source_site == 'cuevana':
                if not cuevana_results:
                    return jsonify({'status': 'error', 'message': 'No se encontraron enlaces en Cuevana.'})
                return jsonify({
                    'status': 'success', 
                    'data': cuevana_results,
                    'poster': poster_url,
                    'title': content_title
                })
        except Exception as e:
            print(f"--- [DEBUG] Error en extracción Cuevana: {e} ---")
            if source_site == 'cuevana':
                return jsonify({'status': 'error', 'message': f'Error en Cuevana: {str(e)}'})
    
    if source_site == 'cuevana':
        return jsonify({
            'status': 'success', 
            'data': cuevana_results,
            'poster': poster_url,
            'title': content_title
        })
    
    try:
        imdb_id = imdb_id_data if imdb_id_data else None
        
        if not imdb_id:
            if cuevana_results:
                return jsonify({'status': 'success', 'data': cuevana_results, 'warning': 'No se encontró IMDB ID, solo resultados de Cuevana.'})
            return jsonify({'status': 'error', 'message': 'No se encontró el ID de IMDB para este título.'})

        print("--- [DEBUG] Iniciando navegador de Selenium ---")
        driver = create_standard_driver()

        final_results = {}
        unavailable_seasons = []

        if is_series:
            # Re-ensure tmdb_id and TMDB_API_KEY are in scope for the background task if needed
            # For now, fixing the immediate scope issue in the route
            if 'tmdb_id' not in locals():
                tmdb_id = request.form.get('tmdb_id')
            if 'TMDB_API_KEY' not in locals():
                TMDB_API_KEY = '32e5e53999e380a0291d66fb304153fe'
            series_data = get_series_info_from_tmdb(tmdb_id, TMDB_API_KEY)
            if not series_data:
                return jsonify({'status': 'error', 'message': 'No se pudo obtener la información de los episodios.'})
            
            if extraction_mode == 'specific':
                if season_param and episode_param:
                    season_num = int(season_param)
                    episode_num = int(episode_param)
                    
                    season_info = next((s for s in series_data if s['season'] == season_num), None)
                    if not season_info:
                        return jsonify({
                            'status': 'error', 
                            'message': f'La temporada {season_num} no existe en TMDB.'
                        })
                    
                    if episode_num > season_info['episodes']:
                        return jsonify({
                            'status': 'error',
                            'message': f'El episodio {episode_num} no existe en la temporada {season_num}.'
                        })
                    
                    episode_url = f"https://embed69.org/f/{imdb_id}-{season_num}x{episode_num:02d}/"
                    links = extract_links_from_page(driver, episode_url, server_to_extract, video_language)
                    
                    if links is None:
                        return jsonify({
                            'status': 'error',
                            'message': f'La temporada {season_num}, episodio {episode_num} no está disponible.'
                        })
                    
                    processed_links = process_links_by_server(links)
                    final_results[f"Temporada {season_num}"] = {f"Episodio {episode_num}": processed_links}
                    
                    # Guardar Episodio en Supabase
                    if supabase and content_title:
                        try:
                            # En series, la clave única suele ser TMDB + Temporada + Episodio
                            existing = supabase.table("series").select("id").eq("id_tmdb", str(tmdb_id)).eq("temporada", season_num).eq("episodio", episode_num).execute()
                            if not existing.data:
                                links_dict = {}
                                for link in (processed_links if isinstance(processed_links, list) else []):
                                    srv_name = link.get('server', '').lower() if isinstance(link, dict) else ''
                                    srv_url = link.get('link', '') if isinstance(link, dict) else str(link)
                                    if srv_name: links_dict[srv_name] = srv_url

                                supabase.table("series").insert({
                                    "titulo": content_title,
                                    "id_tmdb": str(tmdb_id),
                                    "temporada": season_num,
                                    "episodio": episode_num,
                                    "vidhide": links_dict.get("vidhide"),
                                    "streamwish": links_dict.get("streamwish"),
                                    "filemoon": links_dict.get("filemoon"),
                                    "voe": links_dict.get("voe"),
                                    "poster": poster_url,
                                    "backdrop": backdrop_url,
                                    "descripcion": description
                                }).execute()
                        except Exception as e:
                            print(f"--- [DEBUG] Error Supabase Serie: {e} ---")

                    # Guardar en base de datos local (Serie - Episodio Especifico)
                    try:
                        from models import ExtractionTask, ScrapedLink
                        new_task = ExtractionTask(
                            tmdb_id=tmdb_id,
                            title=f"{content_title} - T{season_num}E{episode_num}",
                            poster_url=poster_url,
                            media_type='series',
                            season=season_num,
                            episode=episode_num,
                            status='completed',
                            is_auto=False,
                            results=final_results
                        )
                        db.session.add(new_task)
                        db.session.commit()
                        
                        if isinstance(processed_links, list):
                            for link_item in processed_links:
                                if isinstance(link_item, dict):
                                    scraped = ScrapedLink(
                                        task_id=new_task.id,
                                        server=link_item.get('server'),
                                        url=link_item.get('link'),
                                        link_type=link_item.get('link_type', 'embed'),
                                        language=link_item.get('language')
                                    )
                                    db.session.add(scraped)
                        db.session.commit()
                    except Exception as e:
                        print(f"--- [DEBUG] Error DB Local Serie: {e} ---")
                        db.session.rollback()
                elif season_param:
                    season_num = int(season_param)
                    season_info = next((s for s in series_data if s['season'] == season_num), None)
                    
                    if not season_info:
                        return jsonify({
                            'status': 'error',
                            'message': f'La temporada {season_num} no existe en TMDB.'
                        })
                    
                    season_episodes = {}
                    first_episode_url = f"https://embed69.org/f/{imdb_id}-{season_num}x01/"
                    first_episode_links = extract_links_from_page(driver, first_episode_url, server_to_extract, video_language)
                    
                    if first_episode_links is None:
                        return jsonify({
                            'status': 'error',
                            'message': f'La temporada {season_num} no está disponible.'
                        })
                    
                    season_episodes["Episodio 1"] = process_links_by_server(first_episode_links)
                    
                    for ep_num in range(2, season_info['episodes'] + 1):
                        if stop_extraction_flag:
                            final_results[f"Temporada {season_num}"] = season_episodes
                        
                        # Guardar Temporada Completa en DB Local
                        try:
                            from models import ExtractionTask, ScrapedLink
                            new_task = ExtractionTask(
                                tmdb_id=tmdb_id,
                                title=f"{content_title} - Temporada {season_num}",
                                poster_url=poster_url,
                                media_type='series',
                                season=season_num,
                                status='completed',
                                is_auto=False,
                                results=final_results
                            )
                            db.session.add(new_task)
                            db.session.commit()
                            
                            for ep_key, ep_links in season_episodes.items():
                                if isinstance(ep_links, list):
                                    for link_item in ep_links:
                                        if isinstance(link_item, dict):
                                            scraped = ScrapedLink(
                                                task_id=new_task.id,
                                                server=link_item.get('server'),
                                                url=link_item.get('link'),
                                                link_type=link_item.get('link_type', 'embed'),
                                                language=link_item.get('language')
                                            )
                                            db.session.add(scraped)
                            db.session.commit()
                        except Exception as e:
                            print(f"--- [DEBUG] Error DB Local Temporada: {e} ---")
                            db.session.rollback()
                            return jsonify({
                                'status': 'stopped',
                                'message': f'Extracción detenida. Se extrajeron {ep_num - 1} episodios.',
                                'data': final_results
                            })
                        
                        episode_url = f"https://embed69.org/f/{imdb_id}-{season_num}x{ep_num:02d}/"
                        links = extract_links_from_page(driver, episode_url, server_to_extract, video_language)
                        ep_links = process_links_by_server(links) if links else []
                        season_episodes[f"Episodio {ep_num}"] = ep_links
                        
                        # Guardar Episodio en Supabase (loop)
                        if supabase and content_title and links:
                            try:
                                existing = supabase.table("series").select("id").eq("id_tmdb", str(tmdb_id)).eq("temporada", season_num).eq("episodio", ep_num).execute()
                                if not existing.data:
                                    links_dict = {}
                                    for link in (links if isinstance(links, list) else []):
                                        srv_name = link.get('server', '').lower() if isinstance(link, dict) else ''
                                        srv_url = link.get('link', '') if isinstance(link, dict) else str(link)
                                        if srv_name: links_dict[srv_name] = srv_url
                                    
                                    supabase.table("series").insert({
                                        "titulo": content_title,
                                        "id_tmdb": str(tmdb_id),
                                        "temporada": season_num,
                                        "episodio": ep_num,
                                        "vidhide": links_dict.get("vidhide"),
                                        "streamwish": links_dict.get("streamwish"),
                                        "filemoon": links_dict.get("filemoon"),
                                        "voe": links_dict.get("voe"),
                                        "poster": poster_url,
                                        "backdrop": backdrop_url,
                                        "descripcion": description
                                    }).execute()
                            except: pass
                        time.sleep(1)
                    final_results[f"Temporada {season_num}"] = season_episodes
                else:
                    for season_info in series_data:
                        if stop_extraction_flag:
                            return jsonify({
                                'status': 'stopped',
                                'message': f'Extracción detenida. Se procesaron {len(final_results)} temporadas.',
                                'data': final_results
                            })
                        
                        season_num = season_info['season']
                        episode_count = season_info['episodes']
                        
                        first_episode_url = f"https://embed69.org/f/{imdb_id}-{season_num}x01/"
                        first_episode_links = extract_links_from_page(driver, first_episode_url, server_to_extract, video_language)
                        
                        if first_episode_links is None:
                            unavailable_seasons.append(season_num)
                            continue
                        
                        season_episodes = {}
                        ep1_links = process_links_by_server(first_episode_links)
                        season_episodes["Episodio 1"] = ep1_links

                        # Guardar Episodio 1 en Supabase (all seasons)
                        if supabase and content_title and first_episode_links:
                            try:
                                existing = supabase.table("series").select("id").eq("id_tmdb", str(tmdb_id)).eq("temporada", season_num).eq("episodio", 1).execute()
                                if not existing.data:
                                    links_dict = {}
                                    for link in (first_episode_links if isinstance(first_episode_links, list) else []):
                                        srv_name = link.get('server', '').lower() if isinstance(link, dict) else ''
                                        srv_url = link.get('link', '') if isinstance(link, dict) else str(link)
                                        if srv_name: links_dict[srv_name] = srv_url
                                    
                                    supabase.table("series").insert({
                                        "titulo": content_title,
                                        "id_tmdb": str(tmdb_id),
                                        "temporada": season_num,
                                        "episodio": 1,
                                        "vidhide": links_dict.get("vidhide"),
                                        "streamwish": links_dict.get("streamwish"),
                                        "filemoon": links_dict.get("filemoon"),
                                        "voe": links_dict.get("voe"),
                                        "poster": poster_url,
                                        "backdrop": backdrop_url,
                                        "descripcion": description
                                    }).execute()
                            except: pass
                        
                        for episode_num in range(2, episode_count + 1):
                            if stop_extraction_flag:
                                final_results[f"Temporada {season_num}"] = season_episodes
                        
                        # Guardar Temporada Completa en DB Local
                        try:
                            from models import ExtractionTask, ScrapedLink
                            new_task = ExtractionTask(
                                tmdb_id=tmdb_id,
                                title=f"{content_title} - Temporada {season_num}",
                                poster_url=poster_url,
                                media_type='series',
                                season=season_num,
                                status='completed',
                                is_auto=False,
                                results=final_results
                            )
                            db.session.add(new_task)
                            db.session.commit()
                            
                            for ep_key, ep_links in season_episodes.items():
                                if isinstance(ep_links, list):
                                    for link_item in ep_links:
                                        if isinstance(link_item, dict):
                                            scraped = ScrapedLink(
                                                task_id=new_task.id,
                                                server=link_item.get('server'),
                                                url=link_item.get('link'),
                                                link_type=link_item.get('link_type', 'embed'),
                                                language=link_item.get('language')
                                            )
                                            db.session.add(scraped)
                            db.session.commit()
                        except Exception as e:
                            print(f"--- [DEBUG] Error DB Local Temporada: {e} ---")
                            db.session.rollback()
                                return jsonify({
                                    'status': 'stopped',
                                    'message': f'Extracción detenida en Temporada {season_num}.',
                                    'data': final_results
                                })
                            
                            episode_url = f"https://embed69.org/f/{imdb_id}-{season_num}x{episode_num:02d}/"
                            links = extract_links_from_page(driver, episode_url, server_to_extract, video_language)
                            ep_links = process_links_by_server(links) if links else []
                            season_episodes[f"Episodio {episode_num}"] = ep_links

                            # Guardar Episodio en Supabase (all seasons loop)
                            if supabase and content_title and links:
                                try:
                                    existing = supabase.table("series").select("id").eq("id_tmdb", str(tmdb_id)).eq("temporada", season_num).eq("episodio", episode_num).execute()
                                    if not existing.data:
                                        links_dict = {}
                                        for link in (links if isinstance(links, list) else []):
                                            srv_name = link.get('server', '').lower() if isinstance(link, dict) else ''
                                            srv_url = link.get('link', '') if isinstance(link, dict) else str(link)
                                            if srv_name: links_dict[srv_name] = srv_url
                                        
                                        supabase.table("series").insert({
                                            "titulo": content_title,
                                            "id_tmdb": str(tmdb_id),
                                            "temporada": season_num,
                                            "episodio": episode_num,
                                            "vidhide": links_dict.get("vidhide"),
                                            "streamwish": links_dict.get("streamwish"),
                                            "filemoon": links_dict.get("filemoon"),
                                            "voe": links_dict.get("voe"),
                                            "poster": poster_url,
                                            "backdrop": backdrop_url,
                                            "descripcion": description
                                        }).execute()
                                except: pass
                            time.sleep(1)
                        final_results[f"Temporada {season_num}"] = season_episodes
                        
                        # Guardar Temporada Completa en DB Local
                        try:
                            from models import ExtractionTask, ScrapedLink
                            new_task = ExtractionTask(
                                tmdb_id=tmdb_id,
                                title=f"{content_title} - Temporada {season_num}",
                                poster_url=poster_url,
                                media_type='series',
                                season=season_num,
                                status='completed',
                                is_auto=False,
                                results=final_results
                            )
                            db.session.add(new_task)
                            db.session.commit()
                            
                            for ep_key, ep_links in season_episodes.items():
                                if isinstance(ep_links, list):
                                    for link_item in ep_links:
                                        if isinstance(link_item, dict):
                                            scraped = ScrapedLink(
                                                task_id=new_task.id,
                                                server=link_item.get('server'),
                                                url=link_item.get('link'),
                                                link_type=link_item.get('link_type', 'embed'),
                                                language=link_item.get('language')
                                            )
                                            db.session.add(scraped)
                            db.session.commit()
                        except Exception as e:
                            print(f"--- [DEBUG] Error DB Local Temporada: {e} ---")
                            db.session.rollback()
                        
            elif extraction_mode == 'full_season':
                if not season_param:
                    return jsonify({'status': 'error', 'message': 'Debes especificar el número de temporada.'})
                
                season_num = int(season_param)
                season_info = next((s for s in series_data if s['season'] == season_num), None)
                
                if not season_info:
                    return jsonify({
                        'status': 'error',
                        'message': f'La temporada {season_num} no existe en TMDB.'
                    })
                
                first_episode_url = f"https://embed69.org/f/{imdb_id}-{season_num}x01/"
                first_episode_links = extract_links_from_page(driver, first_episode_url, server_to_extract, video_language)
                
                if first_episode_links is None:
                    return jsonify({
                        'status': 'error',
                        'message': f'La temporada {season_num} no está disponible.'
                    })
                
                season_episodes = {}
                ep1_links = process_links_by_server(first_episode_links)
                season_episodes["Episodio 1"] = ep1_links

                # Guardar Episodio 1 en Supabase (full_season)
                if supabase and content_title and first_episode_links:
                    try:
                        existing = supabase.table("series").select("id").eq("id_tmdb", str(tmdb_id)).eq("temporada", season_num).eq("episodio", 1).execute()
                        if not existing.data:
                            links_dict = {}
                            for link in (first_episode_links if isinstance(first_episode_links, list) else []):
                                srv_name = link.get('server', '').lower() if isinstance(link, dict) else ''
                                srv_url = link.get('link', '') if isinstance(link, dict) else str(link)
                                if srv_name: links_dict[srv_name] = srv_url
                            
                            supabase.table("series").insert({
                                "titulo": content_title,
                                "id_tmdb": str(tmdb_id),
                                "temporada": season_num,
                                "episodio": 1,
                                "vidhide": links_dict.get("vidhide"),
                                "streamwish": links_dict.get("streamwish"),
                                "filemoon": links_dict.get("filemoon"),
                                "voe": links_dict.get("voe"),
                                "poster": poster_url,
                                "backdrop": backdrop_url,
                                "descripcion": description
                            }).execute()
                    except: pass
                
                for ep_num in range(2, season_info['episodes'] + 1):
                    if stop_extraction_flag:
                        final_results[f"Temporada {season_num}"] = season_episodes
                        
                        # Guardar Temporada Completa en DB Local
                        try:
                            from models import ExtractionTask, ScrapedLink
                            new_task = ExtractionTask(
                                tmdb_id=tmdb_id,
                                title=f"{content_title} - Temporada {season_num}",
                                poster_url=poster_url,
                                media_type='series',
                                season=season_num,
                                status='completed',
                                is_auto=False,
                                results=final_results
                            )
                            db.session.add(new_task)
                            db.session.commit()
                            
                            for ep_key, ep_links in season_episodes.items():
                                if isinstance(ep_links, list):
                                    for link_item in ep_links:
                                        if isinstance(link_item, dict):
                                            scraped = ScrapedLink(
                                                task_id=new_task.id,
                                                server=link_item.get('server'),
                                                url=link_item.get('link'),
                                                link_type=link_item.get('link_type', 'embed'),
                                                language=link_item.get('language')
                                            )
                                            db.session.add(scraped)
                            db.session.commit()
                        except Exception as e:
                            print(f"--- [DEBUG] Error DB Local Temporada: {e} ---")
                            db.session.rollback()
                        return jsonify({
                            'status': 'stopped',
                            'message': f'Extracción detenida.',
                            'data': final_results
                        })
                    
                    episode_url = f"https://embed69.org/f/{imdb_id}-{season_num}x{ep_num:02d}/"
                    links = extract_links_from_page(driver, episode_url, server_to_extract, video_language)
                    ep_links = process_links_by_server(links) if links else []
                    season_episodes[f"Episodio {ep_num}"] = ep_links

                    # Guardar Episodio en Supabase (full_season loop)
                    if supabase and content_title and links:
                        try:
                            existing = supabase.table("series").select("id").eq("id_tmdb", str(tmdb_id)).eq("temporada", season_num).eq("episodio", ep_num).execute()
                            if not existing.data:
                                links_dict = {}
                                for link in (links if isinstance(links, list) else []):
                                    srv_name = link.get('server', '').lower() if isinstance(link, dict) else ''
                                    srv_url = link.get('link', '') if isinstance(link, dict) else str(link)
                                    if srv_name: links_dict[srv_name] = srv_url
                                
                                supabase.table("series").insert({
                                    "titulo": content_title,
                                    "id_tmdb": str(tmdb_id),
                                    "temporada": season_num,
                                    "episodio": ep_num,
                                    "vidhide": links_dict.get("vidhide"),
                                    "streamwish": links_dict.get("streamwish"),
                                    "filemoon": links_dict.get("filemoon"),
                                    "voe": links_dict.get("voe"),
                                    "poster": poster_url,
                                    "backdrop": backdrop_url,
                                    "descripcion": description
                                }).execute()
                        except: pass
                    time.sleep(1)
                final_results[f"Temporada {season_num}"] = season_episodes
                
            elif extraction_mode == 'season_range':
                if not season_start or not season_end:
                    return jsonify({'status': 'error', 'message': 'Debes especificar el rango de temporadas.'})
                
                start = int(season_start)
                end = int(season_end)
                
                if start > end:
                    return jsonify({'status': 'error', 'message': 'La temporada inicial debe ser menor o igual a la final.'})
                
                for season_info in series_data:
                    season_num = season_info['season']
                    if start <= season_num <= end:
                        if stop_extraction_flag:
                            return jsonify({
                                'status': 'stopped',
                                'message': f'Extracción detenida.',
                                'data': final_results
                            })
                        
                        first_episode_url = f"https://embed69.org/f/{imdb_id}-{season_num}x01/"
                        first_episode_links = extract_links_from_page(driver, first_episode_url, server_to_extract, video_language)
                        
                        if first_episode_links is None:
                            unavailable_seasons.append(season_num)
                            continue
                        
                        season_episodes = {}
                        ep1_links = process_links_by_server(first_episode_links)
                        season_episodes["Episodio 1"] = ep1_links

                        # Guardar Episodio 1 en Supabase (range)
                        if supabase and content_title and first_episode_links:
                            try:
                                existing = supabase.table("series").select("id").eq("id_tmdb", str(tmdb_id)).eq("temporada", season_num).eq("episodio", 1).execute()
                                if not existing.data:
                                    links_dict = {}
                                    for link in (first_episode_links if isinstance(first_episode_links, list) else []):
                                        srv_name = link.get('server', '').lower() if isinstance(link, dict) else ''
                                        srv_url = link.get('link', '') if isinstance(link, dict) else str(link)
                                        if srv_name: links_dict[srv_name] = srv_url
                                    
                                    supabase.table("series").insert({
                                        "titulo": content_title,
                                        "id_tmdb": str(tmdb_id),
                                        "temporada": season_num,
                                        "episodio": 1,
                                        "vidhide": links_dict.get("vidhide"),
                                        "streamwish": links_dict.get("streamwish"),
                                        "filemoon": links_dict.get("filemoon"),
                                        "voe": links_dict.get("voe"),
                                        "poster": poster_url,
                                        "backdrop": backdrop_url,
                                        "descripcion": description
                                    }).execute()
                            except: pass
                        
                        for ep_num in range(2, season_info['episodes'] + 1):
                            if stop_extraction_flag:
                                final_results[f"Temporada {season_num}"] = season_episodes
                        
                        # Guardar Temporada Completa en DB Local
                        try:
                            from models import ExtractionTask, ScrapedLink
                            new_task = ExtractionTask(
                                tmdb_id=tmdb_id,
                                title=f"{content_title} - Temporada {season_num}",
                                poster_url=poster_url,
                                media_type='series',
                                season=season_num,
                                status='completed',
                                is_auto=False,
                                results=final_results
                            )
                            db.session.add(new_task)
                            db.session.commit()
                            
                            for ep_key, ep_links in season_episodes.items():
                                if isinstance(ep_links, list):
                                    for link_item in ep_links:
                                        if isinstance(link_item, dict):
                                            scraped = ScrapedLink(
                                                task_id=new_task.id,
                                                server=link_item.get('server'),
                                                url=link_item.get('link'),
                                                link_type=link_item.get('link_type', 'embed'),
                                                language=link_item.get('language')
                                            )
                                            db.session.add(scraped)
                            db.session.commit()
                        except Exception as e:
                            print(f"--- [DEBUG] Error DB Local Temporada: {e} ---")
                            db.session.rollback()
                                return jsonify({
                                    'status': 'stopped',
                                    'message': f'Extracción detenida.',
                                    'data': final_results
                                })
                            
                            episode_url = f"https://embed69.org/f/{imdb_id}-{season_num}x{ep_num:02d}/"
                            links = extract_links_from_page(driver, episode_url, server_to_extract, video_language)
                            ep_links = process_links_by_server(links) if links else []
                            season_episodes[f"Episodio {ep_num}"] = ep_links

                            # Guardar Episodio en Supabase (range loop)
                            if supabase and content_title and links:
                                try:
                                    existing = supabase.table("series").select("id").eq("id_tmdb", str(tmdb_id)).eq("temporada", season_num).eq("episodio", ep_num).execute()
                                    if not existing.data:
                                        links_dict = {}
                                        for link in (links if isinstance(links, list) else []):
                                            srv_name = link.get('server', '').lower() if isinstance(link, dict) else ''
                                            srv_url = link.get('link', '') if isinstance(link, dict) else str(link)
                                            if srv_name: links_dict[srv_name] = srv_url
                                        
                                        supabase.table("series").insert({
                                            "titulo": content_title,
                                            "id_tmdb": str(tmdb_id),
                                            "temporada": season_num,
                                            "episodio": ep_num,
                                            "vidhide": links_dict.get("vidhide"),
                                            "streamwish": links_dict.get("streamwish"),
                                            "filemoon": links_dict.get("filemoon"),
                                            "voe": links_dict.get("voe"),
                                            "poster": poster_url,
                                            "backdrop": backdrop_url,
                                            "descripcion": description
                                        }).execute()
                                except: pass
                            time.sleep(1)
                        final_results[f"Temporada {season_num}"] = season_episodes
                        
                        # Guardar Temporada Completa en DB Local
                        try:
                            from models import ExtractionTask, ScrapedLink
                            new_task = ExtractionTask(
                                tmdb_id=tmdb_id,
                                title=f"{content_title} - Temporada {season_num}",
                                poster_url=poster_url,
                                media_type='series',
                                season=season_num,
                                status='completed',
                                is_auto=False,
                                results=final_results
                            )
                            db.session.add(new_task)
                            db.session.commit()
                            
                            for ep_key, ep_links in season_episodes.items():
                                if isinstance(ep_links, list):
                                    for link_item in ep_links:
                                        if isinstance(link_item, dict):
                                            scraped = ScrapedLink(
                                                task_id=new_task.id,
                                                server=link_item.get('server'),
                                                url=link_item.get('link'),
                                                link_type=link_item.get('link_type', 'embed'),
                                                language=link_item.get('language')
                                            )
                                            db.session.add(scraped)
                            db.session.commit()
                        except Exception as e:
                            print(f"--- [DEBUG] Error DB Local Temporada: {e} ---")
                            db.session.rollback()
        else:
            print("--- [DEBUG] Modo película ---")
            movie_url = f"https://embed69.org/f/{imdb_id}/"
            links = extract_links_from_page(driver, movie_url, server_to_extract, video_language)
            
            if links is None:
                return jsonify({
                    'status': 'error',
                    'message': 'Esta película no está disponible para extraer enlaces.'
                })
            
            processed_links = process_links_by_server(links)
            final_results["Película"] = processed_links
            
            # Guardar Película en Supabase
            if supabase and content_title:
                try:
                    existing = supabase.table("peliculas").select("id").eq("id_tmdb", str(tmdb_id)).execute()
                    if not existing.data:
                        links_dict = {}
                        for link in (links if isinstance(links, list) else []):
                            srv_name = link.get('server', '').lower() if isinstance(link, dict) else ''
                            srv_url = link.get('link', '') if isinstance(link, dict) else str(link)
                            if srv_name: links_dict[srv_name] = srv_url

                        supabase.table("peliculas").insert({
                            "titulo": content_title,
                            "id_tmdb": str(tmdb_id),
                            "vidhide": links_dict.get("vidhide"),
                            "streamwish": links_dict.get("streamwish"),
                            "filemoon": links_dict.get("filemoon"),
                            "voe": links_dict.get("voe"),
                            "poster": poster_url,
                            "backdrop": backdrop_url,
                            "descripcion": description
                        }).execute()
                        print(f"--- [DEBUG] Guardado en Supabase (Pelicula): {content_title} ---")
                except Exception as e:
                    print(f"--- [DEBUG] Error Supabase Pelicula: {e} ---")

        print(f"--- [DEBUG] RESULTADO FINAL A ENVIAR: {final_results} ---")
        
        if source_site == 'both' and cuevana_results:
            for key, value in cuevana_results.items():
                cuevana_key = f"{key} (Cuevana)" if "(Cuevana)" not in key else key
                final_results[cuevana_key] = value
            print(f"--- [DEBUG] Resultados combinados con Cuevana: {len(cuevana_results)} secciones adicionales ---")
        
        response_data = {
            'status': 'success', 
            'data': final_results,
            'poster': poster_url,
            'title': content_title
        }

        # Guardar en base de datos local (Pelicula)
        if not is_series:
            try:
                from models import ExtractionTask, ScrapedLink
                new_task = ExtractionTask(
                    tmdb_id=tmdb_id,
                    title=content_title,
                    poster_url=poster_url,
                    media_type='movie',
                    status='completed',
                    is_auto=False,
                    results=final_results
                )
                db.session.add(new_task)
                db.session.commit()
                
                # Guardar links individuales
                for server_key, links_list in final_results.items():
                    if isinstance(links_list, list):
                        for link_item in links_list:
                            if isinstance(link_item, dict):
                                scraped = ScrapedLink(
                                    task_id=new_task.id,
                                    server=link_item.get('server'),
                                    url=link_item.get('link'),
                                    link_type=link_item.get('link_type', 'embed'),
                                    language=link_item.get('language')
                                )
                                db.session.add(scraped)
                db.session.commit()
            except Exception as e:
                print(f"--- [DEBUG] Error guardando en DB local: {e} ---")
                db.session.rollback()
        
        if unavailable_seasons:
            seasons_list = ", ".join([str(s) for s in unavailable_seasons])
            response_data['warning'] = f'Las siguientes temporadas no están disponibles: {seasons_list}'
        
        if not any(final_results.values()):
            if cuevana_results:
                response_data['data'] = cuevana_results
            else:
                response_data['message'] = 'El proceso terminó, pero no se encontraron enlaces.'
        
        return jsonify(response_data)

    except Exception as e:
        print(f"--- [DEBUG] ERROR CRÍTICO EN EL SERVIDOR: {e} ---")
        return jsonify({'status': 'error', 'message': f'Ocurrió un error crítico: {str(e)}'})
    finally:
        if driver:
            print("--- [DEBUG] Cerrando navegador ---")
            driver.quit()
        print("========= FIN DE LA PETICIÓN =========\n")

@app.route('/extract_tmdb', methods=['POST'])
def extract_tmdb():
    print("\n========= NUEVA PETICIÓN DE EXTRACCIÓN TMDB =========")
    
    tmdb_id = request.form.get('tmdb_id')
    is_series = request.form.get('type') == 'series'
    language = request.form.get('language', 'es-MX')
    
    if not tmdb_id:
        return jsonify({'status': 'error', 'message': 'El ID de TMDB es obligatorio.'})
    
    TMDB_API_KEY = '32e5e53999e380a0291d66fb304153fe'
    
    try:
        tmdb_data = get_tmdb_data(tmdb_id, TMDB_API_KEY, is_series, language)
        
        if not tmdb_data:
            return jsonify({'status': 'error', 'message': 'No se pudo obtener la información de TMDB.'})
        
        return jsonify({
            'status': 'success',
            'data': tmdb_data,
            'is_series': is_series
        })
        
    except Exception as e:
        print(f"--- [DEBUG] ERROR CRÍTICO EN EXTRACCIÓN TMDB: {e} ---")
        return jsonify({
            'status': 'error',
            'message': f'Ocurrió un error: {str(e)}'
        })

@app.route('/search_tmdb', methods=['GET'])
def search_tmdb():
    query = request.args.get('query', '')
    media_type = request.args.get('type', 'multi')
    
    if not query or len(query) < 2:
        return jsonify({'status': 'success', 'results': []})
    
    TMDB_API_KEY = '32e5e53999e380a0291d66fb304153fe'
    
    try:
        if media_type == 'multi':
            url = f"https://api.themoviedb.org/3/search/multi?api_key={TMDB_API_KEY}&language=es-MX&query={query}&page=1"
        elif media_type == 'movie':
            url = f"https://api.themoviedb.org/3/search/movie?api_key={TMDB_API_KEY}&language=es-MX&query={query}&page=1"
        else:
            url = f"https://api.themoviedb.org/3/search/tv?api_key={TMDB_API_KEY}&language=es-MX&query={query}&page=1"
        
        response = requests.get(url)
        response.raise_for_status()
        data = response.json()
        
        results = []
        for item in data.get('results', [])[:10]:
            if item.get('media_type') == 'person':
                continue
            
            media_type_result = item.get('media_type', media_type if media_type != 'multi' else 'movie')
            # Forzamos es-MX y priorizamos campos en español
            title = item.get('title') or item.get('name') or item.get('original_title') or item.get('original_name') or 'Sin título'
            year = ''
            
            if item.get('release_date'):
                year = item['release_date'][:4]
            elif item.get('first_air_date'):
                year = item['first_air_date'][:4]
            
            results.append({
                'id': item['id'],
                'title': title,
                'year': year,
                'media_type': 'series' if media_type_result == 'tv' else 'movie',
                'poster_path': f"https://image.tmdb.org/t/p/w92{item['poster_path']}" if item.get('poster_path') else None
            })
        
        return jsonify({'status': 'success', 'results': results})
        
    except Exception as e:
        print(f"--- [DEBUG] ERROR EN BÚSQUEDA TMDB: {e} ---")
        return jsonify({'status': 'error', 'message': str(e)})

@app.route('/extract_direct', methods=['POST'])
def extract_direct():
    """
    Extrae el enlace directo .mp4 o .m3u8 de un enlace de servidor embed.
    Ahora con fallback automático a anti-detección si el método normal falla.
    """
    print("\n========= NUEVA PETICIÓN DE EXTRACCIÓN DIRECTA =========")
    
    embed_url = request.form.get('embed_url')
    server_name = request.form.get('server_name', 'unknown')
    prefer_mp4 = request.form.get('prefer_mp4', 'true').lower() == 'true'
    use_antidetect = request.form.get('use_antidetect', 'false').lower() == 'true'
    
    print(f"--- [DEBUG] Embed URL: {embed_url}, Server: {server_name}, Prefer MP4: {prefer_mp4} ---")
    
    if not embed_url:
        return jsonify({'status': 'error', 'message': 'URL del embed es obligatoria.'})
    
    # Si el usuario pidió anti-detección directamente, usarla
    if use_antidetect:
        print("--- [DEBUG] Usando anti-detección por solicitud del usuario ---")
        try:
            result = asyncio.run(extract_direct_link_anti_detect(embed_url, server_name))
            print(f"--- [DEBUG] Resultado anti-detection: {result} ---")
            return jsonify(result)
        except Exception as e:
            print(f"--- [DEBUG] ERROR en anti-detection: {e} ---")
            return jsonify({
                'status': 'error',
                'message': f'Error en anti-detection: {str(e)}',
                'server': server_name
            })
    
    driver = None
    
    try:
        print("--- [DEBUG] Iniciando navegador con logging de rendimiento ---")
        driver = create_driver_with_logging()
        
        result = extract_direct_link_improved(driver, embed_url, server_name, prefer_mp4)
        
        print(f"--- [DEBUG] Resultado de extracción directa: {result} ---")
        
        # Si el método normal falló, intentar con anti-detección automáticamente
        if result.get('status') == 'error' and 'anti-scraping' in result.get('message', '').lower():
            print("--- [DEBUG] Método normal falló, intentando con anti-detección ---")
            if driver:
                try:
                    driver.quit()
                except:
                    pass
                driver = None
            
            try:
                anti_result = asyncio.run(extract_direct_link_anti_detect(embed_url, server_name))
                print(f"--- [DEBUG] Resultado anti-detection fallback: {anti_result} ---")
                if anti_result.get('status') == 'success':
                    return jsonify(anti_result)
                else:
                    result['note'] = 'Se intentó anti-detección pero también falló. El servidor puede tener protección muy fuerte.'
            except Exception as e:
                print(f"--- [DEBUG] Error en fallback anti-detection: {e} ---")
                result['note'] = f'Se intentó anti-detección pero falló: {str(e)}'
        
        return jsonify(result)
        
    except Exception as e:
        print(f"--- [DEBUG] ERROR CRÍTICO EN EXTRACCIÓN DIRECTA: {e} ---")
        return jsonify({
            'status': 'error',
            'message': f'Error al extraer enlace directo: {str(e)}',
            'server': server_name
        })
    finally:
        if driver:
            print("--- [DEBUG] Cerrando navegador ---")
            try:
                driver.quit()
            except:
                pass
        print("========= FIN DE PETICIÓN DIRECTA =========\n")

@app.route('/extract_direct_batch', methods=['POST'])
def extract_direct_batch():
    """
    Extrae enlaces directos de múltiples URLs de embed.
    """
    print("\n========= NUEVA PETICIÓN DE EXTRACCIÓN DIRECTA EN LOTE =========")
    
    data = request.get_json()
    links = data.get('links', [])
    prefer_mp4 = data.get('prefer_mp4', True)
    
    if not links:
        return jsonify({'status': 'error', 'message': 'No se proporcionaron enlaces.'})
    
    print(f"--- [DEBUG] Procesando {len(links)} enlaces ---")
    
    driver = None
    results = []
    
    try:
        print("--- [DEBUG] Iniciando navegador para extracción en lote ---")
        driver = create_driver_with_logging()
        
        for link_data in links:
            embed_url = link_data.get('url')
            server_name = link_data.get('server', 'unknown')
            
            print(f"--- [DEBUG] Procesando: {embed_url} ({server_name}) ---")
            
            result = extract_direct_link_improved(driver, embed_url, server_name, prefer_mp4)
            result['original_url'] = embed_url
            results.append(result)
            
            time.sleep(1)
        
        return jsonify({
            'status': 'success',
            'results': results
        })
        
    except Exception as e:
        print(f"--- [DEBUG] ERROR EN EXTRACCIÓN EN LOTE: {e} ---")
        return jsonify({
            'status': 'error',
            'message': f'Error en extracción en lote: {str(e)}',
            'results': results
        })
    finally:
        if driver:
            print("--- [DEBUG] Cerrando navegador ---")
            try:
                driver.quit()
            except:
                pass
        print("========= FIN DE PETICIÓN EN LOTE =========\n")

async def extract_direct_link_anti_detect(embed_url: str, server_name: str) -> dict:
    """
    Extrae enlace directo usando anti-detection extremo con Playwright
    """
    scraper = AntiDetectScraper(headless=True, debug=True)
    
    try:
        await scraper.init_browser()
        m3u8_urls, metadata = await scraper.extract_m3u8_from_page(embed_url)
        
        if m3u8_urls:
            mp4_urls = [u for u in m3u8_urls if '.mp4' in u.lower()]
            best_url = mp4_urls[0] if mp4_urls else m3u8_urls[0]
            
            video_type = 'mp4' if '.mp4' in best_url.lower() else 'm3u8'
            
            if 'best_url' in locals() and best_url:
                cookies = await scraper.context.cookies()
                referer = scraper.page.url
                origin = f"{urlparse(embed_url).scheme}://{urlparse(embed_url).netloc}"
            else:
                cookies = []
                referer = embed_url
                origin = f"{urlparse(embed_url).scheme}://{urlparse(embed_url).netloc}"
            
            return {
                'status': 'success',
                'direct_link': best_url,
                'type': video_type,
                'server': server_name,
                'referer': referer,
                'origin': origin,
                'cookies': cookies,
                'all_links': [{'url': u, 'type': 'mp4' if '.mp4' in u else 'm3u8'} for u in m3u8_urls],
                'note': 'Extraido con anti-deteccion avanzada (Playwright)'
            }
        else:
            return {
                'status': 'error',
                'message': 'No se encontro video (posible proteccion anti-bot activa)',
                'server': server_name
            }
    
    except Exception as e:
        return {
            'status': 'error',
            'message': f'Error: {str(e)}',
            'server': server_name
        }
    finally:
        await scraper.close()


@app.route('/enqueue_extraction', methods=['POST'])
def enqueue_extraction():
    global stop_auto_extraction_flag
    tmdb_id = request.form.get('tmdb_id')
    media_type = request.form.get('type', 'movie')
    season = request.form.get('season')
    episode = request.form.get('episode')
    is_auto = request.form.get('is_auto') == 'true'
    year = request.form.get('year')
    
    if is_auto:
        stop_auto_extraction_flag = False
    
    if not is_auto and not tmdb_id:
        return jsonify({'status': 'error', 'message': 'TMDB ID is required for individual extraction'})
    
    task = models.ExtractionTask(
        tmdb_id=tmdb_id,
        media_type=media_type,
        season=int(season) if season else None,
        episode=int(episode) if episode else None,
        status='pending',
        is_auto=is_auto,
        year=int(year) if year else None
    )
    db.session.add(task)
    db.session.commit()
    
    return jsonify({'status': 'success', 'task_id': task.id})

@app.route('/tasks', methods=['GET'])
def list_tasks():
    tasks = models.ExtractionTask.query.order_by(models.ExtractionTask.created_at.desc()).all()
    return jsonify([{
        'id': t.id,
        'tmdb_id': t.tmdb_id,
        'title': t.title,
        'poster_url': t.poster_url,
        'media_type': t.media_type,
        'status': t.status,
        'created_at': t.created_at.isoformat(),
        'results': t.results
    } for t in tasks])

@app.route('/task_status/<int:task_id>', methods=['GET'])
def task_status(task_id):
    task = models.ExtractionTask.query.get_or_404(task_id)
    return jsonify({
        'status': task.status,
        'tmdb_id': task.tmdb_id,
        'results': task.results,
        'error': task.last_error
    })


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)

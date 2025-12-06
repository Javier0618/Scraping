# app.py
import undetected_chromedriver as uc
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException
import requests
import json
import time
from flask import Flask, request, jsonify, render_template, Response, stream_with_context
from urllib.parse import urlparse, urljoin, quote
import re

# --- Inicialización de Flask ---
app = Flask(__name__)

stop_extraction_flag = False

# --- Funciones del Scraper (con más logging) ---

def get_imdb_id_from_tmdb(tmdb_id, api_key, is_series):
    print(f"--- [DEBUG] Buscando IMDB ID para TMDB ID: {tmdb_id} (Es serie: {is_series}) ---")
    media_type = 'tv' if is_series else 'movie'
    url = f"https://api.themoviedb.org/3/{media_type}/{tmdb_id}/external_ids?api_key={api_key}"
    try:
        response = requests.get(url)
        response.raise_for_status()
        data = response.json()
        imdb_id = data.get('imdb_id')
        print(f"--- [DEBUG] Respuesta de TMDB (IMDB): {imdb_id} ---")
        return imdb_id
    except requests.exceptions.RequestException as e:
        print(f"--- [DEBUG] ERROR consultando TMDB para IMDB: {e} ---")
        return None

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
                    "episodes": season['episode_count']
                })
        print(f"--- [DEBUG] Estructura de series encontrada: {series_structure} ---")
        return series_structure
    except requests.exceptions.RequestException as e:
        print(f"--- [DEBUG] ERROR consultando TMDB para episodios: {e} ---")
        return None

def extract_links_from_page(driver, url, servers_to_extract, video_language='LAT'):
    print(f"--- [DEBUG] Extrayendo enlaces de: {url} (Idioma: {video_language}) ---")
    found_links = []
    try:
        driver.get(url)
        wait = WebDriverWait(driver, 20)
        
        try:
            # Verificar si hay un mensaje de error o página no encontrada
            page_source = driver.page_source.lower()
            if 'not found' in page_source or '404' in page_source or 'no existe' in page_source:
                print(f"--- [DEBUG] Página no encontrada (404): {url} ---")
                return None  # Retornar None para indicar que la página no existe
        except:
            pass
        
        wait.until(lambda d: d.execute_script("return typeof dataLink !== 'undefined' && dataLink.length > 0;"))
        print(f"--- [DEBUG] dataLink encontrado en {url} ---")
        
        encrypted_data = driver.execute_script("return dataLink;")
        print(f"--- [DEBUG] encrypted_data (crudo): {encrypted_data} ---")
        
        # Procesar la lista de servidores a extraer
        target_servers = []
        if servers_to_extract:
            if isinstance(servers_to_extract, str):
                # Si es una cadena, separar por comas
                target_servers = [s.strip().lower() for s in servers_to_extract.split(',')]
            elif isinstance(servers_to_extract, list):
                # Si ya es una lista, convertir a minúsculas
                target_servers = [s.strip().lower() for s in servers_to_extract]
        
        print(f"--- [DEBUG] Servidores objetivo: {target_servers} ---")
        
        for lang_data in encrypted_data:
            current_language = lang_data.get('video_language', '')
            
            # Skip if language doesn't match
            if video_language and current_language != video_language:
                continue
            
            for server in lang_data.get('sortedEmbeds', []):
                server_name = server.get('servername', '').lower()
                
                # Filtrar por servidor si se especificó uno
                if target_servers and server_name not in target_servers:
                    continue
                
                # Intentar extraer el enlace directamente
                link_data = server.get('link', {})
                video_link = ''
                
                # El enlace puede estar en diferentes formatos
                if isinstance(link_data, dict):
                    video_link = link_data.get('link', '')
                elif isinstance(link_data, str):
                    video_link = link_data
                
                if video_link and video_link.startswith('http'):
                    # El enlace ya está disponible en texto plano
                    found_links.append({
                        "server": server_name,
                        "link": video_link,
                        "language": current_language
                    })
                    print(f"--- [DEBUG] Enlace directo encontrado para {server_name} ({current_language}): {video_link} ---")
        
        # Si encontramos enlaces directos, retornarlos
        if found_links:
            print(f"--- [DEBUG] Enlaces finales extraídos para {url}: {found_links} ---")
            return found_links
        
        print("--- [DEBUG] No se encontraron enlaces directos, intentando descifrar... ---")
        encrypted_links = []
        link_map = []
        
        for lang_data in encrypted_data:
            current_language = lang_data.get('video_language', '')
            
            # Skip if language doesn't match
            if video_language and current_language != video_language:
                continue
                
            for server in lang_data.get('sortedEmbeds', []):
                server_name = server.get('servername', '').lower()
                
                # Filtrar por servidor si se especificó uno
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
            
            // Verificar si la función decryptLinks existe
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
            print("--- [DEBUG] ERROR: El resultado del descifrado es una lista vacía. La web podría estar bloqueando el descifrado. ---")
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
                    "language": info['language']
                })
                    
        print(f"--- [DEBUG] Enlaces finales extraídos para {url}: {found_links} ---")
        return found_links
    except (TimeoutException, Exception) as e:
        print(f"--- [DEBUG] ERROR extrayendo de {url}: {e} ---")
        return None

def get_tmdb_data(tmdb_id, api_key, is_series, language='es-MX'):
    """Extract description, posters, backdrops, and episode images from TMDB"""
    print(f"--- [DEBUG] Extrayendo datos de TMDB para ID: {tmdb_id} (Es serie: {is_series}, Idioma: {language}) ---")
    
    media_type = 'tv' if is_series else 'movie'
    base_url = f"https://api.themoviedb.org/3/{media_type}/{tmdb_id}"
    
    try:
        # Get basic info (description)
        info_url = f"{base_url}?api_key={api_key}&language={language}"
        info_response = requests.get(info_url)
        info_response.raise_for_status()
        info_data = info_response.json()
        
        description = info_data.get('overview', 'No hay descripción disponible')
        
        # Get images (posters and backdrops)
        images_url = f"{base_url}/images?api_key={api_key}&include_image_language={language},null"
        images_response = requests.get(images_url)
        images_response.raise_for_status()
        images_data = images_response.json()
        
        posters = []
        for poster in images_data.get('posters', []):
            posters.append(f"https://image.tmdb.org/t/p/original{poster['file_path']}")
        
        backdrops = []
        for backdrop in images_data.get('backdrops', []):
            backdrops.append(f"https://image.tmdb.org/t/p/original{backdrop['file_path']}")
        
        result = {
            'description': description,
            'posters': posters,
            'backdrops': backdrops
        }
        
        # If series, get episode images
        if is_series:
            episode_images = {}
            series_info = get_series_info_from_tmdb(tmdb_id, api_key)
            
            if series_info:
                for season_info in series_info:
                    season_num = season_info['season']
                    episode_count = season_info['episodes']
                    
                    # Get season details to get episode images
                    season_url = f"{base_url}/season/{season_num}?api_key={api_key}&language={language}"
                    season_response = requests.get(season_url)
                    
                    if season_response.status_code == 200:
                        season_data = season_response.json()
                        
                        for episode in season_data.get('episodes', []):
                            ep_num = episode['episode_number']
                            still_path = episode.get('still_path')
                            
                            if still_path:
                                season_key = f"Temporada {season_num}"
                                if season_key not in episode_images:
                                    episode_images[season_key] = {}
                                
                                episode_images[season_key][f"Episodio {ep_num}"] = f"https://image.tmdb.org/t/p/original{still_path}"
            
            result['episode_images'] = episode_images
        
        print(f"--- [DEBUG] Datos TMDB extraídos: {len(posters)} posters, {len(backdrops)} backdrops ---")
        return result
        
    except requests.exceptions.RequestException as e:
        print(f"--- [DEBUG] ERROR consultando TMDB para datos: {e} ---")
        return None

# --- Rutas de la Aplicación Web ---

@app.route('/stop_extraction', methods=['POST'])
def stop_extraction():
    global stop_extraction_flag
    stop_extraction_flag = True
    print("--- [DEBUG] STOP EXTRACTION solicitado por el usuario ---")
    return jsonify({'status': 'success', 'message': 'Detención solicitada'})

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/extract', methods=['POST'])
def extract():
    global stop_extraction_flag
    stop_extraction_flag = False
    
    print("\n========= NUEVA PETICIÓN DE EXTRACCIÓN =========")
    tmdb_id = request.form.get('tmdb_id')
    is_series = request.form.get('type') == 'series'
    server_to_extract = request.form.get('server', '')
    video_language = request.form.get('video_language', 'LAT')
    
    extraction_mode = request.form.get('extraction_mode', 'specific')
    season_param = request.form.get('season', '')
    episode_param = request.form.get('episode', '')
    season_start = request.form.get('season_start', '')
    season_end = request.form.get('season_end', '')
    
    print(f"--- [DEBUG] Formulario recibido: TMDB_ID={tmdb_id}, Type={is_series}, Server={server_to_extract}, Language={video_language} ---")
    print(f"--- [DEBUG] Modo de extracción: {extraction_mode}, Season={season_param}, Episode={episode_param}, Range={season_start}-{season_end} ---")
    
    if not tmdb_id:
        return jsonify({'status': 'error', 'message': 'El ID de TMDB es obligatorio.'})

    TMDB_API_KEY = '32e5e53999e380a0291d66fb304153fe'
    driver = None
    
    try:
        imdb_id = get_imdb_id_from_tmdb(tmdb_id, TMDB_API_KEY, is_series)
        if not imdb_id:
            return jsonify({'status': 'error', 'message': 'No se encontró el ID de IMDB para este título.'})

        print("--- [DEBUG] Iniciando navegador de Selenium ---")
        options = uc.ChromeOptions()
        options.add_argument('--headless')
        driver = uc.Chrome(options=options)

        final_results = {}
        unavailable_seasons = []

        if is_series:
            series_data = get_series_info_from_tmdb(tmdb_id, TMDB_API_KEY)
            if not series_data:
                return jsonify({'status': 'error', 'message': 'No se pudo obtener la información de los episodios.'})
            
            if extraction_mode == 'specific':
                # Modo episodio específico
                if season_param and episode_param:
                    # Extraer un episodio específico
                    season_num = int(season_param)
                    episode_num = int(episode_param)
                    
                    season_info = next((s for s in series_data if s['season'] == season_num), None)
                    if not season_info:
                        return jsonify({
                            'status': 'error', 
                            'message': f'La temporada {season_num} no existe en TMDB. Temporadas disponibles: {", ".join([str(s["season"]) for s in series_data])}'
                        })
                    
                    if episode_num > season_info['episodes']:
                        return jsonify({
                            'status': 'error',
                            'message': f'El episodio {episode_num} no existe en la temporada {season_num}. Esta temporada tiene {season_info["episodes"]} episodios.'
                        })
                    
                    episode_url = f"https://embed69.org/f/{imdb_id}-{season_num}x{episode_num:02d}/"
                    links = extract_links_from_page(driver, episode_url, server_to_extract, video_language)
                    
                    if links is None:
                        return jsonify({
                            'status': 'error',
                            'message': f'La temporada {season_num}, episodio {episode_num} no está disponible para extraer enlaces.'
                        })
                    
                    # Procesar los enlaces para mostrarlos correctamente
                    processed_links = process_links_by_server(links)
                    final_results[f"Temporada {season_num}"] = {f"Episodio {episode_num}": processed_links}
                elif season_param:
                    # Extraer toda una temporada específica
                    season_num = int(season_param)
                    season_info = next((s for s in series_data if s['season'] == season_num), None)
                    
                    if not season_info:
                        return jsonify({
                            'status': 'error',
                            'message': f'La temporada {season_num} no existe en TMDB. Temporadas disponibles: {", ".join([str(s["season"]) for s in series_data])}'
                        })
                    
                    season_episodes = {}
                    first_episode_url = f"https://embed69.org/f/{imdb_id}-{season_num}x01/"
                    first_episode_links = extract_links_from_page(driver, first_episode_url, server_to_extract, video_language)
                    
                    if first_episode_links is None:
                        return jsonify({
                            'status': 'error',
                            'message': f'La temporada {season_num} no está disponible en embed69.org para extraer enlaces.'
                        })
                    
                    # Procesar los enlaces para mostrarlos correctamente
                    season_episodes["Episodio 1"] = process_links_by_server(first_episode_links)
                    
                    for ep_num in range(2, season_info['episodes'] + 1):
                        if stop_extraction_flag:
                            print(f"--- [DEBUG] Extracción detenida en Temporada {season_num}, Episodio {ep_num} ---")
                            final_results[f"Temporada {season_num}"] = season_episodes
                            return jsonify({
                                'status': 'stopped',
                                'message': f'Extracción detenida. Se extrajeron {ep_num - 1} de {season_info["episodes"]} episodios.',
                                'data': final_results
                            })
                        
                        episode_url = f"https://embed69.org/f/{imdb_id}-{season_num}x{ep_num:02d}/"
                        links = extract_links_from_page(driver, episode_url, server_to_extract, video_language)
                        season_episodes[f"Episodio {ep_num}"] = process_links_by_server(links) if links and links is not None else []
                        time.sleep(1)
                    final_results[f"Temporada {season_num}"] = season_episodes
                else:
                    # Extraer todas las temporadas
                    for season_info in series_data:
                        if stop_extraction_flag:
                            print(f"--- [DEBUG] Extracción detenida antes de Temporada {season_info['season']} ---")
                            return jsonify({
                                'status': 'stopped',
                                'message': f'Extracción detenida. Se procesaron {len(final_results)} temporadas.',
                                'data': final_results
                            })
                        
                        season_num = season_info['season']
                        episode_count = season_info['episodes']
                        print(f"--- [DEBUG] Procesando Temporada {season_num} ---")
                        
                        first_episode_url = f"https://embed69.org/f/{imdb_id}-{season_num}x01/"
                        first_episode_links = extract_links_from_page(driver, first_episode_url, server_to_extract, video_language)
                        
                        if first_episode_links is None:
                            unavailable_seasons.append(season_num)
                            print(f"--- [DEBUG] Temporada {season_num} no disponible, saltando... ---")
                            continue
                        
                        season_episodes = {}
                        # Procesar los enlaces para mostrarlos correctamente
                        season_episodes["Episodio 1"] = process_links_by_server(first_episode_links)
                        
                        for episode_num in range(2, episode_count + 1):
                            if stop_extraction_flag:
                                print(f"--- [DEBUG] Extracción detenida en Temporada {season_num}, Episodio {episode_num} ---")
                                final_results[f"Temporada {season_num}"] = season_episodes
                                return jsonify({
                                    'status': 'stopped',
                                    'message': f'Extracción detenida en Temporada {season_num}, Episodio {episode_num}. Se extrajeron resultados parciales.',
                                    'data': final_results
                                })
                            
                            episode_url = f"https://embed69.org/f/{imdb_id}-{season_num}x{episode_num:02d}/"
                            links = extract_links_from_page(driver, episode_url, server_to_extract, video_language)
                            season_episodes[f"Episodio {episode_num}"] = process_links_by_server(links) if links and links is not None else []
                            time.sleep(1)
                        final_results[f"Temporada {season_num}"] = season_episodes
                        
            elif extraction_mode == 'full_season':
                # Extraer temporada completa
                if not season_param:
                    return jsonify({'status': 'error', 'message': 'Debes especificar el número de temporada.'})
                
                season_num = int(season_param)
                season_info = next((s for s in series_data if s['season'] == season_num), None)
                
                if not season_info:
                    return jsonify({
                        'status': 'error',
                        'message': f'La temporada {season_num} no existe en TMDB. Temporadas disponibles: {", ".join([str(s["season"]) for s in series_data])}'
                    })
                
                first_episode_url = f"https://embed69.org/f/{imdb_id}-{season_num}x01/"
                first_episode_links = extract_links_from_page(driver, first_episode_url, server_to_extract, video_language)
                
                if first_episode_links is None:
                    return jsonify({
                        'status': 'error',
                        'message': f'La temporada {season_num} no está disponible en embed69.org para extraer enlaces.'
                    })
                
                season_episodes = {}
                # Procesar los enlaces para mostrarlos correctamente
                season_episodes["Episodio 1"] = process_links_by_server(first_episode_links)
                
                for ep_num in range(2, season_info['episodes'] + 1):
                    if stop_extraction_flag:
                        print(f"--- [DEBUG] Extracción detenida en Temporada {season_num}, Episodio {ep_num} ---")
                        final_results[f"Temporada {season_num}"] = season_episodes
                        return jsonify({
                            'status': 'stopped',
                            'message': f'Extracción detenida. Se extrajeron {ep_num - 1} de {season_info["episodes"]} episodios.',
                            'data': final_results
                        })
                    
                    episode_url = f"https://embed69.org/f/{imdb_id}-{season_num}x{ep_num:02d}/"
                    links = extract_links_from_page(driver, episode_url, server_to_extract, video_language)
                    season_episodes[f"Episodio {ep_num}"] = process_links_by_server(links) if links and links is not None else []
                    time.sleep(1)
                final_results[f"Temporada {season_num}"] = season_episodes
                
            elif extraction_mode == 'season_range':
                # Extraer rango de temporadas
                if not season_start or not season_end:
                    return jsonify({'status': 'error', 'message': 'Debes especificar el rango de temporadas (inicio y fin).'})
                
                start = int(season_start)
                end = int(season_end)
                
                if start > end:
                    return jsonify({'status': 'error', 'message': 'La temporada inicial debe ser menor o igual a la final.'})
                
                for season_info in series_data:
                    season_num = season_info['season']
                    if start <= season_num <= end:
                        if stop_extraction_flag:
                            print(f"--- [DEBUG] Extracción detenida antes de Temporada {season_num} ---")
                            return jsonify({
                                'status': 'stopped',
                                'message': f'Extracción detenida. Se procesaron temporadas hasta la {season_num - 1}.',
                                'data': final_results
                            })
                        
                        print(f"--- [DEBUG] Procesando Temporada {season_num} (rango {start}-{end}) ---")
                        
                        first_episode_url = f"https://embed69.org/f/{imdb_id}-{season_num}x01/"
                        first_episode_links = extract_links_from_page(driver, first_episode_url, server_to_extract, video_language)
                        
                        if first_episode_links is None:
                            unavailable_seasons.append(season_num)
                            print(f"--- [DEBUG] Temporada {season_num} no disponible, saltando... ---")
                            continue
                        
                        season_episodes = {}
                        # Procesar los enlaces para mostrarlos correctamente
                        season_episodes["Episodio 1"] = process_links_by_server(first_episode_links)
                        
                        for ep_num in range(2, season_info['episodes'] + 1):
                            if stop_extraction_flag:
                                print(f"--- [DEBUG] Extracción detenida en Temporada {season_num}, Episodio {ep_num} ---")
                                final_results[f"Temporada {season_num}"] = season_episodes
                                return jsonify({
                                    'status': 'stopped',
                                    'message': f'Extracción detenida en Temporada {season_num}, Episodio {ep_num}. Se extrajeron resultados parciales.',
                                    'data': final_results
                                })
                            
                            episode_url = f"https://embed69.org/f/{imdb_id}-{season_num}x{ep_num:02d}/"
                            links = extract_links_from_page(driver, episode_url, server_to_extract, video_language)
                            season_episodes[f"Episodio {ep_num}"] = process_links_by_server(links) if links and links is not None else []
                            time.sleep(1)
                        final_results[f"Temporada {season_num}"] = season_episodes
        else:
            print("--- [DEBUG] Modo película ---")
            movie_url = f"https://embed69.org/f/{imdb_id}/"
            links = extract_links_from_page(driver, movie_url, server_to_extract, video_language)
            
            if links is None:
                return jsonify({
                    'status': 'error',
                    'message': 'Esta película no está disponible para extraer enlaces.'
                })
            
            # Procesar los enlaces para mostrarlos correctamente
            final_results["Película"] = process_links_by_server(links)

        print(f"--- [DEBUG] RESULTADO FINAL A ENVIAR: {final_results} ---")
        
        response_data = {'status': 'success', 'data': final_results}
        
        if unavailable_seasons:
            seasons_list = ", ".join([str(s) for s in unavailable_seasons])
            response_data['warning'] = f'Las siguientes temporadas no están disponibles: {seasons_list}'
        
        if not any(final_results.values()):
            response_data['message'] = 'El proceso terminó, pero no se encontraron enlaces para los criterios dados.'
        
        return jsonify(response_data)

    except Exception as e:
        print(f"--- [DEBUG] ERROR CRÍTICO EN EL SERVIDOR: {e} ---")
        return jsonify({'status': 'error', 'message': f'Ocurrió un error crítico: {str(e)}'})
    finally:
        if driver:
            print("--- [DEBUG] Cerrando navegador ---")
            driver.quit()
        print("========= FIN DE LA PETICIÓN =========\n")

def process_links_by_server(links):
    """
    Procesa los enlaces para agruparlos por servidor y facilitar su visualización
    """
    if not links:
        return []
    
    # Si los enlaces ya están en el formato correcto (con información del servidor)
    if links and isinstance(links[0], dict) and 'server' in links[0]:
        return links
    
    # Si los enlaces son solo URLs (formato antiguo), convertirlos al nuevo formato
    processed_links = []
    for link in links:
        processed_links.append({
            "server": "Desconocido",
            "link": link,
            "language": "LAT"
        })
    
    return processed_links

@app.route('/extract_tmdb', methods=['POST'])
def extract_tmdb():
    print("\n========= NUEVA PETICIÓN DE EXTRACCIÓN TMDB =========")
    
    tmdb_id = request.form.get('tmdb_id')
    is_series = request.form.get('type') == 'series'
    language = request.form.get('language', 'es-MX')
    
    print(f"--- [DEBUG] TMDB Extraction: TMDB_ID={tmdb_id}, Type={'Series' if is_series else 'Movie'}, Language={language} ---")
    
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
    media_type = request.args.get('type', 'multi')  # multi, movie, or tv
    
    if not query or len(query) < 2:
        return jsonify({'status': 'success', 'results': []})
    
    TMDB_API_KEY = '32e5e53999e380a0291d66fb304153fe'
    
    try:
        # Use TMDB search API
        if media_type == 'multi':
            url = f"https://api.themoviedb.org/3/search/multi?api_key={TMDB_API_KEY}&language=es-MX&query={query}&page=1"
        elif media_type == 'movie':
            url = f"https://api.themoviedb.org/3/search/movie?api_key={TMDB_API_KEY}&language=es-MX&query={query}&page=1"
        else:  # tv
            url = f"https://api.themoviedb.org/3/search/tv?api_key={TMDB_API_KEY}&language=es-MX&query={query}&page=1"
        
        response = requests.get(url)
        response.raise_for_status()
        data = response.json()
        
        results = []
        for item in data.get('results', [])[:10]:  # Limit to 10 results
            # Filter out people results in multi search
            if item.get('media_type') == 'person':
                continue
            
            media_type_result = item.get('media_type', media_type if media_type != 'multi' else 'movie')
            title = item.get('title') or item.get('name', 'Sin título')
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

def extract_direct_link(driver, embed_url, server_name):
    """
    Extrae el enlace directo (.mp4 o .m3u8) desde un enlace de servidor embed.
    Cada servidor tiene su propia estructura de página.
    """
    print(f"--- [DEBUG] Extrayendo enlace directo de: {embed_url} (Servidor: {server_name}) ---")
    
    try:
        driver.get(embed_url)
        time.sleep(3)  # Esperar a que cargue la página
        
        server_lower = server_name.lower()
        direct_link = None
        
        current_url = driver.current_url
        parsed_url = urlparse(current_url)
        referer = f"{parsed_url.scheme}://{parsed_url.netloc}/"
        origin = f"{parsed_url.scheme}://{parsed_url.netloc}"
        
        print(f"--- [DEBUG] Referer capturado: {referer} ---")
        
        # Estrategia 1: Buscar en el código fuente patrones de video
        page_source = driver.page_source
        
        # Patrones comunes para encontrar enlaces de video
        
        # Patrón para .m3u8
        m3u8_patterns = [
            r'(https?://[^\s\'"<>]+\.m3u8[^\s\'"<>]*)',
            r'file\s*:\s*["\']([^"\']+\.m3u8[^"\']*)["\']',
            r'source\s*:\s*["\']([^"\']+\.m3u8[^"\']*)["\']',
            r'src\s*[=:]\s*["\']([^"\']+\.m3u8[^"\']*)["\']',
            r'hls\s*[=:]\s*["\']([^"\']+)["\']',
        ]
        
        # Patrón para .mp4
        mp4_patterns = [
            r'(https?://[^\s\'"<>]+\.mp4[^\s\'"<>]*)',
            r'file\s*:\s*["\']([^"\']+\.mp4[^"\']*)["\']',
            r'source\s*:\s*["\']([^"\']+\.mp4[^"\']*)["\']',
            r'src\s*[=:]\s*["\']([^"\']+\.mp4[^"\']*)["\']',
        ]
        
        # Buscar m3u8 primero (generalmente mejor calidad)
        for pattern in m3u8_patterns:
            matches = re.findall(pattern, page_source, re.IGNORECASE)
            if matches:
                # Filtrar enlaces válidos
                for match in matches:
                    if 'http' in match and '.m3u8' in match:
                        direct_link = match
                        print(f"--- [DEBUG] Enlace m3u8 encontrado: {direct_link} ---")
                        break
            if direct_link:
                break
        
        # Si no hay m3u8, buscar mp4
        if not direct_link:
            for pattern in mp4_patterns:
                matches = re.findall(pattern, page_source, re.IGNORECASE)
                if matches:
                    for match in matches:
                        if 'http' in match and '.mp4' in match:
                            direct_link = match
                            print(f"--- [DEBUG] Enlace mp4 encontrado: {direct_link} ---")
                            break
                if direct_link:
                    break
        
        # Estrategia 2: Buscar variables JavaScript específicas por servidor
        if not direct_link:
            try:
                # Intentar obtener enlaces de variables JavaScript comunes
                js_scripts = [
                    "return typeof file !== 'undefined' ? file : null;",
                    "return typeof source !== 'undefined' ? source : null;",
                    "return typeof videoUrl !== 'undefined' ? videoUrl : null;",
                    "return typeof sources !== 'undefined' ? JSON.stringify(sources) : null;",
                    "return typeof player !== 'undefined' && player.src ? player.src() : null;",
                ]
                
                for js in js_scripts:
                    try:
                        result = driver.execute_script(js)
                        if result:
                            if isinstance(result, str) and ('http' in result):
                                if '.m3u8' in result or '.mp4' in result:
                                    direct_link = result
                                    print(f"--- [DEBUG] Enlace encontrado via JS: {direct_link} ---")
                                    break
                            elif isinstance(result, str) and result.startswith('['):
                                # Es un JSON de sources
                                sources = json.loads(result)
                                if sources and len(sources) > 0:
                                    if isinstance(sources[0], dict):
                                        direct_link = sources[0].get('file') or sources[0].get('src')
                                    elif isinstance(sources[0], str):
                                        direct_link = sources[0]
                                    if direct_link:
                                        print(f"--- [DEBUG] Enlace encontrado en sources: {direct_link} ---")
                                        break
                    except:
                        continue
            except Exception as e:
                print(f"--- [DEBUG] Error en búsqueda JS: {e} ---")
        
        # Estrategia 3: Buscar en elementos <video> y <source>
        if not direct_link:
            try:
                video_elements = driver.find_elements(By.TAG_NAME, 'video')
                for video in video_elements:
                    src = video.get_attribute('src')
                    if src and ('http' in src) and ('.m3u8' in src or '.mp4' in src):
                        direct_link = src
                        print(f"--- [DEBUG] Enlace encontrado en <video>: {direct_link} ---")
                        break
                    
                    # Buscar en elementos <source> hijos
                    sources = video.find_elements(By.TAG_NAME, 'source')
                    for source in sources:
                        src = source.get_attribute('src')
                        if src and ('http' in src) and ('.m3u8' in src or '.mp4' in src):
                            direct_link = src
                            print(f"--- [DEBUG] Enlace encontrado en <source>: {direct_link} ---")
                            break
                    if direct_link:
                        break
            except Exception as e:
                print(f"--- [DEBUG] Error buscando elementos video: {e} ---")
        
        # Estrategia 4: Interceptar peticiones de red (para servidores que cargan dinámicamente)
        if not direct_link:
            try:
                # Buscar en los logs de rendimiento del navegador
                logs = driver.execute_script("""
                    var entries = performance.getEntriesByType('resource');
                    var videoUrls = [];
                    entries.forEach(function(entry) {
                        if (entry.name.includes('.m3u8') || entry.name.includes('.mp4')) {
                            videoUrls.push(entry.name);
                        }
                    });
                    return videoUrls;
                """)
                
                if logs and len(logs) > 0:
                    # Preferir m3u8
                    for log in logs:
                        if '.m3u8' in log:
                            direct_link = log
                            print(f"--- [DEBUG] Enlace encontrado en performance logs: {direct_link} ---")
                            break
                    
                    if not direct_link:
                        for log in logs:
                            if '.mp4' in log:
                                direct_link = log
                                print(f"--- [DEBUG] Enlace mp4 encontrado en performance logs: {direct_link} ---")
                                break
            except Exception as e:
                print(f"--- [DEBUG] Error en performance logs: {e} ---")
        
        if direct_link:
            # Limpiar el enlace
            direct_link = direct_link.strip().replace('\\/', '/').replace('\\', '')
            
            return {
                'status': 'success',
                'direct_link': direct_link,
                'type': 'm3u8' if '.m3u8' in direct_link else 'mp4',
                'server': server_name,
                'referer': referer,
                'origin': origin,
                'embed_url': embed_url
            }
        else:
            return {
                'status': 'error',
                'message': f'No se pudo extraer el enlace directo de {server_name}. El servidor puede usar protección anti-scraping.',
                'server': server_name
            }
            
    except Exception as e:
        print(f"--- [DEBUG] ERROR extrayendo enlace directo: {e} ---")
        return {
            'status': 'error',
            'message': f'Error al procesar {server_name}: {str(e)}',
            'server': server_name
        }

@app.route('/extract_direct', methods=['POST'])
def extract_direct():
    """
    Extrae el enlace directo .mp4 o .m3u8 de un enlace de servidor embed.
    """
    print("\n========= NUEVA PETICIÓN DE EXTRACCIÓN DIRECTA =========")
    
    embed_url = request.form.get('embed_url')
    server_name = request.form.get('server_name', 'unknown')
    
    print(f"--- [DEBUG] Embed URL: {embed_url}, Server: {server_name} ---")
    
    if not embed_url:
        return jsonify({'status': 'error', 'message': 'URL del embed es obligatoria.'})
    
    driver = None
    
    try:
        print("--- [DEBUG] Iniciando navegador para extracción directa ---")
        options = uc.ChromeOptions()
        options.add_argument('--headless')
        options.add_argument('--disable-gpu')
        options.add_argument('--no-sandbox')
        options.add_argument('--disable-dev-shm-usage')
        
        # Habilitar logging de red para capturar peticiones
        options.set_capability('goog:loggingPrefs', {'performance': 'ALL'})
        
        driver = uc.Chrome(options=options)
        driver.set_page_load_timeout(30)
        
        result = extract_direct_link(driver, embed_url, server_name)
        
        print(f"--- [DEBUG] Resultado de extracción directa: {result} ---")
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
            driver.quit()
        print("========= FIN DE PETICIÓN DIRECTA =========\n")

@app.route('/extract_direct_batch', methods=['POST'])
def extract_direct_batch():
    """
    Extrae enlaces directos de múltiples URLs de embed.
    """
    print("\n========= NUEVA PETICIÓN DE EXTRACCIÓN DIRECTA EN LOTE =========")
    
    data = request.get_json()
    links = data.get('links', [])
    
    if not links:
        return jsonify({'status': 'error', 'message': 'No se proporcionaron enlaces.'})
    
    print(f"--- [DEBUG] Procesando {len(links)} enlaces ---")
    
    driver = None
    results = []
    
    try:
        print("--- [DEBUG] Iniciando navegador para extracción en lote ---")
        options = uc.ChromeOptions()
        options.add_argument('--headless')
        options.add_argument('--disable-gpu')
        options.add_argument('--no-sandbox')
        options.add_argument('--disable-dev-shm-usage')
        options.set_capability('goog:loggingPrefs', {'performance': 'ALL'})
        
        driver = uc.Chrome(options=options)
        driver.set_page_load_timeout(30)
        
        for link_data in links:
            embed_url = link_data.get('url')
            server_name = link_data.get('server', 'unknown')
            
            print(f"--- [DEBUG] Procesando: {embed_url} ({server_name}) ---")
            
            result = extract_direct_link(driver, embed_url, server_name)
            result['original_url'] = embed_url
            results.append(result)
            
            time.sleep(1)  # Pequeña pausa entre peticiones
        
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
            driver.quit()
        print("========= FIN DE PETICIÓN EN LOTE =========\n")

@app.route('/proxy_video')
def proxy_video():
    """
    Proxy para hacer fetch de videos m3u8/mp4 agregando los headers correctos.
    Esto evita errores CORS en el navegador.
    """
    video_url = request.args.get('url')
    referer = request.args.get('referer', '')
    origin = request.args.get('origin', '')
    
    if not video_url:
        return jsonify({'status': 'error', 'message': 'URL del video es obligatoria.'}), 400
    
    print(f"--- [DEBUG] Proxy video request: {video_url} ---")
    print(f"--- [DEBUG] Referer: {referer}, Origin: {origin} ---")
    
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': '*/*',
            'Accept-Language': 'en-US,en;q=0.9,es;q=0.8',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive',
        }
        
        if referer:
            headers['Referer'] = referer
        if origin:
            headers['Origin'] = origin
        
        # Hacer la petición al servidor real
        resp = requests.get(video_url, headers=headers, stream=True, timeout=30)
        
        # Determinar el content-type
        content_type = resp.headers.get('Content-Type', 'application/octet-stream')
        if '.m3u8' in video_url:
            content_type = 'application/vnd.apple.mpegurl'
        elif '.mp4' in video_url:
            content_type = 'video/mp4'
        elif '.ts' in video_url:
            content_type = 'video/mp2t'
        
        # Si es un m3u8, necesitamos procesar el contenido para reescribir las URLs
        if '.m3u8' in video_url:
            content = resp.text
            
            # Obtener la base URL del m3u8
            base_url = video_url.rsplit('/', 1)[0] + '/'
            
            # Reescribir URLs relativas en el m3u8 para que pasen por el proxy
            lines = content.split('\n')
            new_lines = []
            
            for line in lines:
                line = line.strip()
                if line and not line.startswith('#'):
                    # Es una URL de segmento
                    if line.startswith('http'):
                        segment_url = line
                    else:
                        segment_url = urljoin(base_url, line)
                    
                    # Reescribir para pasar por el proxy
                    proxy_url = f"/proxy_video?url={quote(segment_url, safe='')}&referer={quote(referer, safe='')}&origin={quote(origin, safe='')}"
                    new_lines.append(proxy_url)
                else:
                    new_lines.append(line)
            
            content = '\n'.join(new_lines)
            
            response = Response(content, content_type=content_type)
        else:
            # Para mp4 y segmentos .ts, hacer streaming
            def generate():
                for chunk in resp.iter_content(chunk_size=8192):
                    yield chunk
            
            response = Response(stream_with_context(generate()), content_type=content_type)
        
        # Agregar headers CORS
        response.headers['Access-Control-Allow-Origin'] = '*'
        response.headers['Access-Control-Allow-Methods'] = 'GET, OPTIONS'
        response.headers['Access-Control-Allow-Headers'] = 'Content-Type'
        
        return response
        
    except requests.exceptions.Timeout:
        return jsonify({'status': 'error', 'message': 'Timeout al conectar con el servidor de video.'}), 504
    except requests.exceptions.RequestException as e:
        print(f"--- [DEBUG] Error en proxy: {e} ---")
        return jsonify({'status': 'error', 'message': f'Error al obtener el video: {str(e)}'}), 500


@app.route('/verify_link', methods=['POST'])
def verify_link():
    """
    Verifica si un enlace directo de video funciona correctamente.
    """
    video_url = request.form.get('url')
    referer = request.form.get('referer', '')
    origin = request.form.get('origin', '')
    
    if not video_url:
        return jsonify({'status': 'error', 'message': 'URL del video es obligatoria.'})
    
    print(f"--- [DEBUG] Verificando enlace: {video_url} ---")
    
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': '*/*',
        }
        
        if referer:
            headers['Referer'] = referer
        if origin:
            headers['Origin'] = origin
        
        # Hacer solo una petición HEAD para verificar
        resp = requests.head(video_url, headers=headers, timeout=10, allow_redirects=True)
        
        if resp.status_code == 200:
            content_length = resp.headers.get('Content-Length', 'Desconocido')
            content_type = resp.headers.get('Content-Type', 'Desconocido')
            
            return jsonify({
                'status': 'success',
                'message': 'El enlace funciona correctamente.',
                'content_type': content_type,
                'content_length': content_length,
                'final_url': resp.url
            })
        else:
            return jsonify({
                'status': 'error',
                'message': f'El servidor respondió con código {resp.status_code}',
                'status_code': resp.status_code
            })
            
    except requests.exceptions.Timeout:
        return jsonify({'status': 'error', 'message': 'Timeout al verificar el enlace.'})
    except requests.exceptions.RequestException as e:
        return jsonify({'status': 'error', 'message': f'Error: {str(e)}'})


if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)

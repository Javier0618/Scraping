from scrapers.base_scraper import BaseScraper
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException
import time
import json

class Embed69Scraper(BaseScraper):
    def __init__(self):
        super().__init__()
        self.site_name = "embed69"
        self.base_url = "https://embed69.org"
    
    def build_movie_url(self, imdb_id):
        return f"{self.base_url}/f/{imdb_id}/"
    
    def build_series_url(self, imdb_id, season, episode):
        # Aseguramos formato 1x1 sin ceros iniciales
        s = str(int(season))
        e = str(int(episode))
        return f"{self.base_url}/f/{imdb_id}-{s}x{e}/"
    
    def extract_from_url(self, url, servers_to_extract=None, video_language='LAT'):
        print(f"--- [DEBUG] Embed69: Extrayendo de {url} (Idioma: {video_language}) ---")
        found_links = []
        
        try:
            driver = self.init_driver()
            driver.get(url)
            # Espera optimizada para scripts de descifrado
            time.sleep(15)
            wait = WebDriverWait(driver, 45)
            
            # Verificación del objeto de datos
            data_link_exists = driver.execute_script("return typeof dataLink !== 'undefined';")
            if not data_link_exists:
                time.sleep(8)
                data_link_exists = driver.execute_script("return typeof dataLink !== 'undefined';")
            
            try:
                page_source = driver.page_source.lower()
                if 'not found' in page_source or '404' in page_source or 'no existe' in page_source:
                    print(f"--- [DEBUG] Embed69: Página no encontrada (404): {url} ---")
                    return None
            except:
                pass
            
            wait.until(lambda d: d.execute_script("return typeof dataLink !== 'undefined' && dataLink.length > 0;"))
            print(f"--- [DEBUG] Embed69: dataLink encontrado en {url} ---")
            
            encrypted_data = driver.execute_script("return dataLink;")
            
            target_servers = []
            if servers_to_extract:
                if isinstance(servers_to_extract, str):
                    target_servers = [s.strip().lower() for s in servers_to_extract.split(',')]
                elif isinstance(servers_to_extract, list):
                    target_servers = [s.strip().lower() for s in servers_to_extract]
            
            for lang_data in encrypted_data:
                current_language = lang_data.get('video_language', '')
                
                # Normalizar idiomas para comparación
                lang_norm = current_language.upper() if current_language else ''
                target_lang_norm = video_language.upper() if video_language else ''
                
                if video_language and lang_norm != target_lang_norm:
                    # Fallback: si no coincide exactamente, ver si es una variante
                    if target_lang_norm == 'LAT' and lang_norm not in ['LAT', 'LATINO', 'ESPAÑOL LATINO']:
                        continue
                    if target_lang_norm == 'ESP' and lang_norm not in ['ESP', 'ESPAÑOL', 'CASTELLANO']:
                        continue
                    if target_lang_norm == 'SUB' and lang_norm not in ['SUB', 'SUBTITULADO', 'EN', 'ENGLISH']:
                        continue
                    if lang_norm != target_lang_norm: # Default case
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
                            "link_type": "embed",
                            "sitio_origen": self.site_name
                        })
            
            if found_links:
                print(f"--- [DEBUG] Embed69: {len(found_links)} enlaces directos encontrados ---")
                return found_links
            
            print("--- [DEBUG] Embed69: No se encontraron enlaces directos, intentando descifrar... ---")
            encrypted_links = []
            link_map = []
            
            for lang_data in encrypted_data:
                current_language = lang_data.get('video_language', '')
                
                # Normalizar idiomas para comparación
                lang_norm = current_language.upper() if current_language else ''
                target_lang_norm = video_language.upper() if video_language else ''
                
                if video_language and lang_norm != target_lang_norm:
                    # Fallback: si no coincide exactamente, ver si es una variante
                    if target_lang_norm == 'LAT' and lang_norm not in ['LAT', 'LATINO', 'ESPAÑOL LATINO']:
                        continue
                    if target_lang_norm == 'ESP' and lang_norm not in ['ESP', 'ESPAÑOL', 'CASTELLANO']:
                        continue
                    if target_lang_norm == 'SUB' and lang_norm not in ['SUB', 'SUBTITULADO', 'EN', 'ENGLISH']:
                        continue
                    if lang_norm != target_lang_norm: # Default case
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
            
            if not encrypted_links:
                print("--- [DEBUG] Embed69: No hay enlaces cifrados para procesar. ---")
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
            
            result = driver.execute_async_script(js_script, encrypted_links)
            
            if not result or isinstance(result, dict) and result.get('error'):
                return []
            if not isinstance(result, list) or len(result) == 0:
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
                        "link_type": "embed",
                        "sitio_origen": self.site_name
                    })
            
            print(f"--- [DEBUG] Embed69: {len(found_links)} enlaces finales ---")
            return found_links
            
        except (TimeoutException, Exception) as e:
            print(f"--- [DEBUG] Embed69: ERROR extrayendo de {url}: {e} ---")
            return None
    
    def extract_movie_links(self, imdb_id, servers_to_extract=None, video_language='LAT'):
        url = self.build_movie_url(imdb_id)
        links = self.extract_from_url(url, servers_to_extract, video_language)
        return links if links else []
    
    def extract_series_links(self, imdb_id, season, episode, servers_to_extract=None, video_language='LAT'):
        url = self.build_series_url(imdb_id, season, episode)
        links = self.extract_from_url(url, servers_to_extract, video_language)
        return links if links else []
    
    def search_content(self, query, content_type='all'):
        print("--- [DEBUG] Embed69: Este sitio no soporta búsqueda directa, usa TMDB ---")
        return []

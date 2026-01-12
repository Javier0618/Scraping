from scrapers.base_scraper import BaseScraper
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException
from bs4 import BeautifulSoup
import time
import re
import json

class CuevanaScraper(BaseScraper):
    CUEVANA_DOMAINS = [
        'cuevana.is',
        'cuevana3.re',
        'cuevana.biz',
        'cuevana3.ch'
    ]
    
    EMBED_URL_PATTERNS = [
        r'var\s+url\s*=\s*[\'"]([^\'"]+)[\'"]',
        r'var\s+link\s*=\s*[\'"]([^\'"]+)[\'"]',
        r'var\s+src\s*=\s*[\'"]([^\'"]+)[\'"]',
        r'var\s+video\s*=\s*[\'"]([^\'"]+)[\'"]',
        r'window\.location\.href\s*=\s*[\'"]([^\'"]+)[\'"]',
        r'location\.href\s*=\s*[\'"]([^\'"]+)[\'"]',
        r'iframe\.src\s*=\s*[\'"]([^\'"]+)[\'"]',
        r'player\.src\s*=\s*[\'"]([^\'"]+)[\'"]',
    ]
    
    SERVER_DOMAINS = {
        'streamwish': ['streamwish.to', 'streamwish.com', 'swdyu.com', 'strwish.com', 'wishembed.pro', 'awish.pro'],
        'vidhide': ['vidhide.com', 'vidhidepro.com', 'vidhideplus.com', 'vidhide.to'],
        'filemoon': ['filemoon.sx', 'filemoon.to', 'filemoon.com', 'kerapoxy.cc', 'moonmov.to'],
        'voe': ['voe.sx', 'voe.to', 'voe.com', 'voesx'],
        'doodstream': ['dood.to', 'dood.so', 'dood.wf', 'doodstream.com', 'd0o0d.com'],
        'mixdrop': ['mixdrop.co', 'mixdrop.to', 'mixdrop.sx'],
        'upstream': ['upstream.to', 'upstream.com'],
        'uqload': ['uqload.to', 'uqload.com'],
        'streamtape': ['streamtape.com', 'streamtape.to'],
    }
    
    LANGUAGE_MAP = {
        'LAT': ['latino', 'lat', 'spanish-latin', 'espanol latino'],
        'ESP': ['español', 'castellano', 'spanish', 'esp', 'espanol'],
        'SUB': ['subtitulado', 'sub', 'english', 'vose', 'ingles']
    }
    
    def __init__(self, base_url='https://www.cuevana.is'):
        super().__init__()
        self.site_name = "cuevana"
        self.base_url = base_url
        self.player_base = "https://player.cuevana.is"
    
    def set_domain(self, domain):
        if not domain.startswith('http'):
            domain = f"https://{domain}"
        self.base_url = domain
    
    def identify_server_from_url(self, url):
        url_lower = url.lower()
        for server_name, domains in self.SERVER_DOMAINS.items():
            for domain in domains:
                if domain in url_lower:
                    return server_name
        return self.identify_server(url)
    
    def identify_server_from_cyberlocker(self, cyberlocker):
        cyberlocker = str(cyberlocker).lower().strip()
        server_aliases = {
            'streamwish': 'streamwish',
            'vidhide': 'vidhide', 
            'vidhidepro': 'vidhide',
            'filemoon': 'filemoon',
            'voesx': 'voe',
            'voe': 'voe',
            'doodstream': 'doodstream',
            'dood': 'doodstream',
            'mixdrop': 'mixdrop',
            'streamtape': 'streamtape',
            'uqload': 'uqload',
            'upstream': 'upstream',
        }
        return server_aliases.get(cyberlocker, cyberlocker)
    
    def extract_servers_from_json(self, page_source):
        servers = []
        
        patterns = [
            r'\{"cyberlocker"\s*:\s*"([^"]+)"\s*,\s*"result"\s*:\s*"([^"]+)"\s*,\s*"quality"\s*:\s*"([^"]*)"\}',
            r'"cyberlocker"\s*:\s*"([^"]+)"\s*,\s*"result"\s*:\s*"([^"]+)"',
        ]
        
        for pattern in patterns:
            matches = re.findall(pattern, page_source, re.IGNORECASE)
            for match in matches:
                if len(match) >= 2:
                    cyberlocker = match[0]
                    result_url = match[1]
                    quality = match[2] if len(match) > 2 else 'HD'
                    
                    if 'player.cuevana' in result_url or 'http' in result_url:
                        server_name = self.identify_server_from_cyberlocker(cyberlocker)
                        servers.append({
                            'server': server_name,
                            'player_url': result_url.replace('\\/', '/'),
                            'quality': quality,
                            'cyberlocker': cyberlocker
                        })
                        print(f"--- [DEBUG] Servidor encontrado: {server_name} -> {result_url[:60]}... ---")
        
            language_sections = re.findall(r'"language"\s*:\s*"([^"]+)"[^}]*"list"\s*:\s*\[(.*?)\]', page_source, re.DOTALL)
            if not language_sections:
                # Fallback para series que pueden tener estructura simplificada
                print("--- [DEBUG] Cuevana: Intentando fallback de extracción para series ---")
                section_servers = re.findall(r'\{"cyberlocker"\s*:\s*"([^"]+)"\s*,\s*"result"\s*:\s*"([^"]+)"', page_source)
                for cyberlocker, result_url in section_servers:
                    server_name = self.identify_server_from_cyberlocker(cyberlocker)
                    if result_url not in [s['player_url'] for s in servers]:
                        servers.append({
                            'server': server_name,
                            'player_url': result_url.replace('\\/', '/'),
                            'language': 'LAT', # Default
                            'cyberlocker': cyberlocker
                        })
            else:
                for lang, section in language_sections:
                    section_servers = re.findall(r'\{"cyberlocker"\s*:\s*"([^"]+)"\s*,\s*"result"\s*:\s*"([^"]+)"', section)
                    for cyberlocker, result_url in section_servers:
                        server_name = self.identify_server_from_cyberlocker(cyberlocker)
                        if result_url not in [s['player_url'] for s in servers]:
                            servers.append({
                                'server': server_name,
                                'player_url': result_url.replace('\\/', '/'),
                                'language': lang,
                                'cyberlocker': cyberlocker
                            })
        
        return servers
    
    def extract_embed_from_player_page(self, player_url, driver):
        print(f"--- [DEBUG] Navegando a player: {player_url[:80]}... ---")
        embed_url = None
        
        try:
            original_window = driver.current_window_handle
            driver.execute_script("window.open('');")
            time.sleep(0.5)
            
            new_window = [w for w in driver.window_handles if w != original_window][0]
            driver.switch_to.window(new_window)
            
            # User-Agent y headers para evitar deteccion
            driver.get(player_url)
            time.sleep(4)
            
            page_source = driver.page_source
            
            # Buscar el patron var url = '...' que menciono el usuario
            patterns = [
                r"var\s+url\s*=\s*'([^']+)'",
                r'var\s+url\s*=\s*"([^"]+)"',
            ] + self.EMBED_URL_PATTERNS
            
            for pattern in patterns:
                matches = re.findall(pattern, page_source, re.IGNORECASE)
                for match in matches:
                    if 'http' in match.lower():
                        # Validar que sea un dominio de servidor conocido o al menos un link valido
                        is_valid_server = False
                        for domains in self.SERVER_DOMAINS.values():
                            for domain in domains:
                                if domain in match.lower():
                                    is_valid_server = True
                                    break
                            if is_valid_server: break
                        
                        if is_valid_server or ('http' in match.lower() and len(match) > 10):
                            embed_url = match.strip()
                            print(f"--- [DEBUG] Embed real extraído (script): {embed_url[:60]}... ---")
                            break
                if embed_url: break
            
            if not embed_url:
                soup = BeautifulSoup(page_source, 'html.parser')
                iframes = soup.find_all('iframe')
                for iframe in iframes:
                    src = iframe.get('src', '')
                    if src and 'http' in src:
                        for domains in self.SERVER_DOMAINS.values():
                            for domain in domains:
                                if domain in src.lower():
                                    embed_url = src
                                    print(f"--- [DEBUG] Embed en iframe: {embed_url[:60]}... ---")
                                    break
                            if embed_url:
                                break
                    if embed_url:
                        break
            
            driver.close()
            driver.switch_to.window(original_window)
            
        except Exception as e:
            print(f"--- [DEBUG] Error extrayendo de player: {e} ---")
            try:
                if len(driver.window_handles) > 1:
                    driver.close()
                driver.switch_to.window(driver.window_handles[0])
            except:
                pass
        
        return embed_url
    
    def extract_from_url(self, url, servers_to_extract=None, video_language='LAT'):
        print(f"--- [DEBUG] Cuevana: Extrayendo de {url} ---")
        found_links = []
        
        try:
            driver = self.init_driver()
            driver.get(url)
            # Tiempo optimizado para bypass de protecciones
            time.sleep(15)
            
            # Verificar redirecciones o retos
            current_url = driver.current_url
            if any(x in current_url for x in ["checkpoint", "verify", "challenge"]):
                print(f"--- [DEBUG] Cuevana: Reto detectado, esperando... ---")
                time.sleep(8)
            
            page_source = driver.page_source
            
            if '404' in driver.title.lower() or ('no encontrado' in page_source.lower() and 'cuevana' not in page_source.lower()):
                print(f"--- [DEBUG] Cuevana: Página no encontrada: {url} ---")
                return None
            
            target_servers = []
            if servers_to_extract:
                if isinstance(servers_to_extract, str):
                    target_servers = [s.strip().lower() for s in servers_to_extract.split(',')]
                elif isinstance(servers_to_extract, list):
                    target_servers = [s.strip().lower() for s in servers_to_extract]
            
            servers_data = self.extract_servers_from_json(page_source)
            print(f"--- [DEBUG] Cuevana: {len(servers_data)} servidores encontrados en JSON ---")
            
            if not servers_data:
                print("--- [DEBUG] Cuevana: No se encontraron servidores en el JSON de la página ---")
                return []
            
            for server_data in servers_data:
                server_name = server_data['server']
                player_url = server_data['player_url']
                
                if target_servers and server_name.lower() not in target_servers:
                    continue
                
                embed_url = self.extract_embed_from_player_page(player_url, driver)
                
                if embed_url:
                    found_links.append({
                        'server': server_name,
                        'link': embed_url,
                        'language': server_data.get('language', video_language),
                        'quality': server_data.get('quality', 'HD'),
                        'link_type': 'embed',
                        'sitio_origen': self.site_name
                    })
                    print(f"--- [DEBUG] Cuevana: Enlace añadido: {server_name} -> {embed_url[:50]}... ---")
            
            unique_links = []
            seen = set()
            for link in found_links:
                if link['link'] not in seen:
                    seen.add(link['link'])
                    unique_links.append(link)
            
            print(f"--- [DEBUG] Cuevana: {len(unique_links)} enlaces finales para {url} ---")
            return unique_links
            
        except Exception as e:
            print(f"--- [DEBUG] Cuevana: Error extrayendo de {url}: {e} ---")
            import traceback
            traceback.print_exc()
            return None
        finally:
            self.close_driver()
    
    def build_movie_url(self, slug_or_id):
        if slug_or_id.startswith('http'):
            return slug_or_id
        if '/' in slug_or_id:
            return f"{self.base_url}/{slug_or_id}"
        return f"{self.base_url}/pelicula/{slug_or_id}"
    
    def build_series_url(self, slug_or_id, season=None, episode=None):
        if slug_or_id.startswith('http'):
            base = slug_or_id
        elif '/' in slug_or_id:
            base = f"{self.base_url}/serie/{slug_or_id}" if not slug_or_id.startswith('serie/') else f"{self.base_url}/{slug_or_id}"
        else:
            base = f"{self.base_url}/serie/{slug_or_id}"
        
        if season is not None and episode is not None:
            # Forzamos eliminación de ceros iniciales
            s = str(int(season))
            e = str(int(episode))
            if 'episodio' not in base.lower():
                return f"{base}/temporada/{s}/episodio/{e}"
            return base
        return base
    
    def extract_movie_links(self, identifier, servers_to_extract=None, video_language='LAT'):
        url = self.build_movie_url(identifier)
        links = self.extract_from_url(url, servers_to_extract, video_language)
        return links if links else []
    
    def extract_series_links(self, identifier, season, episode, servers_to_extract=None, video_language='LAT'):
        url = self.build_series_url(identifier, season, episode)
        links = self.extract_from_url(url, servers_to_extract, video_language)
        return links if links else []
    
    def extract_full_season(self, identifier, season, total_episodes, servers_to_extract=None, video_language='LAT', progress_callback=None):
        """
        Extrae todos los episodios de una temporada completa
        
        Args:
            identifier: URL o slug de la serie
            season: Numero de temporada
            total_episodes: Total de episodios en la temporada
            servers_to_extract: Lista de servidores a extraer
            video_language: Idioma preferido
            progress_callback: Funcion callback para reportar progreso (episode, total, links)
        
        Returns:
            Dict con episodios y sus enlaces
        """
        print(f"--- [DEBUG] Cuevana: Extrayendo temporada {season} completa ({total_episodes} episodios) ---")
        season_links = {}
        
        for episode in range(1, total_episodes + 1):
            print(f"--- [DEBUG] Cuevana: Extrayendo S{season}E{episode} ---")
            
            episode_links = self.extract_series_links(
                identifier, season, episode, 
                servers_to_extract, video_language
            )
            
            episode_key = f"S{season}E{episode}"
            season_links[episode_key] = {
                'season': season,
                'episode': episode,
                'links': episode_links if episode_links else []
            }
            
            if progress_callback:
                progress_callback(episode, total_episodes, episode_links)
        
        return season_links
    
    def extract_episode_range(self, identifier, season, start_episode, end_episode, servers_to_extract=None, video_language='LAT', progress_callback=None):
        """
        Extrae un rango de episodios de una temporada
        
        Args:
            identifier: URL o slug de la serie
            season: Numero de temporada
            start_episode: Episodio inicial
            end_episode: Episodio final
            servers_to_extract: Lista de servidores a extraer
            video_language: Idioma preferido
            progress_callback: Funcion callback para reportar progreso
        
        Returns:
            Dict con episodios y sus enlaces
        """
        print(f"--- [DEBUG] Cuevana: Extrayendo S{season} episodios {start_episode}-{end_episode} ---")
        range_links = {}
        
        total = end_episode - start_episode + 1
        current = 0
        
        for episode in range(start_episode, end_episode + 1):
            current += 1
            print(f"--- [DEBUG] Cuevana: Extrayendo S{season}E{episode} ({current}/{total}) ---")
            
            episode_links = self.extract_series_links(
                identifier, season, episode,
                servers_to_extract, video_language
            )
            
            episode_key = f"S{season}E{episode}"
            range_links[episode_key] = {
                'season': season,
                'episode': episode,
                'links': episode_links if episode_links else []
            }
            
            if progress_callback:
                progress_callback(current, total, episode_links)
        
        return range_links
    
    def search_content(self, query, content_type='all'):
        print(f"--- [DEBUG] Cuevana: Buscando '{query}' ({content_type}) ---")
        results = []
        
        try:
            driver = self.init_driver()
            search_url = f"{self.base_url}/search?q={query}"
            driver.get(search_url)
            time.sleep(3)
            
            page_source = driver.page_source
            soup = BeautifulSoup(page_source, 'html.parser')
            
            item_selectors = [
                '.Posters-1 a',
                '.Posters a',
                'article.Poster a',
                '.search-results a',
                '.movies a',
            ]
            
            items = []
            for selector in item_selectors:
                items = soup.select(selector)
                if items:
                    break
            
            for item in items[:20]:
                try:
                    href = item.get('href', '')
                    if not href:
                        continue
                    
                    title_elem = item.select_one('.Title, h2, h3, .name')
                    title = title_elem.text.strip() if title_elem else item.get('title', '')
                    
                    if not title:
                        img = item.select_one('img')
                        title = img.get('alt', '') if img else ''
                    
                    year_elem = item.select_one('.Year, .year, span.date')
                    year = year_elem.text.strip() if year_elem else ''
                    
                    is_series = '/serie/' in href.lower() or 'series' in href.lower()
                    item_type = 'series' if is_series else 'movie'
                    
                    if content_type != 'all' and content_type != item_type:
                        continue
                    
                    poster_elem = item.select_one('img')
                    poster = ''
                    if poster_elem:
                        poster = poster_elem.get('src', '') or poster_elem.get('data-src', '')
                    
                    if not href.startswith('http'):
                        href = f"{self.base_url}{href}" if href.startswith('/') else f"{self.base_url}/{href}"
                    
                    if title:
                        results.append({
                            'title': title,
                            'year': year,
                            'type': item_type,
                            'url': href,
                            'poster': poster,
                            'source': self.site_name
                        })
                except Exception:
                    continue
            
            print(f"--- [DEBUG] Cuevana: {len(results)} resultados encontrados ---")
            return results
            
        except Exception as e:
            print(f"--- [DEBUG] Cuevana: Error en búsqueda: {e} ---")
            return []
        finally:
            self.close_driver()
    
    def get_series_seasons(self, series_url):
        print(f"--- [DEBUG] Cuevana: Obteniendo temporadas de {series_url} ---")
        seasons = []
        
        try:
            driver = self.init_driver()
            driver.get(series_url)
            time.sleep(3)
            
            page_source = driver.page_source
            
            season_pattern = r'temporada[_-]?(\d+)|season[_-]?(\d+)|/(\d+)x\d+'
            matches = re.findall(season_pattern, page_source, re.IGNORECASE)
            found_seasons = set()
            for match in matches:
                for group in match:
                    if group:
                        found_seasons.add(int(group))
            
            for s in sorted(found_seasons):
                seasons.append({'season': s, 'url': ''})
            
            return seasons
            
        except Exception as e:
            print(f"--- [DEBUG] Cuevana: Error obteniendo temporadas: {e} ---")
            return []
        finally:
            self.close_driver()
    
    def get_season_episodes(self, series_url, season):
        print(f"--- [DEBUG] Cuevana: Obteniendo episodios de temporada {season} ---")
        episodes = []
        
        try:
            driver = self.init_driver()
            driver.get(series_url)
            time.sleep(3)
            
            page_source = driver.page_source
            
            episode_pattern = rf'{season}x(\d+)'
            matches = re.findall(episode_pattern, page_source, re.IGNORECASE)
            found_episodes = set()
            for ep in matches:
                found_episodes.add(int(ep))
            
            for ep in sorted(found_episodes):
                episodes.append({
                    'episode': ep,
                    'url': f"{series_url}/{season}x{ep}",
                    'title': f"Episodio {ep}"
                })
            
            return episodes
            
        except Exception as e:
            print(f"--- [DEBUG] Cuevana: Error obteniendo episodios: {e} ---")
            return []
        finally:
            self.close_driver()

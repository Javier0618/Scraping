from abc import ABC, abstractmethod
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
import subprocess
import time
import re
import json

class BaseScraper(ABC):
    EMBED_SERVERS = [
        'streamwish', 'vidhide', 'filemoon', 'filmoon', 'voe', 'doodstream',
        'dood', 'dropload', 'mixdrop', 'upstream', 'streamtape', 'vidoza',
        'mp4upload', 'uqload', 'evoload', 'wolfstream', 'awish', 'alions'
    ]
    
    EMBED_PATTERNS = {
        'streamwish': [r'streamwish\.com', r'awish\.pro', r'swish\.pro', r'wish-video\.com'],
        'vidhide': [r'vidhide\.pro', r'vidhidepro\.com', r'alions\.pro'],
        'filemoon': [r'filemoon\.sx', r'filemoon\.to', r'moonmov\.to'],
        'voe': [r'voe\.sx', r'voe-unblock\.com'],
        'doodstream': [r'dood\.wf', r'dood\.to', r'dood\.watch', r'd0o0d\.com'],
        'dropload': [r'dropload\.io'],
        'mixdrop': [r'mixdrop\.co', r'mixdrop\.to'],
    }
    
    def __init__(self):
        self.driver = None
        self.site_name = "base"
        self.base_url = ""
    
    def get_chromium_paths(self):
        try:
            chromium_path = subprocess.check_output(['which', 'chromium'], text=True).strip()
            chromedriver_path = subprocess.check_output(['which', 'chromedriver'], text=True).strip()
            return chromium_path, chromedriver_path
        except Exception as e:
            print(f"--- [DEBUG] Error obteniendo rutas de Chrome: {e} ---")
            return None, None
    
    def create_driver(self, with_logging=False):
        chromium_path, chromedriver_path = self.get_chromium_paths()
        
        options = Options()
        # Configuración de bajo consumo para Replit
        options.add_argument('--headless=new')
        options.add_argument('--disable-gpu')
        options.add_argument('--no-sandbox')
        options.add_argument('--disable-dev-shm-usage')
        options.add_argument('--disable-software-rasterizer')
        options.add_argument('--shm-size=1gb')
        options.add_argument('--disable-extensions')
        options.add_argument('--blink-settings=imagesEnabled=false')
        options.add_argument('--disable-background-networking')
        options.add_argument('--disable-default-apps')
        options.add_argument('--no-first-run')
        options.add_argument('--no-pings')
        options.add_argument('--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')
        
        if chromium_path:
            options.binary_location = chromium_path
        
        if with_logging:
            options.set_capability('goog:loggingPrefs', {'performance': 'ALL'})
        
        if chromedriver_path:
            service = Service(chromedriver_path)
            driver = webdriver.Chrome(service=service, options=options)
        else:
            driver = webdriver.Chrome(options=options)
        
        driver.set_page_load_timeout(45)
        return driver
    
    def init_driver(self, with_logging=False):
        if self.driver is None:
            self.driver = self.create_driver(with_logging)
        return self.driver
    
    def close_driver(self):
        if self.driver:
            self.driver.quit()
            self.driver = None
    
    def identify_server(self, url):
        url_lower = url.lower()
        for server, patterns in self.EMBED_PATTERNS.items():
            for pattern in patterns:
                if re.search(pattern, url_lower):
                    return server
        for server in self.EMBED_SERVERS:
            if server in url_lower:
                return server
        return "desconocido"
    
    def extract_video_from_source(self, page_source, prefer_mp4=True):
        video_urls = []
        
        mp4_patterns = [
            r'(https?://[^\s\'"<>\[\]]+\.mp4[^\s\'"<>\[\]]*)',
            r'file\s*[=:]\s*["\']([^"\']+\.mp4[^"\']*)["\']',
            r'source\s*[=:]\s*["\']([^"\']+\.mp4[^"\']*)["\']',
            r'src\s*[=:]\s*["\']([^"\']+\.mp4[^"\']*)["\']',
            r'"file"\s*:\s*"([^"]+\.mp4[^"]*)"',
        ]
        
        m3u8_patterns = [
            r'(https?://[^\s\'"<>\[\]]+\.m3u8[^\s\'"<>\[\]]*)',
            r'file\s*[=:]\s*["\']([^"\']+\.m3u8[^"\']*)["\']',
            r'source\s*[=:]\s*["\']([^"\']+\.m3u8[^"\']*)["\']',
            r'"file"\s*:\s*"([^"]+\.m3u8[^"]*)"',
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
        
        return video_urls
    
    def safe_delay(self, min_seconds=2, max_seconds=5):
        import random
        delay = random.uniform(min_seconds, max_seconds)
        time.sleep(delay)
    
    @abstractmethod
    def extract_movie_links(self, identifier, servers_to_extract=None, video_language='LAT'):
        pass
    
    @abstractmethod
    def extract_series_links(self, identifier, season, episode, servers_to_extract=None, video_language='LAT'):
        pass
    
    @abstractmethod
    def search_content(self, query, content_type='all'):
        pass
    
    def format_result(self, links, content_type='movie'):
        formatted = []
        for link in links:
            formatted.append({
                **link,
                'sitio_origen': self.site_name
            })
        return formatted

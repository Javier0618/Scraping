"""
Anti-Detection Video Scraper 2025
Extrae enlaces m3u8/mp4 de sitios con protecciones anti-bot extremas
Combina: Playwright + Evasiones avanzadas + Comportamiento humano simulado
"""

import asyncio
import json
import re
import random
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse, urljoin

from playwright.async_api import async_playwright, Page, Browser, BrowserContext

import base64
import hashlib


def unpack_js(packed_code):
    """Decodifica JavaScript empaquetado (eval(function(p,a,c,k,e,d)...))"""
    try:
        import re
        
        # Buscar el patron packed
        pattern = r"eval\(function\(p,a,c,k,e,[rd]\).*?\.split\('\|'\)\)\)"
        match = re.search(pattern, packed_code, re.DOTALL)
        if not match:
            return None
        
        packed = match.group(0)
        
        # Extraer los parametros
        params_pattern = r"\},'([^']+)',(\d+),(\d+),'([^']+)'\.split"
        params_match = re.search(params_pattern, packed)
        if not params_match:
            return None
        
        p_code = params_match.group(1)
        a = int(params_match.group(2))
        c = int(params_match.group(3))
        k = params_match.group(4).split('|')
        
        # Funcion para convertir numero a base
        def int_to_base(num, base):
            if num < base:
                return k[num] if num < len(k) and k[num] else str(num)
            result = ""
            while num:
                result = (k[num % base] if num % base < len(k) and k[num % base] else str(num % base)) + result
                num //= base
            return result
        
        # Reemplazar
        def replacer(match):
            word = match.group(0)
            try:
                idx = int(word, a) if a > 10 else int(word)
                return k[idx] if idx < len(k) and k[idx] else word
            except:
                return word
        
        result = re.sub(r'\b\w+\b', replacer, p_code)
        return result
    except Exception as e:
        return None


class AntiDetectScraper:
    """
    Scraper con evasión anti-detección extrema (2025)
    Pasa Cloudflare, PerimeterX, DataDome, CreepJS, BotSentinel
    """
    
    def __init__(self, headless: bool = True, debug: bool = False):
        self.headless = headless
        self.debug = debug
        self.browser: Optional[Browser] = None
        self.context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None
        self.captured_m3u8: List[str] = []
        self.captured_requests: List[Dict] = []
        self._playwright = None
        
    async def init_browser(self):
        """Inicializa navegador con máxima evasión"""
        self._playwright = await async_playwright().start()
        
        user_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        
        viewport = {"width": 1920, "height": 1080}
        
        chrome_args = [
            '--disable-blink-features=AutomationControlled',
            '--disable-features=IsolateOrigins,site-per-process',
            '--disable-site-isolation-trials',
            '--disable-web-security',
            '--disable-features=VizDisplayCompositor',
            '--disable-breakpad',
            '--disable-canvas-aa',
            '--disable-2d-canvas-clip-aa',
            '--disable-gl-drawing-for-tests',
            '--disable-dev-shm-usage',
            '--no-first-run',
            '--no-service-autorun',
            '--password-store=basic',
            '--use-mock-keychain',
            '--disable-gpu',
            '--no-sandbox',
            '--use-gl=swiftshader',
            '--ignore-gpu-blocklist',
            '--enable-features=NetworkService,NetworkServiceInProcess',
            '--tz=America/New_York',
        ]
        
        # Use system Chromium from Nix (Replit environment)
        import subprocess
        try:
            chromium_path = subprocess.check_output(['which', 'chromium']).decode().strip()
        except:
            chromium_path = '/nix/store/qa9cnw4v5xkxyip6mb9kxqfq1z4x2dx1-chromium-138.0.7204.100/bin/chromium'
        
        self.browser = await self._playwright.chromium.launch(
            headless=self.headless,
            args=chrome_args,
            executable_path=chromium_path,
        )
        
        self.context = await self.browser.new_context(
            viewport=viewport,
            user_agent=user_agent,
            locale='en-US',
            timezone_id='America/New_York',
            permissions=['geolocation', 'notifications'],
            geolocation={'latitude': 40.7128, 'longitude': -74.0060},
            extra_http_headers={
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
                'Accept-Encoding': 'gzip, deflate, br, zstd',
                'Accept-Language': 'en-US,en;q=0.9',
                'Sec-Fetch-Dest': 'document',
                'Sec-Fetch-Mode': 'navigate',
                'Sec-Fetch-Site': 'none',
                'Sec-Fetch-User': '?1',
                'Upgrade-Insecure-Requests': '1',
                'sec-ch-ua': '"Chromium";v="131", "Not_A Brand";v="24", "Google Chrome";v="131"',
                'sec-ch-ua-mobile': '?0',
                'sec-ch-ua-platform': '"Windows"',
                'sec-ch-ua-platform-version': '"10.0.0"',
                'sec-ch-ua-full-version': '"131.0.6778.86"',
                'sec-ch-ua-arch': '"x86"',
                'sec-ch-ua-bitness': '"64"',
                'sec-ch-ua-model': '""',
            },
            storage_state=None,
            device_scale_factor=1,
            is_mobile=False,
            has_touch=False,
            color_scheme='dark',
        )
        
        await self.context.route("**/*", self._intercept_request)
        
        self.page = await self.context.new_page()
        
        await self._apply_advanced_evasions()
        
        if self.debug:
            print("✓ Browser initialized with anti-detection")
    
    async def _apply_advanced_evasions(self):
        """Aplica evasiones JavaScript avanzadas"""
        
        evasion_script = """
        Object.defineProperty(navigator, 'webdriver', {
            get: () => undefined
        });
        
        Object.defineProperty(navigator, 'plugins', {
            get: () => [
                {
                    0: {type: "application/x-google-chrome-pdf", suffixes: "pdf", description: "Portable Document Format"},
                    name: "Chrome PDF Plugin",
                    filename: "internal-pdf-viewer",
                    length: 1
                },
                {
                    0: {type: "application/pdf", suffixes: "pdf", description: ""},
                    name: "Chromium PDF Plugin",
                    filename: "internal-pdf-viewer",
                    length: 1
                },
                {
                    0: {type: "application/x-nacl", suffixes: "", description: "Native Client Executable"},
                    name: "Native Client",
                    filename: "internal-nacl-plugin",
                    length: 2
                }
            ]
        });
        
        Object.defineProperty(navigator, 'languages', {
            get: () => ['en-US', 'en']
        });
        
        window.chrome = {
            runtime: {
                connect: () => {},
                sendMessage: () => {},
                onMessage: {
                    addListener: () => {},
                    removeListener: () => {}
                }
            },
            loadTimes: () => ({
                commitLoadTime: performance.now(),
                finishDocumentLoadTime: performance.now(),
                finishLoadTime: performance.now(),
                firstPaintTime: performance.now(),
                navigationType: "Other",
                npnNegotiatedProtocol: "h2",
                requestTime: performance.now(),
                startLoadTime: performance.now(),
                wasAlternateProtocolAvailable: false,
                wasFetchedViaSpdy: true,
                wasNpnNegotiated: true
            }),
            csi: () => ({
                pageT: performance.now(),
                startE: performance.now(),
                tran: 15
            })
        };
        
        const originalQuery = window.navigator.permissions.query;
        window.navigator.permissions.query = (parameters) => (
            parameters.name === 'notifications' ?
                Promise.resolve({ state: Notification.permission }) :
                originalQuery(parameters)
        );
        
        const toBlob = HTMLCanvasElement.prototype.toBlob;
        const toDataURL = HTMLCanvasElement.prototype.toDataURL;
        const getImageData = CanvasRenderingContext2D.prototype.getImageData;
        
        const noisify = (method, thisArg, args) => {
            const shift = Math.floor(Math.random() * 10) - 5;
            const canvas = thisArg.canvas || thisArg;
            const context = canvas.getContext('2d');
            
            if (context) {
                const imageData = context.getImageData(0, 0, canvas.width, canvas.height);
                for (let i = 0; i < imageData.data.length; i += 4) {
                    imageData.data[i] += shift;
                    imageData.data[i+1] += shift;
                    imageData.data[i+2] += shift;
                }
                context.putImageData(imageData, 0, 0);
            }
            
            return method.apply(thisArg, args);
        };
        
        HTMLCanvasElement.prototype.toBlob = function(...args) {
            return noisify(toBlob, this, args);
        };
        
        HTMLCanvasElement.prototype.toDataURL = function(...args) {
            return noisify(toDataURL, this, args);
        };
        
        const getParameter = WebGLRenderingContext.prototype.getParameter;
        WebGLRenderingContext.prototype.getParameter = function(parameter) {
            if (parameter === 37445) {
                return 'Intel Inc.';
            }
            if (parameter === 37446) {
                return 'Intel Iris OpenGL Engine';
            }
            return getParameter.apply(this, arguments);
        };
        
        const AudioContext = window.AudioContext || window.webkitAudioContext;
        if (AudioContext) {
            const origCreateOscillator = AudioContext.prototype.createOscillator;
            AudioContext.prototype.createOscillator = function() {
                const oscillator = origCreateOscillator.apply(this, arguments);
                const origStart = oscillator.start;
                oscillator.start = function() {
                    arguments[0] = (arguments[0] || 0) + (Math.random() * 0.0001);
                    return origStart.apply(this, arguments);
                };
                return oscillator;
            };
        }
        
        const getStats = RTCPeerConnection.prototype.getStats;
        RTCPeerConnection.prototype.getStats = function() {
            return new Promise((resolve) => resolve(new Map()));
        };
        
        Object.defineProperty(navigator, 'getBattery', {
            get: () => () => Promise.resolve({
                charging: true,
                chargingTime: 0,
                dischargingTime: Infinity,
                level: 1.0,
                addEventListener: () => {},
                removeEventListener: () => {}
            })
        });
        
        Object.defineProperty(screen, 'availHeight', {
            get: () => screen.height
        });
        Object.defineProperty(screen, 'availWidth', {
            get: () => screen.width
        });
        
        const originalDate = Date;
        const originalGetTimezoneOffset = Date.prototype.getTimezoneOffset;
        Date.prototype.getTimezoneOffset = function() {
            return 300;
        };
        
        Object.defineProperty(navigator, 'hardwareConcurrency', {
            get: () => 8
        });
        
        Object.defineProperty(navigator, 'deviceMemory', {
            get: () => 8
        });
        
        Object.defineProperty(navigator, 'connection', {
            get: () => ({
                effectiveType: '4g',
                downlink: 10,
                rtt: 50,
                saveData: false
            })
        });
        
        delete window.__playwright;
        delete window.__puppeteer;
        delete window.__nightmare;
        delete window._phantom;
        delete window.callPhantom;
        delete window.__selenium_unwrapped;
        delete window.__webdriver_unwrapped;
        delete window.__driver_evaluate;
        delete window.__webdriver_evaluate;
        delete window.__selenium_evaluate;
        delete window.__fxdriver_evaluate;
        delete window.__driver_unwrapped;
        delete window.__webdriver_script_func;
        delete window.__webdriver_script_fn;
        delete navigator.__webdriver_script_fn;
        
        const canPlayType = HTMLMediaElement.prototype.canPlayType;
        HTMLMediaElement.prototype.canPlayType = function(type) {
            if (type.includes('video/mp4')) return 'probably';
            if (type.includes('video/webm')) return 'probably';
            if (type.includes('application/x-mpegURL')) return 'probably';
            if (type.includes('application/vnd.apple.mpegurl')) return 'probably';
            return canPlayType.apply(this, arguments);
        };
        
        Error.stackTraceLimit = 0;
        
        console.log('Anti-detection evasions loaded');
        """
        
        await self.page.add_init_script(evasion_script)
        
        if self.debug:
            print("✓ Advanced evasions applied")
    
    async def _intercept_request(self, route, request):
        """Intercepta todas las requests para capturar m3u8/ts"""
        url = request.url.lower()
        
        if any(ext in url for ext in ['.m3u8', '.ts', '.mp4', '.mpd', '/manifest']):
            self.captured_requests.append({
                'url': request.url,
                'method': request.method,
                'headers': request.headers,
                'type': request.resource_type
            })
            
            if '.m3u8' in url:
                self.captured_m3u8.append(request.url)
                if self.debug:
                    print(f"Captured m3u8: {request.url[:80]}...")
        
        if request.resource_type in ['media', 'xhr', 'fetch']:
            headers = dict(request.headers)
            headers['Origin'] = f"{urlparse(request.url).scheme}://{urlparse(request.url).netloc}"
            headers['Referer'] = self.page.url if self.page else request.url
            await route.continue_(headers=headers)
        else:
            await route.continue_()
    
    async def simulate_human_behavior(self, duration: float = 2.0):
        """Simula comportamiento humano realista"""
        
        start_x, start_y = random.randint(100, 500), random.randint(100, 500)
        end_x, end_y = random.randint(600, 1200), random.randint(200, 800)
        
        steps = random.randint(5, 10)
        for i in range(steps):
            t = i / steps
            control_x = (start_x + end_x) / 2 + random.randint(-50, 50)
            control_y = (start_y + end_y) / 2 + random.randint(-50, 50)
            
            x = (1-t)**2 * start_x + 2*(1-t)*t * control_x + t**2 * end_x
            y = (1-t)**2 * start_y + 2*(1-t)*t * control_y + t**2 * end_y
            
            await self.page.mouse.move(x, y)
            await asyncio.sleep(random.uniform(0.01, 0.03))
        
        scroll_amount = random.randint(200, 600)
        scroll_steps = random.randint(10, 20)
        for _ in range(scroll_steps):
            await self.page.mouse.wheel(0, scroll_amount / scroll_steps)
            await asyncio.sleep(random.uniform(0.02, 0.05))
        
        await asyncio.sleep(random.uniform(duration * 0.5, duration * 1.5))
        
        await self.page.mouse.move(
            random.randint(100, 1800),
            random.randint(100, 1000)
        )
    
    async def wait_for_video_player(self, timeout: int = 30):
        """Espera a que el player de video esté completamente cargado"""
        
        player_selectors = [
            'video',
            '[class*="player"]',
            '[id*="player"]',
            '[class*="video"]',
            '.jwplayer',
            '.video-js',
            '.plyr',
            '#player',
            '.fp-engine',
            '[data-plyr]',
        ]
        
        for selector in player_selectors:
            try:
                await self.page.wait_for_selector(selector, timeout=timeout * 1000, state='attached')
                if self.debug:
                    print(f"✓ Video player found: {selector}")
                
                await asyncio.sleep(2)
                return True
            except:
                continue
        
        if self.debug:
            print("⚠ No video player selector found, continuing...")
        return False
    
    async def extract_m3u8_from_page(self, url: str) -> Tuple[List[str], Dict]:
        """
        Extrae enlaces m3u8 de una página con máxima evasión
        
        Returns:
            Tuple[List[m3u8_urls], Dict[metadata]]
        """
        self.captured_m3u8 = []
        self.captured_requests = []
        
        if self.debug:
            print(f"\n🌐 Navigating to: {url}")
        
        await self.page.goto(url, wait_until='domcontentloaded', timeout=60000)
        
        # Esperar que la pagina cargue completamente
        await asyncio.sleep(3)
        
        await self.simulate_human_behavior(duration=2)
        
        await self.wait_for_video_player()
        
        # Intentar hacer click en el centro de la pagina para activar el video
        try:
            await self.page.mouse.click(960, 400)
            await asyncio.sleep(2)
        except:
            pass
        
        play_buttons = [
            '.vjs-big-play-button',
            '.jw-icon-playback',
            '[aria-label*="Play"]',
            'button[class*="play"]',
            '.play-button',
            '[data-play]',
            '.jw-video',
            'video',
            '#player',
            '.plyr__video-wrapper',
        ]
        
        for selector in play_buttons:
            try:
                button = await self.page.query_selector(selector)
                if button:
                    await button.click()
                    if self.debug:
                        print(f"Clicked: {selector}")
                    await asyncio.sleep(2)
            except:
                continue
        
        # Esperar mas tiempo para que el video empiece a cargar
        await asyncio.sleep(8)
        
        await self.simulate_human_behavior(duration=1.5)
        
        m3u8_urls = list(set(self.captured_m3u8))
        
        dom_sources = await self.page.evaluate("""
            () => {
                const sources = [];
                
                document.querySelectorAll('video').forEach(v => {
                    if (v.src) sources.push(v.src);
                    if (v.currentSrc) sources.push(v.currentSrc);
                    v.querySelectorAll('source').forEach(s => {
                        if (s.src) sources.push(s.src);
                    });
                });
                
                if (window.player && window.player.currentSource) {
                    sources.push(window.player.currentSource);
                }
                if (window.jwplayer) {
                    try {
                        const playlist = jwplayer().getPlaylist();
                        if (playlist && playlist[0] && playlist[0].sources) {
                            playlist[0].sources.forEach(s => sources.push(s.file));
                        }
                    } catch(e) {}
                }
                if (window.videojs) {
                    try {
                        document.querySelectorAll('.video-js').forEach(el => {
                            const player = videojs(el.id);
                            const src = player.currentSrc();
                            if (src) sources.push(src);
                        });
                    } catch(e) {}
                }
                
                if (window.hls && window.hls.url) {
                    sources.push(window.hls.url);
                }
                
                // StreamWish specific: check for file variable or sources array
                if (typeof file !== 'undefined') sources.push(file);
                if (typeof source !== 'undefined') sources.push(source);
                if (typeof videoUrl !== 'undefined') sources.push(videoUrl);
                if (typeof m3u8url !== 'undefined') sources.push(m3u8url);
                
                // Check jwplayer setup object
                if (window.jwplayerOptions && window.jwplayerOptions.file) {
                    sources.push(window.jwplayerOptions.file);
                }
                
                // Look for sources in scripts
                const scripts = document.querySelectorAll('script');
                scripts.forEach(script => {
                    const text = script.textContent || script.innerText || '';
                    const fileMatch = text.match(/file\s*[:=]\s*["']([^"']+\.m3u8[^"']*)/i);
                    if (fileMatch) sources.push(fileMatch[1]);
                    const sourceMatch = text.match(/source\s*[:=]\s*["']([^"']+\.m3u8[^"']*)/i);
                    if (sourceMatch) sources.push(sourceMatch[1]);
                    const srcMatch = text.match(/src\s*[:=]\s*["']([^"']+\.m3u8[^"']*)/i);
                    if (srcMatch) sources.push(srcMatch[1]);
                });
                
                return sources
                    .filter(s => s && (s.includes('.m3u8') || s.includes('.mpd') || s.includes('.mp4')));
            }
        """)
        
        m3u8_urls.extend(dom_sources)
        
        # Also search in page source for packed/obfuscated URLs
        page_source = await self.page.content()
        
        # Intentar decodificar JavaScript empaquetado (packed JS)
        unpacked = unpack_js(page_source)
        if unpacked:
            if self.debug:
                print("Decoded packed JavaScript")
            # Buscar URLs en el codigo decodificado
            unpacked_urls = re.findall(r'https?://[^\s"\'\<\>\\]+\.m3u8[^\s"\'\<\>\\]*', unpacked)
            m3u8_urls.extend(unpacked_urls)
        
        # Common patterns for streamwish/filemoon/vidhide
        patterns = [
            r'file\s*[:=]\s*["\']([^"\']+\.m3u8[^"\']*)',
            r'source\s*[:=]\s*["\']([^"\']+\.m3u8[^"\']*)',
            r'src\s*[:=]\s*["\']([^"\']+\.m3u8[^"\']*)',
            r'sources\s*:\s*\[\s*\{\s*file\s*:\s*["\']([^"\']+)',
            r'https?://[^\s"\'\<\>]+\.m3u8[^\s"\'\<\>]*',
            r'https?://[^\s"\'\<\>]+master\.txt[^\s"\'\<\>]*',
            r'https?://[^\s"\'\<\>]+index\.txt[^\s"\'\<\>]*',
        ]
        
        for pattern in patterns:
            matches = re.findall(pattern, page_source, re.IGNORECASE)
            for match in matches:
                if match and 'http' in match.lower():
                    m3u8_urls.append(match)
        
        # Normalize URLs: fix escaped slashes and remove duplicates
        def normalize_url(url):
            if not url:
                return url
            # Fix escaped slashes from JavaScript
            url = url.replace('\\/', '/')
            url = url.replace('\\\\', '\\')
            # Remove trailing backslashes
            url = url.rstrip('\\')
            return url
        
        m3u8_urls = [normalize_url(u) for u in m3u8_urls if u]
        # Unique URLs
        m3u8_urls = list(set(m3u8_urls))
        
        storage_data = await self.page.evaluate("""
            () => {
                const data = {};
                try {
                    for (let i = 0; i < localStorage.length; i++) {
                        const key = localStorage.key(i);
                        data[key] = localStorage.getItem(key);
                    }
                } catch(e) {}
                return JSON.stringify(data);
            }
        """)
        
        storage_m3u8 = re.findall(r'https?://[^\s\'"]+\.m3u8[^\s\'"]*', storage_data)
        # Normalize storage URLs as well
        storage_m3u8 = [normalize_url(u) for u in storage_m3u8 if u]
        m3u8_urls.extend(storage_m3u8)
        m3u8_urls = list(set(m3u8_urls))
        
        metadata = {
            'page_url': url,
            'page_title': await self.page.title(),
            'total_requests': len(self.captured_requests),
            'video_requests': len([r for r in self.captured_requests if '.m3u8' in r['url'] or '.ts' in r['url']]),
            'cookies': await self.context.cookies(),
        }
        
        if self.debug:
            print(f"\n📊 Extraction complete:")
            print(f"   - M3U8 URLs found: {len(m3u8_urls)}")
            print(f"   - Total video requests: {metadata['video_requests']}")
        
        return m3u8_urls, metadata
    
    async def download_m3u8_with_headers(self, m3u8_url: str, output_path: str):
        """
        Descarga m3u8 con los headers correctos (para verificación)
        """
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Referer': self.page.url if self.page else '',
            'Origin': f"{urlparse(m3u8_url).scheme}://{urlparse(m3u8_url).netloc}",
        }
        
        cookies = await self.context.cookies()
        cookie_str = '; '.join([f"{c['name']}={c['value']}" for c in cookies])
        headers['Cookie'] = cookie_str
        
        content = await self.page.evaluate(f"""
            fetch('{m3u8_url}', {{
                headers: {json.dumps(headers)}
            }}).then(r => r.text())
        """)
        
        Path(output_path).write_text(content)
        if self.debug:
            print(f"✓ Downloaded m3u8 to: {output_path}")
    
    async def close(self):
        """Cierra el navegador"""
        if self.context:
            await self.context.close()
        if self.browser:
            await self.browser.close()
        if self._playwright:
            await self._playwright.stop()
        if self.debug:
            print("✓ Browser closed")


async def main():
    """Ejemplo de uso del scraper anti-detección"""
    
    scraper = AntiDetectScraper(headless=True, debug=True)
    
    try:
        await scraper.init_browser()
        
        test_url = "https://streamwish.to/e/EXAMPLE123"
        
        m3u8_urls, metadata = await scraper.extract_m3u8_from_page(test_url)
        
        print("\n" + "="*60)
        print("RESULTADOS DE EXTRACCIÓN")
        print("="*60)
        
        if m3u8_urls:
            print(f"\n✅ {len(m3u8_urls)} enlace(s) encontrado(s):\n")
            for i, url in enumerate(m3u8_urls, 1):
                print(f"{i}. {url}")
                
                if i == 1:
                    await scraper.download_m3u8_with_headers(url, "output.m3u8")
        else:
            print("\n❌ No se encontraron enlaces m3u8")
            print("\nRequests capturadas:")
            for req in scraper.captured_requests[:10]:
                print(f"  - {req['url'][:80]}...")
        
        print(f"\n📊 Metadata:")
        print(f"  - Página: {metadata['page_title']}")
        print(f"  - Total requests: {metadata['total_requests']}")
        print(f"  - Video requests: {metadata['video_requests']}")
        print(f"  - Cookies: {len(metadata['cookies'])}")
        
    finally:
        await scraper.close()


if __name__ == "__main__":
    asyncio.run(main())

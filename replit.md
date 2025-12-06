# Scraper de Enlaces de Video - TMDB

## Descripción
Aplicación web de scraping que extrae enlaces de video (.mp4, .m3u8) desde servicios de streaming. Utiliza la API de TMDB para buscar películas y series, y luego extrae los enlaces embed y directos desde múltiples sitios:
- **embed69.org**: Sitio principal, usa IMDB ID obtenido de TMDB
- **cuevana.is** (y variantes): Sitio adicional, usa URLs directas

## Características Principales
- **Búsqueda TMDB**: Buscar películas y series por nombre o ID
- **Multi-sitio**: Soporte para embed69.org y cuevana.is (y variantes como cuevana.biz)
- **Extracción de enlaces embed**: Obtiene enlaces de servidores como VidHide, StreamWish, Filemoon, Voe, Doodstream, etc.
- **Extracción de enlaces directos (.mp4/.m3u8)**: Usa análisis de código fuente y logs de rendimiento de Chrome
- **Soporte multi-idioma**: Latino (LAT), Español (ESP), Subtitulado (SUB)
- **Extracción de series completas**: Puede extraer todas las temporadas y episodios
- **Resultados unificados**: Los enlaces incluyen el campo `sitio_origen` para identificar la fuente

## Tecnologías
- **Backend**: Python 3.11, Flask
- **Scraping**: Selenium estándar con logging de rendimiento de Chrome, BeautifulSoup4
- **Navegador**: Chromium + ChromeDriver (sistema Nix)
- **API**: TMDB (The Movie Database)
- **Frontend**: HTML5, CSS3, JavaScript vanilla

## Estructura del Proyecto
```
.
├── app.py                     # Aplicación Flask principal
├── scrapers/                  # Módulo de scrapers
│   ├── __init__.py            # Exporta scrapers
│   ├── base_scraper.py        # Clase base abstracta
│   ├── cuevana_scraper.py     # Scraper para cuevana.is
│   └── embed69_scraper.py     # Scraper para embed69.org
├── templates/
│   └── index.html             # Interfaz web
├── static/                    # Archivos estáticos
├── attached_assets/           # Assets y archivos adjuntos
└── replit.md                  # Este archivo
```

## Dependencias del Sistema
- `chromium` - Navegador para scraping
- `chromedriver` - Driver de Chrome para Selenium

## Arquitectura de Scrapers

### BaseScraper (Clase Abstracta)
Proporciona funcionalidad común:
- Creación y gestión de drivers de Selenium
- Identificación de servidores de video (streamwish, vidhide, filemoon, etc.)
- Extracción de videos del código fuente
- Delays de seguridad para scraping respetuoso

### CuevanaScraper
- Extrae enlaces de cuevana.is y variantes
- Soporta búsqueda de contenido
- Extrae información de temporadas y episodios
- **Extracción en dos pasos**:
  1. Parsea el JSON embebido en la página con los servidores disponibles
  2. Navega a cada URL de `player.cuevana.is/player.php` y extrae la variable JavaScript `var url = '...'`
- Devuelve enlaces embed reales (ej: `https://streamwish.to/e/...`, `https://vidhide.com/e/...`)

### Embed69Scraper
- Wrapper del scraper existente para embed69.org
- Usa IMDB ID para construir URLs
- Soporta descifrado de enlaces encriptados

## API Endpoints

### Extracción de Enlaces
- `POST /extract` - Extrae enlaces de película/serie (soporta selección de sitio: embed69, cuevana, both)
- `POST /extract_cuevana` - Endpoint específico para Cuevana
- `POST /extract_direct` - Extrae enlace directo de un embed
- `POST /extract_direct_batch` - Extrae enlaces directos en lote

### TMDB
- `POST /extract_tmdb` - Extrae datos/imágenes de TMDB
- `GET /search_tmdb` - Búsqueda en TMDB
- `GET /search_cuevana` - Búsqueda en Cuevana

### Control
- `POST /stop_extraction` - Detiene la extracción en curso
- `GET /` - Página principal

## Parámetros de Extracción

### source_site
- `embed69` (default): Solo extrae de embed69.org usando TMDB ID
- `cuevana`: Solo extrae de Cuevana usando URL directa
- `both`: Extrae de ambos sitios y combina resultados

### Otros Parámetros
- `tmdb_id`: ID de TMDB (requerido para embed69)
- `cuevana_url`: URL de la película/serie en Cuevana
- `type`: movie/series
- `video_language`: LAT/ESP/SUB
- `server`: Filtro por servidor (vidhide, streamwish, etc.)
- `season`, `episode`: Para series específicas
- `extraction_mode`: specific/full_season/season_range

## Estrategias de Extracción de Video
1. **Análisis de código fuente**: Busca patrones regex para URLs .mp4/.m3u8
2. **Variables JavaScript**: Evalúa variables globales (file, source, videoUrl, etc.)
3. **Elementos DOM**: Busca elementos `<video>` y `<source>`
4. **Logs de rendimiento**: Captura peticiones de red del navegador
5. **Performance API**: Usa performance.getEntriesByType para recursos cargados
6. **Navegación de iframes**: Entra a iframes para buscar videos embebidos
7. **Clicks en botones de servidor**: Simula clicks para cargar diferentes servidores

## Configuración
- El servidor corre en `0.0.0.0:5000`
- Usa la API key de TMDB incluida en el código
- Requiere Chromium y ChromeDriver instalados en el sistema

## Última Actualización
- Diciembre 2025 (v3): **Scraper de Cuevana completamente reescrito** para seguir el flujo real de extracción:
  1. Carga la página de cuevana.is y extrae el JSON con los servidores
  2. Navega a cada URL de `player.cuevana.is/player.php?h=...`
  3. Extrae la variable JavaScript `var url = 'https://streamwish.to/e/...'`
  4. Devuelve enlaces embed reales listos para usar
- Diciembre 2025 (v2): Generación automática de URLs de cuevana.is usando ID de TMDB y título del contenido. Cuando el usuario busca contenido por nombre en TMDB y selecciona cuevana.is como fuente, la URL se genera automáticamente en el formato: `https://www.cuevana.is/pelicula/{tmdb_id}/{titulo-slug}` o `https://www.cuevana.is/serie/{tmdb_id}/{titulo-slug}`. El título se convierte a slug (minúsculas, sin acentos, guiones en lugar de espacios).
- Diciembre 2025 (v1): Agregado soporte multi-sitio (embed69.org + cuevana.is). Nueva arquitectura modular de scrapers con clases BaseScraper, CuevanaScraper y Embed69Scraper. Campo sitio_origen en resultados para identificar fuente.

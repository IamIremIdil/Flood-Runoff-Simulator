# Materials, Software & Data Needed

Everything required is **free and open-source (0 TL direct cost)** and runs on a standard personal computer or university lab machine.

| Category | Item | Purpose in Project |
|---|---|---|
| **Runtime & Tools** | Python 3.11+, Git, Docker & Docker Compose, VS Code | Development, version control, and reproducible container deployment |
| **Python Hydrology & GIS** | `numpy`, `rasterio`, `pyproj`, `shapely`, `pysheds`, `scipy` | Raster reprojection, DEM pit filling, Level 1 flow accumulation, Level 2 SWE math |
| **Python Data & API** | `fastapi`, `uvicorn`, `pydantic`, `pyyaml`, `pandas`, `matplotlib`, `requests`, `pystac-client` | REST API, config parsing, STAC/Overpass data fetching, analysis and validation plots |
| **Testing** | `pytest`, `httpx` | Automated tests for data, terrain, solver stability, and mass conservation |
| **Frontend 3D Graphics** | Three.js (loaded via ES Module CDN), HTML5/CSS3/Vanilla JS | Browser-based 3D terrain mesh, animated depth playback, interactive click-to-edit scenarios |
| **Global Elevation Data** | Copernicus GLO-30 (via Element84 Earth Search STAC) or FABDEM GeoTIFF | 30 m global terrain elevation (no API key needed for Earth Search STAC) |
| **Global Land Cover** | ESA WorldCover 10 m (via Microsoft Planetary Computer STAC) | Assigns Manning's roughness (*n*) and infiltration rates per land class |
| **Vector Obstacles** | OpenStreetMap (via Overpass API) | Building footprints (burned as flow obstacles) and stream/road geometry |
| **Optional Validation Data** | Oct 2026 Ayazağa flood records/news maps; optional MGM / İSKİ rainfall records | Comparing flagged flood zones against observed flooding |
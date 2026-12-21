# MapsMonitoring Pro

**Land use / land cover (LULC) monitoring for Windows: urban sprawl, mine environment sprawl, 32 spectral indices, drone and satellite imagery, a Google Earth Engine link for big jobs, and one-click HTML/PDF reports.**

Portable: download the zip, unzip it anywhere (even a USB stick), double-click `MapsMonitoringPro.exe`. No Python, no admin rights, no GIS install needed.

---

## What it does

| Area | Features |
|---|---|
| **Imagery** | Sentinel-2, Landsat 5/7/8/9, PlanetScope (4/8-band), drone RGB orthomosaics, DJI P4M / Mavic 3M, MicaSense. Any GeoTIFF / JP2 / IMG / VRT. Sensor presets set the band order and reflectance scaling automatically; everything can be overridden. Scenes with different sensors or resolutions are aligned to one grid automatically. Very large drone orthomosaics are processed block by block. |
| **Indices (32)** | *Vegetation:* NDVI, SAVI, MSAVI, EVI, GNDVI, NDRE, NDMI. *Water:* NDWI, MNDWI, AWEInsh, NDTI (turbidity). *Urban:* NDBI, UI, BU, IBI, NBAI, BAEI, EBBI. *Bare soil:* BSI, DBSI. *Mining / geology:* Iron Oxide Ratio, Ferrous Minerals Ratio, Clay (hydroxyl) Ratio, Ferric Iron Index, Normalised Iron Index. *Disturbance:* NBR, NBR2. *Drone RGB:* VARI, ExG, ExGR, GLI, NGRDI, RGBVI, TGI. |
| **LULC classification** | Index rules (no training), Random Forest (supervised, with accuracy, kappa and confusion matrix), K-means (unsupervised). Majority-filter smoothing. Classes: water, dense vegetation, sparse vegetation, built-up, bare soil, mine/quarry/tailings. |
| **Change detection** | Area per class per date, from-to transition matrix, gains/losses, change map GeoTIFF, index differencing. |
| **Urban sprawl** | Built-up area and annual growth rate, Urban Expansion Intensity Index (UEII) with speed class, Shannon entropy (compact vs dispersed), landscape metrics (patches, LPI, edge density, PLAND), growth type per new patch (infill / edge-expansion / outlying "leapfrog"), SDG 11.3.1 land-consumption-to-population-growth ratio. |
| **Mine monitoring** | Disturbed-land footprint (pits, dumps, tailings, haul roads, pit lakes) inside the mine lease, expansion rate, rehabilitation (disturbed land that re-vegetated), vegetation impact rings around the mine (0-250 m, 250-500 m, ...), pit-lake / river turbidity, mine index maps (BSI, iron oxide, clay, ferrous). |
| **Google Earth Engine** | For large areas and long periods: index time series, urban and mine sprawl series (Landsat 1984+ / Sentinel-2 2017+), LULC change with Google Dynamic World, long-term built-up from JRC GHSL (1975-2025), Random Forest on Earth Engine, download or export composites + indices to Google Drive, copy a ready-made Code Editor script. Results flow straight into the report. |
| **Reports** | Self-contained HTML (one file, images embedded, prints nicely) plus A4 PDF and CSV tables. Maps include scale bar, north arrow, legend and coordinates. Add title, author, organisation, logo and introduction. |

## Install

### Option A - portable (recommended)
1. Go to the repository's **Releases** page (or the **Actions** tab, latest successful run, artifact `MapsMonitoringPro-windows`).
2. Download `MapsMonitoringPro-<version>-windows-portable.zip`, unzip, run `MapsMonitoringPro.exe`.
   Settings stay inside the folder (`portable.txt`), so the app can live on a USB stick.

### Option B - installer
Download `MapsMonitoringPro-<version>-setup.exe` from the same place. It installs per-user (no admin) with Start-menu and desktop shortcuts.

### Option C - from source (Windows, macOS, Linux)
Install Python 3.10+ then double-click `run_windows.bat`, or:
```bash
pip install -e ".[gee]"
mapsmonitoring-pro            # desktop app
mapsmon --help                # command line
```

## Quick start
1. **Help > Load demo data** to try everything on a synthetic town and open-pit mine (2018 vs 2024).
2. With your own data: **1 Data** tab > *Add images* (one per date, the year is read from the filename) > check the sensor preset.
3. Run **2 Indices**, **3 LULC & change**, **4 Urban sprawl** or **5 Mine monitoring**. Maps and charts appear on the right; GeoTIFFs go to the output folder.
4. **7 Report** > fill in the title > *Generate report*. The HTML report opens in your browser; PDF and CSV tables are next to it.

### Which images to load
The analysis needs **one multiband GeoTIFF per date** (all bands of that date in one file):

| You have | What to do |
|---|---|
| Drone orthomosaic (RGB or multispectral) | *Add images* directly, preset *Drone RGB* / *DJI P4M* / *MicaSense*. For large ones keep *Downsampling* at 4-16. |
| Sentinel-2 L2A download (`.zip`, `.SAFE` folder or separate `B02`, `B03` ... `.jp2` files) | **Stack bands...** on the Data page. Pick the zip, the `.SAFE` folder or the band files. |
| Landsat 8/9 or 4/5/7 Collection 2 **Level-2** (`..._SR_B1.TIF` ... `SR_B7.TIF` or the `.tar`) | **Stack bands...**. Level-1 files (`_B1.TIF` without `SR_`) are refused: download Level-2. |
| GeoTIFF exported from the Earth Engine tab | *Add images* directly. |

*Stack bands* finds the bands (also inside the zip / tar), resamples them onto one grid (Sentinel-2 10 m; 20 m bands
upsampled), optionally clips to the study area and masks clouds (SCL / QA_PIXEL), writes
`<output>/stacks/<sensor>_<date>_<tile>_stack.tif` and adds it with the right preset, date, scale and offset
(Sentinel-2 processing baseline 04.00+ offset is applied automatically). A full Sentinel-2 tile is 110 x 110 km:
**clip to your study area** to keep full 10 m detail. Images larger than 16 million pixels per band are analysed with
automatic downsampling so the app does not run out of memory.

If the app ever closes unexpectedly, the details are in `crash.log` in the settings folder
(`%APPDATA%\MapsMonitoringPro`, or next to the app in the portable version).

### Drone imagery tips
* RGB orthomosaics: preset *Drone RGB* (8-bit; for 16-bit set scale `1/65535` in *Band mapping*). RGB indices and the RGB-based classification/mine footprint are available.
* Multispectral (DJI P4M, Mavic 3M, MicaSense): use the reflectance maps exported by DJI Terra / Pix4D / Metashape and the matching preset.
* For orthomosaics of several GB set *Analysis downsampling* to 4-16. Index GeoTIFFs are still written at full resolution.

### Random Forest training data
Draw polygons or points in QGIS / Google Earth, give them an integer field `class` (1 water, 2 dense vegetation, 3 sparse vegetation, 4 built-up, 5 bare soil, 6 mine) and save as GeoJSON (WGS84).

## Google Earth Engine setup (one time)
1. Register a Google Cloud project for Earth Engine: <https://code.earthengine.google.com/register> (free for research, education and non-profit use; commercial use needs a paid plan).
2. In the **6 Earth Engine** tab enter the project ID and click *Connect / sign in*. A browser window opens once; the login is cached.
3. Give an area of interest (GeoJSON or `xmin, ymin, xmax, ymax` in degrees), years, sensor and analysis, then *Run on Earth Engine*.
   For unattended use point the tab at a service-account key JSON.

## Command line
```bash
mapsmon list-indices
mapsmon indices scene.tif --preset S2_L2A_10 --indices NDVI NDBI BSI IOR -o out --report
mapsmon urban city_2015.tif city_2024.tif --years 2015 2024 --population 120000 165000 -o out --report
mapsmon mine mine_2018.tif mine_2024.tif --years 2018 2024 --lease lease.geojson -o out --report
mapsmon lulc a.tif b.tif --method random_forest --training train.geojson -o out --report
mapsmon stack S2A_MSIL2A_20240115T081229_N0510_R078_T35JPM_20240115T112233.zip --aoi site.geojson -o stacks
mapsmon stack LC09_L2SP_170078_20240110_20240111_02_T1_SR_B*.TIF --mask-clouds -o stacks
mapsmon demo -o demo_out
```

## Building the Windows app yourself
Every push to `main` runs the tests on Windows and Linux and builds the portable zip and installer with GitHub Actions (`.github/workflows/build-windows.yml`). Push a tag like `v0.1.0` to publish a GitHub Release with both files. Locally on Windows:
```bat
pip install -e ".[gee,dev]"
pyinstaller packaging\mapsmon.spec --noconfirm
```

## Project layout
```
mapsmon/
  indices.py      index library (numpy + Earth Engine expressions from one definition)
  sensors.py      sensor presets (band order, scaling)
  raster.py       reading/writing rasters, alignment, block processing
  stack.py        stacks Sentinel-2 / Landsat band files (or .zip/.tar/.SAFE) into one GeoTIFF
  classify.py     rules / Random Forest / K-means, accuracy assessment
  change.py       areas, transition matrix, change maps, index differencing
  sprawl.py       urban sprawl metrics (UEII, entropy, LEI growth types, SDG 11.3.1)
  mine.py         mine footprint, expansion, rehabilitation, impact rings, water
  gee.py          Google Earth Engine connector
  report.py       maps, charts, HTML/PDF reports
  workflows.py    one-call pipelines used by GUI and CLI
  gui/            PySide6 desktop interface
packaging/        PyInstaller spec, Inno Setup installer, icon
docs/             method notes
```

## Method notes
See [docs/METHODS.md](docs/METHODS.md) for formulas, thresholds and references. Index-rule thresholds are sensible defaults for Sentinel-2 / Landsat surface reflectance; check them against your site (or use Random Forest) before formal reporting.

## License
MIT

# Methods and formulas

All band values are surface reflectance (0-1). Generic band names: blue, green, red, rededge, nir, swir1, swir2, tir (thermal, Kelvin).

## Spectral indices

### Vegetation

| Key | Name | Formula | Use | Reference |
|---|---|---|---|---|
| NDVI | Normalized Difference Vegetation Index | `(nir - red) / (nir + red)` | Vegetation vigour / green cover. >0.3 usually vegetated. | Rouse et al. 1974 |
| SAVI | Soil Adjusted Vegetation Index | `1.5 * (nir - red) / (nir + red + 0.5)` | NDVI corrected for soil brightness (L=0.5); good for sparse cover and mine rehab. | Huete 1988 |
| MSAVI | Modified Soil Adjusted Vegetation Index | `(2 * nir + 1 - sqrt((2 * nir + 1) ** 2 - 8 * (nir - red))) / 2` | Self-adjusting soil line; robust on bare mine land. | Qi et al. 1994 |
| EVI | Enhanced Vegetation Index | `2.5 * (nir - red) / (nir + 6 * red - 7.5 * blue + 1)` | Less saturation over dense canopy, reduced atmospheric noise. | Huete et al. 2002 |
| GNDVI | Green NDVI | `(nir - green) / (nir + green)` | Chlorophyll-sensitive NDVI variant. | Gitelson et al. 1996 |
| NDRE | Normalized Difference Red Edge | `(nir - rededge) / (nir + rededge)` | Vegetation stress; needs a red-edge band (Sentinel-2, multispectral drones). | Barnes et al. 2000 |
| NDMI | Normalized Difference Moisture Index | `(nir - swir1) / (nir + swir1)` | Vegetation water content; drought / dust stress near mines. | Gao 1996 |

### Water

| Key | Name | Formula | Use | Reference |
|---|---|---|---|---|
| NDWI | Normalized Difference Water Index | `(green - nir) / (green + nir)` | Open water >0. | McFeeters 1996 |
| MNDWI | Modified NDWI | `(green - swir1) / (green + swir1)` | Open water, suppresses built-up noise; pit lakes and tailings ponds. | Xu 2006 |
| AWEInsh | Automated Water Extraction Index (no shadow) | `4 * (green - swir1) - (0.25 * nir + 2.75 * swir2)` | Water extraction in urban areas. | Feyisa et al. 2014 |
| NDTI | Normalized Difference Turbidity Index | `(red - green) / (red + green)` | Water turbidity; sediment / mine runoff in rivers and ponds (use on water pixels). | Lacaux et al. 2007 |

### Urban / built-up

| Key | Name | Formula | Use | Reference |
|---|---|---|---|---|
| NDBI | Normalized Difference Built-up Index | `(swir1 - nir) / (swir1 + nir)` | Built-up / impervious surfaces >0. | Zha et al. 2003 |
| UI | Urban Index | `(swir2 - nir) / (swir2 + nir)` | Urban density. | Kawamura et al. 1996 |
| BU | Built-up Index (NDBI - NDVI) | `(swir1 - nir) / (swir1 + nir) - (nir - red) / (nir + red)` | Binary built-up separation (>0 built-up). | He et al. 2010 |
| IBI | Index-based Built-up Index | `(2 * swir1 / (swir1 + nir) - (nir / (nir + red) + green / (green + swir1))) / (2 * swir1 / (swir1 + nir) + (nir / (nir + red) + green / (green + swir1)))` | Combines NDBI, SAVI-like and MNDWI terms; strong built-up contrast. | Xu 2008 |
| NBAI | Normalized Built-up Area Index | `(swir2 - swir1 / green) / (swir2 + swir1 / green)` | Built-up extraction. | Waqar et al. 2012 |
| BAEI | Built-up Area Extraction Index | `(red + 0.3) / (green + swir1)` | Built-up extraction; low values = built-up. | Bouzekri et al. 2015 |
| EBBI | Enhanced Built-up and Bareness Index | `(swir1 - nir) / (10 * sqrt(swir1 + tir))` | Built-up and bare land; needs a thermal band in brightness temperature (Landsat). | As-syakur et al. 2012 |

### Bare soil

| Key | Name | Formula | Use | Reference |
|---|---|---|---|---|
| BSI | Bare Soil Index | `((swir1 + red) - (nir + blue)) / ((swir1 + red) + (nir + blue))` | Exposed soil; mine pits, haul roads, dumps, construction sites. | Rikimaru et al. 2002 |
| DBSI | Dry Bare-Soil Index | `(swir1 - green) / (swir1 + green) - (nir - red) / (nir + red)` | Dry bare soil in arid areas. | Rasul et al. 2018 |

### Mining / geology

| Key | Name | Formula | Use | Reference |
|---|---|---|---|---|
| IOR | Iron Oxide Ratio | `red / blue` | Iron oxides / gossans / oxidised waste dumps and tailings. | Segal 1982 |
| FMR | Ferrous Minerals Ratio | `swir1 / nir` | Ferrous (Fe2+) bearing minerals. | Segal 1982 |
| CMR | Clay Minerals (Hydroxyl) Ratio | `swir1 / swir2` | Clay / hydroxyl alteration minerals, tailings. | Drury 1987 |
| FII | Ferric Iron Index | `swir2 / nir + green / red` | Ferric iron (Fe3+) composite ratio. | van der Meer et al. 2014 |
| NDII_MINE | Normalized Difference Iron Index | `(red - blue) / (red + blue)` | Normalised iron-oxide contrast (bounded version of IOR). |  |

### Burn / disturbance

| Key | Name | Formula | Use | Reference |
|---|---|---|---|---|
| NBR | Normalized Burn Ratio | `(nir - swir2) / (nir + swir2)` | Burnt / cleared land; difference (dNBR) shows disturbance. | Key & Benson 2006 |
| NBR2 | Normalized Burn Ratio 2 | `(swir1 - swir2) / (swir1 + swir2)` | Post-disturbance recovery; also sensitive to hydroxyl minerals. | Storey et al. 2016 |

### Drone RGB

| Key | Name | Formula | Use | Reference |
|---|---|---|---|---|
| VARI | Visible Atmospherically Resistant Index | `(green - red) / (green + red - blue)` | Green cover from RGB cameras. | Gitelson et al. 2002 |
| ExG | Excess Green | `2 * green / (red + green + blue) - red / (red + green + blue) - blue / (red + green + blue)` | Vegetation vs soil from RGB (chromatic coordinates). | Woebbecke et al. 1995 |
| ExGR | Excess Green minus Excess Red | `(2 * green - red - blue) / (red + green + blue) - (1.4 * red - green) / (red + green + blue)` | Vegetation segmentation; >0 vegetation. | Meyer & Neto 2008 |
| GLI | Green Leaf Index | `(2 * green - red - blue) / (2 * green + red + blue)` | Leaf / green cover from RGB. | Louhaichi et al. 2001 |
| NGRDI | Normalized Green-Red Difference Index | `(green - red) / (green + red)` | Vegetation vs bare ground from RGB. | Tucker 1979 |
| RGBVI | RGB Vegetation Index | `(green ** 2 - red * blue) / (green ** 2 + red * blue)` | Biomass proxy from RGB. | Bendig et al. 2015 |
| TGI | Triangular Greenness Index | `green - 0.39 * red - 0.61 * blue` | Chlorophyll proxy for RGB (normalised form). | Hunt et al. 2013 |

## LULC rule classifier (defaults)

Applied in priority order (later rules overwrite earlier ones):

1. Every valid pixel starts as **bare soil (5)**.
2. **Built-up (4)**: NDBI > 0 and BU > -0.1 and BSI < 0.15 (very bright bare soil is kept out).
3. **Mine / quarry (6)**: BSI > 0.15 and Iron Oxide Ratio > 2.2 (or bare land inside a supplied mine lease).
4. **Sparse vegetation (3)**: NDVI > 0.25; **dense vegetation (2)**: NDVI > 0.5 (drone RGB: ExGR > 0 / > 0.2).
5. **Water (1)**: MNDWI > 0 (NDWI > 0 without SWIR).

Thresholds live in `classify.RuleThresholds`. Rules are a fast first pass; use Random Forest with field-checked
training data for formal reporting.

## Urban sprawl

* **Annual growth rate** = ((A2/A1)^(1/t) - 1) x 100
* **UEII** = (A2 - A1) / (TA x t) x 100 (TA = study area). Classes (Liu et al. 2002): <0.28 very slow, 0.28-0.59 slow, 0.59-1.05 medium, 1.05-1.92 high, >1.92 very high.
* **Shannon entropy** H = -sum(p_i ln p_i) over 8 concentric rings (or sectors) around the centre, normalised by ln(8). Values near 1 = dispersed growth (sprawl).
* **Landscape Expansion Index** (Liu et al. 2010) per new built-up patch: share of old built-up in a 1-pixel buffer. >50 infill, 0-50 edge-expansion, 0 outlying / leapfrog.
* **SDG 11.3.1**: LCR = ln(A2/A1)/t, PGR = ln(P2/P1)/t, ratio LCRPGR = LCR / PGR (>1 means land is consumed faster than population grows).
* Landscape metrics: number of patches, PLAND, Largest Patch Index, mean patch size, edge density, patch density (8-connectivity).

## Mine monitoring

* **Disturbed land** = NDVI < 0.2 and (BSI > 0.1 or Iron Oxide Ratio > 1.4), plus water (MNDWI > 0) inside the lease (pit lakes, tailings ponds); patches smaller than 20 pixels are removed. Drone RGB uses ExGR < 0.
* **Expansion** = newly disturbed area per period; **rehabilitation** = previously disturbed pixels now with NDVI > 0.3.
* **Impact rings**: NDVI statistics in distance bands (0-250, 250-500, 500-1000, 1000-2000, 2000-5000 m) from the disturbed edge. Lower NDVI close to the mine than further away suggests dust / degradation impact.
* **Water**: NDTI (turbidity) and red/blue ratio averaged over water pixels.

## Earth Engine datasets

* Sentinel-2 SR Harmonized (`COPERNICUS/S2_SR_HARMONIZED`) masked with Cloud Score+ (`GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED`, cs_cdf >= 0.6).
* Landsat 5/7/8/9 Collection 2 Level-2 (`LANDSAT/L*0*/C02/T1_L2`), QA_PIXEL fill/cloud/shadow/cirrus masked, scale 2.75e-5, offset -0.2.
* Google Dynamic World V1 (`GOOGLE/DYNAMICWORLD/V1`) - annual mode of the `label` band.
* JRC GHSL P2023A built-up surface (`JRC/GHSL/P2023A/GHS_BUILT_S`), 100 m, 5-year epochs 1975-2030.

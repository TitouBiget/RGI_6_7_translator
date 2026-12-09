# RGI6 → RGI7 Translator

Tools to translate glacier IDs from **RGI v6** to **RGI v7**, assess the quality
of the translation, and visualize the result on a map.

The repository contains four scripts:

| File | Role |
|---|---|
| `download_RGIs.py` | **Run this once first**: downloads and installs the RGI6/RGI7 shapefiles into `./RGI_data/`. |
| `core.py` | Core translator: matching functions (name, GLIMSId, morpho-geographic approach) + test function. |
| `translator.py` | **Catalog** translation: processes all RGI regions and produces the dictionaries + performance metrics. |
| `compare_maps.py` | **Visual demo**: translates the glaciers of an area (AOI) and plots RGI6 vs translated RGI7 outlines on a satellite basemap. |

## Quick start

```bash
# 1. install the Python dependencies
pip install geopandas shapely pandas numpy tqdm cartopy contextily matplotlib adjustText

# 2. download the RGI data ONCE (fills ./RGI_data/, ~1 GB) -- required before anything else
python download_RGIs.py

# 3. then use any of the tools:
python compare_maps.py     # visual demo on an AOI
python translator.py       # full catalog translation
```

## 1. Data setup (`download_RGIs.py`)

**You must run `python download_RGIs.py` once before using `core.py`, `translator.py`
or `compare_maps.py`** — they read the shapefiles from `./RGI_data/unziped_rgi6/` and
`./RGI_data/unziped_rgi7/`.

What it does:
- creates `RGI_data/unziped_rgi6/NN_Region/` and `RGI_data/unziped_rgi7/NN_Region/`
  (folder names start with the zero-padded region number, because the project scripts
  index shapefiles with `sorted(glob('RGI_data/unziped_rgi*/*/*.shp'))[region - 1]`);
- downloads the official per-region zips and extracts the `.shp` + sidecars
  (`.shx/.dbf/.prj/.cpg`) into each folder;
- validates every download (HTML/XML/JSON error or login pages are rejected,
  `zipfile.is_zipfile` is required), so a dead source never produces a corrupt file;
- skips regions that are already installed, and deletes the zips afterwards
  (use `--keep-zips` to keep them).

Sources, tried in order:
- **RGI6**: public OGGM Bremen mirror of glims.org, then glims.org itself;
- **RGI7**: public IHP-WINS (UNESCO) copy of the official NSIDC zips for regions
  01–19 (direct URLs, re-read from its CKAN API if they change), then NSIDC
  `daacdata` zips (now behind a NASA Earthdata login — pages are rejected), then
  the NSIDC global zip, then `--local-zips`.

Useful options:

```bash
python download_RGIs.py --check                 # only test the URLs, download nothing
python download_RGIs.py --regions 13,14,18      # install only some regions
python download_RGIs.py --rgi6-only             # RGI6 only
python download_RGIs.py --rgi7-only             # RGI7 only
python download_RGIs.py --local-zips zips/      # use zips downloaded by hand
python download_RGIs.py --wfs                   # (rgi7) also try the experimental GLIMS WFS SHAPE-ZIP source
```

Note: RGI7 has 20 first-order regions (v6 region 19 was split into 19 "Subantarctic and
Antarctic Islands" and 20 "Antarctic Mainland"). Region 19 is installed into
`19_AntarcticSubantarctic` so that `path7[19-1]` matches RGI6 region 19; region 20 is
**not** on the public mirror — download `RGI2000-v7.0-G-20_antarctic_mainland.zip`
from NSIDC (free Earthdata account, https://urs.earthdata.nasa.gov) and re-run with
`--local-zips <folder>`. Region 20 is optional: it does not shift the indices of
regions 01–19.

## Working directory

After running the downloader, your folder looks like:

```
RGI_translator/
├── download_RGIs.py         # data downloader (run once)
├── core.py                  # core module: initCoord, RGItranslation, testTranslation, ...
├── translator.py            # catalog translation: all regions -> dictionaries + perf CSV
├── compare_maps.py          # visual demo: RGI6 vs translated RGI7 map (AOI presets)
├── README.md
├── RGI_data/                # filled by download_RGIs.py (not in git, see .gitignore)
│   ├── unziped_rgi6/
│   │   ├── 01_Alaska/
│   │   │   └── *.shp        # RGI6 shapefile of region 01 (+ .shx/.dbf/.prj/.cpg)
│   │   ├── 02_WesternCanadaUS/
│   │   ├── ...
│   │   └── 19_AntarcticSubantarctic/
│   └── unziped_rgi7/
│       ├── 01_Alaska/
│       │   └── *.shp        # RGI7 shapefile of region 01
│       ├── ...
│       ├── 19_AntarcticSubantarctic/
│       └── 20_AntarcticMainland/   # optional, via --local-zips (NSIDC + Earthdata)
└── rgi6_7G_dict/            # created automatically by translator.py (outputs)
    ├── rgi6_7G_dict_reg1.csv
    ├── ...
    ├── rgi6_7G_dict_reg19.csv
    └── rgi6_7G_dict_perf.csv
```

Suggested `.gitignore`:

```
RGI_data/
rgi6_7G_dict/
*.png
*.pgw
__pycache__/
```

(Manual alternative: if you prefer, unzip the official RGI zips yourself into
`RGI_data/unziped_rgi6/` and `RGI_data/unziped_rgi7/`, one folder per region named
`NN_RegionName`.)

## 2. Demo (`compare_maps.py`, recommended to start with)

The map script compares, for a given area, the RGI6 outlines and the RGI7 outlines
**after translation**:

1. Open the script and pick an AOI in the *Main parameters* block:
   - a **preset**: `BBOX = BBOX_presets['Naimonayi']` (Naimonayi, Baghiratti, MontBlanc, FitzRoy),
     with `RGI_REGIONS = RGI_REGIONS_presets['Naimonayi']`;
   - or a **custom bbox** `(xmin, ymin, xmax, ymax)` + the list of RGI regions.
2. Run the script. It:
   - loads the RGI6 and RGI7 glaciers of the area (`get_rgi_id`),
   - translates each RGI6 glacier with `core.RGItranslation` (calling `core.initCoord`
     at each region switch),
   - displays two maps (RGI6 on top, translated RGI7 on the bottom) on an Esri World
     Imagery satellite basemap (contextily, no API key),
   - hatches in **red** the expected RGI7 glaciers that were **not translated**,
   - saves `rgi6_to_rgi7.png`.
3. Options: `SHOW_LABELS=True` (write IDs on the map), `TO_QGIS=True`
   (georeferenced export `map6.png`/`map7.png` + `.pgw` world files, EPSG:4326),
   `PRINT_CONSOLE_DETAILS=True` (per-glacier translation details in the console).

**One colour = one RGI7 glacier.** Several RGI6 glaciers merged into the same RGI7
glacier share its colour (it can't happen if `uniqueMode=True`), and each RGI7 outline
is drawn only once, so the colours of the two maps always match.

## 3. Simple translation, step by step (`core.RGItranslation`)

```python
core.initCoord(path6_region, path7_region)   # once per region
res = core.RGItranslation('RGI60-13.06359', maxScore=0.3, searchRadiusCoef=1,
                          areaThreshold=49, uniqueMode=True)
```

### Input parameters

| Parameter | Default | Meaning |
|---|---|---|
| `rgi_id6` | — | RGI6 ID of the glacier to translate (e.g. `RGI60-13.06359`). |
| `maxScore` | 0.3 | Threshold on the morpho matching score (0 = no candidate accepted, 1 = all accepted). The smaller, the stricter the translation. |
| `searchRadiusCoef` | 1 | Coefficient of the search radius around the glacier (radius = `max(sqrt(Area)*0.05*searchRadiusCoef, 0.03)` degrees). |
| `areaThreshold` | 49 | Maximum accepted relative area difference, in **percent** (49 = 49%). |
| `testMode` | False | `True` = skips the name/GLIMSId shortcuts and keeps all candidates (test only). |
| `uniqueMode` | False | `True` = an RGI7 glacier can only be assigned to one RGI6 glacier (and vice versa): used IDs are removed from the global tables. |

### Internal workflow

1. **Name match** (`testMode=False` only): if the RGI6 glacier name is unique in the
   region and present in RGI7 (`nameDic`), and the relative area difference with the
   candidate is ≤ `areaThreshold`, the candidate is returned (`method='glac_name'`).
2. **GLIMSId match** (`testMode=False` only): same with the GLIMS identifier
   (`glimsDic`) → `method='glims_id'`.
3. **Morpho-geographic approach** (always tried last):
   - `glc` = `[CenLon, CenLat]` coordinates of the RGI6 glacier;
   - `findNearest` returns the RGI7 glaciers within the search radius;
   - in normal mode, candidates already assigned by name/GLIMSId are excluded;
     in `testMode=True`, **all** candidates are kept (including the correct answer);
   - for each candidate we compute:
     - `list_hd`: **Hausdorff distance** between the geometries (`getHaussDist`, see https://en.wikipedia.org/wiki/Hausdorff_distance),
     - `list_ar`: relative area difference (`getAreaDiff`),
     - `list_it`: `1 - intersection_area / max(areas)` (the smaller, the better the outlines overlap);
   - `score = (normalize(hd) + it) / 2` for each candidate;
   - `best_rank` = index of the best score (`np.nanargmin`);
   - **acceptance** if `score[best_rank] < maxScore` **and**
     (`area[best_rank] <= areaThreshold/100` **or** a single candidate).

### Output

A dictionary:

| Field | Meaning |
|---|---|
| `rgi6_id` | Input RGI6 ID. |
| `method` | `'glac_name'`, `'glims_id'`, `'geo'` or `'no_translation'`. |
| `rgi7_id` | Found RGI7 ID, or `'nan'` on failure. |
| `haussdorf_dist` | Hausdorff distance of the chosen candidate (NaN if name/GLIMSId match). |
| `area_ratio` | Relative area difference of the chosen candidate. |
| `matching_score` | Matching score of the chosen candidate. |

## 4. The translation test (`core.testTranslation`)

Evaluates the morpho-geographic approach **only** on a sample of the region:

```python
n_failed, n_good, n_misfit, tot_test = core.testTranslation(
    max_test=100, maxScore=0.3, searchRadiusCoef=1,
    areaThreshold=49, uniqueMode=True, speak=True)
```

How it works:
1. `rgi6`/`rgi7` are reset from `rgi6_full`/`rgi7_full` (clean state, because
   `uniqueMode` consumes entries during a pass);
2. the sample = the first `max_test` RGI6 IDs of the region (`rgi6.index.values[:max_test]`);
3. each glacier is translated with `testMode=True` (only the geo approach is evaluated);
4. the result is verified by comparing **GLIMSId**:
   - `n_good`: same GLIMSId on both sides (correct translation),
   - `n_misfit`: different GLIMSId (wrong translation),
   - `n_failed`: no candidate accepted (`rgi7_id == 'nan'`),
   - translations without a GLIMSId on either side are counted separately (`n_unverifiable`);
5. returns `[n_failed, n_good, n_misfit, tot_test]`.

## 5. Catalog translation (`translator.py`)

To translate **all regions** and produce the dictionaries:

```bash
python translator.py
```

Principle, region by region (`process_region`):

1. `core.initCoord(path6[region-1], path7[region-1])` is called **before each pass**
   (`uniqueMode` consumes the global state, so it must be reset);
2. **3-level confidence cascade** (`CONFIDENCE_STEPS`): each level relaxes the
   parameters a bit —
   - `high`: base `MAX_SCORE`, `SEARCH_RADIUS_COEF`, `AREA_THRESHOLD_PERCENT`;
   - `medium`: +0.15 / +0.2 / +10;
   - `low`: +0.3 / +0.4 / +20;
   
   the first pass translates all RGI6 glaciers of the region (`translate_pass`),
   the following ones only retry the glaciers rejected by the previous pass;
3. after the last pass, glaciers still untranslated are tagged `confidence_lvl='none'`;
4. the region dictionary is written: `OUT_DIR/rgi6_7G_dict_reg{region}.csv`
   (one row per glacier: `rgi6_id`, `rgi7_id`, `method`, metrics, `confidence_lvl`);
5. each level is evaluated with `core.testTranslation` (`evaluate_level`):
   `tot_trans = (n_good + n_misfit) / tot_test`, `bad_trans = n_misfit / tot_test`;
6. the global summary is written at the end: `OUT_DIR/rgi6_7G_dict_perf.csv`
   (one row per region × confidence level).

### Parameters to edit at the top of `translator.py`

- `list_region`: regions to process (`np.arange(1, 20)` = all 19 regions);
- `MAX_SCORE`, `SEARCH_RADIUS_COEF`, `AREA_THRESHOLD_PERCENT`, `UNIQUE_MODE`;
- `MAX_TEST`: size of the performance-test sample;
- `IN_DIR` / `OUT_DIR`: data and output paths.

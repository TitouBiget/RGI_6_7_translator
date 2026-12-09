# RGI6 → RGI7 Translator

Tools to translate glacier IDs from **RGI v6** to **RGI v7**, assess the quality
of the translation, and visualize the result on a map.

The repository contains three scripts:

| File | Role |
|---|---|
| `core.py` | Core translator: matching functions (name, GLIMSId, morpho-geographic approach) + test function. |
| `translator.py` | **Catalog** translation: processes all RGI regions and produces the dictionaries + performance metrics. |
| `compare_maps.py` | **Visual demo**: translates the glaciers of an area (AOI) and plots RGI6 vs translated RGI7 outlines on a satellite basemap. |

## Dependencies

```bash
pip install geopandas shapely pandas numpy tqdm cartopy contextily matplotlib adjustText
```

Data: the unzipped RGI6/RGI7 shapefiles in `./RGI_data/unziped_rgi6/*/*.shp` and
`./RGI_data/unziped_rgi7/*/*.shp` (one subfolder per region, sorted by region number).

## Working directory
Your working directory should looks like something like that:

RGI_translator/
├── core.py                  # core module: initCoord, RGItranslation, testTranslation, ...
├── translator.py            # catalog translation: all regions -> dictionaries + perf CSV
├── compare_maps.py          # visual demo: RGI6 vs translated RGI7 map (AOI presets)
├── README.md
├── RGI_data/                # <-- put the RGI data here (not in git, see .gitignore)
│   ├── unziped_rgi6/
│   │   ├── 01_Alaska/
│   │   │   └── *.shp        # RGI6 shapefile of region 01 (+ .shx/.dbf/.prj)
│   │   ├── 02_WesternCanadaUS/
│   │   │   └── *.shp
│   │   ├── ...
│   │   └── 19_AntarcticSubantarctic/
│   │       └── *.shp
│   └── unziped_rgi7/
│       ├── 01_Alaska/
│       │   └── *.shp        # RGI7 shapefile of region 01
│       ├── ...
│       └── 19_AntarcticSubantarctic/
│           └── *.shp
└── rgi6_7G_dict/            # created automatically by translator.py (outputs)
    ├── rgi6_7G_dict_reg1.csv
    ├── ...
    ├── rgi6_7G_dict_reg19.csv
    └── rgi6_7G_dict_perf.csv


## Demo (recommended to start with)

The map script compares, for a given area, the RGI6 outlines and the RGI7 outlines
**after translation**:

1. Open the map script and pick an AOI in the *Main parameters* block:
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
glacier share its colour (it can't happen if uniqueMode == True), and each RGI7 outline is drawn only once, so the colours
of the two maps always match.

## Simple translation, step by step

The central function is `core.RGItranslation`:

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
   region and present in RGI7 (`nameDic`), and the relative area difference with the candidate
   is ≤ `areaThreshold`, the candidate is returned (`method='glac_name'`).
2. **GLIMSId match** (`testMode=False` only): same with the GLIMS identifier
   (`glimsDic`) → `method='glims_id'`.
3. **Morpho-geographic approach** (always tried last):
   - `glc` = `[CenLon, CenLat]` coordinates of the RGI6 glacier;
   - `findNearest` returns the RGI7 glaciers within the search radius;
   - in normal mode, candidates already assigned by name/GLIMSId are excluded;
     in `testMode=True`, **all** candidates are kept (including the correct answer);
   - for each candidate we compute:
     - `list_hd`: **Hausdorff distance** between the geometries (`getHaussDist`), *see https://en.wikipedia.org/wiki/Hausdorff_distance*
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

## The translation test (`core.testTranslation`)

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

## Catalog translation (`translator.py`)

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

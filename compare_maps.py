#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Compare RGI v6 glaciers with their translated RGI v7 counterparts.

The script:

1. translates a list of RGI v6 glacier IDs into RGI v7 IDs with the local
   ``core`` module;
2. plots the RGI v6 outlines (top) and the translated RGI v7 outlines (bottom)
   over an Esri World Imagery satellite basemap (contextily, no API key);
3. draws in red hatching the RGI v7 glaciers that were expected but not
   returned by the translation ("Not translated");
4. optionally exports each map as a georeferenced PNG (+ ``.pgw``) for QGIS.

Colours: every RGI7 glacier has ONE colour. The RGI6 glaciers that were
translated into the same RGI7 glacier (merged glaciers) share that colour on
the RGI6 map, and each RGI7 outline is drawn only once, so the colours of the
two maps always match.

Edit the "Main Parameters" cell below, then run the script.

Created on Sat Nov 7 00:36:06 2026

@author: bigetti
"""
import colorsys
import glob
import random
import geopandas as gpd
import cartopy.crs as ccrs
import contextily as cx
import matplotlib.pyplot as plt
import pandas as pd
from adjustText import adjust_text
from matplotlib.colors import to_rgb
from matplotlib.patches import Patch
from shapely.geometry import MultiPolygon, Polygon
import numpy as np

import core  # local module: RGI6 -> RGI7 translation

plt.rc("font", family="sans-serif", weight="normal", size=20)


# %% Main parameters
# ----------------------------------------------------------------------------
# selected AOI: (you can enter a bbox and its corresponding rgi_regions or choose a preset)
BBOX_presets = {'Naimonayi' : (81.2, 30.4, 81.5, 30.52), 
                'Baghiratti' : (78.82, 30.7, 79.45, 31.1),
                'MontBlanc' : (6.70, 45.72, 7.12, 46.03),
                'FitzRoy' : (-73.14, -49.34, -72.96, -49.22)}
RGI_REGIONS_presets = {'Naimonayi' : [13, 14, 15],
               'Baghiratti' : [13, 14, 15],
               'MontBlanc' : [11],
               'FitzRoy' : [17]}

# BBOX = (xmin, ymin, xmax, ymax ) or preset
BBOX = BBOX_presets['Naimonayi']

# preset or list of regions of the wanted glaciers
RGI_REGIONS = RGI_REGIONS_presets['Naimonayi']

# Translator Parameters
MAX_SCORE = 0.6                # default 0.3, the smaller it is, the greater is the chance to translate correctly
SEARCH_RADIUS_COEF = 1          # default 1
AREA_THRESHOLD_PERCENT = 69     # default 49
UNIQUE_MODE = True              # default True

# Per-region shapefiles used by ``core`` (edit these paths)
RGI6_REGION_SHP = "./RGI_data/unziped_rgi6/*/*.shp"
RGI7_REGION_SHP = "./RGI_data/unziped_rgi7/*/*.shp"

# Options
SHOW_LABELS = False              # write the glacier IDs on the maps
TO_QGIS = False                  # True: no title/grid/labels, and export map6/map7 as georeferenced PNG
PRINT_CONSOLE_DETAILS = False    # True: print translation details for each glaciers in the console
# %% Secondary parameters
# ----------------------------------------------------------------------------
OUTPUT = "rgi6_to_rgi7.png"

# Basemap
BASEMAP = cx.providers.Esri.WorldImagery  # satellite imagery, free, no API key

# Style
SRC_CRS = "EPSG:4326"       # CRS of the RGI geometries (lon/lat)
ALPHA_FILL = 0.65           # opacity of the glacier fill (lets the basemap show through)
MISSING_COLOR = "red"       # colour of the "not translated" glaciers
MISSING_HATCH = "////"      # hatching of the "not translated" glaciers
COLOR_SEED = 0              # seed of the colour shuffle (same colours at every run)
PC = ccrs.PlateCarree()     # projection of the maps


# %% Functions
# ----------------------------------------------------------------------------
def get_rgi_id(bbox, regions, rgi_path):
    list_rgi = np.array([])
    list_geom = np.array([])
    for region in regions:
        if rgi_path == RGI6_REGION_SHP:
            list_rgi = np.concat([list_rgi, gpd.read_file(sorted(glob.glob(rgi_path))[region-1], bbox = bbox).RGIId.values])
            list_geom = np.concat([list_geom, gpd.read_file(sorted(glob.glob(rgi_path))[region-1], bbox = bbox).geometry.values])
        else:
            list_rgi = np.concat([list_rgi, gpd.read_file(sorted(glob.glob(rgi_path))[region-1], bbox = bbox).rgi_id.values])
            list_geom = np.concat([list_geom, gpd.read_file(sorted(glob.glob(rgi_path))[region-1], bbox = bbox).geometry.values])
        
    return list_rgi,list_geom
    
def contrast_color(color, threshold=0.5):
    """Return a colour that contrasts with ``color``.

    Parameters
    ----------
    color : matplotlib colour
        Any colour accepted by ``matplotlib.colors.to_rgb``.
    threshold : float, default 0.5
        Perceived luminance above which ``color`` is considered light.

    Returns
    -------
    str
        ``"black"`` if ``color`` is light, ``"white"`` if it is dark.
    """
    r, g, b = to_rgb(color)
    luminance = 0.299 * r + 0.587 * g + 0.114 * b  # 0 = black, 1 = white
    return "black" if luminance > threshold else "white"


def make_palette(n, seed=0):
    """Return ``n`` distinct hex colours (evenly spaced hues, shuffled).

    Evenly spaced hues avoid the near-identical colours that purely random
    hex codes can give, and the fixed ``seed`` makes the result reproducible.
    """
    palette = []
    for k in range(n):
        hue = k / max(n, 1)
        value = (0.95, 0.80, 0.65)[k % 3]  # vary the brightness a little
        r, g, b = colorsys.hsv_to_rgb(hue, 0.85, value)
        palette.append("#{:02X}{:02X}{:02X}".format(
            round(r * 255), round(g * 255), round(b * 255)))
    random.Random(seed).shuffle(palette)
    return palette


def to_multipolygon(geom):
    """Return ``geom`` as a MultiPolygon (``None`` if it is None or empty)."""
    if geom is None or geom.is_empty:
        return None
    if isinstance(geom, Polygon):
        return MultiPolygon([geom])
    return geom


def get_geometry(arr_geom, arr_id, rgi_id):
    """Return the outline of one glacier, or ``None`` if it is not available.

    Parameters
    ----------
    gdf : geopandas.GeoDataFrame
        RGI inventory.
    id_column : str
        Column with the glacier IDs (``"RGIId"`` in RGI6, ``"rgi_id"`` in RGI7).
    rgi_id : str or None
        Glacier ID. Anything that is not a string (glacier that could not be
        translated) gives ``None``.
    """
    if (not isinstance(rgi_id, str)) or len(rgi_id)< 5:
        return None
    if rgi_id not in arr_id:
        return None
    matches = arr_geom[np.argwhere(arr_id == rgi_id)][0][0]
    if not (isinstance(matches, Polygon) or isinstance(matches, MultiPolygon)):
        return None
    return to_multipolygon(matches)


def add_label(ax, geom, text, color):
    """Write ``text`` inside ``geom``, in ``color`` on a contrasting box."""
    point = geom.representative_point()  # always inside the polygon
    return ax.text(
        point.x, point.y, text, transform=PC,
        ha="center", va="center", fontsize=9, fontweight="bold", alpha=0.80,
        color=color,
        bbox=dict(boxstyle="round,pad=0.15", fc=contrast_color(color), ec=color,
                  lw=0.8, alpha=0.60),
        zorder=3,
    )


def save_georef_png(fig, ax, name, dpi=300):
    """Save one map as a georeferenced PNG for QGIS.

    Writes ``<name>.png`` (cropped to the axes) and its world file
    ``<name>.pgw``. Coordinates are lon/lat: use EPSG:4326 in QGIS.

    Parameters
    ----------
    fig : matplotlib.figure.Figure
    ax : cartopy GeoAxes (PlateCarree)
        Map to export.
    name : str
        Output path, without extension.
    dpi : int, default 300
        Resolution of the PNG.
    """
    fig.canvas.draw()  # final layout before reading the axes position
    bbox = ax.get_window_extent().transformed(fig.dpi_scale_trans.inverted())
    fig.savefig(f"{name}.png", dpi=dpi, bbox_inches=bbox, pad_inches=0)

    x0, x1, y0, y1 = ax.get_extent(crs=PC)  # real extent of the axes, lon/lat
    w, h = round(bbox.width * dpi), round(bbox.height * dpi)  # PNG size in pixels
    dx, dy = (x1 - x0) / w, (y1 - y0) / h
    # World file: pixel width, 0, 0, -pixel height, then x/y of the CENTRE of
    # the upper-left pixel
    with open(f"{name}.pgw", "w") as f:
        f.write(f"{dx}\n0\n0\n{-dy}\n{x0 + dx/2}\n{y1 - dy/2}\n")

def auto_zoom(bbox):
    lenbbox =abs(bbox[0]-bbox[2])
    if lenbbox<0.1:
        return 13
    elif lenbbox<1:
        return 12
    else:
        return 11
# %% Get the rgi ids & the geometries of the bbox
# ----------------------------------------------------------------------------
rgi6_id, rgi6_geom = get_rgi_id(BBOX, RGI_REGIONS, RGI6_REGION_SHP) # RGI v6 glaciers to translate
true_rgi7_id, true_rgi7_geom = get_rgi_id(BBOX, RGI_REGIONS, RGI7_REGION_SHP) # RGI v7 glaciers expected as the result of the translation

# %% Translate RGI6 -> RGI7
# ----------------------------------------------------------------------------
path6 = sorted(glob.glob(RGI6_REGION_SHP))
path7 = sorted(glob.glob(RGI7_REGION_SHP))

rgi7_id = []
previous_region = None
for id6 in rgi6_id:
    region = int(id6[6:8])  # "RGI60-14.27766" -> 14
    if region != previous_region:  # load the shapefiles of the new region
        print(f"Switch to region {region}")
        core.initCoord(path6[region - 1], path7[region - 1])
        previous_region = region

    id7 = core.RGItranslation(id6, maxScore=MAX_SCORE, searchRadiusCoef=SEARCH_RADIUS_COEF,
                              areaThreshold=AREA_THRESHOLD_PERCENT, uniqueMode=UNIQUE_MODE)
    rgi7_id.append(id7['rgi7_id'])  # last element: matched RGI7 id
    if PRINT_CONSOLE_DETAILS:
        print(id7)

# %% Outlines
# ----------------------------------------------------------------------------
geom6 = rgi6_geom
geom7 = [get_geometry(true_rgi7_geom, true_rgi7_id, i) for i in rgi7_id]


def is_valid_id(i):
    """True for a real glacier ID (not None / NaN / empty)."""
    return isinstance(i, str) and len(i) >= 5


# One colour per RGI7 glacier. Several RGI6 glaciers can be translated into the
# same RGI7 glacier (merged glaciers): they must share its colour, otherwise the
# RGI7 outline (drawn once per RGI6 glacier, on top of each other) shows the
# colour of whichever RGI6 glacier was drawn last. RGI6 glaciers without any
# RGI7 counterpart get their own colour (they only appear on the RGI6 map).
group = [i7 if is_valid_id(i7) else i6 for i6, i7 in zip(rgi6_id, rgi7_id)]
unique_groups = list(dict.fromkeys(group))  # unique, in order of appearance
group_color = dict(zip(unique_groups, make_palette(len(unique_groups), COLOR_SEED)))
color = [group_color[g] for g in group]

# Diagnostic: RGI7 glaciers that receive several RGI6 glaciers
n_per_rgi7 = pd.Series([i for i in rgi7_id if is_valid_id(i)]).value_counts()
n_per_rgi7 = n_per_rgi7[n_per_rgi7 > 1]
if len(n_per_rgi7):
    print(f"{len(n_per_rgi7)} RGI7 glacier(s) match several RGI6 glaciers "
          "(same colour on the RGI6 map):")
    print(n_per_rgi7.to_string())

rgi_6_7 = pd.DataFrame({
    "rgi_id6": rgi6_id,
    "rgi_id7": rgi7_id,
    "geometry6": geom6,
    "geometry7": geom7,
    "color": color,
})

# Expected RGI7 glaciers that the translation did not return
rgi7_found = {i for i in rgi7_id if isinstance(i, str)}  # ignores None / NaN
rgi7_missing_id = [i for i in true_rgi7_id if i not in rgi7_found]
print(f"{len(rgi7_missing_id)} among {len(true_rgi7_id)} RGI7 glacier(s) have not been translated:", rgi7_missing_id)

geom_missing = [get_geometry(true_rgi7_geom, true_rgi7_id, i) for i in rgi7_missing_id]


# %% Figure
# ----------------------------------------------------------------------------
fig = plt.figure(figsize=(12, 12), layout="constrained")
axs = fig.subplot_mosaic(
    [["map6"], ["map7"]],
    subplot_kw={"projection": PC},
    gridspec_kw={"height_ratios": [1, 1]},
)

axs["map7"].sharex(axs["map6"])
axs["map7"].sharey(axs["map6"])

# Extent shared by both maps: all glaciers (including the missing ones) + 5 % margin
all_geoms = gpd.GeoSeries(
    [g for g in list(geom6) + list(geom7) + list(geom_missing)
     if g is not None and not g.is_empty],
    crs=SRC_CRS,
).to_crs(4326)
minx, miny, maxx, maxy = all_geoms.total_bounds
pad_x, pad_y = 0.05 * (maxx - minx), 0.05 * (maxy - miny)
extent = [minx - pad_x, maxx + pad_x, miny - pad_y, maxy + pad_y]

# panel: (geometry column, id column, title, side label)
panels = {
    "map6": ("geometry6", "rgi_id6", "RGI 6", "RGI6 glaciers"),
    "map7": ("geometry7", "rgi_id7", "RGI 7", "Translated RGI7 glaciers"),
}

all_texts = {}
for key, (geom_col, id_col, title, side_label) in panels.items():
    ax = axs[key]

    # Glacier outlines, one colour each
    glaciers = gpd.GeoSeries(rgi_6_7[geom_col].values, crs=SRC_CRS).to_crs(4326)
    texts = []
    drawn = set()  # IDs already drawn on this map (an RGI7 glacier can be matched
                   # by several RGI6 glaciers: draw its outline only once)
    for geom, rid, c in zip(glaciers, rgi_6_7[id_col], rgi_6_7["color"]):
        if geom is None or geom.is_empty:
            continue  # glacier absent from this inventory
        if rid in drawn:
            continue  # already drawn with the same colour: no stacked transparency
        drawn.add(rid)
        ax.add_geometries([geom], crs=PC, facecolor=c, edgecolor=contrast_color(c),
                          linewidth=2, alpha=ALPHA_FILL, zorder=2)
        if SHOW_LABELS:
            texts.append(add_label(ax, geom, rid, c))

    # Expected but not translated RGI7 glaciers: red hatching (RGI7 map only)
    if key == "map7":
        missing = gpd.GeoSeries(geom_missing, crs=SRC_CRS).to_crs(4326)
        for geom, rid in zip(missing, rgi7_missing_id):
            if geom is None or geom.is_empty:
                continue
            # no alpha here: keep the edge and the hatching fully red
            ax.add_geometries([geom], crs=PC, facecolor=(1, 0, 0, 0.15),
                              edgecolor=MISSING_COLOR, hatch=MISSING_HATCH,
                              linewidth=1.2, zorder=2)
            if SHOW_LABELS:
                texts.append(add_label(ax, geom, rid, MISSING_COLOR))

        ax.legend(
            handles=[Patch(facecolor=(1, 0, 0, 0.15), edgecolor=MISSING_COLOR,
                           hatch=MISSING_HATCH, label="Not translated")],
            loc="upper right", fontsize=14, framealpha=0.9,
        )

    # Basemap: must come AFTER set_extent, so the tiles match the final extent
    ax.set_extent(extent, crs=PC)
    cx.add_basemap(ax, crs=SRC_CRS, source=BASEMAP, zoom=auto_zoom(BBOX), zorder=0)
    if not TO_QGIS:  # Esri attribution, required by the tile terms of use
        ax.text(0.99, 0.01, "Imagery © Esri, Maxar, Earthstar Geographics",
                transform=ax.transAxes, ha="right", va="bottom", fontsize=8,
                alpha=0.8, zorder=4)

    # Title, grid and side label (skipped for the QGIS export)
    if not TO_QGIS:
        ax.set_title(title)
        gl = ax.gridlines(draw_labels=True, linewidth=0.3)
        gl.top_labels = False
        gl.right_labels = False
        gl.bottom_labels = key == "map7"  # longitudes only under the bottom map
        ax.text(-0.12, 0.5, side_label, transform=ax.transAxes,
                rotation="vertical", va="center", ha="center", fontsize=20)

    all_texts[key] = texts

# Spread the labels so that they do not overlap (needs the final layout)
if SHOW_LABELS:
    fig.canvas.draw()
    for key, texts in all_texts.items():
        adjust_text(texts, ax=axs[key],
                    arrowprops=dict(arrowstyle="-", color="k", lw=0.5))

fig.savefig(OUTPUT, dpi=150)

if TO_QGIS:
    save_georef_png(fig, axs["map6"], "map6")
    save_georef_png(fig, axs["map7"], "map7")

plt.show()
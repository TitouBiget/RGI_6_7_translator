#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
translator.py
=============

Build the RGI6 -> RGI7 id dictionary region by region, using a 3-level
confidence cascade (high / medium / low), and evaluate the translation
performance of each level with ``core.testTranslation``.

For each region of ``list_region`` this script:

1. translates the RGI6 glaciers of the region with strict
   parameters (confidence level ``high``);
2. retries the glaciers that failed with slightly relaxed parameters
   (``medium``), then again (``low``);
3. tags the glaciers still untranslated after the last pass as ``none``;
4. writes the region dictionary to ``OUT_DIR/rgi6_7G_dict_reg{region}.csv``;
5. evaluates each confidence level with ``core.testTranslation`` and collects
   the metrics.

At the end, the performance summary is written to
``OUT_DIR/rgi6_7G_dict_perf.csv``.

Outputs
-------
OUT_DIR/rgi6_7G_dict_reg{region}.csv
    One row per RGI6 glacier: translated RGI7 id, method, metrics
    (haussdorf distance, area ratio, matching score) and confidence level.
OUT_DIR/rgi6_7G_dict_perf.csv
    One row per (region, confidence level): translated ratio and
    wrongly-translated ratio.

@author: bigetti
"""

import datetime
import glob
import os

import numpy as np
import pandas as pd
from tqdm import tqdm

import core

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

IN_DIR = './RGI_data/'        # folder with the unzipped RGI6 / RGI7 data
OUT_DIR = './rgi6_7G_dict/'   # folder where the outputs are written
os.makedirs(OUT_DIR, exist_ok=True)

# RGI regions to process (1-based region numbers).
list_region = np.arange(1, 20).astype('int') 

# Input shapefiles, sorted so that path6[i] and path7[i] belong to the same region.
path6 = sorted(glob.glob(IN_DIR + 'unziped_rgi6/*/*.shp'))
path7 = sorted(glob.glob(IN_DIR + 'unziped_rgi7/*/*.shp'))

# Translator parameters (see core.RGItranslation docstring).
MAX_SCORE = 0.3               # default 0.3, the smaller, the more selective
SEARCH_RADIUS_COEF = 1        # default 1
AREA_THRESHOLD_PERCENT = 49   # default 49
UNIQUE_MODE = True            # default True


# Number of glaciers evaluated by core.testTranslation at each confidence level.
MAX_TEST = 300

# Confidence cascade: each level relaxes the translator parameters a bit more
# relative to the base parameters above (d_maxScore / d_radius / d_area).
# The last level also tags the still-untranslated glaciers as 'none'.
CONFIDENCE_STEPS = [
    {'confidence_lvl': 'high',   'd_maxScore': 0.0,  'd_radius': 0.0, 'd_area': 0},
    {'confidence_lvl': 'medium', 'd_maxScore': 0.15, 'd_radius': 0.2, 'd_area': 10},
    {'confidence_lvl': 'low',    'd_maxScore': 0.3,  'd_radius': 0.4, 'd_area': 20},
]


# ---------------------------------------------------------------------------
# Functions
# ---------------------------------------------------------------------------

def translate_pass(rgi6_ids, confidence_lvl, d_maxScore=0.0, d_radius=0.0, d_area=0):
    """
    Run one translation pass over ``rgi6_ids`` with relaxed parameters.

    Must be called after ``core.initCoord`` for the current region (the global
    coordinate state is consumed by ``uniqueMode`` during the pass).

    Parameters
    ----------
    rgi6_ids : array-like of str
        RGI6 ids to translate in this pass.
    confidence_lvl : str
        Confidence level tag written in the output ('high', 'medium', 'low').
    d_maxScore, d_radius, d_area : float / int
        Relaxation added to MAX_SCORE / SEARCH_RADIUS_COEF / AREA_THRESHOLD_PERCENT.

    Returns
    -------
    tuple (df_pass, translated, rejected_ids)
        df_pass        : DataFrame of the raw pass results (one row per input id).
        translated     : rows of df_pass with a non-nan rgi7_id.
        rejected_ids   : rgi6 ids still untranslated (input of the next pass).
    """
    df_pass = pd.DataFrame([
        {**core.RGItranslation(rgi_id6,
                               maxScore=MAX_SCORE + d_maxScore,
                               searchRadiusCoef=SEARCH_RADIUS_COEF + d_radius,
                               areaThreshold=AREA_THRESHOLD_PERCENT + d_area,
                               uniqueMode=UNIQUE_MODE,
                               testMode=True),
         'confidence_lvl': confidence_lvl}
        for rgi_id6 in tqdm(rgi6_ids)
    ])
    translated = df_pass[df_pass.rgi7_id != str(np.nan)]
    rejected_ids = df_pass[df_pass.rgi7_id == str(np.nan)].rgi6_id.values
    return df_pass, translated, rejected_ids


def evaluate_level(rgi_region, step):
    """
    Evaluate one confidence level with ``core.testTranslation``.

    Parameters
    ----------
    rgi_region : int
        RGI region number (1-based), used only as a tag in the output row.
    step : dict
        Entry of CONFIDENCE_STEPS.

    Returns
    -------
    dict
        One row for the performance summary: rgi_region, confidence_lvl,
        tot_trans (translated ratio) and bad_trans (wrongly-translated ratio).
    """
    n_failed, n_good, n_misfit, tot_test = core.testTranslation(
        max_test=MAX_TEST,
        maxScore=MAX_SCORE + step['d_maxScore'],
        searchRadiusCoef=SEARCH_RADIUS_COEF + step['d_radius'],
        speak=True,
        areaThreshold=AREA_THRESHOLD_PERCENT + step['d_area'],
        uniqueMode=UNIQUE_MODE)
    return {
        'rgi_region': rgi_region,
        'confidence_lvl': step['confidence_lvl'],
        'tot_trans': (n_good + n_misfit) / tot_test if tot_test > 0 else 0,
        'bad_trans': n_misfit / tot_test if tot_test > 0 else 0,
    }


def process_region(rgi_region):
    """
    Process one RGI region: run the 3-level translation cascade, export the
    region dictionary, and evaluate each confidence level.

    Parameters
    ----------
    rgi_region : int
        RGI region number (1-based). path6[rgi_region-1] / path7[rgi_region-1]
        must be the shapefiles of this region.

    Returns
    -------
    list of dict
        Performance rows of this region (see evaluate_level).
    """
    print(f'[{str(datetime.datetime.now().time())[:8]}] processing region n°{rgi_region}')

    list_perf = []
    parts = []          # DataFrames concatenated into the region dictionary
    last = len(CONFIDENCE_STEPS) - 1
    rgi6_ids = None     # input ids of the current pass

    for i, step in enumerate(CONFIDENCE_STEPS):
        # Reload the region coordinates before each pass: uniqueMode consumes
        # entries of the global rgi6/rgi7 state during a pass, so the state
        # must be reset between passes (and before reading rgi6_full).
        core.initCoord(path6[rgi_region - 1], path7[rgi_region - 1])

        if rgi6_ids is None:
            # First pass: 
            rgi6_ids = core.rgi6_full.RGIId.values

        df_pass, translated, rgi6_ids = translate_pass(
            rgi6_ids, step['confidence_lvl'],
            step['d_maxScore'], step['d_radius'], step['d_area'])

        if i == last:
            # Last pass: glaciers still untranslated are kept in the dictionary
            # but tagged with confidence_lvl 'none'.
            if not df_pass.empty and 'rgi7_id' in df_pass.columns:
                df_pass.loc[df_pass.rgi7_id == str(np.nan), 'confidence_lvl'] = 'none'
            parts.append(df_pass)
        else:
            # Intermediate passes: only the translated glaciers are kept,
            # the rejected ones are retried at the next level.
            parts.append(translated)

        list_perf.append(evaluate_level(rgi_region, step))

    # Region dictionary: one row per translated/untranslated sampled glacier.
    rgi_df = pd.concat(parts, axis=0)
    rgi_df.to_csv(OUT_DIR + f'rgi6_7G_dict_reg{rgi_region}.csv')
    return list_perf


def main():
    """
    Entry point: process every region of ``list_region`` and write the
    performance summary CSV.
    """
    all_perf = []
    for rgi_region in list_region:
        all_perf.extend(process_region(rgi_region))

    dict_perf = pd.DataFrame(all_perf)
    dict_perf.to_csv(OUT_DIR + 'rgi6_7G_dict_perf.csv')


if __name__ == '__main__':
    main()
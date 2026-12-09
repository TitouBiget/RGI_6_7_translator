#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Fri Nov  6 11:21:09 2026

@author: bigetti


This code list a few functions in aim to create an RGI6 to RGI7G id dictionnary 
"""
import geopandas as gpd
import numpy as np
import shapely
import pandas as pd

# path6 = ''
# path7 = ''



def initCoord(path6,path7):
    '''Needs to be called before translating any glaciers of a certain region.
        It needs to be called again at each switch of region
        This function pre-sort all glims_id and glacier names for the region.
    
    Parameters
    ----------
    path6 : str
        eg: ./RGI_data/unziped_rgi6/*_{reg_id}_*/*.shp.
    path7 : array
        eg: ./RGI_data/unziped_rgi7/*_{reg_id}_*/*.shp.

    '''
    global rgi6, rgi7, glimsDic, nameDic, rgi6_full, rgi7_full, PATH6, PATH7
    PATH6= path6
    PATH7= path7
    rgi6_full = gpd.read_file(path6)
    rgi7_full = gpd.read_file(path7)
    
    glims_unique = rgi6_full['GLIMSId'].map(rgi6_full['GLIMSId'].value_counts()) == 1
    name_unique  = rgi6_full['Name'].map(rgi6_full['Name'].value_counts()) == 1
    
    glimsDic = (rgi6_full[glims_unique & rgi6_full.GLIMSId.isin(rgi7_full.glims_id)][['RGIId', 'GLIMSId']]
                .merge(rgi7_full[['glims_id', 'rgi_id']],
                       left_on='GLIMSId',
                       right_on='glims_id',
                       how='left')
                .drop(columns='glims_id')
                .set_index('RGIId', drop=True))
    
    nameDic = (rgi6_full[name_unique & rgi6_full.Name.isin(rgi7_full.dropna().glac_name)][['RGIId', 'Name']]
               .merge(rgi7_full[['glac_name', 'rgi_id']],
                      left_on='Name',
                      right_on='glac_name',
                      how='left')
               .drop(columns='glac_name')
               .set_index('RGIId', drop=True))

    
    rgi6 = rgi6_full.drop(rgi6_full[(rgi6_full['RGIId'].isin(glimsDic.index).values) | 
                                     (rgi6_full['RGIId'].isin(nameDic.index).values)].index.values ).set_index('RGIId', drop = True).copy()
    
    rgi7 = rgi7_full.set_index('rgi_id', drop = True).copy()


def findNearest(coord,searchRadiusCoef = 1, rgiid = None):
    '''
    Search the nearest glaciers to coord >coord< within the radius >radius< in the coord list >listCoord<.
    for avoiding too small or null radius, the minimum radius is capped to 0.03 degree
    
    Parameters
    ----------
    coord : array
        RGI6 glacier coordinates [lon, lat].
    listCoord : array
        zipped array of RGI7's [lon, lat].
    radius : int, optional
        search area radius. The default is 0.04.

    Returns
    -------
    list
        list of [location in the list of the glaciers found, coordinates of the glaciers found].
    '''
    dist = ((np.absolute((rgi7[['cenlon', 'cenlat'] ].values - np.array(coord)))**2).sum(axis = 1))**0.5
    area = rgi6_full.loc[rgi6_full.RGIId == rgiid, 'Area'].values[0]
    
    radius = max((area**0.5 )* 0.05 *searchRadiusCoef, 0.03)
    return [np.argwhere(dist < radius), [rgi7.iloc[[i[0]]].index.values[0] for i in np.argwhere(dist < radius)]]


    


def getHaussDist(id6, id7):
    '''
    get the Haussdorf distance (see https://en.wikipedia.org/wiki/Hausdorff_distance) between 
    two rgi entities
    

    Parameters
    ----------
    id6 : str
        rgi6 id of a glacier (e.g. RGI60-13.06359).
    id7 : str
        rgi7 id of a glacier (e.g. RGI2000-v7.0-G-13-25881).
        
    Returns
    -------
    float
        The Haussdorf distance between entities with ids id6 & id7
    '''


    bgeom6 = rgi6['geometry'].get(id6)
    bgeom7 = rgi7['geometry'].get(id7)
    
    return bgeom7.hausdorff_distance(bgeom6)



def getAreaDiff(id6, id7):
    '''
    Get two are/spatial metrics:
    -Wether the rgi7 geom and the rgi6 geom have an relative area difference less than the threshold.
    -The relative intersection of the rgi7 geom and the rgi6 geom.

    Parameters
    ----------
    id6 : str
        rgi6 id of a glacier (e.g. RGI60-13.06359).
    id7 : str
        rgi7 id of a glacier (e.g. RGI2000-v7.0-G-13-25881).
    threshold : TYPE, optional
        Relative area difference threshold. The default is 49.

    Returns
    -------
    Tuple
        (Wether the rgi7 geom and the rgi6 geom have an relative area difference less than the threshold,
         The intersection score of the rgi7 geom and the rgi6 geom)
    '''
    
    g6 = rgi6_full[rgi6_full.RGIId == id6].geometry.values[0]
    g7 = rgi7_full[rgi7_full.rgi_id == id7].geometry.values[0]
    
    return [ abs( (g6.area - g7.area)/(max(g6.area, g7.area)) ), 
            1-(abs(g6.intersection(g7).area) /max(g6.area, g7.area))]


    




def normalize(x):
    '''
    Normalize the values of a vector x between its minimum and its maximum

    Parameters
    ----------
    x : np.array like
        A vector.

    Returns
    -------
    np.array like
        The normalized vector
    '''
    dom = abs(np.nanmax(x) - np.nanmin(x))
    return x / np.nanmax(x) if dom > 0 else np.zeros_like(x)



def RGItranslation(rgi_id6, maxScore  = 0.3,searchRadiusCoef = 1, testMode = False, areaThreshold = 49, uniqueMode = False):
    """
    Tries to find the RGI7 id of a RGI6 glacier.
    First, it tries to find the glacier through the GLIMSid and its name (it doesnt succeeds often)
    If it didn't succeeds, a greographical (lon, lat, geometry, area) approach is tested.

    Parameters
    ----------
    rgi_id6 : str
        rgi6 id of a glacier (e.g. RGI60-13.06359).
   searchRadiusCoef : int, optional
        Used in the morphological/greographical approach. The default is 1. Coefficient of the radius of the area 
        of search for the glacier. Greater allows more glacier translation but introduces a few errors
    areaThreshold : TYPE, optional
        Used in the morphological/greographical approach. The default is 49, greater allows a few more glacier
        translation but introduces great errors
    maxScore: float, optional
        Used in the morphological/greographical approach. Range between 0 and 1. Arbitrary factor allowing to 
        decide wether the translated RGI7 glacier is morphologically similar enough to the rgi6' glacier to be 
        accepted. 0 = no glacier accepted, 1 = all glaciers accepted.
    testMode : bool, optional
        Enlabled only during the test mode. It allows to check the performance of the morphological/greographical 
        approach.
    uniqueMode : bool, optional
        Switch to True to make sure that an RGI7 glacier is never translated to multiple RGI6 glacier and vice versa
    
    Returns
    -------
    rgi_id7 : str
        rgi7 id of a glacier (e.g. RGI2000-v7.0-G-13-25881), supposed to be corresponding to the input rgi6 glacier.
    """
    global rgi6, rgi7, glimsDic, nameDic 
    
    if testMode == False:
        name6 = nameDic['Name'].get(rgi_id6)  
        GLIMSid6 = glimsDic['GLIMSId'].get(rgi_id6)  
    
        #first try the names are corresponding
        if (name6 in nameDic.Name.values) & (type(name6) == str):
    
            rgi_id7 = nameDic['rgi_id'].get(rgi_id6)  
            if getAreaDiff(rgi_id6, rgi_id7)[0] <= (areaThreshold/100):
                if uniqueMode == True:
                    rgi7 = rgi7.drop(rgi_id7) 
                
                return {'rgi6_id': rgi_id6, 'method' : 'glac_name', 'haussdorf_dist' : np.nan, 'area_ratio' : np.nan, 'matching_score' : np.nan, 'rgi7_id' : rgi_id7}
            else:
                if uniqueMode == True: #if criterium of area not met, switch to morphological/geographical approach
                    nameDic = nameDic.drop(rgi_id6)
                    rgi6 = gpd.GeoDataFrame(pd.concat([rgi6,rgi6_full.loc[rgi6_full.RGIId == rgi_id6].set_index('RGIId', drop = True) ], axis = 0))
        
        
        #then check if the GLIMS id are corresponding
        elif (GLIMSid6 in glimsDic.GLIMSId.values):
            rgi_id7 = glimsDic['rgi_id'].get(rgi_id6) 
            if getAreaDiff(rgi_id6, rgi_id7)[0] <= (areaThreshold/100):
                if uniqueMode == True:
                    rgi7 = rgi7.drop(rgi_id7)
                
                return {'rgi6_id': rgi_id6, 'method' : 'glims_id', 'haussdorf_dist' : np.nan, 'area_ratio' : np.nan, 'matching_score' : np.nan, 'rgi7_id' : rgi_id7}
    
            else:
                if uniqueMode == True: #if criterium of area not met, switch to morphological/geographical approach
                    glimsDic = glimsDic.drop(rgi_id6)
                    rgi6 = gpd.GeoDataFrame(pd.concat([rgi6,rgi6_full.loc[rgi6_full.RGIId == rgi_id6].set_index('RGIId', drop = True) ], axis = 0))
    
    else:
        rgi6 = rgi6_full.set_index('RGIId', drop = True).copy()
        rgi7 = rgi7_full.set_index('rgi_id', drop = True).copy()
    #Finaly, check the more computing costly morphological/geographical approach
    

    glc = rgi6.loc[rgi_id6, ['CenLon', 'CenLat']].values
    
    # find nearest glaciers
    nearest = findNearest(glc, searchRadiusCoef, rgi_id6)
    

        # get the rgi7 ids of the nearest glaciers
    if testMode:
        # En mode test, on garde TOUS les candidats (y compris la bonne réponse
        # matchée par GLIMS/nom), sinon elle est exclue et tout est compté comme misfit
        rgi_ids7 = list(nearest[1])
    else:
        # En mode normal, on exclut les glaciers déjà traduits par GLIMSId ou par nom
        rgi_ids7 = [i for i in nearest[1]
                    if i not in set(glimsDic['rgi_id'].dropna()) | set(nameDic['rgi_id'].dropna())]
    
    if len(rgi_ids7)>0:
        # check which rgi7 glacier is geographically similar to the rgi6 glacier
        list_hd = [] #haussdorf distance
        list_ar = [] #relative area threshold
        list_it = [] #relative intersection
        for rgi_id7 in rgi_ids7:

            gad = getAreaDiff(rgi_id6, rgi_id7)
            list_hd.append(getHaussDist(rgi_id6, rgi_id7))
            list_ar.append(gad[0])
            list_it.append(gad[1])

        hd = np.array(list_hd)
        it = np.array(list_it)

        
        score = (normalize(hd)+ it)/2
        # score = (np.array(list_hd)+ np.array(list_it))/2
        
        
        best_rank = np.nanargmin(score)
        

        if (score[best_rank] < maxScore) & ((list_ar[best_rank] <= (areaThreshold/100)) or (len(list_ar)==1)):
            rgi_id7 = rgi_ids7[best_rank]
        
            if uniqueMode == True:
                rgi6 = rgi6.drop(rgi_id6)
                rgi7 = rgi7.drop(rgi_id7)
                
            return {'rgi6_id': rgi_id6, 'method' : 'geo', 'haussdorf_dist' : hd[best_rank], 'area_ratio' : list_ar[best_rank], 'matching_score' : score[best_rank], 'rgi7_id' :  rgi_id7}

        else:
            return {'rgi6_id': rgi_id6, 'method' : 'no_translation', 'haussdorf_dist' : hd[best_rank], 'area_ratio' : list_ar[best_rank], 'matching_score' : score[best_rank], 'rgi7_id' : str(np.nan)}
    
    #returns nan if none of the previous approach worked
    return {'rgi6_id': rgi_id6, 'method' : 'no_translation', 'haussdorf_dist' : np.nan, 'area_ratio' : np.nan, 'matching_score' : np.nan, 'rgi7_id' : str(np.nan)}



def testTranslation(max_test=50, maxScore=0.5, searchRadiusCoef=1, speak=False,
                    areaThreshold=49, uniqueMode=False):
    '''
    Assess the performance of the morphological/geographical approach on a sample
    of glaciers of the current region.

    The glaciers tested are the first ``max_test`` RGI6 ids of the current region
    (``rgi6.index``, i.e. after the last ``initCoord`` call). Each one is translated
    with ``RGItranslation(..., testMode=True)`` (GLIMSId/name shortcuts skipped, so
    only the morphological/geographical approach is evaluated), and the result is
    verified by comparing the GLIMSId of the translated RGI7 glacier with the GLIMSId
    of the RGI6 glacier, when both are available.

    Parameters
    ----------
    max_test : int, optional
        Maximum number of glaciers tested (the sample is the first max_test RGI6
        ids of the region). The default is 50.
    maxScore : float, optional
        See RGItranslation. The default is 0.5.
    searchRadiusCoef : float, optional
        See RGItranslation. The default is 1.
    areaThreshold : int, optional
        See RGItranslation. The default is 49.
    speak : bool, optional
        Prints the result in the terminal or not. The default is False.
    uniqueMode : bool, optional
        See RGItranslation. The default is False.

    Returns
    -------
    list
        [n_failed : number of glaciers not translated,
         n_good : number of glaciers rightly translated (same GLIMSId),
         n_misfit : number of glaciers badly translated (different GLIMSId),
         tot_test : number of glaciers actually tested]
    '''
    # Reset the global coordinate state from the full region data, so the test
    # starts clean (uniqueMode consumes entries of rgi6/rgi7 during a pass).
    global rgi6, rgi7
    rgi6 = rgi6_full.set_index('RGIId', drop=True).copy()
    rgi7 = rgi7_full.set_index('rgi_id', drop=True).copy()

    # Sample tested: the first max_test RGI6 ids of the current region.
    list_ids = rgi6.index.values[:max_test]

    tot_test = 0
    n_failed = 0
    n_good = 0
    n_misfit = 0
    n_unverifiable = 0

    for id6 in list_ids:
        tot_test += 1
        print(f'\r Performance test progress: {tot_test * 100 / min(max_test, len(list_ids))}% ', end='\r')

        # Translate with the morphological/geographical approach only.
        id_rgi7 = RGItranslation(id6, maxScore, searchRadiusCoef, testMode=True,
                                 areaThreshold=areaThreshold, uniqueMode=uniqueMode)['rgi7_id']

        if id_rgi7 == str(np.nan):
            # No RGI7 candidate accepted by the thresholds.
            n_failed += 1
        else:
            # Verify the translation via GLIMSId when both sides have one.
            g6 = rgi6_full.loc[rgi6_full.RGIId == id6, 'GLIMSId']
            g7 = rgi7_full.loc[rgi7_full.rgi_id == id_rgi7, 'glims_id']
            g6 = g6.values[0] if len(g6) else np.nan
            g7 = g7.values[0] if len(g7) else np.nan
            if pd.notna(g6) and g6 == g7:
                n_good += 1          # right translation
            elif pd.notna(g6) and pd.notna(g7):
                n_misfit += 1        # wrong translation
            else:
                n_unverifiable += 1  # translated, but not verifiable via GLIMSId

    if speak == True and tot_test > 0:
        print(f'\n Total glacier translated: {(n_good + n_misfit + n_unverifiable) * 100 / tot_test}%')
        print(f' Rightly translated: {n_good * 100 / tot_test}%')
        print(f' Glacier badly translated: {n_misfit * 100 / tot_test}%')
        print(f' Not translated: {n_failed * 100 / tot_test}%')

    return [n_failed, n_good, n_misfit, tot_test]
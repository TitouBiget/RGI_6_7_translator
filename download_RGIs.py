'''!/usr/bin/env python3
-*- coding: utf-8 -*-
download_RGIs.py — install RGI6/RGI7 shapefiles into ./RGI_data/unziped_rgi{6,7}/NN_Region/*.shp

Folder names start with the zero-padded region number (01..19) because the project
scripts index shapefiles via sorted(glob('RGI_data/unziped_rgi*/*/*.shp'))[region-1].

Usage:
  python download_RGIs.py                    # RGI6 + RGI7, all regions
  python download_RGIs.py --rgi6-only --regions 18
  python download_RGIs.py --rgi7-only --regions 13,14,15
  python download_RGIs.py --check            # only test the URLs, download nothing
  python download_RGIs.py --local-zips zips/ # use manually downloaded zips (e.g. region 20
                                             # from NSIDC with an Earthdata account)
  python download_RGIs.py --rgi7-only --wfs  # also try the experimental GLIMS WFS source

Sources
  RGI6: OGGM Bremen mirror of glims.org (public), then glims.org itself.
  RGI7: 1) IHP-WINS (UNESCO) public copy of the official NSIDC regional zips, regions 01..19,
           no login: direct URLs first, then the same URLs re-read from its CKAN API;
        2) NSIDC daacdata zips (need a NASA Earthdata login -> HTML page, rejected);
        3) --wfs only: GLIMS GeoServer WFS GetFeature SHAPE-ZIP (experimental, layer
           names not verified);
        4) NSIDC global zip;   5) --local-zips.
Every response is validated (HTML/XML/JSON rejected, zipfile.is_zipfile required).

RGI7 has 20 first-order regions: v6 region 19 was split into 19 "Subantarctic and
Antarctic Islands" (installed into 19_AntarcticSubantarctic so path7[19-1] matches
RGI6 region 19) and 20 "Antarctic Mainland" (own folder 20_AntarcticMainland, which
does not shift the indices of regions 01..19). Region 20 is NOT on the public mirror:
download it from NSIDC (Earthdata login) and pass it with --local-zips.
'''
import argparse
import json
import re
import shutil
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from functools import lru_cache
from pathlib import Path

try:
    from tqdm import tqdm
except ImportError:
    tqdm = None

# (region number, folder name, [RGI6 zip slugs], [RGI7 zip slugs])
# RGI6 zip: NN_rgi60_<slug>.zip   |   RGI7 zip: RGI2000-v7.0-G-NN_<slug>.zip
REGIONS = [
    ("01", "Alaska",                ["Alaska"],                ["alaska"]),
    ("02", "WesternCanadaUS",       ["WesternCanadaUS"],       ["western_canada_usa"]),
    ("03", "ArcticCanadaNorth",     ["ArcticCanadaNorth"],     ["arctic_canada_north"]),
    ("04", "ArcticCanadaSouth",     ["ArcticCanadaSouth"],     ["arctic_canada_south"]),
    ("05", "Greenland",             ["GreenlandPeriphery", "Greenland"], ["greenland_periphery"]),
    ("06", "Iceland",               ["Iceland"],               ["iceland"]),
    ("07", "Svalbard",              ["Svalbard"],              ["svalbard_jan_mayen"]),
    ("08", "Scandinavia",           ["Scandinavia"],           ["scandinavia"]),
    ("09", "RussianArctic",         ["RussianArctic"],         ["russian_arctic"]),
    ("10", "NorthAsia",             ["NorthAsia"],             ["north_asia"]),
    ("11", "CentralEurope",         ["CentralEurope"],         ["central_europe"]),
    ("12", "CaucasusMiddleEast",    ["CaucasusMiddleEast"],    ["caucasus_middle_east"]),
    ("13", "CentralAsia",           ["CentralAsia"],           ["central_asia"]),
    ("14", "SouthAsiaWest",         ["SouthAsiaWest"],         ["south_asia_west"]),
    ("15", "SouthAsiaEast",         ["SouthAsiaEast"],         ["south_asia_east"]),
    ("16", "LowLatitudes",          ["LowLatitudes"],          ["low_latitudes"]),
    ("17", "SouthernAndes",         ["SouthernAndes"],         ["southern_andes"]),
    ("18", "NewZealand",            ["NewZealand"],            ["new_zealand"]),
    ("19", "AntarcticSubantarctic", ["AntarcticSubantarctic"], ["subantarctic_antarctic_islands"]),
]
RGI7_ONLY_REGIONS = [("20", "AntarcticMainland", [], ["antarctic_mainland"])]  # RGI7 only

BREMEN6 = "https://cluster.klima.uni-bremen.de/~oggm/rgi/www.glims.org/RGI/rgi60_files"
GLIMS6 = "https://www.glims.org/RGI/rgi60_files"
NSIDC7_REG = "https://daacdata.apps.nsidc.org/pub/DATASETS/nsidc0770_rgi_v7/regional_files/RGI2000-v7.0-G"
NSIDC7_GLOBAL = "https://daacdata.apps.nsidc.org/pub/DATASETS/nsidc0770_rgi_v7/global_files/RGI2000-v7.0-G-global.zip"
WFS7 = "https://www.glims.org/geoserver/ows"

# IHP-WINS (UNESCO) CKAN portal: public copy of the RGI 7.0 glacier product (regions 01..19).
# Resource ids read from the CKAN API (package_show) on 2026-12-09; if they ever change,
# ihp7_catalog() re-reads the current URLs from the API.
IHP7_BASE = "https://ihp-wins.unesco.org"
IHP7_PKG_ID = "33a5017a-e6e9-43cc-82d6-62da7fbb74d8"
IHP7_API = (f"{IHP7_BASE}/en/api/3/action/package_show"
            "?id=randolph-glacier-inventory-rgi-7-0-glacier-product")
IHP7_RESOURCES = {
    "01": "87ed4714-cdcf-45bd-9d1e-827082861656",
    "02": "15817bba-5671-454f-a384-bb4260adb721",
    "03": "2d116253-4bb4-4b2b-b422-5e5488a16bac",
    "04": "05c5f6e0-e10e-4254-a4a6-05525078000b",
    "05": "7d2e3317-41e6-481c-8036-acfcf56ea12c",
    "06": "1604143a-6a7b-478d-b95b-eb3893d8f697",
    "07": "54953639-86a9-449e-a832-de2c0e1f3021",
    "08": "57f67a9b-2d3b-49e1-8a21-ce95cbe0adfb",
    "09": "1deb6da4-ac02-469a-98ec-caeba5aedd7a",
    "10": "02a6d56a-876e-456c-ab7b-565a1fe11acb",
    "11": "69f184d1-0e10-47b6-9543-2ca7384e1341",
    "12": "5e401cf3-63e1-4c4e-b183-620fd2e67f2a",
    "13": "15e6f091-8bee-4c8f-8696-1d1de62e33a4",
    "14": "d4adeac9-e01b-4554-8ec8-6b1d3936b537",
    "15": "070f3115-9792-4173-926c-600af1cf97f6",
    "16": "d054a7f9-55b4-4e20-98c5-1f39a3a67ec0",
    "17": "5d98469c-e845-4f9f-a2a3-84064ca1551e",
    "18": "2a2044d1-2fd8-497e-b9b7-cd23a431bb66",
    "19": "4325326e-4581-4fc6-820c-07c19f0645e5",
}

ZIP_TEMPLATES = {
    "rgi6": "{nn}_rgi60_{slug}.zip",
    "rgi7": "RGI2000-v7.0-G-{nn}_{slug}.zip",
}
URL_BASES = {  # per-region zip bases, tried in order (RGI7: after the IHP-WINS mirror)
    "rgi6": [BREMEN6, GLIMS6],
    "rgi7": [NSIDC7_REG],
}
GLOBAL_ZIPS = {  # global zips (zip of per-region zips), last-resort fallback
    "rgi6": [f"{BREMEN6}/00_rgi60.zip", f"{GLIMS6}/00_rgi60.zip"],
    "rgi7": [NSIDC7_GLOBAL],
}
REGION_RE = {  # region number encoded in a file/layer name (case-insensitive: IHP-WINS
    # serves lower-case names such as rgi2000-v7.0-g-01_alaska.zip)
    "rgi6": re.compile(r"^(\d\d)_rgi60_", re.IGNORECASE),
    "rgi7": re.compile(r"^RGI2000-v7\.0-G-(\d\d)_", re.IGNORECASE),
}
SHP_EXTS = (".shp", ".shx", ".dbf", ".prj", ".cpg", ".sbn", ".sbx", ".shp.xml")
BAD_CTYPES = ("html", "xml", "json", "text/")  # error / login pages, never a zip
ZIP_DIR = "zips"
UA = "Mozilla/5.0 (compatible; download_RGIs.py)"


def _short(url, n=150):
    """Shorten a URL for display (long enough to keep the informative part)."""
    return url if len(url) <= n else url[:n - 3] + "..."


def region_of(version, name):
    """Region number ('01'..'20') encoded in a file name, or None."""
    m = REGION_RE[version].match(Path(name).name)
    return m.group(1) if m else None


def is_shp_file(name):
    """True for shapefile components (.shp, .dbf, ... and .shp.xml)."""
    return name.lower().endswith(SHP_EXTS)


def ihp7_url(nn, slug):
    """Direct IHP-WINS download URL of the RGI7 glacier zip of region nn."""
    fname = f"rgi2000-v7.0-g-{nn}_{slug}.zip"
    return f"{IHP7_BASE}/dataset/{IHP7_PKG_ID}/resource/{IHP7_RESOURCES[nn]}/download/{fname}"


@lru_cache(maxsize=1)
def ihp7_catalog():
    """{region number: download URL} read from the IHP-WINS CKAN API ({} on failure)."""
    try:
        req = urllib.request.Request(IHP7_API, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.load(r)
        out = {}
        for res in data["result"]["resources"]:
            m = re.match(r"\s*(\d\d)\b", res.get("name") or "")
            if m and res.get("url"):
                out[m.group(1)] = res["url"]
        return out
    except Exception as e:
        print(f"  (IHP-WINS API unavailable: {e})")
        return {}


def wfs_urls(nn, slug):
    """WFS GetFeature SHAPE-ZIP candidate URLs for one RGI7 region (4326 first: the
    project compares lon/lat geometries, like RGI6). Experimental: layer names unverified."""
    out = []
    for suffix in ("_epsg4326", "", "_epsg3857"):
        # NB: plain "GLIMS:..." — a "\:" here used to be sent as %5C%3A (backslash + colon)
        tn = f"GLIMS:RGI2000-v7.0-G-{nn}_{slug}{suffix}"
        q = urllib.parse.urlencode({
            "service": "WFS", "version": "1.1.0", "request": "GetFeature",
            "typeName": tn, "outputFormat": "SHAPE-ZIP",
        })
        out.append(f"{WFS7}?{q}")
    return out


def iter_candidates(version, nn, slugs, base_urls, wfs=False):
    """Yield (url, zip_name) candidates for one region, best source first.

    zip_name is the canonical local name, whatever the source. The generator is lazy:
    the IHP-WINS API is only queried if the direct URLs before it all failed.
    """
    tmpl = ZIP_TEMPLATES[version]
    seen = set()

    def new(url):
        if url in seen:
            return False
        seen.add(url)
        return True

    if version == "rgi7" and slugs:
        name = tmpl.format(nn=nn, slug=slugs[0])
        if nn in IHP7_RESOURCES:
            u = ihp7_url(nn, slugs[0])
            if new(u):
                yield u, name
        u = ihp7_catalog().get(nn)  # API call only reached if the URL above failed
        if u and new(u):
            yield u, name
    for base in base_urls:
        for s in slugs:
            name = tmpl.format(nn=nn, slug=s)
            u = f"{base}/{name}"
            if new(u):
                yield u, name
    if version == "rgi7" and wfs and slugs:
        name = tmpl.format(nn=nn, slug=slugs[0])
        for u in wfs_urls(nn, slugs[0]):
            if new(u):
                yield u, name


def head_ok(url, timeout=20):
    """True on HTTP 200/206 with a content type that is not an error/login page.

    Tries HEAD first, then a 1-byte ranged GET for servers that refuse HEAD."""
    for method, extra in (("HEAD", {}), ("GET", {"Range": "bytes=0-0"})):
        try:
            req = urllib.request.Request(url, method=method, headers={"User-Agent": UA, **extra})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                ctype = (r.headers.get("Content-Type") or "").lower()
                return r.status in (200, 206) and not any(k in ctype for k in BAD_CTYPES)
        except Exception:
            continue
    return False


def download(url, dest, chunk=1 << 20):
    """Download url to dest and validate it is a real zip. True on success.

    HTML/XML/JSON error or login pages are rejected from the content type, before any
    byte is written, and the file is checked with is_zipfile, so the caller can try the
    next candidate URL.
    """
    if dest.exists() and dest.stat().st_size > 0 and zipfile.is_zipfile(dest):
        print(f"  already downloaded: {dest.name}")
        return True
    tmp = dest.with_name(dest.name + ".part")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=120) as resp:
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if any(k in ctype for k in BAD_CTYPES):
                print(f"  got '{ctype.split(';')[0]}' instead of a zip (login wall / error), "
                      f"skipped: {_short(url)}")
                return False
            total = int(resp.headers.get("Content-Length") or 0)
            if tqdm and total > 0:
                pbar = tqdm(total=total, unit="B", unit_scale=True, desc=dest.name)
            else:
                pbar = None
                print(f"  downloading {dest.name} ...")
            try:
                with open(tmp, "wb") as f:
                    while True:
                        buf = resp.read(chunk)
                        if not buf:
                            break
                        f.write(buf)
                        if pbar:
                            pbar.update(len(buf))
            finally:
                if pbar:
                    pbar.close()
        if total and tmp.stat().st_size != total:
            print(f"  incomplete download ({tmp.stat().st_size}/{total} bytes): {_short(url)}")
        elif not zipfile.is_zipfile(tmp):
            print(f"  not a zip, rejected: {_short(url)}")
        else:
            tmp.replace(dest)
            return True
    except urllib.error.HTTPError as e:
        print(f"  HTTP {e.code}: {_short(url)}")
    except Exception as e:
        print(f"  error: {e} | {_short(url)}")
    tmp.unlink(missing_ok=True)
    return False


def extract_flat(zf, members, dest_dir):
    """Write zip members into dest_dir, flattened to their base name (zip-slip safe)."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    shp = None
    for m in members:
        target = dest_dir / Path(m).name
        with zf.open(m) as src, open(target, "wb") as dst:
            shutil.copyfileobj(src, dst)
        if target.suffix.lower() == ".shp":
            shp = target
    return shp


def shp_members(zf, names=None):
    """Shapefile components of a zip (macOS '__MACOSX' / '._x' junk ignored)."""
    return [m for m in (names if names is not None else zf.namelist())
            if not m.endswith("/") and is_shp_file(m)
            and "__MACOSX" not in m and not Path(m).name.startswith(".")]


def unzip_region(zip_path, dest_dir):
    """Extract the shapefile of a per-region zip into dest_dir. Returns .shp path or None."""
    with zipfile.ZipFile(zip_path) as zf:
        members = shp_members(zf)
        if not members:
            print(f"  WARNING: no shapefile in {Path(zip_path).name}")
            return None
        return extract_flat(zf, members, dest_dir)


def unzip_region_from_global(zip_path, version, nn, dest_dir):
    """Extract one region from a global zip (zip of per-region zips; plain shapefiles
    stored directly in it are handled too)."""
    with zipfile.ZipFile(zip_path) as zf:
        names = [m for m in zf.namelist() if not m.endswith("/") and region_of(version, m) == nn]
        nested = [m for m in names if m.lower().endswith(".zip")]
        if nested:
            with tempfile.TemporaryDirectory() as tmp:
                inner = Path(tmp) / Path(nested[0]).name
                with zf.open(nested[0]) as src, open(inner, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                return unzip_region(inner, dest_dir)
        members = shp_members(zf, names)
        if not members:
            print(f"  WARNING: no files for region {nn} in {Path(zip_path).name}")
            return None
        return extract_flat(zf, members, dest_dir)


def find_local_zip(local_dir, version, nn):
    """A local per-region zip matching the region, or None."""
    for p in sorted(Path(local_dir).glob("*.zip")):
        if region_of(version, p.name) == nn:
            return p
    return None


def find_local_global(local_dir, version):
    """A local global zip, or None."""
    for u in GLOBAL_ZIPS[version]:
        p = Path(local_dir) / u.rsplit("/", 1)[-1]
        if p.exists():
            return p
    return None


def setup_version(version, data_dir, regions, base_urls, local_zips=None, keep_zips=False,
                  check_only=False, force_global=False, wfs=False):
    """Install one RGI version into data_dir/unziped_<version>.

    Returns (nb of regions installed, list of region numbers that could not be installed).
    """
    root = data_dir / f"unziped_{version}"
    zip_dir = data_dir / ZIP_DIR
    root.mkdir(parents=True, exist_ok=True)
    zip_dir.mkdir(parents=True, exist_ok=True)

    global_zip = find_local_global(local_zips, version) if local_zips else None
    global_owned = False
    global_tried = False

    n_ok = 0
    failed = []
    for nn, folder, slugs6, slugs7 in regions:
        slugs = slugs7 if version == "rgi7" else slugs6
        dest_dir = root / f"{nn}_{folder}"
        if dest_dir.is_dir() and any(dest_dir.glob("*.shp")):
            print(f"[{version}] region {nn} {folder}: already installed, skipped")
            n_ok += 1
            continue
        print(f"[{version}] region {nn} {folder}:")

        if check_only:
            for u, _ in iter_candidates(version, nn, slugs, base_urls, wfs=wfs):
                probe = u + "&count=1" if "GetFeature" in u else u  # keep the WFS check light
                print(f"  {'OK ' if head_ok(probe) else 'no '} {_short(probe, 140)}")
            continue

        zip_path, owned = None, False
        if local_zips:
            zip_path = find_local_zip(local_zips, version, nn)
            if zip_path:
                print(f"  using local zip: {zip_path.name}")
        if zip_path is None and not force_global:
            for url, name in iter_candidates(version, nn, slugs, base_urls, wfs=wfs):
                dest = zip_dir / name
                if download(url, dest):
                    zip_path, owned = dest, True
                    break

        if zip_path is not None:
            shp = unzip_region(Path(zip_path), dest_dir)
            if owned and not keep_zips:
                Path(zip_path).unlink(missing_ok=True)
        else:  # global zip fallback
            if global_zip is None and not global_tried:
                global_tried = True
                for u in GLOBAL_ZIPS[version]:
                    dest = zip_dir / u.rsplit("/", 1)[-1]
                    if download(u, dest):
                        global_zip, global_owned = dest, True
                        break
            if global_zip is None:
                print(f"  FAILED region {nn}: no valid zip among the candidates")
                failed.append(nn)
                continue
            print(f"  extracting region {nn} from global zip {Path(global_zip).name}")
            shp = unzip_region_from_global(Path(global_zip), version, nn, dest_dir)

        if shp is None:
            failed.append(nn)
            continue
        print(f"  installed: {shp.relative_to(data_dir)}")
        n_ok += 1

    if check_only:
        for u in GLOBAL_ZIPS[version]:
            print(f"[{version}] global zip: {'OK ' if head_ok(u) else 'no '} {u}")
    if global_owned and not keep_zips and global_zip is not None:
        Path(global_zip).unlink(missing_ok=True)
    return n_ok, failed


def main(argv=None):
    """Entry point: parse arguments and install RGI6 and/or RGI7."""
    ap = argparse.ArgumentParser(description="Download RGI6/RGI7 shapefiles into ./RGI_data")
    ap.add_argument("--data-dir", default="./RGI_data")
    ap.add_argument("--rgi6-only", action="store_true")
    ap.add_argument("--rgi7-only", action="store_true")
    ap.add_argument("--regions", default=None, help="e.g. --regions 13,14,18 (default: all)")
    ap.add_argument("--wfs", action="store_true",
                    help="(rgi7) also try the experimental GLIMS WFS SHAPE-ZIP source")
    ap.add_argument("--global", dest="force_global", action="store_true", help="force the global zip")
    ap.add_argument("--keep-zips", action="store_true")
    ap.add_argument("--local-zips", default=None, help="folder with already-downloaded zips")
    ap.add_argument("--check", action="store_true", help="only test the URLs, download nothing")
    args = ap.parse_args(argv)

    data_dir = Path(args.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)

    wanted = None
    if args.regions:
        try:
            wanted = {f"{int(x):02d}" for x in args.regions.split(",")}
        except ValueError:
            ap.error(f"--regions must be numbers, got {args.regions!r}")
    sel = lambda lst: [r for r in lst if wanted is None or r[0] in wanted]
    regions6 = sel(REGIONS)
    regions7 = sel(REGIONS + RGI7_ONLY_REGIONS)

    bases = {k: list(v) for k, v in URL_BASES.items()}
    print(f"Data folder: {data_dir.resolve()}")
    total = 0
    missing = {}
    if not args.rgi7_only and regions6:
        n, missing["rgi6"] = setup_version(
            "rgi6", data_dir, regions6, bases["rgi6"], local_zips=args.local_zips,
            keep_zips=args.keep_zips, check_only=args.check, force_global=args.force_global)
        total += n
    if not args.rgi6_only and regions7:
        n, missing["rgi7"] = setup_version(
            "rgi7", data_dir, regions7, bases["rgi7"], local_zips=args.local_zips,
            keep_zips=args.keep_zips, check_only=args.check, force_global=args.force_global,
            wfs=args.wfs)
        total += n
    if not args.check:
        print(f"\nDone: {total} region(s) installed under {data_dir}")
        for v, miss in missing.items():
            if miss:
                print(f"  {v}: NOT installed -> region(s) {', '.join(miss)}")
        if "20" in missing.get("rgi7", []):
            print("  Region 20 (Antarctic Mainland) is not on the public mirror: download\n"
                  "  RGI2000-v7.0-G-20_antarctic_mainland.zip from NSIDC (Earthdata login,\n"
                  "  https://nsidc.org/data/nsidc-0770) and re-run with --local-zips <folder>.")
        print(f"  {data_dir}/unziped_rgi6/01_Alaska/*.shp ... 19_AntarcticSubantarctic/*.shp")
        print(f"  {data_dir}/unziped_rgi7/01_Alaska/*.shp ... 19_AntarcticSubantarctic/*.shp"
              f" (+ 20_AntarcticMainland if provided)")
    return 0 if (total or args.check) else 1


if __name__ == "__main__":
    sys.exit(main())
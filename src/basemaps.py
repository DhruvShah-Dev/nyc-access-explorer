"""Make the three map backgrounds from OpenFreeMap's open "Liberty" style (no key needed). Run: python src/basemaps.py"""
import json
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "app" / "assets" / "maps"
LIBERTY = "https://tiles.openfreemap.org/styles/liberty"
NYC = "https://tiles.arcgis.com/tiles/yG5s3afENB5iO9fj/arcgis/rest/services/NYC_Orthos_2024/MapServer/tile/{z}/{y}/{x}"
USGS = "https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/tile/{z}/{y}/{x}"


def raster(url, credit, top):
    return {"type": "raster", "tiles": [url], "tileSize": 256, "maxzoom": top, "attribution": credit}


def quiet(x):
    """White streets and gray highways: orange and yellow roads would be mistaken for area shading."""
    if x["type"] != "line" or "rail" in x["id"] or not x["id"].startswith(("road_", "bridge_", "tunnel_")):
        return x
    big = any(k in x["id"] for k in ("motorway", "trunk"))
    color = ("#aab4bf" if big else "#d3d8de") if "casing" in x["id"] else ("#ccd5de" if big else "#ffffff")
    return {**x, "paint": {**x["paint"], "line-color": color}}


def styles(liberty):
    # The background's own shop, bus and park icons would be mistaken for this project's pins.
    layers = [x for x in liberty["layers"] if not x["id"].startswith("poi")]
    # Softer water, so it is not mistaken for the blue area shading.
    layers = [{**x, "paint": {**x["paint"], "fill-color": "#c3dbe4"}} if x["id"] == "water" else x for x in layers]
    streets = {**liberty, "layers": [quiet(x) for x in layers if x["type"] != "fill-extrusion"]}
    names = []
    for x in layers:
        if x["type"] == "symbol" and not x["id"].startswith("road_one_way"):
            if "shield" not in x["id"]:
                x = {**x, "paint": {"text-color": "#fff", "text-halo-color": "rgba(0,0,0,.75)", "text-halo-width": 1.4}}
            names.append(x)
    satellite = {**liberty, "sources": {
        "openmaptiles": liberty["sources"]["openmaptiles"], "usgs": raster(USGS, "USGS", 16), "nyc": raster(NYC, "NYC OTI 2024", 21)},
        "layers": [{"id": "sea", "type": "background", "paint": {"background-color": "#26353a"}},
                   {"id": "usgs", "type": "raster", "source": "usgs"},
                   {"id": "nyc", "type": "raster", "source": "nyc", "minzoom": 12}, *names]}
    return {"streets": streets, "satellite": satellite, "3d": {**liberty, "layers": layers}}


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    ask = urllib.request.Request(LIBERTY, headers={"User-Agent": "Mozilla/5.0"})
    for name, style in styles(json.load(urllib.request.urlopen(ask, timeout=30))).items():
        (OUT / f"{name}.json").write_text(json.dumps(style, separators=(",", ":")), encoding="utf-8")
        print(name, len(style["layers"]), "layers")

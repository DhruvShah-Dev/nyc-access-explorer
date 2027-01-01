"""Find a typed NYC address with the city's free GeoSearch service."""
import requests


def locate(text):
    """(label, lat, lon) of the best match, or None."""
    r = requests.get("https://geosearch.planninglabs.nyc/v2/search", params={"text": text, "size": 1}, timeout=15)
    r.raise_for_status()
    found = r.json().get("features", [])
    if not found:
        return None
    lon, lat = found[0]["geometry"]["coordinates"]
    return found[0]["properties"]["label"], lat, lon

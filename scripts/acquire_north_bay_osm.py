"""Acquire a bounded North Bay OSM snapshot (explicit invocation only)."""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import uuid

import requests

ROOT = Path(__file__).resolve().parents[1]
BBOX = "46.23,-79.54,46.37,-79.35"
ENDPOINTS = ("https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter")
QUERY = f'''[out:json][timeout:90][maxsize:67108864];
way["highway"]({BBOX})->.roads;
(.roads; .roads >;);
out body;
nwr["addr:street"~"^(Fraser Street|Cassells Street|McIntyre Street East|Oak Street East)$",i]
   ["addr:housenumber"~"^(333|1675|200|391|981|1181)$"]({BBOX});
out center;
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint", choices=ENDPOINTS, default=ENDPOINTS[0])
    args = parser.parse_args()
    with requests.post(args.endpoint, data={"data": QUERY}, stream=True, timeout=(15, 125),
                       headers={"User-Agent": "OntarioMentalHealthAccess/0.1 (bounded research extract)"}) as response:
        response.raise_for_status()
        chunks = bytearray()
        for block in response.iter_content(65536):
            chunks.extend(block)
            if len(chunks) > 25_000_000:
                raise ValueError("Snapshot exceeded 25 MB; no output saved")
    data = json.loads(chunks)
    if data.get("remark") or not any(e.get("type") == "way" and "highway" in e.get("tags", {}) for e in data.get("elements", [])):
        raise ValueError(f"Incomplete or empty OSM response: {data.get('remark', 'no highway ways')}")
    now = datetime.now(timezone.utc)
    version = now.strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    base = ROOT / "data/bronze/sources/osm_north_bay"
    folder = base / version
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "overpass.json").write_bytes(chunks)
    manifest = {"status": "complete", "source": "OpenStreetMap contributors", "licence": "ODbL 1.0",
                "attribution_url": "https://www.openstreetmap.org/copyright", "endpoint": args.endpoint,
                "bbox_south_west_north_east": [float(x) for x in BBOX.split(',')], "query": QUERY,
                "retrieved_utc": now.isoformat(), "osm_base": data.get("osm3s", {}).get("timestamp_osm_base"),
                "products": [{"file": "overpass.json", "bytes": len(chunks), "sha256": hashlib.sha256(chunks).hexdigest()}]}
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (base / "latest.json").write_text(json.dumps({"snapshot": version, "manifest": str((folder / "manifest.json").relative_to(ROOT))}, indent=2), encoding="utf-8")
    print(f"Saved {len(chunks):,} bytes to {folder}")


if __name__ == "__main__":
    main()

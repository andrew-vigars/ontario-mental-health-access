"""Common geospatial source utilities."""
from pathlib import Path
import zipfile


def extract_shapefile(archive: Path, shapefile_name: str, destination: Path) -> Path:
    """Extract a trusted source archive and locate one named shapefile."""
    with zipfile.ZipFile(archive) as zipped:
        zipped.extractall(destination)
    matches = list(destination.rglob(shapefile_name))
    if len(matches) != 1:
        raise ValueError(f"Expected one {shapefile_name} in {archive}, found {len(matches)}")
    return matches[0]

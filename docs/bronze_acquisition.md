# Independent bronze acquisition

The active project does not import GeoCANOE, require its installation, or read
its cache during an analytical build. Acquisition is a separate explicit step.
The code adapts the download and archive-validation patterns from Andrew
Vigars's GeoCANOE repository (`andrew-vigars/temoa_geospace`, inspected commit
`dcd26a286e1fde469022c0a07fe4758eddcadc00`):

- `src/geocanoe/acquisition/_download.py`: streamed HTTP, retry and atomic publication.
- `src/geocanoe/acquisition/residential.py`: Census source identities, archives,
  DA feature/CRS/schema checks and CSV header validation.
- `src/geocanoe/acquisition/nrn.py`: provincial NRN URL convention and selection
  of the Ontario release.

The adaptations are standalone modules under `src/on_mentalhealth/acquisition/`.
They retain downloads as source archives where acquired online, selectively
extract only the required files, retain the Census metadata table (needed for
the published DA-to-CSD hierarchy), and verify the Ontario NRN road schema. They
do not reuse energy-system or optimization dependencies. HTTP retries restart
partial transfers rather than attempt unchecked range resumption.

## Registered sources

`registry/bronze_sources.toml` contains the public source URLs, publisher,
licensing information, expected artifacts and local snapshot directories.

| Source ID | Bronze destination (under `data/bronze/sources/`) | Build role |
|---|---|---|
| `statcan_population_2021` | `statcan_population/2021.0.0/` | Required population table and metadata |
| `statcan_da_2021` | `statcan_da/2021.0.0/` | Required 2021 cartographic DA shapefile |
| `mohserlo` | `mohserlo/initial/` | Required health-service archive |
| `nrn_ontario_2024` | `nrn/2024.0.0/ON/` | Optional road network; exact English release 18.0 |

The publisher's MOHSERLO and NRN endpoints may change. The initial MOHSERLO
directory is a captured snapshot, not a claim about the dataset's release date.
The road acquisition requires the pinned release filename even if the publisher
serves a newer archive; a new release must be explicitly added to the registry.
The DA source retains GeoCANOE's mirror and records the official source URL.
Source terms remain in force; the repository does not redistribute the data.

## Use

From a fresh checkout with the package installed, `on-mha acquire` is an explicit
network-capable command to acquire missing core sources. It reuses validated
snapshots and, if available, existing legacy archives without downloading.

```powershell
on-mha acquire
on-mha acquire --source nrn_ontario_2024
on-mha build
on-mha status
```

For the one-time migration of existing GeoCANOE files (no network access):

```powershell
on-mha acquire --offline --include-roads --import-cache "path/to/temoa_geospace/data_files/cache/bronze"
```

The offline import verifies copied source files against the upstream cache's
recorded SHA-256 hashes, and imports the existing project MOHSERLO archive.
Once this succeeds, omit `--import-cache`. The active build uses only our own
bronze source directories, with no external path or environment variable.
The one-time cache import does not reconstruct original ZIP archives that were
not retained upstream. The original GeoCANOE and legacy project data are left
untouched.

Each source is staged in its destination filesystem, validated, hashed and
published as an immutable snapshot with a `manifest.json`. Complete snapshots
are never overwritten; repeat acquisition verifies hashes and reuses them.
Incomplete attempts are not promoted to a usable snapshot. Live HTTP sources
have not been re-downloaded or tested against current endpoint contents in this
offline migration; the HTTP implementation is tested with simulated transfers.

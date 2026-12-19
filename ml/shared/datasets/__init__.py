"""Dataset manifest tooling for reproducible benchmark preparation and evaluation.

Raw datasets are never committed. Adapters in ``prepare`` turn a local, licensed
dataset copy into a JSONL manifest with explicit splits. All calibration code
reads only the ``val`` split; the ``test`` split is used only for final metrics.
"""
from ml.shared.datasets.manifest import (  # noqa: F401
    ManifestError,
    assign_group_splits,
    load_manifest,
    manifest_sha256,
    summarize_rows,
    validate_rows,
    write_manifest,
)

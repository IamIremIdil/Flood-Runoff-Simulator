import numpy as np

from app.config import load_site_config
from app.data_pipeline import load_site_dataset
from app.terrain_prep import prepare_terrain_and_level1


def test_level1_flow_accumulation_runs_for_both_sites(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_CACHE_DIR", str(tmp_path))

    for site_id in ("ayazaga_istanbul", "sample_village"):
        site = load_site_config(site_id)
        site.data_sources.dem_source = "synthetic"
        site.grid.max_dim = 32

        ds = load_site_dataset(site, force_refresh=True)
        prep = prepare_terrain_and_level1(ds, site)

        assert prep.flow_accumulation.shape == ds.dem.shape
        assert np.max(prep.flow_accumulation) > 10.0
        assert 0.0 <= float(np.min(prep.flow_acc_norm)) <= float(np.max(prep.flow_acc_norm)) <= 1.0
        assert np.any(prep.stream_mask)
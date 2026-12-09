from app.config import list_site_configs, load_site_config


def test_two_distinct_sites_loaded_from_yaml():
    sites = list_site_configs()
    site_ids = {s.site_id for s in sites}
    assert "ayazaga_istanbul" in site_ids
    assert "sample_village" in site_ids


def test_site_config_validation():
    urban = load_site_config("ayazaga_istanbul")
    rural = load_site_config("sample_village")
    assert urban.bbox != rural.bbox
    assert urban.grid.resolution_m > 0
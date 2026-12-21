import time

from who_europe_mcp import _cache


def test_round_trip_and_location(isolated_cache):
    _cache.put("data_sets", [{"code": "HFA"}])
    assert _cache.get("data_sets") == [{"code": "HFA"}]
    assert _cache.cache_dir() == isolated_cache


def test_max_age_expires(monkeypatch):
    _cache.put("k", 1)
    later = time.time() + 100
    monkeypatch.setattr(_cache.time, "time", lambda: later)
    assert _cache.get("k", max_age=50) is None
    assert _cache.get("k", max_age=500) == 1


def test_stamp_must_match():
    _cache.put("k", 1, stamp="2026-10-23")
    assert _cache.get("k", stamp="2026-10-23") == 1
    assert _cache.get("k", stamp="2026-11-01") is None


def test_missing_key_returns_none():
    assert _cache.get("nothing-here") is None


def test_entry_comes_with_the_time_it_was_stored():
    before = time.time()
    _cache.put("k", {"a": 1})
    value, stored_at = _cache.get_entry("k")
    assert value == {"a": 1} and before <= stored_at <= time.time()
    assert _cache.get_entry("nothing-here") is None


def test_cache_files_get_the_usual_permissions(tmp_path):
    """Files were written with mode 0600 (tempfile.mkstemp), which locks other accounts out of a shared cache."""
    import os

    old = os.umask(0o022)
    try:
        _cache.write_atomic(tmp_path / "value.json", "{}")
    finally:
        os.umask(old)
    assert (tmp_path / "value.json").stat().st_mode & 0o777 == 0o644

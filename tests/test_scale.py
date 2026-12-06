"""554-page synthetic stress benchmark as a test (about 30 s). Proves page indexing, table extraction and
printed-page mapping hold at RHP size with bounded memory."""
from bench.scale_benchmark import main, peak_rss_mb


def test_554_page_synthetic_prospectus(tmp_path, monkeypatch):
    from verideal import parsing
    monkeypatch.setattr(parsing, "CACHE_DIR", tmp_path / "cache")
    before = peak_rss_mb()
    r = main(554, write=False, workdir=tmp_path)
    assert r["pages_indexed"] == 554 and r["tables_extracted"] == 554
    assert r["printed_page_numbers_matched"] == 554
    assert r["seconds"]["parse_text_and_tables"] < 180
    assert r["seconds"]["reparse_from_cache"] < 2
    assert r["peak_rss_mb"] - before < 600          # memory stays bounded (was 3.4 GB before page release)

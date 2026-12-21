"""Live check of index_videos + search_library on the 3 project videos (`pytest -m live`).

Run at most once: it makes up to 3 transcript requests (YouTube rate limits).
"""

import pytest

from youtube_super_mcp.config import Settings
from youtube_super_mcp.deps import build_deps
from youtube_super_mcp.services.library import index_videos, search_library

pytestmark = pytest.mark.live

EN = "zjkBMFhNj_g"
TR = "iLAQaJH0Esw"
SHORT = "rnZ_rEMj6ms"


async def test_index_and_search_three_videos(tmp_path):
    deps = build_deps(Settings(cache_dir=str(tmp_path)))
    res = await index_videos(deps, video_refs=[EN, TR, SHORT], prefer="any")
    print(res.model_dump_json(indent=1))
    assert {v.video_id for v in res.indexed} | {f.video_id for f in res.failed} | set(
        res.pending
    ) == {EN, TR, SHORT}
    indexed = {v.video_id for v in res.indexed}
    if EN in indexed:
        hits = search_library(deps, "transformer").hits
        assert any(h.video_id == EN and "&t=" in h.link for h in hits)
    if TR in indexed:
        plain = search_library(deps, "kopru*").hits
        accented = search_library(deps, "köprü*").hits
        assert plain and {h.start for h in plain} == {h.start for h in accented}

"""Live smoke placeholder. Real network tests arrive with T1/T2 (run with `pytest -m live`)."""

import pytest

from youtube_super_mcp.refs import parse_video_id

pytestmark = pytest.mark.live

TEST_VIDEOS = {
    "https://www.youtube.com/watch?v=zjkBMFhNj_g": "zjkBMFhNj_g",
    "https://www.youtube.com/watch?v=iLAQaJH0Esw": "iLAQaJH0Esw",
    "https://www.youtube.com/shorts/rnZ_rEMj6ms": "rnZ_rEMj6ms",
}


def test_parse_the_three_test_videos():
    for url, vid in TEST_VIDEOS.items():
        assert parse_video_id(url) == vid

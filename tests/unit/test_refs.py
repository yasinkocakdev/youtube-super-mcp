import pytest

from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.refs import parse_video_id, video_link

KARPATHY = "zjkBMFhNj_g"
TEDX = "iLAQaJH0Esw"
SHORT = "rnZ_rEMj6ms"


@pytest.mark.parametrize(
    ("ref", "vid"),
    [
        (f"https://www.youtube.com/watch?v={KARPATHY}", KARPATHY),
        (f"https://www.youtube.com/watch?v={TEDX}", TEDX),
        (f"https://www.youtube.com/shorts/{SHORT}", SHORT),
        (f"http://youtube.com/watch?v={TEDX}", TEDX),
        (f"youtube.com/watch?v={TEDX}", TEDX),
        (f"www.youtube.com/watch?v={TEDX}", TEDX),
        (f"https://m.youtube.com/watch?v={TEDX}", TEDX),
        (f"https://music.youtube.com/watch?v={TEDX}", TEDX),
        (f"https://youtu.be/{TEDX}", TEDX),
        (f"youtu.be/{TEDX}?si=abc123&t=42", TEDX),
        (f"https://www.youtube.com/live/{TEDX}?feature=share", TEDX),
        (f"https://www.youtube.com/embed/{TEDX}", TEDX),
        (f"https://www.youtube.com/watch?v={TEDX}&t=90s&list=PLabc&index=2", TEDX),
        (f"https://www.youtube.com/watch?list=PLabc&v={TEDX}", TEDX),
        (f"https://www.youtube.com/shorts/{SHORT}?si=xyz", SHORT),
        (f"  https://youtu.be/{TEDX}\n", TEDX),
        (TEDX, TEDX),
        (f" {SHORT} ", SHORT),
        (f"https://www.youtube-nocookie.com/embed/{TEDX}", TEDX),
    ],
)
def test_valid(ref, vid):
    assert parse_video_id(ref) == vid


@pytest.mark.parametrize(
    "ref",
    [
        "",
        "   ",
        "zjkBMFhNj_",  # 10 chars
        "zjkBMFhNj_gX",  # 12 chars
        f"https://vimeo.com/watch?v={TEDX}",
        f"https://evil.com/youtu.be/{TEDX}",
        f"https://notyoutube.com/watch?v={TEDX}",
        "https://www.youtube.com/playlist?list=PLabcdefghijk",
        "https://www.youtube.com/@somechannel",
        "https://www.youtube.com/watch?v=short",
        "not a url at all",
        "zjkBMFhNj g",
    ],
)
def test_invalid(ref):
    with pytest.raises(YTSMError) as ei:
        parse_video_id(ref)
    assert ei.value.code is ErrorCode.INVALID_VIDEO_REF
    assert "youtu.be" in ei.value.hint and "watch?v=" in ei.value.hint
    assert ei.value.retryable is False


def test_video_link():
    assert video_link(TEDX) == f"https://www.youtube.com/watch?v={TEDX}"
    assert video_link(TEDX, None) == f"https://www.youtube.com/watch?v={TEDX}"
    assert video_link(TEDX, 83.9) == f"https://www.youtube.com/watch?v={TEDX}&t=83s"
    assert video_link(TEDX, 0) == f"https://www.youtube.com/watch?v={TEDX}&t=0s"

import pytest

from youtube_super_mcp.errors import ErrorCode, YTSMError
from youtube_super_mcp.refs import ChannelLookup, parse_channel_ref, parse_playlist_id

UC = "UC" + "a" * 22


@pytest.mark.parametrize(
    ("ref", "kind", "value"),
    [
        (UC, "id", UC),
        (f"https://www.youtube.com/channel/{UC}", "id", UC),
        (f"youtube.com/channel/{UC}/videos", "id", UC),
        ("@SomeHandle", "handle", "@somehandle"),
        ("https://www.youtube.com/@SomeHandle", "handle", "@somehandle"),
        ("youtube.com/@some.handle-1/videos", "handle", "@some.handle-1"),
        ("https://m.youtube.com/@x_y?si=1", "handle", "@x_y"),
        ("https://www.youtube.com/user/OldName", "user", "OldName"),
    ],
)
def test_channel_ref_forms(ref, kind, value):
    lookup = parse_channel_ref(ref)
    assert lookup == ChannelLookup(kind, value)
    assert lookup.key == f"{kind}:{value}"


@pytest.mark.parametrize("ref", ["https://www.youtube.com/c/Custom", "youtube.com/Custom"])
def test_custom_urls_are_not_found_with_hint(ref):
    with pytest.raises(YTSMError) as exc:
        parse_channel_ref(ref)
    assert exc.value.code == ErrorCode.NOT_FOUND
    assert "@handle" in exc.value.hint
    assert "UC" in exc.value.hint


@pytest.mark.parametrize(
    "ref", ["", "   ", "plainword", "https://example.com/@x", "UCshort", "@", "has space"]
)
def test_invalid_channel_refs(ref):
    with pytest.raises(YTSMError) as exc:
        parse_channel_ref(ref)
    assert exc.value.code == ErrorCode.INVALID_ARGUMENT


PL = "PL" + "A1_-" * 8


@pytest.mark.parametrize(
    "ref",
    [
        PL,
        f"https://www.youtube.com/playlist?list={PL}",
        f"https://www.youtube.com/watch?v=abcdefghijk&list={PL}&index=2",
        f"https://youtu.be/abcdefghijk?list={PL}",
        f"music.youtube.com/playlist?list={PL}",
    ],
)
def test_playlist_id_forms(ref):
    assert parse_playlist_id(ref) == PL


@pytest.mark.parametrize("prefix", ["UU", "OL", "FL", "LL", "RD"])
def test_playlist_prefixes(prefix):
    pid = prefix + "x" * 20
    assert parse_playlist_id(pid) == pid


@pytest.mark.parametrize(
    "ref", ["", "abcdefghijk", "https://www.youtube.com/watch?v=abcdefghijk", "XX" + "a" * 20]
)
def test_invalid_playlist_refs(ref):
    with pytest.raises(YTSMError) as exc:
        parse_playlist_id(ref)
    assert exc.value.code == ErrorCode.INVALID_ARGUMENT

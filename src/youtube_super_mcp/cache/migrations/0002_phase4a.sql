-- Phase 4 wave A cache tables.

-- One row per channel lookup key: "id:UC...", "handle:@name" or "user:legacyname".
CREATE TABLE IF NOT EXISTS channels (
    lookup     TEXT PRIMARY KEY,
    payload    TEXT NOT NULL,
    fetched_at INTEGER NOT NULL
);

-- One row per comment request; `request` is a normalized string of the request options,
-- for example "top|replies=0|limit=100".
CREATE TABLE IF NOT EXISTS comments (
    video_id   TEXT NOT NULL,
    request    TEXT NOT NULL,
    payload    TEXT NOT NULL,
    fetched_at INTEGER NOT NULL,
    PRIMARY KEY (video_id, request)
);

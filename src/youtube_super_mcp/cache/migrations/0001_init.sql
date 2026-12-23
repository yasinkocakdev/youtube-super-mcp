-- MVP cache tables. Every cache row: JSON payload + fetched_at (unix seconds).

CREATE TABLE IF NOT EXISTS videos (
    video_id   TEXT PRIMARY KEY,
    payload    TEXT NOT NULL,
    fetched_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS caption_tracks (
    video_id   TEXT PRIMARY KEY,
    payload    TEXT NOT NULL,
    fetched_at INTEGER NOT NULL
);

-- translated_from is '' (not NULL) when the transcript is not a translation, so it can
-- take part in the primary key.
CREATE TABLE IF NOT EXISTS transcripts (
    video_id        TEXT NOT NULL,
    language        TEXT NOT NULL,
    kind            TEXT NOT NULL,
    translated_from TEXT NOT NULL DEFAULT '',
    payload         TEXT NOT NULL,
    fetched_at      INTEGER NOT NULL,
    PRIMARY KEY (video_id, language, kind, translated_from)
);

CREATE VIRTUAL TABLE IF NOT EXISTS transcript_fts USING fts5(
    video_id UNINDEXED,
    language UNINDEXED,
    segment_id UNINDEXED,
    start UNINDEXED,
    text,
    tokenize = 'unicode61 remove_diacritics 2'
);

CREATE TABLE IF NOT EXISTS quota_ledger (
    day_pt  TEXT NOT NULL,
    bucket  TEXT NOT NULL,
    units   INTEGER NOT NULL DEFAULT 0,
    calls   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day_pt, bucket)
);

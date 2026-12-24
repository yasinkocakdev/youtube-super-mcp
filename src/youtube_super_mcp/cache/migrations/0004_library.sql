-- Local transcript library (Phase 4 A4). Not a TTL cache: rows stay until removed.
-- transcript_fts (0001) holds the searchable text; library_segments keeps the original
-- segment text because the FTS copy folds Turkish dotless i for matching.
CREATE TABLE IF NOT EXISTS library_videos (
    video_id TEXT PRIMARY KEY,
    title TEXT,
    channel_title TEXT,
    language TEXT NOT NULL,
    kind TEXT NOT NULL,
    segment_count INTEGER NOT NULL,
    duration_s REAL,
    indexed_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS library_segments (
    video_id TEXT NOT NULL,
    segment_id INTEGER NOT NULL,
    text TEXT NOT NULL,
    PRIMARY KEY (video_id, segment_id)
);

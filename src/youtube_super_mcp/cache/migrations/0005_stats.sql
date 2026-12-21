CREATE TABLE IF NOT EXISTS video_stats (
    video_id TEXT NOT NULL,
    taken_at INTEGER NOT NULL,
    views INTEGER,
    likes INTEGER,
    comments INTEGER,
    PRIMARY KEY (video_id, taken_at)
);
CREATE INDEX IF NOT EXISTS idx_video_stats_video ON video_stats(video_id);

-- Local Whisper transcripts, keyed by the sha256 of the media file content.
-- `language` is '' when the language was auto-detected.
CREATE TABLE IF NOT EXISTS local_transcripts (
    file_key   TEXT NOT NULL,
    model      TEXT NOT NULL,
    language   TEXT NOT NULL,
    payload    TEXT NOT NULL,
    fetched_at INTEGER NOT NULL,
    PRIMARY KEY (file_key, model, language)
);

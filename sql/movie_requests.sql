-- Additive migration for the verified cs256_m05_movievault sample schema.
-- Run with ON_ERROR_STOP after verifying current_database(); never resets data.
BEGIN;
CREATE TABLE IF NOT EXISTS cs256_m05_movievault.movie_requests (
    request_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    title VARCHAR(150) NOT NULL CHECK (length(btrim(title)) > 0),
    genre VARCHAR(50) NOT NULL CHECK (genre IN (
        'Action','Adventure','Animation','Comedy','Crime','Documentary','Drama',
        'Family','Fantasy','Horror','Musical','Mystery','Romance','Science Fiction',
        'Thriller','War','Western')),
    release_year INTEGER NOT NULL CHECK (release_year BETWEEN 1888 AND 2100),
    director VARCHAR(100) NOT NULL CHECK (length(btrim(director)) > 0),
    content_rating VARCHAR(5) NOT NULL CHECK (content_rating IN ('G','PG','PG-13','R','NC-17')),
    status VARCHAR(20) NOT NULL DEFAULT 'Pending' CHECK (status IN ('Pending','Approved','Declined')),
    submitted_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    reviewed_at TIMESTAMPTZ,
    revision INTEGER NOT NULL DEFAULT 1 CHECK (revision > 0),
    CHECK ((status = 'Pending' AND reviewed_at IS NULL) OR
           (status IN ('Approved','Declined') AND reviewed_at IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS movie_requests_pending_title_year
    ON cs256_m05_movievault.movie_requests (lower(btrim(title)), release_year)
    WHERE status = 'Pending';
CREATE INDEX IF NOT EXISTS movie_requests_queue
    ON cs256_m05_movievault.movie_requests (status, submitted_at, request_id);
COMMIT;

import hashlib
import json
import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from validation import FIELDS, validate_movie_genres, validate_movie_request, REQUEST_FIELDS


def movie_review_report_sql():
    """Use the same SQL in the repository and the flat King's upload layout."""
    directory = Path(__file__).resolve().parent
    if directory.name == 'backendconnection':
        directory = directory.parent
    return (directory / 'sql' / 'm09_movie_review_report.sql').read_text(encoding='utf-8')


def get_movie_review_report():
    with psycopg.connect(os.environ['DATABASE_DSN'], row_factory=dict_row) as conn:
        return conn.execute(movie_review_report_sql()).fetchall()


class MovieNotFound(Exception):
    """The selected movie no longer exists."""


class StaleMovie(Exception):
    """The movie changed after this form was opened."""


def movie_version(movie):
    """Fingerprint the stored fields, including the immutable movie ID."""
    payload = json.dumps([movie[field] for field in FIELDS], ensure_ascii=True)
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def _lock_current_movie(conn, movie_id, version):
    # Keep the lock until the UPDATE/DELETE commits so another writer cannot
    # change the row between comparing the fingerprint and saving the change.
    movie = conn.execute(
        """
        SELECT movie_id, title, genre, release_year,
               director, content_rating, synopsis
        FROM cs256_m05_movievault.movies
        WHERE movie_id = %s
        FOR UPDATE
        """,
        (movie_id,),
    ).fetchone()
    if movie is None:
        raise MovieNotFound()
    if not version or version != movie_version(movie):
        raise StaleMovie()


def _require_one_row(cursor, movie_id):
    row = cursor.fetchone()
    if cursor.rowcount != 1 or row is None or row['movie_id'] != movie_id:
        # Raising inside the connection block rolls back an unexpected result.
        raise RuntimeError('Expected exactly one matching movie to change.')


def update_movie(movie_id, values, version):
    with psycopg.connect(os.environ['DATABASE_DSN'], row_factory=dict_row) as conn:
        _lock_current_movie(conn, movie_id, version)
        cursor = conn.execute(
            """
            UPDATE cs256_m05_movievault.movies
            SET title = %s, genre = %s, release_year = %s,
                director = %s, content_rating = %s, synopsis = %s
            WHERE movie_id = %s
            RETURNING movie_id
            """,
            (values['title'], values['genre'], values['release_year'],
             values['director'], values['content_rating'], values['synopsis'],
             movie_id),
        )
        _require_one_row(cursor, movie_id)
        # The connection context commits on success and rolls back on errors.


def update_movie_genres(movie_ids, genre, versions):
    """Save every selected genre together, or roll back the entire attempt."""
    movie_ids, genre = validate_movie_genres(movie_ids, genre, versions)
    with psycopg.connect(os.environ['DATABASE_DSN'], row_factory=dict_row) as conn:
        # Start the explicit transaction before any SQL runs on this connection.
        with conn.transaction():
            for movie_id in movie_ids:
                # Check and update in ascending ID order. A later stale record
                # must roll back even the UPDATEs that already ran successfully.
                _lock_current_movie(conn, movie_id, versions[str(movie_id)])
                cursor = conn.execute(
                    """
                    UPDATE cs256_m05_movievault.movies
                    SET genre = %s
                    WHERE movie_id = %s
                    RETURNING movie_id
                    """,
                    (genre, movie_id),
                )
                _require_one_row(cursor, movie_id)
            # Normal exit commits; let every failure escape to trigger rollback.
    return len(movie_ids)


def delete_movie(movie_id, version):
    with psycopg.connect(os.environ['DATABASE_DSN'], row_factory=dict_row) as conn:
        _lock_current_movie(conn, movie_id, version)
        cursor = conn.execute(
            """
            DELETE FROM cs256_m05_movievault.movies
            WHERE movie_id = %s
            RETURNING movie_id
            """,
            (movie_id,),
        )
        _require_one_row(cursor, movie_id)


def create_movie(values):
    with psycopg.connect(os.environ["DATABASE_DSN"]) as conn:
        row = conn.execute(
            """
            INSERT INTO cs256_m05_movievault.movies
                (movie_id, title, genre, release_year,
                 director, content_rating, synopsis)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING movie_id
            """,
            (
                values["movie_id"],
                values["title"],
                values["genre"],
                values["release_year"],
                values["director"],
                values["content_rating"],
                values["synopsis"],
            ),
        ).fetchone()
        return row[0]


def get_movie(movie_id):
    with psycopg.connect(
        os.environ["DATABASE_DSN"],
        row_factory=dict_row,
    ) as conn:
        return conn.execute(
            """
            SELECT movie_id, title, genre, release_year,
                   director, content_rating, synopsis
            FROM cs256_m05_movievault.movies
            WHERE movie_id = %s
            """,
            (movie_id,),
        ).fetchone()


def search_movies(query):
    pattern = f"%{query.strip()}%"

    with psycopg.connect(
        os.environ["DATABASE_DSN"],
        row_factory=dict_row,
    ) as conn:
        rows = conn.execute(
            """
            SELECT movie_id, title,
                   genre AS category,
                   release_year, director,
                   content_rating, synopsis
            FROM cs256_m05_movievault.movies
            WHERE title ILIKE %s
            ORDER BY title ASC, movie_id ASC
            LIMIT 25
            """,
            (pattern,),
        ).fetchall()
    for row in rows:
        # The cards call genre "category"; fingerprint the same stored fields
        # as edit/delete, using this query's snapshot (no separate row reads).
        row['version'] = movie_version({**row, 'genre': row['category']})
    return rows


class RequestConflict(Exception):
    """A duplicate, stale, or already reviewed request; safe to display."""


def catalog_movies(query):
    with psycopg.connect(os.environ['DATABASE_DSN'], row_factory=dict_row) as conn:
        return conn.execute('''
            SELECT title, genre, release_year, director, content_rating
            FROM cs256_m05_movievault.movies WHERE title ILIKE %s
            ORDER BY title, movie_id
        ''', (f'%{query.strip()}%',)).fetchall()


def pending_requests():
    with psycopg.connect(os.environ['DATABASE_DSN'], row_factory=dict_row) as conn:
        return conn.execute('''SELECT * FROM cs256_m05_movievault.movie_requests
            WHERE status = 'Pending' ORDER BY submitted_at, request_id''').fetchall()


def get_request(request_id):
    with psycopg.connect(os.environ['DATABASE_DSN'], row_factory=dict_row) as conn:
        return conn.execute('SELECT * FROM cs256_m05_movievault.movie_requests WHERE request_id = %s',
                            (request_id,)).fetchone()


def _request_values(values):
    cleaned, errors = validate_movie_request(values)
    if errors:
        raise RequestConflict('The movie details are invalid. Edit the request before continuing.')
    return cleaned


def _check_duplicate(conn, values, exclude_id=0):
    if conn.execute('''SELECT 1 FROM cs256_m05_movievault.movies
            WHERE lower(btrim(title)) = lower(btrim(%s)) AND release_year = %s''',
            (values['title'], values['release_year'])).fetchone():
        raise RequestConflict('This movie and release year already exist in the catalog.')
    if conn.execute('''SELECT 1 FROM cs256_m05_movievault.movie_requests
            WHERE lower(btrim(title)) = lower(btrim(%s)) AND release_year = %s
            AND status = 'Pending' AND request_id <> %s''',
            (values['title'], values['release_year'], exclude_id)).fetchone():
        raise RequestConflict('A pending request already exists for this movie and release year.')


def submit_movie_request(values):
    values = _request_values(values)
    with psycopg.connect(os.environ['DATABASE_DSN'], row_factory=dict_row) as conn:
        # Serialize queue writers; the partial unique index is a second safeguard.
        conn.execute('LOCK TABLE cs256_m05_movievault.movie_requests IN SHARE ROW EXCLUSIVE MODE')
        _check_duplicate(conn, values)
        return conn.execute('''INSERT INTO cs256_m05_movievault.movie_requests
            (title, genre, release_year, director, content_rating)
            VALUES (%s, %s, %s, %s, %s) RETURNING request_id''',
            tuple(values[field] for field in REQUEST_FIELDS)).fetchone()['request_id']


def review_movie_request(request_id, revision, action, values=None):
    """Lock, validate, mutate, and commit together. Exceptions roll everything back."""
    if action not in ('edit', 'approve', 'decline'):
        raise ValueError('Unknown request action.')
    with psycopg.connect(os.environ['DATABASE_DSN'], row_factory=dict_row) as conn:
        # Match queue lock order for edits/approvals and block competing queue writes.
        conn.execute('LOCK TABLE cs256_m05_movievault.movie_requests IN SHARE ROW EXCLUSIVE MODE')
        current = conn.execute('''SELECT * FROM cs256_m05_movievault.movie_requests
            WHERE request_id = %s FOR UPDATE''', (request_id,)).fetchone()
        if current is None:
            raise MovieNotFound()
        if current['status'] != 'Pending' or str(current['revision']) != str(revision):
            raise RequestConflict('This request changed or was already reviewed. Refresh the queue before continuing.')
        if action != 'decline':
            values = _request_values(values if action == 'edit' else current)
            # Existing IDs are manual. This lock protects MAX+1 against ALL writers,
            # including existing CRUD, without changing the movies table or its keys.
            conn.execute('LOCK TABLE cs256_m05_movievault.movies IN SHARE ROW EXCLUSIVE MODE')
            _check_duplicate(conn, values, request_id)
        if action == 'edit':
            conn.execute('''UPDATE cs256_m05_movievault.movie_requests
                SET title=%s, genre=%s, release_year=%s, director=%s, content_rating=%s,
                    revision=revision+1 WHERE request_id=%s''',
                (*[values[field] for field in REQUEST_FIELDS], request_id))
        else:
            if action == 'approve':
                conn.execute('''INSERT INTO cs256_m05_movievault.movies
                    (movie_id, title, genre, release_year, director, content_rating, synopsis)
                    SELECT COALESCE(MAX(movie_id), 0)+1, %s, %s, %s, %s, %s, %s
                    FROM cs256_m05_movievault.movies''',
                    (*[values[field] for field in REQUEST_FIELDS],
                     'Added through a community movie request. Synopsis not yet provided.'))
            conn.execute('''UPDATE cs256_m05_movievault.movie_requests
                SET status=%s, reviewed_at=CURRENT_TIMESTAMP, revision=revision+1
                WHERE request_id=%s''',
                ('Approved' if action == 'approve' else 'Declined', request_id))

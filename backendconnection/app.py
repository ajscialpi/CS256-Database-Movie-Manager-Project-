"""MovieVault search and validated PostgreSQL CRUD workflows."""

import os
import secrets
import hmac
from datetime import date
from pathlib import Path

import psycopg
from flask import (
    Flask, abort, flash, redirect, render_template, request, send_from_directory,
    url_for, session,
)
from psycopg.errors import ForeignKeyViolation, UniqueViolation

from repository_postgres import (
    MovieNotFound, StaleMovie, create_movie, delete_movie, get_movie,
    get_movie_review_report, movie_version, search_movies, update_movie,
    update_movie_genres,
    catalog_movies, pending_requests, get_request, submit_movie_request,
    review_movie_request, RequestConflict,
)
from validation import (BULK_GENRES, FIELDS, validate_movie, REQUEST_FIELDS,
                        CONTENT_RATINGS, validate_movie_request)

# Support both backendconnection/app.py locally and app.py on King's.
APP_DIR = Path(__file__).resolve().parent
TEMPLATE_DIR = APP_DIR / 'templates'
if not TEMPLATE_DIR.is_dir():
    TEMPLATE_DIR = APP_DIR.parent / 'templates'
PROJECT_DIR = TEMPLATE_DIR.parent

app = Flask(
    __name__,
    template_folder=str(TEMPLATE_DIR),
    static_folder=str(TEMPLATE_DIR),
    static_url_path='/templates',
)

app.config['SECRET_KEY'] = os.getenv(
    'PROJECT_SECRET_KEY', secrets.token_hex(32)
)
app.config.update(ADMIN_ACCESS_KEY=os.getenv('MOVIEVAULT_ADMIN_KEY', ''),
                  SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax',
                  MAX_CONTENT_LENGTH=64 * 1024)


def csrf_token():
    if 'csrf_token' not in session:
        session['csrf_token'] = secrets.token_urlsafe(32)
    return session['csrf_token']


app.jinja_env.globals['csrf_token'] = csrf_token


@app.before_request
def protect_admin_and_forms():
    admin_endpoints = {'home', 'bulk_movie_genres', 'movie_review_report',
                      'add_movie', 'movie_detail', 'edit_movie', 'confirm_delete_movie',
                      'admin_requests', 'edit_request', 'decide_request'}
    if request.endpoint in admin_endpoints and not session.get('is_admin'):
        if request.method == 'POST':
            return render_template('workflow_error.html', message='Administrator access is required.'), 403
        return redirect(url_for('admin_login', next=request.path))
    if request.method == 'POST':
        supplied = request.form.get('csrf_token', '')
        expected = session.get('csrf_token', '')
        if not expected or not hmac.compare_digest(supplied.encode(), expected.encode()):
            return render_template('workflow_error.html', message='This form expired. Reload the page and try again.'), 400


@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    message = ''
    status = 200
    configured = bool(app.config['ADMIN_ACCESS_KEY'])
    if request.method == 'POST':
        supplied = request.form.get('access_key', '')
        if configured and hmac.compare_digest(supplied.encode(), app.config['ADMIN_ACCESS_KEY'].encode()):
            session.clear()
            session['is_admin'] = True
            destination = request.args.get('next', '/')
            if destination not in ('/', '/admin/requests', '/movies/new', '/reports/movie-reviews'):
                destination = '/'
            return redirect(destination, code=303)
        message = 'The administrator access key is incorrect.' if configured else 'Administrator access has not been configured on this server.'
        status = 403
    return render_template('admin_login.html', message=message, configured=configured), status


@app.post('/admin/logout')
def admin_logout():
    session.clear()
    return redirect(url_for('user_page', filename='index.html'), code=303)


@app.route('/html/<filename>', methods=['GET', 'POST'])
def user_page(filename):
    if filename == 'movie.html':
        if request.method != 'GET':
            abort(405)
        query = request.args.get('q', '').strip()
        try:
            rows = catalog_movies(query)
        except (psycopg.Error, KeyError):
            return render_template('catalog.html', rows=[], query=query,
                                   message='The catalog is temporarily unavailable. Please try again later.'), 503
        return render_template('catalog.html', rows=rows, query=query, message='')
    if filename == 'forum.html':
        return movie_request_form()
    if request.method != 'GET':
        abort(405)
    return send_from_directory(PROJECT_DIR / 'html', filename)


def _render_request_form(values, errors, message='', status=200, movie_request=None):
    return render_template('request_form.html', values=values, errors=errors,
                           message=message, movie_request=movie_request,
                           genres=BULK_GENRES, ratings=CONTENT_RATINGS,
                           max_year=date.today().year + 1), status


def movie_request_form():
    values = dict.fromkeys(REQUEST_FIELDS, '')
    errors, message, status = {}, '', 200
    if request.method == 'POST':
        values, errors = validate_movie_request(request.form)
        if errors:
            status = 400
        else:
            try:
                submit_movie_request(values)
            except RequestConflict as error:
                message, status = str(error), 409
            except UniqueViolation:
                message, status = 'A pending request already exists for this movie and release year.', 409
            except (psycopg.Error, KeyError):
                message, status = 'The database could not confirm your submission. Check with the administrator before retrying.', 503
            else:
                flash('Thank you for your submission! Your movie request has been successfully submitted and is awaiting administrator approval.', 'success')
                return redirect(url_for('user_page', filename='forum.html'), code=303)
    return _render_request_form(values, errors, message, status)


@app.get('/admin/requests')
def admin_requests():
    try:
        rows = pending_requests()
    except (psycopg.Error, KeyError):
        return render_template('requests.html', rows=[], message='The request queue is temporarily unavailable. Please try again later.'), 503
    return render_template('requests.html', rows=rows, message='')


def _request_or_404(request_id):
    if request_id > 2147483647:
        abort(404)
    movie_request = get_request(request_id)
    if movie_request is None:
        abort(404)
    return movie_request


@app.route('/admin/requests/<int:request_id>/edit', methods=['GET', 'POST'])
def edit_request(request_id):
    try:
        movie_request = _request_or_404(request_id)
    except (psycopg.Error, KeyError):
        return render_template('workflow_error.html', message='The request is temporarily unavailable.'), 503
    if movie_request['status'] != 'Pending':
        return render_template('workflow_error.html', message='This request has already been reviewed.'), 409
    values, errors, message, status = movie_request.copy(), {}, '', 200
    if request.method == 'POST':
        values, errors = validate_movie_request(request.form)
        # Preserve the submitted version on errors; never silently refresh a stale form.
        movie_request['revision'] = request.form.get('revision', '')
        if errors:
            status = 400
        else:
            try:
                review_movie_request(request_id, movie_request['revision'], 'edit', values)
            except MovieNotFound:
                abort(404)
            except RequestConflict as error:
                message, status = str(error), 409
            except (psycopg.Error, KeyError):
                message, status = 'The database could not confirm these changes. Refresh the queue before retrying.', 503
            else:
                flash('Changes saved. The movie request is still Pending.', 'success')
                return redirect(url_for('admin_requests'), code=303)
    return _render_request_form(values, errors, message, status, movie_request)


@app.post('/admin/requests/<int:request_id>/<action>')
def decide_request(request_id, action):
    if action not in ('approve', 'decline') or request_id > 2147483647:
        abort(404)
    if action == 'decline' and request.form.get('confirm') != 'yes':
        return render_template('workflow_error.html', message='Confirm the decline before continuing.'), 400
    try:
        review_movie_request(request_id, request.form.get('revision', ''), action)
    except MovieNotFound:
        abort(404)
    except RequestConflict as error:
        return render_template('workflow_error.html', message=str(error)), 409
    except (psycopg.Error, KeyError):
        return render_template('workflow_error.html', message='The database could not confirm this action. Refresh the queue and catalog before retrying.'), 503
    flash('Movie request approved successfully. The movie has been added to the MovieVault catalog.'
          if action == 'approve' else 'Movie request declined. It has been retained for reference.', 'success')
    return redirect(url_for('admin_requests'), code=303)


@app.get('/css/<filename>')
def user_stylesheet(filename):
    return send_from_directory(PROJECT_DIR / 'css', filename)


@app.get('/js/<filename>')
def user_script(filename):
    return send_from_directory(PROJECT_DIR / 'js', filename)


@app.get('/navigation-config')
def navigation_config():
    return {'application': 'movievault', 'admin_url': url_for('home')}


@app.get('/')
def home():
    query = request.args.get('q', '').strip()

    return _render_home(query)


def _render_home(query, message='', status=200):
    try:
        display_rows = search_movies(query)
    except (psycopg.Error, KeyError):
        display_rows = []
        message = (message + ' The movie list is temporarily unavailable. Please try again later.').strip()
        status = 503
    return render_template(
        'index.html', rows=display_rows, query=query,
        genres=BULK_GENRES, message=message,
    ), status


@app.post('/movies/genres')
def bulk_movie_genres():
    query = request.form.get('q', '').strip()
    versions = {
        key.removeprefix('version_'): value
        for key, value in request.form.items() if key.startswith('version_')
    }
    try:
        count = update_movie_genres(
            request.form.getlist('movie_ids'), request.form.get('genre', ''), versions,
        )
    except ValueError as error:
        message = str(error) + ' No genre changes were saved.'
        status = 400
    except MovieNotFound:
        message = ('A selected movie no longer exists. The transaction was rolled back; '
                   'no genre changes were saved. Review the current list and select again.')
        status = 409
    except StaleMovie:
        message = ('A selected movie changed after you opened the list. The transaction '
                   'was rolled back; no genre changes were saved. Review the current list and select again.')
        status = 409
    except (psycopg.IntegrityError, psycopg.DataError, RuntimeError):
        message = ('The selected movies could not all be updated. The transaction was '
                   'rolled back; no genre changes were saved. Review the current list and select again.')
        status = 409
    except (psycopg.Error, KeyError):
        # A lost connection during COMMIT can make its outcome uncertain.
        # Do not expose database details or claim a rollback we cannot confirm.
        message = ('The database could not confirm this update. Refresh and check the '
                   'selected movies before trying again.')
        status = 503
    else:
        flash(f'Updated the genre for all {count} selected movies.')
        return redirect(url_for('home', q=query) if query else url_for('home'), code=303)
    # Errors reach here only after the transaction and connection have exited.
    return _render_home(query, message, status)


@app.get('/reports/movie-reviews')
def movie_review_report():
    try:
        rows = get_movie_review_report()
    except (psycopg.Error, KeyError, OSError):
        # Do not expose connection settings or database exception messages.
        app.logger.warning('Movie review report unavailable.')
        return render_template(
            'movie_review_report.html', rows=[],
            error='The movie review report is temporarily unavailable. Please try again later.',
        ), 503
    return render_template('movie_review_report.html', rows=rows, error='')


@app.route('/movies/new', methods=['GET', 'POST'])
def add_movie():
    values = {field: '' for field in FIELDS}
    errors = {}

    if request.method == 'POST':
        values, errors = validate_movie(request.form)
        if not errors:
            try:
                movie_id = create_movie(values)
            except UniqueViolation:
                errors['movie_id'] = (
                    'That movie ID already exists. Choose another ID.'
                )
            else:
                # Post/Redirect/Get: refreshing the detail page only reads.
                return redirect(
                    url_for('movie_detail', movie_id=movie_id), code=303
                )

    return render_template(
        'add_movie.html', fields=FIELDS, values=values, errors=errors
    ), (400 if errors else 200)


@app.get('/movies/<int:movie_id>')
def movie_detail(movie_id):
    return render_template('movie_detail.html', movie=_movie_or_404(movie_id))


def _movie_or_404(movie_id):
    # PostgreSQL integer keys cannot exceed this range.
    if movie_id > 2147483647:
        abort(404)
    movie = get_movie(movie_id)
    if movie is None:
        abort(404)
    return movie


@app.route('/movies/<int:movie_id>/edit', methods=['GET', 'POST'])
def edit_movie(movie_id):
    movie = _movie_or_404(movie_id)
    values = movie.copy()
    errors = {}
    message = ''
    status = 200
    version = movie_version(movie)

    if request.method == 'POST':
        # The URL chooses the movie. Ignore any submitted replacement ID.
        values, errors = validate_movie({**request.form, 'movie_id': str(movie_id)})
        version = request.form.get('version', '')
        if errors:
            status = 400
        else:
            try:
                update_movie(movie_id, values, version)
            except MovieNotFound:
                abort(404)
            except StaleMovie:
                status = 409
                message = ('This movie changed after you opened the form. '
                           'Your changes were not saved. Open the latest movie before editing again.')
            except (psycopg.IntegrityError, psycopg.DataError):
                status = 400
                message = 'These values could not be saved. Check the movie details.'
            else:
                return redirect(url_for('movie_detail', movie_id=movie_id), code=303)

    return render_template(
        'edit_movie.html', movie=movie, fields=FIELDS[1:], values=values,
        errors=errors, version=version, message=message,
    ), status


@app.route('/movies/<int:movie_id>/delete', methods=['GET', 'POST'])
def confirm_delete_movie(movie_id):
    movie = _movie_or_404(movie_id)
    version = movie_version(movie)
    message = ''
    status = 200

    if request.method == 'POST':
        version = request.form.get('version', '')
        if request.form.get('confirm') != 'yes':
            message = 'Please confirm deletion using the Delete movie button.'
            status = 400
        else:
            try:
                delete_movie(movie_id, version)
            except MovieNotFound:
                abort(404)
            except StaleMovie:
                status = 409
                message = ('This movie changed after you opened the confirmation. '
                           'Nothing was deleted. Open the latest movie before trying again.')
            except ForeignKeyViolation:
                status = 409
                message = 'This movie has related records, such as reviews, and cannot be deleted.'
            else:
                return redirect(url_for('home'), code=303)

    return render_template(
        'delete_movie.html', movie=movie, version=version, message=message,
    ), status


if __name__ == '__main__':
    app.run(
        host='127.0.0.1',
        port=5001,
        debug=True
    )

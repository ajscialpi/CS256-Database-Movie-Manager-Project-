"""Real PostgreSQL workflow checks in an isolated disposable schema.

Uses DATABASE_DSN pointing to the existing sample database. Copies its tables;
never writes to sample tables. --serve keeps the isolated app on port 5114 for
browser checks; Ctrl+C removes only the generated test schema.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date
import os
from pathlib import Path
import secrets
import sys
from threading import Barrier
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / 'backendconnection' if (root / 'backendconnection').exists() else root))
import psycopg
from psycopg import sql
from psycopg.rows import dict_row
import app as web
import repository_postgres as repo

REAL_CONNECT = psycopg.connect
SCHEMA = 'movievault_request_test_' + secrets.token_hex(6)
BASE = 'cs256_m05_movievault'
VALID = dict(title='Request Verification Movie',genre='Drama',release_year=str(date.today().year),
             director="Chloé O'Brien",content_rating='PG-13')


class IsolatedConnection:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, statement, params=None):
        return self.connection.execute(statement.replace(BASE, SCHEMA), params)

    def transaction(self):
        return self.connection.transaction()


@contextmanager
def connect(*args, **kwargs):
    with REAL_CONNECT(*args, **kwargs) as connection:
        yield IsolatedConnection(connection)


def snapshot():
    with REAL_CONNECT(os.environ['DATABASE_DSN']) as connection:
        return [connection.execute(sql.SQL('SELECT * FROM {}.{} ORDER BY 1').format(
            sql.Identifier(BASE),sql.Identifier(table))).fetchall()
            for table in ('movies','reviews','movie_requests')]


def run_checks():
    web.app.config.update(TESTING=True, ADMIN_ACCESS_KEY='isolated-test-admin')
    user, admin = web.app.test_client(), web.app.test_client()

    def post(client, path, data=None):
        client.get('/html/forum.html')
        with client.session_transaction() as session: token=session['csrf_token']
        return client.post(path,data={**(data or {}),'csrf_token':token})

    assert user.get('/html/movie.html').status_code == 200
    assert post(user,'/admin/requests/1/approve').status_code == 403
    assert user.post('/html/forum.html',data=VALID).status_code == 400
    assert post(admin,'/admin/login',{'access_key':'isolated-test-admin'}).status_code == 303
    for field,value in [('release_year','Hello'),('title',' '),('director',' '),
                        ('genre','Invalid'),('content_rating','Invalid'),
                        ('release_year','2026.5'),('release_year','1887'),
                        ('release_year',str(date.today().year+2))]:
        assert post(user,'/html/forum.html',dict(VALID,**{field:value})).status_code == 400
    assert post(user,'/html/forum.html',VALID).status_code == 303
    assert 'notice success' in user.get('/html/forum.html').text
    assert VALID['title'] not in user.get('/html/movie.html').text
    assert VALID['title'] in admin.get('/admin/requests').text
    queued=next(row for row in repo.pending_requests() if row['title']==VALID['title'])
    request_id=queued['request_id']
    assert post(user,'/html/forum.html',VALID).status_code == 409
    edited=dict(VALID,title=VALID['title']+' Edited',revision='1')
    assert post(admin,f'/admin/requests/{request_id}/edit',edited).status_code == 303
    assert repo.get_request(request_id)['status']=='Pending'
    assert repo.get_request(request_id)['revision']==2
    assert post(admin,f'/admin/requests/{request_id}/approve',{'revision':'1'}).status_code==409
    assert post(admin,f'/admin/requests/{request_id}/approve',{'revision':'2'}).status_code==303
    assert repo.get_request(request_id)['status']=='Approved'
    assert repo.get_request(request_id)['reviewed_at'] is not None
    assert edited['title'] in user.get('/html/movie.html').text
    assert edited['title'] not in admin.get('/admin/requests').text
    assert post(admin,f'/admin/requests/{request_id}/approve',{'revision':'2'}).status_code==409
    assert post(user,'/html/forum.html',edited).status_code==409

    declined=dict(VALID,title='Declined verification movie')
    declined_id=repo.submit_movie_request(declined)
    assert post(admin,f'/admin/requests/{declined_id}/decline',{'revision':'1'}).status_code==400
    assert post(admin,f'/admin/requests/{declined_id}/decline',{'revision':'1','confirm':'yes'}).status_code==303
    assert repo.get_request(declined_id)['status']=='Declined'
    assert declined['title'] not in user.get('/html/movie.html').text

    rollback=dict(VALID,title='Rollback verification movie')
    rollback_id=repo.submit_movie_request(rollback)
    original_execute=IsolatedConnection.execute
    def fail_after_insert(self,statement,params=None):
        if 'SET status=%s' in statement:
            raise psycopg.IntegrityError('Injected status update failure')
        return original_execute(self,statement,params)
    with patch.object(IsolatedConnection,'execute',fail_after_insert):
        assert post(admin,f'/admin/requests/{rollback_id}/approve',{'revision':'1'}).status_code==503
    assert repo.get_request(rollback_id)['status']=='Pending'
    assert not repo.catalog_movies(rollback['title'])

    concurrent=dict(VALID,title='Concurrent approval verification movie')
    concurrent_id=repo.submit_movie_request(concurrent)
    barrier=Barrier(2)
    def approve(_):
        barrier.wait(timeout=10)
        try:
            repo.review_movie_request(concurrent_id,'1','approve')
            return 'approved'
        except repo.RequestConflict:
            return 'conflict'
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(approve,range(2)))==['approved','conflict']
    assert len(repo.catalog_movies(concurrent['title']))==1

    barrier=Barrier(2)
    def submit(_):
        barrier.wait(timeout=10)
        try:
            repo.submit_movie_request(dict(VALID,title='Concurrent submission verification movie'))
            return 'saved'
        except repo.RequestConflict:
            return 'conflict'
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(submit,range(2)))==['conflict','saved']
    print('PASS: database-backed submit/edit/approve/decline, validation, PRG, access/CSRF, duplicates, stale versions, atomic rollback, simultaneous approvals and submissions.',flush=True)


def main():
    before=snapshot()
    try:
        with REAL_CONNECT(os.environ['DATABASE_DSN']) as connection:
            connection.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(SCHEMA)))
            for table in ('movies','reviews','movie_requests'):
                connection.execute(sql.SQL('CREATE TABLE {}.{} (LIKE {}.{} INCLUDING ALL)').format(
                    sql.Identifier(SCHEMA),sql.Identifier(table),sql.Identifier(BASE),sql.Identifier(table)))
                if table != 'movie_requests':
                    connection.execute(sql.SQL('INSERT INTO {}.{} SELECT * FROM {}.{}').format(
                        sql.Identifier(SCHEMA),sql.Identifier(table),sql.Identifier(BASE),sql.Identifier(table)))
        with patch.object(repo.psycopg,'connect',connect):
            run_checks()
            if '--serve' in sys.argv:
                web.app.config['TESTING']=False
                print('Isolated browser test key: isolated-test-admin (test schema only)',flush=True)
                web.app.run(host='127.0.0.1',port=5114,use_reloader=False,debug=False)
    finally:
        # Only the unique schema created above is eligible for cleanup.
        assert SCHEMA.startswith('movievault_request_test_') and SCHEMA != BASE
        with REAL_CONNECT(os.environ['DATABASE_DSN']) as connection:
            connection.execute(sql.SQL('DROP SCHEMA IF EXISTS {} CASCADE').format(sql.Identifier(SCHEMA)))
        assert snapshot()==before, 'Sample data changed during verification; inspect concurrent activity.'
        print('PASS: original sample tables unchanged; isolated test schema removed.',flush=True)


if __name__=='__main__': main()

"""Request validation, routes, session access, and atomic repository behavior."""
from datetime import date, datetime, timezone
from pathlib import Path
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backendconnection'))
import app as web
import repository_postgres as repo
from validation import validate_movie_request

VALID = dict(title="O'Brien's Movie: 2", genre='Drama', release_year='2026',
             director='Chloé Zhao-Smith', content_rating='PG-13')
ROW = dict(VALID, request_id=1, revision=1, status='Pending',
           submitted_at=datetime.now(timezone.utc), reviewed_at=None)


class RequestTests(unittest.TestCase):
    def setUp(self):
        self.client = web.app.test_client()
        self.config = patch.dict(web.app.config, TESTING=True, ADMIN_ACCESS_KEY='test-admin')
        self.config.start()
        self.addCleanup(self.config.stop)
        self.client.get('/html/forum.html')
        with self.client.session_transaction() as session:
            self.token = session['csrf_token']

    def post(self, path, data=None):
        return self.client.post(path, data={**(data or {}), 'csrf_token': self.token})

    def login(self):
        response = self.post('/admin/login', {'access_key': 'test-admin'})
        self.assertEqual(response.status_code, 303)
        with self.client.session_transaction() as session:
            session['csrf_token'] = self.token

    def test_invalid_fields(self):
        for field, value in [('title',' '),('title','x'*151),('director',''),
                             ('director','x'*101),('release_year','Hello'),
                             ('release_year','2026.0'),('release_year','-1'),
                             ('release_year','1887'),('release_year',str(date.today().year+2)),
                             ('genre','Unsupported'),('content_rating','X')]:
            with self.subTest(field=field, value=value), patch.object(web,'submit_movie_request') as save:
                response = self.post('/html/forum.html', dict(VALID, **{field:value}))
                self.assertEqual(response.status_code, 400)
                save.assert_not_called()
                self.assertIn(f'id="{field}-error"', response.text)
        self.assertEqual(self.post('/html/forum.html', {}).status_code, 400)

    def test_legitimate_punctuation_and_year_boundaries(self):
        for year in (1888,date.today().year+1):
            values, errors = validate_movie_request(dict(VALID,release_year=str(year)))
            self.assertEqual(errors,{})
            self.assertEqual(values['title'],VALID['title'])

    @patch.object(web,'submit_movie_request', return_value=1)
    def test_submission_prg_success_clear_and_refresh(self, save):
        response = self.post('/html/forum.html', VALID)
        self.assertEqual(response.status_code,303)
        response = self.client.get(response.location)
        self.assertIn('notice success',response.text)
        self.assertIn('Thank you for your submission!',response.text)
        self.assertIn('value="" required',response.text)
        self.assertNotIn('Thank you for your submission!',self.client.get('/html/forum.html').text)
        save.assert_called_once()

    @patch.object(web,'submit_movie_request', side_effect=repo.RequestConflict('Already pending.'))
    def test_duplicate_preserves_inputs(self, save):
        response = self.post('/html/forum.html',VALID)
        self.assertEqual(response.status_code,409)
        self.assertIn('Already pending.',response.text)
        self.assertIn('Chloé Zhao-Smith',response.text)

    def test_unauthorized_and_csrf_actions(self):
        with patch.object(web,'review_movie_request') as review:
            for action in ('edit','approve','decline'):
                self.assertEqual(self.post('/admin/requests/1/'+action,VALID).status_code,403)
            self.assertEqual(self.client.get('/admin/requests').status_code,302)
            self.assertEqual(self.post('/movies/new',VALID).status_code,403)
            review.assert_not_called()
        self.assertEqual(self.client.post('/html/forum.html',data=VALID).status_code,400)
        self.login()
        self.assertEqual(self.client.post('/admin/requests/1/approve',data={'revision':'1'}).status_code,400)
        self.assertEqual(self.client.get('/admin/requests/1/approve').status_code,405)

    def test_access_key_and_logout(self):
        self.assertEqual(self.post('/admin/login',{'access_key':'wrong'}).status_code,403)
        self.login()
        self.assertEqual(self.post('/admin/logout').status_code,303)
        self.assertEqual(self.client.get('/admin/requests').status_code,302)

    @patch.object(web,'pending_requests',return_value=[ROW])
    @patch.object(web,'get_request',return_value=ROW.copy())
    @patch.object(web,'review_movie_request')
    def test_edit_approve_decline(self, review, get, pending):
        self.login()
        self.assertIn('1 pending request',self.client.get('/admin/requests').text)
        self.assertIn('value="1"',self.client.get('/admin/requests/1/edit').text)
        response=self.post('/admin/requests/1/edit',dict(VALID,revision='1'))
        self.assertEqual(response.status_code,303)
        self.assertIn('still Pending',self.client.get(response.location).text)
        self.assertEqual(self.post('/admin/requests/1/approve',{'revision':'1'}).status_code,303)
        self.assertEqual(self.post('/admin/requests/1/decline',{'revision':'1'}).status_code,400)
        self.assertEqual(self.post('/admin/requests/1/decline',{'revision':'1','confirm':'yes'}).status_code,303)
        review.assert_called_with(1,'1','decline')

    @patch.object(web,'review_movie_request',side_effect=repo.RequestConflict('Already reviewed.'))
    def test_stale_action_is_conflict(self, review):
        self.login()
        self.assertEqual(self.post('/admin/requests/1/approve',{'revision':'1'}).status_code,409)

    @patch.object(web,'catalog_movies',return_value=[dict(VALID,title='<script>alert(1)</script>')])
    def test_catalog_columns_and_escaping(self, catalog):
        response=self.client.get('/html/movie.html?q=test')
        headings=['Movie Title','Genre','Release Year','Director','Content Rating']
        offsets=[response.text.index('>'+heading+'</th>') for heading in headings]
        self.assertEqual(offsets,sorted(offsets))
        self.assertIn('&lt;script&gt;',response.text)
        self.assertNotIn('<script>alert',response.text)
        catalog.assert_called_once_with('test')

    @patch.object(web,'submit_movie_request',side_effect=web.psycopg.OperationalError('secret-password'))
    def test_database_errors_are_safe(self, save):
        response=self.post('/html/forum.html',VALID)
        self.assertEqual(response.status_code,503)
        self.assertNotIn('secret-password',response.text)


class RequestRepositoryTests(unittest.TestCase):
    @patch.dict(os.environ, DATABASE_DSN='mock-only')
    @patch.object(repo.psycopg,'connect')
    def test_approval_insert_and_status_share_transaction(self, connect):
        conn=connect.return_value.__enter__.return_value
        def execute(sql, params=None):
            cursor=unittest.mock.MagicMock()
            cursor.fetchone.return_value=ROW if 'FOR UPDATE' in sql else None
            return cursor
        conn.execute.side_effect=execute
        repo.review_movie_request(1,'1','approve')
        statements=[call.args[0] for call in conn.execute.call_args_list]
        self.assertTrue(any('INSERT INTO cs256_m05_movievault.movies' in sql for sql in statements))
        self.assertTrue(any('SET status=%s' in sql for sql in statements))
        connect.return_value.__exit__.assert_called_once_with(None,None,None)

    @patch.dict(os.environ, DATABASE_DSN='mock-only')
    @patch.object(repo.psycopg,'connect')
    def test_failed_status_update_rolls_back_insert(self,connect):
        conn=connect.return_value.__enter__.return_value
        def execute(sql,params=None):
            if 'SET status=%s' in sql: raise web.psycopg.IntegrityError('forced')
            cursor=unittest.mock.MagicMock()
            cursor.fetchone.return_value=ROW if 'FOR UPDATE' in sql else None
            return cursor
        conn.execute.side_effect=execute
        with self.assertRaises(web.psycopg.IntegrityError): repo.review_movie_request(1,'1','approve')
        self.assertIs(connect.return_value.__exit__.call_args.args[0],web.psycopg.IntegrityError)


if __name__ == '__main__': unittest.main()

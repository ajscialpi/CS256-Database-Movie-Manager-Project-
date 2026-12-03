"""Check navigation between the static client site and Flask movie manager."""
from html.parser import HTMLParser
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.parse import urljoin, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backendconnection'))

import app as web
from client_helpers import admin_client


class PageLinks(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.links = []
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag in ('a', 'link') and 'href' in attributes:
            self.links.append(attributes['href'])
        if tag == 'script' and 'src' in attributes:
            self.links.append(attributes['src'])


class SiteNavigationTests(unittest.TestCase):
    def setUp(self):
        self.client = admin_client(web.app)
        self.catalog_patch = patch.object(web, 'catalog_movies', return_value=[])
        self.queue_patch = patch.object(web, 'pending_requests', return_value=[])
        self.catalog_patch.start()
        self.queue_patch.start()
        self.addCleanup(self.catalog_patch.stop)
        self.addCleanup(self.queue_patch.stop)

    @patch.object(web, 'search_movies', return_value=[])
    def test_every_client_page_links_to_admin_and_loads_local_assets(self, search):
        for name in ('index', 'movie', 'forum', 'submit-review', 'blog'):
            path = f'/html/{name}.html'
            with self.subTest(page=path), self.client.get(path) as response:
                self.assertEqual(response.status_code, 200)
                self.assertIn('>Admin</a>', response.text)
                for href in PageLinks(response.text).links:
                    if href.startswith('#') or urlsplit(href).scheme:
                        continue
                    with self.client.get(urljoin(path, href)) as target:
                        self.assertEqual(target.status_code, 200, href)

    def test_flask_provides_its_admin_destination_without_a_database(self):
        with patch.object(web, 'search_movies') as search:
            response = self.client.get('/navigation-config')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json, {'application': 'movievault', 'admin_url': '/'})
            search.assert_not_called()

    @patch.object(web, 'get_movie_review_report', return_value=[])
    @patch.object(web, 'search_movies', return_value=[])
    @patch.object(web, 'get_movie')
    def test_every_admin_page_links_back_to_user_site(self, get, search, report):
        get.return_value = {
            'movie_id': 1, 'title': 'Example Movie', 'genre': 'Drama',
            'release_year': 2026, 'director': 'Example Director',
            'content_rating': 'PG', 'synopsis': 'An example movie used for navigation checks.',
        }
        for path in ('/', '/movies/new', '/movies/1', '/movies/1/edit',
                     '/movies/1/delete', '/reports/movie-reviews'):
            with self.subTest(page=path), self.client.get(path) as response:
                self.assertEqual(response.status_code, 200)
                self.assertIn('href="/html/index.html">User</a>', response.text)
                self.assertIn('>ADMIN</span>', response.text)
        with self.client.get('/html/index.html') as response:
            self.assertEqual(response.status_code, 200)

    def test_static_routes_do_not_serve_files_outside_their_directories(self):
        for path in ('/html/missing.html', '/css/missing.css',
                     '/html/../README.md', '/css/%2e%2e%2fbackendconnection/app.py',
                     '/js/%2e%2e%2fbackendconnection/app.py', '/js/missing.js'):
            with self.subTest(path=path), self.client.get(path) as response:
                self.assertEqual(response.status_code, 404)

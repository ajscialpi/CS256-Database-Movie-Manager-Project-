"""Authenticated clients for legacy CRUD tests, with real CSRF session tokens."""
from flask.testing import FlaskClient


class AdminClient(FlaskClient):
    def post(self, *args, **kwargs):
        with self.session_transaction() as session:
            token = session['csrf_token']
        data = kwargs.get('data', {}).copy()
        data['csrf_token'] = token
        kwargs['data'] = data
        return super().post(*args, **kwargs)


def admin_client(app):
    client = AdminClient(app, app.response_class)
    with client.session_transaction() as session:
        session['is_admin'] = True
        session['csrf_token'] = 'test-csrf-token'
    return client

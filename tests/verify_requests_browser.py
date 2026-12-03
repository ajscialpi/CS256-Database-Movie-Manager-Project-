"""Chrome checks against verify_requests_postgres.py --serve via port 55114.

Creates only records in that disposable test schema. Screenshots go to state/.
Never point this test at the normal deployment.
"""
from datetime import date
from pathlib import Path
import secrets
from playwright.sync_api import sync_playwright

BASE='http://127.0.0.1:55114'
OUTPUT=Path(__file__).resolve().parents[1]/'state'


def main():
    OUTPUT.mkdir(exist_ok=True)
    title='Presentation Check '+secrets.token_hex(4)
    with sync_playwright() as playwright:
        browser=playwright.chromium.launch(channel='chrome',headless=True)
        user=browser.new_context(viewport={'width':1440,'height':1000})
        admin=browser.new_context(viewport={'width':1440,'height':1000})
        page=user.new_page()
        dashboard=admin.new_page()
        errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        dashboard.on('pageerror',lambda error:errors.append(str(error)))

        def fill_request(movie_title):
            page.locator('#title').fill(movie_title)
            page.locator('#genre').select_option('Drama')
            page.locator('#release_year').fill(str(date.today().year))
            page.locator('#director').fill("Chloé O'Brien")
            page.locator('#content_rating').select_option('PG-13')

        assert page.goto(BASE+'/html/movie.html').status==200
        assert page.locator('thead th').all_text_contents()==['Movie Title','Genre','Release Year','Director','Content Rating']
        page.goto(BASE+'/html/forum.html')
        fill_request('   ')
        page.get_by_role('button',name='Submit Movie Request').click()
        assert page.locator('#title-error').inner_text()
        assert page.url.endswith('/html/forum.html')
        fill_request(title)
        page.locator('#release_year').fill('2026.5')
        page.locator('#director').focus()
        assert 'whole year' in page.locator('#release_year-error').inner_text()
        page.locator('#release_year').evaluate("el => { el.value='Hello'; el.dispatchEvent(new Event('input')); }")
        assert page.locator('#release_year').input_value()==''
        assert page.locator('#release_year-error').inner_text()
        page.locator('#release_year').fill(str(date.today().year))
        page.get_by_role('button',name='Submit Movie Request').click()
        page.wait_for_load_state('networkidle')
        assert page.locator('.notice.success').is_visible()
        assert page.locator('#title').input_value()==''
        page.screenshot(path=str(OUTPUT/'requests-submitted.png'),full_page=True)
        page.reload()
        assert page.locator('.notice.success').count()==0
        page.goto(BASE+'/html/movie.html?q='+title)
        assert page.locator('tbody tr').count()==1
        assert 'No movies match' in page.locator('tbody').inner_text()

        dashboard.goto(BASE+'/admin/requests')
        dashboard.locator('#access_key').fill('isolated-test-admin')
        dashboard.get_by_role('button',name='Enter Admin').click()
        dashboard.wait_for_url(BASE+'/admin/requests')
        row=dashboard.locator('tbody tr').filter(has_text=title)
        row.get_by_role('link',name='Edit',exact=True).click()
        dashboard.locator('#title').fill(title+' Revised')
        dashboard.get_by_role('button',name='Save Changes').click()
        dashboard.wait_for_url(BASE+'/admin/requests')
        row=dashboard.locator('tbody tr').filter(has_text=title+' Revised')
        assert 'Pending' in row.inner_text()
        dashboard.screenshot(path=str(OUTPUT/'requests-queue.png'),full_page=True)
        row.get_by_role('button',name='Approve',exact=True).click()
        dashboard.wait_for_load_state('networkidle')
        assert 'added to the MovieVault catalog' in dashboard.locator('.notice.success').inner_text()
        assert dashboard.locator('tbody tr').filter(has_text=title).count()==0
        page.reload()
        assert title+' Revised' in page.locator('tbody').inner_text()
        page.goto(BASE+'/html/movie.html')
        page.screenshot(path=str(OUTPUT/'requests-catalog.png'),full_page=True)

        page.goto(BASE+'/html/forum.html')
        fill_request(title+' Decline')
        page.get_by_role('button',name='Submit Movie Request').click()
        page.wait_for_load_state('networkidle')
        dashboard.reload()
        row=dashboard.locator('tbody tr').filter(has_text=title+' Decline')
        row.locator('summary').click()
        assert row.get_by_role('button',name='Confirm Decline').is_visible()
        row.get_by_role('button',name='Confirm Decline').click()
        dashboard.wait_for_load_state('networkidle')
        assert 'declined' in dashboard.locator('.notice.success').inner_text()
        page.goto(BASE+'/html/movie.html?q='+title+' Decline')
        assert 'No movies match' in page.locator('tbody').inner_text()

        for target in ('/html/movie.html','/html/forum.html'):
            page.set_viewport_size({'width':390,'height':844})
            page.goto(BASE+target)
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            page.screenshot(path=str(OUTPUT/('requests-mobile-'+target.split('/')[-1]+'.png')),full_page=True)
        dashboard.set_viewport_size({'width':390,'height':844})
        dashboard.reload()
        assert dashboard.evaluate('document.documentElement.scrollWidth <= innerWidth')
        dashboard.screenshot(path=str(OUTPUT/'requests-mobile-admin.png'),full_page=True)
        assert not errors,errors
        browser.close()
    print('PASS: Chrome user/admin workflow, field feedback, PRG, edit/approve/confirmed decline, public catalog, 390px layouts, and no JavaScript errors.')


if __name__=='__main__':main()

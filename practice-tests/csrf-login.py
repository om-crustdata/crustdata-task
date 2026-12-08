import httpx
from parsel import Selector

BASE_URL = 'https://quotes.toscrape.com/'

with httpx.Client(base_url=BASE_URL, follow_redirects=True) as s:
    # print(s.get('/login').text)
    csrf_token = Selector(s.get('/login').text).css('input[name="csrf_token"]').attrib['value']

    log_data = s.post('/login', data={"csrf_token": csrf_token, "username": "om", "password": "hello"})
    assert "Logout" in log_data.text

    data, page = [], 1
    while(True):
        dat = s.get(f"/page/{page}")
        if "No quotes found!" in dat.text: break
        data.append(data.)
        page += 1

    print(csrf_token)

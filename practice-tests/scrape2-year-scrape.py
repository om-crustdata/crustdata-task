import httpx
import json
import time
import threading
from concurrent.futures import ThreadPoolExecutor

cookies = {
    '_gcl_au': '1.1.74387791.1796609404',
    '_ga': 'GA1.2.1938045218.1796609404',
    '_gid': 'GA1.2.1418378147.1796609404',
    '_fbp': 'fb.1.1796609404751.964808100876032777',
    '_gat': '1',
    '_ga_09N5RQCFG4': 'GS2.2.s1796648739$o2$g0$t1796648739$j60$l0$h0',
}

headers = {
    'accept': '*/*',
    'accept-language': 'en-GB,en-US;q=0.9,en;q=0.8',
    'cache-control': 'no-cache',
    'pragma': 'no-cache',
    'priority': 'u=1, i',
    'referer': 'https://www.scrapethissite.com/pages/ajax-javascript/',
    'sec-ch-ua': '"Chromium";v="158", "Not.A/Brand";v="24", "Google Chrome";v="158"',
    'sec-ch-ua-mobile': '?0',
    'sec-ch-ua-platform': '"macOS"',
    'sec-fetch-dest': 'empty',
    'sec-fetch-mode': 'cors',
    'sec-fetch-site': 'same-origin',
    'user-agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36',
    'x-requested-with': 'XMLHttpRequest',
    # 'cookie': '_gcl_au=1.1.74387791.1796609404; _ga=GA1.2.1938045218.1796609404; _gid=GA1.2.1418378147.1796609404; _fbp=fb.1.1796609404751.964808100876032777; _gat=1; _ga_09N5RQCFG4=GS2.2.s1796648739$o2$g0$t1796648739$j60$l0$h0',
}

year = 2010
while True:
    if year == 2050: break
    params = {
        'ajax': 'true',
        'year': str(year),
    }
    response = httpx.get('https://www.scrapethissite.com/pages/ajax-javascript/', params=params, cookies=cookies, headers=headers)
    time.sleep(0.1)
    if len(response.json()) == 0: break
    year += 1
    print(json.dumps(response.json(), indent=4))

print(year-1)

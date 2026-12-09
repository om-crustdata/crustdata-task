import requests

cookies = {
    'member_session': 'FuSvRwAT4y9Sn-LWwBFQnUl6eKAN51J68f7KgoUQ3YU',
}

headers = {
    'accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/jxl,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7',
    'accept-language': 'en-GB,en-US;q=0.9,en;q=0.8',
    'cache-control': 'no-cache',
    'pragma': 'no-cache',
    'priority': 'u=0, i',
    'referer': 'https://a-zh4d5i6q.reverse-arena.org/members/catalog',
    'sec-ch-ua': '"Chromium";v="158", "Not.A/Brand";v="24", "Google Chrome";v="158"',
    'sec-ch-ua-mobile': '?0',
    'sec-ch-ua-platform': '"macOS"',
    'sec-fetch-dest': 'document',
    'sec-fetch-mode': 'navigate',
    'sec-fetch-site': 'same-origin',
    'sec-fetch-user': '?1',
    'upgrade-insecure-requests': '1',
    'user-agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36',
    # 'cookie': 'member_session=FuSvRwAT4y9Sn-LWwBFQnUl6eKAN51J68f7KgoUQ3YU',
}

params = {
    'page': '2',
}

response = requests.get('https://a-zh4d5i6q.reverse-arena.org/members/catalog', params=params, cookies=cookies, headers=headers)
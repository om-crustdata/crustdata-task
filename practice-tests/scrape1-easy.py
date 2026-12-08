import httpx
import json
import time

headers = {
    'accept': '*/*',
    'accept-language': 'en-GB,en-US;q=0.9,en;q=0.8',
    'cache-control': 'no-cache',
    'pragma': 'no-cache',
    'priority': 'u=1, i',
    'referer': 'https://quotes.toscrape.com/scroll',
    'sec-ch-ua': '"Chromium";v="158", "Not.A/Brand";v="24", "Google Chrome";v="158"',
    'sec-ch-ua-mobile': '?0',
    'sec-ch-ua-platform': '"macOS"',
    'sec-fetch-dest': 'empty',
    'sec-fetch-mode': 'cors',
    'sec-fetch-site': 'same-origin',
    'user-agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36',
    'x-requested-with': 'XMLHttpRequest',
}


flag = True
pg = 1
quotes = 0
while(flag):
    time.sleep(0.1)
    params = {
        'page': str(pg)
    }
    response = httpx.get('https://quotes.toscrape.com/api/quotes', params=params, headers=headers)
    data = response.json()
    if data["has_next"] == False:
        break
    quotes += len(data["quotes"])
    pg += 1
# response = httpx.get('https://quotes.toscrape.com/api/quotes', params=params, headers=headers)
# print(json.dumps(response.json(), indent=4, ensure_ascii=False))
# print(response.json())
print(quotes, pg)
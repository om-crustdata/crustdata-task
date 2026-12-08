import httpx
from curl_cffi import requests as creq
from playwright.sync_api import sync_playwright

print("httpx:", httpx.get("https://quotes.toscrape.com/api/quotes?page=1").json()["quotes"][0]["text"][:40])
print("curl_cffi:", creq.get("https://httpbin.org/headers", impersonate="chrome").status_code)

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page()
    pg.goto("https://quotes.toscrape.com/js/")
    print("playwright:", pg.locator(".quote .text").first.inner_text()[:40])
    b.close()
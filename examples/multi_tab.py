"""Work on several tabs at once. Commands on different tabs run concurrently; per tab they run in order."""

from concurrent.futures import ThreadPoolExecutor

from humanbrowser import Browser

URLS = ["https://example.com", "https://example.org", "https://example.net"]

with Browser.connect() as browser:
    pages = [browser.tabs.open(u) for u in URLS]

    with ThreadPoolExecutor() as pool:
        titles = list(pool.map(lambda p: p.title(), pages))
    print(titles)

    for p in pages:
        p.close()

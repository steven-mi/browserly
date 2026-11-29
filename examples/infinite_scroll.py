"""Collect every item from an infinite-scroll feed (and from a virtualised list that recycles DOM nodes)."""

import sys

from humanbrowser import Browser

url, selector = sys.argv[1], sys.argv[2]      # e.g. https://news.example.com ".story"

with Browser.connect() as browser:
    page = browser.tabs.open(url)
    page.wait_for_selector(selector)

    result = page.scroll.collect_result(
        selector,
        max_iterations=60,
        stop_when_unchanged=3,
        fields=["text", "href"],
    )
    print(f"{result['count']} items in {result['iterations']} iterations "
          f"(stopped: {result['reason']}, finished={result['finished']})")
    for item in result["items"][:10]:
        print("-", item["text"][:80], item["href"])

    # Or: just make sure at least 50 are loaded, then read them with a locator.
    page.scroll.until_loaded(selector, min_count=50)
    page.close()

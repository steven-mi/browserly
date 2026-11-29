"""Open a page, read it, interact with it, take a screenshot."""

from humanbrowser import Browser

with Browser.connect() as browser:
    page = browser.tabs.open("https://example.com")
    print(page.title(), page.url)
    print(page.text()[:200])

    page.locator("a").first.click()           # follows the first link
    page.wait_for_load()
    page.screenshot("example.png")
    page.close()

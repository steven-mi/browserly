"""Fill and submit a form with locators, selects and keyboard input."""

from humanbrowser import Browser

with Browser.connect() as browser:
    page = browser.tabs.open("https://example.com/signup")

    page.locator("#name").fill("Ada Lovelace")
    page.locator('role=textbox[name="Email"]').fill("ada@example.com")
    page.locator("#country").select("Germany")          # by value or label
    page.locator("#terms").check()
    page.locator("#bio").type("Hello, world", delay=0.02)  # key by key

    page.locator('text="Create account"').click()
    page.wait_for_text("Welcome", timeout=15)
    print(page.locator("h1").text())

import unittest
import os
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait


class GradioBrowserTest(unittest.TestCase):
    def test_question_and_answer(self):
        remote_url = os.getenv("SELENOID_URL")

        if remote_url:
            options = webdriver.ChromeOptions()
            options.browser_version = "128.0"
            options.set_capability(
                "selenoid:options",
                {
                    "enableVNC": True,
                    "name": "Allied Testing — question and answer",
                },
            )
            driver = webdriver.Remote(
                command_executor=remote_url,
                options=options,
            )
        else:
            driver = webdriver.Edge()

        self.addCleanup(driver.quit)
        driver.set_page_load_timeout(60)
        driver.get(
            os.getenv("UI_URL", "http://127.0.0.1:7860")
        )

        question_box = WebDriverWait(driver, 30).until(
            EC.element_to_be_clickable(
                (By.CSS_SELECTOR, '[placeholder="Ask question"]')
            )
        )
        question_box.send_keys("When was Allied Testing founded?")
        question_box.send_keys(Keys.ENTER)

        def answer_received(browser):
            errors = browser.find_elements(By.ID, "error")
            for error in errors:
                if error.is_displayed() and error.text.strip():
                    self.fail(f"Ошибка интерфейса: {error.text}")

            answers = browser.find_elements(
                By.CSS_SELECTOR,
                ".assistant-message:not(.pending) .answer-main",
            )
            if answers and "2000" in answers[-1].text:
                return answers[-1].text
            return False

        answer = WebDriverWait(driver, 240).until(
            answer_received,
            message="Ответ с годом основания 2000 не появился.",
        )
        self.assertIn("2000", answer)


if __name__ == "__main__":
    unittest.main(verbosity=2)
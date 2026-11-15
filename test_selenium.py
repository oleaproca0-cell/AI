import unittest

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait


class GradioBrowserTest(unittest.TestCase):
    def test_open_gradio_app(self):
        driver = webdriver.Edge()
        self.addCleanup(driver.quit)

        driver.get("http://127.0.0.1:7860")
        question_box = WebDriverWait(driver, 30).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, '[placeholder="Ask question"]'))
        )

        question_box.send_keys("When was Allied Testing founded?")
        self.assertEqual(
            question_box.get_property("value"),
            "When was Allied Testing founded?",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
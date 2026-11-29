import unittest

import requests


class AssistantApiTest(unittest.TestCase):
    def test_founding_year(self):
        question = "When was Allied Testing founded?"
        response = requests.post(
            "http://127.0.0.1:8000/at_data/answer",
            json=[question],
            timeout=180,
        )

        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["question"], question)
        self.assertIn("2000", data["answer"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
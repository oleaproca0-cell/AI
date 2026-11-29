import unittest
from uuid import uuid4

import requests


BASE_URL = "http://127.0.0.1:8000"


class ApiIntegrationTests(unittest.TestCase):
    def request(self, method, path, **kwargs):
        return requests.request(
            method,
            BASE_URL + path,
            timeout=180,
            **kwargs,
        )

    def payload(self):
        marker = uuid4().hex
        return {
            "page": f"test-{marker}",
            "title": f"Integration test {marker}",
            "context": "This document checks the assistant API.",
            # API вычисляет настоящие векторы самостоятельно.
            "page_vector": [],
            "title_vector": [],
            "context_vector": [],
        }

    def cleanup_page(self, page_id):
        response = self.request("DELETE", f"/at_data/{page_id}")
        self.assertIn(response.status_code, (200, 404), response.text)

    def create_page(self):
        payload = self.payload()
        response = self.request("POST", "/at_data/", json=payload)
        self.assertEqual(response.status_code, 201, response.text)

        page_id = response.json()["id"]
        self.addCleanup(self.cleanup_page, page_id)
        return page_id, payload

    def test_list_pages(self):
        page_id, _ = self.create_page()
        response = self.request("GET", "/at_data/")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIsInstance(response.json(), list)
        self.assertIn(page_id, [row["id"] for row in response.json()])

    def test_create_and_read(self):
        page_id, payload = self.create_page()
        response = self.request("GET", f"/at_data/{page_id}")
        self.assertEqual(response.status_code, 200, response.text)

        data = response.json()
        for field in ("page", "title", "context"):
            self.assertEqual(data[field], payload[field])

    def test_update(self):
        page_id, payload = self.create_page()
        payload["title"] = "Updated integration test"
        payload["context"] = "The document was updated successfully."

        response = self.request(
            "PUT", f"/at_data/{page_id}", json=payload
        )
        self.assertEqual(response.status_code, 200, response.text)

        response = self.request("GET", f"/at_data/{page_id}")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["title"], payload["title"])
        self.assertEqual(response.json()["context"], payload["context"])

    def test_delete_and_missing_record(self):
        page_id, _ = self.create_page()
        response = self.request("DELETE", f"/at_data/{page_id}")
        self.assertEqual(response.status_code, 200, response.text)

        response = self.request("GET", f"/at_data/{page_id}")
        self.assertEqual(response.status_code, 404, response.text)

        response = self.request("DELETE", f"/at_data/{page_id}")
        self.assertEqual(response.status_code, 404, response.text)

    def test_reject_blank_title(self):
        payload = self.payload()
        payload["title"] = "   "
        response = self.request("POST", "/at_data/", json=payload)

        if response.status_code == 201:
            self.addCleanup(self.cleanup_page, response.json()["id"])

        self.assertEqual(response.status_code, 400, response.text)

    def test_reject_missing_fields(self):
        response = self.request("POST", "/at_data/", json={})
        self.assertEqual(response.status_code, 422, response.text)

    def test_search(self):
        response = self.request(
            "GET",
            "/at_data/search",
            params={"query": "Allied Testing services", "limit": 3},
        )
        self.assertEqual(response.status_code, 200, response.text)

        results = response.json()
        self.assertIsInstance(results, list)
        self.assertGreater(len(results), 0)
        self.assertLessEqual(len(results), 3)
        self.assertTrue(all(isinstance(item, str) for item in results))

    def test_reject_blank_search(self):
        response = self.request(
            "GET", "/at_data/search", params={"query": "   "}
        )
        self.assertEqual(response.status_code, 400, response.text)

    def test_reject_empty_chat(self):
        for messages in ([], ["   "]):
            with self.subTest(messages=messages):
                response = self.request(
                    "POST", "/at_data/answer", json=messages
                )
                self.assertEqual(response.status_code, 400, response.text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
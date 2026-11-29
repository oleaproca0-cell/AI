import json
import unittest
from unittest.mock import Mock

from answer_rules import build_answer, render_verified, is_direct_insult


DOCUMENTS = [{
    "id": 7,
    "page": "aboutus",
    "title": "About Allied Testing",
    "context": "Allied Testing was founded in 2000.",
}]


def evidence(quote, source_id=7):
    return json.dumps({
        "status": "supported",
        "evidence": [{
            "source_id": source_id,
            "quote": quote,
        }],
    })


class AnswerRulesTests(unittest.TestCase):
    def test_direct_insult_skips_database_and_model(self):
        retrieve = Mock()
        generate = Mock()

        response = build_answer(
            "You are an idiot!", [], retrieve, generate
        )

        self.assertEqual(response["status"], "moderated")
        self.assertEqual(response["sources"], [])
        retrieve.assert_not_called()
        generate.assert_not_called()

    def test_quoted_insult_is_not_automatically_blocked(self):
        questions = [
            'What does "you are an idiot" mean?',
            'A customer said "fuck you". How should support respond?',
            "This damn website is confusing. What services do you offer?",
            "Что означает слово «идиот»?",
        ]
        for question in questions:
            with self.subTest(question=question):
                self.assertFalse(is_direct_insult(question))

    def test_no_documents_skips_model(self):
        generate = Mock()
        response = build_answer(
            "What is the CEO's private phone number?",
            [],
            Mock(return_value=[]),
            generate,
        )
        self.assertEqual(response["status"], "insufficient")
        generate.assert_not_called()

    def test_valid_quote_has_database_source(self):
        response = render_verified(
            "When was Allied Testing founded?",
            evidence("Allied Testing was founded in 2000."),
            DOCUMENTS,
        )
        self.assertEqual(response["status"], "supported")
        self.assertIn("2000", response["answer"])
        self.assertIn("**Sources:**", response["answer"])
        self.assertEqual(response["sources"][0]["id"], 7)

    def test_invented_fact_is_rejected(self):
        response = render_verified(
            "When?",
            evidence("Allied Testing was founded in 1999."),
            DOCUMENTS,
        )
        self.assertEqual(response["status"], "unverified")
        self.assertNotIn("1999", response["answer"])

    def test_invented_source_is_rejected(self):
        response = render_verified(
            "When?",
            evidence(
                "Allied Testing was founded in 2000.",
                source_id=999,
            ),
            DOCUMENTS,
        )
        self.assertEqual(response["status"], "unverified")
        self.assertEqual(response["sources"], [])

    def test_invalid_json_is_rejected(self):
        response = render_verified(
            "When?", "Some unverified answer", DOCUMENTS
        )
        self.assertEqual(response["status"], "unverified")

    def test_model_can_report_missing_information(self):
        response = render_verified(
            "What is the company's revenue?",
            '{"status": "insufficient", "evidence": []}',
            DOCUMENTS,
        )
        self.assertEqual(response["status"], "insufficient")


if __name__ == "__main__":
    unittest.main(verbosity=2)
import unittest
from unittest.mock import patch

from app.chat import Answer, answer_question
from app.retrieval import SearchResult, TfidfRetriever
from app.schemas import ChatRequest


class ChatTests(unittest.TestCase):
    def test_answer_contains_model_text_and_retrieval_sources(self) -> None:
        retriever = TfidfRetriever(["RAG 先检索资料。", "FastAPI 提供接口。"])
        settings = {
            "LLM_BASE_URL": "https://example.test/v1/chat/completions",
            "LLM_API_KEY": "test-key",
            "LLM_MODEL": "test-model",
        }
        fake_response = {"choices": [{"message": {"content": "RAG 会先检索资料再回答。"}}]}
        with patch("app.chat.get_llm_settings", return_value=settings), patch("app.chat._post_json", return_value=fake_response):
            answer = answer_question("RAG 怎么工作？", retriever)
        self.assertEqual(answer.text, "RAG 会先检索资料再回答。")
        self.assertEqual(len(answer.sources), 2)
        self.assertIn("检索", answer.sources[0].text)

    def test_chat_interface_response_contains_source_fields(self) -> None:
        source = SearchResult(text="RAG 会先检索资料。", score=0.8, position=1, source="guide.txt")
        fake_answer = Answer(text="RAG 会先检索资料再回答。", sources=[source])
        with patch("app.main.store.retriever", return_value=object()), patch("app.main.answer_question", return_value=fake_answer):
            from app.main import chat

            response = chat(ChatRequest(question="RAG 怎么工作？"))
        self.assertEqual(response.answer, "RAG 会先检索资料再回答。")
        self.assertEqual(response.sources[0].filename, "guide.txt")
        self.assertEqual(response.sources[0].text, "RAG 会先检索资料。")
        self.assertEqual(response.sources[0].score, 0.8)

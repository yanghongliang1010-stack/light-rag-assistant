"""公开合成身份的会话、取消信号和幂等引用隔离回归。"""

import asyncio
import json
import unittest
from unittest.mock import patch
from uuid import uuid4

from app import main
from app.schemas import ChatRequest, ChatResponse, ChatStreamRequest
from fastapi import HTTPException, Request


def owner_request(owner: str) -> Request:
    request = Request({"type": "http", "method": "POST", "headers": []})
    request.state.user_id = owner
    return request


class AccountSessionBoundaryTests(unittest.TestCase):
    def test_same_client_session_cannot_inherit_another_accounts_entities(self) -> None:
        session = str(uuid4())
        first = main.chat(
            ChatRequest(session_id=session, question="查询 P1001"), owner_request("a")
        )
        other = main.chat(
            ChatRequest(session_id=session, question="它多少钱？"), owner_request("b")
        )
        followup = main.chat(
            ChatRequest(session_id=session, question="它多少钱？"), owner_request("a")
        )
        self.assertEqual(first.session_id, session)
        self.assertNotIn("P1001", other.resolved_question)
        self.assertNotIn("product_id", other.memory_facts)
        self.assertIn("P1001", followup.resolved_question)
        self.assertEqual(followup.session_id, session)

    def test_clearing_one_accounts_session_preserves_another_accounts_context(self) -> None:
        session = str(uuid4())
        for owner in ("a", "b"):
            main.chat(ChatRequest(session_id=session, question="查询 P1001"), owner_request(owner))
        with patch("app.main.auth_service", None):
            cleared = main.clear_chat_memory(session, owner_request("b"))
        self.assertTrue(cleared.cleared)
        self.assertEqual(cleared.session_id, session)
        other = main.chat(
            ChatRequest(session_id=session, question="它多少钱？"), owner_request("b")
        )
        original = main.chat(
            ChatRequest(session_id=session, question="它多少钱？"), owner_request("a")
        )
        self.assertNotIn("P1001", other.resolved_question)
        self.assertIn("P1001", original.resolved_question)

    def test_cancelling_another_accounts_turn_does_not_stop_its_stream(self) -> None:
        async def exercise() -> None:
            turn = str(uuid4())
            response = await main.chat_stream(
                ChatStreamRequest(question="查询 P1001", client_turn_id=turn), owner_request("a")
            )
            try:
                self.assertIn("event: accepted", await anext(response.body_iterator))
                with patch("app.main.auth_service", None):
                    self.assertEqual(
                        main.cancel_chat_stream(turn, owner_request("b")).status_code, 204
                    )
                frames = [frame async for frame in response.body_iterator]
                self.assertTrue(any("event: complete" in frame for frame in frames))
                self.assertFalse(any("event: cancelled" in frame for frame in frames))
            finally:
                await response.body_iterator.aclose()

        asyncio.run(exercise())

    def test_turn_ids_are_unique_within_an_account_and_independent_between_accounts(self) -> None:
        async def exercise() -> None:
            turn = str(uuid4())
            payload = ChatStreamRequest(question="查询 P1001", client_turn_id=turn)
            first = await main.chat_stream(payload, owner_request("a"))
            second = None
            try:
                await anext(first.body_iterator)
                with self.assertRaises(HTTPException) as error:
                    await main.chat_stream(payload, owner_request("a"))
                self.assertEqual(error.exception.status_code, 409)
                second = await main.chat_stream(payload, owner_request("b"))
                await anext(second.body_iterator)
                with patch("app.main.auth_service", None):
                    main.cancel_chat_stream(turn, owner_request("a"))
                first_frames = [frame async for frame in first.body_iterator]
                second_frames = [frame async for frame in second.body_iterator]
                self.assertTrue(any("event: cancelled" in frame for frame in first_frames))
                self.assertTrue(any("event: complete" in frame for frame in second_frames))
            finally:
                await first.body_iterator.aclose()
                if second is not None:
                    await second.body_iterator.aclose()

        asyncio.run(exercise())

    def test_idempotency_is_scoped_but_browser_session_and_turn_refs_are_preserved(self) -> None:
        async def exercise() -> None:
            turn, session = str(uuid4()), str(uuid4())
            calls = []

            def run(request, **kwargs):
                calls.append((request.session_id, kwargs["idempotency_key"]))
                return ChatResponse(
                    answer="公开合成答案", sources=[], session_id=request.session_id
                )

            with patch("app.main._run_chat_request", side_effect=run):
                for owner in ("a", "b", "a"):
                    response = await main.chat_stream(
                        ChatStreamRequest(
                            question="查询 P1001", session_id=session, client_turn_id=turn
                        ),
                        owner_request(owner),
                    )
                    frames = [frame async for frame in response.body_iterator]
                    accepted = json.loads(frames[0].split("data: ", 1)[1])
                    completed = json.loads(frames[-1].split("data: ", 1)[1])
                    self.assertEqual(accepted["turn_id"], turn)
                    self.assertEqual(completed["session_id"], session)
            self.assertNotEqual(calls[0], calls[1])
            self.assertEqual(calls[0], calls[2])

        asyncio.run(exercise())

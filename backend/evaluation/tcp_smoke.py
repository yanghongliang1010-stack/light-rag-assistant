"""在独立回环 TCP 服务验证公开合成问答，完全不访问运行中的 Pilot。"""

import argparse
import json
import socket
import threading
import time
from pathlib import Path

import app.main as main_module
import httpx
import uvicorn
from evaluation.chain_report import latency_summary
from tests.test_chain_quality import MEASUREMENTS, DatabaseChainQualityTests


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    fixture = DatabaseChainQualityTests
    fixture.setUpClass()
    old_client, old_headers = fixture.client, fixture.headers
    sock = socket.socket()
    server = None
    thread = None
    checks = []
    try:
        sock.bind(("127.0.0.1", 0))
        sock.listen(64)
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(main_module.app, log_level="error", lifespan="off"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        deadline = time.monotonic() + 8
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.02)
        if not server.started:
            raise RuntimeError("ISOLATED_TCP_START_FAILED")
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=10
        ) as client:
            response = client.get("/api/v1/health/live")
            checks.append({"case_id": "tcp-liveness", "passed": response.status_code == 200})
            anonymous = client.post("/api/v1/chat", json={"question": "查询2026-01-01的销售额"})
            checks.append(
                {"case_id": "tcp-anonymous-rejection", "passed": anonymous.status_code == 401}
            )
            login = client.post(
                "/api/v1/auth/login",
                json={
                    "login_name": "chain.synthetic",
                    "password": "Public-Chain-Only-2026!",
                },
            )
            checks.append({"case_id": "tcp-authentication", "passed": login.status_code == 200})
            fixture.client = client
            fixture.headers = {"X-CSRF-Token": client.cookies.get("qa_core_csrf", "")}
            bad_csrf = client.post("/api/v1/chat", json={"question": "查询2026-01-01的销售额"})
            checks.append({"case_id": "tcp-csrf-rejection", "passed": bad_csrf.status_code == 403})
            MEASUREMENTS["fastapi"].clear()
            selected = [
                case
                for case in fixture.cases.values()
                if case.case_id.endswith(("-day-01", "-day-31", "-compare-01", "-trend-07"))
            ]
            for case in selected:
                test = fixture("test_streaming_final_matches_json_contract")
                try:
                    test._api_case(case)
                except (AssertionError, httpx.HTTPError) as error:
                    checks.append(
                        {
                            "case_id": "tcp-" + case.case_id,
                            "passed": False,
                            "error_type": type(error).__name__,
                        }
                    )
                else:
                    checks.append({"case_id": "tcp-" + case.case_id, "passed": True})
            test = fixture("test_streaming_final_matches_json_contract")
            test.test_streaming_final_matches_json_contract()
            checks.append({"case_id": "tcp-sse-complete", "passed": True})
        payload = {
            "evidence_level": "L3",
            "public_synthetic_only": True,
            "pilot_touched": False,
            "external_model_calls": 0,
            "checks": checks,
            "passed": sum(item["passed"] for item in checks),
            "count": len(checks),
            "independent_qa_questions": len(selected),
            "qa_latency": latency_summary([item["latency_ms"] for item in MEASUREMENTS["fastapi"]]),
            "scope": "temporary real uvicorn loopback TCP / authenticated SQLite; existing local Pilot untouched",
        }
        output.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(
            json.dumps({key: payload[key] for key in ("count", "passed", "qa_latency")}), flush=True
        )
        return 0 if all(item["passed"] for item in checks) else 1
    finally:
        fixture.client, fixture.headers = old_client, old_headers
        if server is not None:
            server.should_exit = True
        if thread is not None:
            thread.join(timeout=8)
        sock.close()
        fixture.tearDownClass()


if __name__ == "__main__":
    raise SystemExit(main())

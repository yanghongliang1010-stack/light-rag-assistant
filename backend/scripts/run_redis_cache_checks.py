"""启动关闭持久化、只有私有 Unix socket 的独立 Redis，再运行协议测试和压力测试。"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import redis
from redis.backoff import NoBackoff
from redis.retry import Retry
from scripts.run_public_tests import BACKEND_ROOT, public_test_environment


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--redis-server", default=shutil.which("redis-server"))
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    if not options.redis_server or not Path(options.redis_server).is_file():
        parser.error("请通过 --redis-server 指定本机 Redis 可执行文件。")
    environment = public_test_environment(os.environ)
    with tempfile.TemporaryDirectory(prefix="qcr-", dir="/private/tmp") as temporary:
        directory = Path(temporary)
        socket = directory / "redis.sock"
        url = "unix://" + str(socket)
        command = [
            options.redis_server,
            "--port",
            "0",
            "--unixsocket",
            str(socket),
            "--unixsocketperm",
            "700",
            "--save",
            "",
            "--appendonly",
            "no",
            "--daemonize",
            "no",
            "--dir",
            temporary,
        ]
        with (directory / "redis.log").open("w") as log:
            process = subprocess.Popen(
                command,
                stdout=log,
                stderr=subprocess.STDOUT,
                env={**environment, "LC_ALL": "C", "LANG": "C"},
            )
            client = redis.Redis.from_url(
                url, socket_timeout=0.3, socket_connect_timeout=0.3, retry=Retry(NoBackoff(), 0)
            )
            try:
                deadline = time.monotonic() + 5
                while True:
                    if process.poll() is not None:
                        print((directory / "redis.log").read_text()[-4000:], file=sys.stderr)
                        raise RuntimeError("ISOLATED_REDIS_START_FAILED")
                    try:
                        if client.ping():
                            break
                    except redis.RedisError:
                        pass
                    if time.monotonic() >= deadline:
                        raise RuntimeError("ISOLATED_REDIS_START_TIMEOUT")
                    time.sleep(0.02)
                environment["QA_CORE_CACHE_TEST_REDIS_URL"] = url
                checks = subprocess.run(
                    [sys.executable, "-m", "unittest", "tests.test_redis_cache_integration", "-v"],
                    cwd=BACKEND_ROOT,
                    env=environment,
                    check=False,
                )
                if checks.returncode:
                    return checks.returncode
                return subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "benchmarks.run_redis_cache_load",
                        "--output",
                        str(options.output.resolve()),
                    ],
                    cwd=BACKEND_ROOT,
                    env=environment,
                    check=False,
                ).returncode
            finally:
                client.close()
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=2)


if __name__ == "__main__":
    raise SystemExit(main())

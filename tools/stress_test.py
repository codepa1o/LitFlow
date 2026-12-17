#!/usr/bin/env python3
"""
简单压力测试脚本 - 针对 SearchServer API
使用 requests 库并发测试 /api/search 等接口
运行: pip install requests && python tools/stress_test.py
"""

import requests
import time
import threading
from concurrent.futures import ThreadPoolExecutor

BASE_URL = "http://localhost:8080"
TEST_QUERIES = ["深度学习", "神经网络", "大模型"]

def test_search(keyword):
    try:
        resp = requests.get(f"{BASE_URL}/api/search?keyword={keyword}", timeout=5)
        return resp.status_code == 200
    except:
        return False

def test_semantic(q):
    try:
        resp = requests.get(f"{BASE_URL}/api/semantic-search?q={q}&k=5", timeout=10)
        return resp.status_code == 200
    except:
        return False

def worker():
    successes = 0
    for _ in range(20):
        for kw in TEST_QUERIES:
            if test_search(kw):
                successes += 1
            if test_semantic(kw):
                successes += 1
        time.sleep(0.1)
    return successes

def main():
    print("开始简单压力测试 (20线程 x 20次)...")
    start = time.time()
    with ThreadPoolExecutor(max_workers=20) as executor:
        results = list(executor.map(lambda _: worker(), range(20)))
    total_success = sum(results)
    elapsed = time.time() - start
    print(f"完成，成功请求: {total_success}，耗时: {elapsed:.2f}s，QPS估算: {total_success/elapsed:.1f}")

if __name__ == "__main__":
    main()
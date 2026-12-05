"""端到端自动化测试脚本（基于 httpx）

完整链路:
    1. 健康检查 GET  /api/health
    2. 创建活动   POST /api/activity/create
    3. 生成临时测试文档（运营场景，便于检索验证）
    4. 上传文档   POST /api/knowledge-base/upload
    5. 发起构建   POST /api/knowledge-base/build   （同步等待完成）
    6. 轮询状态   GET  /api/knowledge-base/status  （确认 phase=done）
    7. 流式问答   POST /api/qa/stream              （实时打印 SSE 事件）
    8. 清理       DELETE /api/knowledge-base/files/{name}

运行前提:
    已启动后端服务（python main.py，默认监听 http://localhost:8000）
    首次构建会加载 BGE/PaddleOCR 模型，耗时较长（数十秒），脚本已预留足够超时。

运行:
    新开终端执行: python tests/test_kb_e2e.py

可选环境变量:
    E2E_BASE_URL     服务地址（默认 http://localhost:8000）
    E2E_ACTIVITY_ID  指定活动 ID（默认按时间戳自动生成，避免污染）
    E2E_QUERY        自定义查询问题（默认 "本次活动的拉新渠道有哪些？"）
"""

import os
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

# Windows 控制台中文输出兜底
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass

import httpx

BASE_URL = os.getenv("E2E_BASE_URL", "http://localhost:8000").rstrip("/")
ACTIVITY_ID = os.getenv("E2E_ACTIVITY_ID", f"e2e_{datetime.now().strftime('%Y%m%d_%H%M%S')}")
QUERY = os.getenv("E2E_QUERY", "本次活动的拉新渠道有哪些？")

# 超时与轮询配置（首次模型加载慢，留足余量）
BUILD_TIMEOUT = 300        # build 请求本身最长等待 5 分钟
POLL_TIMEOUT = 120         # 轮询 status 最长 2 分钟
POLL_INTERVAL = 2          # 轮询间隔 2 秒
SSE_TIMEOUT = 120          # SSE 流式读取最长 2 分钟
HTTP_TIMEOUT = 30          # 普通 HTTP 请求超时

# 临时测试文档内容（运营场景，确保检索可命中）
SAMPLE_TEXT = """2024年618大促活动方案

一、活动目标
本次618大促核心目标为拉新与促活，预期拉新用户2万，复购率提升20%。

二、拉新渠道
本次活动的拉新渠道主要包括三类：
1. 社群裂变：通过现有社群用户邀请好友，拼团享5折优惠；
2. 公众号推文：活动预热期发布3篇推文，引导关注并领券；
3. 信息流广告：在抖音、小红书投放定向广告，目标人群18-35岁女性。

三、活动周期
活动周期为6月1日至6月18日，共18天。预热期6月1日-5日，爆发期6月16日-18日。

四、预算
总预算5万元，其中社群裂变1万、公众号推文1万、信息流广告3万。

五、核心机制
社群拼团享5折，满3人成团；公众号领券立减20元；信息流广告落地页直接下单享8折。

六、目标人群
18-35岁女性，关注美妆、个护、生活用品品类。
"""

SEP = "=" * 60


def section(title: str):
    print(f"\n{SEP}\n{title}\n{SEP}")


def check_response(resp: httpx.Response, step: str):
    """统一响应检查，失败抛异常终止"""
    if resp.status_code >= 400:
        print(f"[FAIL] {step} | HTTP {resp.status_code}")
        print(f"响应体: {resp.text[:500]}")
        raise RuntimeError(f"{step} 失败: HTTP {resp.status_code}")
    print(f"[OK]   {step} | HTTP {resp.status_code}")


def step_health(client: httpx.Client):
    section("步骤 1/7 · 健康检查 GET /api/health")
    r = client.get("/api/health", timeout=HTTP_TIMEOUT)
    check_response(r, "健康检查")
    print(f"响应: {r.json()}")


def step_create_activity(client: httpx.Client):
    section(f"步骤 2/7 · 创建活动 POST /api/activity/create (id={ACTIVITY_ID})")
    r = client.post(
        "/api/activity/create",
        data={
            "activity_id": ACTIVITY_ID,
            "name": f"E2E测试活动_{ACTIVITY_ID}",
            "goal": "验证知识库构建与流式问答链路",
            "activity_type": "运营活动",
            "target_audience": "18-35岁女性",
            "channels": ["社群", "公众号", "信息流广告"],
        },
        timeout=HTTP_TIMEOUT,
    )
    check_response(r, "创建活动")
    print(f"响应: {r.json()}")


def step_upload(client: httpx.Client, tmp_file: Path):
    section(f"步骤 3/7 · 上传文档 POST /api/knowledge-base/upload ({tmp_file.name})")
    with open(tmp_file, "rb") as f:
        r = client.post(
            "/api/knowledge-base/upload",
            files={"files": (tmp_file.name, f, "text/plain")},
            data={"activity_id": ACTIVITY_ID},
            timeout=HTTP_TIMEOUT,
        )
    check_response(r, "上传文档")
    body = r.json()
    for item in body:
        print(f"  file_id={item['file_id']} | name={item['name']} | "
              f"size={item['size_bytes']}B | status={item['parse_status']}")


def step_build(client: httpx.Client):
    section(f"步骤 4/7 · 发起构建 POST /api/knowledge-base/build (同步等待)")
    print(f"提示: 首次构建需加载 BGE/PaddleOCR 模型，可能耗时数十秒，请耐心等待...")
    t0 = time.time()
    r = client.post(
        "/api/knowledge-base/build",
        data={"activity_id": ACTIVITY_ID},
        timeout=BUILD_TIMEOUT,
    )
    elapsed = time.time() - t0
    check_response(r, f"构建完成 (耗时 {elapsed:.1f}s)")
    body = r.json()
    print(f"  ok={body['ok']} | files_processed={body['files_processed']} | "
          f"new_chunks={body['new_chunks']}")
    print(f"  vector_indexed={body['vector_indexed']} | bm25_indexed={body['bm25_indexed']}")
    if body.get("error"):
        print(f"  [警告] error={body['error']}")
    if body["new_chunks"] == 0:
        raise RuntimeError("构建未产出任何 chunk，后续检索将恒为空，终止测试")
    return body


def step_poll_status(client: httpx.Client):
    section(f"步骤 5/7 · 轮询状态 GET /api/knowledge-base/status (最长 {POLL_TIMEOUT}s)")
    deadline = time.time() + POLL_TIMEOUT
    last_phase = None
    while time.time() < deadline:
        r = client.get(
            "/api/knowledge-base/status",
            params={"activity_id": ACTIVITY_ID},
            timeout=HTTP_TIMEOUT,
        )
        check_response(r, "查询状态")
        status = r.json()
        build = status["build"]
        phase = build.get("phase", "unknown")
        vec = status["vector_indexed"]
        bm25 = status["bm25_indexed"]
        completed = build.get("completed_files", 0)
        total = build.get("total_files", 0)
        chunks = build.get("completed_chunks", 0)
        if phase != last_phase:
            print(f"  phase={phase} | files={completed}/{total} | "
                  f"chunks={chunks} | vec={vec} | bm25={bm25}")
            last_phase = phase

        if phase == "done":
            print(f"[OK] 构建已完成 | vector_indexed={vec} | bm25_indexed={bm25}")
            return status
        if build.get("error"):
            raise RuntimeError(f"构建失败: {build['error']}")

        time.sleep(POLL_INTERVAL)

    raise TimeoutError(f"轮询超时 {POLL_TIMEOUT}s，最后 phase={last_phase}")


def step_stream_qa(client: httpx.Client):
    section(f"步骤 6/7 · 流式问答 POST /api/qa/stream")
    print(f"查询: {QUERY}")
    print("-" * 60)
    full_answer = []
    references = []
    event_counts = {}

    try:
        with client.stream(
            "POST",
            "/api/qa/stream",
            json={"query": QUERY, "top_k": 5},
            timeout=SSE_TIMEOUT,
        ) as resp:
            if resp.status_code >= 400:
                body = resp.read().decode("utf-8", errors="replace")
                print(f"[FAIL] HTTP {resp.status_code}\n{body[:500]}")
                raise RuntimeError(f"SSE 请求失败: HTTP {resp.status_code}")

            print(f"[OK] SSE 连接建立 | HTTP {resp.status_code} | "
                  f"Content-Type={resp.headers.get('content-type', 'n/a')}")

            buffer = ""
            for line in resp.iter_lines():
                if line is None:
                    continue
                buffer += line + "\n"
                # SSE 事件以空行分隔
                if line.strip() == "":
                    event = _parse_sse_event(buffer)
                    buffer = ""
                    if event is None:
                        continue
                    _print_sse_event(event, full_answer, references, event_counts)

    except httpx.ReadTimeout:
        print(f"\n[警告] SSE 读取超时 ({SSE_TIMEOUT}s)")
    except Exception as e:  # noqa: BLE001
        print(f"\n[错误] SSE 读取异常: {e}")
        raise

    print("-" * 60)
    print(f"事件统计: {event_counts}")
    print(f"完整回答: {''.join(full_answer) or '(空)'}")
    print(f"引用条数: {len(references)}")
    if references:
        for i, ref in enumerate(references[:3], 1):
            print(f"  [{i}] chunk_id={ref.get('chunk_id')} | "
                  f"source={ref.get('source')} | score={ref.get('score')}")

    if not full_answer:
        raise RuntimeError("未收到任何 content 事件，回答为空")


def _parse_sse_event(block: str):
    """解析一个 SSE 事件块为 {event, data} 字典"""
    event_type = None
    data_raw = None
    for ln in block.split("\n"):
        if ln.startswith("event:"):
            event_type = ln[len("event:"):].strip()
        elif ln.startswith("data:"):
            data_raw = ln[len("data:"):].strip()
    if event_type is None:
        return None
    import json
    data = data_raw
    if data_raw:
        try:
            data = json.loads(data_raw)
        except json.JSONDecodeError:
            pass  # 保留原始字符串
    return {"event": event_type, "data": data}


def _print_sse_event(event, full_answer, references, event_counts):
    etype = event["event"]
    data = event["data"]
    event_counts[etype] = event_counts.get(etype, 0) + 1

    if etype == "retrieval":
        refs = data.get("references", []) if isinstance(data, dict) else []
        references.extend(refs)
        print(f"[retrieval] 召回 {len(refs)} 条引用")
    elif etype == "thinking":
        msg = data.get("message", "") if isinstance(data, dict) else str(data)
        print(f"[thinking]  {msg}")
    elif etype == "content":
        text = data.get("text", "") if isinstance(data, dict) else str(data)
        full_answer.append(text)
        print(text, end="", flush=True)
    elif etype == "done":
        refs = data.get("references", []) if isinstance(data, dict) else []
        if refs:
            references.clear()
            references.extend(refs)
        print(f"\n[done] 生成结束，携带 {len(refs)} 条引用")
    elif etype == "error":
        msg = data.get("message", "") if isinstance(data, dict) else str(data)
        print(f"\n[error] {msg}")
        # 针对常见账号/网络错误给出配置侧诊断，避免误判为代码 bug
        msg_lower = msg.lower()
        if "403" in msg_lower or "forbidden" in msg_lower:
            print("  └─ 诊断: 千帆返回 403 Forbidden → 通常是 API Key 无效/欠费/额度耗尽/未开通该模型，")
            print("           请检查 .env 的 LLM_API_KEY 与千帆控制台额度，非代码问题。")
        elif "401" in msg_lower or "unauthorized" in msg_lower:
            print("  └─ 诊断: 401 Unauthorized → LLM_API_KEY 为空或格式错误，请检查 .env。")
        elif "连接失败" in msg or "connection" in msg_lower:
            print("  └─ 诊断: 网络连接失败 → 请检查网络或 LLM_BASE_URL 是否可达。")
    else:
        print(f"\n[{etype}] {data}")


def step_cleanup(client: httpx.Client, filename: str):
    section(f"步骤 7/7 · 清理 DELETE /api/knowledge-base/files/{filename}")
    try:
        r = client.delete(
            f"/api/knowledge-base/files/{filename}",
            params={"activity_id": ACTIVITY_ID},
            timeout=HTTP_TIMEOUT,
        )
        if r.status_code < 400:
            print(f"[OK] 已删除 {filename}，向量库已重建")
            print(f"响应: {r.json()}")
        else:
            print(f"[跳过] 删除返回 HTTP {r.status_code}: {r.text[:200]}")
    except Exception as e:  # noqa: BLE001
        print(f"[跳过] 清理异常（不影响主链路验证）: {e}")


def main():
    print(SEP)
    print("云策Agent 端到端自动化测试")
    print(f"服务地址: {BASE_URL}")
    print(f"活动 ID:  {ACTIVITY_ID}")
    print(f"查询问题: {QUERY}")
    print(f"开始时间: {datetime.now().isoformat()}")
    print(SEP)

    # 生成临时测试文档
    tmp_dir = Path("data/e2e_test")
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_file = tmp_dir / "618_activity_plan.txt"
    tmp_file.write_text(SAMPLE_TEXT, encoding="utf-8")
    print(f"已生成测试文档: {tmp_file} ({tmp_file.stat().st_size}B)")

    # 服务连通性预检
    try:
        with httpx.Client(base_url=BASE_URL) as client:
            try:
                health = client.get("/api/health", timeout=5)
            except httpx.ConnectError:
                print(f"\n[错误] 无法连接 {BASE_URL}，请确认 main.py 已启动。")
                sys.exit(2)

            step_health(client)
            step_create_activity(client)
            step_upload(client, tmp_file)
            step_build(client)
            step_poll_status(client)
            step_stream_qa(client)
            step_cleanup(client, tmp_file.name)

    except Exception as e:  # noqa: BLE001
        print(f"\n{'!' * 60}")
        print(f"端到端测试失败: {e}")
        print(f"{'!' * 60}")
        traceback.print_exc()
        sys.exit(1)

    print(f"\n{SEP}")
    print("端到端测试全部通过 ✓")
    print(f"结束时间: {datetime.now().isoformat()}")
    print(SEP)


if __name__ == "__main__":
    main()

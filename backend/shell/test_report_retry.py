"""验证检验科报告列表与重试解读接口"""
import json
import time
import urllib.error
import urllib.request

BASE = "http://localhost:8001/api/v1"


def call(method, path, token=None, body=None):
    req = urllib.request.Request(f"{BASE}{path}", method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    data = json.dumps(body).encode() if body is not None else None
    try:
        with urllib.request.urlopen(req, data) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as e:
        raw = e.read()
    return json.loads(raw) if raw else {}


lab = call("POST", "/backoffice/auth/login", body={
    "email": "lab1@test.com", "password": "Lab123456"
})["data"]["access_token"]

print("=== 全部报告（失败优先排序）===")
d = call("GET", "/backoffice/reports?per_page=6", lab)["data"]
print(f"  共 {d['total']} 份")
for i in d["items"]:
    print(f"  id={i['id']} {i['type']} 患者={i.get('patient_name')} 状态={i['interpretation_status']}")

print("\n=== 按状态筛选 ===")
for st in ("failed", "completed", "pending"):
    r = call("GET", f"/backoffice/reports?status_filter={st}&per_page=50", lab)["data"]
    print(f"  {st}: {r['total']} 份 -> ids={[i['id'] for i in r['items']][:8]}")

failed = call("GET", "/backoffice/reports?status_filter=failed&per_page=50", lab)["data"]["items"]
if not failed:
    print("\n没有失败的报告，无法测试重试")
    raise SystemExit(0)

target = failed[0]["id"]
print(f"\n=== 重试 report_id={target} ===")
r = call("POST", f"/backoffice/reports/{target}/retry-interpretation", lab)
print(f"  重置后状态: {r['data']['interpretation_status']}")

print("  立即再次重试（应被拒绝，因为已是 pending）:")
r2 = call("POST", f"/backoffice/reports/{target}/retry-interpretation", lab)
print(f"    -> {r2.get('message')}")

print("\n  等待解读完成（最多 90 秒）...")
final = None
for _ in range(30):
    time.sleep(3)
    items = call("GET", "/backoffice/reports?per_page=100", lab)["data"]["items"]
    cur = next((i for i in items if i["id"] == target), None)
    if cur and cur["interpretation_status"] != "pending":
        final = cur
        break

if final:
    length = len(final.get("ai_interpretation") or "")
    print(f"  最终状态: {final['interpretation_status']} 解读长度={length}")
    if final["interpretation_status"] == "completed":
        print("  重试成功（LLM 输出有随机性，这次通过了审核）")
        print(f"  引用知识片段: {final.get('referenced_chunks')}")
        print("\n  已完成的报告再次重试（应被拒绝）:")
        r3 = call("POST", f"/backoffice/reports/{target}/retry-interpretation", lab)
        print(f"    -> {r3.get('message')}")
    else:
        print("  重试后仍失败（可能又命中了审核关键词）")
else:
    print("  等待超时，仍在 pending")

print("\n=== 无效 status_filter 应被拒绝 ===")
r4 = call("GET", "/backoffice/reports?status_filter=bogus", lab)
print(f"  -> {r4.get('message')}")

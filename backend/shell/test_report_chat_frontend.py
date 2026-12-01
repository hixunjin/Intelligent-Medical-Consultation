"""验证报告追问：多轮上下文、markdown 语法覆盖"""
import json
import re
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


pt = call("POST", "/auth/login", body={
    "email": "frontend_test01@test.com", "password": "test1234"
})["data"]["access_token"]

reports = call("GET", "/reports?per_page=50", pt)["data"]["items"]
done = [r for r in reports if r["interpretation_status"] == "completed"]
if not done:
    print("没有已解读完成的报告")
    raise SystemExit(0)

target = done[0]
print(f"报告 {target['padded_id']} {target['type']}")
items = target["content"].get("items", [])
for i in items[:3]:
    print(f"  {i['name']} {i['value']}{i.get('unit','')} ({i.get('status')})")

print("\n=== 第 1 轮 ===")
r1 = call("POST", f"/reports/{target['id']}/chat", pt,
          {"message": "异常的指标严重吗？"})["data"]
sid = r1["session_id"]
print(f"轮次 {r1['turn_count']}")
print(r1["message"][:300])

print("\n=== 第 2 轮（指代上文）===")
r2 = call("POST", f"/reports/{target['id']}/chat", pt,
          {"message": "那我需要复查吗？", "session_id": sid})["data"]
print(f"轮次 {r2['turn_count']}")
print(r2["message"][:300])

print("\n=== markdown 语法覆盖检查 ===")
combined = r1["message"] + "\n" + r2["message"]
checks = {
    "加粗 **": "**" in combined,
    "有序列表 1.": bool(re.search(r"^\s*\d+[.)]\s+", combined, re.M)),
    "无序列表 -/*": bool(re.search(r"^\s*[*-]\s+", combined, re.M)),
    "标题 #": bool(re.search(r"^#{1,4}\s+", combined, re.M)),
    "分隔线 ---": bool(re.search(r"^([-*_])\1{2,}$", combined, re.M)),
}
for k, v in checks.items():
    print(f"  {k}: {'出现' if v else '未出现'}")
print(f"  免责声明: {'有' if '仅供参考' in combined else '缺失'}")

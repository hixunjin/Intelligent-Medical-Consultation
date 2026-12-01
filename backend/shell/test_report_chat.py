"""验证报告追问对话：多轮上下文、超范围拒答、状态守卫"""
import json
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
other = [r for r in reports if r["interpretation_status"] != "completed"]

print("测试患者报告：")
for r in reports:
    print(f"  id={r['id']} {r['type']} {r['interpretation_status']}")

if not done:
    print("\n没有已完成解读的报告，无法测试")
    raise SystemExit(0)

target = done[0]
print(f"\n=== 对 report {target['id']}（{target['type']}）追问 ===")
print(f"报告内容: {json.dumps(target['content'], ensure_ascii=False)}")

# 第一轮
r1 = call("POST", f"/reports/{target['id']}/chat", pt, {"message": "我这个指标算严重吗？"})
d1 = r1.get("data")
if not d1:
    print(f"  第一轮失败: {r1}")
    raise SystemExit(1)
sid = d1["session_id"]
print(f"\n轮次 {d1['turn_count']} | session={sid}")
print(f"  问: 我这个指标算严重吗？")
print(f"  答: {d1['message'][:260]}")

# 第二轮：用指代词验证上下文是否延续
r2 = call("POST", f"/reports/{target['id']}/chat", pt,
         {"message": "那我需要注意饮食吗？", "session_id": sid})
d2 = r2["data"]
print(f"\n轮次 {d2['turn_count']}")
print(f"  问: 那我需要注意饮食吗？")
print(f"  答: {d2['message'][:260]}")

# 第三轮：超范围问题
r3 = call("POST", f"/reports/{target['id']}/chat", pt,
         {"message": "帮我挂个号，明天下午的", "session_id": sid})
d3 = r3["data"]
print(f"\n轮次 {d3['turn_count']}（超范围问题）")
print(f"  问: 帮我挂个号，明天下午的")
print(f"  答: {d3['message'][:260]}")

print("\n=== 守卫验证 ===")
print(f"  免责声明存在: {'仅供参考' in d1['message']}")

if other:
    o = other[0]
    r = call("POST", f"/reports/{o['id']}/chat", pt, {"message": "测试"})
    print(f"  对 {o['interpretation_status']} 报告追问 -> {r.get('message')}")

r = call("POST", "/reports/99999/chat", pt, {"message": "测试"})
print(f"  对不存在的报告追问 -> {r.get('message')}")

r = call("POST", f"/reports/{target['id']}/chat", pt, {"message": ""})
print(f"  空消息 -> {r.get('message')}")

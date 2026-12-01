"""通过检验科接口为测试患者创建报告，覆盖三种解读状态"""
import json
import time
import urllib.error
import urllib.request

BASE = "http://localhost:8001/api/v1"
PATIENT_ID = 5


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
    # 部分接口返回空 body（success_without_data）
    return json.loads(raw) if raw else {}


sa = call("POST", "/backoffice/auth/login", body={
    "email": "superadmin@test.com", "password": "Admin123456"
})["data"]["access_token"]

# lab 账号密码可能已变更，统一重置以保证脚本可重复执行
admins = call("GET", "/backoffice/admins?per_page=50", sa)["data"]["items"]
lab = next(a for a in admins if a["email"] == "lab1@test.com")
call("POST", f"/backoffice/admins/{lab['id']}/reset-password", sa, {"password": "Lab123456"})
print(f"已重置 lab1@test.com 密码为 Lab123456 (admin_id={lab['id']})")

lab_token = call("POST", "/backoffice/auth/login", body={
    "email": "lab1@test.com", "password": "Lab123456"
})["data"]["access_token"]

REPORTS = [
    {
        "type": "血常规",
        "content": {"items": [
            {"name": "白细胞计数", "value": "12.8", "unit": "×10^9/L",
             "reference": "3.5-9.5", "status": "偏高"},
            {"name": "血红蛋白", "value": "142", "unit": "g/L",
             "reference": "130-175", "status": "正常"},
            {"name": "血小板计数", "value": "210", "unit": "×10^9/L",
             "reference": "125-350", "status": "正常"},
        ]},
    },
    {
        "type": "肝功能",
        "content": {"items": [
            {"name": "谷丙转氨酶(ALT)", "value": "85", "unit": "U/L",
             "reference": "7-40", "status": "偏高"},
            {"name": "谷草转氨酶(AST)", "value": "62", "unit": "U/L",
             "reference": "13-35", "status": "偏高"},
            {"name": "总胆红素", "value": "15.2", "unit": "μmol/L",
             "reference": "3.4-20.5", "status": "正常"},
        ]},
    },
    {
        "type": "血糖",
        "content": {"items": [
            {"name": "空腹血糖", "value": "5.4", "unit": "mmol/L",
             "reference": "3.9-6.1", "status": "正常"},
        ]},
    },
]

created = []
for r in REPORTS:
    resp = call("POST", "/backoffice/reports", lab_token, {
        "patient_id": PATIENT_ID, "type": r["type"], "content": r["content"]
    })
    if "data" not in resp:
        print(f"  创建失败 {r['type']}: {resp}")
        continue
    rid = resp["data"]["id"]
    created.append(rid)
    print(f"  已创建报告 id={rid} type={r['type']} status={resp['data']['interpretation_status']}")

print("\n等待 AI 解读（最多 90 秒）...")
patient = call("POST", "/auth/login", body={
    "email": "frontend_test01@test.com", "password": "test1234"
})["data"]["access_token"]

for _ in range(30):
    time.sleep(3)
    items = call("GET", "/reports?per_page=50", patient)["data"]["items"]
    mine = {i["id"]: i["interpretation_status"] for i in items if i["id"] in created}
    if mine and all(s != "pending" for s in mine.values()):
        break

items = call("GET", "/reports?per_page=50", patient)["data"]["items"]
print("\n测试患者当前报告：")
for i in items:
    if i["id"] in created:
        length = len(i.get("ai_interpretation") or "")
        print(f"  id={i['id']} {i['type']}: {i['interpretation_status']} 解读长度={length}")

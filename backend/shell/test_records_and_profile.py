"""验证患者端病历列表与个人资料读写"""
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


# 病历数据挂在 patient_id=6 上，用该账号登录
pt = call("POST", "/auth/login", body={
    "email": "24298034360@qq.com", "password": "test1234"
})
if "data" not in pt:
    print(f"该账号登录失败({pt.get('message')})，改用 frontend_test01")
    token = call("POST", "/auth/login", body={
        "email": "frontend_test01@test.com", "password": "test1234"
    })["data"]["access_token"]
else:
    token = pt["data"]["access_token"]

print("=== GET /medical-records ===")
r = call("GET", "/medical-records?per_page=10", token)
d = r.get("data")
if d:
    print(f"  共 {d['total']} 条")
    for i in d["items"]:
        content = i.get("content") or "(未填写)"
        print(f"  病历 {i['padded_id']} 诊断={i['diagnosis']} 医生={i.get('doctor_name')} 详情={content}")
else:
    print(f"  失败: {r}")

print("\n=== GET /users/me ===")
p = call("GET", "/users/me", token)["data"]
print(f"  {p['padded_id']} {p['email']} 姓名={p.get('last_name')}{p.get('first_name')} 性别={p.get('gender') or '未设置'}")

print("\n=== PUT /users/me 改姓名和性别 ===")
u = call("PUT", "/users/me", token, {
    "last_name": "李", "first_name": "小明", "gender": "male"
})["data"]
print(f"  更新后 姓名={u['last_name']}{u['first_name']} 性别={u['gender']}")

print("\n=== 确认已落库 ===")
p2 = call("GET", "/users/me", token)["data"]
print(f"  重新读取 姓名={p2['last_name']}{p2['first_name']} 性别={p2['gender']}")

print("\n=== 未登录访问应被拒 ===")
r = call("GET", "/medical-records")
print(f"  /medical-records -> {r.get('detail') or r.get('message')}")
r = call("GET", "/users/me")
print(f"  /users/me -> {r.get('detail') or r.get('message')}")

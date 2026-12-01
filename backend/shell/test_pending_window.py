"""验证患者点击支付后的 pending 空档期，账单在收费员列表里是否仍可见"""
import json
import time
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
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return json.loads(e.read())


def login(path, email, password):
    r = call("POST", path, body={"email": email, "password": password})
    return r["data"]["access_token"]


pt = login("/auth/login", "frontend_test01@test.com", "test1234")
cs = login("/backoffice/auth/login", "cashier1@test.com", "Cashier123456")
dr = login("/backoffice/auth/login", "li.jianguo@test.com", "Doctor123456")

# 造一张新的未付账单
apt = call("POST", "/appointments", pt, {
    "doctor_id": 3, "department_id": 9, "appointment_time": "2026-10-05T10:00:00Z"
})["data"]["id"]
call("PUT", f"/backoffice/appointments/{apt}", dr, {"status": "completed"})

bills = call("GET", "/bills", pt)["data"]["items"]
bill_id = next(b["id"] for b in bills if b["appointment_id"] == apt)
print(f"测试账单 id = {bill_id}\n")


def cashier_list():
    return [i["id"] for i in call("GET", "/backoffice/bills", cs)["data"]["items"]]


print(f"步骤1 患者未支付时，收费员列表: {cashier_list()}")

order = call("POST", f"/bills/{bill_id}/pay", pt)["data"]
print(f"步骤2 患者点击支付 -> 流水状态 = {order['status']}")
print(f"       此刻收费员列表: {cashier_list()}")
print(f"       账单 {bill_id} 是否还在列表: {bill_id in cashier_list()}")

print("\n       等待回调 6 秒...")
time.sleep(6)
print(f"步骤3 回调完成后，收费员列表: {cashier_list()}")
print(f"       账单 {bill_id} 是否还在列表: {bill_id in cashier_list()}")

r = call("POST", f"/backoffice/bills/{bill_id}/settle", cs)
print(f"\n步骤4 收费员在旧页面上点结算 -> {r.get('message')}")

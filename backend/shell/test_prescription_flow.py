"""验证处方勾选支付全链路：选药快照价 -> 患者勾选 -> 生成账单 -> 支付 -> 配药"""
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


def login(path, email, pwd):
    return call("POST", path, body={"email": email, "password": pwd})["data"]["access_token"]


pt = login("/auth/login", "frontend_test01@test.com", "test1234")
dr = login("/backoffice/auth/login", "li.jianguo@test.com", "Doctor123456")
sa = login("/backoffice/auth/login", "superadmin@test.com", "Admin123456")

# 药师账号密码可能已变更，统一重置
admins = call("GET", "/backoffice/admins?per_page=50", sa)["data"]["items"]
ph = next(a for a in admins if a["email"] == "pharmacist1@test.com")
call("POST", f"/backoffice/admins/{ph['id']}/reset-password", sa, {"password": "Pharm123456"})
ph_token = login("/backoffice/auth/login", "pharmacist1@test.com", "Pharm123456")

drugs = call("GET", "/backoffice/drugs?per_page=100", sa)["data"]["items"]
print(f"药品目录 {len(drugs)} 种")
picks = [d for d in drugs if d["name"] in ("阿莫西林胶囊", "布洛芬缓释胶囊", "氯雷他定片")]
for d in picks:
    print(f"  {d['name']} ¥{d['unit_price']}/{d['unit']}")

# 造预约
apt = call("POST", "/appointments", pt, {
    "doctor_id": 3, "department_id": 9, "appointment_time": "2026-10-20T10:00:00Z"
})["data"]["id"]
call("PUT", f"/backoffice/appointments/{apt}", dr, {"status": "confirmed"})

print(f"\n=== 医生开处方（appointment={apt}）===")
rx = call("POST", "/backoffice/prescriptions", dr, {
    "appointment_id": apt,
    "items": [
        {"drug_id": picks[0]["id"], "dosage": "每日三次，一次一粒", "quantity": 2},
        {"drug_id": picks[1]["id"], "dosage": "疼时服用", "quantity": 1},
        {"drug_id": picks[2]["id"], "dosage": "每晚一片", "quantity": 1},
    ],
})["data"]
print(f"  处方 {rx['padded_id']} 药费合计 ¥{rx['total_amount']}")
for i in rx["items"]:
    print(f"    {i['drug_name']} ¥{i['unit_price']} × {i['quantity']} = ¥{i['subtotal']}")

rx_id = rx["id"]
call("PUT", f"/backoffice/appointments/{apt}", dr, {"status": "completed"})

print("\n=== 患者查看处方 ===")
mine = call("GET", "/prescriptions?per_page=5", pt)["data"]["items"]
cur = next(p for p in mine if p["id"] == rx_id)
print(f"  合计 ¥{cur['selected_total']} | 账单状态 {cur['bill_status']} | 可改勾选 {cur['can_modify_selection']}")

print("\n=== 患者取消勾选布洛芬 ===")
target = next(i for i in cur["items"] if i["drug_name"] == "布洛芬缓释胶囊")
r = call("PUT", f"/prescriptions/{rx_id}/items/{target['id']}/selection", pt, {"is_selected": False})
print(f"  取消后合计 ¥{r['data']['selected_total']}")

print("\n=== 生成药费账单 ===")
r = call("POST", f"/prescriptions/{rx_id}/bill", pt)["data"]
bill_id = r["bill_id"]
print(f"  账单 id={bill_id} 状态={r['bill_status']} 金额=¥{r['selected_total']}")

print("\n=== 药师未付款时配药（应拒绝）===")
d = call("POST", f"/backoffice/prescriptions/{rx_id}/dispense", ph_token)
print(f"  -> {d.get('message')}")

print("\n=== 患者支付 ===")
o = call("POST", f"/bills/{bill_id}/pay", pt)["data"]
print(f"  流水 {o['order_no']} 状态 {o['status']}")
for _ in range(10):
    time.sleep(2)
    s = call("GET", f"/bills/{bill_id}/payment-status", pt)["data"]
    if s["status"] != "pending":
        break
print(f"  回调后 -> {s['status']}")

print("\n=== 支付后账单明细 ===")
bills = call("GET", "/bills?per_page=10", pt)["data"]["items"]
b = next(x for x in bills if x["id"] == bill_id)
print(f"  {b['bill_type']} ¥{b['amount']} {b['status']}")
for i in b["items"]:
    print(f"    {i['name']} ¥{i['unit_price']} × {i['quantity']} = ¥{i['subtotal']}")

print("\n=== 已支付后改勾选（应拒绝）===")
r = call("PUT", f"/prescriptions/{rx_id}/items/{target['id']}/selection", pt, {"is_selected": True})
print(f"  -> {r.get('message')}")

print("\n=== 药师配药（已付款，应成功）===")
d = call("POST", f"/backoffice/prescriptions/{rx_id}/dispense", ph_token)
print(f"  -> 状态 {d.get('data', {}).get('status') or d.get('message')}")

"""为测试患者补一条病历，用于验证患者端病历页渲染"""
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
dr = call("POST", "/backoffice/auth/login", body={
    "email": "li.jianguo@test.com", "password": "Doctor123456"
})["data"]["access_token"]

# 新建预约并确认，然后录病历（病历必须挂在医生自己的预约上）
apt = call("POST", "/appointments", pt, {
    "doctor_id": 3, "department_id": 9, "appointment_time": "2026-10-25T09:30:00Z"
})["data"]["id"]
call("PUT", f"/backoffice/appointments/{apt}", dr, {"status": "confirmed"})

r = call("POST", "/backoffice/medical-records", dr, {
    "appointment_id": apt,
    "diagnosis": "急性上呼吸道感染",
    "content": (
        "主诉：咳嗽伴发热 3 天。\n"
        "查体：咽部充血，双肺呼吸音清，未闻及干湿性啰音。体温 38.2℃。\n"
        "辅助检查：血常规示白细胞及中性粒细胞比例升高，CRP 升高。\n"
        "处理：予抗感染及对症治疗，嘱多饮水、休息，3 日后复诊。"
    ),
})
if "data" in r:
    print(f"已创建病历 id={r['data']['id']} 诊断={r['data']['diagnosis']}")
else:
    print(f"创建失败: {r}")

print("\n患者端病历列表：")
d = call("GET", "/medical-records?per_page=5", pt)["data"]
print(f"  共 {d['total']} 条")
for i in d["items"]:
    print(f"  {i['padded_id']} {i['diagnosis']} 医生={i.get('doctor_name')}")

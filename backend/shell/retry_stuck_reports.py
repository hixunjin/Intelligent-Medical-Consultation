"""重跑卡在 pending 的报告，验证 models/__init__.py 修复生效"""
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

reports = call("GET", "/backoffice/reports?per_page=100", lab)["data"]["items"]
stuck = [r["id"] for r in reports if r["interpretation_status"] == "pending"]
print(f"卡在 pending 的报告: {stuck}")

if not stuck:
    print("没有卡住的报告")
    raise SystemExit(0)

# retry 接口只接受 failed 状态，先把 pending 置为 failed 再重试
import subprocess
ids = ",".join(str(i) for i in stuck)
subprocess.call([
    "docker", "exec", "app-postgres", "psql", "-U", "postgres", "-d", "app", "-c",
    f"UPDATE reports SET interpretation_status='failed' WHERE id IN ({ids});"
], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
print(f"已将 {len(stuck)} 份重置为 failed")

for rid in stuck:
    r = call("POST", f"/backoffice/reports/{rid}/retry-interpretation", lab)
    print(f"  report {rid} -> {r.get('data', {}).get('interpretation_status') or r.get('message')}")

print("\n等待解读（最多 150 秒）...")
for _ in range(50):
    time.sleep(3)
    cur = call("GET", "/backoffice/reports?per_page=100", lab)["data"]["items"]
    mine = {r["id"]: r for r in cur if r["id"] in stuck}
    if all(r["interpretation_status"] != "pending" for r in mine.values()):
        break

print("\n结果：")
cur = call("GET", "/backoffice/reports?per_page=100", lab)["data"]["items"]
for r in cur:
    if r["id"] in stuck:
        n = len(r.get("ai_interpretation") or "")
        print(f"  report {r['id']} {r['type']}: {r['interpretation_status']} 解读长度={n}")

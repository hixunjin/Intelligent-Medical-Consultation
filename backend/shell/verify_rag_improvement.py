"""重跑血常规报告解读，验证 RAG 检索到的是相关内容"""
import json
import subprocess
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


def psql(sql):
    return subprocess.check_output([
        "docker", "exec", "app-postgres", "psql", "-U", "postgres", "-d", "app", "-t", "-c", sql
    ]).decode().strip()


lab = call("POST", "/backoffice/auth/login", body={
    "email": "lab1@test.com", "password": "Lab123456"
})["data"]["access_token"]

# 找那份血常规+CRP 报告
rid = psql("SELECT id FROM reports WHERE type='血常规+CRP' ORDER BY id DESC LIMIT 1;")
if not rid:
    print("未找到血常规+CRP 报告")
    raise SystemExit(0)
rid = int(rid)
print(f"目标报告 id={rid}")

old = psql(f"SELECT referenced_chunks FROM reports WHERE id={rid};")
print(f"导入前引用片段: {old}")

# 置为 failed 才能触发重试
psql(f"UPDATE reports SET interpretation_status='failed' WHERE id={rid};")
r = call("POST", f"/backoffice/reports/{rid}/retry-interpretation", lab)
print(f"重试触发: {r.get('data', {}).get('interpretation_status') or r.get('message')}")

print("\n等待解读（最多 150 秒）...")
for _ in range(50):
    time.sleep(3)
    st = psql(f"SELECT interpretation_status FROM reports WHERE id={rid};")
    if st != "pending":
        break

print(f"最终状态: {st}")
new_chunks = psql(f"SELECT referenced_chunks FROM reports WHERE id={rid};")
print(f"本次引用片段: {new_chunks}")

if new_chunks and new_chunks != "":
    ids = new_chunks.strip("[]").replace(" ", "")
    if ids:
        out = subprocess.check_output([
            "docker", "exec", "app-postgres", "psql", "-U", "postgres", "-d", "app", "-c",
            f"SELECT id, LEFT(content, 60) AS preview FROM knowledge_chunks WHERE id IN ({ids});"
        ]).decode()
        print("\n实际检索到的片段内容：")
        print(out)

interp = psql(f"SELECT LEFT(ai_interpretation, 500) FROM reports WHERE id={rid};")
print("\n解读开头：")
print(interp)

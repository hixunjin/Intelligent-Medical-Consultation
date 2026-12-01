"""导入医学参考资料到 RAG 知识库，并验证检索效果"""
import json
import time
import urllib.error
import urllib.request

BASE = "http://localhost:8001/api/v1"
DOC_PATH = "/mnt/hgfs/Template/Data/RAG医学参考资料.md"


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


with open(DOC_PATH, encoding="utf-8") as f:
    content = f.read()
print(f"文档长度 {len(content)} 字符")

sa = call("POST", "/backoffice/auth/login", body={
    "email": "superadmin@test.com", "password": "Admin123456"
})["data"]["access_token"]

r = call("POST", "/backoffice/knowledge", sa, {
    "source": "医学参考资料-检验项目解读",
    "content": content,
    "source_type": "医学参考资料",
})
print(f"上传响应: {r.get('message')}")

print("\n等待切分向量化（最多 180 秒）...")
import subprocess


def chunk_count():
    out = subprocess.check_output([
        "docker", "exec", "app-postgres", "psql", "-U", "postgres", "-d", "app",
        "-t", "-c",
        "SELECT COUNT(*) FROM knowledge_chunks WHERE metadata->>'source_type'='医学参考资料';"
    ]).decode().strip()
    return int(out)


before = 4
for _ in range(60):
    time.sleep(3)
    n = chunk_count()
    if n > before:
        # 数量稳定两次后认为写入完成
        time.sleep(6)
        if chunk_count() == n:
            break

print(f"医学参考资料片段总数: {chunk_count()}（导入前 4）")

out = subprocess.check_output([
    "docker", "exec", "app-postgres", "psql", "-U", "postgres", "-d", "app", "-c",
    "SELECT source, COUNT(*) FROM knowledge_chunks WHERE metadata->>'source_type'='医学参考资料' GROUP BY source;"
]).decode()
print(out)

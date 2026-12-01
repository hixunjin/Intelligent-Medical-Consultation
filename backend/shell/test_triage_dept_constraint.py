"""验证分诊修复：科室约束 + 置信度按实际匹配重排"""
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

depts = {d["name"] for d in call("GET", "/departments?per_page=50")["data"]["items"]}
print(f"本院科室: {sorted(depts)}\n")

CASES = [
    ("血尿泡沫尿（本院无肾内科）", "我最近尿里有血，还有很多泡沫，双腿也有点肿"),
    ("典型呼吸道症状", "咳嗽三天了，有黄痰，还有点发烧"),
    ("典型骨科症状", "膝盖上下楼梯就疼，已经一个多月了"),
]

for title, msg in CASES:
    print(f"=== {title} ===")
    print(f"患者：{msg}")
    r = call("POST", "/triage/chat", pt, {"message": msg})
    d = r.get("data")
    if not d:
        print(f"  失败: {r}\n")
        continue

    recs = d["recommendations"]
    print(f"  推荐卡片: {[(x['department_name'], x['confidence']) for x in recs] or '（无）'}")

    # 卡片科室必须都是本院真实科室
    invalid = [x["department_name"] for x in recs if x["department_name"] not in depts]
    print(f"  卡片科室全部属于本院: {'是' if not invalid else f'否 -> {invalid}'}")

    # 有推荐时第一个必须是 high
    if recs:
        print(f"  首个置信度为 high: {'是' if recs[0]['confidence'] == 'high' else '否 -> ' + recs[0]['confidence']}")

    # 检查 AI 文字里是否提到了本院没有的科室
    text = d["message"]
    outside = [k for k in ("肾内科", "泌尿外科", "泌尿科", "内分泌科", "肾脏科")
               if k in text and k not in depts]
    print(f"  文字未推荐院外科室: {'是' if not outside else f'否 -> 提到 {outside}'}")
    print(f"  回复摘要: {text[:180]}\n")

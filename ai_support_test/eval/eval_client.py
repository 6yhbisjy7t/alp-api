import json, time, sys, http.client

HOST = "localhost"
PORT = 8000
PATH = "/ask"

def post_json(host, port, path, payload):
    conn = http.client.HTTPConnection(host, port, timeout=30)
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    conn.request("POST", path, body, headers)
    resp = conn.getresponse()
    data = resp.read()
    conn.close()
    return resp.status, data

def main():
    if len(sys.argv) < 2:
        print("Usage: python eval_client.py path/to/queries.jsonl [host] [port]")
        sys.exit(1)
    qpath = sys.argv[1]
    host = sys.argv[2] if len(sys.argv) > 2 else HOST
    port = int(sys.argv[3]) if len(sys.argv) > 3 else PORT

    total = 0
    hits_any = 0
    latencies = []
    token_total = 0

    with open(qpath, "r", encoding="utf-8") as f:
        for line in f:
            item = json.loads(line)
            q = item["q"]
            expected = item["expected_doc"]
            t0 = time.time()
            status, data = post_json(host, port, PATH, {"question": q})
            dt = (time.time() - t0) * 1000
            latencies.append(dt)
            total += 1
            if status != 200:
                print(f"[FAIL] id={item['id']} status={status}")
                continue
            try:
                obj = json.loads(data.decode("utf-8"))
            except Exception as e:
                print(f"[FAIL] id={item['id']} invalid JSON: {e}")
                continue
            sources = obj.get("sources") or []
            usage = obj.get("usage") or {}
            token_total += int(usage.get("total_tokens") or 0)
            matched = any(expected in (s.get("id") or "") for s in sources)
            if matched:
                hits_any += 1

    p50 = sorted(latencies)[len(latencies)//2] if latencies else 0
    p95 = sorted(latencies)[int(len(latencies)*0.95)-1] if latencies else 0
    print(json.dumps({
        "total": total,
        "retrieval_hit_rate": hits_any / total if total else 0.0,
        "latency_ms_p50": round(p50, 1),
        "latency_ms_p95": round(p95, 1),
        "tokens_total": token_total
    }, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()

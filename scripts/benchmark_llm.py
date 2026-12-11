"""Measure llama speed on this machine (S0-6).

Usage: python scripts/benchmark_llm.py [--model llama3.2:3b] [--runs 2]
Close heavy apps first: the model needs about 3 GB of free RAM.
"""
import argparse
import json
import time
import urllib.request

CONTEXT = (
    "GSTR-3B is a summary return. Due date for monthly filers: the 20th of the month following the tax period. "
    "Quarterly filers under QRMP: 22nd or 24th of the month after the quarter, as notified for the State. "
) * 18
PROMPT = (
    f"Answer only from the context. Context:\n{CONTEXT}\n"
    "Question: When is GSTR-3B due for a monthly filer? Answer in 2 sentences with the source."
)


def run_once(url: str, model: str) -> dict:
    body = json.dumps({
        "model": model,
        "prompt": PROMPT,
        "stream": False,
        "options": {"temperature": 0.1, "num_ctx": 4096, "num_predict": 150},
        "keep_alive": "30m",
    }).encode()
    req = urllib.request.Request(f"{url}/api/generate", body, {"Content-Type": "application/json"})
    start = time.time()
    with urllib.request.urlopen(req, timeout=900) as resp:
        result = json.load(resp)
    result["wall_s"] = time.time() - start
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--model", default="llama3.2:3b")
    parser.add_argument("--runs", type=int, default=2)
    args = parser.parse_args()

    ns = 1e9
    for i in range(args.runs):
        r = run_once(args.url, args.model)
        p_s = r["prompt_eval_duration"] / ns
        e_s = r["eval_duration"] / ns
        print(
            f"run {i + 1}: total {r['wall_s']:.1f}s | load {r.get('load_duration', 0) / ns:.1f}s | "
            f"prompt {r['prompt_eval_count']} tok in {p_s:.1f}s ({r['prompt_eval_count'] / p_s:.0f} tok/s) | "
            f"output {r['eval_count']} tok in {e_s:.1f}s ({r['eval_count'] / e_s:.1f} tok/s)"
        )
        if i == 0:
            print("answer:", r["response"][:300].replace("\n", " "))


if __name__ == "__main__":
    main()

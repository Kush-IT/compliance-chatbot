"""Load the fine-tuned GGUF from the Colab notebook into Ollama as "compliance-llama3b".

Put compliance-llama3b.Q4_K_M.gguf (from your Drive folder compliance-finetune) in data/finetune/, then:
    python scripts/import_finetuned.py [--gguf PATH] [--name compliance-llama3b] [--base llama3.2:3b]

The chat template and stop words are copied from the base model in Ollama, so the bot's prompts look exactly as they
did for llama3.2:3b; only the weights change. The bot keeps using llama3.2:3b until you set LLM_MODEL.
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_GGUF = REPO / "data" / "finetune" / "compliance-llama3b.Q4_K_M.gguf"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gguf", type=Path, default=DEFAULT_GGUF)
    ap.add_argument("--name", default="compliance-llama3b")
    ap.add_argument("--base", default="llama3.2:3b", help="Ollama model whose template and stop words to reuse")
    args = ap.parse_args()
    if not args.gguf.exists():
        sys.exit(f"Not found: {args.gguf}\nDownload it from Drive (compliance-finetune) into {args.gguf.parent}.")
    base = subprocess.run(["ollama", "show", args.base, "--modelfile"], capture_output=True, text=True,
                          encoding="utf-8", check=True).stdout
    # Keep TEMPLATE, PARAMETER and SYSTEM lines; point FROM at the new weights. Drop the base LICENSE text.
    base = re.sub(r'^LICENSE\s+""".*?"""\s*', "", base, flags=re.S | re.M)
    lines = [ln for ln in base.splitlines() if not ln.startswith(("FROM ", "#"))]
    modelfile = f"FROM {args.gguf.resolve().as_posix()}\n" + "\n".join(lines) + "\n"
    path = args.gguf.with_suffix(".Modelfile")
    path.write_text(modelfile, encoding="utf-8")
    subprocess.run(["ollama", "create", args.name, "-f", str(path)], check=True)
    print(f"Created Ollama model {args.name}. Try it with: set LLM_MODEL={args.name}")


if __name__ == "__main__":
    main()

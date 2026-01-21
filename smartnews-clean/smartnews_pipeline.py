# smartnews_pipeline.py
"""
Verbose pipeline for SmartNews Synthesizer.
Run from project root:
  python smartnews_pipeline.py --query "india" --days 3 --max 5 --top-k 5 --out india_summary.json
"""
import os
import sys
import argparse
import subprocess
import json
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)  # ensure relative paths like data/ resolve predictably
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

def safe_print_title(t):
    print("\n" + "="*8 + " " + t + " " + "="*8 + "\n")

# Import inside try so we surface import errors
try:
    from app.news_fetcher import fetch_news
    from app.ingestion import ingest_query
    from app import rag as rag_mod
    # run_rag may be defined in rag_mod
    run_rag = getattr(rag_mod, "run_rag")
    print("Imported pipeline modules OK.")
except Exception:
    print("ERROR importing app modules. Traceback:")
    traceback.print_exc()
    raise SystemExit(1)

def fetch_debug(query, days, max_articles):
    safe_print_title("GNews / fetch_news debug")
    print("Working dir:", os.getcwd())
    print("GNEWS_API_KEY present in env?:", bool(os.getenv("GNEWS_API_KEY")))
    print("OLLAMA_URL present?:", os.getenv("OLLAMA_URL") is not None)
    print(f"Calling fetch_news(query={query!r}, from_days={days}, page_size={max_articles}) ...")
    try:
        arts = fetch_news(query, from_days=days, page_size=max_articles)
        print("fetch_news returned:", type(arts), "len:", len(arts))
        for i, a in enumerate(arts, 1):
            title = a.get("title") or "(no title)"
            url = a.get("url") or ""
            print(f" [{i}] {title} -- {url}")
        return arts
    except Exception:
        print("Exception during fetch_news:")
        traceback.print_exc()
        return []

def ingest_debug(query, days, max_articles):
    safe_print_title("Ingestion debug (ingest_query)")
    try:
        docs = ingest_query(query, from_days=days, max_articles=max_articles)
        print("ingest_query returned", len(docs), "documents.")
        # list saved files in data/
        data_dir = ROOT / "data"
        if data_dir.exists():
            files = [p.name for p in data_dir.glob("*.json")]
            print("data/*.json count:", len(files))
            for f in files[:10]:
                print(" -", f)
        else:
            print("data/ directory does not exist")
        return docs
    except Exception:
        print("Exception during ingest_query:")
        traceback.print_exc()
        return []

def run_index_subprocess():
    safe_print_title("Running embed_index (subprocess)")
    cmd = [sys.executable, "-m", "app.embed_index"]
    print("Executing:", " ".join(cmd))
    try:
        # show output (stream)
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for line in proc.stdout:
            print(line.rstrip())
        proc.wait()
        print("embed_index exit code:", proc.returncode)
        return proc.returncode == 0
    except Exception:
        print("Exception running embed_index:")
        traceback.print_exc()
        return False

def run_rag_debug(query, top_k, max_tokens):
    safe_print_title("Calling run_rag")
    try:
        # try to call with summary_only if supported
        try:
            res = run_rag(query, top_k=top_k, model_name=os.getenv("OLLAMA_MODEL"), max_tokens=max_tokens, verbose=True, summary_only=True)
        except TypeError:
            # fallback if run_rag doesn't accept summary_only
            print("run_rag() does not accept 'summary_only' parameter - calling without it.")
            res = run_rag(query, top_k=top_k, model_name=os.getenv("OLLAMA_MODEL"), max_tokens=max_tokens, verbose=True)
        print("run_rag returned type:", type(res))
        # show raw_ollama if present
        if isinstance(res, dict):
            print("\n-- summary_text (first 1000 chars) --")
            stxt = res.get("summary_text") or res.get("summary") or "(no summary_text)"
            print(str(stxt)[:1000])
            print("\n-- raw_ollama (first 800 chars) --")
            print(str(res.get("raw_ollama", "(no raw_ollama)"))[:800])
            print("\n-- sources mapping --")
            for s in res.get("sources", []):
                print(f" [{s.get('idx')}] {s.get('title')} -- {s.get('url')}")
        else:
            print("run_rag returned non-dict. Raw output (first 1200 chars):")
            print(str(res)[:1200])
        return res
    except Exception:
        print("Exception during run_rag:")
        traceback.print_exc()
        return None

def save_result(res, path):
    try:
        if isinstance(res, dict):
            with open(path, "w", encoding="utf-8") as f:
                json.dump(res, f, ensure_ascii=False, indent=2)
            print("Saved result to", path)
        else:
            # save as plain text
            with open(path, "w", encoding="utf-8") as f:
                f.write(str(res))
            print("Saved raw result to", path)
    except Exception:
        print("Exception saving result:")
        traceback.print_exc()

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--query", "-q", required=True)
    p.add_argument("--days", type=int, default=2)
    p.add_argument("--max", type=int, default=5)
    p.add_argument("--top-k", type=int, default=5)
    p.add_argument("--max-tokens", type=int, default=512)
    p.add_argument("--build-index", action="store_true")
    p.add_argument("--out", default="last_summary.json")
    args = p.parse_args()

    print("Starting SmartNews pipeline (verbose).")
    arts = fetch_debug(args.query, args.days, args.max)
    if not arts:
        print("No articles returned from fetch_news. Try increasing --days or check GNEWS_API_KEY.")
    docs = ingest_debug(args.query, args.days, args.max)
    if not docs:
        print("No docs ingested. Pipeline will not be able to build an index or retrieve evidence.")

    if args.build_index:
        ok = run_index_subprocess()
        if not ok:
            print("embed_index failed. Fix errors above and retry.")
            return

    # Only attempt RAG if there is data or an existing index
    res = run_rag_debug(args.query, top_k=args.top_k, max_tokens=args.max_tokens)
    if res is None:
        print("RAG failed or returned nothing.")
    else:
        save_result(res, args.out)

if __name__ == "__main__":
    main()

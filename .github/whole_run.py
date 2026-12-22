"""Run every test file of ./test in its own pytest process, four at a time; retry failures alone."""
import json, os, re, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

part, parts = int(sys.argv[1]), int(sys.argv[2])
out = Path("/tmp/whole")
out.mkdir(exist_ok=True)
files = sorted(p.as_posix() for p in Path("test").rglob("test_*.py"))
mine = files[part - 1 :: parts]
SUM = re.compile(r"^=*\s*(.*\b(?:passed|failed|skipped|error|errors|deselected|no tests ran)\b.*?)\s*=*$")


def run(path, tag):
    began = time.time()
    log = out / f"{path.replace('/', '__')}.{tag}.log"
    try:
        done = subprocess.run(
            [sys.executable, "-m", "pytest", path, "-o", "addopts=", "--timeout=120", "-q", "-rfE",
             "-p", "no:cacheprovider"],
            capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL, errors="replace",
        )
        code, text = done.returncode, done.stdout + done.stderr
    except subprocess.TimeoutExpired as stop:
        code = 124
        text = "".join(x if isinstance(x, str) else (x or b"").decode("utf-8", "replace") for x in (stop.stdout, stop.stderr))
    lines = text.splitlines()
    summary = next((SUM.match(line).group(1) for line in reversed(lines) if SUM.match(line)), "")
    bad = [line[:300] for line in lines if line.startswith(("FAILED ", "ERROR "))]
    if code not in (0, 5):
        log.write_text(text[-60000:], encoding="utf-8")
    return {"file": path, "code": code, "summary": summary, "bad": bad, "seconds": round(time.time() - began, 1)}


with ThreadPoolExecutor(4) as pool:
    first = list(pool.map(lambda path: run(path, "first"), mine))
results = []
for result in first:
    if result["code"] not in (0, 5):
        again = run(result["file"], "alone")
        again["first"] = {"code": result["code"], "bad": result["bad"]}
        result = again
    results.append(result)
(out / f"report-{part}.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
red = [r for r in results if r["code"] not in (0, 5)]
print(f"{len(results)} files, {len(red)} red")
for r in red:
    print("RED", r["file"], r["code"], r["summary"])
    for line in r["bad"]:
        print("   ", line)

"""Builds code.zip and image.tar.gz for round 2 from one commit, and checks them against the organisers' guide.

    python packaging/pack.py --commit <sha> --report bao_cao_ky_thuat.pdf --out <new folder> [--source DIR] [--build-arg X=Y] [--secret ...]

--source takes brok_agent and requirements.txt from a folder instead of a commit (dry runs only). Nothing is called on the model gateway.
"""
import argparse, gzip, hashlib, io, json, re, shutil, subprocess, sys, tarfile, tempfile, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
FROM_HERE = ("submission.json", "Dockerfile", ".dockerignore", "constraints.txt", "README.md")
SECRET = re.compile(rb"sk-[A-Za-z0-9_-]{16,}|VNPTAI_API_KEY\s*=\s*[^\s<]|BEGIN [A-Z ]*PRIVATE KEY")
IMPORT = """
import importlib, importlib.metadata, platform
from harbor.agents.base import BaseAgent
m, c = '%s'.split(':')
cls = getattr(importlib.import_module(m), c)
assert issubclass(cls, BaseAgent), 'the agent must be a BaseAgent'
print('OK', platform.python_version(), 'harbor', importlib.metadata.version('harbor'))
"""
LIMITS = ["--network", "none", "--read-only", "--user", "65534:65534", "--tmpfs", "/tmp:size=1g", "--tmpfs", "/work:size=1g", "-e", "HOME=/work",
          "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--memory", "4g", "--cpus", "2", "-e", "LITELLM_LOCAL_MODEL_COST_MAP=True"]


def run(*args, **kw):
    return subprocess.run([str(a) for a in args], check=True, stdout=subprocess.PIPE, **kw).stdout


def need(ok, what):
    print(("  OK   " if ok else "  FAIL ") + what)
    if not ok:
        sys.exit("STOPPED: the package must not be submitted.")


def sha(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--commit"), a.add_argument("--source", type=Path), a.add_argument("--report", type=Path, required=True)
    a.add_argument("--out", type=Path, required=True), a.add_argument("--tag", default="brok-assistant:v1")
    a.add_argument("--key-file", type=Path, help="JSON file with the real key, only to make sure that it is nowhere in the package")
    a.add_argument("--build-arg", action="append", default=[]), a.add_argument("--secret", action="append", default=[]), a.add_argument("--network")
    a = a.parse_args()
    if bool(a.commit) == bool(a.source):
        sys.exit("Give either --commit or --source.")
    a.out.mkdir(parents=True)
    stage = Path(tempfile.mkdtemp(prefix="goi-nop-"))
    if a.commit:
        with tarfile.open(fileobj=io.BytesIO(run("git", "-C", REPO, "archive", a.commit, "brok_agent", "requirements.txt"))) as t:
            t.extractall(stage, filter="data")
    else:
        shutil.copytree(a.source / "brok_agent", stage / "brok_agent", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        shutil.copy(a.source / "requirements.txt", stage)
    for name in FROM_HERE:
        shutil.copy(HERE / name, stage / name)
    shutil.copy(a.report, stage / "bao_cao_ky_thuat.pdf")

    files = sorted(p for p in stage.rglob("*") if p.is_file())
    names = [p.relative_to(stage).as_posix() for p in files]
    print("Source")
    key = next(iter(json.loads(a.key_file.read_text()).values())).encode() if a.key_file else None
    need(not [n for n in names if re.search(r"\.env|api-keys|__pycache__|\.pyc$|(^|/)tasks/", n)], "no key file, kit file or .pyc by name")
    need(not [n for n, p in zip(names, files) if SECRET.search(p.read_bytes()) or key and key in p.read_bytes()], "no key inside any file" + ("" if key else " (patterns only)"))
    need("harbor==0.27.0" in (stage / "requirements.txt").read_text().split(), "requirements.txt has harbor==0.27.0")
    path = json.loads((stage / "submission.json").read_text())["agent_import_path"]
    pages = int(re.search(rb"Pages:\s+(\d+)", run("pdfinfo", stage / "bao_cao_ky_thuat.pdf"))[1])
    need(pages <= 5, f"report has {pages} pages, at most 5")

    print("Image")
    options = [x for v in a.build_arg for x in ("--build-arg", v)] + [x for v in a.secret for x in ("--secret", v)] + (["--network", a.network] if a.network else [])
    run("docker", "build", "-q", "--platform", "linux/amd64", "--provenance=false", "--sbom=false", *options, "-t", a.tag, stage)
    info = json.loads(run("docker", "image", "inspect", a.tag))[0]
    need(info["Architecture"] == "amd64" and info["Os"] == "linux", "linux/amd64")
    need(info["Config"].get("WorkingDir") == "/harness" and not info["Config"].get("Volumes"), "WORKDIR /harness, no VOLUME")
    said = run("docker", "run", "--rm", *LIMITS, "--entrypoint", "python", a.tag, "-c", IMPORT % path).decode().strip()
    need(re.fullmatch(r"OK 3\.12\.\d+ harbor 0\.27\.0", said), f"import under the limits of round 2: {said}")
    listing = "import hashlib,pathlib;[print(hashlib.sha256(p.read_bytes()).hexdigest(),p) for p in sorted(pathlib.Path('.').rglob('*')) if p.is_file()]"
    inside = dict(reversed(line.split(" ", 1)) for line in run("docker", "run", "--rm", *LIMITS, "--entrypoint", "python", a.tag, "-c", listing).decode().splitlines())

    print("Files to submit")
    target = a.out / "code.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for name, p in zip(names, files):
            entry = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            entry.external_attr, entry.compress_type = 0o100644 << 16, zipfile.ZIP_DEFLATED
            z.writestr(entry, p.read_bytes())
    with zipfile.ZipFile(target) as z:
        zipped = {n: hashlib.sha256(z.read(n)).hexdigest() for n in z.namelist()}
    package = path.split(".")[0] + "/"
    need(inside == {n: h for n, h in zipped.items() if n.startswith(package)}, f"{len(inside)} harness files are the same in code.zip and in the image")
    need({"submission.json", "Dockerfile", "requirements.txt", "README.md", "bao_cao_ky_thuat.pdf"} <= set(zipped), "every required file is at the root of code.zip")
    need(target.stat().st_size < 10**9, f"code.zip {target.stat().st_size / 1e6:.1f} MB, at most 1 GB")
    image = a.out / "image.tar.gz"
    saving = subprocess.Popen(["docker", "save", a.tag], stdout=subprocess.PIPE)
    with open(image, "wb") as raw, gzip.GzipFile("", "wb", 6, raw, 0) as f:
        shutil.copyfileobj(saving.stdout, f, 1 << 20)
    need(saving.wait() == 0, "docker save")
    with tarfile.open(image) as t:
        manifest = json.load(t.extractfile("manifest.json"))
    need(len(manifest) == 1 and manifest[0]["RepoTags"] == [a.tag], f"exactly one image, {a.tag}")
    need(image.stat().st_size < 2 * 10**9, f"image.tar.gz {image.stat().st_size / 1e6:.0f} MB, at most 2 GB")
    sums = "".join(f"{sha(f)}  {f.name}\n" for f in (target, image))
    (a.out / "sha256.txt").write_text(sums)
    print(f"\n{sums}\nSource: {a.commit or a.source}")


if __name__ == "__main__":
    main()

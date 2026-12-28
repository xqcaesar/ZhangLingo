"""Build the Windows x64 download from the current Git commit and verified upstream archives."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
VERSION = "16.1"
SEEDS = {"data/places.json", "data/research_vocab.json"}
EMBED = "python-3.14.11-embed-amd64.zip"
PACKAGES = {
    EMBED: ("https://www.python.org/ftp/python/3.14.11/" + EMBED,
            "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"),
    "pywin32-312-cp314-cp314-win_amd64.whl": ("https://pypi.org/pypi/pywin32/312/json",
            "a4dd3a848290ef724347b19f301045831d8e802fa4464f491b98b1e0a081432e"),
    "pillow-12.0.0-cp314-cp314-win_amd64.whl": ("https://pypi.org/pypi/pillow/12.0.0/json",
            "8dc232e39d409036af549c86f24aed8273a40ffa459981146829a324e0848b4b"),
}


def archive(cache, name):
    url, fingerprint = PACKAGES[name]
    path = cache / name
    if path.is_file():
        data = path.read_bytes()
    else:
        if name.endswith(".whl"):
            with urlopen(url, timeout=30) as response:
                files = json.load(response)["urls"]
            url = next(f["url"] for f in files if f["filename"] == name)
            if not url.startswith("https://files.pythonhosted.org/"):
                raise ValueError("Unrecognized wheel host")
        with urlopen(url, timeout=120) as response:
            data = response.read()
    if sha256(data).hexdigest() != fingerprint:
        raise ValueError("SHA-256 mismatch for " + name)
    if not path.exists():
        path.write_bytes(data)
    return ZipFile(BytesIO(data))


def runtime(out, cache):
    for name in PACKAGES:
        with archive(cache, name) as source:
            for item in source.infolist():
                if item.is_dir():
                    continue
                path = PurePosixPath(item.filename)
                dest = out
                if name != EMBED:
                    if any(part.lower() in {"test", "tests", "demos", "demo"} for part in path.parts):
                        continue
                    if path.suffix in {".chm", ".exe"} or path.parts[0].endswith(".data"):
                        continue
                    dest = out / "Lib/site-packages"
                target = dest / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(source.read(item))
    # Keep the standard library isolated, then let pywin32.pth initialize its DLL paths.
    (out / "python314._pth").write_text("python314.zip\n.\n../app\nimport site\n", encoding="ascii")


def application(folder):
    # Read only committed files. Never copy a running installation or a private data directory.
    snapshot = subprocess.check_output(["git", "archive", "--format=zip", "HEAD"], cwd=ROOT)
    with ZipFile(BytesIO(snapshot)) as sources:
        for name in sources.namelist():
            path = PurePosixPath(name)
            if name.endswith("/"):
                continue
            if name in SEEDS or name.startswith("static/") or (
                len(path.parts) == 1 and path.suffix in {".py", ".pyw", ".ico"}
            ):
                target = folder / "app" / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(sources.read(name))
        if any(not (folder / "app" / seed).is_file() for seed in SEEDS):
            raise ValueError("Missing public seed files")
        build = sources.read("server.py").decode("utf8")
        if f'"build": "{VERSION}"' not in build:
            raise ValueError("Check the version against the committed server")
        instructions = sources.read("packaging/使用说明.txt").decode("utf8")
        (folder / "使用说明.txt").write_text(instructions, encoding="utf-8-sig")
        launcher = folder.parent / "Launcher.cs"
        launcher.write_bytes(sources.read("packaging/Launcher.cs"))
    compiler = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run(
        [str(compiler), "/nologo", "/target:winexe", "/platform:x64", "/optimize+", "/codepage:65001",
         f"/win32icon:{folder / 'app' / 'zhanglingo.ico'}", "/out:ZhangLingo.exe", str(launcher)],
        cwd=folder, check=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Output directory for the ZIP")
    parser.add_argument("--cache", type=Path, help="Verified archive cache, optional")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    destination = args.output / f"ZhangLingo-v{VERSION}-windows-x64.zip"
    with tempfile.TemporaryDirectory(prefix="zhanglingo-build-") as tmp:
        folder = Path(tmp) / "ZhangLingo"
        cache = args.cache or (Path(tmp) / "downloads")
        cache.mkdir(parents=True, exist_ok=True)
        application(folder)
        runtime(folder / "runtime", cache)
        with ZipFile(destination, "w", compression=ZIP_DEFLATED, compresslevel=7) as package:
            for path in sorted(folder.rglob("*")):
                if path.is_file():
                    package.write(path, path.relative_to(folder.parent))
    digest = sha256(destination.read_bytes()).hexdigest()
    destination.with_suffix(".zip.sha256").write_text(f"{digest}  {destination.name}\n", encoding="ascii")
    print(digest, destination)


if __name__ == "__main__":
    main()

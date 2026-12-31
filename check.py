import hashlib, io, json, os, re, subprocess, urllib.request, zipfile

issue = json.load(open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8"))["issue"]
num, body = str(issue["number"]), issue["body"].replace("\r", "")
TMP = "/tmp/upload.zip"


def run(*a):
    subprocess.run(a, check=True)


def field(name):
    m = re.search(r"### " + name + r"\n\n(.*?)(?=\n\n### |\Z)", body, re.S)
    return m.group(1).strip() if m else ""


def check():
    title, version = field("Название")[:60], field("Версия игры")
    assert title and re.fullmatch(r"[0-9A-Za-z.\-]{1,20}", version), "нет названия или неверная версия"
    urls = re.findall(r"https://github\.com/user-attachments/files/\d+/[\w.\-]+", field("Файл"))
    assert urls, "нет файла"
    if len(urls) > 1 or re.search(r"\.\d+of\d+\.zip$", urls[0]):
        parts = {}
        for u in urls:
            m = re.search(r"/upload\.(\d+)of(\d+)\.zip$", u)
            assert m and int(m.group(2)) == len(urls), "перетащите все части сразу"
            parts[int(m.group(1))] = u
        assert len(urls) <= 4 and sorted(parts) == list(range(1, len(urls) + 1)), "перетащите все части сразу"
        urls = [parts[i] for i in sorted(parts)]
    data = b""
    for u in urls:
        with urllib.request.urlopen(u) as r:
            data += r.read((25 << 20) + 1)
        assert len(data) <= 90 << 20, "файл больше 90 МБ"
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        inner = z.infolist()
        if len(inner) == 1 and inner[0].filename.lower().endswith((".jar", ".mrpack")):
            assert inner[0].file_size <= 90 << 20, "файл больше 90 МБ"
            data = z.read(inner[0])
    open(TMP, "wb").write(data)
    with zipfile.ZipFile(TMP) as z:
        names = z.namelist()
        bad = (".exe", ".bat", ".cmd", ".ps1", ".vbs", ".msi", ".scr", ".lnk")
        assert not any(n.lower().endswith(bad) for n in names), "внутри есть программы"
        loader, ext = "", "zip"
        loaders = {"fabric.mod.json": "fabric", "quilt.mod.json": "quilt", "META-INF/neoforge.mods.toml": "neoforge",
                   "META-INF/mods.toml": "forge", "mcmod.info": "forge"}
        mods = [v for k, v in loaders.items() if k in names]
        want = field("Загрузчик").lower()
        if want in loaders.values() and mods:
            assert want in mods, "мод не для этого загрузчика"
            mods = [want]
        found = mods[0] if mods else None
        if found:
            kind, loader, ext = "mod", found, "jar"
        elif "modrinth.index.json" in names:
            kind, ext = "modpack", "mrpack"
            for f in json.loads(z.read("modrinth.index.json"))["files"]:
                assert all(d.startswith("https://cdn.modrinth.com/") for d in f["downloads"]), "в сборке чужие ссылки"
        elif "pack.mcmeta" in names:
            kind = "resourcepack"
        elif any(n.startswith("shaders/") for n in names):
            kind = "shader"
        else:
            raise AssertionError("это не мод, ресурспак, шейдер или сборка")
    assert subprocess.run(["clamscan", "--no-summary", "--max-filesize=200M", "--max-scansize=400M", TMP]).returncode == 0, "антивирус не пропустил файл"
    item = {"kind": kind, "title": title, "file": f"{kind}-{num}.{ext}", "version": version, "loader": loader,
            "author": issue["user"]["login"], "sha1": hashlib.sha1(data).hexdigest()}
    return item, data


def publish(item, data):
    run("git", "config", "user.name", "FiuMods")
    run("git", "config", "user.email", "actions@github.com")
    for _ in range(5):
        run("git", "fetch", "origin", "main")
        run("git", "reset", "--hard", "origin/main")
        os.makedirs("files", exist_ok=True)
        open("files/" + item["file"], "wb").write(data)
        items = json.load(open("index.json", encoding="utf-8")) + [item]
        json.dump(items, open("index.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        run("git", "add", "index.json", "files")
        run("git", "commit", "-m", "add " + item["file"])
        if subprocess.run(["git", "push", "origin", "HEAD:main"]).returncode == 0:
            return
    raise AssertionError("не удалось сохранить, попробуйте ещё раз")


try:
    publish(*check())
    message = "Добавлено! Файл уже виден в лаунчере (через несколько минут)."
except (AssertionError, zipfile.BadZipFile, KeyError, ValueError) as e:
    message = f"Отклонено: {e}"
run("gh", "issue", "close", num, "--comment", message)

import json, os, re, subprocess

event = json.load(open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8"))
issue = event["issue"]
num, user, owner = str(issue["number"]), issue["user"]["login"], event["repository"]["owner"]["login"]
m = re.search(r"### Удалить файл\s+([\w.\-]+)", issue["body"].replace("\r", ""))


def run(*a):
    subprocess.run(a, check=True)


def delete():
    assert m, "не указан файл"
    name = m.group(1)
    run("git", "config", "user.name", "FiuMods")
    run("git", "config", "user.email", "actions@github.com")
    for _ in range(5):
        run("git", "fetch", "origin", "main")
        run("git", "reset", "--hard", "origin/main")
        items = json.load(open("index.json", encoding="utf-8"))
        item = next((i for i in items if i["file"] == name), None)
        assert item, "такого файла нет"
        assert user in (item["author"], owner), "удалить может только автор"
        items.remove(item)
        json.dump(items, open("index.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        run("git", "rm", "--ignore-unmatch", "files/" + item["file"])
        run("git", "add", "index.json")
        run("git", "commit", "-m", "delete " + item["file"])
        if subprocess.run(["git", "push", "origin", "HEAD:main"]).returncode == 0:
            return
    raise AssertionError("не удалось удалить, попробуйте ещё раз")


try:
    delete()
    message = "Удалено! Из лаунчера пропадёт через несколько минут."
except AssertionError as e:
    message = f"Отклонено: {e}"
run("gh", "issue", "close", num, "--comment", message)

"""Tests for update.sh, run in throwaway git repos with fake mise, uv and curl.

Each scenario gets its own bare `origin.git` and clone `work/`, both copied
from a template made once per class. The fakes are /bin/sh scripts on the
front of PATH; their behaviour is set with FAKE_* environment variables.
Every Slack post update.sh makes goes to the fake curl, which logs it, and
must parse as a {"text": ...} JSON object.

UPDATE_SH_SHELL picks the shell that runs update.sh (default /bin/sh), e.g.
UPDATE_SH_SHELL=dash to check it the way CI's /bin/sh runs it.
"""
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHELL = os.environ.get("UPDATE_SH_SHELL", "/bin/sh")

FAKE_MISE = """#!/bin/sh
case "$1" in
    which)
        if [ "$FAKE_MISE" = fail ]; then
            echo "mise ERROR no python installed" >&2
            exit 1
        fi
        echo /usr/bin/true ;;
    --version) echo "mise fake" ;;
    *) echo "unexpected mise call: $*" >&2; exit 99 ;;
esac
"""

FAKE_UV = """#!/bin/sh
if [ "$*" = "--version" ]; then
    echo "uv fake"
elif [ "$*" = "run --quiet python --version" ]; then
    echo "Python fake"
elif [ "$1 $2 $3" = "run --quiet scrape.py" ]; then
    case "$FAKE_SCRAPE" in
        same) ;;
        change) echo "changed $$" >> docs/games.json ;;
        fail) printf '%s\\n' "$FAKE_SCRAPE_MSG"; exit 1 ;;
        *) echo "unknown FAKE_SCRAPE '$FAKE_SCRAPE'" >&2; exit 98 ;;
    esac
elif [ "$*" = "run --quiet commit_message.py docs/games.json" ]; then
    cat > /dev/null
    [ -n "$FAKE_MESSAGE" ] || { echo "no message" >&2; exit 1; }
    printf '%s\\n' "$FAKE_MESSAGE"
else
    echo "unexpected uv call: $*"
    exit 99
fi
"""

FAKE_CURL = """#!/bin/sh
while [ $# -gt 0 ]; do
    if [ "$1" = --data ]; then
        printf '%s\\n' "$2" >> "$FAKE_CURL_LOG"
    fi
    shift
done
exit "${FAKE_CURL_STATUS:-0}"
"""

FAILING_HOOK = "#!/bin/sh\necho 'hook says no' >&2\nexit 1\n"

# A scrape failure message with everything json_string has to deal with.
NASTY_MSG = 'bad "quote" back\\slash\ttab\nsecond line\x01ctrl'


def git_env(home):
    """The environment for git: no user or system config, so a user's
    signing or hooks settings can't change what happens."""
    env = dict(os.environ)
    for key in [k for k in env if k.startswith(("GIT_", "FAKE_"))]:
        del env[key]
    env.update(HOME=home, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_TERMINAL_PROMPT="0")
    env.pop("SLACK_WEBHOOK_URL", None)
    return env


def git(env, *args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, env=env, check=True,
                          capture_output=True, text=True).stdout


def write_script(path, text):
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, 0o755)


def post_text(line):
    """The text of one logged post, checked to be a {"text": ...} object."""
    data = json.loads(line)
    if not (isinstance(data, dict) and list(data) == ["text"]
            and isinstance(data["text"], str)):
        raise AssertionError(f"post isn't {{'text': str}}: {line}")
    return data["text"]


class Repo:
    """One scenario's origin, clone and fake tools."""

    def __init__(self, template, root):
        self.root = root
        self.env = git_env(root)
        self.origin = os.path.join(root, "origin.git")
        self.work = os.path.join(root, "work")
        self.bin = os.path.join(root, "bin")
        self.curl_log = os.path.join(root, "curl.log")
        git(self.env, "clone", "-q", "--bare", template, self.origin)
        git(self.env, "clone", "-q", self.origin, self.work)
        git(self.env, "config", "user.name", "Test", cwd=self.work)
        git(self.env, "config", "user.email", "test@example.invalid", cwd=self.work)
        os.mkdir(self.bin)
        write_script(os.path.join(self.bin, "mise"), FAKE_MISE)
        write_script(os.path.join(self.bin, "uv"), FAKE_UV)
        write_script(os.path.join(self.bin, "curl"), FAKE_CURL)

    def path(self, *parts):
        return os.path.join(self.work, *parts)

    @property
    def marker(self):
        return self.path(".update-failing")

    def set_marker(self):
        open(self.marker, "w").close()

    def hook(self, git_dir, name):
        write_script(os.path.join(git_dir, "hooks", name), FAILING_HOOK)

    def commit_locally(self):
        """A commit in work that origin doesn't have."""
        with open(self.path("docs", "games.json"), "a") as f:
            f.write("local\n")
        git(self.env, "commit", "-q", "-am", "local", cwd=self.work)

    def ahead(self):
        return int(git(self.env, "rev-list", "--count", "@{u}..HEAD",
                       cwd=self.work))

    def origin_commits(self):
        return int(git(self.env, "--git-dir", self.origin, "rev-list",
                       "--count", "HEAD"))

    def origin_message(self):
        return git(self.env, "--git-dir", self.origin, "log", "-1",
                   "--format=%B").strip()

    def write_lock(self, pid, started):
        os.mkdir(self.path(".update.lock"))
        with open(self.path(".update.lock", "pid"), "w") as f:
            f.write(f"{pid} {started}\n")

    def posts(self):
        """The texts of the posts the fake curl has logged."""
        if not os.path.exists(self.curl_log):
            return []
        with open(self.curl_log) as f:
            return [post_text(line) for line in f.read().splitlines()]

    def run(self, env=None, times=1):
        """Run update.sh `times` times, as (exit codes, output, posts): the
        posts made in these runs, each parsed and checked to be a
        {"text": ...} object; their texts are returned."""
        if os.path.exists(self.curl_log):
            os.remove(self.curl_log)
        full_env = dict(self.env,
                        PATH=self.bin + os.pathsep + os.environ.get("PATH", ""),
                        SLACK_WEBHOOK_URL="http://example.invalid",
                        FAKE_CURL_LOG=self.curl_log, FAKE_SCRAPE="same")
        full_env.update(env or {})
        codes, output = [], ""
        for _ in range(times):
            proc = subprocess.run([SHELL, self.path("update.sh")], check=False,
                                  env=full_env,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True, timeout=60)
            codes.append(proc.returncode)
            output += proc.stdout
        return codes, output, self.posts()


def dead_pid(test):
    proc = subprocess.Popen(["sh", "-c", "exit 0"])
    proc.wait()
    try:
        os.kill(proc.pid, 0)
    except ProcessLookupError:
        return proc.pid
    test.skipTest(f"PID {proc.pid} was reused")
    return None


# Each scenario: (name, setup, env, times, expected exit codes, one substring
# per expected post, whether the marker exists afterwards, substrings of the
# output, and an extra check). setup(test, repo) runs before update.sh.
SCENARIOS = [
    ("1 new data pushed", None, {"FAKE_SCRAPE": "change"}, 1, [0], [], False,
     ["Pushed update"],
     lambda t, r: (t.assertEqual(r.origin_commits(), 2),
                   t.assertEqual(git(r.env, "--git-dir", r.origin, "log", "-1",
                                     "--format=", "--name-only").split(),
                                 ["docs/games.json"]))),
    ("2 scrape fails, alerts once", None,
     {"FAKE_SCRAPE": "fail", "FAKE_SCRAPE_MSG": NASTY_MSG}, 2, [1, 1],
     ["update failed at scrape\n" + NASTY_MSG.replace("\t", "").replace("\x01", "")],
     True, ["Failed at scrape"], None),
    ("3 failed alert is retried next run", None,
     {"FAKE_SCRAPE": "fail", "FAKE_SCRAPE_MSG": "x", "FAKE_CURL_STATUS": "22"},
     1, [1], ["update failed at scrape"], False, [], None),
    ("4 updates resumed", lambda t, r: r.set_marker(), {}, 1, [0],
     ["updates resumed"], False, ["No new data"], None),
    ("5 resumed post failing still clears the marker",
     lambda t, r: r.set_marker(), {"FAKE_CURL_STATUS": "22"}, 1, [0],
     ["updates resumed"], False, [], None),
    ("6 mise fails", None, {"FAKE_MISE": "fail"}, 1, [1],
     ["update failed at mise"], True, ["mise install python"], None),
    ("7 pull fails",
     lambda t, r: os.rename(r.origin, r.origin + ".gone"), {}, 1, [1],
     ["update failed at pull"], True, [], None),
    ("8 commit fails",
     lambda t, r: r.hook(os.path.join(r.work, ".git"), "pre-commit"),
     {"FAKE_SCRAPE": "change"}, 1, [1], ["update failed at commit"], True,
     [], None),
    ("9 push fails, local commit kept",
     lambda t, r: r.hook(r.origin, "pre-receive"), {"FAKE_SCRAPE": "change"},
     1, [1], ["update failed at push"], True, [],
     lambda t, r: (t.assertEqual(r.ahead(), 1),
                   t.assertEqual(r.origin_commits(), 1))),
    ("10 stranded commit pushed after a push failure",
     lambda t, r: (r.hook(r.origin, "pre-receive"),
                   t.assertEqual(r.run({"FAKE_SCRAPE": "change"})[0], [1]),
                   os.remove(os.path.join(r.origin, "hooks", "pre-receive"))),
     {}, 1, [0], ["updates resumed"], False,
     ["Pushed 1 earlier unpushed commit(s)", "No new data"],
     lambda t, r: (t.assertEqual(r.ahead(), 0),
                   t.assertEqual(r.origin_commits(), 2))),
    ("11 stranded push still failing during an outage",
     lambda t, r: (r.set_marker(), r.commit_locally(),
                   r.hook(r.origin, "pre-receive")),
     {}, 1, [1], [], True, ["Failed at push"],
     lambda t, r: t.assertEqual(r.ahead(), 1)),
    ("12 lock held by a live run",
     lambda t, r: r.write_lock(os.getpid(), int(time.time())), {}, 1, [0], [],
     False, ["another run is in progress"],
     lambda t, r: t.assertTrue(os.path.isdir(r.path(".update.lock")))),
    ("13 stale lock reclaimed",
     lambda t, r: r.write_lock(dead_pid(t), int(time.time())), {}, 1, [0], [],
     False, ["reclaimed stale lock"],
     lambda t, r: t.assertFalse(os.path.exists(r.path(".update.lock")))),
    ("14 hung run alerts",
     lambda t, r: r.write_lock(os.getpid(), int(time.time()) - 3 * 3600), {},
     1, [1], ["update failed at lock"], True, ["probably hung"],
     lambda t, r: t.assertTrue(os.path.isdir(r.path(".update.lock")))),
    ("15 commit message describes the update", None,
     {"FAKE_SCRAPE": "change", "FAKE_MESSAGE": 'Game 1 "@" WSH\n\nBody $x.'},
     1, [0], [], False, ["Pushed update"],
     lambda t, r: t.assertEqual(r.origin_message(), 'Game 1 "@" WSH\n\nBody $x.')),
    ("16 generic commit message if it can't be described", None,
     {"FAKE_SCRAPE": "change"}, 1, [0], [], False,
     ["using a generic commit message", "Pushed update"],
     lambda t, r: t.assertRegex(r.origin_message(),
                                r"^Update game data \(\d{4}-\d\d-\d\d \d\d:\d\d\)$")),
]


@unittest.skipUnless(shutil.which("git") and os.path.exists("/bin/sh")
                     and shutil.which(SHELL), "needs git and /bin/sh")
class UpdateShTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.tmp = tmp.name
        env = git_env(cls.tmp)
        src = os.path.join(cls.tmp, "src")
        os.makedirs(os.path.join(src, "docs"))
        shutil.copy(os.path.join(ROOT, "update.sh"), src)
        shutil.copy(os.path.join(ROOT, ".gitignore"), src)
        with open(os.path.join(src, "docs", "games.json"), "w") as f:
            f.write('{"season": "20262027", "games": []}\n')
        git(env, "init", "-q", src)
        git(env, "add", "-A", cwd=src)
        git(env, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
            "commit", "-q", "-m", "template", cwd=src)
        cls.template = os.path.join(cls.tmp, "template.git")
        git(env, "clone", "-q", "--bare", src, cls.template)

    def test_scenarios(self):
        for (name, setup, env, times, codes, posts, marker, output,
             check) in SCENARIOS:
            with self.subTest(name):
                root = tempfile.mkdtemp(dir=self.tmp)
                repo = Repo(self.template, root)
                if setup:
                    setup(self, repo)
                got_codes, got_output, got_posts = repo.run(env, times)
                self.assertEqual(got_codes, codes, got_output)
                self.assertEqual(len(got_posts), len(posts),
                                 f"posts {got_posts}\noutput:\n{got_output}")
                for text, expected in zip(got_posts, posts, strict=True):
                    self.assertIn(expected, text)
                self.assertEqual(os.path.exists(repo.marker), marker, got_output)
                for expected in output:
                    self.assertIn(expected, got_output)
                if check:
                    check(self, repo)


if __name__ == "__main__":
    unittest.main()

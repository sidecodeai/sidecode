"""No password, token or key reaches the line under a session's title.

The line is drawn in a list, in the open, for every session of the account at once. What it is made
from is whatever a person or an agent typed, so these are the ways secrets turn up there. The
shapes of real keys are put together here from parts, so that nothing scanning this repository for
leaked ones takes them for one.
"""

from __future__ import annotations

import random
import string
import time

import pytest

from rc_gateway.activity.masking import MASK, mask_secrets
from rc_gateway.activity.wording import MAX_CHARS, plain_text, reply_text, step_text

from .events import handed_to_a_shell

#: A secret with the characters that end a pattern written carelessly.
SECRET = "hunter2-Zk9"
BODY = "aB3dE5gH7jK9mN1pQ3sT5vW7"

IN_A_COMMAND = [
    # Set for one command, whatever the name: nobody can tell which names are secrets.
    "API_KEY={} make deploy",
    "DEBUG=1 DB={} ./run",
    "export PAYMENTS='{}'",
    'PGPASSWORD="{}" psql -h db app',
    "db_pass={} ./run",
    "pw={} ./run",
    "java -Dpass={} -jar app.jar",
    "ansible-playbook site.yml -e 'ansible_become_pass={}'",
    # Options that say what they take.
    "deploy --token {}",
    "deploy --token={} --region eu",
    "tool --db-password '{}' migrate",
    "tool --API-KEY={}",
    "keytool -storepass {} -list",
    "tool --auth {} run",
    "tool -password {}",
    "kubectl create secret generic db --from-literal=pw={}",
    "tailscale up --authkey {}",
    "tool --password $(echo {})",
    "tool --password <(echo {})",
    "tool --password-file=<(echo {}) run",
    # And options that do not.
    "curl -u me:{} https://api.example.com",
    "curl --user=me:{} https://api.example.com",
    "curl -su me:{} https://api.example.com",
    "curl -sSfu me:{} https://api.example.com",
    "curl -s -U me:{} -x proxy:80 https://api.example.com",
    "curl --proxy-user me:{} https://api.example.com",
    "http -a me:{} api.example.com",
    "sshpass -p {} ssh box",
    "sshpass -p{} ssh box",
    "docker login -u me -p {} registry.example.com",
    "mysql -uroot -p{} app",
    "mysqldump --single-transaction -uroot -p{} app > dump.sql",
    "mysql -uroot -p'a&b;{}' app",
    "mongosh -u app -p {} --host db",
    "sqlcmd -S db -U sa -P {} -Q 'select 1'",
    "cqlsh -u app -p {} db",
    "redis-cli -h cache -a {} ping",
    "ldapsearch -x -D cn=admin -w {} -b dc=example",
    "smbclient //box/share -U me%{}",
    "lftp -u me,{} box",
    "sqlplus me/{}@db",
    "nxc smb box -u me -p {}",
    "twine upload -u __token__ -p {} dist/*",
    "sudo useradd -p {} bob",
    "openssl enc -aes-256-cbc -k {} -in a -out b",
    "security add-generic-password -a me -w {}",
    "ssh-keygen -t ed25519 -N {} -f key",
    "ssh-keygen -p -P {0} -N {0} -f key",
    "unzip -P {} archive.zip",
    "zip -rP {} archive.zip docs",
    "7zz a -p{} archive.7z docs",
    "rar a -hp{} archive.rar docs",
    "gh secret set DEPLOY -b {}",
    "gh secret set DEPLOY --body {}",
    "gh secret set DEPLOY --body={}",
    # Headers and cookies.
    "curl -H 'Authorization: Bearer {}' https://api.example.com",
    'curl -H "X-Api-Key: {}" https://api.example.com',
    "curl --header 'X-Whatever: {}' https://api.example.com",
    "curl -H'Private-Token: {}' https://api.example.com",
    "curl -sH 'X-Whatever: {}' https://api.example.com",
    "curl -H X-Whatever: {} https://api.example.com",
    "http api.example.com 'Cookie: session={}'",
    # Bodies, queries and addresses.
    """curl -d '{{"user": "me", "password": "{}"}}' https://api.example.com""",
    """curl -d '{{"access_token":"{}"}}' https://api.example.com""",
    """curl -d '{{"db_pass":"{}"}}' https://api.example.com""",
    """curl -d '{{"pw": "{}"}}' https://api.example.com""",
    """ssh box "curl -H \\"X-Whatever: {0}\\" -d '{{\\"password\\":\\"{0}\\"}}' x.com" -v""",
    "curl -d 'user=me&password={}' https://api.example.com",
    "curl api.example.com/v1/items?key={}",
    "git clone https://me:{}@git.example.com/app.git",
    "git clone https://{}@git.example.com/app.git",
    "psql postgres://app:{}@db.internal:5432/app",
    "scp me:{}@box:/etc/hosts .",
    # On standard input and as arguments.
    "echo {} | sudo -S reboot",
    "echo {} | sudo -kS reboot",
    "printf {} | docker login --password-stdin registry.example.com",
    "echo root:{} | chpasswd",
    "echo {} | gh auth login --with-token",
    "echo {} | gh secret set DEPLOY",
    "echo {} | docker secret create deploy -",
    "echo -n {} | base64",
    "wc -c <<< {}",
    "gh auth login --with-token <<< {}",
    "docker login -u me --password-stdin registry.example.com <<< {}",
    "sudo -S <<< {} reboot",
    "htpasswd -bn me {}",
    "openssl passwd -6 {}",
    "openssl rsa -passin pass:{} -in key.pem",
    "aws configure set aws_secret_access_key {}",
    "npm config set //registry.example.com/:_authToken {}",
    "redis-cli CONFIG SET requirepass {}",
    "git config --global user.password {}",
    "poetry config pypi-token.pypi {}",
    "rclone config create remote s3 secret_access_key {}",
    "set -gx DB_PASS {}",
    "setx DB_PASS {}",
    "ngrok config add-authtoken {}",
    "poetry config http-basic.example me {}",
    "bw unlock {}",
    """psql -c "alter user app with password '{}'" """,
    """mysql -e "create user app identified by '{}'" """,
    """mysql -e "alter user app identified with caching_sha2_password by '{}'" """,
    """mysql -e "SET PASSWORD FOR app = '{}'" """,
]

KEYS = [
    "sk-" + BODY,
    "sk-" + "proj-" + BODY,
    "sk" + "_live_" + BODY,
    "ghp" + "_" + BODY,
    "github" + "_pat_" + BODY,
    "glpat" + "-" + BODY,
    "xoxb" + "-1234-" + BODY,
    "npm" + "_" + BODY,
    "hf" + "_" + BODY,
    "whsec" + "_" + BODY,
    "AK" + "IA" + "ABCDEFGH12345678",
    "AI" + "za" + BODY,
    "ya29" + "." + BODY,
    "ey" + "JhbGciOi." + BODY + ".sig",
    "RC-" + "7K2M-9QXA",
    "0f8fad5b-d9cb-469f-a165-70867728950e",
    BODY,
    "9f86d081884c7d659a2feaa0c55ad015",
]


@pytest.mark.parametrize("command", IN_A_COMMAND)
def test_a_secret_in_a_command_is_masked(command: str) -> None:
    line = step_text("shell", command.format(SECRET))
    assert "hunter2" not in line
    assert MASK in line or "://" in command, line


@pytest.mark.parametrize("command", IN_A_COMMAND)
def test_a_command_handed_to_a_shell_is_masked_like_any_other(command: str) -> None:
    """Codex hands every command to one, and writes a quote between its double quotes as \\"."""
    plain = command.format(SECRET)
    line = step_text("shell", plain)
    assert step_text("shell", handed_to_a_shell(plain)) == line
    assert step_text("shell", f"/bin/zsh -lc {plain}") == line


def test_a_secret_set_in_powershell_is_masked() -> None:
    assert step_text("shell", f'$env:DB_PASS = "{SECRET}"') == f"$env:DB_PASS = {MASK}"


@pytest.mark.parametrize("key", KEYS)
@pytest.mark.parametrize("around", ["{}", "use {} here", "deploy({})", "`{}`", "用{}登录", "x={}"])
def test_what_looks_like_a_key_is_masked_wherever_it_stands(key: str, around: str) -> None:
    for line in (reply_text(around.format(key)), step_text("other", around.format(key))):
        assert key not in line
        assert key[8:] not in line
        assert MASK in line


def test_the_words_around_a_secret_stay() -> None:
    kept = {
        "deploy --token abc --region eu": f"deploy --token {MASK} --region eu",
        "API_KEY=abc make deploy": f"API_KEY={MASK} make deploy",
        "curl -H 'Authorization: Bearer abcdef' -H 'Accept: text/html' example.com": (
            f"curl -H 'Authorization: {MASK}' -H 'Accept: text/html' example.com"
        ),
        "mysql -uroot -pabc app": f"mysql -uroot -p{MASK} app",
        "curl api.example.com/items?page=2&key=abc": (
            f"curl api.example.com/items?page={MASK}&key={MASK}"
        ),
        "gh auth login --with-token <<< abc && gh repo list": (
            f"gh auth login --with-token <<< {MASK} && gh repo list"
        ),
        "echo abc | docker login -u me --password-stdin registry.example.com": (
            f"echo {MASK} | docker login -u me --password-stdin registry.example.com"
        ),
        "tool --password <(echo abc) --region eu": f"tool --password {MASK} --region eu",
        "redis-cli CONFIG SET requirepass abc && ls": (
            f"redis-cli CONFIG SET requirepass {MASK} && ls"
        ),
    }
    assert {line: mask_secrets(line) for line in kept} == kept


@pytest.mark.parametrize(
    "line",
    [
        "pytest tests/test_auth.py -k refresh",
        "sort -k 2 names.txt",
        "git push -u origin ui-data",
        "python -u server.py",
        "mkdir -p build/out",
        "tar -xzf archive.tar.gz",
        "cat ~/.ssh/id_ed25519.pub",
        "npm run build -- --mode=production",
        "xcodebuild -scheme App -destination 'platform=macOS'",
        "if [ $a == $b ]; then echo same; fi",
        "date -u +%H:%M:%S",
        "docker run -u 1000:1000 image",
        "docker exec -u root:root web ls",
        "docker pull image:tag@sha256:0c5d46",
        "unzip -p archive.zip README.md",
        "gh auth login --with-token < token.txt",
        "tool --auth && ls",
        "security find-identity -v -p codesigning",
        "security find-generic-password -s app -w | pbcopy",
        "grep -rn password tests/test_auth2.py",
        "Renamed `token_expiry_window_seconds` in the config.",
        "Updated test_the_refresh_token_is_reused_until_it_expires.",
        "Merged feature/session-list-activity-line into main.",
        "rm -rf Sources/SessionList/Rows/Activity/Resources/Images2",
        "Bumped the version from 1.24.0 to 1.24.2",
        "Released 2026-12-23T10:15:00Z",
    ],
)
def test_ordinary_lines_are_left_alone(line: str) -> None:
    assert mask_secrets(line) == line


def test_most_random_strings_as_long_as_a_key_are_told_from_names() -> None:
    """Not all of them: nothing about a string proves it random. The lengths real keys have are
    caught nine times in ten, and the names of files and functions are not."""
    pick = random.Random(7)

    def caught(alphabet: str, length: int) -> float:
        lines = ["".join(pick.choices(alphabet, k=length)) for _ in range(1000)]
        return sum(mask_secrets(line) == MASK for line in lines) / len(lines)

    assert caught(string.ascii_letters + string.digits, 32) > 0.9
    assert caught(string.ascii_letters + string.digits, 40) > 0.9
    assert caught("0123456789abcdef", 32) > 0.95
    assert caught(string.ascii_letters + string.digits + "+/", 40) > 0.9


def test_a_secret_is_masked_before_the_line_is_cut() -> None:
    """Half a key is still a key."""
    for filler in range(MAX_CHARS - 40, MAX_CHARS + 10):
        line = plain_text(f"{'x ' * (filler // 2)}--token {SECRET}{BODY} and more words after it")
        assert "hunt" not in line
        assert len(line) <= MAX_CHARS


@pytest.mark.parametrize(
    "piece",
    [
        '"',
        "'",
        "\\",
        "`a",
        "=",
        "a:",
        "a-",
        "_a",
        "*a ",
        "**a",
        "[a](b",
        "x://",
        "https://a@",
        "--token-",
        "token",
        "mysql-",
        "login ",
        "echo ",
        "set ",
        "-H ",
        "eyJ",
        "?a=",
        "A=",
        "pass:",
        "openssl -k ",
        "secret set ",
        "cd 'a'b",
        "password is ",
        "密码是",
        "> ",
        "- ",
        '\\"',
        "$(",
        "<(",
        "--key-",
        "--key-a:",
        "password a",
        "password a ",
        "password for a ",
        "password to ",
        "password is now ",
        "token: a",
        "密码",
        "密码已",
        "从",
        "use a ",
        "from a to ",
        "config token",
        "curl -s",
        "curl -sH a: ",
        "7z -p",
        "7z;",
        "'7z -p;",
        "echo a|",
        "login / ",
        "PIN ",
    ],
)
def test_no_line_a_device_can_send_takes_long(piece: str) -> None:
    """The gateway reads these on the loop that serves everyone."""
    line = piece * (4000 // len(piece))
    for read in (
        reply_text,
        plain_text,
        lambda text: step_text("shell", text),
        lambda text: step_text("search", text),
    ):
        best = min(_seconds(read, line) for _ in range(3))
        assert best < 0.1, f"{piece!r} took {best:.3f} s"


def _seconds(read: object, line: str) -> float:
    began = time.perf_counter()
    read(line)  # type: ignore[operator]
    return time.perf_counter() - began

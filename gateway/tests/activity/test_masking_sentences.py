"""A secret given away in a sentence never reaches the line, in either language.

What stands between its name and the secret varies without end, and the worst a rule can do is to
take one of those words for the secret: the line looks masked and shows it. So whatever is masked
here is the secret and nothing else.
"""

from __future__ import annotations

import pytest

from rc_gateway.activity.masking import MASK
from rc_gateway.activity.wording import plain_text, reply_text

SECRET = "hunter2-Zk9"

GIVEN_AWAY = [
    "The password is {}.",
    "Your new password {} works now.",
    "Password: {}",
    "Use the API key: {} from now on.",
    "I set password={} in the config.",
    "Sign in with `password = {}` and try again.",
    "The header was Authorization: Bearer {}",
    'The body has "secret": "{}" in it.',
    "Set DB_PASSWORD to {}.",
    "Set `PAYMENTS_KEY` to `{}` in .env",
    "`DB_PASSWORD` is set to `{}` now.",
    "db_password: {}",
    "Password changed to {}",
    "I set the password to {}, so sign in again.",
    "The admin password has been changed to {}",
    "The new password will be {}",
    "The password for bob is {}",
    "The password of the root account was reset to {}.",
    "Changed the password from old-{0} to {0}.",
    "Token: {}",
    "The secret is {}",
    "Credentials: admin:{}",
    "Sign in with admin / {}",
    "Use {} as the password.",
    "The password is \u201c{}\u201d.",
    "I made the user bob (password {}).",
    "数据库密码是{}\uff0c请尽快修改。",
    "密码\uff1a{}",
    "请用密码{}登录。",
    "已把密钥改成 {}。",
    "密码已设置为 {}",
    "密码已重置为 {}\uff0c请重新登录。",
    "密码现在是 {}",
    "密码设置成{}。",
    "密码\uff08{}\uff09",
    "密码「{}」",
    "密码是\u201c{}\u201d。",
    "密码 → {}",
    "已将密码从 old-{0} 改为 {0}。",
    "password 是 {}",
    "DB_PASSWORD 已改为 {}",
]

NAMES = [
    "the password",
    "DB_PASSWORD",
    "`db_password`",
    "the password for bob",
    "the password of the `root` account",
    "the password for the admin user on db1",
    "the password for 10.0.0.5:5432",
    "the password (root)",
    "the password you asked for",
    "the private key passphrase",
    "your API key",
    "the token",
    "密码",
    "密码我先帮你",
    "密码\uff08root 用户\uff09",
    "密钥",
]
LINKS = [
    ": ",
    "\uff1a",
    " = ",
    " -> ",
    " → ",
    " to ",
    " as ",
    " is ",
    " is now ",
    " is set to ",
    " was reset to ",
    " has been changed to ",
    " will be ",
    " 是 ",
    "改为 ",
    " 已重置为",
    "现在是 ",
]


@pytest.mark.parametrize("sentence", GIVEN_AWAY)
def test_a_secret_in_a_reason_a_question_an_error_or_a_reply_is_masked(sentence: str) -> None:
    for read in (plain_text, reply_text):
        line = read(sentence.format(SECRET))
        assert "hunter2" not in line
        assert MASK in line


@pytest.mark.parametrize("verb", ["", "Set ", "I changed "])
@pytest.mark.parametrize("link", LINKS)
@pytest.mark.parametrize("name", NAMES)
def test_the_secret_is_masked_and_not_a_word_before_it(name: str, link: str, verb: str) -> None:
    assert plain_text(f"{verb}{name}{link}{SECRET}") == f"{verb}{name}{link}{MASK}"


@pytest.mark.parametrize("word", ["hunter", "postgres"])
def test_a_password_that_is_a_word_is_masked_where_one_is_given_away(word: str) -> None:
    for sentence in ("Password: {}", "I set the password to {}", "DB_PASSWORD 已改为 {}"):
        assert plain_text(sentence.format(word)) == sentence.format(MASK)


@pytest.mark.parametrize(
    ("line", "masked"),
    [
        ("Your PIN is 482913", f"Your PIN is {MASK}"),
        ("OTP: 482913", f"OTP: {MASK}"),
        ("The recovery code is 48291377", f"The recovery code is {MASK}"),
        ("验证码是 482913\uff0c五分钟内有效。", f"验证码是 {MASK}\uff0c五分钟内有效。"),
    ],
)
def test_a_number_that_signs_someone_in_is_masked(line: str, masked: str) -> None:
    assert plain_text(line) == masked


@pytest.mark.parametrize(
    "line",
    [
        "Reset password: users get an email",
        "The password is wrong.",
        "The password for bob is wrong.",
        "Password is required",
        "Password changed to meet the new policy.",
        "I changed the password field to optional",
        "Password is 8+ characters",
        "The password is 12 characters long.",
        "A password is 8 to 128 characters",
        "The password column is varchar(255)",
        "The password (401) and the code (409) are checked in turn.",
        "The password you asked for is not in the vault",
        "Password for 10.0.0.5:5432 is missing",
        "Bearer tokens are refreshed a minute early.",
        "Basic authentication is off.",
        "Basic TypeScript setup is done.",
        "Added a basic README.md",
        "Add basic OAuth2 flow",
        "Set keyboard shortcuts back to the defaults.",
        "Set keyboard focus back to the composer",
        "Set token expiry to 60 seconds",
        "Set key bindings in settings.json",
        "The key is missing from the table.",
        "The API key is not set.",
        "API key is NOT set",
        "API key is now stored in the keychain",
        "The token is valid for 60 minutes.",
        "The token is a JWT signed with HS256.",
        "Token is 64 characters",
        "Token: refreshed 2 times",
        "The secret is base64-encoded.",
        "All tests pass: 42/42",
        "Tokens now expire on the monotonic clock, 60 s early.",
        "Rotate the API key and the access key every 90 days.",
        "Sign in with GitHub / Google",
        "Use it as the password",
        "The exit code is 137",
        "密码是必填项。",
        "密码重置功能已完成",
        "密码改为 12 位",
        "密码长度改为 12 位",
        "密码强度要求改为 8\u201364 位",
        "密码已经帮你改好了",
        "密码\uff08password\uff09是必填项",
        "令牌\uff08JWT\uff09每小时刷新",
        "密钥\uff08Ed25519\uff09已生成",
        "修复令牌 TTL 的计算\uff0c密钥 ID 不变。",
    ],
)
def test_a_sentence_that_gives_nothing_away_is_left_alone(line: str) -> None:
    assert plain_text(line) == line

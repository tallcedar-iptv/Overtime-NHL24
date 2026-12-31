"""Text from logs and files, made safe to show an AI: no home folder, user or computer name, e-mail, IP address or token.

The rules follow app/logs_ctl.scrub (kept separate so this package does not import the Logs window, which writes a zip),
and add tokens: API keys, bearer tokens and long secrets in key=value form."""
import os
import platform
import re

EMAIL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
IPV4 = re.compile(r'(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\d.])')
USERS = re.compile(r'(?i)(?<![\w])([a-z]:[\\/]+(?:users|documents and settings)[\\/]+)[^\\/\s"\'<>|]+')
TOKENS = (
    re.compile(r'\b(?:sk|pk|rk)-[A-Za-z0-9_-]{16,}'),                       # OpenAI, DeepSeek, Anthropic style keys
    re.compile(r'\b(?:ghp|gho|ghu|ghs|ghr|github_pat)_[A-Za-z0-9_]{20,}'),   # GitHub
    re.compile(r'(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{12,}'),
    re.compile(r'(?i)\b((?:api[_-]?key|token|secret|password|passwd|auth)["\']?\s*[:=]\s*["\']?)[^\s"\'&,;]{6,}'),
)
MIN_NAME = 3


def scrub(text):
    """`text` without what names the player or opens their accounts."""
    text = EMAIL.sub('<email>', text)
    for i, pattern in enumerate(TOKENS):
        text = pattern.sub((lambda m: m.group(1) + '<token>') if i == 3 else '<token>', text)
    home = os.path.expanduser('~')
    if len(home) > 3:
        parts = re.split(r'[\\/]+', home)
        text = re.sub(r'(?:\\\\|[\\/])'.join(map(re.escape, parts)), '<home>', text, flags=re.I)
    text = USERS.sub(r'\1<user>', text)
    for name, mark in ((os.environ.get('USERNAME') or '', '<user>'), (os.path.basename(home), '<user>'),
                       (platform.node(), '<pc>')):
        if len(name) >= MIN_NAME:
            text = re.sub(rf'(?<!\w){re.escape(name)}(?!\w)', mark, text, flags=re.I)
    return IPV4.sub('<ip>', text)


# The folder after Users or home in any path (C:\Users\x, \\server\share\Users\x, \Users\x, /home/x), spaces and all when a
# separator follows it; before FOLDERS, which keeps a path's last part as the file's name
USER_FOLDER = re.compile(r'(?i)(?<=[\\/])((?:users|documents and settings|home)[\\/]+)'
                         r'(?:[^\\/\r\n"\'<>|]+(?=[\\/])|[^\\/\s"\'<>|]+)')
# The folders of a path (a file's own name stays): C:\..., \\server\..., and on Linux /home/..., /Users/..., /root/..., /mnt/...
FOLDERS = re.compile(r'(?:(?<![\w])[A-Za-z]:[\\/]|\\\\[^\\/\s]+[\\/])(?:(?:<user>|[^\\/\r\n"<>|])*[\\/])*'
                     r'|(?<![\w.~])/(?:home|Users|root|mnt|media)/(?:(?:<user>|[^/\r\n"<>|])*/)*')


def scrub_paths(text):
    """`text` as scrub() leaves it, and without the folders of any path: for log lines a player sends to an AI."""
    return scrub(FOLDERS.sub('<path>/', USER_FOLDER.sub(r'\1<user>', text)))

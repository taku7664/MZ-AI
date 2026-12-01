"""Install mz-ai and store its per-user switch in Codex's global instructions."""

import argparse
import os
from pathlib import Path
import re
import tempfile


ROOT = Path(__file__).resolve().parents[1]
PREFIX = "- [mz-ai] mz-always = "
RULES = {
    "true": PREFIX + "true — 개인 채팅은 도구 쓰기 전 첫 멘트부터 mz-ai 커뮤 반말. 착수는 한 문장. high·strong이면 요청에서 걸리는 대목을 밈으로 세게 받아치면서 첫 동작까지 붙여 끝낸다. 뒤에 ‘~볼게/할게’로 계획을 다시 예고하는 문장은 뺀다. 브리핑은 결론부터, 외부 산출물과 이번 답변의 지정 문체는 요청대로.",
    "false": PREFIX + "false — 일반 대화는 평소 문체를 쓴다. 커뮤 말투를 직접 요청한 답변에만 mz-ai를 적용한다.",
}
FREQUENCY = {
    "low": "장면 셋 중 하나에 드립.",
    "medium": "장면 셋 중 둘에 드립.",
    "high": "기대와 결과가 엇갈리거나 삽질한 장면마다 드립. 짧은 브리핑도 그런 장면 하나면 한 방.",
}
STRENGTH = {
    "mild": "욕 없이 장면을 가볍게 비튼다.",
    "strong": "제일 어이없는 장면엔 급발진 한 줄을 실제로 쓴다. 상황을 대사나 비유로 꺾고 거기에 ‘ㅅㅂ’이나 ‘개같이’ 같은 센 표현을 붙인다.",
}
PACKAGE = ("SKILL.md", "tone-candidates.json", "references/*.md", "research/*.md",
           "scripts/*.py", "workflow/*.md", "workflow/*.py")


def replace_file(path, data):
    if path.is_file() and path.read_bytes() == data:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as staged:
        tmp = Path(staged.name)
    try:
        tmp.write_bytes(data)
        if path.exists():
            tmp.chmod(path.stat().st_mode)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def preference(home, choice, prefix=PREFIX, rules=RULES, default="false"):
    override = home / "AGENTS.override.md"
    path = override if override.is_file() and override.read_bytes().strip() else home / "AGENTS.md"
    data = path.read_bytes() if path.exists() else b""
    # Preserve BOM, unrelated Markdown, and the user's newline convention.
    bom = b"\xef\xbb\xbf" if data.startswith(b"\xef\xbb\xbf") else b""
    source = data[len(bom):].decode("utf-8")
    matches = list(re.finditer("^" + re.escape(prefix) + r"[^\r\n]*", source, re.MULTILINE))
    if len(matches) > 1:
        raise ValueError(f"중복된 설정 {prefix}: {path}")
    current = default
    if matches:
        line = matches[0].group()
        current = line[len(prefix):].partition(" ")[0]
        if current not in rules:
            raise ValueError(f"알 수 없는 설정값 {prefix}{current}")
    if choice is not None:
        if matches:
            match = matches[0]
            source = source[:match.start()] + rules[choice] + source[match.end():]
        else:
            nl = "\r\n" if "\r\n" in source else "\n"
            separator = "" if not source or source.endswith(("\n", "\r")) else nl
            source += separator + rules[choice] + nl
        replace_file(path, bom + source.encode("utf-8"))
        return choice, True
    return current, bool(matches)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("install", "status", "true", "false", "frequency", "strength"))
    parser.add_argument("value", nargs="?")
    args = parser.parse_args()
    command = args.command
    choices = {"frequency": FREQUENCY, "strength": STRENGTH}.get(command)
    if choices is not None and args.value not in choices:
        parser.error(f"{command}: {', '.join(choices)}")
    if choices is None and args.value is not None:
        parser.error(f"{command} takes no value")
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser().resolve()
    if command == "install":
        destination = home / "skills" / "mz-ai"
        for pattern in PACKAGE:
            for src in sorted(ROOT.glob(pattern)):
                replace_file(destination / src.relative_to(ROOT), src.read_bytes())
    if command in RULES:
        preference(home, command)
    value, configured = preference(home, None)
    if command == "install" and configured:
        preference(home, value)
    print(f"mz-always = {value}" + ("" if configured else " (미설정 기본값)"))
    for key, options, default in (("frequency", FREQUENCY, "high"), ("strength", STRENGTH, "strong")):
        prefix = f"- [mz-ai] mz-{key} = "
        lines = {k: f"{prefix}{k} — mz-ai가 적용된 답변에서 {v}" for k, v in options.items()}
        current, saved = preference(home, args.value if key == command else None, prefix, lines, default)
        if (command == "true" and not saved) or (command == "install" and saved):
            preference(home, current, prefix, lines, default)
        print(f"mz-{key} = {current}")
    if command == "install":
        print("설치 대화에서 00-setup.md의 질문카드로 선택을 받으세요.")


if __name__ == "__main__":
    main()

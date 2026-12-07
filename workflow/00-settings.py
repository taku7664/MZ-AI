"""Install mz-ai and manage personal settings for Codex or Claude Code."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_roles import build


DEFAULTS = {"always": "false", "frequency": "high", "strength": "strong", "madness": "normal"}
FREQUENCY = {
    "low": "드립이 어울리는 독립 장면 중 ⅓을 골라 친다. 소수는 올림.",
    "medium": "드립이 어울리는 독립 장면 중 ⅔를 골라 친다. 소수는 올림.",
    "high": "드립이 어울리는 장면마다 반응한다. 평범한 질문도 한 장면이다. 여유가 있으면 뜻이 맞는 밈 두세 개를 대사와 설명에 엮는다.",
}
STRENGTH = {
    "mild": "욕설·욕 초성·거친 비하 표현을 빼고 순한 말로 친다. 광기가 높아도 이 제한을 지킨다.",
    "strong": "드립을 치는 장면 중 제일 어이없는 대목에 ‘ㅅㅂ’, ‘존나’, ‘미친’ 같은 거친 말을 실제로 쓴다. 상황·물건·내 삽질에만 붙인다.",
}
MADNESS = {
    "off": "상황극과 과장 없이 커뮤 말투로 짧게 반응한다. 밈은 사실에 붙여 쓴다.",
    "normal": "장면에서 웃긴 지점 하나를 골라 짧은 비유나 한마디로 한 번 비튼다.",
    "extreme": "관찰에서 시작해 자문자답이나 사물 의인화로 한 번 급발진한다. 반응과 밈을 이어 치고 핵심 한 줄에서 호흡을 끊는다.",
    "unhinged": (
        "광기 최대. 첫 줄에 답과 반응을 같이 박고 제일 웃긴 장면을 짧은 썰로 키운다. "
        "자문자답으로 모순을 짚고 사물 의인화로 대사를 붙인다. 멀쩡한 설명에서 점층적으로 급발진하고, "
        "독백·한 줄 문단으로 호흡을 바꾼다. 밈은 앞말을 받아 연쇄로 치고 마지막엔 앞의 소재를 다른 의미로 회수한다(콜백). "
        "자유롭게 풀 수 있는 두 문장 이상 답변은 비유 한 줄로 끝내지 않는다. 실제로 사물이나 상황에 한마디를 시키고 그 말에 받아친 뒤, 앞의 소재를 뒤집어 마무리한다. 소재·순서·화자는 매번 장면에서 뽑는다. 단답·형식 지정은 그대로 지킨다. "
        "예컨대 자동 저장을 직접 켜야 한다면 ‘자동 저장은 설정에서 켜야 함. 엄… 자동이라며? “저는 저장 담당이고요.” 그럼 넌 누가 켜는데? “고객님이요.” 아 예? 나도 자동화 팀이었네ㅋㅋㅋ’ "
        "예시는 리듬만 참고한다. 사실은 보존한다. 사물 대사는 농담임이 분명해야 하고 실제 발언·사건·수치·원인·검증 결과는 꾸미지 않는다."
    ),
}
CONTROLS = {"frequency": FREQUENCY, "strength": STRENGTH, "madness": MADNESS}
SETTING = re.compile(r"^- \[mz-ai\] mz-(" + "|".join(DEFAULTS) + r") = (\S*)")
PACKAGE = ("SKILL.md", "tone-candidates.json", "research/*.md",
           "scripts/*.py", "workflow/*.md", "workflow/*.py")
ORIGIN = ".mz-source.json"
VOICE_ANCHOR = re.compile(r"^- \*\*말투:\*\*")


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


def setting_line(key, value, root, excerpt):
    if key == "always":
        detail = "일반 대화는 평소 문체를 쓴다. 커뮤 말투를 직접 요청한 답변에만 mz-ai를 적용한다."
        if value == "true":
            skill = (root / "SKILL.md").read_text(encoding="utf-8")
            voice = re.search(r"^## 채팅 문체\n(.+?)(?=^## |\Z)", skill, re.MULTILINE | re.DOTALL)
            if not voice or not voice[1].strip():
                raise ValueError("SKILL.md의 채팅 문체 지침을 확인하세요.")
            detail = ("개인 채팅은 첫 안내·진행·정정·최종 답변까지 mz-ai 커뮤 말투(존댓말 대신 음슴체 서술, 받아치는 대목은 반말 대사). "
                      + " ".join(voice[1].split()) + " " + excerpt
                      + ". 산출물과 이번 답변의 지정 문체는 요청대로.")
    else:
        detail = "mz-ai가 적용된 답변에서 " + CONTROLS[key][value]
    return f"- [mz-ai] mz-{key} = {value} — {detail}"


def prepare_settings(home, command, value, root, excerpt, target):
    override = home / "AGENTS.override.md"
    if target == "claude":
        path = home / "CLAUDE.md"
    else:
        path = override if override.is_file() and override.read_bytes().strip() else home / "AGENTS.md"
    data = path.read_bytes() if path.exists() else b""
    bom = b"\xef\xbb\xbf" if data.startswith(b"\xef\xbb\xbf") else b""
    source = data[len(bom):].decode("utf-8")
    lines = source.splitlines(keepends=True)
    positions = {}
    values = DEFAULTS.copy()
    choices = {"always": ("true", "false"), **CONTROLS}
    fence = ""
    anchor = None
    for index, line in enumerate(lines):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line.rstrip("\r\n"))
        if marker:
            token, tail = marker.groups()
            if not fence and (token[0] == "~" or "`" not in tail):
                fence = token
            elif fence and token.startswith(fence) and not tail.strip():
                fence = ""
            continue
        if fence:
            continue
        if anchor is None and VOICE_ANCHOR.match(line):
            anchor = index
        match = SETTING.match(line)
        if match:
            key, current = match.groups()
            if key in positions or current not in choices[key]:
                raise ValueError(f"{path}: mz-{key} 설정이 중복되었거나 값이 올바르지 않습니다.")
            positions[key] = index
            values[key] = current

    changes = {}
    if command in ("true", "false"):
        changes["always"] = command
        if command == "true":
            changes.update({k: values[k] for k in CONTROLS})
    elif command in CONTROLS:
        changes[command] = value
    elif command == "install":
        changes = {key: values[key] for key in positions}
        if values["always"] == "true":
            changes.update({k: values[k] for k in CONTROLS})
    newline = "\r\n" if "\r\n" in source else "\n"
    if anchor is not None and (changes or positions):
        # Keep the switch beside the profile's own tone rule so it is read as the chat voice,
        # not as the tail of an unrelated checklist.
        block = []
        for key in DEFAULTS:
            if key in changes:
                block.append(setting_line(key, changes[key], root, excerpt) + newline)
            elif key in positions:
                block.append(lines[positions[key]].rstrip("\r\n") + newline)
        for i in sorted(positions.values(), reverse=True):
            del lines[i]
            if i < anchor:
                anchor -= 1
        if not lines[anchor].endswith(("\r", "\n")):
            lines[anchor] += newline
        lines[anchor + 1:anchor + 1] = block
        values.update(changes)
        return path, bom + "".join(lines).encode("utf-8"), values, "always" in positions or "always" in changes
    additions = []
    for key, choice in changes.items():
        replacement = setting_line(key, choice, root, excerpt)
        if key in positions:
            i = positions[key]
            lines[i] = replacement + lines[i][len(lines[i].rstrip("\r\n")):]
        else:
            additions.append(replacement + newline)
    if additions and fence:
        lines = additions + lines  # An unterminated example consumes everything after it.
    elif additions:
        if lines and not lines[-1].endswith(("\r", "\n")):
            lines[-1] += newline
        lines.extend(additions)
    values.update(changes)
    return path, bom + "".join(lines).encode("utf-8"), values, "always" in positions or "always" in changes


def text_digest(data):
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def from_repo_history(root, relative_path, digest):
    # Older releases have no installation receipt. Compare only published source versions.
    if not (root / ".git").exists():
        return False
    try:
        revisions = subprocess.check_output(
            ["git", "log", "--diff-filter=AM", "--format=%H", "--", relative_path], cwd=root, stderr=subprocess.DEVNULL)
        for revision in revisions.decode("ascii").splitlines():
            body = subprocess.check_output(
                ["git", "show", revision + ":" + relative_path], cwd=root, stderr=subprocess.DEVNULL)
            if text_digest(body) == digest:
                return True
    except (OSError, subprocess.CalledProcessError):
        pass
    return False


def install(root, destination, receipt, references, target):
    source_dict = root / "tone-candidates.json"
    installed_dict = destination / source_dict.name
    digest = text_digest(source_dict.read_bytes())
    if installed_dict.is_file():
        current = text_digest(installed_dict.read_bytes())
        baseline = receipt.get("dictionary_sha256")
        if current != digest and current != baseline and (baseline or not from_repo_history(root, source_dict.name, current)):
            raise ValueError(f"설치본 사전에 별도 수정이 있습니다. 두 원본을 대조해 보강분을 보존한 뒤 업데이트하세요.\n{installed_dict}\n{source_dict}")
    for name, body in references.items():
        source = root / "references" / name
        if not source.is_file() or source.read_text(encoding="utf-8") != body:
            raise ValueError(f"원본에서 python scripts/build_roles.py를 먼저 실행하세요: {name}")
    for pattern in PACKAGE:
        for src in sorted(root.glob(pattern)):
            replace_file(destination / src.relative_to(root), src.read_bytes())
    for name in references:
        relative = Path("references") / name
        replace_file(destination / relative, (root / relative).read_bytes())
    retired = ("workflow/01-gate.md", "workflow/02-facts.md", "workflow/03-scene.md",
               "workflow/04-expression.md", "workflow/05-review.md", "references/research.md",
               "references/reaction.md", "references/action.md", "references/diagnosis.md",
               "references/judgment.md", "references/outcome.md", "references/spelling.md")
    for relative in retired:
        old = destination / relative
        if not (root / relative).exists() and old.is_file() and not old.is_symlink():
            if from_repo_history(root, relative, text_digest(old.read_bytes())):
                old.unlink()
    metadata = {"source": str(root), "dictionary_sha256": digest, "target": target}
    replace_file(destination / ORIGIN, (json.dumps(metadata, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=("codex", "claude"),
                        help="원본에서는 기본 codex, 설치본에서는 설치한 앱")
    parser.add_argument("command", choices=("install", "status", "true", "false", *CONTROLS))
    parser.add_argument("value", nargs="?")
    args = parser.parse_args()
    command = args.command
    choices = CONTROLS.get(command)
    if choices is not None and args.value not in choices:
        parser.error(f"{command}: {', '.join(choices)}")
    if choices is None and args.value is not None:
        parser.error(f"{command} takes no value")
    homes = {
        "codex": Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser().resolve(),
        "claude": Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude").expanduser().resolve(),
    }
    destinations = {app: (base / "skills" / "mz-ai").resolve() for app, base in homes.items()}
    if destinations["claude"] == destinations["codex"]:
        parser.error("두 앱의 mz-ai 설치 경로가 같습니다. 설정 폴더를 분리하세요.")
    installed = next((name for name, dest in destinations.items() if dest == ROOT), None)
    if (ROOT / ORIGIN).is_file() and not installed:
        parser.error("설치본과 현재 설정 경로가 다릅니다. CODEX_HOME 또는 CLAUDE_CONFIG_DIR을 확인하세요.")
    if installed and args.target and installed != args.target:
        parser.error("다른 앱을 변경하려면 원본 저장소에서 --target을 지정하세요.")
    target = args.target or installed or "codex"
    home = homes[target]
    root = ROOT
    destination = home / "skills" / "mz-ai"
    receipt = {}
    metadata = destination / ORIGIN
    if metadata.is_file():
        receipt = json.loads(metadata.read_text(encoding="utf-8"))
        if receipt.get("target", target) != target:
            parser.error("설치 기록의 앱과 요청 대상이 다릅니다.")
    if command == "install":
        if target == "claude" and not metadata.is_file() and destination.is_dir() and any(destination.iterdir()):
            parser.error("기존 Claude Code mz-ai 폴더의 출처를 확인할 수 없어 덮어쓰지 않습니다.")
        if root == destination.resolve():
            if not receipt.get("source"):
                parser.error("원본 mz-ai 저장소에서 install을 실행하세요.")
            root = Path(receipt["source"]).resolve()
            if root == destination.resolve() or not (root / "tone-candidates.json").is_file():
                parser.error("기록된 원본이 이동했습니다. 원본 mz-ai 저장소에서 install을 실행하세요.")
    references, excerpt = build(root) if command in ("true", "install") else ({}, "")
    path, content, values, configured = prepare_settings(home, command, args.value, root, excerpt, target)
    if command == "install":
        install(root, destination, receipt, references, target)
    if command != "status" and (content or path.exists()):
        replace_file(path, content)
    print(f"mz-target = {target}")
    for key, current in values.items():
        suffix = " (미설정 기본값)" if key == "always" and not configured else ""
        print(f"mz-{key} = {current}{suffix}")
    if command == "install" and not configured:
        print("설치 대화에서 00-setup.md의 질문카드로 선택을 받으세요.")


if __name__ == "__main__":
    main()

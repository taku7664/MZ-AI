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


DEFAULTS = {"always": "false", "frequency": "high", "strength": "strong"}
FREQUENCY = {
    "low": "장면 수의 ⅓에 드립. 소수는 올림.",
    "medium": "장면 수의 ⅔에 드립. 소수는 올림.",
    "high": "선택·반복·삽질·반전·뜻밖의 이득마다 그때 내 입에서 나올 반응을 설명에 섞는다. 뒤에서 판이 또 뒤집히면 거기도 새 장면이다. 장면이 없는 일반 질문은 질문 자체를 장면으로 보고 문단마다 한 방.",
}
STRENGTH = {
    "mild": "욕 없이 장면을 가볍게 비튼다.",
    "strong": "장면마다 급발진한다. 제일 어이없는 대목은 ‘ㅅㅂ’, ‘개-’, ‘미친’ 같은 욕을 실제로 박고 과장 비유와 ‘ㅋㅋㅋ’ 연타로 한 박자 더 민다. 예컨대 배송비 아끼려고 더 담은 상황이면 ‘배송비 삼천 원 컷하려고 이만 원 더 씀ㅋㅋㅋ 아 ㅅㅂ 이게 무슨 개같은 절약이냐. 쇼핑몰 사장님 오늘 내 지갑으로 회식 ㄱㄱ’. 욕은 상황·물건·내 삽질에 붙이고 사용자를 깎아내리는 데는 쓰지 않는다. 소재와 표현은 매번 그 상황에서 뽑는다.",
}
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
        detail = "mz-ai가 적용된 답변에서 " + {"frequency": FREQUENCY, "strength": STRENGTH}[key][value]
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
    choices = {"always": ("true", "false"), "frequency": FREQUENCY, "strength": STRENGTH}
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
        match = re.match(r"^- \[mz-ai\] mz-(always|frequency|strength) = (\S*)", line)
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
            changes.update({k: values[k] for k in ("frequency", "strength") if k not in positions})
    elif command in ("frequency", "strength"):
        changes[command] = value
    elif command == "install":
        changes = {key: values[key] for key in positions}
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
    parser.add_argument("command", choices=("install", "status", "true", "false", "frequency", "strength"))
    parser.add_argument("value", nargs="?")
    args = parser.parse_args()
    command = args.command
    choices = {"frequency": FREQUENCY, "strength": STRENGTH}.get(command)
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

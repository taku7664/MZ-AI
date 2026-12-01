"""조사용 원본에서 호출할 때 읽을 역할별 사전을 만든다."""

import json
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TITLES = {
    "reaction": "반응", "action": "동작", "diagnosis": "진단",
    "judgment": "평가", "outcome": "결말", "spelling": "야민정음",
}


def render_entry(entry, weight, default):
    forms = [entry["표현"], *entry.get("표기변형", [])]
    label = " / ".join(forms)
    if weight != default:
        label += f" ({weight})"
    return f"- **{label}** — {entry['쓰는때']}"


def render_spelling(entry):
    lines = [entry["선택"], ""]
    for rule in entry["규칙"]:
        lines.append(f"- {rule['글자꼴']} · {', '.join(rule['용례'])}")
    for form, usage in entry["고정형"].items():
        lines.append(f"- {form} · {usage}")
    return lines + ["", entry["예시"]]


def main():
    data = json.loads((ROOT / "tone-candidates.json").read_text(encoding="utf-8-sig"))
    entries = {entry["번호"]: entry for entry in data["후보"]}
    roles = data["역할"]
    assigned = Counter(number for group in roles.values() for number in group)
    if (len(entries) != len(data["후보"]) or set(roles) != set(TITLES)
            or assigned != Counter(entries.keys())):
        raise ValueError("각 후보 번호에는 역할 하나가 필요합니다.")
    default = data["가중치"]["기본"]
    weights = {}
    if type(default) is not int or default < 1:
        raise ValueError("기본 가중치는 양의 정수여야 합니다.")
    for label, numbers in data["가중치"]["번호별예외"].items():
        weight = int(label)
        if weight < 1:
            raise ValueError(f"가중치는 양의 정수여야 합니다: {label}")
        for number in numbers:
            if number not in entries or number in weights:
                raise ValueError(f"가중치의 후보 번호가 없거나 중복됩니다: {number}")
            weights[number] = weight
    for scene, numbers in data["장면묶음"].items():
        if set(numbers).difference(entries) or len(set(numbers)) != len(numbers):
            raise ValueError(f"장면의 후보 번호가 없거나 중복됩니다: {scene}")
    outputs = {}
    for role, numbers in roles.items():
        lines = [f"# {TITLES[role]}", ""]
        if role == "spelling":
            for number in numbers:
                weight = weights.get(number, default)
                if weight != default:
                    lines.extend([f"가중치 {weight} (모든 변형이 공유).", ""])
                lines.extend(render_spelling(entries[number]))
        else:
            for number in numbers:
                lines.append(render_entry(entries[number], weights.get(number, default), default))
        outputs[role] = "\n".join(lines) + "\n"
    for role, body in outputs.items():
        (ROOT / "references" / f"{role}.md").write_text(body, encoding="utf-8")


if __name__ == "__main__":
    main()

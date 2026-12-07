"""원본 하나에서 상시 발췌와 장면별 읽기용 사전을 만든다."""

import json
from collections import Counter
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]
TITLES = {
    "filler": "추임새", "accent": "강조·호흡",
    "connector": "연결", "pattern": "조합형",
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


def validate(data, entries):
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
    scenes = data["장면묶음"]
    if set(scenes) != set(data["장면정보"]):
        raise ValueError("장면별 이름과 흐름을 확인하세요.")
    shared = set(roles["filler"] + roles["accent"] + roles["connector"])
    exposed = set()
    for scene, numbers in scenes.items():
        if not re.fullmatch("[a-z][a-z0-9_-]*", scene) or not numbers:
            raise ValueError(f"잘못된 장면 이름 또는 빈 장면: {scene}")
        if set(numbers).difference(entries) or len(set(numbers)) != len(numbers):
            raise ValueError(f"장면의 후보 번호가 없거나 중복됩니다: {scene}")
        exposed.update(numbers)
    routes = {}
    for key, destinations in data["범용배치"].items():
        if (key != str(int(key)) or len(set(destinations)) != len(destinations)
                or len(destinations) < 2 or not set(destinations) <= scenes.keys()):
            raise ValueError(f"범용 표현에 서로 다른 유효 장면을 두 곳 이상 지정하세요: {key}")
        routes[int(key)] = destinations
    if (shared & exposed or set(routes) != entries.keys() - (shared | exposed)
            or set(roles["spelling"]) != set(scenes["spelling"])
            or any("spelling" in v for v in routes.values())
            or any(set(ns) & set(roles["spelling"]) for k, ns in scenes.items() if k != "spelling")):
        raise ValueError("공통 전용·범용배치·장면묶음은 겹치지 않게 배정하고 야민정음은 전용 장면에만 두세요.")
    pinned = data["상시선택"]
    if not set(pinned) <= routes.keys() or len(pinned) != len(set(pinned)):
        raise ValueError("상시선택은 범용배치에 있는 번호를 중복 없이 지정하세요.")
    common = shared.union(pinned)
    local = {key: list(numbers) for key, numbers in scenes.items()}
    for number, destinations in routes.items():
        if number not in common:
            for key in destinations:
                local[key].append(number)
    # 상시 후보도 장면별 추천에서는 실제 쓰임을 따른다.
    allowed = {key: shared.union(ns, (n for n in pinned if key in routes[n])) for key, ns in local.items()}
    for key, targets in data["추천후속"].items():
        if (key != str(int(key)) or int(key) not in entries or not targets
                or len(set(targets)) != len(targets)):
            raise ValueError(f"추천 조합의 시작 번호나 후속 목록을 확인하세요: {key}")
        for target in targets:
            if isinstance(target, str) and target.strip() and not target.isdigit():
                continue
            if type(target) is not int or target not in entries:
                raise ValueError(f"추천 조합의 후속 후보가 없습니다: {target}")
            pair = {int(key), target}
            if len(pair) < 2 or not (pair <= common or any(pair <= ns for ns in allowed.values())):
                raise ValueError(f"한 장면에서 연결할 수 없는 조합: {key} → {target}")
    return weights, common, local, allowed


def build(root):
    data = json.loads((root / "tone-candidates.json").read_text(encoding="utf-8-sig"))
    entries = {entry["번호"]: entry for entry in data["후보"]}
    roles = data["역할"]
    default = data["가중치"]["기본"]
    weights, common, local, allowed = validate(data, entries)

    def weight(number):
        return weights.get(number, default)

    def label(number):
        form = entries[number]["표현"]
        return form if weight(number) == default else f"{form}×{weight(number)}"

    def followups(scene=None):
        available = common if scene is None else allowed[scene]
        pairs = []
        for key, targets in data["추천후속"].items():
            number = int(key)
            if number not in available:
                continue
            choices = []
            for target in targets:
                if scene is not None and number in common and (isinstance(target, str) or target in common):
                    continue  # Already present in the common recommendations.
                if isinstance(target, str):
                    choices.append(target)
                elif target in available:
                    choices.append(entries[target]["표현"])
            if choices:
                pairs.append(entries[number]["표현"] + " → " + " / ".join(choices))
        return pairs

    groups = []
    common_lines = ["# 공통 표현", ""]
    for role, members in roles.items():
        selected = sorted((n for n in members if n in common), key=weight, reverse=True)
        if selected:
            groups.append(TITLES[role] + "(" + ",".join(map(label, selected)) + ")")
            common_lines.extend(["## " + TITLES[role], ""])
            common_lines.extend(render_entry(entries[n], weight(n), default) for n in selected)
            common_lines.append("")
    rules = [
        "말문·판단·반론·동의·재확인·정정에 추임새가 맞으면 엄(엄…, 엄?) 우선. 추임새·강조·연결은 밈에서 뺀다.",
        "조합형엔 실제 대상·동작을 넣는다. 뜻·수위·흐름이 맞는 역할 내 동급은 ×순(기본 1).",
        "직전 밈은 뒤로, 추임새는 도배만 피한다. 후속어는 선택이며 추가 조회하지 않는다.",
    ]
    combos = followups()
    combos.extend(word + " → " + " / ".join(options) for word, options in data["연결어"].items())
    flow = " · ".join(data["공통흐름"])
    routes = " / ".join(f"{info['이름']}={key}" for key, info in data["장면정보"].items())
    route = "필요할 때만 mz-ai의 references/scenes/<키>.md 하나를 연다. " + routes
    excerpt = " ".join(groups + rules + [flow + ".", "추천 " + " · ".join(combos) + ".", route])
    excerpt = excerpt.replace(" → ", "→").replace(" / ", "/").replace(" · ", " | ")

    combo_lines = ["# 표현 연결", "", *rules, "", flow, "", *("- " + pair for pair in combos)]
    outputs = {"common.md": "\n".join(common_lines), "combo.md": "\n".join(combo_lines) + "\n"}
    for key, numbers in local.items():
        scene = data["장면정보"][key]
        lines = ["# " + scene["이름"], "", scene["흐름"]]
        for role, members in roles.items():
            selected = [n for n in numbers if n in members]
            if not selected:
                continue
            if role == "spelling":
                lines.append("")
            else:
                lines.extend(["", "## " + TITLES[role], ""])
            for number in sorted(selected, key=weight, reverse=True):
                lines.append(render_entry(entries[number], weight(number), default))
                if role == "spelling":
                    lines.extend(["", *render_spelling(entries[number])])
        pairs = followups(key)
        if pairs:
            lines.extend(["", "## 이 장면의 추천 조합", "", *("- " + pair for pair in pairs)])
        outputs[f"scenes/{key}.md"] = "\n".join(lines) + "\n"
    return outputs, excerpt


def main():
    outputs, _ = build(ROOT)
    for name, body in outputs.items():
        path = ROOT / "references" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")


if __name__ == "__main__":
    main()

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class SkillTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.source = Path(temp.name) / "source"
        self.home = Path(temp.name) / "profile"
        self.claude = Path(temp.name) / "claude"
        self.home.mkdir()
        self.instructions = self.home / "AGENTS.md"
        self.installed = self.home / "skills" / "mz-ai"
        self.source.mkdir()
        for folder in ("workflow", "references", "research", "scripts"):
            shutil.copytree(ROOT / folder, self.source / folder)
        for file in ("SKILL.md", "tone-candidates.json"):
            shutil.copyfile(ROOT / file, self.source / file)

    def invoke(self, script, *args, root=None, success=True):
        result = subprocess.run(
            [sys.executable, "-B", str((root or self.source) / script), *args],
            cwd=self.home, capture_output=True, encoding="utf-8",
            env=dict(os.environ, CODEX_HOME=str(self.home), CLAUDE_CONFIG_DIR=str(self.claude), PYTHONUTF8="1"),
        )
        self.assertEqual(result.returncode == 0, success, result.stderr)
        return result.stdout

    def settings(self, *args, **kwargs):
        return self.invoke("workflow/00-settings.py", *args, **kwargs)

    def test_claude_install_and_update_are_isolated(self):
        self.settings("install")
        self.settings("true")
        self.settings("strength", "mild")
        original = self.instructions.read_bytes()
        installed = self.claude / "skills/mz-ai"
        profile = self.claude / "CLAUDE.md"
        self.assertIn("미설정 기본값", self.settings("--target", "claude", "install"))
        self.assertFalse(profile.exists())
        self.assertIn("mz-target = claude", self.settings("status", root=installed))
        for p in (self.source / "references").rglob("*.md"):
            self.assertEqual(p.read_bytes(), (installed / p.relative_to(self.source)).read_bytes())
        self.assertEqual((installed / "SKILL.md").read_bytes(), (self.source / "SKILL.md").read_bytes())
        override = self.claude / "AGENTS.override.md"
        override.write_bytes(b"ignored")
        prefix = b"\xef\xbb\xbf# Personal\r\n@local.md\r\n"
        profile.write_bytes(prefix)
        self.settings("true", root=installed)
        self.settings("frequency", "low", root=installed)
        self.settings("strength", "mild", root=installed)
        self.settings("madness", "unhinged", root=installed)
        saved = profile.read_bytes()
        self.assertTrue(saved.startswith(prefix))
        self.assertIn("엄×5", saved.decode("utf-8"))
        self.assertIn(b"mz-frequency = low", saved)
        self.assertIn(b"mz-strength = mild", saved)
        self.assertIn(b"mz-madness = unhinged", saved)
        self.settings("install", root=installed)
        self.assertEqual(profile.read_bytes(), saved)
        self.settings("false", "--target", "claude")
        self.assertNotIn("엄×5", profile.read_text(encoding="utf-8"))
        self.assertEqual(override.read_bytes(), b"ignored")
        self.assertFalse((self.claude / "AGENTS.md").exists())
        self.assertEqual(self.instructions.read_bytes(), original)
        self.assertFalse((self.home / "CLAUDE.md").exists())

    def test_claude_wrong_target_and_shared_homes_stop_before_writes(self):
        self.settings("--target", "claude", "install")
        installed = self.claude / "skills/mz-ai"
        self.settings("--target", "codex", "true", root=installed, success=False)
        self.claude = self.home
        self.settings("--target", "claude", "install", success=False)
        self.assertFalse(self.instructions.exists())
        self.assertFalse(self.installed.exists())

    def test_claude_unmanaged_skill_and_edited_dictionary_are_preserved(self):
        installed = self.claude / "skills/mz-ai"
        installed.mkdir(parents=True)
        skill = installed / "SKILL.md"
        skill.write_bytes(b"existing")
        self.settings("--target", "claude", "install", success=False)
        self.assertEqual(skill.read_bytes(), b"existing")
        skill.unlink()
        self.settings("--target", "claude", "install")
        path = installed / "tone-candidates.json"
        path.write_bytes(b"local edit")
        self.settings("--target", "claude", "install", success=False)
        self.assertEqual(path.read_bytes(), b"local edit")

    def test_invalid_late_setting_preserves_profile_and_package(self):
        initial = b"- [mz-ai] mz-strength = wrong\n"
        self.instructions.write_bytes(initial)
        for command in ("true", "install"):
            self.settings(command, success=False)
            self.assertEqual(self.instructions.read_bytes(), initial)
            self.assertFalse(self.installed.exists())

    def test_fenced_examples_are_preserved(self):
        example = b"\xef\xbb\xbf# examples\r\n````md\r\n```\r\n- [mz-ai] mz-always = true\r\n````\r\n"
        self.instructions.write_bytes(example)
        self.assertIn("false (미설정 기본값)", self.settings("status"))
        self.settings("false")
        self.assertTrue(self.instructions.read_bytes().startswith(example))
        self.assertNotIn("미설정", self.settings("status"))

    def test_unclosed_fence_and_active_override(self):
        override = self.home / "AGENTS.override.md"
        example = b"~~~md\n- [mz-ai] mz-always = false"
        override.write_bytes(example)
        self.settings("true")
        self.assertFalse(self.instructions.exists())
        self.assertTrue(override.read_bytes().endswith(example))
        self.assertIn("mz-always = true", self.settings("status"))

    def test_update_syncs_all_chat_voice_paragraphs_only_when_enabled(self):
        skill = self.source / "SKILL.md"
        self.settings("true")
        skill.write_text("# 스킬\n\n## 채팅 문체\n\n첫 안내 규칙.\n\n결과 본문 규칙.\n\n## 관리\n\n설치 전용 규칙.\n", encoding="utf-8")
        self.settings("install")
        active = self.instructions.read_text(encoding="utf-8")
        self.assertIn("첫 안내 규칙. 결과 본문 규칙.", active)
        self.assertNotIn("설치 전용 규칙.", active)
        self.settings("false")
        self.settings("install")
        self.assertNotIn("결과 본문 규칙.", self.instructions.read_text(encoding="utf-8"))

    def test_always_excerpt_tracks_dictionary_and_is_removed_when_off(self):
        path = self.source / "tone-candidates.json"
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        data["장면묶음"]["surprise"].reverse()
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        self.settings("true")
        active = self.instructions.read_text(encoding="utf-8")
        self.assertIn("추임새(엄×5", active)
        self.assertIn("엄→근데/잠만", active)
        self.assertIn("놀람·이상 징후=surprise", active)
        self.assertNotIn("뭔데 이거", active)
        data["상시선택"].append(145)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        self.invoke("scripts/build_roles.py")
        self.settings("install")
        self.assertIn("뭔데 이거", self.instructions.read_text(encoding="utf-8"))
        self.assertNotIn("**뭔데 이거**", (self.installed / "references/scenes/surprise.md").read_text(encoding="utf-8"))
        self.settings("false")
        self.assertNotIn("엄×5", self.instructions.read_text(encoding="utf-8"))

    def test_settings_sit_under_profile_tone_rule(self):
        profile = ("## 사용자 설정\r\n\r\n- **대화 언어:** 한국어\r\n- **말투:** 사용자가 지정한 문체를 따른다.\r\n"
                   "- **사용자 호칭:** 빡대리\r\n\r\n```md\r\n- **말투:** 예시\r\n```\r\n\r\n### 개선 지침\r\n\r\n- 기존 규칙.\r\n"
                   "- [mz-ai] mz-strength = mild — 예전 위치\r\n")
        self.instructions.write_bytes(profile.encode("utf-8"))
        self.settings("true")
        lines = self.instructions.read_bytes().decode("utf-8").split("\r\n")
        tone = lines.index("- **말투:** 사용자가 지정한 문체를 따른다.")
        self.assertTrue(lines[tone + 1].startswith("- [mz-ai] mz-always = true"))
        self.assertTrue(lines[tone + 2].startswith("- [mz-ai] mz-frequency = high"))
        self.assertTrue(lines[tone + 3].startswith("- [mz-ai] mz-strength = mild"))
        self.assertTrue(lines[tone + 4].startswith("- [mz-ai] mz-madness = normal"))
        self.assertEqual(lines[tone + 5], "- **사용자 호칭:** 빡대리")
        self.assertEqual(sum("[mz-ai]" in line for line in lines), 4)
        self.assertEqual(lines[-2], "- 기존 규칙.")
        self.settings("install")
        before = self.instructions.read_bytes()
        self.assertEqual(before.decode("utf-8").split("\r\n")[tone + 3][:30], lines[tone + 3][:30])
        self.settings("install")
        self.assertEqual(self.instructions.read_bytes(), before)
        self.settings("false")
        lines = self.instructions.read_bytes().decode("utf-8").split("\r\n")
        self.assertTrue(lines[tone + 1].startswith("- [mz-ai] mz-always = false"))
        self.assertIn("mz-strength = mild", self.settings("status"))

    def test_madness_is_independent_and_survives_reinstall(self):
        self.settings("true")
        self.settings("frequency", "low")
        self.settings("strength", "mild")
        for level in ("off", "normal", "extreme", "unhinged"):
            out = self.settings("madness", level)
            for expected in ("always = true", "frequency = low", "strength = mild", "madness = " + level):
                self.assertIn(expected, out)
            active = self.instructions.read_text(encoding="utf-8")
            self.assertEqual(active.count("[mz-ai] mz-madness ="), 1)
            self.assertIn("욕설·욕 초성", active)
            self.assertNotIn("문단마다", active)
            self.assertNotIn("장면마다 급발진", active)
            self.assertEqual("광기 최대" in active, level == "unhinged")
        for term in ("자문자답", "사물 의인화", "점층적", "콜백", "호흡", "연쇄", "사실은 보존", "한마디를 시키고", "단답·형식 지정"):
            self.assertIn(term, active)
        self.settings("false")
        self.assertIn("mz-madness = unhinged", self.settings("install"))
        self.assertIn("mz-always = false", self.settings("status", root=self.installed))
        self.settings("true", root=self.installed)
        self.assertEqual(active, self.instructions.read_text(encoding="utf-8"))

    def test_legacy_profile_migrates_only_on_write_and_keeps_examples(self):
        initial = ("~~~\n- [mz-ai] mz-madness = extreme\n~~~\n"
                   "- [mz-ai] mz-always = true — old\n- [mz-ai] mz-strength = mild — old\n"
                   "- [mz-ai] mz-frequency = medium — old\n")
        self.instructions.write_text(initial, encoding="utf-8")
        self.assertIn("mz-madness = normal", self.settings("status"))
        self.assertEqual(initial, self.instructions.read_text(encoding="utf-8"))
        self.settings("install")
        updated = self.instructions.read_text(encoding="utf-8")
        self.assertTrue(updated.startswith(initial.split("- [mz-ai] mz-always")[0]))
        for value in ("mz-strength = mild", "mz-frequency = medium", "mz-madness = normal"):
            self.assertEqual(updated.count(value), 1)
        self.settings("install")
        self.assertEqual(updated, self.instructions.read_text(encoding="utf-8"))

    def test_madness_only_and_invalid_settings(self):
        self.settings("madness", "off")
        saved = self.instructions.read_bytes()
        self.assertNotIn(b"mz-always", saved)
        self.settings("madness", "invalid", success=False)
        self.assertEqual(saved, self.instructions.read_bytes())
        for bad in (b"off", b"invalid"):
            data = saved + b"- [mz-ai] mz-madness = " + bad + b"\n"
            self.instructions.write_bytes(data)
            self.settings("install", success=False)
            self.assertEqual(data, self.instructions.read_bytes())
            self.assertFalse(self.installed.exists())

    def test_update_from_installation_uses_source_and_keeps_choices(self):
        self.settings("install")
        self.settings("true")
        self.settings("frequency", "low")
        self.settings("strength", "mild")
        source_file = self.source / "references/scenes/failure.md"
        path = self.source / "tone-candidates.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["장면정보"]["failure"]["흐름"] = "새 원본"
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        self.invoke("scripts/build_roles.py")
        status = self.settings("install", root=self.installed)
        self.assertEqual(source_file.read_bytes(), (self.installed / "references/scenes/failure.md").read_bytes())
        for expected in ("always = true", "frequency = low", "strength = mild"):
            self.assertIn(expected, status)

    def test_installed_dictionary_edits_survive_update(self):
        self.settings("install")
        path = self.installed / "tone-candidates.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["후보"][0]["쓰는때"] = "설치본에서 따로 보강"
        local_copy = json.dumps(data, ensure_ascii=False).encode("utf-8")
        path.write_bytes(local_copy)
        self.invoke("scripts/build_roles.py", root=self.installed)
        rendered = (self.installed / "references/common.md").read_bytes()
        self.assertIn("설치본에서 따로 보강", rendered.decode("utf-8"))
        self.settings("install", success=False)
        self.assertEqual(path.read_bytes(), local_copy)
        self.assertEqual((self.installed / "references/common.md").read_bytes(), rendered)
        (self.source / path.name).write_bytes(local_copy)
        self.invoke("scripts/build_roles.py")
        self.settings("install")
        self.assertEqual((self.installed / "references/common.md").read_bytes(), rendered)

    def test_bad_indexes_fail_before_any_role_is_written(self):
        path = self.source / "tone-candidates.json"
        original = path.read_text(encoding="utf-8")
        sentinel = self.source / "references/common.md"
        sentinel.write_bytes(b"keep this")
        for key, group, number in (("가중치", "2", 99999), ("가중치", "2", 2),
                                   ("장면묶음", "failure", 99999), ("추천후속", "2", 99999),
                                   ("장면묶음", "failure", 2)):
            with self.subTest(key=key, number=number):
                data = json.loads(original)
                groups = data[key]["번호별예외"] if key == "가중치" else data[key]
                groups.setdefault(group, []).append(number)
                path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                self.invoke("scripts/build_roles.py", success=False)
                self.assertEqual(sentinel.read_bytes(), b"keep this")

    def test_scene_combos_only_use_available_followups(self):
        self.invoke("scripts/build_roles.py")
        folder = self.source / "references/scenes"
        surprise = (folder / "surprise.md").read_text(encoding="utf-8")
        failure = (folder / "failure.md").read_text(encoding="utf-8")
        self.assertIn("어라라 → 이게 왜 됨", surprise)
        self.assertNotIn("이게 왜 됨", failure)
        self.assertIn("입구컷 → 어림도 없지 / ㄲㅂ", failure)
        self.assertIn("레전드 갱신", surprise)
        self.assertIn("레전드 갱신", failure)
        self.assertNotIn("엄 / 엄…", surprise)
        self.assertNotIn("이게 되네", failure)
        self.assertIn("숫자+트 → ㄲㅂ", failure)
        self.assertIn("숫자+트 → 이게 되네", (folder / "success.md").read_text(encoding="utf-8"))

    def test_scope_and_exposure_are_independent(self):
        self.invoke("scripts/build_roles.py")
        refs = self.source / "references"
        common = (refs / "common.md").read_text(encoding="utf-8")
        scenes = {p.stem: p.read_text(encoding="utf-8") for p in (refs / "scenes").glob("*.md")}
        for label in ("냅다", "어찌저찌", "행동·결과+각", "딸깍"):
            self.assertIn("- **" + label, common)
            self.assertFalse(any("- **" + label in s for s in scenes.values()))
        for label, expected in {
            "날먹": {"success", "comparison", "progress"},
            "의문의 1승": {"success", "comparison"},
            "해치웠나?": {"success", "waiting"},
            "그돈씨": {"comparison"}, "범인 검거": {"diagnosis"},
            "난가?": {"mistake", "conversation"}, "야민정음": {"spelling"},
        }.items():
            self.assertNotIn("- **" + label, common)
            self.assertEqual({k for k, s in scenes.items() if "- **" + label in s}, expected)
        self.settings("true")
        active = self.instructions.read_text(encoding="utf-8")
        self.assertIn("추임새·강조·연결은 밈에서 뺀다", active)
        self.assertIn("냅다→딸깍/찍먹", active)
        self.assertIn("폼 미쳤다×2", active)
        self.assertIn("야무지다", active)
        self.assertNotIn("그돈씨", active)

    def test_invalid_routes_and_impossible_combos_are_rejected(self):
        path = self.source / "tone-candidates.json"
        original = path.read_text(encoding="utf-8")
        for change in (
            lambda d: d["상시선택"].append(158),
            lambda d: d["범용배치"].update({"75": ["progress"]}),
            lambda d: d["범용배치"]["75"].append("missing"),
            lambda d: d["장면묶음"]["progress"].append(75),
            lambda d: d["장면묶음"]["progress"].append(116),
            lambda d: d["추천후속"].update({"158": [71]}),
            lambda d: d["추천후속"].update({"158": [8]}),
        ):
            data = json.loads(original)
            change(data)
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            self.invoke("scripts/build_roles.py", success=False)

    def test_weight_changes_only_reorder_candidates_in_their_role(self):
        path = self.source / "tone-candidates.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["가중치"]["번호별예외"]["6"] = [157]
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        self.invoke("scripts/build_roles.py")
        surprise = (self.source / "references/scenes/surprise.md").read_text(encoding="utf-8")
        self.assertIn("## 평가\n\n- **레전드 갱신 (6)**", surprise)
        self.settings("true")
        active = self.instructions.read_text(encoding="utf-8")
        self.assertNotIn("레전드 갱신×6", active)
        self.assertIn("평가(폼 미쳤다×2,ㄹㅈㄷ×2", active)
        self.assertIn("추임새(엄×5", active)

    def test_stale_scene_stops_install_before_writes(self):
        (self.source / "references/scenes/failure.md").write_bytes(b"outdated")
        self.settings("install", success=False)
        self.assertFalse(self.installed.exists())
        self.assertFalse(self.instructions.exists())

    def test_generated_reference_contents(self):
        for copy in (self.source / "references").rglob("*.md"):
            copy.unlink()
        self.invoke("scripts/build_roles.py")
        for original in (ROOT / "references").rglob("*.md"):
            self.assertEqual(original.read_text(encoding="utf-8"),
                             (self.source / original.relative_to(ROOT)).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

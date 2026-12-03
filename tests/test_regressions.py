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
            env=dict(os.environ, CODEX_HOME=str(self.home), PYTHONUTF8="1"),
        )
        self.assertEqual(result.returncode == 0, success, result.stderr)
        return result.stdout

    def settings(self, *args, **kwargs):
        return self.invoke("workflow/00-settings.py", *args, **kwargs)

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
        data["장면묶음"] = {"당황": [2, 1, 3, 4]}
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        self.settings("true")
        self.assertIn("당황(엄…×5, 아 예?, 아뇨아뇨아뇨×2)", self.instructions.read_text(encoding="utf-8"))
        data["장면묶음"]["당황"] = [1]
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        self.settings("install")
        self.assertIn("당황(아 예?)", self.instructions.read_text(encoding="utf-8"))
        self.settings("false")
        self.assertNotIn("사전 발췌", self.instructions.read_text(encoding="utf-8"))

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
        self.assertEqual(lines[tone + 4], "- **사용자 호칭:** 빡대리")
        self.assertEqual(sum("[mz-ai]" in line for line in lines), 3)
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

    def test_update_from_installation_uses_source_and_keeps_choices(self):
        self.settings("install")
        self.settings("true")
        self.settings("frequency", "low")
        self.settings("strength", "mild")
        source_file = self.source / "references" / "reaction.md"
        source_file.write_text("새 원본\n", encoding="utf-8")
        status = self.settings("install", root=self.installed)
        self.assertEqual(source_file.read_bytes(), (self.installed / "references/reaction.md").read_bytes())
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
        rendered = (self.installed / "references/reaction.md").read_bytes()
        self.settings("install", success=False)
        self.assertEqual(path.read_bytes(), local_copy)
        self.assertEqual((self.installed / "references/reaction.md").read_bytes(), rendered)
        (self.source / path.name).write_bytes(local_copy)
        self.invoke("scripts/build_roles.py")
        self.settings("install")
        self.assertEqual((self.installed / "references/reaction.md").read_bytes(), rendered)

    def test_bad_indexes_fail_before_any_role_is_written(self):
        path = self.source / "tone-candidates.json"
        original = path.read_text(encoding="utf-8")
        sentinel = self.source / "references/reaction.md"
        sentinel.write_bytes(b"keep this")
        for key, group, number in (("가중치", "2", 99999), ("가중치", "2", 2),
                                   ("장면묶음", "장면", 99999)):
            with self.subTest(key=key, number=number):
                data = json.loads(original)
                groups = data[key]["번호별예외"] if key == "가중치" else data[key]
                groups.setdefault(group, []).append(number)
                path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                self.invoke("scripts/build_roles.py", success=False)
                self.assertEqual(sentinel.read_bytes(), b"keep this")

    def test_generated_role_contents(self):
        self.invoke("scripts/build_roles.py")
        for original in (ROOT / "references").glob("*.md"):
            self.assertEqual(original.read_text(encoding="utf-8"),
                             (self.source / "references" / original.name).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

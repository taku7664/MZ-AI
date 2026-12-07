# 00 설치와 설정

사용자가 지정한 앱을 우선하고, 지정하지 않으면 현재 실행 중인 앱에만 적용한다. 원본 저장소의 기본 대상은 Codex다. **Claude Code에서는 아래 모든 예시의 `python workflow/00-settings.py` 뒤에 `--target claude`를 붙인다.** 설치본 안에서 실행하면 자기 앱을 자동으로 선택한다. 스크립트 경로는 원본 또는 설치본 루트 기준이다.

| 대상 | 개인 스킬 | 개인 지침 |
| --- | --- | --- |
| `--target codex` | `~/.codex/skills/mz-ai` | `~/.codex/AGENTS.md` 또는 내용이 있는 `AGENTS.override.md` |
| `--target claude` | `~/.claude/skills/mz-ai` | `~/.claude/CLAUDE.md` |

`CODEX_HOME`과 `CLAUDE_CONFIG_DIR`이 지정되어 있으면 각 앱의 기본 폴더 대신 사용한다. 앱 간 설정을 복사하지 않는다. Claude Code에서 직접 설치하려면 `python workflow/00-settings.py --target claude install`을 실행하고, 상시 적용을 선택하면 `python workflow/00-settings.py --target claude true`로 저장한다. `python workflow/00-settings.py --target claude status`로 대상과 선택값을 확인하고 새 대화에서 `/mz-ai`를 호출한다.

업데이트하면 상시 적용 여부·드립 빈도·수위·광기는 유지되고, 설치본의 공통·조합·장면 사전(`references/*.md`, `references/scenes/*.md`)은 원본 저장소의 파일로 덮어쓴다. 설치본의 생성 사전을 직접 고쳤다면 업데이트 전에 보강분을 원본 저장소의 `tone-candidates.json`에 옮기고 `python scripts/build_roles.py`로 다시 생성한다. [사전 보강 절차](90-dictionary.md)

원본 저장소에서 `python workflow/00-settings.py install`을 실행한다. 설치본에서 실행하면 기록된 원본을 사용한다. 새 설치의 상시 적용 기본값은 OFF다. 설치 결과에 나온 현재값을 확인한다.

설치 결과가 ‘미설정 기본값’이고 사용자가 아직 선택하지 않았으면 질문카드 한 장을 띄운다. 질문은 “평소 답변도 이 텐션으로 감? 기본은 OFF고 나중에 ‘mz-always 켜줘/꺼줘’로 바꿀 수 있음ㅋㅋ”. 선택지는 “OFF · 부를 때만”, “ON · 평소에도”. 카드 도구가 없는 클라이언트에서는 같은 질문과 선택지를 채팅에 낸다. 응답 전에는 현재값을 유지한다.

사용자가 선택하거나 나중에 변경을 지시하면 `python workflow/00-settings.py true` 또는 `false`를 실행한다. 반환된 값을 확인하고 현재 대화부터 그 선택을 따른다. 개인 지침에 `- **말투:**` 항목이 있으면 설정 줄을 그 바로 아래로 모아 쓰고, 없으면 파일 끝에 둔다. `status`는 조회 전용이다. 파일만 복사한 설치는 첫 명시 호출 때 status가 미설정이면 같은 카드를 안내하고, 요청한 일회성 브리핑도 진행한다.

평소 설정은 아래 명령으로 해당 축만 변경하고 `status`로 유지된 값까지 확인한다. 새 축이 없는 기존 설치는 업데이트할 때 광기 `normal`을 기본으로 쓴다. 상시 적용과 세 축은 독립이다. “이번만”은 저장하지 않는다.

| 요청 | 명령 인자 | 기본값 |
| --- | --- | --- |
| 얼마나 자주 드립을 칠지 | `frequency low\|medium\|high` | `high` |
| 욕을 쓸지 | `strength mild\|strong` | `strong` |
| 한 장면을 얼마나 키울지 | `madness off\|normal\|extreme\|unhinged` | `normal` |

“광기 최대로”는 `madness unhinged`만 저장한다. “전부 최대로”는 `frequency high`, `strength strong`, `madness unhinged`를 각각 저장한다. “광기 꺼줘”는 `madness off`이고 “말투 꺼줘”는 `false`다. 설정 변경만 요청했으면 상시 적용 여부를 건드리지 않는다. 일회 호출에도 저장한 축을 적용한다.

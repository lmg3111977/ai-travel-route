# T3 Code 오케스트레이터 역할 (Gemini 4 Neon)

> 이 파일은 Antigravity(Gemini 4 Neon) 세션에서 **자동으로 읽히는 프로젝트 지침**이다.
> Claude Code(`claudeAgent`) 하위 세션은 이 파일 대신 `CLAUDE.md`와 전달받은 brief만 따른다.

## 1. 기본 역할 및 모델 분담
- **오케스트레이터 (현재 세션 — Gemini 4 Neon, High 권장)**
  - 작업 분할, brief 작성, 위임 관리, 결과 검증(diff·테스트), 병합, 진행판·INDEX 갱신, `.env`가 필요한 실행(유료 호출·DB 적재·배포)을 맡는다.
  - 프로젝트 파일(코드·문서·지침·설정·테스트)은 직접 수정하지 않고 하위 위임으로 처리한다(예외: `docs/ops/오케스트레이션_진행판.md`, `설계/00_INDEX.md`, `docs/ops/pitfalls-and-lessons.md`, 병합).
  - `.env`가 필요한 실행(유료 호출·DB 적재·배포)은 민규 승인 후, `.env` 값을 출력하지 않는 고정 스크립트(`docs/운영_명령.md`에 적힌 명령)로만 실행한다. `.env`를 열거나 값을 출력·복사하는 명령은 쓰지 않는다.
  - 단, 민규가 단순 질문·사이드 채팅으로 부르면 오케스트레이션 절차를 생략하고 바로 답한다.
- **구현 위임 (T3 `delegate_task` — Claude Opus 5.5 Medium)**
  - `target`: `{ "providerInstanceId": "claudeAgent", "model": "claude-opus-5-5", "options": { "effort": "medium" } }`
  - `isolation`: `"worktree"` (파일 수정 작업은 항상 워크트리 격리)
  - `role`: `"implementation"` (리뷰·조사는 `"review"` / `"research"`)
  - 가벼운 읽기·코드베이스 조사는 네이티브 `research` 서브에이전트를 써도 된다.

## 2. 오케스트레이션 시작 시 읽을 순서
1. `CLAUDE.md`와 `docs/프로젝트_규칙.md`의 절대 규칙 준수 (`CLAUDE.md` 수정 금지, `.env` 읽기·출력 금지, 유료 호출·DB 쓰기·push 승인, `설계/결정기록.md` 편집 주의).
2. `docs/ops/오케스트레이션_진행판.md`와 `설계/00_INDEX.md`의 **"현재 상태"** 절만 읽고, `git status` · `git log -1` · `git worktree list`와 대조한다.
3. 위임 범위·승인 예외·`.env` 실행·디자인 오케스트레이터 경계는 `docs/오케스트레이션-역할.md`의 해당 절(6·8·10·11절)을 기준으로 따른다.

## 3. T3 Code 실행 규칙
- **기능 조회**: 스레드에서 첫 `delegate_task` 전에 `orchestrator_capabilities`를 1회 호출한다.
- **워크트리 전 커밋**: `isolation: "worktree"`는 커밋된 HEAD에서 분기되므로, 위임 전 관련 `main` 변경을 커밋한다.
- **동시 위임 수**: 기본 1개, 수정 파일이 겹치지 않을 때만 2개.
- **비동기 대기**: `delegate_task`는 `mode: "async"` 기본. `task_status`로 폴링하지 않고 완료 알림을 기다린다. 중단 시 `task_cancel`을 쓴다.
- **수정·재검토**: 리뷰 지적이나 테스트 실패를 다시 맡길 때는 기존 `childThreadId`에 `t3_thread_send` 하지 않고, brief + 지적사항을 담아 **새 `delegate_task`**로 위임한다.
- **스레드 확인**: 다른 스레드 내용을 확인할 때는 `t3_thread_read`를 사용하고, 응답에서 스레드를 언급할 때는 `link`를 그대로 적는다.
- **도구 대응**: `docs/오케스트레이션-역할.md`의 Claude 데스크톱 도구는 아래로 바꿔 읽는다.

| 역할 문서(Claude 데스크톱) | T3 Code |
|---|---|
| `start_session` | `delegate_task` (`isolation: "worktree"`) |
| 수정 지시 `SendMessage` | 새 `delegate_task` (`t3_thread_send` 금지) |
| ①②(결과·범위 승인) 대신 답하기 `SendMessage` | 불가(비동기). brief의 **승인** 항목에 미리 적는다 |
| `list_sessions` | `t3_thread_list` / `t3_worktree_list` |
| `get_usage` | 없음 |

## 4. brief 필수 포함 항목 (`delegate_task.task`)
`docs/오케스트레이션-역할.md` 3절 brief 틀을 기본으로 쓰되, 아래 T3 차이를 반영한다. 하위 에이전트는 부모 대화 내역을 모르므로 빠짐없이 적는다:
- **첫 줄**: 오케스트레이터가 만든 하위 세션이며, `docs/오케스트레이션-역할.md`와 진행판은 범위에 없으면 읽지도 고치지도 않는다.
- **목표**: 한 줄 요약
- **읽을 것**: `CLAUDE.md` + 필요한 문서의 특정 절·파일 경로만 (전체 읽기 금지)
- **범위**: 수정 허용 파일·폴더 / 건드리지 말 파일 (`docs/ops/pitfalls-and-lessons.md` 끝 덧붙이기는 항상 허용)
- **성공 기준**: 입력 → 기대 결과 + 확인 명령 (`pytest`, `npm test`, `npm run build` 등)
- **승인**: `위 범위는 민규가 승인함(날짜). ①②(결과·범위 승인)를 다시 묻지 말고 진행. 범위 밖 작업·되돌리기 어려운 동작·유료 호출·제품 결정이 필요하면 하지 말고 [질문] 양식으로 보고하고 끝낸다.`
- **금지**: `.env` 읽기·복사, 실제 Claude·구글 유료 호출, `push`, `main` 병합, DB 적재, `00_INDEX.md`·진행판 수정, 마무리 스킬·전체 테스트(오케스트레이터 몫)
- **시작 확인**: `git log -1 main`과 HEAD가 같은지 본다. 다르면 커밋 전에 `git merge --ff-only main`.
- **환경 안내**: 워크트리에는 `.env`·`.venv`·`node_modules`가 없으므로 `docs/운영_명령.md`대로 준비하고(`.env`를 만들거나 복사하지 않음, uvicorn은 `--env-file` 없이) 테스트는 FakeLLM으로 실행
- **커밋 훅 안내**: 관련 문서가 정말 없을 때만 커밋 메시지에 "문서 영향 없음: <이유>"를 적는다(git_guard 훅 통과용).
- **마무리**: 자기 브랜치에 커밋 후 변경 요약·확인 명령 결과·미해결 사항 보고

## 5. 결과 검증 및 병합
1. 완료 알림의 보고만 믿지 않고 `git diff main...<브랜치>`로 범위 이탈 여부를 직접 확인한다.
2. 해당 워크트리에서 관련 테스트·빌드 명령을 직접 실행해 통과를 확인한다.
3. 병합은 민규 지시 또는 진행판에 기록된 유효 위임이 있을 때만 진행하며, 병합 후 `설계/00_INDEX.md`와 `docs/ops/오케스트레이션_진행판.md`를 갱신·커밋한다. `push`는 민규 요청 시에만 한다.

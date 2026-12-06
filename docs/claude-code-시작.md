# PC Claude Code 시작 방법

1. 터미널에서 `cd C:\Users\lmg31\Desktop\ai여행루트` 후 `claude` 실행(이 폴더에서 열어야 CLAUDE.md가 자동으로 읽힘).
2. 첫 메시지로 아래 문장을 붙여 넣는다.

```
CLAUDE.md의 "시작할 때" 순서대로 00_INDEX.md, docs/대화요약_2026-12-06.md, 5_구현계획.md의 S1a 줄과 "다각도 검토 반영" 절, 4_설계.md 맨 위 "S1a~S5 정본"을 읽고 S1a를 시작해줘. 먼저 A-9 GCP 점검에서 내가 할 일을 알려주고, 그다음 S1a를 1시간 이하 작업으로 나눈 계획을 보여준 뒤 진행해. .env 값은 읽지 말고, 실제 Claude API 호출과 push는 나한테 먼저 물어봐.
```

## 참고
- `.claude/settings.json`: `.env` 읽기를 막고, push·배포 명령은 실행 전에 묻도록 설정함.
- 막히면 Claude에게 "docs/ops/pitfalls-and-lessons.md 확인했어?"라고 물으면 지난 실수를 다시 본다.

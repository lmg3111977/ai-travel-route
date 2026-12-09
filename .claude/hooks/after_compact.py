"""대화 요약(compact) 뒤 오케스트레이터가 역할·작업 순서를 다시 잡도록 맥락에 넣는다.

SessionStart(matcher "compact") hook. 표준 출력이 그대로 Claude 맥락에 들어간다.
진행판의 '작업 순서'·'결정 대기' 절만 읽어서 보여 준다(파일을 고치지 않음).
"""
import os
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
board = root / "docs" / "ops" / "오케스트레이션_진행판.md"
design_board = root / "docs" / "ops" / "디자인_진행판.md"
DESIGN_NOTE = ("[디자인 오케스트레이터 안내] 이 세션이 디자인 오케스트레이터 세션(민규가 '디자인 오케스트레이터'·'디자인 오케스트레이션'으로 시킨 세션)이면, "
               "위 메인 안내와 메인 진행판 내용은 무시하고 docs/디자인-오케스트레이션-역할.md → docs/ops/디자인_진행판.md 순서로 다시 읽고 "
               "그 진행판의 다음 할 일대로 이어 간다. 디자인 오케스트레이터가 아니면 이 안내와 아래 내용을 무시한다.")

print("[대화 요약 뒤 안내] 이 세션이 메인 오케스트레이터 세션(디자인 오케스트레이터는 맨 아래 디자인 안내를 따른다. 민규가 '오케스트레이터'·'오케스트레이션 세션'으로 시켰거나, "
      "이 대화에서 start_session으로 하위 세션을 띄우고 병합해 온 세션)이면, 일을 이어 가기 전에 "
      "docs/오케스트레이션-역할.md → docs/ops/오케스트레이션_진행판.md → 설계/00_INDEX.md 순서로 다시 읽고 "
      "아래 작업 순서대로 이어 간다. 오케스트레이터가 아니면 이 안내와 아래 내용을 무시하고 원래 하던 일"
      "(하위 세션은 받은 brief)을 이어 간다.")


def section(text: str, title: str) -> str:
    out, on = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            on = line.startswith("## " + title)
        if on:
            out.append(line)
    return "\n".join(out).strip()


def is_worktree(path: Path) -> bool:
    """git-dir와 git-common-dir가 다르면 연결된 워크트리(.claude/worktrees·T3 워크트리 모두)."""
    try:  # 한 번만 부르고 3초 제한(훅 전체 제한은 settings.json 10초. git 런처의 자식 프로세스까지 끊는 보장은 없음)
        r = subprocess.run(["git", "rev-parse", "--git-dir", "--git-common-dir"], cwd=path,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=3)
        dirs = r.stdout.split("\n")[:2] if r.returncode == 0 else []
        if len(dirs) != 2 or not all(d.strip() for d in dirs):
            raise OSError(r.stderr.strip())
        return (path / dirs[0].strip()).resolve() != (path / dirs[1].strip()).resolve()
    except (OSError, subprocess.SubprocessError) as e:
        print("(git 워크트리 판별 실패, 경로로 판별: " + (str(e) or type(e).__name__) + ")")
        # 연결된 워크트리는 .git 파일이 "gitdir: <공통 git>/worktrees/<이름>"을 가리킨다(T3·.claude/worktrees 모두).
        # 서브모듈·--separate-git-dir의 .git 파일은 worktrees를 가리키지 않는다. 옛 경로 판별도 유지
        try:
            linked = "/worktrees/" in (path / ".git").read_text(encoding="utf-8", errors="replace").replace("\\", "/")
        except OSError:  # .git이 폴더이거나 없음
            linked = False
        return linked or (".claude" in path.parts and "worktrees" in path.parts)


if is_worktree(root):
    print("(워크트리라 진행판을 보여 주지 않음. 오케스트레이터면 메인 폴더의 진행판을 읽는다)")
    print()
    print(DESIGN_NOTE)
    sys.exit(0)  # 워크트리(하위 세션)는 옛 진행판을 갖고 있고 읽을 필요도 없다


def show(path: Path, titles: tuple) -> None:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        print("(진행판을 읽지 못함: " + str(path) + ")")
        return
    found = False
    for title in titles:
        body = section(text, title)
        if body:
            found = True
            print()
            print(body)
    if not found:
        print("(진행판에서 " + "·".join(titles) + " 절을 찾지 못함: " + str(path) + ")")


show(board, ("작업 순서", "결정 대기"))

print()
print(DESIGN_NOTE)
show(design_board, ("다음 할 일", "결정 대기"))

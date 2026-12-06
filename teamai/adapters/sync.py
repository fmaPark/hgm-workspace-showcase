#!/usr/bin/env python3
"""teamai 규칙·스킬을 HGM_workspace의 정해진 위치에 생성한다.

사용법 (HGM_workspace 루트에서):
    python teamai/adapters/sync.py                   # 생성 파일 갱신
    python teamai/adapters/sync.py --check           # 생성 파일이 최신인지 검사만 (CI용)
    python teamai/adapters/sync.py --check --strict  # 건너뛴 파일·스킬이 있어도 실패로 처리

생성 위치는 teamai README의 "HGM_workspace 연결 방식"을 따른다.
외부 패키지 없이 Python 3.8 이상 표준 라이브러리만 사용한다 (macOS, Windows 공통).
"""

import argparse
import json
import shutil
import sys
from pathlib import Path

# 생성 파일 첫 줄. 이 표시가 없는 파일은 사람이 쓴 파일로 보고 덮어쓰지 않는다.
MARKER = "<!-- teamai:generated -->"
HEADER = (
    MARKER + "\n"
    "<!-- 이 파일은 teamai/adapters/sync.py가 자동 생성합니다. "
    "직접 수정하지 말고 hgm-workspace-teamai 레포에 PR로 수정하세요. -->\n"
)

# 루트 AGENTS.md에 이어 붙일 rules 폴더 (README 순서)
ROOT_RULE_DIRS = ["common", "backend", "security", "qa"]
FRONTEND_RULE_DIR = "frontend"

# 스킬을 복사할 위치: Codex·Antigravity는 .agents/skills, Claude Code는 .claude/skills
SKILL_TARGETS = [Path(".agents") / "skills", Path(".claude") / "skills"]
# 스킬 폴더 안에서 sync가 관리하는 스킬 목록. 개인 스킬은 건드리지 않기 위함
MANIFEST_NAME = ".teamai-sync.json"

# 파일 크기 한도 (README "파일 크기 예산")
HARD_LIMIT_PER_FILE = 24_000      # Antigravity: 파일당 24,000바이트 초과 시 잘림
HARD_LIMIT_CODEX_TOTAL = 32 * 1024  # Codex: 규칙 합계 기본 32KiB
BUDGET = {"AGENTS.md": 20 * 1024, "frontend/AGENTS.md": 10 * 1024}


def read_text(path):
    # utf-8-sig: Windows 편집기가 붙인 BOM을 제거한다
    # 줄바꿈을 LF로 통일해 OS마다 diff가 생기지 않게 한다
    return path.read_text(encoding="utf-8-sig").replace("\r\n", "\n").strip() + "\n"


def write_lf(path, text):
    # Path.write_text의 newline 인자는 Python 3.10부터 지원되므로 open을 쓴다 (3.8 호환)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def collect_rules(rules_dir):
    """rules/<파트>/ 아래 .md 파일을 이름순으로 읽어 하나로 합친다.

    각 폴더의 README.md는 제외한다 (rules/README.md 규칙).
    rules/ 바로 아래 파일(README.md, _TEMPLATE.md)은 파트 폴더만 읽으므로 자연히 제외된다.
    """
    if not rules_dir.is_dir():
        return ""
    parts = []
    for md in sorted(rules_dir.rglob("*.md")):
        if md.name.lower() == "readme.md":
            continue
        rel = md.relative_to(rules_dir.parent.parent).as_posix()
        parts.append("<!-- source: {} -->\n{}".format(rel, read_text(md)))
    return "\n".join(parts)


def build_files(teamai, workspace):
    """생성할 파일 경로(workspace 기준 상대경로)와 내용을 만든다."""
    files = {}

    root = [HEADER, read_text(teamai / "AGENTS.md")]
    for part in ROOT_RULE_DIRS:
        text = collect_rules(teamai / "rules" / part)
        if text:
            root.append(text)
    files["AGENTS.md"] = "\n".join(root)
    files["CLAUDE.md"] = HEADER + "@AGENTS.md\n"

    if (workspace / "frontend").is_dir():
        fe_rules = collect_rules(teamai / "rules" / FRONTEND_RULE_DIR)
        files["frontend/AGENTS.md"] = "\n".join(x for x in [HEADER, fe_rules] if x)
        files["frontend/CLAUDE.md"] = HEADER + "@AGENTS.md\n"
    return files


def check_sizes(files):
    """크기 예산 초과는 경고, 툴 한도 초과는 오류로 돌려준다."""
    warnings, errors = [], []
    sizes = {name: len(text.encode("utf-8")) for name, text in files.items()}
    for name, limit in BUDGET.items():
        if name in sizes and sizes[name] > limit:
            warnings.append("{}: {}바이트, 예산 {}바이트 초과".format(name, sizes[name], limit))
    for name, size in sizes.items():
        if name.endswith("AGENTS.md") and size > HARD_LIMIT_PER_FILE:
            errors.append("{}: {}바이트, Antigravity 파일당 한도(24,000바이트) 초과".format(name, size))
    fe_total = sizes.get("AGENTS.md", 0) + sizes.get("frontend/AGENTS.md", 0)
    if fe_total > HARD_LIMIT_CODEX_TOTAL:
        errors.append("AGENTS.md + frontend/AGENTS.md: {}바이트, Codex 합계 한도(32KiB) 초과".format(fe_total))
    return warnings, errors


def is_generated(path):
    try:
        return path.read_text(encoding="utf-8").startswith(MARKER)
    except (UnicodeDecodeError, OSError):
        return False


def list_skills(teamai):
    skills_dir = teamai / "skills"
    if not skills_dir.is_dir():
        return []
    return sorted(p.name for p in skills_dir.iterdir() if (p / "SKILL.md").is_file())


def dir_snapshot(path):
    """폴더 안 파일 목록과 내용. 생성 결과가 최신인지 비교할 때 쓴다."""
    if not path.is_dir():
        return None
    return {p.relative_to(path).as_posix(): p.read_bytes() for p in sorted(path.rglob("*")) if p.is_file()}


def sync_skills(teamai, workspace, check, force):
    """skills/ 를 스킬 폴더 두 곳에 복사한다. 지난번에 복사했지만 원본에서 사라진 스킬은 지운다.

    매니페스트에 없는데 같은 이름의 폴더가 이미 있으면 개인 스킬로 보고 건너뛴다 (--force일 때만 덮어쓴다).
    """
    skills = list_skills(teamai)
    stale, conflicts = [], []
    for target in SKILL_TARGETS:
        dest_root = workspace / target
        manifest = dest_root / MANIFEST_NAME
        previous = json.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else []
        managed = []

        for name in skills:
            src, dest = teamai / "skills" / name, dest_root / name
            if dest.exists() and name not in previous and not force:
                conflicts.append((target / name).as_posix())
                continue
            managed.append(name)
            if check:
                if dir_snapshot(src) != dir_snapshot(dest):
                    stale.append((target / name).as_posix())
                continue
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(src, dest)

        for name in previous:
            if name not in skills and (dest_root / name).exists():
                if check:
                    stale.append((target / name).as_posix() + " (삭제 필요)")
                else:
                    shutil.rmtree(dest_root / name)

        # 실제로 관리하는 스킬만 기록한다. 건너뛴 개인 스킬은 이후에도 지우지 않는다
        new_manifest = json.dumps(managed, ensure_ascii=False, indent=2) + "\n"
        if check:
            if not manifest.is_file() or manifest.read_text(encoding="utf-8") != new_manifest:
                stale.append((target / MANIFEST_NAME).as_posix())
        else:
            dest_root.mkdir(parents=True, exist_ok=True)
            write_lf(manifest, new_manifest)
    return skills, stale, conflicts


def main():
    parser = argparse.ArgumentParser(description="teamai 규칙·스킬을 HGM_workspace에 생성한다.")
    parser.add_argument("--workspace", type=Path, default=None,
                        help="HGM_workspace 루트 (기본값: teamai 폴더의 상위 폴더)")
    parser.add_argument("--check", action="store_true",
                        help="파일을 쓰지 않고, 생성 파일이 최신이 아니면 종료 코드 1을 돌려준다")
    parser.add_argument("--strict", action="store_true",
                        help="--check와 함께 쓰면, 건너뛴 파일·스킬이 있을 때도 종료 코드 1을 돌려준다")
    parser.add_argument("--force", action="store_true",
                        help="자동 생성 표시가 없는 기존 파일과 같은 이름의 개인 스킬도 덮어쓴다")
    args = parser.parse_args()

    teamai = Path(__file__).resolve().parent.parent
    workspace = (args.workspace or teamai.parent).resolve()
    if not (teamai / "AGENTS.md").is_file():
        sys.exit("오류: {}에 AGENTS.md가 없습니다. teamai 레포 안의 adapters/sync.py로 실행하세요.".format(teamai))

    files = build_files(teamai, workspace)
    warnings, errors = check_sizes(files)
    for w in warnings:
        print("경고:", w)
    if errors:
        for e in errors:
            print("오류:", e)
        sys.exit(1)

    stale, blocked = [], []
    for rel, text in files.items():
        path = workspace / rel
        if path.exists() and not is_generated(path) and not args.force:
            blocked.append(rel)
            continue
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current == text:
            continue
        if args.check:
            stale.append(rel)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            write_lf(path, text)
            print("갱신:", rel)

    skills, stale_skills, conflicts = sync_skills(teamai, workspace, args.check, args.force)
    stale += stale_skills

    if blocked:
        print("건너뜀 (사람이 쓴 파일로 보임, 내용을 teamai로 옮긴 뒤 --force로 실행):")
        for rel in blocked:
            print("  -", rel)
    if conflicts:
        print("건너뜀 (같은 이름의 개인 스킬이 있음, 이름을 바꾸거나 --force로 실행):")
        for rel in conflicts:
            print("  -", rel)

    if args.check:
        # 건너뛴 파일·스킬은 경고만 한다. --strict일 때만 실패로 처리
        if stale or (args.strict and (blocked or conflicts)):
            if stale:
                print("생성 파일이 최신이 아닙니다. sync.py를 실행하세요:")
                for rel in stale:
                    print("  -", rel)
            sys.exit(1)
        print("생성 파일이 최신입니다.")
    else:
        print("완료: 규칙 파일 {}개, 스킬 {}개 ({})".format(
            len(files), len(skills), ", ".join(skills) or "없음"))


if __name__ == "__main__":
    main()

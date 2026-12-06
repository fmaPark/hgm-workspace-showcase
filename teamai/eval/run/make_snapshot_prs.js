#!/usr/bin/env node
// 4-4: 평가셋 PR을 테스트 저장소에 스냅샷 PR로 재현한다.
// PR마다 base·head 커밋을 히스토리 없는 스냅샷 커밋으로 올려, 리뷰 봇이 이후의 수정 커밋을 볼 수 없게 한다.
// 두 스냅샷 모두에 teamai AGENTS.md를 넣어 Code Review Rules가 적용되게 하고, .github/workflows는 뺀다.
//
// 사용법 (hgm-workspace를 bare clone한 디렉터리가 필요하다: git clone --bare <url> hgmws.git)
//   node eval/run/make_snapshot_prs.js --dataset eval/dataset.jsonl --git-dir <hgmws.git> \
//        --agents AGENTS.md --target <owner/test-repo> [--overlay <재정제 JSON>] [--prefix FE2] [--out <pr-map.json>]
//   --overlay: HGMPT-367 형식 JSON(prs[].snapshot.files[])의 파일 전문을 head에 덮어쓴다 (FE 현 컨벤션 재정제 2차 실행)
//
// 주의: 테스트 저장소는 private이어야 하고, 평가가 끝나면 삭제한다. 원본 저장소로 알림이 가지 않도록 PR 본문의
// @멘션·원본 링크·#번호를 지운다.

const { execFileSync } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');

const args = Object.fromEntries(
  process.argv.slice(2).reduce((acc, v, i, a) => (v.startsWith('--') ? acc.concat([[v.slice(2), a[i + 1]]]) : acc), [])
);
for (const k of ['dataset', 'git-dir', 'agents', 'target']) {
  if (!args[k]) { console.error(`--${k}가 필요합니다`); process.exit(1); }
}
const SRC = 'hoegidong-makgulli/hgm-workspace';
const env = { ...process.env, GIT_DIR: args['git-dir'] };
const git = (a, extra = {}, input) => execFileSync('git', a, { encoding: 'utf8', env: { ...env, ...extra }, input, maxBuffer: 256 << 20 }).trim();
const gh = (a, input) => execFileSync('gh', a, { encoding: 'utf8', input, maxBuffer: 64 << 20 }).trim();

const agentsBlob = git(['hash-object', '-w', args.agents]);
const DROP = /^\.github\/(workflows\/|dependabot\.ya?ml$)/;
const FIXED = {
  GIT_AUTHOR_NAME: 'eval', GIT_AUTHOR_EMAIL: 'eval@example.invalid', GIT_COMMITTER_NAME: 'eval',
  GIT_COMMITTER_EMAIL: 'eval@example.invalid', GIT_AUTHOR_DATE: '2026-01-01T00:00:00Z', GIT_COMMITTER_DATE: '2026-01-01T00:00:00Z',
};

function snapshotTree(commit, overlay = []) {
  const index = path.join(os.tmpdir(), `eval-index-${process.pid}`);
  const e = { GIT_INDEX_FILE: index };
  git(['read-tree', commit], e);
  const drop = git(['ls-files'], e).split('\n').filter((f) => DROP.test(f) || f === 'AGENTS.md');
  if (drop.length) git(['rm', '--cached', '-q', '--', ...drop], e);
  git(['update-index', '--add', '--cacheinfo', `100644,${agentsBlob},AGENTS.md`], e);
  for (const f of overlay) {
    const blob = git(['hash-object', '-w', '--stdin'], {}, f.content);
    git(['update-index', '--add', '--cacheinfo', `100644,${blob},${f.path}`], e);
  }
  const tree = git(['write-tree'], e);
  fs.rmSync(index, { force: true });
  return tree;
}

// 원본 저장소로 알림·상호 참조가 가지 않게 본문 정리
const sanitize = (s) => (s || '')
  .replace(/https?:\/\/github\.com\/hoegidong-makgulli\/[\w.-]+\/(pull|issues)\/(\d+)[^\s)]*/g, '원본 $2번')
  .replace(/https?:\/\/github\.com\/hoegidong-makgulli\/[^\s)]*/g, '(원본 링크)')
  .replace(/(^|[^\w`])#(\d+)\b/g, '$1원본 $2번')
  .replace(/@([A-Za-z0-9][\w-]*)/g, '`$1`');

const rows = fs.readFileSync(args.dataset, 'utf8').trim().split('\n').map((l) => JSON.parse(l));
const overlay = args.overlay ? JSON.parse(fs.readFileSync(args.overlay, 'utf8')) : null;
const targets = overlay
  ? overlay.prs.map((p) => {
    const row = rows.find((r) => r.pr === p.pr && r.role === 'FE');
    if (!row) throw new Error(`#${p.pr}: dataset에 없음`);
    return { ...row, id: `${args.prefix || 'FE2'}-${p.pr}`, headCommit: p.meta.review_commit, files: p.snapshot.files };
  })
  : rows.map((r) => ({ ...r, headCommit: r.head_sha, files: [] }));

for (const t of targets) {
  const base = git(['commit-tree', snapshotTree(t.base_sha), '-m', `base: ${t.id}`], FIXED);
  const head = git(['commit-tree', snapshotTree(t.headCommit, t.files), '-p', base, '-m', t.title], FIXED);
  git(['update-ref', `refs/eval/base/${t.id}`, base]);
  git(['update-ref', `refs/eval/pr/${t.id}`, head]);
}
execFileSync('git', ['push', '-q', '--force', `https://github.com/${args.target}.git`,
  ...targets.flatMap((t) => [`refs/eval/base/${t.id}:refs/heads/base/${t.id}`, `refs/eval/pr/${t.id}:refs/heads/pr/${t.id}`])],
{ env, stdio: 'inherit' });

const map = {};
for (const t of targets) {
  const body = sanitize(JSON.parse(gh(['pr', 'view', String(t.pr), '-R', SRC, '--json', 'body'])).body);
  const url = gh(['pr', 'create', '-R', args.target, '--base', `base/${t.id}`, '--head', `pr/${t.id}`, '--title', t.title, '--body-file', '-'], body || '(본문 없음)');
  map[t.id] = Number(url.split('/').pop());
  console.log(t.id, url);
}
if (args.out) fs.writeFileSync(args.out, JSON.stringify(map, null, 2) + '\n');

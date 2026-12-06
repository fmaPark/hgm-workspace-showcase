#!/usr/bin/env node
// 4-4: 테스트 저장소의 스냅샷 PR에 달린 리뷰 봇 코멘트를 모은다.
// 사용법: node eval/run/collect_reviews.js --repo <owner/test-repo> --map <pr-map.json> --out <results.json>
//   pr-map.json: {"FE-103": 1, ...} (make_snapshot_prs.js --out 결과)
// 결과 JSON은 판정(적중·부분 적중·놓침·정답 외)의 원자료다. 판정 기준은 eval/README.md "판정 기준"을 따른다.

const { execFileSync } = require('child_process');
const fs = require('fs');

const args = Object.fromEntries(
  process.argv.slice(2).reduce((acc, v, i, a) => (v.startsWith('--') ? acc.concat([[v.slice(2), a[i + 1]]]) : acc), [])
);
for (const k of ['repo', 'map', 'out']) {
  if (!args[k]) { console.error(`--${k}가 필요합니다`); process.exit(1); }
}
const gh = (p) => JSON.parse(execFileSync('gh', ['api', '--paginate', p], { encoding: 'utf8', maxBuffer: 64 << 20 }));
const isBot = (u) => u && (u.type === 'Bot' || /\[bot\]$/.test(u.login));
// Codex 상태 요약·접수 코멘트는 지적이 아니라서 따로 둔다
const isMeta = (body) => /codex-review-state|codex-review-receipt|codex-pull-request-review-summary/.test(body || '');

const map = JSON.parse(fs.readFileSync(args.map, 'utf8'));
const out = {};
for (const [id, num] of Object.entries(map)) {
  const reviews = gh(`repos/${args.repo}/pulls/${num}/reviews`).filter((r) => isBot(r.user));
  const inline = gh(`repos/${args.repo}/pulls/${num}/comments`).filter((c) => isBot(c.user));
  const issue = gh(`repos/${args.repo}/issues/${num}/comments`).filter((c) => isBot(c.user));
  out[id] = {
    pr: num,
    reviewedCommit: (reviews[0] && reviews[0].commit_id) || null,
    findings: inline.map((c) => ({ path: c.path, line: c.line || c.original_line, body: c.body, url: c.html_url })),
    noIssues: issue.some((c) => /Didn.t find any major issues/.test(c.body)),
    metaComments: issue.filter((c) => isMeta(c.body)).length,
  };
  console.log(`${id} (#${num}): 지적 ${out[id].findings.length}개${out[id].noIssues ? ', 지적 없음 응답' : ''}`);
}
fs.writeFileSync(args.out, JSON.stringify(out, null, 2) + '\n');

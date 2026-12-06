#!/usr/bin/env node
// 리뷰 봇 코멘트 채택·오탐 집계 (성공 지표 정의서 2.2·2.3)
// 사용법: node metrics/review_bot_feedback.js --from 2026-11-23 --to 2026-11-30 [--repo owner/name] [--bot login] [--scope frontend/|all] [--json out.json]
// 날짜는 KST 기준, 기간은 from 00:00:00 ~ to 23:59:59. gh CLI 로그인 필요.
//
// 최종 판정은 지표 집계 담당자가 한다. 이 스크립트는 PR 작성자의 리액션으로 1차 분류하고,
// 리액션이 없는 지적은 "판정 필요"로 넘긴다.
// 리액션 기준은 Code Review Rules 안내 문구("유효하면 👍, 오탐이면 👎")를 따른다.

const { execFileSync } = require('child_process');
const fs = require('fs');

const args = Object.fromEntries(
  process.argv.slice(2).reduce((acc, v, i, a) => (v.startsWith('--') ? acc.concat([[v.slice(2), a[i + 1]]]) : acc), [])
);
const REPO = args.repo || 'hoegidong-makgulli/hgm-workspace';
// Codex GitHub 앱 계정. GraphQL은 봇 login을 [bot] 없이 돌려주므로 비교할 때 떼고 비교한다
const BOT = (args.bot || 'chatgpt-codex-connector').replace(/\[bot\]$/, '');
// 측정 대상 PR과 제외 기준은 first_review_time.js와 같은 공용 모듈을 쓴다 (정의서 2.1)
const { exclusionReason } = require('./lib/pr-filters');
// Shadow 운영 중에는 FE만 리뷰한다 (AGENTS.md Code Review Rules 임시 규칙). BE 평가 검증 후 --scope all로 바꾼다
const SCOPE = (args.scope || 'frontend/') === 'all' ? null : (args.scope || 'frontend/');
const inScope = (path) => !SCOPE || (path || '').startsWith(SCOPE);
const kst = (d, end) => new Date(`${d}T${end ? '23:59:59' : '00:00:00'}+09:00`);
const FROM = kst(args.from || '2026-11-23');
const TO = kst(args.to || '2026-11-30', true);

// Codex가 PR마다 자동으로 다는 상태·접수 코멘트. 리뷰 내용이 아니라서 안내 코멘트로 세지 않는다
const STATE_MARK = '<!-- codex-review-state:v1';
const RECEIPT_MARK = '<!-- codex-review-receipt:v1';
const isStatusComment = (c) => c.body.includes(STATE_MARK) || c.body.includes(RECEIPT_MARK);
// 상태 코멘트 본문의 "status":"completed" 같은 값을 읽는다
const reviewState = (body) => {
  const m = body.match(/"status"\s*:\s*"([a-z_]+)"/);
  return m ? m[1] : null;
};

// 👎에 "유효하지만 반영하지 않음" 답글이 있으면 오탐이 아니라 미채택으로 본다 (정의서 2.3 오탐 제외 기준)
const REASON_VALID_NOT_APPLIED = /유효하지만|반영하지\s*않/;

// GitHub GraphQL 노드 한도(50만)를 넘지 않도록 페이지 크기를 작게 잡는다
const QUERY = `query($q:String!,$cursor:String){
  search(query:$q,type:ISSUE,first:20,after:$cursor){
    pageInfo{hasNextPage endCursor}
    nodes{... on PullRequest{
      number title url createdAt closedAt mergedAt state isDraft baseRefName headRefName
      author{login __typename}
      files(first:100){totalCount nodes{path}}
      reviews(first:30){nodes{author{login} submittedAt body}}
      comments(first:50){nodes{author{login} createdAt body url}}
      reviewThreads(first:50){nodes{
        isResolved
        comments(first:20){nodes{
          author{login} createdAt body url path
          reactions(first:20){nodes{content user{login}}}
        }}
      }}
    }}
  }}`;

function fetchPrs() {
  const iso = (d) => d.toISOString().replace('.000Z', 'Z');
  const q = `repo:${REPO} is:pr created:${iso(FROM)}..${iso(TO)}`;
  const prs = [];
  let cursor = null;
  do {
    const cmd = ['api', 'graphql', '-f', `query=${QUERY}`, '-f', `q=${q}`];
    if (cursor) cmd.push('-f', `cursor=${cursor}`);
    const res = JSON.parse(execFileSync('gh', cmd, { encoding: 'utf8', maxBuffer: 64 << 20 }));
    const s = res.data.search;
    prs.push(...s.nodes);
    cursor = s.pageInfo.hasNextPage ? s.pageInfo.endCursor : null;
  } while (cursor);
  return prs;
}

const login = (a) => (a ? a.login.replace(/\[bot\]$/, '') : '');
const isReviewBot = (a) => login(a) === BOT;

// Shadow 범위 밖 PR: 변경 파일이 모두 SCOPE 밖이면 봇이 리뷰하지 않는 게 정상이라 분모에서 뺀다
function scopeReason(pr) {
  if (!SCOPE) return null;
  const files = (pr.files && pr.files.nodes) || [];
  // 변경 파일이 100개를 넘으면 앞 100개만 보고 판단하므로 경고만 남긴다
  if (pr.files && pr.files.totalCount > files.length) console.error(`경고: #${pr.number} 변경 파일 ${pr.files.totalCount}개 중 ${files.length}개만 보고 범위를 판단함`);
  if (files.length && !files.some((f) => inScope(f.path))) return `${SCOPE} 변경 없음 (Shadow 범위 밖)`;
  return null;
}

// Codex 기본 P0·P1 배지(![P1 Badge](...))에서 우선순위를 읽는다. [P1] 대괄호 표기는 테스트 데이터용으로만 남긴다
function priority(body) {
  const m = body.match(/\[P([01])\]/) || body.match(/\bP([01])\b/);
  return m ? `P${m[1]}` : '미상';
}

function classify(finding, prAuthor) {
  const byAuthor = finding.reactions.filter((r) => r.user === prAuthor);
  const up = byAuthor.some((r) => r.content === 'THUMBS_UP');
  const down = byAuthor.some((r) => r.content === 'THUMBS_DOWN');
  const replies = finding.replies.filter((r) => r.author === prAuthor).map((r) => r.body).join('\n');

  if (up && down) return { result: '판정 필요', note: '👍·👎 모두 있음' };
  if (up) return { result: '채택', note: '' };
  if (down) {
    if (REASON_VALID_NOT_APPLIED.test(replies)) return { result: '미채택', note: '지적은 유효하지만 반영하지 않음' };
    return { result: '오탐 후보', note: '' };
  }
  return { result: '판정 필요', note: '작성자 리액션 없음 (후속 커밋 확인 필요)' };
}

function collect(pr) {
  const author = login(pr.author);
  const findings = [];
  for (const thread of pr.reviewThreads.nodes) {
    const [first, ...rest] = thread.comments.nodes;
    if (!first || !isReviewBot(first.author)) continue;
    const finding = {
      pr: pr.number, url: first.url, path: first.path, createdAt: first.createdAt,
      priority: priority(first.body),
      title: first.body.split('\n').find((l) => l.trim()) || '',
      reactions: first.reactions.nodes.map((r) => ({ content: r.content, user: login(r.user) })),
      replies: rest.map((c) => ({ author: login(c.author), body: c.body })),
      resolved: thread.isResolved,
    };
    // SCOPE 밖 파일에 달린 지적은 임시 규칙 위반이라 채택·오탐 판정에서 빼고 따로 센다
    Object.assign(finding, inScope(first.path) ? classify(finding, author) : { result: '범위 위반', note: `${SCOPE} 밖 파일` });
    findings.push(finding);
  }
  const botComments = pr.comments.nodes.filter((c) => isReviewBot(c.author));
  const statusComments = botComments.filter(isStatusComment);
  // 코드 위치에 연결되지 않은 봇 메시지(리뷰 본문, PR 대화 코멘트)는 안내 코멘트로 따로 센다. 상태·접수 코멘트는 제외
  const notices = [
    ...pr.reviews.nodes.filter((r) => isReviewBot(r.author) && r.body.trim()),
    ...botComments.filter((c) => !isStatusComment(c)),
  ].length;
  // 가장 최근 상태 코멘트의 status (running, completed 등)
  const lastState = statusComments
    .filter((c) => c.body.includes(STATE_MARK))
    .map((c) => reviewState(c.body))
    .filter(Boolean)
    .pop() || null;
  // 리뷰 게시 여부: 실제 리뷰 제출, 코드 줄 지적, 상태 completed 중 하나라도 있으면 게시된 것으로 본다.
  // 진행 중(running)이거나 실패한 PR은 게시되지 않은 것으로 남겨 재요청 대상에 넣는다
  const reviewed = findings.length > 0
    || pr.reviews.nodes.some((r) => isReviewBot(r.author))
    || lastState === 'completed';
  return { findings, notices, statusComments: statusComments.length, lastState, reviewed };
}

const rate = (n, d) => (d ? +(n / d * 100).toFixed(1) : null);

function tally(findings) {
  const count = (k) => findings.filter((f) => f.result === k).length;
  const adopted = count('채택');
  const notAdopted = count('미채택');
  const falsePositive = count('오탐 후보');
  const pending = count('판정 필요');
  // 판정 필요 항목은 담당자가 확정하기 전까지 분모에서 뺀다 (정의서의 "판정 가능한 지적 사항 수")
  const decidable = adopted + notAdopted + falsePositive;
  return {
    total: findings.length - count('범위 위반'), adopted, notAdopted, falsePositiveCandidates: falsePositive, needsReview: pending,
    // 판정된 지적 / 전체 지적. 낮으면 채택률·오탐률이 소수 표본에 흔들린다
    decidedRatio: rate(decidable, findings.length - count('범위 위반')),
    adoptionRate: rate(adopted, decidable),
    falsePositiveRateUpperBound: rate(falsePositive, decidable),
    outOfScope: count('범위 위반'),
  };
}

const prs = fetchPrs();
const excluded = {};
const findings = [];
const notReviewed = [];
let noticeCount = 0;
let statusCount = 0;
for (const pr of prs) {
  const reason = exclusionReason(pr, TO) || scopeReason(pr);
  if (reason) { (excluded[reason] = excluded[reason] || []).push(pr.number); continue; }
  const r = collect(pr);
  findings.push(...r.findings);
  noticeCount += r.notices;
  statusCount += r.statusComments;
  // 기능정의서 REV-06: 리뷰가 게시되지 않은 PR은 운영자가 @codex review로 재요청한다
  if (!r.reviewed && !pr.isDraft && pr.state === 'OPEN') notReviewed.push({ number: pr.number, url: pr.url, state: r.lastState });
}

const summary = {
  repo: REPO, bot: BOT, scope: SCOPE || 'all', period: `${args.from || '2026-11-23'} ~ ${args.to || '2026-11-30'} (KST)`,
  totalPrsInPeriod: prs.length,
  excluded: Object.fromEntries(Object.entries(excluded).map(([k, v]) => [k, v.length])),
  all: tally(findings),
  P0: tally(findings.filter((f) => f.priority === 'P0')),
  P1: tally(findings.filter((f) => f.priority === 'P1')),
  unknownPriority: findings.filter((f) => f.priority === '미상' && f.result !== '범위 위반').length,
  noticeComments: noticeCount,
  statusComments: statusCount,
  openPrsWithoutReview: notReviewed.map((p) => p.number),
};
console.log(JSON.stringify(summary, null, 2));
if (args.json) fs.writeFileSync(args.json, JSON.stringify({ summary, excluded, findings, notReviewed }, null, 2));

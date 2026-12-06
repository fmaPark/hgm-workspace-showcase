#!/usr/bin/env node
// 첫 리뷰 소요 시간 측정 (성공 지표 정의서 2.1)
// 사용법: node metrics/first_review_time.js --from 2026-09-18 --to 2026-10-18 [--grace 7] [--repo owner/name] [--json out.json]
// --grace N: 기간 끝 이후 N일까지 달린 리뷰도 첫 리뷰로 인정한다 (기간 막바지 PR이 잘려 "리뷰 없음"으로 잡히는 것 방지)
// 날짜는 KST 기준, 기간은 from 00:00:00 ~ to 23:59:59. gh CLI 로그인 필요.

const { execFileSync } = require('child_process');
const fs = require('fs');
const { isBot, exclusionReason } = require('./lib/pr-filters');

const args = Object.fromEntries(
  process.argv.slice(2).reduce((acc, v, i, a) => (v.startsWith('--') ? acc.concat([[v.slice(2), a[i + 1]]]) : acc), [])
);
const REPO = args.repo || 'hoegidong-makgulli/hgm-workspace';
// 측정 대상 PR 기준(GitHub Flow)은 lib/pr-filters.js에 있다
const kst = (d, end) => new Date(`${d}T${end ? '23:59:59' : '00:00:00'}+09:00`);
const FROM = kst(args.from || '2026-09-18');
const TO = kst(args.to || '2026-10-18', true);
const GRACE_DAYS = Number(args.grace || 0);
// 리뷰 관찰 종료 시점: 기간 끝 + 유예 일수
const OBSERVE_TO = new Date(TO.getTime() + GRACE_DAYS * 86400000);
const observationComplete = Date.now() >= OBSERVE_TO.getTime();
if (!observationComplete) {
  console.error(`주의: 관찰 종료 시점(${OBSERVE_TO.toISOString()})이 아직 지나지 않아 "리뷰 없는 PR"에 아직 리뷰를 기다리는 PR이 섞입니다.`);
}

const QUERY = `query($q:String!,$cursor:String){
  search(query:$q,type:ISSUE,first:50,after:$cursor){
    pageInfo{hasNextPage endCursor}
    nodes{... on PullRequest{
      number title url createdAt closedAt mergedAt state baseRefName headRefName
      author{login __typename}
      timelineItems(first:100,itemTypes:[READY_FOR_REVIEW_EVENT,CONVERT_TO_DRAFT_EVENT,REVIEW_REQUESTED_EVENT]){
        nodes{__typename ... on ReadyForReviewEvent{createdAt} ... on ConvertToDraftEvent{createdAt} ... on ReviewRequestedEvent{createdAt}}
      }
      reviews(first:100){nodes{submittedAt state author{login __typename}}}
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

function measure(pr) {
  const events = pr.timelineItems.nodes;
  const draftEvents = events.filter((e) => e.__typename !== 'ReviewRequestedEvent');
  // 첫 draft 관련 이벤트가 Ready 전환이면 Draft로 생성된 PR
  const createdAsDraft = draftEvents.length > 0 && draftEvents[0].__typename === 'ReadyForReviewEvent';
  const ready = createdAsDraft ? new Date(draftEvents[0].createdAt) : new Date(pr.createdAt);
  const request = events.find((e) => e.__typename === 'ReviewRequestedEvent');
  const hasReviewer = Boolean(request);

  const reviews = pr.reviews.nodes
    .filter((r) => r.submittedAt && !isBot(r.author) && r.author.login !== pr.author.login)
    .map((r) => ({ at: new Date(r.submittedAt), by: r.author.login, state: r.state }))
    .filter((r) => r.at >= ready && r.at <= OBSERVE_TO)
    .sort((a, b) => a.at - b.at);

  // 리뷰어 지정 전에 리뷰가 먼저 달렸으면 지정 시각을 기다리지 않고 Ready 시각부터 잰다
  const requestedAt = hasReviewer ? new Date(request.createdAt) : null;
  const reviewedBeforeRequest = hasReviewer && reviews.length > 0 && reviews[0].at < requestedAt;
  const start = hasReviewer && !reviewedBeforeRequest ? new Date(Math.max(ready, requestedAt)) : ready;
  const firstReview = reviews.find((r) => r.at >= start);

  return {
    number: pr.number, title: pr.title, base: pr.baseRefName, author: pr.author.login,
    createdAsDraft, hasReviewer, reviewedBeforeRequest, start: start.toISOString(),
    firstReview: firstReview ? { at: firstReview.at.toISOString(), by: firstReview.by, state: firstReview.state } : null,
    seconds: firstReview ? Math.round((firstReview.at - start) / 1000) : null,
  };
}

const median = (xs) => {
  const s = [...xs].sort((a, b) => a - b);
  const m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
};
const hours = (sec) => (sec / 3600).toFixed(1);

const prs = fetchPrs();
const excluded = {};
const rows = [];
for (const pr of prs) {
  const reason = exclusionReason(pr, TO);
  if (reason) { (excluded[reason] = excluded[reason] || []).push(pr.number); continue; }
  rows.push(measure(pr));
}
const reviewed = rows.filter((r) => r.seconds !== null);
const noReview = rows.filter((r) => r.seconds === null);
const secs = reviewed.map((r) => r.seconds);

const summary = {
  repo: REPO, period: `${args.from || '2026-09-18'} ~ ${args.to || '2026-10-18'} (KST)`,
  graceDays: GRACE_DAYS, observeUntil: OBSERVE_TO.toISOString(), observationComplete,
  totalPrsInPeriod: prs.length,
  excluded: Object.fromEntries(Object.entries(excluded).map(([k, v]) => [k, v.length])),
  targetPrs: rows.length,
  reviewedPrs: reviewed.length,
  noReviewPrs: noReview.length,
  noReviewRatio: rows.length ? +(noReview.length / rows.length * 100).toFixed(1) : null,
  medianHours: secs.length ? +hours(median(secs)) : null,
  meanHours: secs.length ? +hours(secs.reduce((a, b) => a + b, 0) / secs.length) : null,
  withoutReviewerCount: reviewed.filter((r) => !r.hasReviewer).length,
};
console.log(JSON.stringify(summary, null, 2));
if (args.json) fs.writeFileSync(args.json, JSON.stringify({ summary, excluded, rows }, null, 2));

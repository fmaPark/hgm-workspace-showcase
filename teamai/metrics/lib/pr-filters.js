// 성공 지표 스크립트가 함께 쓰는 측정 대상 PR 판별 (성공 지표 정의서 2.1, GitHub Flow 기준)
// first_review_time.js와 review_bot_feedback.js가 같은 기준을 쓰도록 이 파일 한 곳에서만 고친다.

// master와 통합 브랜치(feature/<분류>/base)가 대상. develop·release는 전환 전 기간 측정용으로 남긴다
const INTEGRATION = /^feature\/.+\/base$/;
const LEGACY = ['develop', 'release'];

const isTargetBase = (b) => b === 'master' || INTEGRATION.test(b) || LEGACY.includes(b);

// 동기화 PR: merge-down(head가 master·develop·release), sync/*, 통합 브랜치 → master (하위 PR에서 이미 리뷰된 묶음)
const isSyncPr = (pr) => pr.headRefName === 'master' || LEGACY.includes(pr.headRefName) || pr.headRefName.startsWith('sync/')
  || (pr.baseRefName === 'master' && INTEGRATION.test(pr.headRefName));

const isBot = (a) => !a || a.__typename === 'Bot' || /\[bot\]$/.test(a.login);

// 측정 대상에서 빠지는 이유. 대상이면 null. to는 측정 종료 시점(Date)
function exclusionReason(pr, to) {
  if (!isTargetBase(pr.baseRefName)) return 'Base 브랜치 대상 아님';
  if (isSyncPr(pr)) return '동기화·배포 PR';
  if (isBot(pr.author)) return '봇 PR';
  if (pr.state === 'CLOSED' && !pr.mergedAt && new Date(pr.closedAt) <= to) return '머지 없이 닫힘';
  return null;
}

module.exports = { INTEGRATION, LEGACY, isTargetBase, isSyncPr, isBot, exclusionReason };

import { REPO, VERSION } from '../about';

/** 去 GitHub 开一个新问题，填的是 .github/ISSUE_TEMPLATE/feedback.yml。只带版本号和第几步：零件名、报告里的话是别人的，由他自己写 */
export const feedbackUrl = (step?: number | string, version = VERSION) => `${REPO}/issues/new?${new URLSearchParams({ template: 'feedback.yml', version, ...(step && { step: typeof step === 'number' ? `第 ${step} 步` : step }) })}`;
export const Feedback = ({ step, version }: { step?: number | string; version?: string }) => <a className="link feedback" href={feedbackUrl(step, version)} target="_blank" rel="noreferrer">反馈问题</a>;

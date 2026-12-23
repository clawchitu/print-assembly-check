import fs from 'node:fs';
import path from 'node:path';
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import { VERSION } from '../src/about';
import { Setup } from '../src/pages/Setup';
import { feedbackUrl } from '../src/ui/Feedback';

afterEach(cleanup);
const root = path.join(import.meta.dirname, '../..');
const form = fs.readFileSync(path.join(root, '.github/ISSUE_TEMPLATE/feedback.yml'), 'utf8');

it('开的是仓库里有的那张表，带过去的每一样表上都有格', () => {
  const at = new URL(feedbackUrl(3, '0.1.1'));
  expect(at.origin + at.pathname).toBe('https://github.com/clawchitu/print-assembly-check/issues/new');
  const { template, ...rest } = Object.fromEntries(at.searchParams);
  expect(template).toBe('feedback.yml');
  expect(rest).toEqual({ step: '第 3 步', version: '0.1.1' });         // 只有这两样：零件名和报告里的话不替人发出去
  for (const id of Object.keys(rest)) expect(form).toContain(`id: ${id}\n`);
  expect(new URL(feedbackUrl('动起来')).searchParams.get('step')).toBe('动起来');
  expect(new URL(feedbackUrl()).searchParams.get('version')).toBe(VERSION);
  expect(fs.readFileSync(path.join(root, 'pyproject.toml'), 'utf8')).toContain(`version = "${VERSION}"`);
});
it('「怎么装」页说清零件不会自动带上', () => {
  render(<Setup />);
  expect(screen.getByRole('link', { name: '反馈问题' }).getAttribute('href')).toBe(feedbackUrl());
  expect(screen.getByText(/零件文件不会自动带上/)).toBeTruthy();
});

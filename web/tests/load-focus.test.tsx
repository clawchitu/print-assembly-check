import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { LoadSetup, type LoadSetupProps } from '../src/move/LoadSetup';

afterEach(cleanup);
const no = vi.fn();
const at = (pointing: boolean, on: string | null, off = false) => {
  const p: LoadSetupProps = { up: 'said', volts: null, choices: [], hand: { grams: 200, on }, motors: false, pointing, wires: [], onVolts: no, onHand: no, onPoint: no, onWire: no, onDone: no };
  return <>{!off && <button>选一个件</button>}<LoadSetup {...p} /></>;
};

it('点过的按钮没了，键盘停在换上来的那一个', () => {
  const { rerender } = render(at(true, null));
  screen.getByText('选一个件').focus();
  fireEvent.keyDown(screen.getByText('选一个件'), { key: 'Enter' });
  rerender(at(false, '夹爪', true));
  expect(document.activeElement?.textContent).toBe('换个地方');
  rerender(at(true, '夹爪', true));
  expect(document.activeElement?.textContent).toBe('不换了');
});

it('用鼠标在 3D 里点的，不动它', () => {
  const { rerender } = render(at(true, null, true));
  fireEvent.keyDown(document.body, { key: 'a' });
  fireEvent.pointerDown(document.body);
  rerender(at(false, '夹爪', true));
  expect(document.activeElement).toBe(document.body);
});

it('人停在别处时不抢', () => {
  const { rerender } = render(at(false, '夹爪'));
  expect(document.activeElement).toBe(document.body);        // 刚打开也不抢
  screen.getByText('选一个件').focus();
  fireEvent.keyDown(screen.getByText('选一个件'), { key: 'Tab' });
  rerender(at(true, '夹爪'));
  expect(document.activeElement?.textContent).toBe('选一个件');
});

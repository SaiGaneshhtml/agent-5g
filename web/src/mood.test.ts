import { expect, test } from 'vitest';
import { Problem, Status } from './api';
import { feel } from './mood';

const NOW = Date.parse('2026-12-26T10:00:00Z');
const ago = (seconds: number) => new Date(NOW - seconds * 1000).toISOString();
const problem = (changes: object): Problem => ({ id: 1, app: 'Shop', service: 'db', label: 'Database', started: ago(90), ended: null, stage: 'looking', ...changes });
const status = (problems: Problem[] = [], app: object = {}, all: object = {}): Status => ({
  signed_in: true, password_ready: true, ai: true, problems, ...all,
  apps: [{ name: 'Shop', docker: true, checked: ago(1), paused: false, services: [{ name: 'db', label: 'Database', state: 'ok', reason: '', because: [] }], ...app }]
});
const report = (command: string | null) => ({ report: { command } });
const down = { services: [{ name: 'db', label: 'Database', state: 'checking', reason: '', because: [] }] };

test.each([
  ['no answer from the agent', status(), true, 'lost'],
  ['nothing loaded yet', null, false, 'checking'],
  ['Docker is closed', status([], { docker: false }), false, 'lost'],
  ['Docker was closed from the start', status([], { docker: false, checked: null }), false, 'lost'],
  ['all is well', status(), false, 'watching'],
  ['one bad check', status([], down), false, 'checking'],
  ['the AI is working', status([problem({})]), false, 'looking'],
  ['a safe fix is ready', status([problem({ stage: 'waiting', ...report('docker compose ...') })]), false, 'waiting'],
  ['no safe fix exists', status([problem({ stage: 'waiting', ...report(null) })]), false, 'help'],
  ['two fixes were used', status([problem({ stage: 'help', ...report(null) })]), false, 'help'],
  ['a fix is running', status([problem({ stage: 'waiting', ...report('x') }), problem({ id: 2, stage: 'fixing' })]), false, 'fixing'],
  ['just repaired', status([problem({ ended: ago(20), stage: 'done' })]), false, 'happy'],
  ['just repaired, cards not updated yet', status([problem({ ended: ago(2), stage: 'done' })], { services: [{ ...down.services[0], state: 'broken' }] }), false, 'happy'],
  ['another part fails right after a repair', status([problem({ ended: ago(2), stage: 'done' })], down), false, 'checking'],
  ['repaired long ago', status([problem({ ended: ago(200), stage: 'done' })]), false, 'watching'],
  ['paused', status([], { paused: true }), false, 'sleeping'],
  ['paused, and something is down', status([], { paused: true, ...down }), false, 'sleeping']
] as [string, Status | null, boolean, string][])('%s', (_, now, lost, mood) => expect(feel(now, lost, NOW).mood).toBe(mood));

test('shows the real step while it works', () => {
  expect(feel(status([problem({ steps: [{ time: ago(2), text: 'Reading the logs of db' }] })]), false, NOW).line).toBe('Reading the logs of db');
});

test('a visitor learns nothing about the cause', () => {
  expect(feel(status([problem({ stage: 'waiting' })], {}, { signed_in: false }), false, NOW).line).toContain('Sign in');
});

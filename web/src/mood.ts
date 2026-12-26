import { Problem, Status } from './api';

export type Mood = 'watching' | 'checking' | 'looking' | 'waiting' | 'fixing' | 'help' | 'happy' | 'sleeping' | 'lost';
export interface Feeling { mood: Mood; headline: string; line: string }

const HAPPY_FOR = 60_000;
const names = (problems: Problem[]) => `${problems.map(p => p.label).join(', ')} ${problems.length === 1 ? 'is' : 'are'}`;

/** Decides what the robot shows. It only reads the real status, so the robot can never show something that is not happening. */
export function feel(status: Status | null, lost: boolean, now: number): Feeling {
  if (lost) return { mood: 'lost', headline: 'Agent 5G is not answering. Is it still running?', line: 'I cannot see anything right now.' };
  if (!status || status.apps.some(a => a.docker && !a.checked)) return { mood: 'checking', headline: 'Checking...', line: 'Having a first look.' };
  if (status.apps.some(a => !a.docker)) return { mood: 'lost', headline: 'Docker does not answer. Is Docker Desktop open?', line: 'I cannot see the containers without it.' };

  const open = status.problems.filter(p => !p.ended);
  if (open.length) {
    const headline = `${names(open)} not working.`;
    const at = (stage: Problem['stage']) => open.find(p => p.stage === stage);
    const step = (p: Problem, other: string) => p.steps?.at(-1)?.text ?? other;

    const fixing = at('fixing');
    if (fixing) return { mood: 'fixing', headline, line: step(fixing, 'Fixing it now.') };
    const looking = at('looking');
    if (looking) return { mood: 'looking', headline, line: step(looking, 'Finding the cause.') };
    if (!status.signed_in) return { mood: 'waiting', headline, line: 'I know more. Sign in to see it.' };
    const waiting = open.find(p => p.stage === 'waiting' && p.report?.command);
    if (waiting) {
      const later = waiting.remind_at && new Date(waiting.remind_at).getTime() > now;
      return { mood: 'waiting', headline, line: later ? 'You said later. I am still watching.' : 'I found a safe fix. May I run it?' };
    }
    return { mood: 'help', headline, line: 'A restart will not solve this. A person needs to look.' };
  }

  if (status.apps.every(a => a.paused)) return { mood: 'sleeping', headline: 'Watching is paused.', line: 'Press Resume watching to wake me up.' };
  const ended = status.problems.filter(p => now - new Date(p.ended!).getTime() < HAPPY_FOR);
  // Right after a fix the cards are a few seconds old. That is not a new change.
  const old = (state: string) => ended.length > 0 && (state === 'broken' || state === 'affected');
  if (status.apps.some(a => !a.paused && a.services.some(s => s.state !== 'ok' && !old(s.state)))) {
    return { mood: 'checking', headline: 'Something changed. Checking again...', line: 'One bad check can be bad luck. I look twice.' };
  }
  if (ended.length) return { mood: 'happy', headline: 'Everything is working.', line: `${names(ended)} working again.` };
  return { mood: 'watching', headline: 'Everything is working.', line: 'I am keeping an eye on it.' };
}

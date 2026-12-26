export type State = 'ok' | 'broken' | 'affected' | 'checking' | 'starting' | 'down';

export interface Service { name: string; label: string; state: State; reason: string; because: string[] }
export interface WatchedApp { name: string; docker: boolean; checked: string | null; paused: boolean; services: Service[] }

export interface Report {
  id: number; by_ai: boolean; tokens: number; cause: string; impact: string; confidence: 'low' | 'medium' | 'high';
  proof: { id: string; quote: string }[]; action: 'start' | 'restart' | 'none'; advice: string; command: string | null; memories?: string[];
}

export interface Problem {
  id: number; app: string; service: string; label: string; started: string; ended: string | null;
  stage: 'looking' | 'waiting' | 'fixing' | 'help' | 'done';
  // Only sent to a signed-in person.
  reason?: string; remind_at?: string | null; report?: Report | null;
  steps?: { time: string; text: string }[]; fixes?: { action: string; time: string; result: string }[];
}

export interface Found { title: string; text: string }

export interface Status { signed_in: boolean; password_ready: boolean; ai: boolean; apps: WatchedApp[]; problems: Problem[] }

export async function getStatus(): Promise<Status> {
  const response = await fetch('/api/status');
  if (!response.ok) throw new Error('Agent 5G is not answering.');
  return response.json();
}

/** Sends a button press. Throws an error with a sentence a person can read. */
export async function send(path: string, body: object = {}): Promise<unknown> {
  const response = await fetch(`/api/${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  if (response.ok) return response.json();
  const answer = await response.json().catch(() => null);
  throw new Error(typeof answer?.detail === 'string' ? answer.detail : 'That did not work. Please try again.');
}

export const time = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
export const day = (iso: string) => new Date(iso).toLocaleDateString([], { day: 'numeric', month: 'short' });

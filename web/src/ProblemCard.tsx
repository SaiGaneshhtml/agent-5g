import { useState } from 'react';
import { Problem, send, time } from './api';

const STAGE = {
  looking: 'Finding the cause',
  waiting: 'Waiting for you',
  fixing: 'Fixing',
  help: 'Needs a person',
  done: 'Working again'
};

export function ProblemCard({ problem, refresh }: { problem: Problem; refresh: () => void }) {
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const { report } = problem;

  async function press(path: string, body?: object) {
    setBusy(true);
    setMessage('');
    try {
      await send(`problems/${problem.id}/${path}`, body);
    } catch (error) {
      setMessage((error as Error).message);
    }
    refresh();
    setBusy(false);
  }

  async function copy(command: string) {
    try {
      await navigator.clipboard.writeText(command);
      setMessage('Copied. Run it in your terminal and I will check the result.');
    } catch {
      setMessage('Could not copy. Select the command and copy it.');
    }
  }

  const working = problem.stage === 'looking' || problem.stage === 'fixing';
  const snoozed = problem.remind_at && new Date(problem.remind_at) > new Date();

  if (snoozed && !working) {
    return (
      <article className="problem quiet" aria-labelledby={`p${problem.id}`}>
        <h3 id={`p${problem.id}`}>{problem.label} is not working</h3>
        <p className="soft">I will show this again at {time(problem.remind_at!)}.</p>
      </article>
    );
  }

  return (
    <article className="problem" aria-labelledby={`p${problem.id}`}>
      <header>
        <h3 id={`p${problem.id}`}>{problem.label} is not working</h3>
        <span className="tag">{STAGE[problem.stage]}</span>
      </header>
      <p className="soft">{problem.remind_at && 'Reminder: this is still broken. '}{problem.app}, since {time(problem.started)}</p>

      {report && problem.stage !== 'looking' && (
        <>
          <p className="cause">{report.cause}</p>
          <p>{report.impact}</p>
          {report.proof.length > 0 && (
            <div>
              <h4>Proof</h4>
              <ul className="proof">{report.proof.map((p, i) => <li key={i}><code>{p.quote}</code></li>)}</ul>
            </div>
          )}
          {!!report.memories?.length && <p className="soft">Helped by: {report.memories.join('; ')}</p>}
          <h4>What to do</h4>
          <p>{report.advice}</p>
          {report.command && <pre>{report.command}</pre>}
          <p className="soft">
            {report.by_ai ? `Explained by AI. Confidence: ${report.confidence}. Tokens used: ${report.tokens}.` : 'Basic check, without AI.'}
          </p>
        </>
      )}

      {!working && report && (
        <div className="buttons">
          {report.command && (
            <>
              <button className="main" disabled={busy} onClick={() => press('fix', { report_id: report.id })}>Fix it for me</button>
              <button disabled={busy} onClick={() => copy(report.command!)}>Copy command</button>
            </>
          )}
          <button disabled={busy} onClick={() => press('look-again')}>Look again</button>
          {!problem.remind_at && <button disabled={busy} onClick={() => press('later')}>Later</button>}
        </div>
      )}
      <p role="status" className="message">{message}</p>

      {!!problem.steps?.length && (
        <details open={working}>
          <summary>What I did</summary>
          <ol className="steps">{problem.steps.map((s, i) => <li key={i}><span className="soft">{time(s.time)}</span> {s.text}</li>)}</ol>
        </details>
      )}
    </article>
  );
}

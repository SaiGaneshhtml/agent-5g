import { useCallback, useEffect, useState } from 'react';
import { Problem, Service, State, Status, WatchedApp, day, getStatus, send, time } from './api';
import { ProblemCard } from './ProblemCard';
import { SignIn } from './SignIn';

const WORDS: Record<State, string> = {
  ok: '✓ Working', broken: '✕ Broken', affected: '! Affected', checking: '… Checking again', starting: '… Starting', down: '– Down (paused)'
};

function headline({ apps, problems }: Status): string {
  if (apps.some(a => !a.docker)) return 'Docker does not answer. Is Docker Desktop open?';
  if (apps.some(a => !a.checked)) return 'Checking...';
  const open = problems.filter(p => !p.ended);
  if (open.length) return `${open.map(p => p.label).join(', ')} ${open.length === 1 ? 'is' : 'are'} not working.`;
  if (apps.some(a => a.services.some(s => s.state !== 'ok'))) return 'Something changed. Checking again...';
  return 'Everything is working.';
}

function ServiceCard({ service, docker }: { service: Service; docker: boolean }) {
  return (
    <li className="card">
      <strong>{service.label}</strong>
      <span className={`state ${docker ? service.state : 'checking'}`}>{docker ? WORDS[service.state] : '? Unknown'}</span>
      <span className="soft">{!docker ? 'Docker does not answer' : service.because.length ? `Because of: ${service.because.join(', ')}` : service.reason}</span>
    </li>
  );
}

function AppSection({ app, signedIn, refresh }: { app: WatchedApp; signedIn: boolean; refresh: () => void }) {
  const [error, setError] = useState('');
  const toggle = () =>
    send(`apps/${encodeURIComponent(app.name)}/${app.paused ? 'resume' : 'pause'}`).then(() => setError(''), e => setError(e.message)).finally(refresh);
  return (
    <section>
      <div className="row">
        <h2>{app.name}</h2>
        {signedIn && <button onClick={toggle}>{app.paused ? 'Resume watching' : 'Pause'}</button>}
      </div>
      {app.paused && <p>Paused. I will not report or fix anything here until you resume.</p>}
      <p role="alert" className="message">{error}</p>
      <ul className="cards">{app.services.map(s => <ServiceCard key={s.name} service={s} docker={app.docker} />)}</ul>
    </section>
  );
}

function DiaryRow({ problem }: { problem: Problem }) {
  const fixed = problem.fixes?.some(f => f.result === 'fixed');
  return (
    <li>
      <strong>{problem.app}: {problem.label}</strong>
      <span className="soft">{day(problem.started)}, {time(problem.started)} to {time(problem.ended!)}</span>
      {problem.report && <span>{problem.report.cause}</span>}
      {problem.fixes && <span className="soft">{fixed ? 'Fixed by the agent after your yes.' : 'Fixed without the agent.'}</span>}
    </li>
  );
}

export function App() {
  const [status, setStatus] = useState<Status | null>(null);
  const [lost, setLost] = useState(false);

  const refresh = useCallback(async () => {
    try {
      setStatus(await getStatus());
      setLost(false);
    } catch {
      setLost(true);
    }
  }, []);

  useEffect(() => {
    let timer: number;
    const loop = async () => {
      await refresh();
      timer = window.setTimeout(loop, 2000);
    };
    void loop();
    return () => clearTimeout(timer);
  }, [refresh]);

  const text = lost ? 'Agent 5G is not answering. Is it still running?' : status ? headline(status) : 'Checking...';
  useEffect(() => { document.title = status?.problems.some(p => !p.ended) ? `Problem: ${text}` : 'Agent 5G'; }, [status, text]);

  const open = status?.problems.filter(p => !p.ended) ?? [];
  const past = status?.problems.filter(p => p.ended) ?? [];
  const checked = status?.apps.map(a => a.checked).filter(Boolean).sort().at(-1);

  return (
    <main>
      <div className="row">
        <h1>Agent 5G</h1>
        {status?.signed_in && <button onClick={() => send('sign-out').finally(refresh)}>Sign out</button>}
      </div>
      <p className="headline" role="status">{text}</p>
      {checked && <p className="soft">Last check: {time(checked)}{status && !status.ai && '. AI is off: no key is set.'}</p>}

      {status && !status.signed_in && <SignIn ready={status.password_ready} done={refresh} />}
      {status?.signed_in && open.map(p => <ProblemCard key={p.id} problem={p} refresh={refresh} />)}
      {status?.apps.map(a => <AppSection key={a.name} app={a} signedIn={status.signed_in} refresh={refresh} />)}

      <section>
        <h2>Diary</h2>
        {past.length ? <ul className="diary">{past.map(p => <DiaryRow key={p.id} problem={p} />)}</ul> : <p className="soft">No past problems yet.</p>}
      </section>
    </main>
  );
}

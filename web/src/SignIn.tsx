import { FormEvent, useState } from 'react';
import { send } from './api';

export function SignIn({ ready, done }: { ready: boolean; done: () => void }) {
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');

  async function submit(event: FormEvent) {
    event.preventDefault();
    try {
      await send('sign-in', { password });
      done();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  if (!ready) return <p className="soft">To see details and fix problems, set a password first: <code>python -m agent5g.setup</code></p>;
  return (
    <form className="sign-in" onSubmit={submit}>
      <label htmlFor="password">Sign in to see the cause and fix problems</label>
      <div>
        <input id="password" type="password" autoComplete="current-password" required value={password} onChange={e => setPassword(e.target.value)} />
        <button className="main">Sign in</button>
      </div>
      <p role="alert" className="message">{error}</p>
    </form>
  );
}

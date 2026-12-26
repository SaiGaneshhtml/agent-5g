import { FormEvent, useState } from 'react';
import { Found, send } from './api';

/** Searches past problems and guides by meaning. It only finds texts, it does not write an answer. */
export function Search() {
  const [text, setText] = useState('');
  const [found, setFound] = useState<Found[] | null>(null);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);

  async function search(event: FormEvent) {
    event.preventDefault();
    if (!text.trim()) return;
    setBusy(true);
    setMessage('Searching...');
    try {
      const answer = (await send('search', { text })) as Found[];
      setFound(answer);
      setMessage(answer.length ? `${answer.length} found` : 'Nothing similar found.');
    } catch (error) {
      setFound(null);
      setMessage((error as Error).message);
    }
    setBusy(false);
  }

  return (
    <form className="search" onSubmit={search}>
      <label htmlFor="search">Search past problems and guides</label>
      <div>
        <input id="search" type="search" maxLength={300} value={text} onChange={e => setText(e.target.value)} />
        <button disabled={busy}>Search</button>
      </div>
      <p role="status" className="message soft">{message}</p>
      {!!found?.length && (
        <ul className="diary">{found.map((f, i) => <li key={i}><strong>{f.title}</strong><span className="text">{f.text}</span></li>)}</ul>
      )}
    </form>
  );
}

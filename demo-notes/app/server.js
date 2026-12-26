const http = require('http');
const cache = require('./cache');

const limit = Number(process.env.NOTES_LIMIT);
if (!Number.isInteger(limit)) {
  console.error(`NOTES_LIMIT must be a whole number, but it is "${process.env.NOTES_LIMIT}"`);
  process.exit(1);
}

http.createServer(async (request, response) => {
  let code = 200, body = { status: 'ok' };
  try {
    await cache('SET last-visit now');
  } catch (error) {
    console.error('Could not save:', error.message);
    code = 500;
    body = { status: 'error' };
  }
  response.writeHead(code, { 'Content-Type': 'application/json' }).end(JSON.stringify(body));
}).listen(3000, () => console.log('Notes is listening on port 3000'));

process.on('SIGTERM', () => process.exit(0));

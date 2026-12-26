// Sends one command to Redis. Small on purpose, so no package is needed.
const net = require('net');

module.exports = command =>
  new Promise((resolve, reject) => {
    const socket = net.connect(6379, 'cache');
    const fail = error => { socket.destroy(); reject(error); };
    socket.setTimeout(2000, () => fail(new Error('The cache did not answer in 2 seconds')));
    socket.on('error', fail);
    socket.on('connect', () => socket.write(`${command}\r\n`));
    socket.on('data', data => {
      const answer = data.toString().trim();
      socket.end();
      answer.startsWith('-') ? reject(new Error(`The cache refused: ${answer.slice(1)}`)) : resolve(answer);
    });
  });

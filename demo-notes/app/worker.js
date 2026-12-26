const cache = require('./cache');

console.log('The worker started');
setInterval(() => cache('PING').catch(error => console.error('The worker cannot reach the cache:', error.message)), 5000);
process.on('SIGTERM', () => { console.log('The worker was asked to stop'); process.exit(0); });

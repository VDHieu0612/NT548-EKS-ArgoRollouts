// CI fixture only: refuses external hosts, credentials and application databases.
const { createRequire } = require('node:module');
const { readFileSync } = require('node:fs');
const path = require('node:path');

async function seed(backendDir, uri) {
  const parsed = new URL(uri);
  if (parsed.protocol !== 'mongodb:' || !['127.0.0.1', 'localhost'].includes(parsed.hostname)
      || parsed.pathname !== '/wanderlust_ci' || parsed.username || parsed.password
      || parsed.search || parsed.hash) {
    throw new Error('Seed accepts only a local mongodb:// host and database wanderlust_ci without credentials/options.');
  }
  const appRequire = createRequire(path.join(path.resolve(backendDir), 'package.json'));
  const mongoose = appRequire('mongoose');
  const posts = JSON.parse(readFileSync(path.join(backendDir, 'data/sample_posts.json'), 'utf8'));
  if (!Array.isArray(posts) || posts.length < 2 || posts.filter(p => p.isFeaturedPost).length < 2) {
    throw new Error('Fixture must include multiple posts and multiple featured posts.');
  }
  // Let MongoDB generate ObjectIds; retain the application fixture's content.
  const cleaned = posts.map(({ _id, ...post }) => {
    const time = new Date(post.timeOfPost?.$date || post.timeOfPost);
    if (Number.isNaN(time.getTime())) throw new Error('Invalid fixture timestamp.');
    return { ...post, timeOfPost: time };
  });
  try {
    await mongoose.connect(uri, { serverSelectionTimeoutMS: 15000 });
    // This reset is restricted above to the disposable CI database on localhost.
    await mongoose.connection.collection('posts').deleteMany({});
    await mongoose.connection.collection('posts').insertMany(cleaned);
    console.log(`Seeded ${cleaned.length} posts into the isolated CI database.`);
  } finally {
    await mongoose.disconnect();
  }
}

if (require.main === module) {
  seed(process.argv[2] || path.resolve(__dirname, '../..', 'app/backend'), process.env.MONGODB_URI || '')
    .catch(() => { console.error('CI fixture seed failed; check local MongoDB availability and fixture.'); process.exitCode = 1; });
}
module.exports = { seed };

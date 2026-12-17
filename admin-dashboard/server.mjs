import express from 'express';
import { MongoClient, ObjectId } from 'mongodb';
import { createHmac, timingSafeEqual } from 'node:crypto';
import { fileURLToPath } from 'node:url';

const { MONGODB_URI, MONGODB_DATABASE = 'Gen3DModel', ADMIN_SESSION_SECRET, PORT = 3000 } = process.env;
if (!MONGODB_URI || !ADMIN_SESSION_SECRET || ADMIN_SESSION_SECRET.length < 32) {
  throw new Error('Configure MONGODB_URI and an ADMIN_SESSION_SECRET of at least 32 characters.');
}
const db = new MongoClient(MONGODB_URI, { serverSelectionTimeoutMS: 5000 }).db(MONGODB_DATABASE);
const credentials = db.collection('team_credentials');
const app = express();
const dist = fileURLToPath(new URL('./dist', import.meta.url));
const cookieName = 'gen3d_admin';
const cookieOptions = { httpOnly: true, secure: process.env.NODE_ENV === 'production', sameSite: 'strict', path: '/api' };
const duration = 30 * 24 * 60 * 60 * 1000;
const projection = { user_name: 1, team_name: 1, role: 1 };
const adminRole = /^admin$/i;
const sign = value => createHmac('sha256', ADMIN_SESSION_SECRET).update(value).digest('hex');

app.disable('x-powered-by');
app.use(express.json({ limit: '4kb' }));
app.use('/api', (_, res, next) => { res.set('Cache-Control', 'no-store'); next(); });
app.use((_, res, next) => {
  res.set('Content-Security-Policy', "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'");
  res.set('X-Content-Type-Options', 'nosniff');
  res.set('Referrer-Policy', 'no-referrer');
  next();
});

const attempts = new Map();
app.post('/api/login', async (req, res) => {
  const now = Date.now();
  for (const [ip, record] of attempts) if (record.until <= now) attempts.delete(ip);
  const ip = req.ip;
  const record = attempts.get(ip) ?? { count: 0, until: now + 60_000 };
  if (record.count >= 10) return res.status(429).json({ error: 'Too many attempts. Try again in a minute.' });
  attempts.set(ip, { ...record, count: record.count + 1 });
  const key = typeof req.body?.accessKey === 'string' ? req.body.accessKey.trim() : '';
  const admin = key && key.length <= 256
    ? await credentials.findOne({ access_key: key, role: adminRole }, { projection }) : null;
  if (!admin) return res.status(401).json({ error: 'An administrator access key is required.' });
  const payload = `${admin._id}.${now + duration}`;
  res.cookie(cookieName, `${payload}.${sign(payload)}`, { ...cookieOptions, maxAge: duration });
  res.json({ name: admin.user_name });
});

app.post('/api/logout', (_, res) => res.clearCookie(cookieName, cookieOptions).sendStatus(204));
app.use('/api', async (req, res, next) => {
  const cookie = (req.headers.cookie || '').split(';').map(part => part.trim())
    .find(part => part.startsWith(cookieName + '='));
  const token = cookie?.slice(cookieName.length + 1) ?? '';
  const match = /^([a-f0-9]{24})\.(\d{13})\.([a-f0-9]{64})$/.exec(token);
  if (match && Number(match[2]) > Date.now()
      && timingSafeEqual(Buffer.from(match[3], 'hex'), Buffer.from(sign(`${match[1]}.${match[2]}`), 'hex'))) {
    const admin = await credentials.findOne({ _id: new ObjectId(match[1]), role: adminRole }, { projection });
    if (admin) { req.admin = admin; return next(); }
  }
  res.status(401).json({ error: 'Sign in with an administrator access key.' });
});

app.get('/api/me', (req, res) => res.json({ name: req.admin.user_name }));
const usage = db.collection('monitor_usage');
const scenes = db.collection('monitor_metadata_sync');
const sessionOrder = { 'sessions.login_at': -1, _id: -1, 'sessions.session_id': 1 };

app.get('/api/operators', async (_, res) => {
  const [accounts, sessions, syncs] = await Promise.all([
    credentials.find({ role: /^segmentor$/i }, { projection: { _id: 0, user_name: 1, team_name: 1 } }).toArray(),
    usage.aggregate([
      { $unwind: '$sessions' }, { $sort: sessionOrder },
      { $group: { _id: { name: '$user_name', team: '$team_name' }, session: { $first: '$sessions' }, latestLogin: { $max: '$sessions.login_at' }, latestLogout: { $max: '$sessions.logout_at' } } },
    ]).toArray(),
    scenes.aggregate([
      { $match: { last_synced_by: { $type: 'string' }, synced_at: { $type: 'string' } } },
      { $group: { _id: { name: '$last_synced_by', team: '$team_name' }, latestSync: { $max: '$synced_at' }, latestUpdate: { $max: '$metadata.updated_at' }, latestStart: { $max: '$metadata.started_at' } } },
    ]).toArray(),
  ]);
  const operators = new Map();
  function ensure(name, team) {
    const key = JSON.stringify([name, team]);
    if (!operators.has(key)) operators.set(key, { name, team, active: false, latestSync: null, latestUpdate: null });
    return operators.get(key);
  }
  for (const a of accounts) ensure(a.user_name, a.team_name);
  function recordActivity(operator, ...values) {
    for (const value of values) {
      const timestamp = Date.parse(value);
      if (Number.isFinite(timestamp) && (!operator.latestUpdate || timestamp > Date.parse(operator.latestUpdate))) {
        operator.latestUpdate = new Date(timestamp).toISOString();
      }
    }
  }
  for (const { _id, session, latestLogin, latestLogout } of sessions) {
    const operator = ensure(_id.name, _id.team);
    operator.active = Boolean(session.login_at && !session.logout_at);
    recordActivity(operator, latestLogin, latestLogout);
  }
  for (const { _id, latestSync, latestUpdate, latestStart } of syncs) {
    const operator = ensure(_id.name, _id.team);
    operator.latestSync = latestSync;
    recordActivity(operator, latestUpdate, latestStart);
    if (!operator.latestUpdate) recordActivity(operator, latestSync);
  }
  res.json([...operators.values()].filter(a => a.name && a.team)
    .sort((a, b) => a.name.localeCompare(b.name) || a.team.localeCompare(b.team)));
});

function parseDay(day) {
  if (typeof day !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(day)) return null;
  const date = new Date(day + 'T00:00:00Z');
  return Number.isFinite(+date) && date.toISOString().slice(0,10) === day ? date : null;
}

app.get('/api/activity/:view', async (req, res) => {
  const { name, team, from, to } = req.query;
  if (![name, team].every(value => typeof value === 'string' && value.trim() && value.length <= 256)) {
    return res.status(400).json({ error: 'Select an operator.' });
  }
  const range = {};
  const start = from ? parseDay(from) : null;
  const end = to ? parseDay(to) : null;
  if ((from && !start) || (to && !end) || (start && end && start > end)) {
    return res.status(400).json({ error: 'Choose a valid date range.' });
  }
  if (start) range.$gte = start.toISOString().slice(0, 10);
  if (end) range.$lt = new Date(+end + 86400000).toISOString().slice(0, 10);
  const page = Math.max(1, Math.min(10000, Number.parseInt(req.query.page, 10) || 1));
  const limit = 25;
  const pagination = [{ $skip: (page - 1) * limit }, { $limit: limit + 1 }];
  let rows;
  if (req.params.view === 'sessions') {
    rows = await usage.aggregate([
      { $match: { team_name: team, user_name: name } }, { $unwind: '$sessions' },
      ...(Object.keys(range).length ? [{ $match: { 'sessions.login_at': range } }] : []),
      { $sort: sessionOrder }, ...pagination,
      { $project: { _id: 0, started: '$sessions.login_at', ended: '$sessions.logout_at',
        reason: '$sessions.logout_reason', estimated: '$sessions.estimated' } },
    ]).toArray();
  } else if (req.params.view === 'scenes') {
    rows = await scenes.find({
      team_name: team,
      $or: [{ last_synced_by: name }, { operators: name }],
      ...(Object.keys(range).length ? { synced_at: range } : {}),
    }, { projection: { _id: 1, patient_id: 1, last_synced_by: 1, operators: 1,
      synced_at: 1, trigger: 1, sync_count: 1, 'metadata.started_at': 1, 'metadata.updated_at': 1,
      'metadata.editor.slices': 1 } }).sort({ synced_at: -1, _id: -1 })
      .skip((page - 1) * limit).limit(limit + 1).toArray();
  } else return res.sendStatus(404);
  res.json({ rows: rows.slice(0, limit), hasMore: rows.length > limit });
});

app.use('/api', (_, res) => res.sendStatus(404));
app.use(express.static(dist));
app.get('/', (_, res) => res.sendFile('index.html', { root: dist }));
app.use((error, req, res, next) => {
  if (res.headersSent) return next(error);
  if (error.status === 400 || error.status === 413) return res.status(error.status).json({ error: 'Invalid request.' });
  res.status(503).json({ error: 'The activity service is unavailable.' });
});
app.listen(PORT, () => console.log('Gen3D Monitor Admin listening on port', PORT));


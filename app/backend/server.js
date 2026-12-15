import compression from 'compression';
import cookieParser from 'cookie-parser';
import cors from 'cors';
import express from 'express';
import client from 'prom-client';
import connectDB from './config/db.js';
import authRouter from './routes/auth.js';
import postsRouter from './routes/posts.js';

const app = express();
const appVersion = process.env.APP_VERSION || '1.0.0';

// ─── Prometheus Metrics ──────────────────────────────────────────────────────
const register = new client.Registry();
client.collectDefaultMetrics({ register, prefix: 'backend_' });

const httpRequestsTotal = new client.Counter({
  name: 'http_requests_total',
  help: 'Total number of HTTP requests',
  labelNames: ['method', 'route', 'status'],
  registers: [register],
});

const httpRequestDurationSeconds = new client.Histogram({
  name: 'http_request_duration_seconds',
  help: 'Duration of HTTP requests in seconds',
  labelNames: ['method', 'route', 'status'],
  buckets: [0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5],
  registers: [register],
});

app.use(express.json());
app.use(express.urlencoded({ extended: true }));
app.use(cors());
app.use(cookieParser());
app.use(compression());

// Ghi nhận metrics cho mọi request (trừ /metrics để tránh nhiễu số liệu)
app.use((req, res, next) => {
  if (req.path === '/metrics') return next();
  const end = httpRequestDurationSeconds.startTimer();
  res.on('finish', () => {
    const labels = { method: req.method, route: req.path, status: res.statusCode };
    httpRequestsTotal.inc(labels);
    end(labels);
  });
  next();
});

// Connect to database
connectDB();

// ─── DevOps & Monitoring Routes ──────────────────────────────────────────────
app.get('/health', (req, res) => {
  res.status(200).json({ status: 'ok', version: appVersion, timestamp: new Date().toISOString() });
});

app.get('/api/version', (req, res) => {
  res.status(200).json({
    service: 'wanderlust-backend',
    release: 'v2-canary',
    version: appVersion,
  });
});

app.get('/metrics', async (req, res) => {
  res.set('Content-Type', register.contentType);
  res.end(await register.metrics());
});

// Route giả lập lỗi 500 để test tính năng tự động Rollback của Argo Rollouts
app.get('/error', (req, res) => {
  res.status(500).json({ error: 'Simulated Internal Server Error', version: appVersion });
});

// API route
app.use('/api/posts', (req, res, next) => {
  if (process.env.DEMO_BACKEND_FAILURE === 'true') {
    return res.status(503).json({
      error: 'Simulated backend failure',
      version: appVersion,
    });
  }
  next();
});

app.use('/api/posts', postsRouter);
app.use('/api/auth', authRouter);

app.get('/', (req, res) => {
  res.send('Yay!! Backend of wanderlust app is now accessible');
});

export default app;

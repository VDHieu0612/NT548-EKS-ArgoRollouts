import mongoose from 'mongoose';
import request from 'supertest';
import server from '../../../server.js';
import User from '../../../models/user.js';
import { HTTP_STATUS, RESPONSE_MESSAGES } from '../../../utils/constants.js';

afterAll(async () => {
  await mongoose.disconnect();
});

const uniqueEmail = (label) => `${label}-${Date.now()}-${Math.random().toString(16).slice(2)}@example.com`;
const uniqueUsername = (label) => `${label}-${Date.now()}-${Math.random().toString(16).slice(2)}`;

describe('Integration Tests: Auth', () => {
  it('Sign up: Success', async () => {
    const email = uniqueEmail('signup');
    const response = await request(server).post('/api/auth/email-password/signup').send({
      username: 'TestUser',
      email,
      password: 'password123',
    });

    expect(response.status).toBe(HTTP_STATUS.OK);
    expect(response.body.success).toBe(true);
    expect(response.body.accessToken).toBeDefined();
    expect(response.body.user).toMatchObject({ name: 'TestUser', email });
  });

  it('Sign up: Failure - missing fields', async () => {
    const response = await request(server).post('/api/auth/email-password/signup').send({
      email: uniqueEmail('missing'),
    });

    expect(response.status).toBe(HTTP_STATUS.BAD_REQUEST);
    expect(response.body.message).toBe(RESPONSE_MESSAGES.COMMON.REQUIRED_FIELDS);
  });

  it('Sign up: Failure - duplicate email', async () => {
    const email = uniqueEmail('dup');
    await request(server).post('/api/auth/email-password/signup').send({
      username: uniqueUsername('first'),
      email,
      password: 'password123',
    });

    const response = await request(server).post('/api/auth/email-password/signup').send({
      username: uniqueUsername('second'),
      email,
      password: 'password123',
    });

    expect(response.status).toBe(HTTP_STATUS.CONFLICT);
    expect(response.body.message).toBe(RESPONSE_MESSAGES.USERS.EMAIL_ALREADY_IN_USE);
  });

  it('Sign up: Failure - duplicate username with exact case', async () => {
    const username = uniqueUsername('duplicate');
    await request(server).post('/api/auth/email-password/signup').send({
      username,
      email: uniqueEmail('first'),
      password: 'password123',
    });

    const response = await request(server).post('/api/auth/email-password/signup').send({
      username,
      email: uniqueEmail('second'),
      password: 'password123',
    });

    expect(response.status).toBe(HTTP_STATUS.CONFLICT);
    expect(response.body.message).toBe(RESPONSE_MESSAGES.USERS.USERNAME_ALREADY_IN_USE);
  });

  it('Sign up: Allows usernames that differ by letter case', async () => {
    const username = uniqueUsername('CaseUser');
    const email = uniqueEmail('case-user');
    const first = await request(server).post('/api/auth/email-password/signup').send({
      username,
      email,
      password: 'password123',
    });
    const second = await request(server).post('/api/auth/email-password/signup').send({
      username: username.toLowerCase(),
      email: uniqueEmail('case-user-other'),
      password: 'password123',
    });

    expect(first.status).toBe(HTTP_STATUS.OK);
    expect(second.status).toBe(HTTP_STATUS.OK);
  });

  it('Sign up: Allows emails that differ by local-part case', async () => {
    const email = `Case-${Date.now()}@Example.com`;
    const first = await request(server).post('/api/auth/email-password/signup').send({
      username: uniqueUsername('case-email-first'),
      email,
      password: 'password123',
    });
    const second = await request(server).post('/api/auth/email-password/signup').send({
      username: uniqueUsername('case-email-second'),
      email: email.toLowerCase(),
      password: 'password123',
    });

    expect(first.status).toBe(HTTP_STATUS.OK);
    expect(second.status).toBe(HTTP_STATUS.OK);
  });

  it('Sign up: Rejects an email that differs only by domain case', async () => {
    const email = `CaseDomain-${Date.now()}@Example.com`;
    const first = await request(server).post('/api/auth/email-password/signup').send({
      username: uniqueUsername('case-domain-first'),
      email,
      password: 'password123',
    });
    const second = await request(server).post('/api/auth/email-password/signup').send({
      username: uniqueUsername('case-domain-second'),
      email: email.replace('@Example.com', '@EXAMPLE.COM'),
      password: 'password123',
    });

    expect(first.status).toBe(HTTP_STATUS.OK);
    expect(second.status).toBe(HTTP_STATUS.CONFLICT);
    expect(second.body.message).toBe(RESPONSE_MESSAGES.USERS.EMAIL_ALREADY_IN_USE);
  });

  it('Sign in: Success', async () => {
    const email = uniqueEmail('signin');
    await request(server).post('/api/auth/email-password/signup').send({
      username: uniqueUsername('signin'),
      email,
      password: 'password123',
    });

    const response = await request(server).post('/api/auth/email-password/signin').send({
      identifier: email,
      password: 'password123',
    });

    expect(response.status).toBe(HTTP_STATUS.OK);
    expect(response.body.accessToken).toBeDefined();
    expect(response.body.user.email).toBe(email);
  });

  it('Sign in: Success with username', async () => {
    const username = uniqueUsername('CaseSignin');
    const email = uniqueEmail('signin-user');
    await request(server).post('/api/auth/email-password/signup').send({
      username,
      email,
      password: 'password123',
    });

    const response = await request(server).post('/api/auth/email-password/signin').send({
      identifier: username,
      password: 'password123',
    });

    expect(response.status).toBe(HTTP_STATUS.OK);
    expect(response.body.user.email).toBe(email);
    expect(response.body.user.username).toBe(username);
  });

  it('Sign in: Failure when username casing does not match', async () => {
    const username = uniqueUsername('CaseSignin');
    const email = uniqueEmail('case-signin');
    await request(server).post('/api/auth/email-password/signup').send({
      username,
      email,
      password: 'password123',
    });

    const response = await request(server).post('/api/auth/email-password/signin').send({
      identifier: username.toLowerCase(),
      password: 'password123',
    });

    expect(response.status).toBe(HTTP_STATUS.UNAUTHORIZED);
  });

  it('Sign in: Success when only email domain casing differs', async () => {
    const email = `CaseSignin-${Date.now()}@Example.com`;
    const signup = await request(server).post('/api/auth/email-password/signup').send({
      username: uniqueUsername('case-signin-email'),
      email,
      password: 'password123',
    });

    const response = await request(server).post('/api/auth/email-password/signin').send({
      identifier: email.replace('@Example.com', '@EXAMPLE.COM'),
      password: 'password123',
    });

    expect(signup.status).toBe(HTTP_STATUS.OK);
    expect(response.status).toBe(HTTP_STATUS.OK);
  });

  it('Sign in: Failure when email local-part casing does not match', async () => {
    const email = `CaseSignin-${Date.now()}@Example.com`;
    await request(server).post('/api/auth/email-password/signup').send({
      username: uniqueUsername('case-signin-local'),
      email,
      password: 'password123',
    });

    const response = await request(server).post('/api/auth/email-password/signin').send({
      identifier: `caseSignin-${email.slice(email.indexOf('-'))}`,
      password: 'password123',
    });

    expect(response.status).toBe(HTTP_STATUS.UNAUTHORIZED);
  });

  it('Sign in: Failure - invalid password', async () => {
    const email = uniqueEmail('badpass');
    await request(server).post('/api/auth/email-password/signup').send({
      username: uniqueUsername('badpass'),
      email,
      password: 'password123',
    });

    const response = await request(server).post('/api/auth/email-password/signin').send({
      email,
      password: 'wrong-password',
    });

    expect(response.status).toBe(HTTP_STATUS.UNAUTHORIZED);
    expect(response.body.message).toBe(RESPONSE_MESSAGES.USERS.INVALID_PASSWORD);
  });

  it('Get current user: Failure - missing token', async () => {
    const response = await request(server).get('/api/auth/me');

    expect(response.status).toBe(HTTP_STATUS.UNAUTHORIZED);
  });

  it('Get current user: Success', async () => {
    const email = uniqueEmail('me');
    const signup = await request(server).post('/api/auth/email-password/signup').send({
      username: uniqueUsername('me'),
      email,
      password: 'password123',
    });

    const response = await request(server)
      .get('/api/auth/me')
      .set('Authorization', `Bearer ${signup.body.accessToken}`);

    expect(response.status).toBe(HTTP_STATUS.OK);
    expect(response.body.user.email).toBe(email);
    expect(response.body.user.username).toBeDefined();
  });
});

describe('Integration Tests: Auth cleanup', () => {
  it('does not leak password in user payload', async () => {
    const email = uniqueEmail('nopass');
    const response = await request(server).post('/api/auth/email-password/signup').send({
      username: uniqueUsername('safe'),
      email,
      password: 'password123',
    });

    expect(response.body.user.password).toBeUndefined();
    const stored = await User.findOne({ email });
    expect(stored.password).not.toBe('password123');
  });
});

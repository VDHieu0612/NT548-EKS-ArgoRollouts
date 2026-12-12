import User from '../models/user.js';
import bcrypt from 'bcryptjs';
import jwt from 'jsonwebtoken';
import axios from 'axios';
import { HTTP_STATUS, RESPONSE_MESSAGES } from '../utils/constants.js';
import normalizeEmail from '../utils/normalize-email.js';
import { accessCookieOptions, refreshCookieOptions } from '../utils/cookie_options.js';
const { hash, compareSync } = bcrypt;
const { sign } = jwt;

const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

const toPublicUser = (user) => ({
  id: user._id,
  name: user.name,
  username: user.username,
  email: user.email,
});

const issueTokens = (user) => {
  const payload = { name: user.name, _id: user._id };
  const accessToken = sign(payload, process.env.JWT_SECRET, {
    expiresIn: process.env.ACCESS_TOKEN_EXPIRES_IN || '7d',
  });
  const refreshToken = sign(payload, process.env.JWT_SECRET, {
    expiresIn: process.env.REFRESH_TOKEN_EXPIRES_IN || '7d',
  });
  return { accessToken, refreshToken };
};

const setAuthCookies = (res, accessToken, refreshToken) => {
  res.cookie('access_token', accessToken, accessCookieOptions);
  res.cookie('refresh_token', refreshToken, refreshCookieOptions);
};

const sendAuthSuccess = (res, user, message) => {
  const { accessToken, refreshToken } = issueTokens(user);
  setAuthCookies(res, accessToken, refreshToken);
  return res.status(HTTP_STATUS.OK).json({
    success: true,
    message,
    user: toPublicUser(user),
    accessToken,
    refreshToken,
  });
};

//REGULAR EMAIL PASSWORD STRATEGY
//1.Sign Up
export const signUpWithEmail = async (req, res, next) => {
  try {
    const name = (req.body.username || req.body.name || '').trim();
    const username = name;
    const rawEmail = (req.body.email || '').trim();
    const password = req.body.password;

    if (!name || !rawEmail || !password) {
      return res.status(HTTP_STATUS.BAD_REQUEST).json({
        success: false,
        message: RESPONSE_MESSAGES.COMMON.REQUIRED_FIELDS,
      });
    }
    if (!EMAIL_REGEX.test(rawEmail)) {
      return res.status(HTTP_STATUS.BAD_REQUEST).json({
        success: false,
        message: 'Invalid email address.',
      });
    }
    const email = normalizeEmail(rawEmail);
    if (password.length < 8) {
      return res.status(HTTP_STATUS.BAD_REQUEST).json({
        success: false,
        message: 'Password must be at least 8 characters long.',
      });
    }

    const usernameAsEmail = EMAIL_REGEX.test(username) ? normalizeEmail(username) : username;
    const [existingEmail, existingUsername, usernameUsedAsEmail, emailUsedAsUsername] =
      await Promise.all([
        User.findOne({ email }),
        User.findOne({ username }),
        User.findOne({ email: usernameAsEmail }),
        User.findOne({ username: email }),
      ]);

    if (existingEmail || emailUsedAsUsername) {
      return res.status(HTTP_STATUS.CONFLICT).json({
        success: false,
        message: RESPONSE_MESSAGES.USERS.EMAIL_ALREADY_IN_USE,
      });
    }
    if (existingUsername || usernameUsedAsEmail) {
      return res.status(HTTP_STATUS.CONFLICT).json({
        success: false,
        message: RESPONSE_MESSAGES.USERS.USERNAME_ALREADY_IN_USE,
      });
    }

    const hashedPassword = await hash(password, 10);
    const newUser = await User.create({ name, username, email, password: hashedPassword });
    return sendAuthSuccess(res, newUser, RESPONSE_MESSAGES.USERS.SIGNED_UP);
  } catch (error) {
    if (error.code === 11000) {
      const duplicateField = Object.keys(error.keyPattern || {})[0];
      return res.status(HTTP_STATUS.CONFLICT).json({
        success: false,
        message:
          duplicateField === 'username'
            ? RESPONSE_MESSAGES.USERS.USERNAME_ALREADY_IN_USE
            : RESPONSE_MESSAGES.USERS.EMAIL_ALREADY_IN_USE,
      });
    }
    res.status(HTTP_STATUS.INTERNAL_SERVER_ERROR).json({
      success: false,
      message: error.message,
    });
  }
};

//2.Sign In
export const signInWithEmail = async (req, res, next) => {
  try {
    const identifier = (req.body.identifier || req.body.email || req.body.username || '').trim();
    const password = req.body.password;

    if (!identifier || !password) {
      return res.status(HTTP_STATUS.BAD_REQUEST).json({
        success: false,
        message: 'Username/email and password are required',
      });
    }

    const emailIdentifier = EMAIL_REGEX.test(identifier) ? normalizeEmail(identifier) : identifier;
    const existingUser = await User.findOne({
      $or: [{ email: emailIdentifier }, { username: identifier }],
    });
    if (!existingUser || !existingUser.password || !compareSync(password, existingUser.password)) {
      return res.status(HTTP_STATUS.UNAUTHORIZED).json({
        success: false,
        message: RESPONSE_MESSAGES.USERS.INVALID_PASSWORD,
      });
    }

    return sendAuthSuccess(res, existingUser, RESPONSE_MESSAGES.USERS.SIGNED_IN);
  } catch (error) {
    res.status(HTTP_STATUS.INTERNAL_SERVER_ERROR).json({
      success: false,
      message: error.message,
    });
  }
};

//GOOGLE STRTEGY
//1.Open google auth window
export const openGoogleAuthWindow = (req, res, next) => {
  const googleAuthUrl = 'https://accounts.google.com/o/oauth2/v2/auth?';
  const params = new URLSearchParams({
    client_id: process.env.GAUTH_CLIENT_ID,
    redirect_uri: process.env.REDIRECTION_URL,
    state: 'google-auth-provider',
    scope: 'profile email',
    response_type: 'code',
  });

  res.redirect(googleAuthUrl + params.toString());
};

//2.Sign Up
export const signUpWithGoogle = async (req, res, next) => {
  const code = req.query.code;
  if (!code) {
    res.status(HTTP_STATUS.BAD_REQUEST).json({
      success: false,
      message: RESPONSE_MESSAGES.USERS.CODE_NOT_FOUND,
    });
  }
  const tokenUrl = process.env.GAUTH_TOKEN_URL;
  try {
    const tokenResponse = await axios.post(
      tokenUrl,
      {
        client_id: process.env.GAUTH_CLIENT_ID,
        client_secret: process.env.GAUTH_CLIENT_SECRET,
        code,
        redirect_uri: process.env.REDIRECTION_URL,
        grant_type: 'authorization_code',
      },
      {
        headers: { Accept: 'application/json' },
      }
    );
    const userInfo = await axios.get(process.env.GAUTH_USER_URL, {
      headers: { Authorization: `Bearer ${tokenResponse.data.access_token}` },
    });
    const name = userInfo.data.name;
    const email = normalizeEmail(userInfo.data.email);
    const isUserAlreadyExists = await User.findOne({ email });
    if (isUserAlreadyExists) {
      throw new Error(RESPONSE_MESSAGES.USERS.EMAIL_ALREADY_IN_USE);
    }
    const newUser = await User.create({
      name,
      email,
    });
    const payload = { name, _id: newUser._id };
    const accessToken = sign(payload, process.env.JWT_SECRET, {
      expiresIn: process.env.ACCESS_TOKEN_EXPIRES_IN,
    });
    const refreshToken = sign(payload, process.env.JWT_SECRET, {
      expiresIn: process.env.REFRESH_TOKEN_EXPIRES_IN,
    });
    res.cookie('access_token', accessToken, accessCookieOptions);
    res.cookie('refresh_token', refreshToken, refreshCookieOptions);
    res.status(HTTP_STATUS.OK).json({
      success: true,
      message: RESPONSE_MESSAGES.USERS.SIGNED_UP,
      user: {
        name: name,
        id: newUser._id,
      },
      accessToken,
      refreshToken,
    });
  } catch (error) {
    res.status(HTTP_STATUS.INTERNAL_SERVER_ERROR).json({
      success: false,
      message: error.message,
    });
  }
};

//3.Sign In
export const signInWithGoogle = async (req, res, next) => {
  const code = req.query.code;
  if (!code) {
    res.status(HTTP_STATUS.BAD_REQUEST).json({
      success: false,
      message: RESPONSE_MESSAGES.USERS.CODE_NOT_FOUND,
    });
  }
  const tokenUrl = process.env.GAUTH_TOKEN_URL;
  try {
    const tokenResponse = await axios.post(
      tokenUrl,
      {
        client_id: process.env.GAUTH_CLIENT_ID,
        client_secret: process.env.GAUTH_CLIENT_SECRET,
        code,
        redirect_uri: process.env.REDIRECTION_URL,
        grant_type: 'authorization_code',
      },
      {
        headers: { Accept: 'application/json' },
      }
    );
    const userInfo = await axios.get(process.env.GAUTH_USER_URL, {
      headers: { Authorization: `Bearer ${tokenResponse.data.access_token}` },
    });
    const name = userInfo.data.name;
    const email = normalizeEmail(userInfo.data.email);
    const isUserExists = await User.findOne({ email });
    if (!isUserExists) {
      throw new Error(RESPONSE_MESSAGES.USERS.USER_NOT_EXISTS);
    }
    const payload = { name, _id: isUserExists._id };
    const accessToken = sign(payload, process.env.JWT_SECRET, {
      expiresIn: process.env.ACCESS_TOKEN_EXPIRES_IN,
    });
    const refreshToken = sign(payload, process.env.JWT_SECRET, {
      expiresIn: process.env.REFRESH_TOKEN_EXPIRES_IN,
    });
    res.cookie('access_token', accessToken, accessCookieOptions);
    res.cookie('refresh_token', refreshToken, refreshCookieOptions);

    res.status(HTTP_STATUS.OK).json({
      success: true,
      message: RESPONSE_MESSAGES.USERS.SIGNED_IN,
      user: {
        name: name,
        id: isUserExists._id,
      },
      accessToken,
      refreshToken,
    });
  } catch (error) {
    res.status(HTTP_STATUS.INTERNAL_SERVER_ERROR).json({
      success: false,
      message: error.message,
    });
  }
};

//GITHUB STRATEGY
//1.Open Github auth window
export const openGithubAuthWindow = (req, res, next) => {
  const githubAuthUrl = 'https://github.com/login/oauth/authorize?';
  const params = new URLSearchParams({
    client_id: process.env.GITHUB_CLIENT_ID,
    redirect_uri: process.env.REDIRECTION_URL,
    state: 'github-auth-provider',
    scope: 'user:read user:email',
    response_type: 'code',
  });

  res.redirect(githubAuthUrl + params.toString());
};

//2.Sign up
export const signUpWithGithub = async (req, res, next) => {
  const code = req.query.code;
  if (!code) {
    res.status(HTTP_STATUS.BAD_REQUEST).json({
      success: false,
      message: RESPONSE_MESSAGES.USERS.CODE_NOT_FOUND,
    });
  }
  const tokenUrl = process.env.GITHUB_TOKEN_URL;
  try {
    const tokenResponse = await axios.post(
      tokenUrl,
      {
        client_id: process.env.GITHUB_CLIENT_ID,
        client_secret: process.env.GITHUB_CLIENT_SECRET,
        code,
      },
      {
        headers: { Accept: 'application/json' },
      }
    );
    const userInfo = await axios.get(process.env.GITHUB_USER_URL, {
      headers: { Authorization: `Bearer ${tokenResponse.data.access_token}` },
    });
    if (userInfo.data.email == null) {
      throw new Error("Your github account's email is not publically available.");
    }
    const name = userInfo.data.name;
    const email = normalizeEmail(userInfo.data.email);
    const isUserAlreadyExists = await User.findOne({ email });
    if (isUserAlreadyExists) {
      throw new Error(RESPONSE_MESSAGES.USERS.EMAIL_ALREADY_IN_USE);
    }
    const newUser = await User.create({
      name,
      email,
    });
    const payload = { name, _id: newUser._id };
    const accessToken = sign(payload, process.env.JWT_SECRET, {
      expiresIn: process.env.ACCESS_TOKEN_EXPIRES_IN,
    });
    const refreshToken = sign(payload, process.env.JWT_SECRET, {
      expiresIn: process.env.REFRESH_TOKEN_EXPIRES_IN,
    });
    res.cookie('access_token', accessToken, accessCookieOptions);
    res.cookie('refresh_token', refreshToken, refreshCookieOptions);

    res.status(HTTP_STATUS.OK).json({
      success: true,
      message: RESPONSE_MESSAGES.USERS.SIGNED_UP,
      user: {
        name,
        id: newUser._id,
      },
      accessToken,
      refreshToken,
    });
  } catch (error) {
    res.status(HTTP_STATUS.INTERNAL_SERVER_ERROR).json({
      success: false,
      message: error.message,
    });
  }
};

//3.Sign In
export const signInWithGithub = async (req, res, next) => {
  const code = req.query.code;
  if (!code) {
    res.status(HTTP_STATUS.BAD_REQUEST).json({
      success: false,
      message: RESPONSE_MESSAGES.USERS.CODE_NOT_FOUND,
    });
  }
  const tokenUrl = process.env.GITHUB_TOKEN_URL;
  try {
    const tokenResponse = await axios.post(
      tokenUrl,
      {
        client_id: process.env.GITHUB_CLIENT_ID,
        client_secret: process.env.GITHUB_CLIENT_SECRET,
        code,
      },
      {
        headers: { Accept: 'application/json' },
      }
    );
    const userInfo = await axios.get(process.env.GITHUB_USER_URL, {
      headers: { Authorization: `Bearer ${tokenResponse.data.access_token}` },
    });
    const name = userInfo.data.name;
    const email = normalizeEmail(userInfo.data.email);
    const isUserExists = await User.findOne({ email });
    if (!isUserExists) {
      throw new Error(RESPONSE_MESSAGES.USERS.USER_NOT_EXISTS);
    }
    const payload = { name, _id: isUserExists._id };
    const accessToken = sign(payload, process.env.JWT_SECRET, {
      expiresIn: process.env.ACCESS_TOKEN_EXPIRES_IN,
    });
    const refreshToken = sign(payload, process.env.JWT_SECRET, {
      expiresIn: process.env.REFRESH_TOKEN_EXPIRES_IN,
    });
    res.cookie('access_token', accessToken, accessCookieOptions);
    res.cookie('refresh_token', refreshToken, refreshCookieOptions);

    res.status(HTTP_STATUS.OK).json({
      success: true,
      message: RESPONSE_MESSAGES.USERS.SIGNED_IN,
      user: {
        name,
        id: isUserExists._id,
      },
      accessToken,
      refreshToken,
    });
  } catch (error) {
    res.status(HTTP_STATUS.INTERNAL_SERVER_ERROR).json({
      success: false,
      message: error.message,
    });
  }
};

//Sign Out
export const signOutUser = async (req, res, next) => {
  try {
    res.cookie('access_token', '', { maxAge: 1 });
    res.cookie('refresh_token', '', { maxAge: 1 });

    res.status(200).json({ success: true, message: RESPONSE_MESSAGES.USERS.SIGNED_OUT });
  } catch (error) {
    res.status(HTTP_STATUS.INTERNAL_SERVER_ERROR).json({
      success: false,
      message: error.message,
    });
  }
};

export const getCurrentUser = async (req, res) => {
  try {
    const user = await User.findById(req.user._id).select('name username email');
    if (!user) {
      return res.status(HTTP_STATUS.UNAUTHORIZED).json({
        success: false,
        message: RESPONSE_MESSAGES.USERS.INVALID_TOKEN,
      });
    }
    return res.status(HTTP_STATUS.OK).json({
      success: true,
      user: toPublicUser(user),
    });
  } catch (error) {
    res.status(HTTP_STATUS.INTERNAL_SERVER_ERROR).json({
      success: false,
      message: error.message,
    });
  }
};

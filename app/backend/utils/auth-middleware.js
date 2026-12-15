import jwt from 'jsonwebtoken';
import { HTTP_STATUS, RESPONSE_MESSAGES } from './constants.js';

const { verify } = jwt;

export const authMiddleware = (req, res, next) => {
  try {
    const authHeader = req.headers.authorization || '';
    const [scheme, token] = authHeader.split(' ');

    if (scheme !== 'Bearer' || !token) {
      return res.status(HTTP_STATUS.UNAUTHORIZED).json({
        message: RESPONSE_MESSAGES.USERS.UNAUTHORIZED,
      });
    }

    const payload = verify(token, process.env.JWT_SECRET);
    req.user = { _id: payload._id, name: payload.name };
    return next();
  } catch (error) {
    return res.status(HTTP_STATUS.UNAUTHORIZED).json({
      message: RESPONSE_MESSAGES.USERS.INVALID_TOKEN,
    });
  }
};
